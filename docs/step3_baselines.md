# Step 3: Baselines (naive, seasonal naive)

Reproduce: `python -I src/backtest.py && python -I src/plot_step3.py`.
Outputs: reports/step3_series.csv (evaluated series), step3_baseline_forecasts.csv.gz (every forecast), step3_by_commodity_horizon.csv, step3_by_period.csv, step3_by_market.csv, figures/fig5_baselines_mase.png.

## Setup (as approved)
- Origins monthly 2019-01 to 2026-10; horizons 1, 3, 6 months. Scored only when a price was observed in the target month (2019-02 to 2026-11).
- Inputs: observed prices at or before the origin only. Origin skipped if the last observation is more than 3 months old.
- Series: 48 in total. Markets: rice 5, beans 9, yam 8 (WFP); maize 7, garri 7 (FAO). Aggregates: maize 6, garri 6 (Abuja national average + 5 zones).
- MASE on log price, scaled by the series' own mean one-step naive error over consecutive observed months up to the origin (at least 12 pairs). Logs keep the scale stable across the 2024 price jump. MAE is reported in NGN per kg.
- Periods by target month: pre-shock 2019-01 to 2023-05, shock 2023-06 to 2024-12, post-shock 2025-01 to 2026-11.
- How to read MASE: about 1 means "as accurate as the typical one-step naive error". Naive goes well above 1 at 3 and 6 months by construction, because prices drift further over longer horizons.

## Baselines
1. **Naive**: last observed price.
2. **Seasonal naive**: price observed 12 months before the target month; if missing, falls back to naive (WFP 15-20% of forecasts, FAO markets 4-6%, zones 0%).
3. **Naive + seasonal factors** (added by me, not in the original brief): last observed price adjusted by calendar-month effects estimated on training data only (pooled per commodity, winsorised, de-meaned so they carry no trend). Added because seasonal naive turned out to be a weak benchmark, and models in Step 4 should face the strongest simple baseline available.

## Results: MASE, all periods (n forecasts in brackets)

| Series | h | Naive | Seasonal naive | Naive + seasonal |
|---|---|---|---|---|
| rice, markets | 1 / 3 / 6 | **0.98** / **1.67** / **2.56** | 3.59 / 3.55 / 3.82 | 1.11 / 1.79 / 2.65 (n 332/313/294) |
| beans, markets | 1 / 3 / 6 | **0.93** / **1.81** / 2.77 | 3.72 / 3.83 / 4.12 | 1.04 / 1.85 / 2.77 (651/607/559) |
| yam, markets | 1 / 3 / 6 | **0.79** / 1.33 / 1.74 | 1.65 / 1.72 / 1.85 | 0.86 / **1.28** / **1.68** (596/558/515) |
| maize, markets | 1 / 3 / 6 | 1.21 / 2.62 / 3.69 | 5.52 / 5.62 / 5.90 | 1.21 / **2.47** / **3.60** (547/525/492) |
| garri, markets | 1 / 3 / 6 | **1.03** / **2.36** / 3.99 | 5.76 / 5.88 / 6.10 | 1.07 / 2.39 / **3.98** (547/525/492) |
| maize, zones | 1 / 3 / 6 | **0.99** / **2.36** / **4.16** | 7.15 / 7.26 / 7.43 | 1.08 / 2.48 / 4.35 (528/516/498) |
| garri, zones | 1 / 3 / 6 | **0.97** / **2.40** / **4.26** | 7.17 / 7.28 / 7.42 | 1.04 / 2.48 / 4.33 (528/516/498) |

Median absolute % error of naive (markets): rice 3.4 / 7.6 / 14.5%; beans 9.1 / 22.9 / 37.4%; yam 9.0 / 16.5 / 26.0%; maize 5.4 / 14.7 / 21.5%; garri 4.2 / 10.3 / 19.3% (h = 1 / 3 / 6).

## By period (full table: reports/step3_by_period.csv)
- The 2023-24 shock roughly doubles naive MASE at every horizon (e.g. maize markets h=6: 2.70 pre-shock, 6.44 shock; rice h=6: 1.77 vs 4.52).
- Seasonal naive is worst in the shock (MASE 10-14 for maize and garri), because copying last year's price misses a doubling.
- Seasonal naive beats naive in only one place: yam at 6 months pre-shock (1.23 vs 1.38) and post-shock (1.60 vs 1.69).
- Naive + seasonal factors beats naive post-shock at 3-6 months in all four seasonal commodities at market level (e.g. maize markets h=6: 3.09 vs 3.46; yam h=3: 1.25 vs 1.41), but loses pre-shock at 1 month for every commodity.

## By market (reports/step3_by_market.csv)
- Best baseline per market and horizon (36 market series): h=1 naive 29, naive+seasonal 7, seasonal naive 0; h=3 and h=6 naive 13, naive+seasonal 20, seasonal naive 3.
- Spread is wide: naive h=6 MASE ranges 1.30-2.56 across yam markets and 2.79-4.76 across maize markets.

## What this means for Step 4
- **The bar is naive**, not seasonal naive, at 1 month, and "naive + seasonal factors" at 3-6 months. Seasonal naive is a straw man in a high-inflation series and should not be the headline comparison; beating it proves nothing.
- At 1 month, naive is hard to beat: its median error is 3-9%. A model that only matches it has added nothing.
- The clearest opening for models: rice and yam spikes revert (Step 2), and 3-6 month horizons where seasonality matters. The shock period will likely defeat every model; I will report that honestly.

## Limitations of this step
- Series eligibility uses each series' full-sample coverage (including the test years). This is a mild look-ahead in which series are evaluated, not in any forecast.
- Periods overlap with horizons: a 6-month forecast scored in July 2023 was made in January 2023, before the shock.
