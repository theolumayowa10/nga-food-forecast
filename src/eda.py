"""Step 2 EDA on observed prices only. Run from repo root: python -I src/eda.py"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import statsmodels.formula.api as smf
from common import observed_panel

OUT = "reports"; FIG = "reports/figures"
os.makedirs(FIG, exist_ok=True)
COMS = ["rice", "maize", "beans", "garri", "yam"]
COLOR = {"rice": "#257de0", "maize": "#f47230", "beans": "#00b894", "garri": "#f2a600", "yam": "#ee7fac"}
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.size": 9, "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2,
                     "ytick.color": INK2, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
                     "axes.spines.top": False, "axes.spines.right": False, "lines.linewidth": 2})
res = {}
p = observed_panel()
p["lp"] = np.log(p.price)
mk = p[p.level == "market"].copy()

# ---------- consecutive-month log changes (observed pairs only) ----------
p = p.sort_values(["commodity", "mkt_name", "price_date"])
g = p.groupby(["commodity", "mkt_name"])
p["prev_date"] = g.price_date.shift(1); p["prev_lp"] = g.lp.shift(1)
consec = (p.price_date - p.prev_date).dt.days.between(27, 32)
ch = p[consec].copy(); ch["dlp"] = ch.lp - ch.prev_lp
ch["year"] = ch.price_date.dt.year; ch["month"] = ch.price_date.dt.month
# 12-month changes
key = p.set_index(["commodity", "mkt_name", "price_date"]).lp
lag12 = key.copy(); lag12.index = lag12.index.set_levels(lag12.index.levels[2] + pd.DateOffset(months=12), level=2)
yoy = (key - lag12).dropna().rename("yoy").reset_index()
yoy["year"] = yoy.price_date.dt.year

# ---------- 1. Trend ----------
yoy_mk = yoy[~yoy.mkt_name.isin(["Market Average", "Abuja", "North Central", "North West", "South East", "South South", "South West"])]
tr = (yoy_mk.groupby(["commodity", "year"]).yoy.agg(["median", "size"]).reset_index())
tr["median_pct"] = (np.exp(tr["median"]) - 1) * 100
tr.to_csv(f"{OUT}/eda_yoy_by_year.csv", index=False)
res["yoy_median_pct_by_year"] = {c: {int(r.year): [round(r.median_pct, 1), int(r.size)] for r in tr[tr.commodity == c].itertuples()} for c in COMS}
lvl = p.copy(); lvl["year"] = lvl.price_date.dt.year
pk = lvl[lvl.level == "market"].groupby(["commodity", "year"]).price_per_kg.median().unstack(0)
res["median_price_per_kg_NGN"] = {c: {int(y): round(v, 0) for y, v in pk[c].dropna().items() if y in (2017, 2019, 2021, 2023, 2024, 2025, 2026)} for c in COMS}

fig, axes = plt.subplots(1, 5, figsize=(15, 3.2), sharey=True)
for ax, c in zip(axes, COMS):
    d = mk[mk.commodity == c].groupby("price_date").price_per_kg
    q = d.quantile([0.25, 0.5, 0.75]).unstack(); n = d.size()
    q = q[n >= 3]
    ax.fill_between(q.index, q[0.25], q[0.75], color=COLOR[c], alpha=0.18, lw=0)
    ax.plot(q.index, q[0.5], color=COLOR[c])
    ax.set_yscale("log"); ax.set_title(f"{c} (n mkts/month ≥3)", color=INK, loc="left")
axes[0].set_ylabel("NGN per kg, log scale")
fig.suptitle("Observed price per kg: median across real markets, band = interquartile range", x=0.01, ha="left", color=INK)
fig.tight_layout(); fig.savefig(f"{FIG}/fig1_trend.png", dpi=140); plt.close(fig)

# ---------- 2. Seasonality: dlp ~ C(month) + C(year), per commodity ----------
season = {}
fig, axes = plt.subplots(1, 5, figsize=(15, 3.0), sharey=True)
for ax, c in zip(axes, COMS):
    d = ch[(ch.commodity == c)]
    m = smf.ols("dlp ~ C(month) + C(year)", data=d).fit(cov_type="cluster", cov_kwds={"groups": d.mkt_name.astype("category").cat.codes})
    names = [f"C(month)[T.{k}]" for k in range(2, 13)]
    wald = m.wald_test(", ".join(f"{n} = 0" for n in names), scalar=True)
    eff = np.array([0.0] + [m.params[n] for n in names]); eff = eff - eff.mean()   # month effect on MoM change
    prof = np.cumsum(eff); prof = prof - prof.mean()                            # implied seasonal level profile
    season[c] = {"n_changes": int(len(d)), "wald_p": float(wald.pvalue),
                 "amplitude_pct": round((np.exp(prof.max() - prof.min()) - 1) * 100, 1),
                 "peak_month": int(prof.argmax() + 1), "trough_month": int(prof.argmin() + 1),
                 "profile_pct": [round((np.exp(v) - 1) * 100, 1) for v in prof]}
    ax.axhline(0, color=INK2, lw=0.8)
    ax.plot(range(1, 13), [(np.exp(v) - 1) * 100 for v in prof], color=COLOR[c], marker="o", ms=4)
    ax.set_xticks(range(1, 13)); ax.set_xticklabels("JFMAMJJASOND")
    ax.set_title(f"{c}: p={wald.pvalue:.3f}", color=INK, loc="left")
axes[0].set_ylabel("% vs annual average")
fig.suptitle("Seasonal profile from month effects on monthly log changes (year effects removed; p = joint test, market-clustered)", x=0.01, ha="left", color=INK)
fig.tight_layout(); fig.savefig(f"{FIG}/fig2_seasonality.png", dpi=140); plt.close(fig)
res["seasonality"] = season

# ---------- 3. Volatility ----------
vol = ch[ch.level == "market"].groupby(["commodity", "year"]).dlp.agg(["std", "size"]).reset_index()
vol.to_csv(f"{OUT}/eda_volatility_by_year.csv", index=False)
res["volatility_sd_monthly_logchange"] = {c: {"all_years": round(ch[(ch.commodity == c) & (ch.level == "market")].dlp.std(), 3),
                                              "share_abs_change_gt_20pct": round((ch[(ch.commodity == c) & (ch.level == "market")].dlp.abs() > np.log(1.2)).mean(), 3),
                                              "by_year": {int(r.year): round(r.std, 3) for r in vol[vol.commodity == c].itertuples() if r.size >= 30}} for c in COMS}
vm = ch[ch.level == "market"].groupby(["commodity", "mkt_name"]).dlp.agg(["std", "size"]).reset_index()
vm = vm[vm["size"] >= 36]
res["volatility_by_market_range"] = {c: [round(vm[vm.commodity == c]["std"].min(), 3), round(vm[vm.commodity == c]["std"].max(), 3), int((vm.commodity == c).sum())] for c in COMS}
fig, ax = plt.subplots(figsize=(8, 3.6))
for c in COMS:
    v = vol[(vol.commodity == c) & (vol["size"] >= 30)]
    ax.plot(v.year, v["std"], color=COLOR[c], marker="o", ms=4, label=c)
    ax.annotate(c, (v.year.iloc[-1], v["std"].iloc[-1]), xytext=(4, 0), textcoords="offset points", color=INK2, va="center")
ax.set_ylabel("SD of monthly log change"); ax.legend(frameon=False, ncol=5, loc="upper left")
ax.set_title("Month-to-month volatility by year, real markets (years with ≥30 consecutive pairs)", color=INK, loc="left")
fig.tight_layout(); fig.savefig(f"{FIG}/fig3_volatility.png", dpi=140); plt.close(fig)

# ---------- 4. Regional differences ----------
# FAO zones vs national average (maize, garri): mean log gap
reg = {}
for c in ["maize", "garri"]:
    d = p[(p.commodity == c) & (p.level == "aggregate")].pivot_table(index="price_date", columns="mkt_name", values="lp")
    if "Abuja" in d:
        gap = d.drop(columns="Abuja").sub(d["Abuja"], axis=0)
        reg[c + "_zone_vs_national_pct"] = {z: round((np.exp(gap[z].mean()) - 1) * 100, 1) for z in gap.columns}
# WFP: Borno vs Yobe price-per-kg gap, matched months
for c in ["rice", "beans", "yam"]:
    d = mk[(mk.commodity == c) & mk.adm1_name.isin(["Borno", "Yobe"])].copy(); d["lp"] = np.log(d.price)
    s = d.groupby(["price_date", "adm1_name"]).lp.median().unstack().dropna()
    reg[c + "_borno_vs_yobe_pct"] = round((np.exp((s.Borno - s.Yobe).mean()) - 1) * 100, 1)
    reg[c + "_borno_vs_yobe_months"] = int(len(s))
# cross-market dispersion over time (SD of log price across markets, months with >=5 markets)
disp = mk.groupby(["commodity", "price_date"]).filter(lambda x: len(x) >= 5).groupby(["commodity", "price_date"]).lp.std().reset_index()
disp["year"] = disp.price_date.dt.year
reg["cross_market_sd_logprice_by_year"] = {c: {int(y): round(v, 3) for y, v in disp[disp.commodity == c].groupby("year").lp.median().items()} for c in COMS}
res["regional"] = reg
fig, ax = plt.subplots(figsize=(8, 3.6))
for c in COMS:
    v = disp[disp.commodity == c].groupby("year").lp.median()
    if len(v):
        ax.plot(v.index, v.values, color=COLOR[c], marker="o", ms=4, label=c)
ax.set_ylabel("SD of log price across markets"); ax.legend(frameon=False, ncol=5, loc="upper left")
ax.set_title("Price dispersion across real markets (median of monthly SD; months with ≥5 markets)", color=INK, loc="left")
fig.tight_layout(); fig.savefig(f"{FIG}/fig4_dispersion.png", dpi=140); plt.close(fig)

# ---------- 5. Autocorrelation of monthly changes (informs naive vs model) ----------
ac = {}
for c in COMS:
    d = ch[ch.commodity == c].sort_values(["mkt_name", "price_date"]).copy()
    d["prev_dlp"] = d.groupby("mkt_name").dlp.shift(1)
    ok = (d.price_date - d.groupby("mkt_name").price_date.shift(1)).dt.days.between(27, 32)
    x = d[ok]
    ac[c] = {"lag1_autocorr_of_monthly_change": round(x.dlp.corr(x.prev_dlp), 3), "n": int(len(x))}
res["autocorr"] = ac

json.dump(res, open(f"{OUT}/step2_eda_stats.json", "w"), indent=1)
print(json.dumps(res, indent=1))
