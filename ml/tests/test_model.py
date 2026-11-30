"""Unit tests for the clustering and anomaly detection (no database needed).

Run from ml/:  python -m pytest -q
"""
import numpy as np
import pandas as pd
import pytest

from app.features import DISPLAY_COLUMNS, FEATURE_COLUMNS
from app.model import anomalies, fit

RNG = np.random.default_rng(0)


def synthetic(n_per_group=20, outlier=True) -> pd.DataFrame:
    """Three clear groups of stations (low, medium and high use), plus one extreme station."""
    rows = []
    for level, turnover in enumerate((0.5, 1.5, 3.0)):
        for i in range(n_per_group):
            rows.append({
                "station_id": f"S{level}{i:02d}",
                "trips_per_dock_per_day": turnover + RNG.normal(0, 0.1),
                "net_flow_per_dock": RNG.normal(0, 0.05),
                "mean_duration_s": 600 - 100 * level + RNG.normal(0, 20),
                "pct_ebike": 0.4 + 0.1 * level + RNG.normal(0, 0.02),
                "pct_casual": 0.3 - 0.05 * level + RNG.normal(0, 0.02),
                "occupancy_rate": 0.5 + RNG.normal(0, 0.05),
                "pct_time_empty": 0.05 + 0.05 * level + RNG.normal(0, 0.01),
                "pct_time_full": 0.02 + RNG.normal(0, 0.005),
                "net_flow": 0.0,
            })
    if outlier:   # like Grove St PATH: far more arrivals than departures
        rows.append({**rows[-1], "station_id": "OUTLIER", "net_flow_per_dock": 2.0, "net_flow": 26.0,
                     "trips_per_dock_per_day": 3.2})
    return pd.DataFrame(rows).set_index("station_id")


def test_feature_columns_are_per_dock():
    assert "net_flow_per_dock" in FEATURE_COLUMNS
    assert "net_flow" not in FEATURE_COLUMNS and "net_flow" in DISPLAY_COLUMNS


def test_finds_the_three_groups():
    k, score, clusters, _ = fit(synthetic(outlier=False))
    assert k == 3
    assert score > 0
    # every synthetic group lands entirely in one cluster
    for level in range(3):
        assert clusters.filter(like=f"S{level}", axis=0).nunique() == 1


def test_clusters_numbered_by_turnover():
    f = synthetic(outlier=False)
    _, _, clusters, centroids = fit(f)
    assert list(centroids["trips_per_dock_per_day"]) == sorted(centroids["trips_per_dock_per_day"])
    assert clusters["S000"] == 0 and clusters["S200"] == clusters.max()


def test_extreme_station_does_not_get_its_own_cluster():
    _, _, clusters, _ = fit(synthetic())
    assert clusters.value_counts().min() > 1


def test_extreme_station_is_flagged_as_anomaly():
    score, flagged = anomalies(synthetic())
    assert flagged["OUTLIER"]
    assert score.idxmax() == "OUTLIER"
    assert flagged.sum() <= 0.1 * len(flagged)


def test_too_few_stations():
    with pytest.raises(ValueError):
        fit(synthetic(n_per_group=1, outlier=False))
