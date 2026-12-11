# Step 5 pre-registration
Written 2026-12-11 14:49 UTC, before any Step 5 result was computed. The Step 4 per-model results were already known (listed there).

## Why the plan changed from the Step 4 proposal
The Step 4 proposal (main model plus one fixed average, full accuracy tables) answers "which model has the lowest average error". People who use food price forecasts, such as food-security analysts setting cash-transfer values or traders timing purchases, need answers to different questions:
1. Will the price rise sharply in the next 1-6 months? (an alert)
2. If I budget on this forecast, how often will I be caught short?
3. Which forecast do I use right now, given current conditions?
Step 4 also showed that gradient boosting wins in a shock and loses in calm periods. But "shock" was defined in hindsight (fixed dates), so it cannot tell a user when to switch in real time. Hence the additions below.

## Candidates (fixed now)
- naive; naive + seasonal factors ("benchmark": the agreed bar at h = 3, 6; naive is the bar at h = 1)
- SARIMA (reference only)
- GBM, no market id (model of record, with the Step 4 selection caveat)
- **Combination**: equal-weight average, in log space, of GBM (no market id) and the horizon's benchmark (naive at h = 1, naive + seasonal at h = 3, 6).
- **Real-time switch**: use GBM (no market id) when a shock signal is on at the origin, else the horizon's benchmark.
  Shock signal: |national momentum| at the origin, i.e. the absolute median 3-month log price change across all markets of that commodity using only data <= origin,
  is above the 75th percentile of the same quantity over all earlier months (expanding window, at least 36 earlier months; otherwise off).

## Accuracy
MAE (NGN/kg) and MASE (log scale, as Step 3) by commodity x market x horizon, by period, and overall.
Diebold-Mariano vs the horizon's benchmark, with Holm correction across the 21 commodity-level x horizon cells, separately for each candidate.

## Decision metrics (thresholds fixed now)
- **Rise alert**: forecast rise (log forecast minus log last observed price) above +10% at h = 1, +15% at h = 3, +20% at h = 6. Actual event: observed rise above the same threshold. Report precision, recall and F1 per commodity x horizon, for every candidate. Naive never alerts (recall 0), so it is the "no early-warning" reference.
- **Under-forecast risk** (budgeting): share of forecasts where the actual price exceeds the forecast by more than 10%, and mean shortfall. Plus mean signed log error (bias).
- Reported for all months and separately for months where the shock signal was on vs off.

## Decision rule for the recommendation (fixed now)
A candidate is recommended over the benchmark for a commodity x horizon only if it improves MASE by at least 5%, and does not worsen the 10%-under-forecast share by more than 2 percentage points.
Otherwise the recommendation is the benchmark, the simpler and more transparent option.
Holm-significant results are reported as stronger evidence; given the small number of series, requiring significance for every recommendation would rule out nearly everything, so it is not required.
