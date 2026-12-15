"""Rebuild the summary and two-panel figure from the saved question traces."""
import csv
from pathlib import Path
from statistics import mean

import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter

REPORT = Path(__file__).resolve().parent
RUNS = REPORT.parent / "runs"
with (RUNS / "quick_baselines_api.csv").open(encoding="utf-8-sig") as f:
    rows = list(csv.DictReader(f))
cases = sorted({r["case"] for r in rows})
styles = {
    "full": ("LexFlow", "#00685f", "o", "-"),
    "full_no_voi": ("LexFlow without VOI", "#40aa94", "o", "--"),
    "llm": ("DeepSeek", "#254fa2", "s", "-"),
    "rag": ("DeepSeek + RAG", "#8565bd", "s", "--"),
    "fixed": ("Fixed checklist", "#bf5b13", "^", "-"),
    "random": ("Random", "#6b7280", "x", ":"),
}
assert len(cases) == 26 and len(rows) == len(set((r["case"], r["method"]) for r in rows)) == 156
metrics = ["questions"] + [f"coverage@{k}" for k in range(9)]
scores = {}
with (RUNS / "quick_baselines_summary.csv").open("w", encoding="utf-8-sig", newline="") as f:
    writer = csv.writer(f)
    writer.writerow(["method", "n", *metrics])
    for m in styles:
        group = [r for r in rows if r["method"] == m]
        assert len(group) == len(cases)
        scores[m] = [round(mean(float(r[k]) for r in group), 6) for k in metrics]
        writer.writerow([m, len(group), *scores[m]])

plt.rcParams.update({"font.size": 10, "text.color": "#17283b", "axes.edgecolor": "#bcc7d2",
                     "axes.spines.top": False, "axes.spines.right": False})
fig, (a, b) = plt.subplots(2, 1, figsize=(9, 6.2), gridspec_kw={"height_ratios": [2, 1]})
fig.subplots_adjust(left=.083, right=.975, top=.91, bottom=.12, hspace=.57)
for ax in (a, b):
    ax.grid(axis="y", color="#e2e8ee", linewidth=.8)
    ax.set_axisbelow(True)
    ax.tick_params(length=0, pad=5, colors="#42536a")
a.set_title("A   Critical facts disclosed by question count", loc="left", weight="bold", pad=10)
for m, (label, color, marker, line) in styles.items():
    a.plot(range(9), scores[m][1:], label=label, color=color, marker=marker, ls=line,
           lw=2, ms=5 if line == "-" else 3.5, markerfacecolor="white" if line == "--" else color)
a.set(xlim=(-.1, 8.1), ylim=(0, 1), xticks=range(9), xlabel="Questions asked (0 = opening statement)")
a.yaxis.set_major_formatter(PercentFormatter(1))
a.legend(loc="upper left", ncol=2, frameon=False, fontsize=9, columnspacing=1)

b.set_title("B   LexFlow advantage at eight questions, by case (percentage points)",
            loc="left", weight="bold", pad=12)
values = {(r["case"], r["method"]): float(r["coverage@8"]) for r in rows}
for m, offset, label, color in [("llm", -.17, "vs DeepSeek", "#254fa2"),
                                 ("full_no_voi", .17, "vs LexFlow without VOI", "#008573")]:
    diff = [100 * (values[c, "full"] - values[c, m]) for c in cases]
    b.bar([i + offset for i in range(len(cases))], diff, width=.34, label=label, color=color)
    print(label, "mean difference", mean(diff), "excluding B37 and B38", mean(diff[:-2]))
b.axhline(0, color="#58697b", lw=.8)
b.set(xlim=(-.65, 25.65), ylim=(-17, 85), yticks=[0, 40, 80])
b.set_xticks(range(len(cases)), cases, rotation=55, fontsize=8.5)
b.legend(loc="upper left", ncol=2, frameon=False, fontsize=9)
fig.savefig(REPORT / "figures/quick_baselines.png", dpi=300)
fig.savefig(REPORT / "figures/quick_baselines.pdf")
