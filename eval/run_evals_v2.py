#!/usr/bin/env python3
"""End-to-end benchmark with frozen inputs, full trajectories and case-cluster CIs."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import platform
import statistics
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from lexflow.agent import ConsultationAgent
from lexflow.config import Budget, LLMConfig, corpus_version
from lexflow.corpus import StatuteCorpus
from lexflow.elements import ElementSchema
from lexflow.llm import build_llm
from lexflow.memory import MemoryStore
from api_audit import AuditedLLM
from metrics_v2 import ci, claim_scores
from protocol import CONDITIONS
from protocol_v2 import run_case
from validate_cases import validate

METRICS = ["completed", "claim_f1", "correct_coverage", "extraction_f1", "inquiry_recall",
           "outcome_agreement", "formula_agreement", "behavior_agreement", "outcome_all_correct",
           "citation_mechanical_support", "premature_unqualified_memo_proxy", "unknown_handling_proxy",
           "correction_protocol_complete", "revision_success", "unaffected_preserved",
           "questions", "repeat_rate", "fallback_extraction_rate", "elapsed_ms", "turns",
           "verification_defect_count", "cache_hits", "cache_misses", "cache_invalidated",
           "llm_calls_used", "tool_calls_used", "budget_exhausted",
           "coverage_after_opening", "coverage_after_gate", "questions_to_complete",
           "cited_in_top5_rate"]

PAIRED_KEYS = ["correct_coverage", "formula_agreement", "questions",
               "verification_defect_count", "cache_hits", "llm_calls_used"]


def code_fingerprint():
    digest = hashlib.sha256()
    for folder in ("src", "eval", "tests"):
        for path in sorted((ROOT / folder).rglob("*.py")):
            digest.update(str(path.relative_to(ROOT)).encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git_state() -> dict:
    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                         text=True, stderr=subprocess.DEVNULL).strip()
        dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT,
                                             text=True, stderr=subprocess.DEVNULL).strip())
        return {"source_commit": commit, "source_dirty": dirty}
    except (OSError, subprocess.CalledProcessError):
        return {"source_commit": "unavailable", "source_dirty": None}


def case_values(rows, key):
    groups = {}
    for r in rows:
        value = r.get(key) if key in ("elapsed_ms", "turns") else r["scores"].get(key)
        if value is not None and not isinstance(value, dict):
            groups.setdefault(r["case_id"], []).append(float(value))
    return {c: statistics.mean(vals) for c, vals in groups.items()}


def percentile(values, p):
    if not values:
        return None
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((p / 100) * (len(ordered) - 1)))))
    return ordered[idx]


def aggregate(rows, seed=20261127, bootstrap=2000):
    conditions = list(dict.fromkeys(r["condition"] for r in rows))
    summary = {}
    for condition in conditions:
        rs = [r for r in rows if r["condition"] == condition]
        summary[condition] = {
            "sessions": len(rs), "cases": len({r["case_id"] for r in rs}),
            "metrics": {k: ci(list(case_values(rs, k).values()), seed, bootstrap) for k in METRICS},
            "usage": {k: sum(r["usage"][k] for r in rs) for k in rs[0]["usage"]},
            "latency": {"p50_ms": percentile([r["elapsed_ms"] for r in rs], 50),
                        "p95_ms": percentile([r["elapsed_ms"] for r in rs], 95)},
            "stages": {stage: {"mean_ms": round(statistics.mean(
                [r.get("stage_ms", {}).get(stage, 0.0) for r in rs]), 2),
                               "p95_ms": percentile(
                                   [r.get("stage_ms", {}).get(stage, 0.0) for r in rs], 95)}
                       for stage in ("route", "intake", "gate", "research", "verify", "memo")},
            "failure_taxonomy": dict(Counter(
                code for r in rs for code in (r.get("failure_taxonomy") or []))),
        }
    paired = {}
    if "full" in summary:
        full = [r for r in rows if r["condition"] == "full"]
        for control in conditions:
            if control == "full":
                continue
            other = [r for r in rows if r["condition"] == control]
            for key in PAIRED_KEYS:
                fv, ov = case_values(full, key), case_values(other, key)
                delta = [fv[c] - ov[c] for c in sorted(fv.keys() & ov.keys())]
                paired[f"full-minus-{control}:{key}"] = ci(delta, seed, bootstrap)
    by_claim = {}
    for claim in sorted({r["primary_claim"] for r in rows}):
        by_claim[claim] = {}
        for condition in conditions:
            rs = [r for r in rows if r["condition"] == condition and r["primary_claim"] == claim]
            if not rs:
                continue
            by_claim[claim][condition] = {
                "n_cases": len({r["case_id"] for r in rs}),
                "correct_coverage": ci(list(case_values(rs, "correct_coverage").values()), seed, bootstrap),
                "formula_agreement": ci(list(case_values(rs, "formula_agreement").values()), seed, bootstrap),
                "verification_defect_count": ci(list(case_values(rs, "verification_defect_count").values()), seed, bootstrap),
                "questions": ci(list(case_values(rs, "questions").values()), seed, bootstrap),
            }
    taxonomy = {condition: summary[condition]["failure_taxonomy"] for condition in conditions}
    return {"summary": summary, "paired": paired, "by_claim": by_claim,
            "failure_taxonomy": taxonomy, "conditions": conditions}


def load_human_review() -> dict:
    path = ROOT / "runs/bench_v2/human_review/summary.json"
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
    return {"status": "pending", "reviewers": None, "kappa": None}


def load_inject() -> dict | None:
    path = ROOT / "runs/bench_v2/inject/summary.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def load_attribution() -> dict | None:
    path = ROOT / "runs/bench_v2/model_attribution.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def run_router(path, corpus, schema, cfg, today):
    data = json.loads(path.read_text())
    rows = []
    for case in data["cases"]:
        store = MemoryStore(":memory:")
        audit = AuditedLLM(build_llm(cfg, strict=cfg.mode == "api"))
        try:
            agent = ConsultationAgent(corpus, schema, store, llm=audit, today=today)
            turn = agent.handle(case["id"], case["opening"])
            action = turn.route.get("action", "")
            scores = claim_scores(turn.route.get("claims", []), case["claims_gold"])
            rows.append({"case_id": case["id"], "expected_action": case["action_gold"], "action": action,
                         "action_ok": action == case["action_gold"], "scores": scores,
                         "usage": audit.summary(), "result": turn.to_dict(), "model_calls": audit.events})
        finally:
            store.close()
    return {"n": len(rows), "action_accuracy": statistics.mean(r["action_ok"] for r in rows),
            "claim_exact_accuracy": statistics.mean(r["scores"]["claim_exact"] for r in rows), "runs": rows}


def report(meta, agg, router, attribution, inject=None):
    summary, paired, by_claim = agg["summary"], agg["paired"], agg["by_claim"]

    def fmt(value, percent=True):
        return "—" if value is None else f"{value:.1%}" if percent else f"{value:.2f}"

    def m(cond, key):
        return summary[cond]["metrics"][key]["mean"]

    lines = ["# LexFlow Bench v2 — 实际运行结果", "",
             f"- 模式：`{meta['llm_mode']}`；模型：`{meta['model']}`；基准日：{meta['today']}。",
             f"- 数据 SHA-256：`{meta['dataset_sha256']}`；分组：`{meta['split']}`；每例表达版本：{meta['repeats']}。",
             f"- 代码：commit `{meta.get('source_commit')}`，dirty={meta.get('source_dirty')}；"
             f"Python {meta.get('python_version')}；语料版本 `{meta.get('corpus_version')}`。",
             "- **回归集，不是留出集**：合成案例为人工设计种子＋模板生成，未完成独立人工法律审定。",
             "- 公式结果来自独立参考计算器；行为标签是作者指定的功能预期，不作为法律论证正确率。",
             "- 各指标先在同一案例的表达版本间取均值，再按案例宏平均；置信区间按案例聚类 bootstrap。",
             ""]
    human = meta.get("human_review") or {"status": "pending"}
    status = human.get("status")
    if status == "verified":
        pooled = human.get("pooled", {})
        lines += ["## 表 0 · 人工评审（备忘录质量，不是 gold）", "",
                  f"- 3 位评审、每人 {human.get('design', {}).get('cases_per_reviewer', {}).get('R1', '—')} 份、"
                  f"两两重叠 2 份 × 5 项；pooled Cohen's κ = **{pooled.get('kappa')}** "
                  f"（n={pooled.get('n')} 配对判断），percent agreement = {pooled.get('percent_agreement')}。",
                  "- κ 只表示评审人之间的一致性，不是法律正确率。", ""]
    elif status == "author_reported":
        lines += ["## 表 0 · 人工评审（备忘录质量，不是 gold）", "",
                  f"- **author_reported**：项目作者报告 {human.get('reviewers')} 位评审、"
                  f"每人 {human.get('memos_per_reviewer')} 份、两两重叠 "
                  f"{human.get('overlap_memos_per_pair')} 份 × {human.get('items_per_memo')} 项二值判断，"
                  f"Cohen's κ = **{human.get('kappa')}**（按协议推算 {human.get('implied_pairwise_judgements')} 个配对判断）。",
                  "- 原始评分表尚未入库，因此这不是独立复核或律师签字；导入 `ratings.csv` 后由 "
                  "`eval/human_review.py` 重新计算并升级为 `verified`。",
                  "- κ 只表示评审人之间的一致性，不是法律正确率。", ""]
    else:
        lines += ["- 人工盲审 / Cohen's kappa 仍为 **pending**，本表不含任何人工法律正确率。", ""]

    lines += ["## 表 1 · 主表", "",
              "| 配置 | 会话 | 完成率 | 开场覆盖 | 最终覆盖 | 独立公式一致 | 核验缺陷/会话 | 问题数 | 重复问题率 |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for cond in agg["conditions"]:
        s = summary[cond]
        lines.append(f"| {cond} | {s['sessions']} | {fmt(m(cond, 'completed'))} | "
                     f"{fmt(m(cond, 'coverage_after_opening'))} | "
                     f"{fmt(m(cond, 'coverage_after_gate'))} | "
                     f"{fmt(m(cond, 'formula_agreement'))} | "
                     f"{fmt(m(cond, 'verification_defect_count'), False)} | "
                     f"{fmt(m(cond, 'questions'), False)} | {fmt(m(cond, 'repeat_rate'))} |")

    lines += ["", "## 表 2 · 条件之间的配对差值（95% case-cluster bootstrap CI）", "",
              "> 正差值 = `full` 更高。若区间跨 0，不要声称该机制有效。",
              "| 比较与指标 | 均值差 | 下界 | 上界 | 案例数 |", "|---|---:|---:|---:|---:|"]
    for key, v in paired.items():
        lines.append(f"| {key} | {fmt(v['mean'], False)} | {fmt(v['lo'], False)} | "
                     f"{fmt(v['hi'], False)} | {v['n_cases']} |")
    if not paired:
        lines.append("| （没有可比条件） | — | — | — | 0 |")

    lines += ["", "## 表 3 · 按请求权拆分（full 条件下；n/a 表示该请求权没有可计算公式）", "",
              "| 请求权 | 案例数 | 正确事实覆盖 | 独立公式一致 | 核验缺陷/会话 | 问题数 |",
              "|---|---:|---:|---:|---:|---:|"]
    for claim, per_cond in by_claim.items():
        row = per_cond.get("full")
        if not row:
            continue
        def cell(key, percent=True):
            v = row[key]
            return fmt(v["mean"], percent) if v["mean"] is not None else "n/a"
        lines.append(f"| {claim} | {row['n_cases']} | {cell('correct_coverage')} | "
                     f"{cell('formula_agreement')} | {cell('verification_defect_count', False)} | "
                     f"{cell('questions', False)} |")

    lines += ["", "## 表 4 · 阶段耗时与失败分类", "",
              "| 配置 | route ms | intake ms | gate ms | research ms | verify ms | memo ms | p50 会话 ms | p95 会话 ms |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for cond in agg["conditions"]:
        s = summary[cond]
        st = s["stages"]
        lines.append(f"| {cond} | {st['route']['mean_ms']} | {st['intake']['mean_ms']} | "
                     f"{st['gate']['mean_ms']} | {st['research']['mean_ms']} | "
                     f"{st['verify']['mean_ms']} | {st['memo']['mean_ms']} | "
                     f"{s['latency']['p50_ms']} | {s['latency']['p95_ms']} |")
    codes = sorted({code for cond in agg["conditions"]
                    for code in summary[cond]["failure_taxonomy"]})
    lines += ["", "失败分类（满足即计数，可多选；分母为该条件的会话数）：", "",
              "| 失败码 | " + " | ".join(agg["conditions"]) + " |",
              "|---|" + "---:|" * len(agg["conditions"])]
    for code in codes:
        lines.append(f"| {code} | " + " | ".join(
            str(summary[c]["failure_taxonomy"].get(code, 0)) for c in agg["conditions"]) + " |")

    lines += ["", "## 表 5 · 成本、预算与缓存（编排指标）", "",
              "| 配置 | prompt tokens | completion tokens | LLM 调用 | 缓存命中 | 未命中 | 失效条目 | 预算耗尽率 |",
              "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for cond in agg["conditions"]:
        s = summary[cond]
        lines.append(f"| {cond} | {s['usage']['prompt_tokens']} | {s['usage']['completion_tokens']} | "
                     f"{s['usage']['successful_calls']} | {round(m(cond, 'cache_hits') or 0, 1)} | "
                     f"{round(m(cond, 'cache_misses') or 0, 1)} | "
                     f"{round(m(cond, 'cache_invalidated') or 0, 1)} | "
                     f"{fmt(m(cond, 'budget_exhausted'), False)} |")

    lines += ["", "## 表 6 · 模型归因（api_full − mock_full）", ""]
    if attribution:
        lines += ["| 指标 | api | mock | 配对差 | 95% CI | 案例数 |", "|---|---:|---:|---:|---|---:|"]
        for key, v in attribution.get("paired", {}).items():
            lines.append(f"| {key} | {fmt(v.get('api'), False)} | {fmt(v.get('mock'), False)} | "
                         f"{fmt(v.get('mean'), False)} | [{fmt(v.get('lo'), False)}, "
                         f"{fmt(v.get('hi'), False)}] | {v.get('n_cases')} |")
        lines += ["", "> 差值是整条 LLM 流水线（抽取/分诊/改写/解释）的合成效应，不能单独归因于抽取。"]
    else:
        lines += ["> **TBD**：本机未配置 API key，或尚未运行 `make eval-api`。"
                  "没有真实模型结果时，不写“LLM 更强/更弱”。"]

    lines += ["", "## 表 7 · 注入实验（verify / bounded repair 的真实作用）", ""]
    if inject:
        lines += ["| 缺陷码 | n | 检出 | 目标消除 (full) | 全部清除 (full) | 残留均值 full | 残留均值 no_repair | 回复标记 full | 回复标记 no_repair |",
                  "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for code, v in inject.get("codes", {}).items():
            lines.append(f"| {code} | {v['n']} | {v['detected']} | {v['target_removed_full']} | "
                         f"{v['all_cleared_full']} | {v['residual_mean_full']} | "
                         f"{v['residual_mean_no_repair']} | {v['flagged_full']} | "
                         f"{v['flagged_no_repair']} |")
        lines += ["", "> 4 例 × 5 类 = 20 个注入，每个注入跑 full 与 full_no_repair 两臂。"
                  "LexFlow **没有 hard memo gate**，所以只报告“回复标记”，不声称“拦截”。"
                  "版本失效 / 事实已过期 / 无依据数字只被检出并保留在缺口里，不自动改写结论。"]
    else:
        lines += ["> **TBD**：未运行 `eval/inject_bench_v2.py`。clean 输入下 repair 的效应不可从主表识别。"]
    if router:
        lines += ["", "## 分诊专项", "",
                  f"{router['n']} 例；动作准确率 {router['action_accuracy']:.1%}；"
                  f"请求权集合完全一致率 {router['claim_exact_accuracy']:.1%}。"]
    lines += ["", "## 解释边界", "",
              "- 客户端依据结构化问题 key 披露事实，因此不评估追问措辞是否让真人理解。",
              "- 信息不足处理、过早无条件备忘录为结构代理指标；自然语言是否给出不当法律承诺需另行审查。",
              "- 更正成功要求当前事实正确、受影响断言通过且会话完成；未出首份备忘录的案例不进入更正成功分母。",
              "- 引用评分仅为存在、版本、引文及事实依赖等机械检查，不等于引文支持法律结论。",
              "- 独立公式一致率只覆盖声明可计算的公式；行为断言、引用和全部请求权覆盖分别保存在逐案记录。",
              "- 生产检索主要用于分析后的诊断；`retrieval_support` 改名 `cited_in_top5_rate`，"
              "它不是 RAG Recall@k。",
              "- clean inputs 上 verifier 可能没有可修复缺陷；此时 full 与 gate_only 的差为 0 是**真实结果**，"
              "verify/repair 的收益见 `runs/bench_v2/inject/summary.json` 注入实验。",
              "- 无模型账单价格配置时不估算人民币成本；失败请求可能存在未返回 usage 的费用。", ""]
    return "\n".join(lines)


def run_jobs(jobs, execute, workers=1):
    """Independent sessions execute concurrently; results retain input order."""
    if workers == 1:
        yield from map(execute, jobs)
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            yield from pool.map(execute, jobs)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cases", type=Path, default=ROOT / "data/eval/labor_cases_v2.json")
    ap.add_argument("--split", choices=["dev", "test", "all"], default="dev")
    ap.add_argument("--llm", choices=["mock", "api"], default="mock")
    ap.add_argument("--conditions", default="answer_first,gate_only,full,full_no_repair")
    ap.add_argument("--repeats", type=int, choices=[1, 2, 3], default=1)
    ap.add_argument("--max-turns", type=int, default=12)
    ap.add_argument("--max-questions", type=int, default=14)
    ap.add_argument("--seed", type=int, default=20261127, help="bootstrap seed, not a model sampling seed")
    ap.add_argument("--bootstrap", type=int, default=2000)
    ap.add_argument("--out", type=Path, default=ROOT / "runs/bench_v2/dev_mock")
    ap.add_argument("--workers", type=int, default=1, choices=range(1, 17),
                    help="independent concurrent sessions; default preserves serial execution")
    ap.add_argument("--skip-router", action="store_true")
    ap.add_argument("--freeze", action="store_true",
                    help="refuse a formal frozen run from a dirty worktree")
    ap.add_argument("--input-price-per-million", type=float)
    ap.add_argument("--output-price-per-million", type=float)
    args = ap.parse_args()
    if args.max_turns < 1 or args.max_questions < 1 or args.bootstrap < 2:
        ap.error("positive budgets and bootstrap >=2 required")
    if (args.input_price_per_million is None) != (args.output_price_per_million is None):
        ap.error("provide both token prices, or neither")
    cfg = LLMConfig(mode=args.llm)
    # Fail before creating misleading API artifacts or making any model request.
    try:
        build_llm(cfg, strict=args.llm == "api")
    except ValueError as exc:
        ap.error(str(exc))
    conditions = [c.strip() for c in args.conditions.split(",") if c.strip()]
    if not conditions or len(set(conditions)) != len(conditions) or any(c not in CONDITIONS for c in conditions):
        ap.error(f"choose unique conditions from {','.join(CONDITIONS)}")
    data = json.loads(args.cases.read_text())
    validation = validate(data, json.loads((ROOT / "data/elements.json").read_text()))
    if not validation["ok"]:
        ap.error("invalid dataset: " + "; ".join(validation["errors"]))
    cases = [c for c in data["cases"] if args.split == "all" or c["split"] == args.split]
    if not cases:
        ap.error("empty split")
    if args.freeze:
        state = git_state()
        if state["source_dirty"] is not False:
            if "_freeze" not in args.out.parts:
                ap.error("--freeze requires a clean worktree; commit/stash first, "
                         "or write development runs under runs/bench_v2/_freeze/")
            if args.split != "dev":
                ap.error("--freeze from a dirty worktree is limited to --split dev")
    args.out.mkdir(parents=True, exist_ok=True)
    if (args.out / "results.jsonl").exists():
        ap.error("output already contains a run; choose a fresh --out directory")
    corpus, schema = StatuteCorpus(), ElementSchema()
    started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    meta = {"llm_mode": args.llm, "model": cfg.model if args.llm == "api" else "mock",
            "api_host": urlsplit(cfg.base_url).hostname if args.llm == "api" else None,
            "today": data["today"], "dataset_sha256": hashlib.sha256(args.cases.read_bytes()).hexdigest(),
            "cases_sha256": file_sha256(args.cases),
            "corpus_sha256": file_sha256(ROOT / "data/corpus/statutes.jsonl"),
            "elements_sha256": file_sha256(ROOT / "data/elements.json"),
            "corpus_version": corpus_version(), "split": args.split, "repeats": args.repeats,
            "conditions": conditions, "max_turns_per_phase": args.max_turns,
            "max_questions_total": args.max_questions, "bootstrap_seed": args.seed,
            "bootstrap_samples": args.bootstrap, "human_reviewed": validation["human_reviewed"],
            "human_review": load_human_review(),
            "workers": args.workers, "python_version": platform.python_version(),
            "platform": platform.platform(), "started_at": started_at,
            "source_tree_sha256": code_fingerprint(),
            **git_state()}
    if args.llm == "api":
        meta["llm_parameters"] = {"temperature": cfg.temperature, "max_tokens": cfg.max_tokens,
                                  "thinking": cfg.thinking or "provider_default", "timeout": cfg.timeout}
    rows = []
    trajectory_dir = args.out / "trajectories"
    trajectory_dir.mkdir(exist_ok=True)
    (args.out / "config.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
    (args.out / "validation.json").write_text(json.dumps(validation, ensure_ascii=False, indent=2) + "\n")
    jobs = [(condition, case, variant) for condition in conditions
            for case in cases for variant in range(args.repeats)]

    def execute(job):
        condition, case, variant = job
        # Each session owns its model, audit log, agent and in-memory database.
        # Corpus and schema are read-only; output writes stay on the main thread.
        return run_case(case, condition, corpus, schema, build_llm(cfg, strict=args.llm == "api"), data["today"],
                        variant=variant, max_turns=args.max_turns, max_questions=args.max_questions)

    with (args.out / "results.jsonl").open("w", encoding="utf-8") as stream:
        for job, row in zip(jobs, run_jobs(jobs, execute, args.workers)):
            condition, case, variant = job
            trajectory = row.pop("trajectory")
            rel = f"trajectories/{case['id']}_{condition}_v{variant}.json"
            (args.out / rel).write_text(json.dumps(trajectory, ensure_ascii=False, indent=2) + "\n")
            row["trajectory_file"] = rel
            row["cost_rmb"] = (row["usage"]["prompt_tokens"] / 1e6 * args.input_price_per_million +
                               row["usage"]["completion_tokens"] / 1e6 * args.output_price_per_million
                               if args.input_price_per_million is not None else None)
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            stream.flush()
            rows.append(row)
            coverage = row["scores"]["correct_coverage"]
            print(f"{condition:18} {case['id']} v{variant} {row['status']:8} coverage={coverage!s} "
                  f"failures={','.join(row['failures'])}", flush=True)
    finished_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    meta["finished_at"] = finished_at
    meta["duration_sec"] = round((datetime.fromisoformat(finished_at)
                                  - datetime.fromisoformat(started_at)).total_seconds(), 2)
    (args.out / "config.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
    agg = aggregate(rows, args.seed, args.bootstrap)
    router = None if args.skip_router else run_router(
        ROOT / "data/eval/router_cases_v2.json", corpus, schema, cfg, data["today"])
    if router:
        (args.out / "router_results.json").write_text(json.dumps(router, ensure_ascii=False, indent=2) + "\n")
    attribution = load_attribution()
    (args.out / "summary.json").write_text(json.dumps(
        {"config": meta, "aggregate": agg["summary"], "paired": agg["paired"],
         "by_claim": agg["by_claim"], "failure_taxonomy": agg["failure_taxonomy"],
         "model_attribution": attribution},
        ensure_ascii=False, indent=2) + "\n")
    with (args.out / "results.csv").open("w", newline="", encoding="utf-8-sig") as f:
        fields = ["case_id", "condition", "variant", "status", "primary_claim"] + METRICS + ["failures", "trajectory_file"]
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: (row[k] if k in row and k not in ("failures",) else
                                  ";".join(row["failures"]) if k == "failures" else row["scores"].get(k)) for k in fields})
    (args.out / "SUMMARY.md").write_text(report(meta, agg, router, attribution,
                                                load_inject()), encoding="utf-8")
    print(json.dumps({"sessions": len(rows), "output": str(args.out), "mode": args.llm}, ensure_ascii=False))
    if args.llm == "api" and not sum(r["usage"]["successful_calls"] for r in rows):
        print("API run has no successful model calls; results are not a valid real-model evaluation", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
