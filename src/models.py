"""Step 4 models: SARIMA per series and a global LightGBM per horizon.

Both only see observed prices dated at or before the forecast origin.
Forecasts are precomputed into {(commodity, market, origin, horizon): price} and then scored
by the same backtest framework as the baselines (src/backtest.py), on identical tasks.
"""
import os, sys, warnings
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
from common import observed_panel, load_raw, TARGETS, SOURCE, AGGREGATES
from backtest import FIRST_ORIGIN, LAST_ORIGIN, LAST_DATA, HORIZONS, MAX_AGE, SeasonalNaiveAdjusted

ORIGINS = pd.period_range(FIRST_ORIGIN, LAST_ORIGIN, freq="M")


def monthly_grid(p):
    """{(c, m): np.array of log price on a monthly grid}, plus the grid's first period."""
    start = pd.Period("2007-01", "M")
    n = (LAST_DATA - start).n + 1
    G = {}
    for (c, m), g in p.groupby(["commodity", "mkt_name"]):
        a = np.full(n, np.nan)
        a[[(d - start).n for d in g.price_date.dt.to_period("M")]] = np.log(g.price.values)
        G[(c, m)] = a
    return G, start


# ------------------------------------------------------------------ SARIMA
SARIMA_GRID = [((p, 1, q), (P, 0, Q, 12), tr) for p in (0, 1) for q in (0, 1)
               for (P, Q) in ((0, 0), (1, 0), (0, 1)) for tr in ("n", "t")]
MIN_OBS_SARIMA = 24


def _sarima_series(args):
    from statsmodels.tsa.statespace.sarimax import SARIMAX
    warnings.filterwarnings("ignore")
    key, a, start, eval_origins = args
    first = int(np.argmax(~np.isnan(a)))
    out, spec, sel_log = {}, {}, []
    for T in eval_origins:
        t = (T - start).n
        y = a[first:t + 1]
        if np.sum(~np.isnan(y)) < MIN_OBS_SARIMA:
            continue
        yr = T.year
        if yr not in spec:  # yearly order selection + parameter estimation on data up to this origin
            best = None
            for order, sorder, tr in SARIMA_GRID:
                try:
                    r = SARIMAX(y, order=order, seasonal_order=sorder, trend=tr).fit(disp=False, maxiter=60)
                    if np.isfinite(r.aic) and (best is None or r.aic < best[0]):
                        best = (r.aic, order, sorder, tr, r.params)
                except Exception:
                    pass
            spec[yr] = best
            if best:
                sel_log.append((key[0], key[1], yr, str(best[1]), str(best[2]), best[3]))
        best = spec[yr]
        if best is None:
            continue
        try:  # monthly: re-filter with fixed parameters on the longer history (no refit)
            r = SARIMAX(y, order=best[1], seasonal_order=best[2], trend=best[3]).filter(best[4])
            fc = r.forecast(max(HORIZONS))
            for h in HORIZONS:
                if np.isfinite(fc[h - 1]):
                    out[(key[0], key[1], str(T), h)] = float(np.exp(fc[h - 1]))
        except Exception:
            pass
    return out, sel_log


def _sarima_cached(args):
    import pickle
    key, cache_dir = args[0], args[-1]
    f = os.path.join(cache_dir, f"{key[0]}__{key[1].replace('/', '_')}.pkl")
    if os.path.exists(f):
        return pickle.load(open(f, "rb"))
    res = _sarima_series(args[:-1])
    pickle.dump(res, open(f, "wb"))
    return res


def sarima_forecasts(p, series_keys, workers=4, cache_dir="reports/.sarima_cache"):
    """Per-series results are cached on disk so an interrupted run resumes."""
    from multiprocessing import Pool
    os.makedirs(cache_dir, exist_ok=True)
    G, start = monthly_grid(p)
    jobs = [(k, G[k], start, list(ORIGINS), cache_dir) for k in series_keys]
    fc, sel = {}, []
    with Pool(workers) as pool:
        for i, (o, s) in enumerate(pool.imap_unordered(_sarima_cached, jobs)):
            fc.update(o); sel.extend(s)
            print(f"sarima {i + 1}/{len(jobs)}", flush=True)
    return fc, pd.DataFrame(sel, columns=["commodity", "mkt_name", "year", "order", "seasonal_order", "trend"])


# ------------------------------------------------------------------ Gradient boosting
LGB_PARAMS = dict(objective="l1", n_estimators=400, learning_rate=0.03, num_leaves=15, min_child_samples=40,
                  subsample=0.8, subsample_freq=1, colsample_bytree=0.8, reg_lambda=1.0, verbose=-1, random_state=0)


def build_features(p, with_estimates=False):
    """One row per (series, origin month t) where the last observation is <= MAX_AGE months old.
    Features use only grid values at or before t. Targets y_h = lp[t+h] - last (NaN if unobserved)."""
    G, start = monthly_grid(p)
    sna = SeasonalNaiveAdjusted(p)
    n = len(next(iter(G.values())))
    per = pd.period_range(start, periods=n, freq="M")
    # commodity-wide momentum: median over series of lp[t]-lp[t-k] (both observed)
    nat = {}
    for c in TARGETS:
        A = np.vstack([a for (cc, _), a in G.items() if cc == c])
        for k in (1, 3):
            d = np.full(A.shape, np.nan); d[:, k:] = A[:, k:] - A[:, :-k]
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                nat[(c, k)] = np.nanmedian(d, axis=0)
    est = None
    if with_estimates:  # LEAKY diagnostic only: final-vintage World Bank estimates
        raw = load_raw()
        est = {}
        for c, col in TARGETS.items():
            for m, g in raw.groupby("mkt_name"):
                a = np.full(n, np.nan)
                a[[(d - start).n for d in g.price_date.dt.to_period("M")]] = np.log(g["c_" + col].values)
                est[(c, m)] = a
    rows = []
    for (c, m), a in G.items():
        obs = np.where(~np.isnan(a))[0]
        if len(obs) < 12:
            continue
        for t in range(obs[0] + 12, n):
            li = obs[obs <= t][-1]
            age = t - li
            if age > MAX_AGE:
                continue
            last = a[li]
            r = dict(commodity=c, mkt_name=m, origin=str(per[t]), t=t, age=age, last=last)
            for k in (1, 2, 3, 6, 12):
                r[f"d{k}"] = last - a[t - k] if t - k >= 0 else np.nan
            r["yoy_last"] = last - a[li - 12] if li >= 12 else np.nan
            for w in (3, 6, 12):
                win = a[t - w + 1:t + 1]
                r[f"mean{w}"] = np.nanmean(win) - last if np.any(~np.isnan(win)) else np.nan
            win = a[t - 12:t + 1]
            dd = np.diff(win); dd = dd[~np.isnan(dd)]
            r["vol12"] = dd.std() if len(dd) >= 3 else np.nan
            r["nobs12"] = int(np.sum(~np.isnan(a[t - 11:t + 1])))
            r["nat1"], r["nat3"] = nat[(c, 1)][t], nat[(c, 3)][t]
            eff = sna.effects(c, per[t])
            for h in HORIZONS:
                months = [(per[li] + i).month for i in range(1, (t + h - li) + 1)]
                r[f"seas{h}"] = sum(eff[mm] for mm in months)
                r[f"y{h}"] = a[t + h] - last if t + h < n else np.nan
                r[f"tm{h}"] = (per[t] + h).month
            if est is not None and (c, m) in est:
                e = est[(c, m)]
                r["est_gap"] = e[t] - last
                r["est_mom3"] = e[t] - e[t - 3]
                for h in HORIZONS:  # the estimate AT the target month: the most direct leak
                    r[f"est_tgt{h}"] = (e[t + h] - last) if t + h < n else np.nan
            rows.append(r)
    f = pd.DataFrame(rows)
    f["source"] = f.commodity.map(SOURCE)
    f["is_agg"] = f.mkt_name.isin(AGGREGATES).astype(int)
    for col in ("commodity", "mkt_name", "source"):
        f[col] = f[col].astype("category")
    return f


def gbm_forecasts(p, with_estimates=False, drop=()):
    import lightgbm as lgb
    f = build_features(p, with_estimates)
    base = ["commodity", "mkt_name", "source", "is_agg", "age", "d1", "d2", "d3", "d6", "d12", "yoy_last",
            "mean3", "mean6", "mean12", "vol12", "nobs12", "nat1", "nat3"]
    out, imp = {}, []
    for h in HORIZONS:
        feats = [x for x in base if x not in drop] + [f"seas{h}", f"tm{h}"]
        if with_estimates:  # "origin": estimates dated <= origin; "target": also the estimate for the target month
            feats += ["est_gap", "est_mom3"] + ([f"est_tgt{h}"] if with_estimates == "target" else [])
        for yr in range(FIRST_ORIGIN.year, LAST_ORIGIN.year + 1):
            refit = pd.Period(f"{yr}-01", "M")
            # training: targets observed and dated strictly before the refit month (known at refit time)
            tr = f[f[f"y{h}"].notna()]
            tr = tr[pd.PeriodIndex(tr.origin, freq="M") + h < refit]  # target month known before refit
            te = f[(pd.PeriodIndex(f.origin, freq="M").year == yr) & (pd.PeriodIndex(f.origin, freq="M") <= LAST_ORIGIN)]
            if te.empty:
                continue
            mdl = lgb.LGBMRegressor(**LGB_PARAMS).fit(tr[feats], tr[f"y{h}"])
            pred = mdl.predict(te[feats])
            for (c, m, o, last), yhat in zip(te[["commodity", "mkt_name", "origin", "last"]].itertuples(index=False), pred):
                out[(c, m, o, h)] = float(np.exp(last + yhat))
            imp.append(pd.Series(mdl.booster_.feature_importance("gain"), index=feats, name=f"h{h}_{yr}"))
    return out, pd.concat(imp, axis=1)


class Lookup:
    """Forecaster that reads precomputed forecasts; falls back to naive (flagged) if missing."""
    def __init__(self, fc):
        self.fc = fc

    def __call__(self, task):
        k = (task["commodity"], task["mkt_name"], str(task["origin"]), task["horizon"])
        if k in self.fc:
            return self.fc[k], False
        return task["hist"].iloc[-1], True
