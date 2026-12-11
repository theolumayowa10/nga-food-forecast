# Step 1: Data audit, World Bank RTFP Nigeria (catalogue 4503)

Source: World Bank Microdata Library, "Monthly food price estimates by product and market", NGA_2021_RTFP_v02_M, file version 2026-11-17.
Canonical file: `data/raw/NGA_RTFP_mkt_2007_2026-11-17.zip` (official microdata download, one CSV, 17,686 rows x 137 columns, sha256 754f6b4a...cff25).
The first audit pass used the public Data API; the official file matches it exactly (same row count, and identical non-missing counts and column sums for rice, beans, yam, gari_fao, maize_fao and their c_ estimates).
Reproduce: `python -I src/audit.py data/raw/NGA_RTFP_mkt_2007_2026-11-17.zip reports/step1_audit_stats.json`.
All numbers below were computed on that pull. Nothing is estimated by me.

## Structure
- 74 "markets" x 239 months (2007-01 to 2026-11), every market has all 239 rows, no duplicate market-months. Currency NGN only.
- 7 of the 74 are aggregates, not markets: Market Average, Abuja (adm1 = "National Average"), North Central, North West, South East, South South, South West (adm1 = "Geopolitical Zone"). Real markets: 67.
- Geography is heavily skewed to the North-East (Borno, Yobe, Adamawa): the WFP humanitarian monitoring markets.
- `spatially_interpolated` is 0 for all 17,686 rows, so it does not help separate observed from estimated.

## Observed vs estimated
- Each product has a bare column (e.g. `rice`) plus `o_/h_/l_/c_` (open/high/low/close estimates), `inflation_` and `trust_`.
- The bare column is sparse; `c_` is filled for every row. I treat bare = observed survey price, `c_` = model estimate.
  Where both exist, `c_` equals the bare value in 85-88% of rows and differs in the rest (outlier adjustment), which supports this reading.
  The metadata does not state this definition in words; it is an inference from the data.

| Product (column) | Source family | Observed rows | % of rows | Markets with any obs | First obs | Last obs |
|---|---|---|---|---|---|---|
| rice | WFP | 2,706 | 15.3% | 64 | 2014 | 2026-11 |
| rice_fao | FAO/NBS | 1,711 | 9.7% | 13 | 2009 | 2026-09 |
| maize_fao | FAO/NBS | 1,886 | 10.7% | 13 | 2007 | 2026-09 |
| maize_flour | WFP | 2,221 | 12.6% | 51 | 2016 | 2026-11 |
| beans | WFP | 2,263 | 12.8% | 51 | 2016 | 2026-11 |
| gari_fao | FAO/NBS | 1,823 | 10.3% | 13 | 2007 | 2026-09 |
| yam | WFP | 3,352 | 19.0% | 65 | 2014 | 2026-11 |

- FAO series (rice_fao, maize_fao, gari_fao) cover the same 13 locations: Ibadan, Lagos, Monday, Kaura Namoda, Kano, Giwa, Gombe, plus Abuja (national average) and 5 geopolitical zones. Lagos and Giwa stop in 2025-01; reporting thins in 2025-26.
- WFP series (rice, beans, yam, maize_flour) are almost all Borno/Yobe markets. "Market Average" has a few observed rice (55) and yam (60) rows.
- Observation is patchy: median gap 2 months, median unbroken run 3 (rice) to 6 (beans, yam) months for WFP; 11-25 months for FAO. WFP coverage dips in 2022 (about 85 obs per product vs 200+ in other years).

## Units
- `components` (identical on every row) gives the quantity behind each product: rice 2.8 kg, beans 2.5 kg, yam 2.5 kg, maize_flour 2.1 kg (WFP); rice_fao, maize_fao, gari_fao 1 kg.
- Price levels are consistent with prices per that quantity (e.g. Dandume 2025-05: rice 5,189 per 2.8 kg = about 1,850/kg; rice_fao about 2,200/kg). This is inferred, not documented.
- Not stated anywhere I could read: whether `rice` is local or imported rice. The FAO tool lists both for Nigeria; which one feeds `rice_fao` is not in the metadata.

## Outliers (observed values only)
Rule: |log(price / median of up to 3 observed neighbours each side)| > 0.5, i.e. below 0.61x or above 1.65x.
- rice 50 / 2,706; beans 116 / 2,263; yam 133 / 3,352; maize_flour 99 / 2,221; rice_fao 7; maize_fao 8; gari_fao 8.
- WFP outliers are mostly one-month spikes that revert (e.g. Abba Gamaram rice 2017-08: 1,200 -> 2,350 -> 1,150). Kano rice_fao 2016-18 alternates between about 300 and 140, which looks like two different rice types or units mixed in one series.

## Leakage from estimated values
Evidence that `c_` (and o/h/l, inflation_, trust_) use information from after the month they describe:
1. Back-casting: estimates exist from 2007-01 for every market, years before the first observation (WFP series start 2014-16).
2. Two-sided gap filling: in gaps of 12 months or less, the estimate is closer to a log-linear interpolation between the observations before AND after the gap than to the last observation, in 60% (rice), 72% (beans), 67% (yam), 70% (maize_flour), 66% (rice_fao) of gap months (figures from src/audit.py on the official file; the browser pass gave 2-3 points higher). Median distance to the last observation 0.11-0.18 log vs 0.08-0.09 to the interpolation. (maize_fao 53%, gari_fao 43%: no clear signal.)
3. The dataset is revised with every release (the metadata says estimates are updated as new data arrive), and old versions are not available via the API, so no real-time vintage exists.
Conclusion: any estimated column used as a feature, or as a fill-in for missing lags, can leak future observed prices into the forecast.

## Usable series for 1/3/6-month backtesting
Illustrative eligibility rule: at least 60 observed months in total and at least 24 observed in the 36 months to 2026-11.
- rice (WFP): 5 markets (Bade (Gashua), Geidam, Gujba (Buni Yadi), Monday, Potiskum)
- beans: 9 markets; yam: 8 markets; maize_flour: 7 markets
- rice_fao, maize_fao, gari_fao: 1 market (Gombe) + 6 aggregates under this rule; Ibadan, Kano, Kaura Namoda, Monday fail mainly on thin 2025-26 reporting.
