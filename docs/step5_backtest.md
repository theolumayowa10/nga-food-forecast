# Step 5: Rolling-origin backtest and decision value

Plan fixed before results: [step5_preregistration.md](step5_preregistration.md). Reproduce: `python -I src/step5.py && python -I src/plot_step5.py` (after src/run_step4.py).
Tables in reports/: step5_by_commodity_horizon.csv, step5_by_market.csv (every commodity x market x horizon), step5_by_period.csv, step5_by_signal.csv, step5_by_horizon.csv, step5_significance.csv, step5_recommendation.csv; every forecast in step5_forecasts.csv.gz.
Test set: 48 series, origins 2019-01 to 2026-10, scored only on observed prices: 3,729 / 3,560 / 3,348 forecasts per model at h = 1 / 3 / 6.

## What changed from the Step 4 proposal, and why
Average error alone does not tell a food-security analyst or a trader what to do. Before running anything I added: a real-time "shock signal" and a switching rule (Step 4's shock period was defined with hindsight, so it can't guide a live decision); rise-alert precision and recall; under-forecast risk; and a fixed decision rule for the final recommendation. All of it is in the pre-registration.

## 1. Accuracy (MASE; % vs the horizon's benchmark: naive at h=1, naive + seasonal at h=3, 6)

| Series | h=1 GBM / combo | h=3 GBM / combo | h=6 GBM / combo |
|---|---|---|---|
| rice, markets | +4% / +1% | -8% / -8% | -1% / -4% |
| beans, markets | +3% / 0% | +1% / -1% | +16% / +4% |
| yam, markets | +3% / +1% | 0% / -2% | -3% / -5% |
| maize, markets | -6% / -5% | -5% / -4% | -11% / -7% |
| garri, markets | -1% / -2% | -9% / -7% | -12% / -8% |
| maize, zones | -1% / -3% | -11% / -9% | -12% / -9% |
| garri, zones | -9% / -7% | -16% / -11% | -16% / -12% |

- After Holm correction for 21 tests per model, exactly one improvement is significant: the combination for garri zones at h=1 (-7.5%, Holm p = 0.013). SARIMA is significantly *worse* in 5 cells (yam h=1 and h=3, rice h=1, maize zones h=1, beans h=1: Holm p < 0.05).
- The combination's gains are smaller than GBM's but far steadier: its raw p-values are below 0.05 in 7 cells, against 1 for GBM. It never loses more than 4.5%; GBM loses up to 16% (beans h=6).
- MAE in NGN per kg, all series (h = 1 / 3 / 6): naive 51 / 102 / 156; GBM 52 / 98 / 155; combination 50 / 97 / 150.

## 2. The real-time shock signal
The signal (commodity-wide 3-month price move above its historical 75th percentile, computed from past data only) was on in 15-27% of test months.

| MASE | h=1 | h=3 | h=6 |
|---|---|---|---|
| Signal on: best baseline | 1.23 | 2.59 | 3.54 |
| Signal on: GBM | 1.18 (-4%) | 2.12 (-18%) | 3.12 (-12%) |
| Signal off: best baseline | 0.92 | 1.95 | 3.20 |
| Signal off: GBM | 0.91 (-1%) | 1.91 (-2%) | 3.11 (-3%) |

- GBM's advantage is concentrated in months when prices are moving fast across the country, and the signal identifies those months in real time.
- But GBM does **not** lose when the signal is off, so the switch rule (GBM only when the signal is on) does worse than using GBM all the time: pooled over all series, the switch is 1-5% better than the benchmark, GBM alone 2-7%. The calm-period losses seen in Step 4 come from the 2025-26 *price decline*, a turning point, not from calm months in general. The switch rule is therefore not recommended. That is a pre-registered idea that didn't work, reported as such.

## 3. Decision metrics
**Early warning of large rises** (+10% within 1 month, +15% within 3, +20% within 6):

| h | events | Naive + seasonal: caught / precision | GBM: caught / precision | Combination: caught / precision |
|---|---|---|---|---|
| 1 | 684 | 4% / 20% | 2% / 25% | 0% / 33% |
| 3 | 1,007 | 5% / 35% | 19% / 61% | 6% / 56% |
| 6 | 1,271 | 4% / 47% | 27% / 59% | 11% / 62% |

- Naive never warns. Only GBM gives usable early warning: at 3-6 months it flags about 1 in 5 large rises, and 6 in 10 of its alerts are right. Nothing predicts 1-month jumps.
- The combination halves GBM's alert rate; averaging damps exactly the signal an early-warning user needs.

**Budgeting risk** (actual price more than 10% above the forecast):

| h | Naive | Naive + seasonal | GBM | Combination |
|---|---|---|---|---|
| 1 | 18% | 19% | 17% | 17% |
| 3 | 36% | 39% | 32% | 35% |
| 6 | 51% | 52% | 45% | 49% |

- Every point forecast is biased low (median-type forecasts during a 7-year period of mostly rising prices): mean bias at h=6 is -11% for the baselines and -7.5% for GBM.
- A budget set on any point forecast 6 months ahead would be more than 10% short about half the time. **Point forecasts should not be used for budgets**; the upper end of a calibrated interval should (Step 6).

## 4. When to use which forecast
Applying the pre-registered rule (at least 5% better MASE than the benchmark without raising the 10%-shortfall share by more than 2 points):

| Use | Rice | Beans | Yam | Maize | Garri |
|---|---|---|---|---|---|
| Price level, 1 month | Naive | Naive | Naive | GBM (markets); naive (zones) | Naive (markets); GBM (zones) |
| Price level, 3 months | GBM | Naive + seasonal | Naive + seasonal | Naive + seasonal (markets); GBM (zones) | GBM |
| Price level, 6 months | Switch* | Naive + seasonal | Naive + seasonal | GBM | GBM |
| Early warning of large rises, 3-6 months | GBM alerts | GBM alerts | GBM alerts | GBM alerts | GBM alerts |
| Budgets, cash-transfer values | Upper prediction bound (Step 6), never the point forecast | | | | |

*Rice h=6: the switch rule passes the rule by a small margin (-5.2%); GBM alone does not (-0.6%). That is weak evidence, and I would present rice at 6 months as "no model clearly better than naive + seasonal".

Senior-reviewer judgement on top of the rule: where the rule selects GBM, the combination is a defensible, more conservative alternative (smaller gains, much steadier, never badly wrong). For a public-facing price bulletin I would publish the combination as the headline number and use GBM only for alerts.

## Honest caveats
- One significant result after multiple-testing correction. The evidence is "GBM helps for maize and garri and during fast-moving markets, roughly ties elsewhere", not "GBM beats baselines".
- Evaluated series are 48, mostly Borno/Yobe for rice, beans and yam (Step 1). Results don't transfer to Lagos or Kano rice markets.
- GBM without market id was chosen after seeing Step 4 results (Step 4 caveat). Thresholds, the combination, the switch and the decision rule were fixed before Step 5 ran.
