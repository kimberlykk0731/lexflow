#!/usr/bin/env python3
"""Fault-injection experiment for the verifier / bounded-repair stage.

Clean mock analyses have no repairable defects, so ``full`` and ``full_no_repair``
are identical on the main matrix.  This experiment makes the verifier's effect
measurable without an LLM judge:

* take a clean analysis built by the rule layer;
* inject one of five mechanical defects (4 cases × 5 codes = 20 probes);
* run the real ``verify`` stage with ``max_repairs=1`` (full) and
  ``max_repairs=0`` (full_no_repair);
* report detection, target removal, residual defects and whether the user-facing
  reply is *flagged* (LexFlow has no hard memo gate, so it never claims "blocked").

Output: ``runs/bench_v2/inject/summary.json``.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from lexflow.agent import ConsultationAgent, TurnContext
from lexflow.config import Budget, LLMConfig
from lexflow.corpus import StatuteCorpus
from lexflow.elements import ElementSchema
from lexflow.llm import NullLLM, build_llm
from lexflow.memory import CaseState, MemoryStore
from lexflow.rules import analyse_many
from lexflow.verify import Verifier

CODES = ["UNKNOWN_SOURCE", "VERSION_NOT_IN_FORCE", "QUOTE_MISMATCH",
         "SUPERSEDED_FACT", "UNVERIFIED_NUMBER"]


def inject(code: str, analysis, state) -> None:
    if code == "UNKNOWN_SOURCE":
        analysis.findings[0].cites = ["labor_contract@2008-01-01:第999条"]
    elif code == "VERSION_NOT_IN_FORCE":
        finding = next(f for f in analysis.findings if f.cites)
        finding.cites = ["tort_interp_2022@2022-05-01:第12条"]
        analysis.as_of = "2019-06-01"
    elif code == "QUOTE_MISMATCH":
        target = next((f for f in analysis.findings if f.cites), analysis.findings[0])
        target.quote = "这是一段原文中不存在的引文"
    elif code == "SUPERSEDED_FACT":
        state.set_fact("monthly_wage", state.value("monthly_wage") + 100, turn=99)
    elif code == "UNVERIFIED_NUMBER":
        target = next((f for f in analysis.findings if f.id == "F_COMPENSATION"),
                      analysis.findings[0])
        target.conclusion = "补偿约为 999,999 元。"
    else:
        raise ValueError(code)


def make_context(agent, state, analysis, facts, budget):
    return TurnContext(
        session="inject", turn=1, request_id="inject:1", text="", document=None,
        force_memo=True, case_type=None, skip_keys=[], on_progress=lambda message: None,
        state=state, trace=[], budget=budget, started=0.0, history=[], previous={},
        analysis=analysis, facts=facts, coverage={}, verification={})


def run_arm(agent, state, analysis, facts, *, repair: bool) -> dict:
    budget = Budget(max_repairs=1 if repair else 0)
    agent.budget = budget
    ctx = make_context(agent, state, analysis, facts, budget)
    before_codes = {d["code"] for d in Verifier(agent.corpus).verify(analysis, state)["defects"]}
    agent._stage_verify(ctx)
    after_codes = {d["code"] for d in ctx.verification["defects"]}
    memo = agent._stage_memo(ctx)
    return {"detected": sorted(before_codes),
            "residual": sorted(after_codes),
            "defects_before": len(before_codes),
            "defects_after": len(after_codes),
            "repairs": [t for t in ctx.trace if t.get("node") == "repair"],
            "reply_flags_defects": bool(memo.payload.get("verification", {}).get("defects")),
            "memo_chars": len(memo.payload.get("memo", ""))}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path,
                    default=ROOT / "runs/bench_v2/inject/summary.json")
    ap.add_argument("--cases", type=Path, default=ROOT / "data/eval/labor_cases_v2.json")
    args = ap.parse_args()
    data = json.loads(args.cases.read_text())
    corpus, schema = StatuteCorpus(), ElementSchema()
    want = {"B01", "B02", "B37", "B38"}
    cases = [c for c in data["cases"] if c["id"] in want]
    rows = []
    for case in cases:
        state = CaseState(case["id"], case_type="labor_dismissal", matter="labor",
                          claims=case["claims_gold"])
        for key, value in case["hidden"].items():
            state.set_fact(key, value)
        clean = analyse_many(case["claims_gold"], case["hidden"], data["today"],
                             state.revision)
        baseline = Verifier(corpus).verify(clean, state)
        if baseline["defects"]:
            # A dirty baseline would contaminate the probe; record and keep it.
            pass
        for code in CODES:
            for repair in (False, True):
                a = copy.deepcopy(clean)
                s = copy.deepcopy(state)
                inject(code, a, s)
                store = MemoryStore(":memory:")
                agent = ConsultationAgent(corpus, schema, store, llm=NullLLM(),
                                          today=data["today"])
                try:
                    facts = {k: v for k, v in s.values().items()}
                    arm = run_arm(agent, s, a, facts, repair=repair)
                finally:
                    store.close()
                rows.append({"case_id": case["id"], "code": code,
                             "condition": "full" if repair else "full_no_repair",
                             "baseline_defects": len(baseline["defects"]),
                             **arm})

    summary = {}
    for code in CODES:
        rs = [r for r in rows if r["code"] == code]
        no_repair = [r for r in rs if r["condition"] == "full_no_repair"]
        full = [r for r in rs if r["condition"] == "full"]
        summary[code] = {
            "n": len(rs),
            "detected": sum(code in r["detected"] for r in full),
            "target_removed_full": sum(code not in r["residual"] for r in full),
            "all_cleared_full": sum(not r["residual"] for r in full),
            "residual_mean_full": round(sum(len(r["residual"]) for r in full) / len(full), 2),
            "residual_mean_no_repair": round(sum(len(r["residual"]) for r in no_repair) / len(no_repair), 2),
            "flagged_full": sum(r["reply_flags_defects"] for r in full),
            "flagged_no_repair": sum(r["reply_flags_defects"] for r in no_repair),
            "memo_blocked": None,
        }
    payload = {
        "note": ("机械缺陷注入；LexFlow 没有 hard memo gate，因此只报告 detected / "
                 "target_removed / residual / flagged，不声称“拦截”。"),
        "codes": summary, "rows": rows,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
    print(json.dumps({"probes": len(rows), "out": str(args.out),
                      "detected": {c: summary[c]["detected"] for c in CODES}},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
