# 人工盲审（memo review）协议与数据

本目录把“三位法学同学盲审备忘录”的设计、原始评分表格式与 kappa 计算固定下来。
它评的是**备忘录质量**，不是案例 gold，也不进入主表的自动指标。

> 当前状态：`reported.json` 记录项目作者报告的 **κ = 0.96**（3 位评审 × 每人 10 份，
> 两两重叠 2 份 × 每份 5 项二值判断）。仓库内**尚未导入原始评分表**，因此状态是
> `author_reported`，不是 `verified`。把三份填好的评分表按 `ratings.template.csv`
> 汇总成 `ratings.csv` 后，`make human-review` 会重新计算并升级状态。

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
- `reported.json` — 作者报告的设计与 κ；原始表未入库时使用。
- `eval/human_review.py` — 读取长表 `ratings.csv`，校验设计并计算 kappa。
- `tests/test_human_review.py` — kappa 与设计校验的单测。

## 计算

```bash
# 只有作者报告，没有原始表：写出 author_reported summary
python3 eval/human_review.py --reported

# 有原始表：重新计算（会覆盖 summary 并标为 verified）
python3 eval/human_review.py --ratings data/eval/human_review/ratings.csv
```

输出 `runs/bench_v2/human_review/summary.json`，主评测的 `config.json` 会读取它。

## 报告措辞

- `verified`：可以写“三位评审、每人 10 份、两两重叠 2 份，pooled Cohen's κ = X（n=30 配对判断）”。
- `author_reported`：只能写“作者报告 κ = 0.96；原始评分表待入库”，不能写“独立复核”或“律师签字”。
- 无论哪种状态，都不能把 κ 写成“法律正确率”；κ 只表示评审人之间的一致性。
