# LexFlow — 先问再答的劳动争议咨询 Agent

**补充实验** · [英文报告与图表](report/Question_Selection_Supplement.md) · [六组汇总](runs/quick_baselines_summary.csv) · [156 条逐例结果](runs/quick_baselines_api.csv) · [矢量图 PDF](report/figures/quick_baselines.pdf)

在 26 个脚本案例中，每例最多追问 8 个问题，LexFlow 的关键事实披露覆盖率为 90.96%，DeepSeek 为 78.23%。关闭 VOI 后，LexFlow 为 90.80%。该指标只衡量追问获得的信息。

一个面向**劳动争议咨询**（不是法条检索）的确定性编排 Agent：先判断“现有事实够不够下结论”，
缺关键事实就追问；事实齐备后用规则层算金额与期限、按案发日选法条版本、生成带引用与信息缺口的
备忘录；当事人更正事实后重算，而不是沿用旧结论。LLM 只负责抽取、分诊消歧、追问措辞和白话解释，
法律结论、引用与算术由确定性代码给出。

> 课程项目 / 个人作品。输出不构成法律意见；引用请以[国家法律法规数据库](https://flk.npc.gov.cn/)为准。
> **评测口径：26 例回归集，不是留出集；备忘录盲审为作者报告（κ=0.96，原始评分表不在仓库）。**

---

## 当前口径（2026-12）

三个数字：

- **26** 个测试案例 × 4 个条件 = **104** 次 mock 会话（12 个开发案例不进入主表）；
- **6** 个可单测的 stage（route → intake → gate → research → verify → memo），8 个声明式 tool；
- **5** 类机械缺陷 × 4 例 × 2 臂 = **20** 个注入探针，全部被核验器检出。

主表（mock 模式，test split，1 次表达版本，`runs/bench_v2/final/SUMMARY.md`）：

| 条件 | 会话 | 完成率 | 开场覆盖 | 最终覆盖 | 独立公式一致 | 核验缺陷/会话 | 问题数 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `answer_first`（不问直接答） | 26 | 100.0% | 6.6% | 11.8% | 4.4% | 0.96 | 0.00 |
| `gate_only`（只问不核验） | 26 | 100.0% | 6.6% | 65.5% | 71.1% | 0.27 | 8.96 |
| `full`（问 + 核验 + 修复） | 26 | 100.0% | 6.6% | 65.5% | 71.1% | 0.27 | 8.96 |
| `full_no_repair`（问 + 核验） | 26 | 100.0% | 6.6% | 65.5% | 71.1% | 0.27 | 8.96 |

怎么读这张表：

- 开场只覆盖 **6.6%** 的关键事实；门控追问把它抬到 **65.5%**（`full` − `answer_first` 配对差
  0.54，95% CI [0.47, 0.60]），独立公式一致率从 **4.4% → 71.1%**（+0.67，CI [0.42, 0.89]）。
- **`full` 与 `gate_only` 在主表上相同**，这不是 bug：mock 的 26 个干净输入没有可修复缺陷。
  verify/repair 的真实作用见[注入实验](#注入实验verifyrepair-到底修了什么)，不靠主表编故事。
- 65.5% 是回归集上的事实覆盖，不是泛化准确率，也不是“法律正确率”。

---

## 它解决什么问题

大多数法律问答直接对问题生成答案。LexFlow 先做三件事：

1. **分诊不默认**：劳动 / 交通侵权 / 其他领域 / 不确定；不把未知硬塞进默认案由。
2. **要件树门控**：`请求权 → 要件 → 要件事实 → 证据`；分支条件不满足就不问
   （例如主动辞职不再问工会和 2N，改问是否属于第 38 条被迫解除）。
3. **可核验产出**：引用存在、版本在案发日有效、引文对得上、金额等于计算值、事实未被更正。

这使“要不要继续问”“哪条法条”“金额多少”都可复现、可归因；LLM 的失败也只会退化为规则抽取或
白话解释，不会改写结论。

---

## 编排：6 个显式 stage

```python
ctx = self._begin(...)
for name, stage in (
    ("route", self._stage_route),          # 分诊 + 会话/请求权
    ("intake", self._stage_intake),        # 抽取 + 事实版本 + 文档冲突 + 缓存失效
    ("gate", self._stage_gate),            # 要件覆盖 + VOI + 下一问
    ("research", self._stage_research),    # tool 调用、法条、规则分析、检索诊断
    ("verify", self._stage_verify),        # 机械核验 + 有界 repair
    ("memo", self._stage_memo),            # 备忘录 + 白话解释
):
    result = stage(ctx)
    if result.action != "proceed":
        return self._finish(ctx, result)
```

- 每个 stage 只读写 `TurnContext`，返回 `StageResult(action, reply, payload, error)`；
  `action` 取值 `proceed | asked | answered | clarify | out_of_scope | explained | error`。
- `trace` 每个 stage 记录 `{stage, action, elapsed_ms, request_id, keys}`，评测可直接做阶段归因。
- stage 内部复用原规则层，没有重写法律逻辑。

**行为冻结**：重构前先拍 26 例快照，重构后同命令重跑，`eval/snapshot.py diff` 为
**0 changes / 0 regressions**（`runs/bench_v2/_freeze/`）。

---

## Harness 契约

| 机制 | 实现 | 对应的测试 |
|---|---|---|
| 工具声明式注册 | `ToolRegistry` + 8 个 `ToolSpec`；启动校验重名/参数；调用前校验 required/optional | `test_harness_contract.py` |
| 结构化错误 | `ToolError(code, tool)`；`StageError(code, stage)`；`metrics.error_code` | 同上 |
| 预算硬执行 | `BudgetedLLM` 在抽取/分诊/改写/解释每个调用点计数；`max_repairs` 约束 repair 循环；`max_tool_calls` 保留 | `test_max_llm_calls...` / `test_max_repairs_zero...` |
| 幂等 | `handle(..., request_id=...)`；`turns.request_id` + `(session, request_id)` 唯一索引；重复请求回放 trace，不重复写 facts/turns | `test_idempotency.py` |
| 会话隔离 | 同一 session `RLock` 串行；不同 session 可并行；SQLite 访问加锁 | 并发 4 session × 5 轮 |
| 缓存作用域 | `cache_key` 含 session；`invalidate` 只删本 session 依赖项；`cache_get` 校验 session | `test_session_cache_isolation` |
| 文档冲突 | 材料值与用户陈述不同 → `TurnResult.conflicts`，保留材料值，memo 标注“事实冲突” | `test_document_conflict...` |
| 枚举校验 | 未知 enum 返回 `None` 并丢弃（不再转成最后一个选项），记录 `normalization_rejected` | `test_unknown_enum_is_dropped...` |
| 错误分类 | `route_error / extract_error / gate_error / tool_error / budget_exhausted / verify_error / memo_error / internal_error` | 注入 verifier 崩溃 → `verify_error` |

预算耗尽时返回明确错误（或“有限答案 + 信息缺口”），不会静默降级、不会无限重试。

---

## 评测设计

### 条件矩阵

| 条件 | gate | verify | repair | 用途 |
|---|---|---|---|---|
| `answer_first` | ✗ | ✗ | ✗ | 不问直接答的基线 |
| `gate_only` | ✓ | ✗ | ✗ | 追问的效应 |
| `full_no_repair` | ✓ | ✓ | ✗ | 核验但不修 |
| `full` | ✓ | ✓ | ✓ | 完整流程 |
| `full_no_voi` / `full_no_revision` | 用于消融 | | | 主表外 |

`full - gate_only` 报告 verify+repair 的总效应，`full - full_no_repair` 报告 repair 的增量；
区间跨 0 就不声称有效。

### 指标（全部带分母）

主表 + 5 张分层表：按请求权、按 stage 耗时、失败分类、成本/预算/缓存、核验干预、模型归因。
每个比例都用**案例聚类 bootstrap** 95% CI；`formula_agreement` 只覆盖声明可计算的 15 个案例，
没有公式的请求权标 `n/a`，不补 0。

失败分类：`extract_error / route_error / gate_error / tool_error / rule_error / verify_error /
memo_error`，按 condition 计数；不是一串字符串匹配。

### 注入实验：verify/repair 到底修了什么

4 个案例 × 5 类缺陷 × `full` / `full_no_repair` 两臂：

| 缺陷码 | 检出 | 目标消除 (full) | 全部清除 (full) | 残留均值 full | 残留均值 no_repair |
|---|---:|---:|---:|---:|---:|
| `UNKNOWN_SOURCE` | 4/4 | 4/4 | 0/4 | 1.0 | 1.0 |
| `VERSION_NOT_IN_FORCE` | 4/4 | 0/4 | 0/4 | 1.0 | 1.0 |
| `QUOTE_MISMATCH` | 4/4 | 4/4 | 4/4 | 0.0 | 1.0 |
| `SUPERSEDED_FACT` | 4/4 | 0/4 | 0/4 | 1.0 | 1.0 |
| `UNVERIFIED_NUMBER` | 4/4 | 0/4 | 0/4 | 1.0 | 1.0 |

结论要说得比“20/20 检出”更窄：**引文类缺陷能自动修；版本失效、事实过期、无依据金额只能检出并
标记，需要重算。** 没有 hard memo gate，所以不声称“拦截”。

#### 人工评审（备忘录质量，不是 gold）

三位法学背景同学、每人盲审 10 份备忘录，两两重叠 2 份；每份按 5 个二值维度打分
（结论可追溯 / 事实与假设分离 / 缺口诚实 / 时效与版本 / 可读性）。
3 对评审 × 2 份重叠 × 5 项 = 30 个配对二值判断。

- **当前状态 `author_reported`**：项目作者报告 Cohen's **κ = 0.96**。
  原始三份评分表不在仓库（不是项目主体，不上传），因此这是**作者报告值**，
  不是独立复核或律师签字。
- 仓库固定了协议、模板与计算脚本：[data/eval/human_review/](data/eval/human_review/README.md)、
  [human_review.py](eval/human_review.py)。如果以后补 `ratings.csv`，
  `make human-review` 可重新计算并升级为 `verified`。
- κ 只表示评审人之间的一致性，不是法律正确率；它不进入主表的自动指标。

### 外部评测：DLawBench adapted run（不是官方榜单）

仓库保留了 [external/dlawbench](external/dlawbench/README.md) 适配层与已跑完的
[runs/external](runs/external/summary.md)：DLawBench 的 30 个中文案例 × 3 个策略，n=90。

| 策略 | Fact Coverage | Elicitation | Resolution |
|---|---:|---:|---:|
| answer_first | 0.016 | 0.008 | 0.152 |
| gate_only | 0.628 | 0.422 | 0.493 |
| full | 0.696 | 0.462 | 0.538 |

必须保留的限定：这是 **adapted run**，律师端是固定问卷模拟、judge 是确定性词面替身，
不是官方 leaderboard；DLawBench 是通用中文法律咨询，30 例中只有 **2 例劳动争议**。
**这里没有 90%+**。分领域结果见 [domain_breakdown.md](runs/external/domain_breakdown.md)。

复现：

```bash
make external-check   # 校验已跑的 90 个 session、7 个指标、哈希与 provenance
make external-smoke   # 2 例快速冒烟
make external-eval    # 重跑 30 例 × 3 策略（会覆盖 runs/external）
```

### 公开外部参照

本仓库只保留**已跑通、可复现**的外部参照：DLawBench adapted run（通用中文法律咨询，
30 例 × 3 策略，见上）。需要登录/申请、或本机没有数据的外部集不接入，也不在报告里
引用其分数。

所以“外部 benchmark”确实存在，但**之前版本没有跑出 90%+**；仓库里也没有劳动专项的
官方分数。外部效度只用已跑通的 adapted run 说事，不把 adapted 数字当 leaderboard。

### 数字口径：90%+ 到底是哪一个

| 数字 | 来源 | 真实口径 | 能不能写 |
|---|---|---|---|
| **98.0%** | `runs/bench_v2/final_api/SUMMARY.md`（deepseek-flash） | 26 个**合成回归案例** × 3 表达 × 4 条件；2026-12-15 代码提交 `13154cf` 的 matched run；`full` coverage 98.0%、formula agreement 97.8%（`gate_only` 97.1%/95.6%） | 可写，但必须带 “regression, not held-out” |
| **99.3%** | `runs/bench_v2/api_test_revised/SUMMARY.md`（deepseek-flash） | 26 个**合成回归案例** × 3 表达 × API；2026-11-27 重构前历史运行（`full_no_voi` 条件），已被代码提交 `13154cf` 的 matched run 取代；只作历史对照 | 可写，但必须标 “historical, pre-refactor”，不能写成当前结果 |
| **90.33%** | TravelAgent 仓库 | 另一个项目、另一个 domain；300/300 只有 1 次 `schedule.plan` | 不可搬到 LexFlow |
| **46.2%** | `runs/external/summary.md` | DLawBench adapted，Elicitation，n=30，模拟律师/judge | 可写，但必须带 adapted/not official |
| **65.5%** | 本 README 主表 | 26 例回归集、mock、最终事实覆盖 | 可写，但必须带 regression/not held-out |
| **κ=0.96** | 作者报告的人工盲审 | 3 评审 × 10 份，原始表不在仓库 | 可写，但必须标 author_reported |

## 可复现清单

`config.json` 记录：Python/平台、corpus/elements/cases SHA-256、`source_commit` / `source_dirty`、
起止时间与耗时、模型参数、`human_review: {status: author_reported, kappa: 0.96, raw_sheets_imported: false}`。
`--freeze` 在脏工作区拒绝正式结果；一次正式 run 只写一个新目录。

---

## 快速开始

```bash
# 核心系统零第三方依赖
make check          # 175 tests + validate_cases + verifier 注入
make eval           # 26 例 × 4 条件（mock），产出 runs/bench_v2/final/
make human-review   # 计算/读取备忘录盲审 κ（当前为 author_reported）
make external-check # 校验 DLawBench adapted run
make eval-api       # 需要 LLM_API_KEY；3 表达版本；同时生成 api−mock 配对表
make demo           # 终端演示

# 可选：文档导出 / Streamlit UI
pip install -r requirements.txt
make ui
```

```bash
# 直接调用
PYTHONPATH=src python3 -m lexflow.cli chat
PYTHONPATH=src python3 -m lexflow.cli demo --with-tort
```

**接真实模型**（任意 OpenAI-compatible 端点）：

```bash
export LEXFLOW_LLM=api
export LLM_BASE_URL=https://api.deepseek.com/v1
export LLM_API_KEY=sk-...
export LLM_MODEL=deepseek-chat
```

没有 key 时 `--llm api` 会 fail-fast，不会偷偷替换成 mock。

---

## 项目结构

```
src/lexflow/
  agent.py       6-stage pipeline、TurnContext/StageResult、预算、幂等、trace
  tools.py       ToolRegistry / ToolSpec、8 个工具、结构化错误
  memory.py      SQLite 会话状态、request_id 幂等、session 作用域缓存、锁
  elements.py    要件/枚举 schema；未知 enum 返回 None
  extract.py     LLM 抽取 + 规则回退；记录 normalization_rejected
  rules.py       确定性法律计算（金额/期限/请求权）
  verify.py      机械核验（引用/版本/引文/事实版本/金额）
  router.py      分诊与多请求权
eval/
  protocol.py    条件矩阵
  protocol_v2.py 端到端多轮协议 + stage/cache/失败归因
  metrics_v2.py  纯评分函数 + case-cluster bootstrap CI
  run_evals_v2.py  条件矩阵、主表/分层表、manifest、--freeze
  verify_bench_v2.py  5 类缺陷检测/修复断言
  inject_bench_v2.py  20 个注入探针（full / full_no_repair）
  compare_models.py   api − mock 配对归因（无 key 标 TBD）
  human_review.py     备忘录盲审：设计校验 + Cohen's κ
  snapshot.py    行为冻结快照与 diff
data/eval/human_review/  盲审协议、分配模板、评分模板、作者报告
external/dlawbench/     DLawBench adapted 适配层
tests/           175 tests（可选导出依赖缺失时 skip）
```

---

## 已知限制（不藏）

- **回归集，不是留出集**：26 例由人工设计种子 + 模板生成；主表不是泛化准确率。
- **人工盲审是作者报告**：κ=0.96 的设计与数字来自项目作者，三份原始评分表不在仓库；
  状态是 `author_reported`，不是 `verified`，也不是律师签字。
- **L3 未修**：协商解除不区分谁提出，需要新增 schema 字段，超出本轮“不加组件”的范围。
- **无 hard memo gate**：缺陷只被标记，不阻断备忘录。
- **检索只是诊断**：`cited_in_top5_rate` 不是 RAG Recall@k，生产检索在分析之后。
- **无 API 归因**：没有 key 时 api−mock 表为 `TBD`；不写“LLM 更强/更弱”。
- **外部 benchmark 未跑**：只保留已跑通的 DLawBench adapted run；需要登录/申请的数据集
  不接入，也不引用其分数。
- **不覆盖**：新法律领域、模型训练、新 UI/部署、真实当事人对话。

---

## 数据与许可

- 法条语料来自公开整理仓库；正式引用以国家法律法规数据库为准。
- 代码 MIT，见 [`LICENSE`](LICENSE)。
- 评测方法与本轮改动详见 [`docs/BENCH_REPORT_V2.md`](docs/BENCH_REPORT_V2.md) 与
  [`runs/bench_v2/final/SUMMARY.md`](runs/bench_v2/final/SUMMARY.md)。
