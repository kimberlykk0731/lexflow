"""Harness contract: six stages, tool schema, budgets, errors, document conflicts."""
from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "eval"))
sys.path.insert(0, str(ROOT / "src"))

from lexflow.agent import STAGES, ConsultationAgent, StageError, TurnContext
from lexflow.config import Budget, BudgetExceeded
from lexflow.corpus import StatuteCorpus
from lexflow.elements import ElementSchema
from lexflow.extract import Extractor
from lexflow.llm import BaseLLM, LLMResult, NullLLM
from lexflow.memory import CaseState, MemoryStore
from lexflow.rules import analyse_many
from lexflow.tools import ToolBox


class EnabledStub(BaseLLM):
    name = "stub"
    enabled = True

    def __init__(self):
        self.calls = 0

    def complete(self, messages, **kwargs):
        self.calls += 1
        return LLMResult(text="not json", ok=True, model=self.name,
                         prompt_tokens=1, completion_tokens=1)


class FakeVerifier:
    def __init__(self, defect=True):
        self.defect = defect
        self.calls = 0

    def verify(self, analysis, state):
        self.calls += 1
        defects = ([{"code": "UNKNOWN_SOURCE", "claim_id": analysis.findings[0].id,
                     "detail": "injected"}] if self.defect else [])
        return {"checked": 1, "supported": 0, "support_rate": 0.0,
                "defects": defects, "skipped": False}


class TestHarnessContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.corpus = StatuteCorpus()
        cls.schema = ElementSchema()

    def make_agent(self, **kwargs):
        store = MemoryStore(":memory:")
        self.addCleanup(store.close)
        return ConsultationAgent(self.corpus, self.schema, store,
                                 llm=kwargs.pop("llm", NullLLM()),
                                 today="2026-11-27", **kwargs), store

    def test_six_stages_are_traced_in_order(self):
        agent, _ = self.make_agent()
        result = agent.handle("s", "公司把我辞退了，月薪15000元，2026年1月1日解除，"
                                  "入职2022年1月1日，理由是严重违纪", force_memo=True)
        stages = [t["stage"] for t in result.trace if t.get("node") == "stage"]
        self.assertEqual(stages, list(STAGES))
        for entry in [t for t in result.trace if t.get("node") == "stage"]:
            self.assertIn("elapsed_ms", entry)
            self.assertEqual(entry["request_id"], "s:1")

    def test_each_stage_returns_its_own_result(self):
        agent, _ = self.make_agent()
        ctx = agent._begin("s", "公司把我辞退了，月薪15000元，2026年1月1日解除，"
                               "入职2022年1月1日，理由是严重违纪",
                           None, True, None, None, None, "s:1")
        self.assertEqual(agent._stage_route(ctx).action, "proceed")
        self.assertEqual(ctx.state.claims, ["labor_dismissal"])
        intake = agent._stage_intake(ctx)
        self.assertEqual(intake.action, "proceed")
        self.assertTrue(ctx.changed)
        self.assertEqual(agent._stage_gate(ctx).action, "proceed")  # force_memo skips asking
        self.assertEqual(agent._stage_research(ctx).action, "proceed")
        self.assertIsNotNone(ctx.analysis)
        self.assertEqual(agent._stage_verify(ctx).action, "proceed")
        self.assertIn("support_rate", ctx.verification)
        memo = agent._stage_memo(ctx)
        self.assertEqual(memo.action, "answered")
        self.assertIn("备忘录", memo.payload["memo"])

    def test_gate_stage_can_ask(self):
        agent, _ = self.make_agent()
        ctx = agent._begin("s", "公司把我辞退了", None, False, None, None, None, "s:1")
        self.assertEqual(agent._stage_route(ctx).action, "proceed")
        self.assertEqual(agent._stage_intake(ctx).action, "proceed")
        gate = agent._stage_gate(ctx)
        self.assertEqual(gate.action, "asked")
        self.assertTrue(gate.payload["questions"])

    def test_tool_registry_structured_errors(self):
        agent, store = self.make_agent()
        box = ToolBox(self.corpus, store, CaseState("s"), Budget())
        self.assertEqual(box.call("nope", {})["error_code"], "unknown_tool")
        self.assertEqual(box.call("get_article", {})["error_code"], "invalid_args")
        self.assertEqual(box.call("get_article", {"article_id": "x", "oops": 1})["error_code"],
                         "invalid_args")
        names = box.registry.names()
        self.assertEqual(len(names), 8)
        self.assertIn("analyse_many", names)

    def test_tool_budget_error_names_the_tool(self):
        agent, store = self.make_agent()
        box = ToolBox(self.corpus, store, CaseState("s"), Budget(max_tool_calls=0))
        with self.assertRaises(BudgetExceeded) as caught:
            box.call("search_statute", {"query": "经济补偿"})
        self.assertIn("search_statute", str(caught.exception))

    def test_max_llm_calls_returns_structured_error(self):
        agent, _ = self.make_agent(llm=EnabledStub(), budget=Budget(max_llm_calls=1))
        result = agent.handle("s", "公司把我辞退了，月薪15000元，2026年1月1日解除，"
                                   "入职2022年1月1日，理由是严重违纪", force_memo=True)
        self.assertEqual(result.status, "error")
        self.assertEqual(result.metrics["error_code"], "budget_exhausted")
        self.assertTrue(result.metrics["budget_exhausted"])
        self.assertEqual(result.metrics["llm_calls_used"], 1)

    def test_max_repairs_zero_detects_but_does_not_repair(self):
        facts = {"who_initiated": "单位单方解除", "dismiss_date": "2026-01-01",
                 "start_date": "2022-01-01", "monthly_wage": 15000,
                 "stated_reason": "严重违纪"}
        state = CaseState("s", case_type="labor_dismissal", matter="labor",
                          claims=["labor_dismissal"])
        for key, value in facts.items():
            state.set_fact(key, value)
        analysis = analyse_many(["labor_dismissal"], facts, "2026-11-27", state.revision)
        analysis.findings[0].cites = ["labor_contract@2008-01-01:第999条"]

        def run(max_repairs):
            agent, _ = self.make_agent(budget=Budget(max_repairs=max_repairs))
            ctx = TurnContext(session="s", turn=1, request_id="s:1", text="",
                              document=None, force_memo=True, case_type=None,
                              skip_keys=[], on_progress=lambda m: None, state=state,
                              trace=[], budget=agent.budget, started=0.0, history=[],
                              previous={}, analysis=copy.deepcopy(analysis),
                              facts=facts, coverage={})
            agent._stage_verify(ctx)
            repairs = [t for t in ctx.trace if t.get("node") == "repair"]
            return ctx.verification, repairs

        zero, zero_repairs = run(0)
        self.assertTrue(zero["defects"])
        self.assertEqual(zero_repairs, [])
        _, one_repairs = run(1)
        self.assertEqual(len(one_repairs), 1)

    def test_verifier_failure_becomes_verify_error(self):
        agent, _ = self.make_agent()
        agent.verifier = FakeVerifier()

        def boom(analysis, state):
            raise RuntimeError("verifier crashed")

        agent.verifier.verify = boom
        result = agent.handle("s", "公司把我辞退了，月薪15000元，2026年1月1日解除，"
                                   "入职2022年1月1日，理由是严重违纪", force_memo=True)
        self.assertEqual(result.status, "error")
        self.assertEqual(result.metrics["error_code"], "verify_error")

    def test_document_conflict_is_kept_and_flagged_in_memo(self):
        agent, _ = self.make_agent()
        first = agent.handle("s", "公司把我辞退了，月薪15000元，2026年1月1日解除，"
                                  "入职2022年1月1日，理由是严重违纪", force_memo=True)
        self.assertEqual(first.status, "answered")
        second = agent.handle("s", "补充劳动合同", document="劳动合同记载月薪为12000元",
                              force_memo=True)
        self.assertTrue(second.conflicts)
        conflict = second.conflicts[0]
        self.assertEqual(conflict["key"], "monthly_wage")
        self.assertEqual(conflict["documented"], 12000.0)
        self.assertIn("事实冲突", second.memo)
        fact = next(f for f in second.facts if f["key"] == "monthly_wage")
        self.assertEqual(fact["status"], "documentary")

    def test_unknown_enum_is_dropped_not_coerced(self):
        extractor = Extractor(self.schema, NullLLM())
        field = self.schema.field_any("notice_30d")
        self.assertIsNone(self.schema.normalize(field, "不确定"))
        cleaned = extractor._clean("labor_dismissal", {"notice_30d": "不确定"},
                                   {}, [], False, "rules")
        self.assertNotIn("notice_30d", cleaned["facts"])
        self.assertEqual(extractor.last_rejected, ["notice_30d"])

    def test_session_cache_isolation(self):
        agent, store = self.make_agent()
        a = CaseState("a")
        b = CaseState("b")
        a.set_fact("monthly_wage", 15000)
        b.set_fact("monthly_wage", 15000)
        key_a = store.cache_key("analyse_many", {"x": 1}, ["monthly_wage"], a)
        key_b = store.cache_key("analyse_many", {"x": 1}, ["monthly_wage"], b)
        self.assertNotEqual(key_a, key_b)
        store.cache_set(key_a, "analyse_many", {"ok": True}, ["monthly_wage"], a)
        store.cache_set(key_b, "analyse_many", {"ok": True}, ["monthly_wage"], b)
        invalidated = store.invalidate(["monthly_wage"], a)
        self.assertEqual(invalidated, 1)
        self.assertIsNotNone(store.cache_get(key_b, b))
        self.assertIsNone(store.cache_get(key_a, a))

    def test_stage_error_carries_code_and_stage(self):
        err = StageError("tool_error", "research", "boom")
        self.assertEqual((err.code, err.stage), ("tool_error", "research"))


if __name__ == "__main__":
    unittest.main()
