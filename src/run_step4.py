"""Step 4: run SARIMA + LightGBM (+ leaky diagnostic) and score them with the baselines on identical tasks.
Run from repo root: python -I src/run_step4.py"""
import os, sys, pickle
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
import statsmodels.api as sm
from common import observed_panel
from backtest import run, summarise, naive, seasonal_naive, SeasonalNaiveAdjusted, select_series
from models import sarima_forecasts, gbm_forecasts, Lookup

os.makedirs("reports", exist_ok=True)
p = observed_panel()
sel = select_series(p)
cache = "reports/.step4_cache.pkl"
if os.path.exists(cache):
    sar, sar_sel, gbm, imp, leak, leak_o, gbm_nm = pickle.load(open(cache, "rb"))
else:
    sar, sar_sel = sarima_forecasts(p, list(zip(sel.commodity, sel.mkt_name)))
    gbm, imp = gbm_forecasts(p)
    leak, _ = gbm_forecasts(p, with_estimates="target")
    leak_o, _ = gbm_forecasts(p, with_estimates="origin")
    gbm_nm, _ = gbm_forecasts(p, drop=("mkt_name",))  # ablation: no market identity feature
    pickle.dump((sar, sar_sel, gbm, imp, leak, leak_o, gbm_nm), open(cache, "wb"))
sar_sel.to_csv("reports/step4_sarima_orders.csv", index=False)
imp.mean(axis=1).sort_values(ascending=False).rename("mean_gain").to_csv("reports/step4_gbm_importance.csv")

df, _ = run({"naive": naive, "seasonal_naive": seasonal_naive, "naive_seasonal_adj": SeasonalNaiveAdjusted(p),
             "sarima": Lookup(sar), "gbm": Lookup(gbm), "gbm_no_market": Lookup(gbm_nm), "gbm_with_estimates_LEAKY": Lookup(leak),
             "gbm_with_origin_estimates_LEAKY": Lookup(leak_o)}, p)
df.to_csv("reports/step4_forecasts.csv.gz", index=False)
for name, by in [("by_commodity_horizon", ["level", "commodity", "horizon", "model"]),
                 ("by_period", ["level", "commodity", "period", "horizon", "model"]),
                 ("by_market", ["level", "commodity", "mkt_name", "horizon", "model"])]:
    summarise(df, by).round(3).to_csv(f"reports/step4_{name}.csv", index=False)


def dm_test(d, h):
    """Diebold-Mariano on the monthly cross-sectional mean loss differential, Newey-West HAC (lag h)."""
    d = d.dropna()
    if len(d) < 12:
        return np.nan, np.nan
    r = sm.OLS(d.values, np.ones(len(d))).fit(cov_type="HAC", cov_kwds={"maxlags": h})
    return float(r.params[0]), float(r.pvalues[0])


BENCH = {1: "naive", 3: "naive_seasonal_adj", 6: "naive_seasonal_adj"}
rows = []
for (lvl, c, h), g in df.groupby(["level", "commodity", "horizon"]):
    w = g.pivot_table(index=["mkt_name", "origin"], columns="model", values="scaled_err")
    td = g.drop_duplicates(["mkt_name", "origin"]).set_index(["mkt_name", "origin"]).target_date
    for m in ["sarima", "gbm", "gbm_no_market", "gbm_with_origin_estimates_LEAKY", "gbm_with_estimates_LEAKY"]:
        for bname in sorted({BENCH[h], "naive"}):
            diff = (w[m] - w[bname]).groupby(td.reindex(w.index).values).mean()
            mean_d, pval = dm_test(diff, h)
            rows.append(dict(level=lvl, commodity=c, horizon=h, model=m, benchmark=bname, n=len(w),
                             MASE_model=w[m].mean(), MASE_bench=w[bname].mean(),
                             pct_change=(w[m].mean() / w[bname].mean() - 1) * 100, dm_pvalue=pval,
                             months=int(diff.notna().sum())))
dm = pd.DataFrame(rows).round(4)
dm.to_csv("reports/step4_significance.csv", index=False)
fb = df.groupby("model").fallback.mean()
print("fallback share:\n", fb.round(4))
print(dm[dm.benchmark == dm.horizon.map(BENCH)].to_string())
