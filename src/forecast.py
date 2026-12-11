"""Step 7: live forecasts from the latest data + Power BI-ready tables.

Origin = last data month (2026-11). Uses only the methods and rules validated in Steps 3-6:
point forecasts (benchmark, GBM without market id, combination), the Step 5 recommended model per
commodity/level/horizon, Step 6 method-C intervals, the budget bound (P90, or P97.5 when the shock
signal is on) and GBM rise alerts. Run from repo root after src/step6.py: python -I src/forecast.py
"""
import os, sys, math, warnings
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
from common import observed_panel, load_raw, UNIT_KG, SOURCE, TARGETS, AGGREGATES
from backtest import select_series, series_dict, mase_scale, SeasonalNaiveAdjusted, LAST_DATA, HORIZONS, MAX_AGE
from models import build_features, LGB_PARAMS, monthly_grid
from step6 import cq

OUT = "powerbi"
os.makedirs(OUT, exist_ok=True)
T = LAST_DATA
BENCH = {1: "naive", 3: "naive_seasonal_adj", 6: "naive_seasonal_adj"}
THR = {1: np.log(1.10), 3: np.log(1.15), 6: np.log(1.20)}
NAMES = {"benchmark": "Benchmark (naive / naive + seasonal)", "gbm_no_market": "Gradient boosting",
         "combination": "Combination (average)", "switch": "Switch (GBM if shock signal on)"}

p = observed_panel()
sel = select_series(p)
S = series_dict(p)
sna = SeasonalNaiveAdjusted(p)

# ---- shock signal at T (same definition as Step 5)
G, start = monthly_grid(p)
shock = {}
for c in TARGETS:
    A = np.vstack([a for (cc, _), a in G.items() if cc == c])
    d = np.full(A.shape, np.nan); d[:, 3:] = A[:, 3:] - A[:, :-3]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        nat3 = np.abs(np.nanmedian(d, axis=0))
    t = (T - pd.Period(start, "M")).n
    past = nat3[:t][~np.isnan(nat3[:t])]
    shock[c] = bool(len(past) >= 36 and np.isfinite(nat3[t]) and nat3[t] > np.quantile(past, 0.75))

# ---- GBM (no market id), trained on every sample whose target month is <= T
import lightgbm as lgb
F = build_features(p)
base = ["commodity", "source", "is_agg", "age", "d1", "d2", "d3", "d6", "d12", "yoy_last",
        "mean3", "mean6", "mean12", "vol12", "nobs12", "nat1", "nat3"]
gbm = {}
cur = F[F.origin == str(T)]
for h in HORIZONS:
    feats = base + [f"seas{h}", f"tm{h}"]
    tr = F[F[f"y{h}"].notna() & (pd.PeriodIndex(F.origin, freq="M") + h <= T)]
    mdl = lgb.LGBMRegressor(**LGB_PARAMS).fit(tr[feats], tr[f"y{h}"])
    for (c, m, last), yhat in zip(cur[["commodity", "mkt_name", "last"]].itertuples(index=False), mdl.predict(cur[feats])):
        gbm[(c, m, h)] = (float(np.exp(last + yhat)), float(yhat))

# ---- past backtest errors for method-C intervals
E = pd.read_csv("reports/step5_forecasts.csv.gz")
E = E[(E.model == E.horizon.map(BENCH)) | E.model.isin(["gbm_no_market", "combination"])].copy()
E["model"] = np.where(E.model.isin(["naive", "naive_seasonal_adj"]), "benchmark", E.model)
E["z"] = (np.log(E.actual) - np.log(E.forecast)) / E.scale
E["tg"] = pd.PeriodIndex(E.target_date, freq="M")
E = E[(E.tg <= T) & (E.tg > T - 36)]


def interval_q(model, c, h, on):
    g = E[(E.model == model) & (E.commodity == c) & (E.horizon == h)]
    gs = g[g.shock_on == on]
    g = gs if len(gs) >= 30 else g
    if len(g) < 30:
        return None
    z = g.z.values
    return {k: cq(z, q) for k, q in (("p025", 0.025), ("p10", 0.10), ("p90", 0.90), ("p975", 0.975))}


rec = pd.read_csv("reports/step5_recommendation.csv")
rec["recommended"] = rec.recommended.replace({"naive": "benchmark", "naive_seasonal_adj": "benchmark"})
rows = []
for r in sel.itertuples():
    s = S[(r.commodity, r.mkt_name)]
    hist = s[s.index <= T]
    age = (T - hist.index[-1]).n
    scale = mase_scale(hist)
    for h in HORIZONS:
        base_row = dict(commodity=r.commodity, market=r.mkt_name, level=r.level, origin_month=str(T),
                        target_month=str(T + h), horizon_months=h, last_observed_month=str(hist.index[-1]),
                        last_observed_price=hist.iloc[-1], unit_kg=UNIT_KG[r.commodity], shock_signal_on=shock[r.commodity])
        if age > MAX_AGE or not np.isfinite(scale) or (r.commodity, r.mkt_name, h) not in gbm:
            rows.append({**base_row, "status": f"no forecast: last observation {age} months old" if age > MAX_AGE else "no forecast: insufficient history"})
            continue
        task = dict(hist=hist, target_date=T + h, commodity=r.commodity, origin=T)
        bench = hist.iloc[-1] if h == 1 else sna(task)[0]
        g_fc, g_rise = gbm[(r.commodity, r.mkt_name, h)]
        point = {"benchmark": bench, "gbm_no_market": g_fc, "combination": math.exp((math.log(bench) + math.log(g_fc)) / 2)}
        rm = rec[(rec.level == r.level) & (rec.commodity == r.commodity) & (rec.horizon == h)].recommended.iloc[0]
        rm_eff = ("gbm_no_market" if shock[r.commodity] else "benchmark") if rm == "switch" else rm
        q = interval_q(rm_eff, r.commodity, h, shock[r.commodity])
        out = {**base_row, "status": "ok", "recommended_model": NAMES[rm], "recommended_model_used_now": NAMES[rm_eff],
               "forecast_benchmark": bench, "forecast_gbm": g_fc, "forecast_combination": point["combination"],
               "forecast_recommended": point[rm_eff],
               "gbm_rise_alert": bool(g_rise > THR[h]), "gbm_expected_change_pct": (math.exp(g_rise) - 1) * 100}
        if q:
            for k, v in q.items():
                out[f"recommended_{k}"] = point[rm_eff] * math.exp(v * scale)
            out["budget_bound"] = out["recommended_p975"] if shock[r.commodity] else out["recommended_p90"]
            out["budget_bound_rule"] = "P97.5 (shock signal on)" if shock[r.commodity] else "P90"
        rows.append(out)
fc = pd.DataFrame(rows)
for col in [c for c in fc.columns if c.startswith(("forecast_", "recommended_p", "budget_bound", "last_observed_price"))]:
    if pd.api.types.is_numeric_dtype(fc[col]):
        fc[col + "_per_kg"] = fc[col] / fc.unit_kg
fc = fc.round(2)
fc.to_csv(f"{OUT}/fact_forecast_latest.csv", index=False)

# ---- historical actuals (observed only) and the estimates, flagged
raw = load_raw()
act = []
for com, col in TARGETS.items():
    d = raw[["mkt_name", "price_date", col, "c_" + col]].rename(columns={col: "observed_price", "c_" + col: "wb_estimate"})
    d["commodity"] = com
    act.append(d)
act = pd.concat(act)
act = act.rename(columns={"mkt_name": "market"})
act["month"] = act.price_date.dt.to_period("M").astype(str)
act["is_observed"] = act.observed_price.notna()
act["unit_kg"] = act.commodity.map(UNIT_KG)
act["observed_price_per_kg"] = (act.observed_price / act.unit_kg).round(2)
act["wb_estimate_per_kg"] = (act.wb_estimate / act.unit_kg).round(2)
act.drop(columns="price_date").to_csv(f"{OUT}/fact_prices_history.csv", index=False)

# ---- backtest forecasts with intervals (method C, 80% and 95%) for the three point models
I = pd.read_csv("reports/step6_intervals.csv.gz")
I = I[I.method == "C_scaled_shock"]
w = I.pivot_table(index=["level", "commodity", "mkt_name", "origin", "horizon", "target_date", "period", "shock_on", "actual", "forecast", "model"],
                  columns="level_nom", values=["lower", "upper"]).reset_index()
w.columns = ["_".join(str(x) for x in c if str(x)).replace("lower_0.8", "p10").replace("upper_0.8", "p90")
             .replace("lower_0.95", "p025").replace("upper_0.95", "p975") for c in w.columns]
w = w.rename(columns={"mkt_name": "market", "origin": "origin_month", "target_date": "target_month", "horizon": "horizon_months"})
w["model"] = w.model.map(NAMES)
w["abs_pct_error"] = ((w.forecast / w.actual - 1).abs() * 100).round(2)
w["inside_80"] = (w.actual >= w.p10) & (w.actual <= w.p90)
w["inside_95"] = (w.actual >= w.p025) & (w.actual <= w.p975)
for col in ["actual", "forecast", "p025", "p10", "p90", "p975"]:
    w[col + "_per_kg"] = w[col] / w.commodity.map(UNIT_KG)
w.round(2).to_csv(f"{OUT}/fact_backtest.csv", index=False)

# ---- dimensions and metrics
mk = raw.drop_duplicates("mkt_name")[["mkt_name", "adm1_name", "adm2_name", "lat", "lon"]].rename(columns={"mkt_name": "market"})
mk["is_aggregate"] = mk.market.isin(AGGREGATES)
ev = sel.rename(columns={"mkt_name": "market"})
mk = mk.merge(ev.groupby("market").commodity.apply(lambda x: ", ".join(sorted(x))).rename("evaluated_commodities"), on="market", how="left")
mk.to_csv(f"{OUT}/dim_market.csv", index=False)
pd.DataFrame([dict(commodity=c, source_column=TARGETS[c], source=SOURCE[c], unit_kg=UNIT_KG[c],
                   note="rice type (local/imported) not stated in source" if c == "rice" else "") for c in TARGETS]).to_csv(f"{OUT}/dim_commodity.csv", index=False)
m5 = pd.read_csv("reports/step5_by_market.csv").rename(columns={"mkt_name": "market", "horizon": "horizon_months"})
m5["model"] = m5.model.map({"naive": "Naive", "naive_seasonal_adj": "Naive + seasonal", "sarima": "SARIMA", **{k: v for k, v in NAMES.items() if k != "benchmark"}})
m5.to_csv(f"{OUT}/fact_metrics_by_market.csv", index=False)
print(fc[["commodity", "market", "horizon_months", "status", "recommended_model_used_now", "forecast_recommended_per_kg",
          "recommended_p10_per_kg", "recommended_p90_per_kg", "gbm_rise_alert"]].to_string())
print(shock)
