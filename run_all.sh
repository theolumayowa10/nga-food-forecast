#!/usr/bin/env bash
# Reproduce every result, figure and Power BI table from the raw World Bank file (about 10 minutes on 4 cores).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"
# re-enter the repo before every step (some network file systems drop the working directory)
py() { cd "$ROOT" && python -I "$@"; }
RAW=data/raw/NGA_RTFP_mkt_2007_2026-11-17.zip
[ -f "$RAW" ] || { echo "Missing $RAW - see data/README.md"; exit 1; }
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1   # avoid CPU oversubscription in parallel SARIMA
py src/audit.py "$RAW" reports/step1_audit_stats.json > /dev/null   # Step 1
py src/eda.py > /dev/null                                           # Step 2
py src/backtest.py > /dev/null
py src/plot_step3.py       # Step 3
py src/run_step4.py > /dev/null
py src/plot_step4.py      # Step 4
py src/step5.py > /dev/null
py src/plot_step5.py          # Step 5
py src/step6.py > /dev/null                                          # Step 6
py src/step6_aci.py > /dev/null
py src/plot_step6.py
py src/forecast.py > /dev/null                                      # Step 7: live forecasts + Power BI tables
cd "$ROOT" && python -m pytest -q tests                                                  # leakage guards
echo "Done. See reports/, reports/figures/ and powerbi/."
