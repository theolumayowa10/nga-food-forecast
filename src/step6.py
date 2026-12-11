"""Step 6: conformal prediction intervals from past backtest errors (see step6_preregistration.md).
Run from repo root after src/step5.py: python -I src/step6.py"""
import os, sys, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd

LEVELS = (0.80, 0.95)
WINDOW = 36
MIN_N = 30
FIRST_EVAL, LAST_EVAL = pd.Period("2021-01", "M"), pd.Period("2026-10", "M")
BENCH = {1: "naive", 3: "naive_seasonal_adj", 6: "naive_seasonal_adj"}

L = pd.read_csv("reports/step5_forecasts.csv.gz")
L = L[L.model.isin(["naive", "naive_seasonal_adj", "gbm_no_market", "combination"])]
L = L[(L.model == L.horizon.map(BENCH)) | L.model.isin(["gbm_no_market", "combination"])].copy()
L["model"] = np.where(L.model.isin(["naive", "naive_seasonal_adj"]), "benchmark", L.model)
L["e"] = np.log(L.actual) - np.log(L.forecast)
L["z"] = L.e / L.scale
L["o"] = pd.PeriodIndex(L.origin, freq="M")
L["tg"] = pd.PeriodIndex(L.target_date, freq="M")


def cq(x, p):
    """finite-sample conformal quantile at level p (upper) of sample x."""
    x = np.sort(x); n = len(x)
    if p >= 0.5:
        k = min(n, math.ceil((n + 1) * p)); return x[k - 1]
    k = max(1, math.floor((n + 1) * p)); return x[k - 1]


def main():
    out = []
    for (m, h, c), g in L.groupby(["model", "horizon", "commodity"]):
        for T, cur in g[(g.o >= FIRST_EVAL) & (g.o <= LAST_EVAL)].groupby("o"):
            past = g[(g.tg <= T) & (g.tg > T - WINDOW)]
            if len(past) < MIN_N:
                continue
            for sig_state, cur_s in cur.groupby("shock_on"):
                ps = past[past.shock_on == sig_state]
                useC = len(ps) >= MIN_N
                for lvl in LEVELS:
                    a = (1 - lvl) / 2
                    qa = (cq(past.e.values, a), cq(past.e.values, 1 - a))
                    qb = (cq(past.z.values, a), cq(past.z.values, 1 - a))
                    qc = (cq(ps.z.values, a), cq(ps.z.values, 1 - a)) if useC else qb
                    for meth, (lo, hi), scaled in (("A_empirical", qa, False), ("B_scaled", qb, True), ("C_scaled_shock", qc, True)):
                        s = cur_s.scale.values if scaled else 1.0
                        d = cur_s[["level", "commodity", "mkt_name", "origin", "horizon", "target_date", "period", "shock_on", "actual", "forecast"]].copy()
                        d["model"], d["method"], d["level_nom"] = m, meth, lvl
                        d["lower"] = d.forecast * np.exp(lo * s)
                        d["upper"] = d.forecast * np.exp(hi * s)
                        d["n_past"] = len(past)
                        out.append(d)
    I = pd.concat(out, ignore_index=True)
    I["inside"] = (I.actual >= I.lower) & (I.actual <= I.upper)
    I["miss_up"] = I.actual > I.upper
    I["miss_lo"] = I.actual < I.lower
    I["width_pct"] = (I.upper - I.lower) / I.forecast * 100
    a = (1 - I.level_nom)
    I["winkler"] = ((np.log(I.upper) - np.log(I.lower))
                    + (2 / a) * np.maximum(0, np.log(I.lower) - np.log(I.actual))
                    + (2 / a) * np.maximum(0, np.log(I.actual) - np.log(I.upper)))  # interval score on log scale
    I["budget_extra_pct"] = (I.upper / I.forecast - 1) * 100
    I.to_csv("reports/step6_intervals.csv.gz", index=False)

    # issued vs total eligible tasks
    tot = L[(L.o >= FIRST_EVAL) & (L.o <= LAST_EVAL)].groupby(["model", "horizon"]).size()
    iss = I[(I.method == "A_empirical") & (I.level_nom == 0.8)].groupby(["model", "horizon"]).size()
    print("share of forecasts with an interval issued:\n", (iss / tot).round(3))


    def agg(g):
        return pd.Series(dict(n=len(g), coverage=g.inside.mean() * 100, miss_up=g.miss_up.mean() * 100,
                              miss_lo=g.miss_lo.mean() * 100, width_pct=g.width_pct.median(),
                              interval_score=g.winkler.mean(), budget_extra_pct=g.budget_extra_pct.median()))


    for name, by in [("overall", ["model", "method", "level_nom"]),
                     ("by_commodity_horizon", ["model", "method", "level_nom", "level", "commodity", "horizon"]),
                     ("by_horizon", ["model", "method", "level_nom", "horizon"]),
                     ("by_period", ["model", "method", "level_nom", "period", "horizon"]),
                     ("by_signal", ["model", "method", "level_nom", "shock_on", "horizon"]),
                     ("by_market", ["model", "method", "level_nom", "level", "commodity", "mkt_name", "horizon"])]:
        I.groupby(by).apply(agg, include_groups=False).reset_index().round(3).to_csv(f"reports/step6_{name}.csv", index=False)

    # pass/fail per pre-registered criterion
    cell = I.groupby(["model", "method", "level_nom", "level", "commodity", "horizon"]).apply(agg, include_groups=False).reset_index()
    cell = cell[cell.n >= 100]
    tol = cell.level_nom.map({0.8: 5, 0.95: 3})
    cell["pass"] = (cell.coverage - cell.level_nom * 100).abs() <= tol
    ov = I.groupby(["model", "method", "level_nom"]).apply(agg, include_groups=False).reset_index()
    ov["pass_overall"] = (ov.coverage - ov.level_nom * 100).abs() <= ov.level_nom.map({0.8: 5, 0.95: 3})
    summ = cell.groupby(["model", "method", "level_nom"])["pass"].agg(["sum", "size"]).reset_index().merge(ov, on=["model", "method", "level_nom"])
    summ.round(3).to_csv("reports/step6_pass_summary.csv", index=False)
    print(summ.round(2).to_string())


if __name__ == "__main__":
    main()
