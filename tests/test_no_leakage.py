"""Leakage guards: features and baselines at an origin must not change when the future changes."""
import os, sys
import numpy as np, pandas as pd, pytest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.chdir(ROOT)
from common import observed_panel
from models import build_features
from backtest import SeasonalNaiveAdjusted, select_series, forecast_tasks, LAST_DATA

CUT = pd.Timestamp("2022-06-01")


@pytest.fixture(scope="module")
def panels():
    p = observed_panel()
    q = p.copy()
    q.loc[q.price_date > CUT, "price"] *= 3.0  # rewrite the future
    q["price_per_kg"] = q.price / (p.price / p.price_per_kg)
    return p, q


def test_features_ignore_future(panels):
    p, q = panels
    fp, fq = build_features(p), build_features(q)
    key = ["commodity", "mkt_name", "origin"]
    cols = [c for c in fp.columns if not c.startswith(("y", "est")) and c not in key + ["t"]]
    a = fp[fp.origin <= str(CUT.to_period("M"))].set_index(key)[cols].sort_index()
    b = fq[fq.origin <= str(CUT.to_period("M"))].set_index(key)[cols].sort_index()
    pd.testing.assert_frame_equal(a, b)


def test_seasonal_factors_ignore_future(panels):
    p, q = panels
    T = CUT.to_period("M")
    for c in ["rice", "maize", "beans", "garri", "yam"]:
        assert SeasonalNaiveAdjusted(p).effects(c, T) == pytest.approx(SeasonalNaiveAdjusted(q).effects(c, T))


def test_tasks_use_only_past_and_observed_targets(panels):
    p, _ = panels
    for i, t in enumerate(forecast_tasks(p, select_series(p))):
        assert t["hist"].index.max() <= t["origin"]
        assert t["target_date"] > t["origin"] and t["target_date"] <= LAST_DATA
        assert (t["origin"] - t["hist"].index.max()).n <= 3
        if i > 3000:
            break
