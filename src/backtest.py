"""Rolling-origin backtest framework + baselines (Step 3).

Rules (approved):
- Origins T monthly 2019-01 .. 2026-10; horizons 1, 3, 6.
- A forecast is scored only if a price was OBSERVED at T+h (<= last data month).
- Inputs: observed prices at or before T only. Origin skipped if the last observation is > 3 months old.
- Errors on log price (MASE) and on NGN/kg (MAE).
- MASE scale: mean |one-step naive change in log price| over consecutive observed months up to T
  (series' own training data); needs >= 12 such pairs.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
from common import observed_panel, SOURCE, AGGREGATES

HORIZONS = (1, 3, 6)
FIRST_ORIGIN, LAST_ORIGIN = pd.Period("2019-01", "M"), pd.Period("2026-10", "M")
LAST_DATA = pd.Period("2026-11", "M")
MAX_AGE = 3
MIN_SCALE_PAIRS = 12
PERIODS = [("pre-shock", "2019-01", "2023-05"), ("shock", "2023-06", "2024-12"), ("post-shock", "2025-01", "2026-11")]


def select_series(p):
    """(commodity, market, level) eligible for evaluation, per Step 1/2 decisions."""
    out = []
    for (c, m), g in p.groupby(["commodity", "mkt_name"]):
        n = len(g)
        recent = (g.price_date >= "2023-12-01").sum()
        agg = m in AGGREGATES
        if SOURCE[c] == "WFP":
            if not agg and n >= 60 and recent >= 24:
                out.append((c, m, "market"))
        else:  # FAO: real markets with >= 60 obs, plus zone/national averages as separate level
            if agg and m != "Market Average" and n >= 60:
                out.append((c, m, "aggregate"))
            elif not agg and n >= 60:
                out.append((c, m, "market"))
    return pd.DataFrame(out, columns=["commodity", "mkt_name", "level"])


def series_dict(p):
    """{(commodity, market): pd.Series of observed price indexed by monthly Period}"""
    d = {}
    for (c, m), g in p.groupby(["commodity", "mkt_name"]):
        d[(c, m)] = pd.Series(g.price.values, index=g.price_date.dt.to_period("M")).sort_index()
    return d


def mase_scale(s_hist):
    """mean |dlog| over consecutive observed months in history."""
    idx = s_hist.index
    lp = np.log(s_hist.values)
    consec = np.array([(idx[i] - idx[i - 1]).n == 1 for i in range(1, len(idx))])
    if consec.sum() < MIN_SCALE_PAIRS:
        return np.nan
    return np.abs(np.diff(lp))[consec].mean()


def forecast_tasks(p, sel):
    """Yield one dict per scorable (series, origin, horizon) with history available to forecasters."""
    S = series_dict(p)
    for r in sel.itertuples():
        s = S[(r.commodity, r.mkt_name)]
        for T in pd.period_range(FIRST_ORIGIN, LAST_ORIGIN, freq="M"):
            hist = s[s.index <= T]
            if hist.empty or (T - hist.index[-1]).n > MAX_AGE:
                continue
            scale = mase_scale(hist)
            if not np.isfinite(scale):
                continue
            for h in HORIZONS:
                tgt = T + h
                if tgt > LAST_DATA or tgt not in s.index:
                    continue
                yield dict(commodity=r.commodity, mkt_name=r.mkt_name, level=r.level, origin=T, horizon=h,
                           target_date=tgt, actual=s[tgt], scale=scale, hist=hist)


# ---------------- baselines ----------------
def naive(task):
    return task["hist"].iloc[-1], False


def seasonal_naive(task):
    hist, tgt = task["hist"], task["target_date"]
    ref = tgt - 12
    if ref in hist.index:
        return hist[ref], False
    return hist.iloc[-1], True  # fallback to naive


class SeasonalNaiveAdjusted:
    """Extra baseline: last observation x seasonal factors from training data only.
    Month effects = mean monthly log change by calendar month, pooled over all markets of the
    commodity with both months observed and <= origin, de-meaned so they carry no trend."""
    def __init__(self, p):
        p = p.sort_values(["commodity", "mkt_name", "price_date"]).copy()
        p["per"] = p.price_date.dt.to_period("M")
        p["lp"] = np.log(p.price)
        g = p.groupby(["commodity", "mkt_name"])
        p["dlp"] = p.lp - g.lp.shift(1)
        p["gap"] = (p.per - g.per.shift(1)).map(lambda x: x.n if pd.notna(x) else np.nan)
        self.ch = p[p.gap == 1][["commodity", "per", "dlp"]]
        self.cache = {}

    def effects(self, c, T):
        k = (c, T)
        if k not in self.cache:
            d = self.ch[(self.ch.commodity == c) & (self.ch.per <= T)]
            # winsorise at 1st/99th pct of training changes so one spike can't set a month's effect
            lo, hi = d.dlp.quantile([0.01, 0.99])
            m = d.dlp.clip(lo, hi).groupby(d.per.dt.month).mean().reindex(range(1, 13)).fillna(0)
            self.cache[k] = (m - m.mean()).to_dict()
        return self.cache[k]

    def __call__(self, task):
        hist, tgt = task["hist"], task["target_date"]
        eff = self.effects(task["commodity"], task["origin"])
        last = hist.index[-1]
        months = [(last + i).month for i in range(1, (tgt - last).n + 1)]
        return hist.iloc[-1] * np.exp(sum(eff[m] for m in months)), False


def run(forecasters, p=None):
    from common import UNIT_KG
    p = observed_panel() if p is None else p
    sel = select_series(p)
    rows = []
    for t in forecast_tasks(p, sel):
        for name, f in forecasters.items():
            yhat, fb = f(t)
            rows.append(dict(model=name, commodity=t["commodity"], mkt_name=t["mkt_name"], level=t["level"],
                             origin=str(t["origin"]), horizon=t["horizon"], target_date=str(t["target_date"]),
                             actual=t["actual"], forecast=yhat, fallback=fb, scale=t["scale"]))
    df = pd.DataFrame(rows)
    kg = df.commodity.map(UNIT_KG)
    df["abs_err_ngn_per_kg"] = (df.forecast - df.actual).abs() / kg
    df["abs_log_err"] = (np.log(df.forecast) - np.log(df.actual)).abs()
    df["scaled_err"] = df.abs_log_err / df.scale
    df["period"] = "other"
    for name, a, b in PERIODS:
        df.loc[(df.target_date >= a) & (df.target_date <= b), "period"] = name
    return df, sel


def summarise(df, by):
    g = df.groupby(by)
    return g.agg(n=("scaled_err", "size"), MAE_ngn_per_kg=("abs_err_ngn_per_kg", "mean"),
                 MASE=("scaled_err", "mean"), median_abs_pct_err=("abs_log_err", lambda x: (np.exp(x.median()) - 1) * 100),
                 fallback_share=("fallback", "mean")).reset_index()


if __name__ == "__main__":
    os.makedirs("reports", exist_ok=True)
    p = observed_panel()
    df, sel = run({"naive": naive, "seasonal_naive": seasonal_naive,
                   "naive_seasonal_adj": SeasonalNaiveAdjusted(p)}, p)
    sel.to_csv("reports/step3_series.csv", index=False)
    df.drop(columns=[]).to_csv("reports/step3_baseline_forecasts.csv.gz", index=False)
    for name, by in [("by_commodity_horizon", ["level", "commodity", "horizon", "model"]),
                     ("by_period", ["level", "commodity", "period", "horizon", "model"]),
                     ("by_market", ["level", "commodity", "mkt_name", "horizon", "model"])]:
        summarise(df, by).round(3).to_csv(f"reports/step3_{name}.csv", index=False)
    print(sel.groupby(["commodity", "level"]).size())
    print(summarise(df, ["level", "commodity", "horizon", "model"]).round(3).to_string())
