# Power BI tables

Plain CSVs, one row per fact, ISO months (`YYYY-MM`), prices in Nigerian naira (NGN). Every table has both the source unit price and `_per_kg` columns; use `_per_kg` to compare commodities. Regenerate with `python -I src/forecast.py`.

## Model (star schema)
- `dim_market` (key `market`) -> `fact_forecast_latest`, `fact_backtest`, `fact_prices_history`, `fact_metrics_by_market` on `market`.
- `dim_commodity` (key `commodity`) -> the same facts on `commodity`.
- Optional date table on `month` / `target_month` (convert the text column to a date at the first of the month in Power Query).

## Tables
| Table | Grain | What it's for |
|---|---|---|
| `fact_forecast_latest` | commodity x market x horizon, origin 2026-11 | Live forecasts for 2026-12, 2027-02, 2027-05 |
| `fact_backtest` | commodity x market x origin x horizon x model, 2021-2026 | How past forecasts and intervals performed |
| `fact_prices_history` | commodity x market x month, 2007-2026 | Observed prices, plus the World Bank estimate flagged separately |
| `fact_metrics_by_market` | commodity x market x horizon x model | MAE, MASE, bias, alert precision/recall (Step 5) |
| `dim_market` | market | Admin areas, coordinates (for map visuals), aggregate flag |
| `dim_commodity` | commodity | Source, unit (kg per quoted price), caveats |

## Key columns in `fact_forecast_latest`
| Column | Meaning |
|---|---|
| `status` | `ok`, or why no forecast was issued (last observation more than 3 months old) |
| `recommended_model` | The model Step 5 recommends for this commodity, level and horizon |
| `recommended_model_used_now` | What that means today (the "switch" rule resolves to GBM or benchmark from the shock signal) |
| `forecast_recommended` | Point forecast to display |
| `recommended_p10` / `recommended_p90` | Nominal 80% range. In backtests it held about 74% of outcomes, less at turning points (docs/step6_intervals.md) |
| `recommended_p025` / `recommended_p975` | Nominal 95% range (held about 91%) |
| `budget_bound` | Figure to budget on: P90, or P97.5 when `shock_signal_on` is true |
| `gbm_rise_alert` | True if gradient boosting expects a rise above +10% (1 month), +15% (3) or +20% (6). Backtest precision about 60% at 3-6 months, catching 1 in 5 large rises |
| `shock_signal_on` | Commodity-wide 3-month price move is above its historical 75th percentile |
| `forecast_benchmark`, `forecast_gbm`, `forecast_combination` | All candidate point forecasts, for comparison |

## Key columns in `fact_backtest`
`model` (benchmark, gradient boosting, combination), `actual`, `forecast`, `p10`/`p90` (80%), `p025`/`p975` (95%), `inside_80`, `inside_95`, `abs_pct_error`, `period` (pre-shock / shock / post-shock), `shock_on`.

## Suggested report pages
1. **Outlook**: map of markets coloured by `gbm_expected_change_pct` at 6 months; table of `forecast_recommended_per_kg` with the 80% range; alert icons from `gbm_rise_alert`.
2. **Budget planner**: `budget_bound_per_kg` vs `last_observed_price_per_kg` by market and horizon.
3. **Track record**: line of `actual_per_kg` vs `forecast_per_kg` with a `p10_per_kg`-`p90_per_kg` band, sliced by market and model; card with coverage = average of `inside_80`.

## Caveats to show on the report
- No live forecasts for maize and garri at zone level or for Gombe: the source's last observation for them is 2026-05, more than 3 months before the forecast date.
- `fact_prices_history.wb_estimate` is the World Bank's model estimate, not an observation. It was never used for training or evaluation (it leaks future prices; docs/step1_data_audit.md, docs/step4_models.md).
