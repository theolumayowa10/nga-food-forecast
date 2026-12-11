"""Figures for Step 4. Run from repo root after src/run_step4.py."""
import pandas as pd, numpy as np, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.size": 9, "axes.edgecolor": GRID, "xtick.color": INK2, "ytick.color": INK2,
                     "axes.grid": True, "grid.color": GRID, "axes.spines.top": False, "axes.spines.right": False})
B = {1: "naive", 3: "naive_seasonal_adj", 6: "naive_seasonal_adj"}
ROWS = [("market", "rice"), ("market", "beans"), ("market", "yam"), ("market", "maize"), ("market", "garri"),
        ("aggregate", "maize"), ("aggregate", "garri")]
LBL = [f"{c} ({'zones' if l == 'aggregate' else 'markets'})" for l, c in ROWS]

def panel(ax, vals, colors, names):
    y = np.arange(len(ROWS))[::-1]
    ax.axvline(0, color=INK2, lw=1)
    off = np.linspace(-0.2, 0.2, len(vals))
    for v, c, n, o in zip(vals, colors, names, off):
        ax.scatter(v, y + o, s=36, color=c, label=n, zorder=3, edgecolor="white", linewidth=1)
    ax.set_yticks(y); ax.set_yticklabels(LBL)

# fig6: overall % change in MASE vs benchmark, with significance marker
s = pd.read_csv("reports/step4_significance.csv")
s = s[s.benchmark == s.horizon.map(B)]
models = [("sarima", "#f47230", "SARIMA"), ("gbm", "#257de0", "GBM"), ("gbm_no_market", "#00b894", "GBM, no market id")]
fig, axes = plt.subplots(1, 3, figsize=(13, 3.8), sharey=True, sharex=True)
for ax, h in zip(axes, (1, 3, 6)):
    vals = []
    for m, _, _ in models:
        x = s[(s.model == m) & (s.horizon == h)].set_index(["level", "commodity"])
        vals.append([x.loc[r, "pct_change"] for r in ROWS])
    panel(ax, vals, [c for _, c, _ in models], [n for _, _, n in models])
    ax.set_title(f"h = {h} vs {'naive' if h == 1 else 'naive + seasonal factors'}", loc="left", color=INK)
    ax.set_xlabel("% change in MASE (negative = better)", color=INK2)
h_, l_ = axes[0].get_legend_handles_labels()
fig.legend(h_, l_, frameon=False, loc="lower center", ncol=3)
fig.suptitle("Models vs best simple baseline, all test months 2019-2026", x=0.01, ha="left", color=INK)
fig.tight_layout(rect=(0, 0.07, 1, 1)); fig.savefig("reports/figures/fig6_models_vs_baseline.png", dpi=130); plt.close(fig)

# fig7: GBM (no market id) by period
d = pd.read_csv("reports/step4_by_period.csv")
w = d.pivot_table(index=["level", "commodity", "period", "horizon"], columns="model", values="MASE").reset_index()
w["bench"] = [r[B[r.horizon]] for _, r in w.iterrows()]
w["pct"] = (w.gbm_no_market / w.bench - 1) * 100
PC = [("pre-shock", "#257de0"), ("shock", "#f47230"), ("post-shock", "#00b894")]
fig, axes = plt.subplots(1, 3, figsize=(13, 3.8), sharey=True, sharex=True)
for ax, h in zip(axes, (1, 3, 6)):
    vals = [[w[(w.level == l) & (w.commodity == c) & (w.period == per) & (w.horizon == h)].pct.iloc[0] for l, c in ROWS] for per, _ in PC]
    panel(ax, vals, [c for _, c in PC], [p for p, _ in PC])
    ax.set_title(f"h = {h}", loc="left", color=INK); ax.set_xlabel("% change in MASE vs baseline", color=INK2)
h_, l_ = axes[0].get_legend_handles_labels()
fig.legend(h_, l_, frameon=False, loc="lower center", ncol=3)
fig.suptitle("GBM (no market id) vs best simple baseline, by period: it helps in the shock, hurts in calm periods", x=0.01, ha="left", color=INK)
fig.tight_layout(rect=(0, 0.07, 1, 1)); fig.savefig("reports/figures/fig7_gbm_by_period.png", dpi=130); plt.close(fig)
