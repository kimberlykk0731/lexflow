"""比较首份 memo 前的追问策略。默认离线，--api 用 .env 跑全部六组。

python eval/quick_baselines.py --api --limit 2 --budget 8
python eval/quick_baselines.py --api --methods llm rag --limit 26
"""
import argparse
import csv
import json
import random
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from lexflow.agent import ConsultationAgent
from lexflow.config import Budget, LLMConfig
from lexflow.corpus import StatuteCorpus
from lexflow.elements import ElementSchema
from lexflow.llm import build_llm, extract_json
from lexflow.memory import MemoryStore
from lexflow.router import MatterRouter
from metrics_v2 import UNKNOWN
from protocol_v2 import ScriptedClientV2

OFFLINE = ["fixed", "random", "full_no_voi", "full"]
ALL = OFFLINE + ["llm", "rag"]


def model_questions(llm, history, options, n, references):
    prompt = f"""你负责劳动争议咨询。根据对话选择最能影响结论的 {n} 个追问。
只能选候选表中的字段，不重复问已知事实。信息足够可停止。
只返回 JSON，格式为 {{"keys":["字段名"]}}，停止时返回 {{"keys":[]}}。
对话：{history}
候选表：{json.dumps(options, ensure_ascii=False)}
参考法条：{references}"""
    for _ in range(3):
        reply = llm.complete([{"role": "user", "content": prompt}])
        data = extract_json(reply.text) if reply.ok else None
        if isinstance(data, dict) and isinstance(data.get("keys"), list):
            keys = list(dict.fromkeys(data["keys"]))
            if all(k in options for k in keys):
                return keys[:n]
    raise RuntimeError(f"API 未返回有效字段，结束原因 {reply.finish_reason}")


def evaluate(case, method, budget, corpus, schema, llm, today):
    client = ScriptedClientV2(case)
    text = history = case["opening_variants"][0]
    asked = []
    # 只用开场白路由，不把隐藏事实或标准答案传给模型。
    claims = MatterRouter(schema).route(text).claims
    options = {f.key: f.question for f in schema.fields(claims)}
    order = list(options)  # schema 已按优先级排序
    if method == "random":
        random.Random(case["id"]).shuffle(order)

    store = MemoryStore(":memory:")
    if method in ("full", "full_no_voi"):
        agent = ConsultationAgent(corpus, schema, store, llm=llm, today=today,
                                  budget=Budget(max_questions=budget), use_voi=method == "full")
    try:
        while len(asked) < budget:
            n = min(2, budget - len(asked))
            if method in ("fixed", "random"):
                keys = order[len(asked):len(asked) + n]
            elif method in ("llm", "rag"):
                remaining = {k: v for k, v in options.items() if k not in asked}
                if not remaining:
                    break
                refs = ""
                if method == "rag":
                    hits = corpus.search(history, as_of=today, k=3)
                    refs = "\n".join(h["citation"] + h["text"] for h in hits)
                keys = model_questions(llm, history, remaining, n, refs)
            else:
                result = agent.handle(case["id"], text)
                if result.status == "error":
                    raise RuntimeError(f"{case['id']} {method} 执行失败")
                keys = [q["key"] for q in result.questions][:n]
            if not keys:
                break
            asked.extend(keys)
            text = client.answer([{"key": k} for k in keys])
            history += "\n问：" + " ".join(options.get(k, k) for k in keys) + "\n答：" + text
    finally:
        store.close()

    # 只评估客户披露了多少可回答的关键事实，不评估抽取或法律结论。
    critical = {k for k in case["critical"] if case["hidden"].get(k) not in UNKNOWN}
    known = set(case["opening_facts"])
    curve = {}
    for k in range(budget + 1):
        disclosed = known.union(asked[:k])
        curve[f"coverage@{k}"] = round(len(critical & disclosed) / len(critical), 4)
    return dict(case=case["id"], method=method, questions=len(asked), keys=" ".join(asked), **curve)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", action="store_true", help="使用 .env 中的模型和密钥")
    parser.add_argument("--resume", action="store_true", help="相同配置下补跑缺失的案例")
    parser.add_argument("--limit", type=int, default=3, help="案例数，全部用 26")
    parser.add_argument("--budget", type=int, default=8, help="每组每例最多问几题")
    parser.add_argument("--methods", nargs="+", choices=ALL)
    args = parser.parse_args()
    methods = args.methods or (ALL if args.api else OFFLINE)
    if not args.api and set(methods) - set(OFFLINE):
        parser.error("llm 和 rag 需要加 --api")
    if args.limit < 1 or args.budget < 1:
        parser.error("limit 和 budget 必须是正数")
    mode = "api" if args.api else "mock"
    cfg = LLMConfig(mode=mode, thinking="disabled", max_tokens=4096)
    if args.api and cfg.base_url.startswith("http://"):
        print("注意：.env 配置的是明文 HTTP，API 密钥和请求内容会未经加密传输。", flush=True)
    data = json.loads((ROOT / "data/eval/labor_cases_v2.json").read_text(encoding="utf-8"))
    cases = [c for c in data["cases"] if c["split"] == "test"][:args.limit]
    corpus, schema = StatuteCorpus(), ElementSchema()
    out = ROOT / "runs" / f"quick_baselines_{mode}.csv"
    out.parent.mkdir(exist_ok=True)
    print(out)
    rows = []
    if args.resume and out.exists():
        with out.open(encoding="utf-8-sig") as file:
            for row in csv.DictReader(file):
                if f"coverage@{args.budget}" != list(row)[-1]:
                    parser.error("旧结果的预算不同")
                rows.append(row)
    done = {(r["case"], r["method"]) for r in rows}

    def run(pair):
        case, method = pair
        llm = build_llm(cfg, strict=True)
        # 校内代理会把推理 token 也计入输出上限。
        if llm.enabled:
            complete = llm.complete
            llm.complete = lambda messages, temperature=None, max_tokens=None: complete(messages, temperature, 4096)
        try:
            return evaluate(case, method, args.budget, corpus, schema, llm, data["today"])
        except RuntimeError as exc:
            print(case["id"], method, exc, flush=True)
            return None

    jobs = [(c, m) for c in cases for m in methods if (c["id"], m) not in done]
    with ThreadPoolExecutor(max_workers=6) as pool, out.open("a" if rows else "w", encoding="utf-8-sig", newline="") as file:
        writer = None
        for row in pool.map(run, jobs):
            if not row:
                continue
            if writer is None:
                writer = csv.DictWriter(file, fieldnames=row.keys())
            if not rows:
                writer.writeheader()
            writer.writerow(row)
            file.flush()
            rows.append(row)
            if len(rows) % len(methods) == 0:
                print(row["case"], "done", flush=True)
    print(f"method         questions  coverage@{args.budget}")
    for method in methods:
        group = [r for r in rows if r["method"] == method]
        if group:
            coverage = mean(float(r[f"coverage@{args.budget}"]) for r in group)
            print(f"{method:14} {mean(float(r['questions']) for r in group):8.2f}  {coverage:9.1%} n={len(group)}")


if __name__ == "__main__":
    main()
