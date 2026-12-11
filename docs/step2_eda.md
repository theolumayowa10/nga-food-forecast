# Step 2: Exploratory data analysis (observed prices only)

Data: official file NGA_RTFP_mkt_2007_2026-11-17. Only observed (bare-column) prices are used; no estimated values.
Columns: rice = `rice` (WFP, 2.8 kg unit, type unconfirmed), maize = `maize_fao`, beans = `beans` (2.5 kg), garri = `gari_fao`, yam = `yam` (2.5 kg). Prices converted to NGN/kg for comparison only.
Reproduce: `python -I src/eda.py` (writes reports/step2_eda_stats.json, two CSV tables and reports/figures/fig1-4).
"Real markets" excludes the 7 aggregates. Monthly changes use only pairs of consecutive observed months.

## 1. Trend: two regimes, then a fall
Median price per kg across real markets (NGN):

| | 2019 | 2021 | 2023 | 2024 | 2025 | 2026 (Jan-Nov) |
|---|---|---|---|---|---|---|
| rice | 357 | 570 | 935 | 1,854 | 1,786 | 1,429 |
| maize | 94 | 210 | 325 | 733 | 671 | 377 |
| beans | 208 | 529 | 540 | 1,528 | 1,040 | 1,025 |
| garri | 148 | 331 | 399 | 948 | 821 | 505 |
| yam | 178 | 245 | 499 | 1,125 | 1,200 | 1,200 |

- 2024 median year-on-year change: rice +101%, maize +140%, beans +225%, garri +124%, yam +124%.
- 2025-26 reverses for most: rice -5% (2025) and -21% (2026), beans -44% (2025), maize -54% and garri -46% in 2026 (but only 9 FAO year-on-year pairs in 2026, so weak evidence). Yam stays flat at the 2024 level.
- Earlier swings are also large: beans fell about 75% from early 2018 to early 2020 then quadrupled by 2021. The fall is gradual quarter by quarter, so it does not look like a unit change, but I cannot verify the cause from this data.
- Implication: any backtest must cover the 2023-24 surge and the 2025-26 decline. Averages over the whole period will hide that models behave very differently in each.

## 2. Seasonality: strong for four, weak for rice
Month effects on monthly log changes, with year effects removed, market-clustered joint test (all p < 0.001):

| | amplitude (peak to trough) | peak | trough |
|---|---|---|---|
| rice | 5.5% | Aug | Jun |
| maize | 14.4% | Jul | Dec |
| garri | 16.5% | Jun | Dec |
| yam | 28.4% | Jul | Dec |
| beans | 29.0% | Aug | Jan |

- Pattern matches a lean season mid-year and harvest-season lows late in the year for maize, yam and beans.
- Rice seasonality is statistically detectable but small relative to its monthly noise (SD 0.136).
- Implication: seasonal naive should help at 3-6 months for beans, yam, maize and garri, but copying last year's level will be badly off whenever the price level moved 50-200% in a year. That is a known weakness of seasonal naive in this data, not a bug.

## 3. Volatility: high and unequal
SD of monthly log change, real markets, all years:
- yam 0.225 (27% of monthly moves exceed +-20%), beans 0.204 (25%), rice 0.136 (8%), garri 0.116 (10%), maize 0.109 (9%).
- By market (36+ consecutive pairs): yam ranges 0.09-0.34, rice 0.05-0.20, beans 0.16-0.28.
- Peaks: 2017-18 for the WFP (North-East) series; 2023-24 for maize, garri, beans; 2025 for rice. 2022 was unusually calm (and also the year with fewest WFP observations).
- Monthly changes are negatively autocorrelated for rice (-0.22) and yam (-0.19): one-month spikes tend to reverse. Maize (+0.09) and garri (+0.16) show mild momentum.
- Implication: intervals must be wide and series-specific; beans and yam forecasts will carry much more error than maize and garri. Mean reversion in rice and yam gives a model something real to exploit over naive at 1 month.

## 4. Regional differences
- Maize vs national average (Abuja), mean gap: South South +36%, South East +31%, South West +1%, North Central -12%, North West -21%. Garri: South East +13%, South South +8%, North West -2%, North Central -7%, South West -9%.
- Borno vs Yobe (median log price, matched months): yam +35% (120 months), rice +14% (117), beans +3% (106).
- Cross-market dispersion (SD of log price across markets) is 0.1-0.3 for most products, but yam jumps to about 0.5 in 2018-22. Which markets reported changed over those years, so part of this is composition, not real divergence.
- Geography caveat (from Step 1): rice, beans and yam are almost entirely Borno/Yobe. Results do not represent Nigeria's main markets for those products.

## Figures
- reports/figures/fig1_trend.png: price per kg, median and interquartile range across real markets
- reports/figures/fig2_seasonality.png: seasonal profiles
- reports/figures/fig3_volatility.png: volatility by year
- reports/figures/fig4_dispersion.png: cross-market dispersion by year
