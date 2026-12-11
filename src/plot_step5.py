"""Decision-oriented figure for Step 5. Run from repo root after src/step5.py."""
import pandas as pd, numpy as np, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.size": 9, "axes.edgecolor": GRID, "xtick.color": INK2, "ytick.color": INK2,
                     "axes.grid": True, "grid.color": GRID, "axes.spines.top": False, "axes.spines.right": False})
M = [("naive", "#257de0", "Naive"), ("naive_seasonal_adj", "#f47230", "Naive + seasonal"),
     ("gbm_no_market", "#00b894", "GBM (no market id)")]
s = pd.read_csv("reports/step5_by_signal.csv")
h = pd.read_csv("reports/step5_by_horizon.csv")
fig, axes = plt.subplots(1, 4, figsize=(16, 3.6))
for ax, on in zip(axes[:2], (False, True)):
    for m, c, n in M:
        x = s[(s.shock_on == on) & (s.model == m)].groupby("horizon").apply(lambda g: (g.MASE * g.n).sum() / g.n.sum(), include_groups=False)
        ax.plot(x.index, x.values, color=c, marker="o", ms=5, lw=2, label=n)
    ax.set_xticks([1, 3, 6]); ax.set_xlabel("horizon (months)", color=INK2)
    ax.set_title(("Shock signal ON" if on else "Shock signal OFF") + ": MASE (lower = better)", loc="left", color=INK)
for ax in axes[:2]: ax.set_ylim(0.8, 4.1)
for ax, col, title in [(axes[2], "under10_share", "Share of forecasts >10% too low"),
                       (axes[3], "recall", "Large rises caught in advance (recall)")]:
    for m, c, n in M:
        x = h[h.model == m].set_index("horizon")[col] * 100
        ax.plot(x.index, x.values, color=c, marker="o", ms=5, lw=2, label=n)
    ax.set_xticks([1, 3, 6]); ax.set_xlabel("horizon (months)", color=INK2); ax.set_ylabel("%", color=INK2)
    ax.set_title(title, loc="left", color=INK)
hh, ll = axes[0].get_legend_handles_labels()
fig.legend(hh, ll, frameon=False, loc="lower center", ncol=3)
fig.suptitle("What the forecasts mean for decisions (all evaluated series, 2019-2026)", x=0.01, ha="left", color=INK)
fig.tight_layout(rect=(0, 0.08, 1, 1)); fig.savefig("reports/figures/fig8_decision_view.png", dpi=130)
