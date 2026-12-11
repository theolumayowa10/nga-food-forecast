"""Coverage figure for Step 6. Run from repo root after src/step6.py and src/step6_aci.py."""
import pandas as pd, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.size": 9, "axes.edgecolor": GRID, "xtick.color": INK2, "ytick.color": INK2,
                     "axes.grid": True, "grid.color": GRID, "axes.spines.top": False, "axes.spines.right": False})
PC = [("pre-shock", "#257de0"), ("shock", "#f47230"), ("post-shock", "#00b894")]
a = pd.read_csv("reports/step6_by_period.csv"); a = a[(a.model == "gbm_no_market") & (a.method == "C_scaled_shock")]
b = pd.read_csv("reports/step6_adaptive_by_period.csv"); b = b[b.model == "gbm_no_market"]
fig, axes = plt.subplots(2, 2, figsize=(11, 6.4), sharex=True)
for i, (d, name) in enumerate([(a, "Pre-registered (C: scaled, shock-aware)"), (b, "Post-hoc adaptive (ACI)")]):
    for j, lvl in enumerate((0.8, 0.95)):
        ax = axes[i, j]
        ax.axhline(lvl * 100, color=INK2, lw=1, ls="--")
        for per, c in PC:
            x = d[(d.level_nom == lvl) & (d.period == per)].sort_values("horizon")
            ax.plot(x.horizon, x.coverage, color=c, marker="o", ms=5, lw=2, label=per)
        ax.set_xticks([1, 3, 6]); ax.set_ylim(50, 100)
        ax.set_title(f"{name}: nominal {int(lvl * 100)}%", loc="left", color=INK)
        if j == 0: ax.set_ylabel("actual coverage %", color=INK2)
        if i == 1: ax.set_xlabel("horizon (months)", color=INK2)
h, l = axes[0, 0].get_legend_handles_labels()
fig.legend(h, l, frameon=False, loc="lower center", ncol=3)
fig.suptitle("GBM prediction intervals: actual vs nominal coverage (dashed), by period", x=0.01, ha="left", color=INK)
fig.tight_layout(rect=(0, 0.05, 1, 1)); fig.savefig("reports/figures/fig9_interval_coverage.png", dpi=130)
