# Step 6: Prediction intervals and their real coverage

Plan fixed before results: [step6_preregistration.md](step6_preregistration.md).
Reproduce: `python -I src/step6.py && python -I src/step6_aci.py && python -I src/plot_step6.py`.
Tables: reports/step6_*.csv (pre-registered methods), reports/step6_adaptive_*.csv (post-hoc method); every interval in step6_intervals.csv.gz and step6_intervals_adaptive.csv.gz.
Test: origins 2021-01 to 2026-10, 7,346 forecasts per point model, an interval issued for every one.

## 1. Pre-registered result: all methods under-cover
| Point forecast + method | 80% interval: coverage (miss above / below) | 95% interval: coverage (miss above / below) | cells passed (of 42) |
|---|---|---|---|
| Benchmark, A empirical | 74.3% (12.2 / 13.5) | 91.6% (4.0 / 4.5) | 17 |
| GBM, A empirical | 75.0% (10.4 / 14.6) | 92.4% (2.8 / 4.8) | 18 |
| GBM, B volatility-scaled | 74.4% (10.7 / 14.9) | 91.2% (3.3 / 5.5) | 17 |
| GBM, C scaled + shock-aware | 73.4% (11.2 / 15.4) | 90.7% (3.3 / 6.0) | 19 |
| Combination, A-C | 73.4-74.5% | 90.3-92.0% | 15-17 |

- Nominal 80% intervals contained the actual price about 74% of the time; nominal 95% about 91%. Only one method passes the overall test, and only at 95% (GBM-A, 92.4%). **By the pre-registered criteria, every method fails.**
- Volatility scaling and shock-awareness changed almost nothing. The pre-registered choice rule (most cells passed) selects GBM + C (19 of 42 cells), but its lead over GBM + A is within noise and A has a slightly better interval score (0.86 vs 0.87 at 80%).
- Width is the honest price of these markets: the median 80% interval for GBM is about 24% of the forecast wide at 1 month, 47% at 3 months and 69% at 6 months; for beans and yam (North-East markets) it is 85-165% wide at 3-6 months, meaning a 6-month beans forecast carries little usable information.

## 2. Why: intervals learn from the past regime
Coverage of GBM + C, nominal 80%, by period (fig9):

| Period | h=1 | h=3 | h=6 | which side misses |
|---|---|---|---|---|
| Pre-shock (2021 to May 2023) | 83% | 83% | 80% | balanced |
| Shock (Jun 2023 to Dec 2024) | 72% | 67% | 58% | actual **above** the upper bound 18-36% of the time |
| Post-shock (2025-26) | 78% | 69% | 60% | actual **below** the lower bound 17-40% of the time |

- In calm conditions the intervals are well calibrated. They fail at turning points, in both directions: too low when prices surge, too high when they fall back. Errors from the last 36 months describe the previous regime, so any method built from past errors lags a regime change by construction.
- The upper tail, the one that matters for budgets, is close to target overall (GBM-A misses above 10.4% vs 10% target at 80%; 2.8% vs 2.5% at 95%). Most of the overall shortfall in coverage comes from the 2025-26 price fall.

## 3. Post-hoc fix (not pre-registered, labelled as such)
Adaptive conformal inference (Gibbs and Candes, 2021): each tail's allowance is nudged after every observed outcome, wider after a miss, narrower after a hit; step size 0.01, not tuned.
- Overall coverage reaches 79.3% (80%) and 92.9% (95%) for GBM, but the median 80% interval widens from 44% to 67% of the forecast, and the interval score gets *worse* (1.03 vs 0.86). It buys coverage mainly by over-widening after the shock: 6-month upper bounds in 2025-26 sat a median 178% above the forecast.
- It still under-covers during the shock itself (73-75%), because it can only react after misses are observed, h months later.
- Verdict: not adopted as the default. It is a reasonable choice for users who value hitting the nominal rate over sharpness, and is documented as such.

## 4. Decision guidance: which bound to plan on
Using GBM + C (the pre-registered selection):

| Planning rule | Months caught short (h=1 / 3 / 6) | Median extra budget vs point forecast (h=1 / 3 / 6) |
|---|---|---|
| Point forecast | 52% / 52% / 57% (any shortfall) | 0 |
| Upper 80% bound (P90) | 9.7% / 11.2% / 13.1% | 14% / 31% / 53% |
| **P90, switching to P97.5 when the shock signal is on** | 7.2% / 8.5% / 9.3% | 15% / 34% / 59% |
| ...of which during the 2023-24 shock | 12.7% / 19.9% / 27.1% | |

- **Recommended for budgets and cash-transfer values: plan on the 90th percentile, and on the 97.5th percentile whenever the real-time shock signal is on.** Over 2021-26 that would have left a programme short in 7-9% of cases, against more than half for the point forecast.
- The cost is real: 6-month budgets carry a median 59% buffer above the point forecast. That is the uncertainty in these markets, not a modelling artefact; a shorter planning horizon (re-pricing every 1-3 months) is far cheaper (15-34%).
- The P90/P97.5 switching rule was designed after seeing the per-signal miss rates in this step (post-hoc). It uses only real-time information, but its performance here is optimistic until confirmed on new data.
- Even with it, 1 in 4 six-month budgets set during the 2023-24 surge would have been short. No method based on past errors protects against a regime change already under way; that limitation goes in the README.

## Caveats
- Coverage is pooled over markets: per market, 80% coverage ranges from 49% to 93% (143 market x horizon cells with 30+ forecasts), so intervals are only calibrated on average across markets.
- Errors within a month are correlated across markets (they share shocks), so the effective sample is smaller than 7,346 and the coverage estimates are less precise than the counts suggest.
