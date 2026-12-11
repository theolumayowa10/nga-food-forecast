# Step 6 pre-registration: prediction intervals
Written 2026-12-11 15:09 UTC, before any interval was computed.

## Why these choices
- Users need ranges more than points: Step 5 showed every point forecast runs low and a 6-month budget is >10% short about half the time.
- Intervals are built **from the backtest's own past errors** (split/online conformal), not from model assumptions. That works the same way for every point forecast, makes no normality assumption, and allows asymmetric ranges (prices jump up more than down).
- Only errors whose target month is at or before the forecast origin are used, so every interval could have been produced in real time.

## Point forecasts that get intervals
The horizon's benchmark (naive at h=1, naive + seasonal at h=3, 6), GBM (no market id), and the combination (their average). SARIMA is left out: it was not recommended anywhere in Step 5.

## Interval methods (log price; levels 80% and 95%, two-sided, equal tails)
For forecast origin T, horizon h, commodity c, model m: take that model's errors e = log(actual) - log(forecast) for the same c and h, with target month in [T-36 months, T].
- **A, empirical**: interval = forecast x exp(quantiles of e).
- **B, volatility-scaled**: quantiles of e / s, multiplied by the current series' s, where s is the series' one-step naive error over its own history up to T (the MASE scale). Wider for volatile markets, narrower for stable ones.
- **C, scaled + shock-aware**: as B, but using only past errors from origins with the same real-time shock-signal state (Step 5) as the current one; falls back to B if fewer than 30 such errors.
Quantile levels use the finite-sample conformal correction ceil((n+1)p)/n. At least 30 past errors are required; otherwise no interval is issued (counted, reported).

## Evaluation
- Origins 2021-01 to 2026-10, so every window has at least 2 years of past errors. Observed targets only, as before.
- Coverage (share of actual prices inside), upper-tail miss rate (actual above the upper bound; target 10% at 80%, 2.5% at 95%), lower-tail miss rate, mean width (% of forecast), interval (Winkler) score.
- Breakdowns: commodity x horizon, level, market, period (pre-shock / shock / post-shock), shock signal on/off.
- **Pass criterion** for a method: coverage within +-5 points of nominal at 80% and within +-3 points at 95%, both overall and in every commodity x horizon cell with at least 100 forecasts. A method "fails" a cell otherwise.
- **Method choice rule**: among methods passing the most cells, pick the one with the lowest interval score; ties go to the simpler method (A < B < C).

## Budgeting guidance (decision output)
Report, for the chosen method, how often actual price exceeded the 80% upper bound (the 90th percentile) and the 95% upper bound (97.5th), and the average extra budget each implies versus the point forecast.
