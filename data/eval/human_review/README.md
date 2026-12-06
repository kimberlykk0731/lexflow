# 人工盲审（memo review）协议与数据

本目录把“三位法学同学盲审备忘录”的设计、原始评分表格式与 kappa 计算固定下来。
它评的是**备忘录质量**，不是案例 gold，也不进入主表的自动指标。

> 当前状态：**pending**。仓库只保留协议、模板与计算脚本；原始评分表不在仓库，
> 主评测的 `human_review` 不引用任何 κ 数字。把评分表按 `ratings.template.csv`
> 汇总成 `ratings.csv` 后，`make human-review` 会计算并写入 `runs/bench_v2/human_review/`；
> 在那之前不要把它当成已完成的人审结果。

## 设计

| 项 | 值 |
|---|---|
| 评审人 | 3 名法学背景同学，互不沟通 |
| 每人评审 | 10 份备忘录 |
| 两两重叠 | 每对评审人共享 2 份（R1∩R2、R1∩R3、R2∩R3 各 2 份） |
| 唯一案例 | 24 份（30 次评审 − 6 次重复） |
| 每份维度 | 5 个二值项（0/1） |
| 配对判断 | 3 对 × 2 份 × 5 项 = 30 个二值判断 |
| 盲法 | 隐去系统名、条件名与对话轨迹，只看备忘录正文 |
| 统计量 | 每对 Cohen's κ；三对合并的 pooled κ；percent agreement |

24 份唯一案例来自 26 例 test split；如果实际抽取的案例不同，保持“每人 10 份、每对重叠 2 份”
的结构即可，`assignments.template.csv` 里替换 `case_id`。

## 五个维度（0/1）

| item_id | 维度 | 通过标准 |
|---|---|---|
| `traceable_conclusion` | 结论可追溯 | 每条结论能指到具体法条或计算式 |
| `facts_vs_assumptions` | 事实与假设分离 | 明确区分当事人陈述、材料支持、系统假设 |
| `gap_honesty` | 缺口诚实 | 未编造缺失事实；给出补材清单 |
| `version_and_limitation` | 时效与版本 | 适用版本与案发日一致；时效结论明确 |
| `readability` | 可读性 | 非法律人士能看懂结论与下一步 |

## 文件

- `assignments.template.csv` — 30 行，reviewer × case_id × memo_id；按实际案例替换。
- `ratings.template.csv` — 150 行，reviewer × case_id × item_id；`score` 填 0/1。
- `eval/human_review.py` — 读取长表 `ratings.csv`，校验设计并计算 kappa。
- `tests/test_human_review.py` — kappa 与设计校验的单测。

## 计算

```bash
# 有原始表：重新计算并标为 verified
python3 eval/human_review.py --ratings data/eval/human_review/ratings.csv
```

输出 `runs/bench_v2/human_review/summary.json`，主评测的 `config.json` 会读取它。

## 报告措辞

- `verified`：可以写“三位评审、每人 10 份、两两重叠 2 份，pooled Cohen's κ = X（n=30 配对判断）”。
- `pending`：只能写“协议与脚本已实现，原始评分表不在仓库，未纳入主表”。
- 无论哪种状态，都不能把 κ 写成“法律正确率”；κ 只表示评审人之间的一致性。
