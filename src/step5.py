"""Step 5: final rolling-origin backtest report with decision metrics (see step5_preregistration.md).
Uses the forecasts produced by src/run_step4.py. Run from repo root: python -I src/step5.py"""
import os, sys, json, warnings
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
import statsmodels.api as sm
from statsmodels.stats.multitest import multipletests
from common import observed_panel, UNIT_KG, TARGETS
from models import monthly_grid

THR = {1: np.log(1.10), 3: np.log(1.15), 6: np.log(1.20)}
SHORT = np.log(1.10)
BENCH = {1: "naive", 3: "naive_seasonal_adj", 6: "naive_seasonal_adj"}
CANDS = ["naive", "naive_seasonal_adj", "sarima", "gbm_no_market", "combination", "switch"]
KEY = ["level", "commodity", "mkt_name", "origin", "horizon", "target_date"]

f = pd.read_csv("reports/step4_forecasts.csv.gz")
w = f.pivot_table(index=KEY + ["actual", "scale", "period"], columns="model", values="forecast").reset_index()

# ---- real-time shock signal per commodity and origin (data <= origin only)
p = observed_panel()
G, start = monthly_grid(p)
sig = {}
for c in TARGETS:
    A = np.vstack([a for (cc, _), a in G.items() if cc == c])
    d = np.full(A.shape, np.nan); d[:, 3:] = A[:, 3:] - A[:, :-3]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        nat3 = np.abs(np.nanmedian(d, axis=0))
    for t in range(len(nat3)):
        past = nat3[:t][~np.isnan(nat3[:t])]
        on = bool(len(past) >= 36 and np.isfinite(nat3[t]) and nat3[t] > np.quantile(past, 0.75))
        sig[(c, str(pd.Period(start, "M") + t))] = on
w["shock_on"] = [sig[(c, o)] for c, o in zip(w.commodity, w.origin)]

# ---- combination and switch
w["bench"] = [r[BENCH[h]] for h, r in zip(w.horizon, w[["naive", "naive_seasonal_adj"]].to_dict("records"))]
w["combination"] = np.exp((np.log(w.gbm_no_market) + np.log(w.bench)) / 2)
w["switch"] = np.where(w.shock_on, w.gbm_no_market, w.bench)

# ---- long format with all metrics
rows = []
for m in CANDS:
    x = w[KEY + ["actual", "scale", "period", "shock_on"]].copy()
    x["model"] = m
    x["forecast"] = w[m]
    x["is_bench"] = (w.horizon.map(BENCH) == m)
    rows.append(x)
L = pd.concat(rows, ignore_index=True)
L["last"] = np.repeat(w.naive.values[None, :], len(CANDS), axis=0).ravel()
le = np.log(L.forecast) - np.log(L.actual)
L["abs_err_ngn_per_kg"] = (L.forecast - L.actual).abs() / L.commodity.map(UNIT_KG)
L["scaled_err"] = le.abs() / L.scale
L["signed_log_err"] = le
L["shortfall"] = np.maximum(0, -le)
L["short10"] = (-le > SHORT)
L["pred_rise"] = np.log(L.forecast) - np.log(L["last"])
L["act_rise"] = np.log(L.actual) - np.log(L["last"])
L["thr"] = L.horizon.map(THR)
L["alert"] = L.pred_rise > L.thr
L["event"] = L.act_rise > L.thr
L.to_csv("reports/step5_forecasts.csv.gz", index=False)


def agg(g):
    tp = (g.alert & g.event).sum(); fp = (g.alert & ~g.event).sum(); fn = (~g.alert & g.event).sum()
    prec = tp / (tp + fp) if tp + fp else np.nan; rec = tp / (tp + fn) if tp + fn else np.nan
    return pd.Series(dict(n=len(g), MAE_ngn_per_kg=g.abs_err_ngn_per_kg.mean(), MASE=g.scaled_err.mean(),
                          bias_pct=(np.exp(g.signed_log_err.mean()) - 1) * 100,
                          under10_share=g.short10.mean(), mean_shortfall_pct=(np.exp(g.shortfall.mean()) - 1) * 100,
                          events=int(g.event.sum()), alerts=int(g.alert.sum()), precision=prec, recall=rec,
                          F1=2 * prec * rec / (prec + rec) if prec and rec and prec + rec else np.nan))


out = {}
for name, by in [("by_commodity_horizon", ["level", "commodity", "horizon", "model"]),
                 ("by_period", ["level", "commodity", "period", "horizon", "model"]),
                 ("by_signal", ["level", "commodity", "shock_on", "horizon", "model"]),
                 ("by_market", ["level", "commodity", "mkt_name", "horizon", "model"]),
                 ("by_horizon", ["horizon", "model"])]:
    t = L.groupby(by).apply(agg, include_groups=False).reset_index().round(4)
    t.to_csv(f"reports/step5_{name}.csv", index=False)
    out[name] = t

# ---- Diebold-Mariano vs benchmark with Holm correction per candidate
def dm(d, h):
    d = d.dropna()
    r = sm.OLS(d.values, np.ones(len(d))).fit(cov_type="HAC", cov_kwds={"maxlags": h})
    return float(r.pvalues[0])

res = []
for m in ["sarima", "gbm_no_market", "combination", "switch"]:
    for (lvl, c, h), g in L.groupby(["level", "commodity", "horizon"]):
        a = g[g.model == m].set_index(["mkt_name", "origin"])
        b = g[g.model == BENCH[h]].set_index(["mkt_name", "origin"])
        diff = (a.scaled_err - b.scaled_err).groupby(a.target_date).mean()
        res.append(dict(model=m, level=lvl, commodity=c, horizon=h, MASE=a.scaled_err.mean(), MASE_bench=b.scaled_err.mean(),
                        pct=(a.scaled_err.mean() / b.scaled_err.mean() - 1) * 100,
                        under10_pp=(a.short10.mean() - b.short10.mean()) * 100, p=dm(diff, h)))
R = pd.DataFrame(res)
R["p_holm"] = R.groupby("model").p.transform(lambda x: multipletests(x, method="holm")[1])
R["meets_rule"] = (R.pct <= -5) & (R.under10_pp <= 2)
R.round(4).to_csv("reports/step5_significance.csv", index=False)

# ---- recommendation per commodity-level x horizon (pre-registered rule)
rec = []
for (lvl, c, h), g in R.groupby(["level", "commodity", "horizon"]):
    ok = g[g.meets_rule].sort_values("pct")
    rec.append(dict(level=lvl, commodity=c, horizon=h, benchmark=BENCH[h],
                    recommended=ok.model.iloc[0] if len(ok) else BENCH[h],
                    pct_vs_bench=round(ok.pct.iloc[0], 1) if len(ok) else 0.0,
                    holm_p=round(ok.p_holm.iloc[0], 3) if len(ok) else np.nan))
pd.DataFrame(rec).to_csv("reports/step5_recommendation.csv", index=False)
sig_share = pd.Series(sig).groupby(lambda k: k[0]).mean()
print("shock signal on (share of months 2019-2026):")
print(pd.Series({c: np.mean([v for (cc, o), v in sig.items() if cc == c and o >= "2019-01"]) for c in TARGETS}).round(2))
print(R.round(3).to_string())
print(pd.DataFrame(rec).to_string())
