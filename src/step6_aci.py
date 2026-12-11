"""Step 6b (POST-HOC, added after the pre-registered methods failed): adaptive conformal inference
(Gibbs & Candes 2021) on top of method A. Each tail's miss rate is steered toward its target online:
after a miss the tail widens, after hits it narrows. Only outcomes observed by the origin are used.
gamma fixed at 0.01 without tuning. Run from repo root: python -I src/step6_aci.py"""
import os, sys, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
from step6 import L, cq, LEVELS, WINDOW, MIN_N, FIRST_EVAL, LAST_EVAL

GAMMA = 0.01
out = []
for (m, h, c), g in L.groupby(["model", "horizon", "commodity"]):
    for lvl in LEVELS:
        tgt = (1 - lvl) / 2
        a_lo, a_hi = tgt, tgt          # current tail miss allowances
        pending = []                   # issued intervals waiting for their target month
        for T in pd.period_range(g.o.min(), LAST_EVAL, freq="M"):
            # 1) learn from intervals whose target month is now observed (target <= T)
            still = []
            for (tg, lo_miss, hi_miss) in pending:
                if tg <= T:
                    a_lo += GAMMA * (tgt - lo_miss); a_hi += GAMMA * (tgt - hi_miss)
                else:
                    still.append((tg, lo_miss, hi_miss))
            pending = still
            cur = g[g.o == T]
            if cur.empty:
                continue
            past = g[(g.tg <= T) & (g.tg > T - WINDOW)]
            if len(past) < MIN_N:
                continue
            e = past.e.values
            plo = min(max(a_lo, 0.001), 0.5); phi = min(max(a_hi, 0.001), 0.5)
            lo, hi = cq(e, plo), cq(e, 1 - phi)
            d = cur[["level", "commodity", "mkt_name", "origin", "horizon", "target_date", "period", "shock_on", "actual", "forecast"]].copy()
            d["model"], d["method"], d["level_nom"] = m, "D_adaptive_POSTHOC", lvl
            d["lower"], d["upper"] = d.forecast * np.exp(lo), d.forecast * np.exp(hi)
            # register misses for later learning (their outcome is NOT used until the target month)
            for r in d.itertuples():
                pending.append((pd.Period(r.target_date, "M"), float(r.actual < r.lower), float(r.actual > r.upper)))
            if T >= FIRST_EVAL:
                out.append(d)
I = pd.concat(out, ignore_index=True)
I["inside"] = (I.actual >= I.lower) & (I.actual <= I.upper)
I["miss_up"] = I.actual > I.upper; I["miss_lo"] = I.actual < I.lower
I["width_pct"] = (I.upper - I.lower) / I.forecast * 100
a = 1 - I.level_nom
I["winkler"] = ((np.log(I.upper) - np.log(I.lower)) + (2 / a) * np.maximum(0, np.log(I.lower) - np.log(I.actual))
                + (2 / a) * np.maximum(0, np.log(I.actual) - np.log(I.upper)))
I["budget_extra_pct"] = (I.upper / I.forecast - 1) * 100
I.to_csv("reports/step6_intervals_adaptive.csv.gz", index=False)

def agg(g):
    return pd.Series(dict(n=len(g), coverage=g.inside.mean() * 100, miss_up=g.miss_up.mean() * 100, miss_lo=g.miss_lo.mean() * 100,
                          width_pct=g.width_pct.median(), interval_score=g.winkler.mean(), budget_extra_pct=g.budget_extra_pct.median()))
for name, by in [("overall", ["model", "level_nom"]), ("by_horizon", ["model", "level_nom", "horizon"]),
                 ("by_period", ["model", "level_nom", "period", "horizon"]),
                 ("by_commodity_horizon", ["model", "level_nom", "level", "commodity", "horizon"]),
                 ("by_market", ["model", "level_nom", "level", "commodity", "mkt_name", "horizon"])]:
    t = I.groupby(by).apply(agg, include_groups=False).reset_index().round(3)
    t.to_csv(f"reports/step6_adaptive_{name}.csv", index=False)
cell = I.groupby(["model", "level_nom", "level", "commodity", "horizon"]).apply(agg, include_groups=False).reset_index()
cell = cell[cell.n >= 100]
cell["pass"] = (cell.coverage - cell.level_nom * 100).abs() <= cell.level_nom.map({0.8: 5, 0.95: 3})
print(cell.groupby(["model", "level_nom"])["pass"].agg(["sum", "size"]))
print(pd.read_csv("reports/step6_adaptive_overall.csv").to_string())
print(pd.read_csv("reports/step6_adaptive_by_period.csv").query("model=='gbm_no_market'").to_string())
