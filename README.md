# Forecasting Nigerian food prices by market: an honest backtest

Monthly price forecasts 1, 3 and 6 months ahead for rice, maize, beans, garri and yam across Nigerian markets, built on the World Bank's Real-Time Food Prices data. It answers what a food buyer or analyst needs to know: *how much will prices move, how sure are we, when should I worry, and how much should I budget?*

## Main findings

- **Simple forecasts are hard to beat.** At 3 to 6 months ahead, gradient boosting improves maize and garri forecasts by 5-16%. Elsewhere it ties the simple benchmarks, and only one improvement is statistically significant after correcting for multiple tests.
- **It gives some early warning of large price rises**, and is the only method that does. At 3 to 6 months it catches 1 in 5, and 6 in 10 of its alerts are right.
- **Data leakage would have flattered the models.** Using the World Bank's own modelled estimates as inputs makes them look 67-92% better than they are, so only observed prices are used.

![Power BI dashboard: yam, 6-month outlook](powerbi/dashboard_screenshot.png)

*The dashboard above shows one selection (yam, 6 months), so its alert figures differ from the pooled ones in the findings.*

## Contents
- [Data and the leakage problem](#data-and-the-leakage-problem)
- [Approach](#approach)
- [Results](#results)
- [When to use which forecast](#when-to-use-which-forecast)
- [Limitations](#limitations)
- [Reproduce](#reproduce)
- [Power BI](#power-bi)
- [Repository layout](#repository-layout)
- [Licence and data credit](#licence-and-data-credit)

## Data and the leakage problem
Source: World Bank Microdata Library, catalogue 4503, Nigeria market-level file version 2026-11-17 (17,686 rows, 74 "markets", Jan 2007 to Nov 2026). See [data/README.md](data/README.md) for download and attribution.

Each product has two kinds of values:
- an **observed** survey price (bare column, e.g. `rice`), present in only 10-19% of rows;
- a **model estimate** (`c_rice` and friends) filled in for every row by the World Bank's machine-learning imputation.

The estimates are fitted on the whole history and revised every release. In gaps between observations they sit closer to the *next* observed price than to the last one in 60-72% of gap months for rice, beans and yam ([audit](docs/step1_data_audit.md)). So this project:
- trains and evaluates on **observed prices only**;
- never uses the estimates as inputs;
- shows, in a separate diagnostic, how badly they would inflate results ([Step 4](docs/step4_models.md)).

Other data facts that shape every result: 7 of the 74 "markets" are national or zone averages; rice, beans and yam come from WFP and are almost all Borno and Yobe markets in the North-East; maize and garri come from FAO for 7 markets plus the averages. Rice type (local or imported) is not stated in the source.

## Approach
| Step | What | Write-up |
|---|---|---|
| 1 | Data audit: units, gaps, outliers, coverage, observed vs estimated, leakage | [docs/step1_data_audit.md](docs/step1_data_audit.md) |
| 2 | EDA: trend, seasonality, volatility, regions | [docs/step2_eda.md](docs/step2_eda.md) |
| 3 | Baselines: naive, seasonal naive, and naive + seasonal factors | [docs/step3_baselines.md](docs/step3_baselines.md) |
| 4 | SARIMA per series; global LightGBM per horizon; leakage diagnostics | [docs/step4_models.md](docs/step4_models.md) |
| 5 | Pre-registered backtest with decision metrics | [plan](docs/step5_preregistration.md), [results](docs/step5_backtest.md) |
| 6 | Pre-registered conformal prediction intervals and their real coverage | [plan](docs/step6_preregistration.md), [results](docs/step6_intervals.md) |
| 7 | Live forecasts and Power BI tables | [powerbi/README.md](powerbi/README.md) |

Design choices a reviewer should check:
- **Rolling origin**, monthly from 2019-01 to 2026-10, horizons 1/3/6. A forecast is scored only if a price was actually observed in the target month, and uses only observations dated at or before the origin (no forecast if the last one is more than 3 months old). 48 series, about 10,600 forecasts per model.
- **MASE on log prices**, scaled by each series' own one-step naive error up to the origin, so the 2024 price doubling doesn't swamp the metric. MAE in NGN/kg is reported alongside.
- **The bar is the best simple baseline**, not a straw man: naive at 1 month, naive adjusted by seasonal factors at 3-6 months. Seasonal naive (same month last year) turned out to be badly wrong in an inflationary series, so beating it would prove nothing.
- **Significance**: Diebold-Mariano on monthly mean loss differences with Newey-West errors, Holm-corrected across 21 cells.
- **Periods**: pre-shock (2019 to May 2023), shock (Jun 2023 to Dec 2024), post-shock (2025-26). Because these are hindsight labels, Step 5 also uses a **real-time shock signal** (commodity-wide 3-month price move above its historical 75th percentile).
- **Pre-registration**: Steps 5 and 6 wrote their methods, thresholds and decision rules down (timestamped) before any result was computed. Post-hoc additions are labelled as such.
- **Leakage tests** (`tests/`): rewriting the future must not change any feature, seasonal factor or training history at an origin.

## Results
SARIMA is worse than a naive forecast almost everywhere. Prediction ranges are well calibrated in calm markets but under-cover at turning points (nominal 80% ranges held 74% of outcomes over 2021-26).

![Models vs baseline](reports/figures/fig6_models_vs_baseline.png)

**Accuracy** (MASE, % vs best simple baseline; negative = better; full tables in `reports/step5_*`):

| Series | 1 month | 3 months | 6 months |
|---|---|---|---|
| Rice, 5 markets | GBM +4%, SARIMA +15% | GBM -8% | GBM -1% |
| Beans, 9 markets | GBM +3% | GBM +1% | GBM +16% |
| Yam, 8 markets | GBM +3%, SARIMA +24% | GBM 0% | GBM -3% |
| Maize, 7 markets | GBM -6% | GBM -5% | GBM -11% |
| Garri, 7 markets | GBM -1% | GBM -9% | GBM -12% |
| Maize, 6 zone/national averages | GBM -1% | GBM -11% | GBM -12% |
| Garri, 6 zone/national averages | GBM -9% | GBM -16% | GBM -16% |

- Typical error of the naive forecast (median absolute %, by commodity): 3-9% at 1 month, 8-23% at 3 months, 15-37% at 6 months. Models move these by a few points at most.
- Gradient boosting's advantage is concentrated in fast-moving markets: when the real-time shock signal is on, it is 18% better than the baselines at 3 months; when off, 2%. It doesn't lose in calm months, so a "switch to GBM only in shocks" rule did worse than using it all the time (a pre-registered idea that failed).
- **Leakage diagnostic**: adding the World Bank estimate for the target month makes GBM 67-92% "better" than the baseline. Even estimates dated no later than the forecast origin produce small "significant" 1-month gains that would vanish in real time.

**Decisions** ([Step 5](docs/step5_backtest.md), [Step 6](docs/step6_intervals.md)):
- Every point forecast runs low (prices mostly rose over 2019-26): a budget set on the 6-month point forecast would have been more than 10% short half the time.
- Planning on the 90th percentile, and on the 97.5th when the shock signal is on, would have left a budget short in 7-9% of cases over 2021-26 (median buffer: +15% at 1 month, +59% at 6 months). This rule was chosen after seeing Step 6 results and still fails mid-surge: 1 in 4 six-month budgets set during 2023-24 would have been short.

![Decision view](reports/figures/fig8_decision_view.png)
![Interval coverage](reports/figures/fig9_interval_coverage.png)

## When to use which forecast
| Use | Rice | Beans | Yam | Maize | Garri |
|---|---|---|---|---|---|
| Price, 1 month | Naive | Naive | Naive | GBM (markets), naive (zones) | Naive (markets), GBM (zones) |
| Price, 3 months | GBM | Naive + seasonal | Naive + seasonal | Naive + seasonal (markets), GBM (zones) | GBM |
| Price, 6 months | No clear winner* | Naive + seasonal | Naive + seasonal | GBM | GBM |
| Early warning of large rises (3-6 months) | GBM alerts | GBM alerts | GBM alerts | GBM alerts | GBM alerts |
| Budgets, transfer values | Upper bound: P90, or P97.5 when the shock signal is on | | | | |

*The pre-registered rule picks the switch rule for rice at 6 months by a small margin (-5%), which I treat as no clear winner. For a public bulletin, the average of GBM and the baseline is a steadier headline number (never more than 4.5% worse than the baseline), with GBM used for alerts.

## Limitations
- **Small, regional evidence base.** 48 series; rice, beans and yam are almost all Borno and Yobe conflict-affected markets. Results do not transfer to Lagos or Kano rice markets.
- **Weak statistical evidence.** One improvement survives multiple-testing correction. The honest claim is "GBM helps for maize and garri and in fast-moving markets", not "GBM beats the baselines".
- **Test-set reuse.** All model choices after Step 4 were made on the same 2019-26 backtest. The "no market id" GBM variant was chosen after seeing Step 4 results, and the budget rule after seeing Step 6 results. Both are labelled, but their performance is optimistic until confirmed on new months.
- **Intervals lag regime changes.** Built from the last 36 months of errors, they under-cover in surges and in falls. Pooled over markets, so individual markets range from 49% to 93% coverage at nominal 80%.
- **Data revisions.** The World Bank revises this dataset every release; observed prices may also be revised. No historical vintages are available, so the backtest cannot replicate exactly what was known in real time.
- **Units and products** are inferred from the dataset's `components` field (e.g. rice priced per 2.8 kg), not documented, and rice type is unknown.
- **Live coverage gap.** No live forecast for maize and garri at zone level or for Gombe: their last observation is 2026-05.
- No exogenous drivers (exchange rate, fuel price, rainfall, conflict events) were used. They are the obvious next step, and need real-time vintages to be added without leakage.

## Reproduce
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# put the raw zip in data/raw/ (see data/README.md), then:
bash run_all.sh        # about 10 minutes on 4 cores; ends by running the leakage tests
```
Every number in the docs comes from `reports/*.csv` produced by this pipeline.

## Power BI
A Power BI report built on the same results: one page, plus the same page in a grayscale "Paper Quiet" theme (sidebar buttons switch between them). Pick a food and a horizon (1, 3 or 6 months) to see:
- the headline: how many markets have a rise alert, and the figure to budget on;
- the price path with the forecast and its 80% and 95% ranges;
- each market's budget figure and 80% range on one shared scale, with alert badges;
- the evidence: whether past 80% ranges held in calm, shock and decline periods, how often alerts came true, and which forecast had the lowest backtest error. The model in use is the simple benchmark unless another model cuts its error (MASE) by at least 5% without raising under-forecasts by more than 2 points (the pre-registered Step 5 rule), so the dark bar is not always the lowest. For yam at 6 months, the combination (1.60) is 4.8% better than the benchmark (1.68): too small to switch.

![Paper Quiet page](powerbi/dashboard_screenshot_paper.png)

Open `powerbi/dashboard/NGA Food Price Outlook.pbip` in Power BI Desktop (charts use the free Deneb custom visual, which Power BI loads from AppSource). Data loads from this repository's public CSVs, so allow anonymous web access when asked, then click Refresh. The report is generated by `python -I powerbi/build_dashboard.py`. Star-schema CSVs and column definitions: [powerbi/README.md](powerbi/README.md).

## Repository layout
```
src/        common.py (data), audit.py, eda.py, backtest.py (framework + baselines), models.py (SARIMA, LightGBM),
            run_step4.py, step5.py, step6.py, step6_aci.py, forecast.py, plot_*.py
tests/      leakage guards
docs/       step-by-step write-ups and pre-registrations
reports/    result tables (.csv) and figures/
powerbi/    Power BI tables, data dictionary, and the two-page dashboard (dashboard/, build_dashboard.py)
data/       raw data goes in data/raw/ (not committed)
```

## Licence and data credit
Code and write-ups: [MIT licence](LICENSE), by Mayowa Oluyole ([@theolumayowa10](https://github.com/theolumayowa10)).

Data: the price tables in `reports/` and `powerbi/` are derived from the World Bank's *Monthly food price estimates by product and market, Nigeria* (Andrée, B. P. J., World Bank Microdata Library, catalogue 4503, version 2026-11-17), used under the World Bank's terms of use. The raw file is not included; see [data/README.md](data/README.md). The World Bank is not responsible for this analysis.

Dashboard art: food photos from Wikimedia Commons (CC BY-SA 4.0) and Unsplash (Unsplash License), credited in [powerbi/design/photos/CREDITS.md](powerbi/design/photos/CREDITS.md); the dashboard images built from the CC BY-SA photos are shared under CC BY-SA 4.0. Icons from [Phosphor Icons](https://phosphoricons.com) (MIT). Charts drawn with [Deneb](https://deneb-viz.github.io) and Vega-Lite.
