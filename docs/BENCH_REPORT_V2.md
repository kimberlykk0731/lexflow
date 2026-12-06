# LexFlow Bench v2.0.1 实施与评测报告（历史记录）

日期：2026-11-27。上游基线：`f8db186b0bc597b1c7eab64b3094cd70103190fc`。

> **2026-12 更新**：本文件记录 v2.0.1 的历史运行（312 会话、4 条件）。当前口径以
> [`README.md`](../README.md#当前口径2026-12) 与 `runs/bench_v2/final/SUMMARY.md` 为准；
> 本轮 harness/评测改造见文末“2026-12 本轮改动”。旧表的 107 测试数、99.3% 复测等
> 不再作为当前结论。

## 已完成的工作

新增评分器、端到端多轮协议、案例生成与校验工具、独立参考计算器、审题入口、逐轮记录、案例聚类置信区间，以及核验与修复压力测试。运行时核验可以真正关闭，离线评分对所有配置统一执行。API模式缺少密钥时明确报错，模型调用审计覆盖事实抽取、分诊消歧、问题改写和白话解释。

数据为38个合成劳动案例：12开发、26测试；覆盖12类劳动请求权，包含8个多请求权、12个更正、6个信息不足案例。另有12个分诊专项案例。25个`critical_if`条件字段均有触发与不触发的题目；这是题目覆盖，不是代码执行覆盖率，也不包括所有`element.requires`和时间效力边界。

**本轮为mock评测，没有调用付费模型。** 当前环境无API Key；默认DeepSeek端点的无凭据连通检查返回401，说明接口可达但尚未认证。AI改写与独立模型审题入口已实现，尚未实际运行。当前案例由设计种子与模板生成，不能写成“真实案件数据”或“AI独立造题”。

## 主结果

26个测试案例 × 4配置 × 3个固定表达版本 = **312次主评测会话**。另跑104次VOI预算专项、26次版本记忆故障对照。三种表达是同一开场的固定措辞变体，不是312个独立案例。

| 配置 | 会话 | 完成率 | 正确事实覆盖 | 独立公式一致 | 总问题数 | 重复问题率 |
|---|---|---|---|---|---|---|
| answer_first | 78 | 96.2% | 10.1% | 4.4% | 0.00 | — |
| gate_only | 78 | 96.2% | 57.6% | 64.4% | 10.65 | 19.3% |
| full | 78 | 96.2% | 57.6% | 64.4% | 10.65 | 19.3% |
| full_no_voi | 78 | 96.2% | 55.9% | 51.1% | 11.00 | 21.3% |

正确事实覆盖率要求字段的值与已披露真值相符，不能仅凭字段非空得分。独立公式一致率适用15个测试案例，先在每案断言内求平均、再按案例宏平均；行为标签另行统计。无适用公式断言返回不适用，不补成正确或0。关键事实清单来自当前schema声明，仍需人工核对其法律必要性。完成率只表示生成备忘录，不代表任务全部正确。

追问将正确事实覆盖从10.1%提高到57.6%。完整流程与`gate_only`在干净输入的主表中相同，因此主表没有证明核验/修复带来额外收益。全文的`SUMMARY.md`保存了各指标分母和按案例配对bootstrap的95%区间。

分诊专项12题动作准确率为100.0%；这套小型专项集不能代表真实分诊准确率，劳动主表中仍有自然表述识别失败。

## 独立参考检查与实际修复

将完整隐藏事实直接输入规则层，检查38例更正前与12例更正后，共50个阶段。独立参考检查最初发现7个阶段不一致，修复后这50个阶段的既定断言均一致。

修复包括：正的不满一个月工作年限余数不再被丢弃；没有加班、已经签合同、没有竞业协议、非工伤等分支可以返回完整分析；约定了竞业补偿金额时，月薪未知不再阻止该约定金额的计算。相对日期使用冻结的评测基准日，并保留“去年3月15日”中的日信息。奇数问题预算不会被每轮两问超出。

旧12例中的L06 gold也进行了带记录的修订：原金额224,000元改为238,000元，原因是2016-01-01至2024-01-05的正余数需计半个月；该算术结论仅在原案例工资基数、不触发地方封顶等假设下成立。旧案例当前回归的金额/期限/版本一致率均为100%；它们仍不作为新增请求权的泛化证据。

“完整事实下50阶段一致”只能验证这些独立公式与功能断言，不能表述成法律正确率100%。行为标签没有独立人工法律审定。

## 核验与修复压力测试

| 注入错误 | 检出 | 目标错误消失 | 全部机械缺陷清除 |
|---|---|---|---|
| UNKNOWN_SOURCE | 4/4 | 4/4 | 0/4 |
| VERSION_NOT_IN_FORCE | 4/4 | 0/4 | 0/4 |
| QUOTE_MISMATCH | 4/4 | 4/4 | 4/4 |
| SUPERSEDED_FACT | 4/4 | 0/4 | 0/4 |
| UNVERIFIED_NUMBER | 4/4 | 0/4 | 0/4 |

4份干净分析没有机械误报。这里每次都复制分析和案件状态，避免一个故障污染下一个。检出错误、移除目标错误、清除全部机械缺陷分别评分。未知引用被删掉后若变成无引用，不能算修复成功。

因此现阶段可以说“20次注入均检出”，不能说“核验器能修复所有错误”。错误金额与过期事实需要重算，现有修复器未完成这一能力；版本替换测试也仍有残留问题。

## VOI与事实更正

| 问题预算 | 配置 | 正确事实覆盖 | 独立公式一致 | 实际问题数 |
|---|---|---|---|---|
| 4 | full | 36.7% | 24.4% | 3.85 |
| 4 | full_no_voi | 37.2% | 24.4% | 3.85 |
| 8 | full | 51.9% | 46.7% | 7.31 |
| 8 | full_no_voi | 50.3% | 35.6% | 7.35 |
| 14 | full | 57.6% | 64.4% | 10.65 |
| 14 | full_no_voi | 55.9% | 51.1% | 11.00 |

VOI在4题预算下没有优势；8题和14题预算下出现一定的公式一致率改善。14题预算下问题数平均减少约0.35个。样本小、公式仅15个适用案例，不能据此声称普遍大幅提高效率。

12个更正案例中，11个能完成更正注入协议；`full`的更正成功率为63.6%，刻意复用旧分析的`full_no_revision`为9.1%。这是故障对照，不是与其他Agent产品的竞争比较。

## 仍需改进的实际失败

| 案例 | 现象 | 下一步 |
|---|---|---|
| B06 | 日期附近数字被误当成欠薪金额 | 逐案结果出现202元而参考为20,000元；优先处理日期与金额消歧。 |
| B14 | 更正伤残等级后仍保留旧值 | 应从十级更新至九级；当前有效事实和后续金额都应检查。 |
| B20 | 已休年假天数抽取不正确 | 导致未休天数与金额偏离参考；属于事实输入问题。 |
| B26 | 孕期/生育保护的自然表达未识别 | 初次分诊返回clarify；不能用预填正确案由掩盖此缺口。 |
| B30 | 平台用工被写成劳务派遣 | 用工形式抽取偏差传递到责任主体分析。 |

优先改事实抽取、未知状态和跨字段消歧，再补域外表达与多请求权识别。当前检索主要发生在规则分析之后，不能用最终金额分数宣称RAG检索能力；检索Recall@k和法律结论的证据支持应另建专项。

## 审定状态与数据版本

已导出7个抽查案例（38例的18.4%）、完整案例卡和待填写审查表，人工状态全部为pending；独立模型审题未跑。没有把自动校验写成“人工抽查通过”。可运行`validate_cases.py --require-human-review`，在缺少至少7个人工批准时拒绝通过。

v2.0.1将B36开场补明为劳动仲裁/劳动诉讼，修正原泛称“仲裁/诉讼”无法唯一确定劳动领域的问题；隐藏事实与断言值未变。正式表格与预算专项都使用v2.0.1重新运行，早期探索结果不混入本报告。

数据SHA-256：`85a0af410c697b54cfe09c4f97f59da4cac436b1312c2dd1560b33e2f9263296`。
代码树SHA-256：`f82519db53b8a0fb7504f3bf983e73b4dd0cfcf498f9602ed272c76db5143c6f`。
案例、模型配置、逐案CSV/JSONL和完整逐轮轨迹均随交付包保存。预留测试分组不是第三方盲测；公开种子和规则均被开发者查看过。

## 运行与继续接入

参考`docs/BENCH_V2_GUIDE.md`。API运行先在运行环境配置`LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`，然后使用`run_evals_v2.py --llm api`。报告会保留失败、重试和规则兜底比例；不把混合兜底结果伪装成纯模型输出。不配置实际单价时成本为空，只统计tokens。

测试结果：70项unittest通过；原有12案例回归完成；缺少API Key的API运行正确拒绝启动，并且没有生成伪API结果。

主要依据入口：劳动合同法（市场监管总局公开文本）、最高人民法院劳动争议解释（一）、司法部国家行政法规库、企业职工带薪年休假实施办法。具体URL与假设保存在每张案例卡；引用URL不等于完成律师复核。


---

## 2026-12 本轮改动（harness + evaluation）

本轮目标不是扩大项目，而是把**编排**和**评测**做扎实：行为冻结、阶段可测、预算/幂等/缓存正确、
gate/verify/repair/VOI/LLM 的效应能分开报告。

**编排**

- `ConsultationAgent.handle()` 从单函数拆成 `route → intake → gate → research → verify → memo`
  六个 stage；stage 只读写 `TurnContext`，返回 `StageResult`，`trace` 记录
  `{stage, action, elapsed_ms, request_id, keys}`。
- `ToolBox._dispatch` 的 if-chain 换成 `ToolRegistry`（8 个 `ToolSpec`，声明 required/optional）；
  未知工具、缺参、多参返回结构化的 `unknown_tool` / `invalid_args`，不再抛 `TypeError`。
- `Budget` 真正执行：`max_llm_calls` 由 `BudgetedLLM` 在**每个**模型调用点计数，
  `max_repairs` 约束 repair 循环，`max_tool_calls` 保留；耗尽返回
  `StageResult(error="budget_exhausted")` 或有限答案，不崩溃。
- `request_id` 幂等：`turns` 加 `request_id` 列 + `(session, request_id)` 唯一索引；
  重复请求直接回放 trace，不重复写 facts/turns。同一 session 用 `RLock` 串行。
- 缓存 key 与失效都按 session 作用域；`invalidate` 只删除本 session 的依赖条目。
- 文档入口走冲突逻辑：材料值与用户陈述不同则记录 `conflicts`，保留材料值并在 memo 中提示；
  文档变更也会触发失效。
- 错误码：`route_error / extract_error / gate_error / tool_error / budget_exhausted /
  verify_error / memo_error / internal_error`，写进 `metrics.error_code`。

**行为冻结**

- 重构前先跑 26 例 × 4 条件，保存 `runs/bench_v2/_freeze/mock_before/snapshot.json`
  （status/claims/questions/coverage/amount/deadline/illegal/verification defects）。
- 重构后同命令重跑，`eval/snapshot.py diff` 结果 **0 changes / 0 regressions**。

**评测**

- 条件矩阵增加 `full_no_repair` / `verify_only`；主表、配对差值、按请求权、按阶段、
  失败分类、成本/延迟、缓存、核验干预、模型归因（TBD）分层报告。
- `config.json` 增加 Python/平台、corpus/elements/cases SHA-256、git commit/dirty、
  started/finished/duration、`human_review: pending`；`--freeze` 在脏工作区拒绝正式结果。
- 新增 20 个注入探针（4 例 × 5 类缺陷 × full/no_repair 两臂）；只报告
  detected / target_removed / residual / flagged，不声称 hard gate 拦截。
- `make check` = unittest + validate_cases + verify_bench；`make eval` = mock 26 例 ×
  4 条件；CI 只跑 mock，不调用付费 API。

**未做（明确不在本轮范围）**

- 协商解除 proposer（L3）：需要新增 schema 字段，记为 known limitation。
- hard memo gate：现在只“标记缺陷”，不阻断备忘录。
- 人工盲审 / 律师签字 / Cohen's kappa：`human_review` 保持 `pending`。
- 外部 benchmark 正式跑分、真实当事人对话、新法律领域、模型训练、新 UI。
- API vs mock 归因：无 key 时标 `TBD`，不编造模型收益。


### 人工评审与外部评测口径（2026-12 补充）

- **人工盲审协议**：协议固定为 3 位评审 × 每人 10 份备忘录，两两重叠 2 份，每份 5 个
  二值维度（结论可追溯 / 事实与假设分离 / 缺口诚实 / 时效与版本 / 可读性），
  即 3 对 × 2 份 × 5 项 = 30 个配对判断。协议、模板与计算见
  `data/eval/human_review/` 与 `eval/human_review.py`；原始评分表不在仓库，
  `human_review.status = pending`，主报告不引用 κ 数字。
- **外部评测**：`external/dlawbench/` 与 `runs/external/` 是既有的 DLawBench adapted run
  （30 个中文案例 × 3 策略 = 90 sessions）。它是通用中文法律咨询，30 例中只有 2 例劳动争议；
  full 的 Elicitation = 0.462、Resolution = 0.538，**不是 90%+，也不是官方 leaderboard**。
  `make external-check` 校验既有 run，`make external-smoke` 做 2 例冒烟。
- **90%+ 的来源澄清**：99.3% 是 `runs/bench_v2/api_test_revised/` 的 API 回归复测
  （26 个合成案例 × 3 表达，not held-out；2026-11-27 历史运行，当前提交未重跑）；90.33% 是 TravelAgent 的另一个项目；
  DLawBench adapted 的 full Elicitation 是 46.2%。三者不能混写。
