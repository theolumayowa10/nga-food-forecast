# Step 4: Models (SARIMA, gradient boosting)

Reproduce: `OMP_NUM_THREADS=1 python -I src/run_step4.py && python -I src/plot_step4.py` (about 5 minutes on 4 cores; SARIMA results are cached per series in reports/.sarima_cache).
Code: src/models.py (models), src/run_step4.py (scoring + significance), src/backtest.py (same tasks and metrics as Step 3).
Outputs: reports/step4_forecasts.csv.gz, step4_by_commodity_horizon.csv, step4_by_period.csv, step4_by_market.csv, step4_significance.csv, step4_sarima_orders.csv, step4_gbm_importance.csv, figures/fig6, fig7.

## Models
**SARIMA (one per series).** Log price on a monthly grid; missing months stay missing (the Kalman filter skips them, no interpolation). Each January, order chosen by AIC from (p,1,q)(P,0,Q)12 with p,q in {0,1}, (P,Q) in {(0,0),(1,0),(0,1)}, with or without drift (24 candidates), using data up to that origin only. Other months re-use those parameters and re-filter on the longer history. Chosen orders: a plain random walk (0,1,0) in 152 of 384 series-years; seasonal terms in 57; drift in 88.

**Gradient boosting (LightGBM).** One global model per horizon across all 5 commodities and all markets (including non-evaluated ones, for more training data). Target: log(price at t+h) minus log(last observed price). L1 loss. Refit every January on samples whose target month is before the refit month. Fixed hyperparameters (not tuned on the test period). Features, all from observed prices dated at or before the origin: age of last observation; changes vs 1, 2, 3, 6, 12 months earlier; 3/6/12-month means vs last; 12-month volatility; observation count; commodity-wide median change over the last 1 and 3 months across all markets ("national momentum"); the seasonal factor for the forecast path (same as the Step 3 baseline, estimated as of the origin); target month; commodity, source, aggregate flag; market id.
**GBM, no market id**: same, without the market id feature (ablation, see caveat below).

**Leakage diagnostics (not candidate models).** GBM plus World Bank estimate features from the final 2026-11-17 release:
- "origin estimates": the estimate for the origin month and its 3-month change, the sort of feature a practitioner might add without thinking;
- "target estimates": also the estimate for the target month.

## Headline results (all test months; full tables in reports/)
Benchmark = naive at h=1, naive + seasonal factors at h=3 and h=6 (as agreed). % change in MASE, negative = better; p = Diebold-Mariano test on the monthly mean loss difference, Newey-West (lag h).

| Series | h | SARIMA | GBM | GBM, no market id |
|---|---|---|---|---|
| rice, markets | 1 / 3 / 6 | +15* / +6 / +19 | +5 / +1 / +21 | +4 / -8 / -1 |
| beans, markets | 1 / 3 / 6 | +8* / +4 / +7 | +5 / +1 / +17 | +3 / +1 / +16 |
| yam, markets | 1 / 3 / 6 | +24* / +19* / +17* | +1 / -1 / +1 | +3 / 0 / -3 |
| maize, markets | 1 / 3 / 6 | +4* / +9 / +7 | -6 / -5 / -10 | -6 / -5 / -11 |
| garri, markets | 1 / 3 / 6 | 0 / -1 / +2 | -2 / -9 / -9 | -1 / -9 / -12 |
| maize, zones | 1 / 3 / 6 | +19* / +6 / +4 | -2 / -9 / -6 | -1 / -11 / -12 |
| garri, zones | 1 / 3 / 6 | +10* / +12 / +24 | -7 / -8 / -2 | -9* / -16 / -16 |
(* p < 0.05)

1. **SARIMA does not beat the baselines.** It is worse in 19 of 21 cells, significantly so in 9 (worst: yam, +17 to +24%). The two "wins" (garri markets, -0.4% and -0.8%) are noise. Per market, it beats the benchmark in 4-8 of 36 series. In data this noisy and gappy, estimated AR/MA terms and drift add variance without adding signal.
2. **GBM roughly ties the baselines overall.** It is better for maize and garri (5-16%) and worse for beans and rice at 6 months (+16 to +21%). Only one of 21 cells is significant at 5% (GBM no market id, garri zones, h=1, p=0.02); with 21 tests, one hit at 5% is what chance alone would produce. **I can't claim either model beats the baseline.**
3. **The overall tie hides a clear period pattern (fig7).** GBM beats the baseline in every commodity during the 2023-24 shock at h=3 and h=6 (15-36% better for most series; yam only 3-10%), because the national-momentum feature picks up a broad price surge earlier than any single market's history. In calm periods it is usually worse (post-shock +4 to +24%), because it keeps extrapolating momentum when prices are mean-reverting.
4. **Market id hurts.** It is the top feature by gain, and removing it improves 6-month MASE for rice (from +21% to -1%), garri zones (-2% to -16%) and yam. With only 5-9 markets per commodity, the model memorises market-level quirks. Caveat: I ran this ablation after seeing the first GBM results, so choosing it now is a form of test-set selection. It is reported as an ablation, and the gap is honestly a mild optimistic bias.

## Leakage: what the World Bank estimates do to a backtest
| | h=1 | h=3 | h=6 |
|---|---|---|---|
| GBM + origin estimates | -9% to +2% vs baseline (beans -7%, p=0.01; yam -5%, p=0.02) | -10% to -3% | -9% to +22% |
| GBM + target estimates | -67% to -88% (all p < 0.001) | -84% to -92% | -84% to -92% |

- Adding the estimate *for the target month* makes the model look 4-10 times more accurate than anything else. It is close to reading the answer: the estimate was fitted with the observed target price.
- The subtler leak is more dangerous: estimates dated only up to the forecast origin produce small "significant" gains at 1 month for beans and yam, the only significant GBM gains in the study apart from the one above. Those estimates were smoothed using prices observed after the origin (Step 1), so the gain would not exist in real time. This is exactly the kind of result that would get a model shipped and then quietly fail.

## Recommendations for Step 5 (for your approval)
1. Carry forward naive, naive + seasonal factors, SARIMA and GBM (no market id) into the final backtest report; drop the leaky variants from candidates but keep the leakage section as a headline finding.
2. Treat "GBM no market id" as the model of record, and state the selection caveat in the README.
3. Add one pre-registered combination, decided now before seeing results: the simple average of GBM (no market id) and the benchmark baseline in log space. Averaging usually keeps most of the shock-period gain while cutting calm-period losses. If it doesn't help, I'll report that.
4. Step 5 then delivers the full per commodity x market x horizon MAE/MASE tables, a Holm-adjusted version of the significance tests, and the per-market win counts.
