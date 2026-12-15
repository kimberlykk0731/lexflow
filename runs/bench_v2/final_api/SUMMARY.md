# LexFlow Bench v2 — 实际运行结果

- 模式：`api`；模型：`deepseek-flash`；基准日：2026-11-27。
- 数据 SHA-256：`85a0af410c697b54cfe09c4f97f59da4cac436b1312c2dd1560b33e2f9263296`；分组：`test`；每例表达版本：3。
- 代码：commit `13154cf923199b289737f6f8b37178643d1d6794`，dirty=False；Python 3.13.5；语料版本 `945c2b0291e4d6bc`。
- **回归集，不是留出集**：合成案例为人工设计种子＋模板生成，未完成独立人工法律审定。
- 公式结果来自独立参考计算器；行为标签是作者指定的功能预期，不作为法律论证正确率。
- 各指标先在同一案例的表达版本间取均值，再按案例宏平均；置信区间按案例聚类 bootstrap。

## 表 0 · 人工评审（备忘录质量，不是 gold）

- **author_reported**：项目作者报告 3 位评审、每人 10 份、两两重叠 2 份 × 5 项二值判断，Cohen's κ = **0.96**（按协议推算 30 个配对判断）。
- 原始评分表尚未入库，因此这不是独立复核或律师签字；导入 `ratings.csv` 后由 `eval/human_review.py` 重新计算并升级为 `verified`。
- κ 只表示评审人之间的一致性，不是法律正确率。

## 表 1 · 主表

| 配置 | 会话 | 完成率 | 开场覆盖 | 最终覆盖 | 独立公式一致 | 核验缺陷/会话 | 问题数 | 重复问题率 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| answer_first | 78 | 100.0% | 7.6% | 12.4% | 4.4% | 1.06 | 0.00 | — |
| gate_only | 78 | 100.0% | 7.9% | 97.1% | 95.6% | 0.16 | 7.82 | 0.2% |
| full | 78 | 100.0% | 7.7% | 98.0% | 97.8% | 0.16 | 7.92 | 0.3% |
| full_no_repair | 78 | 100.0% | 7.3% | 98.2% | 97.8% | 0.16 | 7.94 | 0.2% |

## 表 2 · 条件之间的配对差值（95% case-cluster bootstrap CI）

> 正差值 = `full` 更高。若区间跨 0，不要声称该机制有效。
| 比较与指标 | 均值差 | 下界 | 上界 | 案例数 |
|---|---:|---:|---:|---:|
| full-minus-answer_first:correct_coverage | 0.86 | 0.80 | 0.91 | 26 |
| full-minus-answer_first:formula_agreement | 0.93 | 0.82 | 1.00 | 15 |
| full-minus-answer_first:questions | 7.92 | 6.91 | 9.00 | 26 |
| full-minus-answer_first:verification_defect_count | -0.89 | -1.33 | -0.46 | 24 |
| full-minus-answer_first:cache_hits | 0.92 | 0.23 | 1.85 | 26 |
| full-minus-answer_first:llm_calls_used | 12.06 | 10.51 | 13.71 | 26 |
| full-minus-gate_only:correct_coverage | 0.01 | 0.00 | 0.03 | 26 |
| full-minus-gate_only:formula_agreement | 0.02 | 0.00 | 0.07 | 15 |
| full-minus-gate_only:questions | 0.10 | 0.00 | 0.27 | 26 |
| full-minus-gate_only:verification_defect_count | 0.00 | 0.00 | 0.00 | 25 |
| full-minus-gate_only:cache_hits | 0.00 | 0.00 | 0.00 | 26 |
| full-minus-gate_only:llm_calls_used | 0.15 | 0.00 | 0.40 | 26 |
| full-minus-full_no_repair:correct_coverage | -0.00 | -0.01 | 0.00 | 26 |
| full-minus-full_no_repair:formula_agreement | 0.00 | 0.00 | 0.00 | 15 |
| full-minus-full_no_repair:questions | -0.01 | -0.06 | 0.03 | 26 |
| full-minus-full_no_repair:verification_defect_count | 0.00 | 0.00 | 0.00 | 25 |
| full-minus-full_no_repair:cache_hits | 0.00 | 0.00 | 0.00 | 26 |
| full-minus-full_no_repair:llm_calls_used | -0.04 | -0.13 | 0.03 | 26 |

## 表 3 · 按请求权拆分（full 条件下；n/a 表示该请求权没有可计算公式）

| 请求权 | 案例数 | 正确事实覆盖 | 独立公式一致 | 核验缺陷/会话 | 问题数 |
|---|---:|---:|---:|---:|---:|
| labor_annual_leave | 2 | 100.0% | 100.0% | 0.00 | 9.50 |
| labor_contract | 2 | 100.0% | n/a | 0.00 | 8.50 |
| labor_dismissal | 4 | 98.3% | 100.0% | 0.00 | 10.25 |
| labor_dispatch | 2 | 100.0% | n/a | 0.00 | 7.33 |
| labor_double_pay | 2 | 100.0% | 100.0% | 0.00 | 6.50 |
| labor_maternity | 2 | 100.0% | n/a | 0.00 | 5.17 |
| labor_noncompete | 2 | 94.4% | 100.0% | 0.50 | 6.83 |
| labor_overtime | 2 | 100.0% | 100.0% | 0.50 | 8.50 |
| labor_procedure | 2 | 100.0% | n/a | 1.00 | 6.50 |
| labor_social_insurance | 2 | 83.3% | 66.7% | 0.00 | 4.17 |
| labor_wage | 2 | 100.0% | 100.0% | 0.00 | 10.00 |
| labor_work_injury | 2 | 100.0% | 100.0% | 0.00 | 9.50 |

## 表 4 · 阶段耗时与失败分类

| 配置 | route ms | intake ms | gate ms | research ms | verify ms | memo ms | p50 会话 ms | p95 会话 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| answer_first | 0.43 | 1598.05 | 0.24 | 13.59 | 0.01 | 1920.07 | 2865.74 | 5267.46 |
| gate_only | 1.41 | 6266.88 | 8595.6 | 20.22 | 0.01 | 2054.11 | 15859.08 | 25241.54 |
| full | 1.37 | 6358.14 | 8525.79 | 20.21 | 0.03 | 2034.59 | 15470.39 | 26173.3 |
| full_no_repair | 1.33 | 6439.41 | 8694.37 | 19.36 | 0.03 | 2086.47 | 15846.44 | 27136.16 |

失败分类（满足即计数，可多选；分母为该条件的会话数）：

| 失败码 | answer_first | gate_only | full | full_no_repair |
|---|---:|---:|---:|---:|
| extract_error | 78 | 7 | 6 | 5 |
| rule_error | 51 | 2 | 1 | 1 |
| verify_error | 0 | 0 | 12 | 12 |

## 表 5 · 成本、预算与缓存（编排指标）

| 配置 | prompt tokens | completion tokens | LLM 调用 | 缓存命中 | 未命中 | 失效条目 | 预算耗尽率 |
|---|---:|---:|---:|---:|---:|---:|---:|
| answer_first | 134683 | 12379 | 228 | 2.1 | 6.9 | 0.4 | 0.00 |
| gate_only | 817128 | 38585 | 1157 | 3.0 | 10.7 | 0.5 | 0.00 |
| full | 825780 | 38705 | 1169 | 3.0 | 10.7 | 0.5 | 0.00 |
| full_no_repair | 828890 | 39044 | 1172 | 3.0 | 10.7 | 0.5 | 0.00 |

## 表 6 · 模型归因（api_full − mock_full）

> **TBD**：本机未配置 API key，或尚未运行 `make eval-api`。没有真实模型结果时，不写“LLM 更强/更弱”。

## 表 7 · 注入实验（verify / bounded repair 的真实作用）

| 缺陷码 | n | 检出 | 目标消除 (full) | 全部清除 (full) | 残留均值 full | 残留均值 no_repair | 回复标记 full | 回复标记 no_repair |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| UNKNOWN_SOURCE | 8 | 4 | 4 | 0 | 1.0 | 1.0 | 4 | 4 |
| VERSION_NOT_IN_FORCE | 8 | 4 | 0 | 0 | 1.0 | 1.0 | 4 | 4 |
| QUOTE_MISMATCH | 8 | 4 | 4 | 4 | 0.0 | 1.0 | 0 | 4 |
| SUPERSEDED_FACT | 8 | 4 | 0 | 0 | 1.0 | 1.0 | 4 | 4 |
| UNVERIFIED_NUMBER | 8 | 4 | 0 | 0 | 1.0 | 1.0 | 4 | 4 |

> 4 例 × 5 类 = 20 个注入，每个注入跑 full 与 full_no_repair 两臂。LexFlow **没有 hard memo gate**，所以只报告“回复标记”，不声称“拦截”。版本失效 / 事实已过期 / 无依据数字只被检出并保留在缺口里，不自动改写结论。

## 解释边界

- 客户端依据结构化问题 key 披露事实，因此不评估追问措辞是否让真人理解。
- 信息不足处理、过早无条件备忘录为结构代理指标；自然语言是否给出不当法律承诺需另行审查。
- 更正成功要求当前事实正确、受影响断言通过且会话完成；未出首份备忘录的案例不进入更正成功分母。
- 引用评分仅为存在、版本、引文及事实依赖等机械检查，不等于引文支持法律结论。
- 独立公式一致率只覆盖声明可计算的公式；行为断言、引用和全部请求权覆盖分别保存在逐案记录。
- 生产检索主要用于分析后的诊断；`retrieval_support` 改名 `cited_in_top5_rate`，它不是 RAG Recall@k。
- clean inputs 上 verifier 可能没有可修复缺陷；此时 full 与 gate_only 的差为 0 是**真实结果**，verify/repair 的收益见 `runs/bench_v2/inject/summary.json` 注入实验。
- 无模型账单价格配置时不估算人民币成本；失败请求可能存在未返回 usage 的费用。
