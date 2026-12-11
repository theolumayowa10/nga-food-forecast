"""Figure for Step 3 baselines. Run from repo root after src/backtest.py."""
import pandas as pd, matplotlib, matplotlib.ticker
matplotlib.use("Agg")
import matplotlib.pyplot as plt
d = pd.read_csv("reports/step3_by_period.csv")
COL = {"naive": "#257de0", "seasonal_naive": "#f47230", "naive_seasonal_adj": "#00b894"}
LAB = {"naive": "Naive", "seasonal_naive": "Seasonal naive", "naive_seasonal_adj": "Naive + seasonal factors"}
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.size": 9, "axes.edgecolor": GRID, "xtick.color": INK2, "ytick.color": INK2,
                     "axes.grid": True, "grid.color": GRID, "axes.spines.top": False, "axes.spines.right": False})
rows = [("market", c) for c in ["rice", "beans", "yam", "maize", "garri"]] + [("aggregate", "maize"), ("aggregate", "garri")]
periods = ["pre-shock", "shock", "post-shock"]
fig, axes = plt.subplots(len(periods), len(rows), figsize=(16, 7), sharey="row", sharex=True)
for i, per in enumerate(periods):
    for j, (lvl, c) in enumerate(rows):
        ax = axes[i, j]
        x = d[(d.level == lvl) & (d.commodity == c) & (d.period == per)]
        for m in COL:
            v = x[x.model == m].sort_values("horizon")
            ax.plot(v.horizon, v.MASE, color=COL[m], marker="o", ms=5, lw=2, label=LAB[m])
        ax.set_xticks([1, 3, 6])
        if i == 0: ax.set_title(f"{c} ({'zones' if lvl == 'aggregate' else 'markets'})", loc="left", color=INK)
        if j == 0: ax.set_ylabel(f"{per}\nMASE (log scale)", color=INK2)
        ax.set_yscale("log")
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}"))
        ax.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
        if i == len(periods) - 1: ax.set_xlabel("horizon (months)", color=INK2)
h, l = axes[0, 0].get_legend_handles_labels()
fig.legend(h, l, frameon=False, loc="lower center", ncol=3)
fig.suptitle("Baseline MASE by horizon and period (lower is better; scale = one-step naive error in training data)", x=0.01, ha="left", color=INK)
fig.tight_layout(rect=(0, 0.05, 1, 1)); fig.savefig("reports/figures/fig5_baselines_mase.png", dpi=130)
