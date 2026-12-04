# ==================================================================================================
# FOURTH SERVICE - Machine Learning
# tests/test_profiles.py: the service gives the same results as the course notebooks.
# ==================================================================================================
"""The service reproduces the course notebooks on the offline dataset (no database needed).

Expected values are the outputs printed in notebooks 01 to 03 (ml/notebooks/).
"""
from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from app import anomalies, data, station_profiles, trip_profiles
from app.models import ModelStore


# ---------------------------------------------------------------- notebook 01: tables

def test_trips_table_matches_notebook_01(stage1):
    """Trip counts and flags are the ones of notebook 01."""
    t = stage1.trips
    assert len(t) == 18579
    assert int(t["flag_short"].sum()) == 356 and int(t["flag_long"].sum()) == 91
    assert int(t["round_trip"].sum()) == 1057
    assert int((~t["start_in_network"]).sum()) == 14 and int((~t["end_in_network"]).sum()) == 105
    assert t["distance_km"].notna().sum() == 18574          # 5 trips have no end location


def test_status_intervals_match_notebook_01(stage1):
    """Number of state intervals is the one of notebook 01."""
    assert len(stage1.intervals) == 16559
    assert stage1.intervals["station_id"].nunique() == 83


def test_state_before_the_window_is_carried_into_it():
    """A station keeps the state it had before the window starts."""
    status = pd.DataFrame({"seq": [1, 2], "station_id": ["A", "A"],
                           "ts": [datetime(2024, 3, 1, 10), datetime(2024, 3, 2, 6)],
                           "num_bikes_available": [0, 5], "num_ebikes_available": [0, 1], "num_bikes_disabled": [0, 0],
                           "num_docks_available": [10, 5], "num_docks_disabled": [0, 0]})
    w = data.Window(datetime(2024, 3, 2), datetime(2024, 3, 3))
    iv = data.prepare_intervals(status, w)
    assert list(iv["duration_s"]) == [6 * 3600, 18 * 3600]       # empty from 00:00 to 06:00, then 5 bikes
    assert list(iv["is_empty"]) == [True, False]


# ---------------------------------------------------------------- notebook 02: station profiles

def test_station_features_match_notebook_02(stage1_features):
    """Station features are the ones of notebook 02."""
    f, dep_share, arr_share = stage1_features
    assert f.loc["JC008", "turnover"] == pytest.approx(8.18, abs=0.005)
    assert f.loc["JC109", "am_balance"] == pytest.approx(0.71, abs=0.005)
    assert f.loc["JC103", "empty_share"] == pytest.approx(0.43, abs=0.005)
    assert f.loc["HB503", "full_share"] == pytest.approx(0.26, abs=0.005)
    assert f["turnover"].mean() == pytest.approx(3.08, abs=0.005)
    assert f["energy_wh_day"].mean() == pytest.approx(285.842, abs=0.001)
    assert f["docks_disabled"].max() == pytest.approx(2.669, abs=0.001)
    assert dep_share.shape == (83, 24) and np.allclose(dep_share.sum(axis=1), 1)
    assert not f[station_profiles.USAGE_FEATURES + station_profiles.OPER_FEATURES].isna().any().any()


def test_station_profiles_match_notebook_02(stage1_features, station_models):
    """Profile sizes, known stations and silhouettes are the ones of notebook 02."""
    labels, _ = station_profiles.assign(*stage1_features, station_models)
    assert labels["usage_profile"].value_counts().to_dict() == {
        "Busy residential": 37, "Commuter destination": 17, "Leisure": 15, "Low-use": 14}
    assert labels["oper_profile"].value_counts().to_dict() == {"Balanced": 42, "Often empty": 24, "Often full": 17}
    assert labels["rhythm_profile"].value_counts().to_dict() == {
        "All-day mix": 47, "Morning destination": 18, "Morning origin": 18}
    assert labels.loc["JC115", "usage_profile"] == "Commuter destination"    # Grove St PATH
    assert labels.loc["JC019", "usage_profile"] == "Low-use"                 # Hilltop
    assert labels.loc["HB103", "usage_profile"] == "Leisure"                 # South Waterfront Walkway
    assert labels.loc["JC009", "usage_profile"] == "Busy residential"        # Hamilton Park
    assert station_models["usage"]["silhouette"] == pytest.approx(0.204, abs=0.001)
    assert station_models["oper"]["silhouette"] == pytest.approx(0.219, abs=0.001)
    assert station_models["rhythm"]["silhouette"] == pytest.approx(0.138, abs=0.001)


def test_profile_ids_follow_turnover(stage1_features, station_models):
    """Usage profile ids go from the least to the most used."""
    f = stage1_features[0]
    labels, _ = station_profiles.assign(*stage1_features, station_models)
    turnover = f.groupby(labels["usage_id"])["turnover"].median()
    assert list(turnover.index) == [0, 1, 2, 3] and turnover.is_monotonic_increasing


def test_station_without_trips_still_gets_a_profile(stage1_features, station_models):
    """Missing features are filled, so every station gets a profile."""
    f, dep_share, arr_share = (x.copy() for x in stage1_features)
    f.loc["JC008", station_profiles.USAGE_FEATURES] = np.nan
    dep_share.loc["JC008"] = 1 / 24
    labels, _ = station_profiles.assign(f, dep_share, arr_share, station_models)
    assert labels.loc["JC008", "usage_profile"] in station_profiles.ORDER["usage"]


# ---------------------------------------------------------------- notebook 03: trip profiles

def test_trip_profiles_match_notebook_03(stage1, trip_model):
    """Trip profile sizes are the ones of notebook 03."""
    names = trip_profiles.assign(stage1.trips, trip_model)
    assert int(names.notna().sum()) == 18132
    assert names.value_counts().to_dict() == {
        "Classic ride": 5103, "Short classic hop": 3428, "Short e-bike hop": 3239, "E-bike ride": 3145,
        "Long, slow ride": 1860, "Loop / round trip": 1357}
    short = stage1.trips["flag_short"]
    assert names[short].map(lambda v: v is None).all()   # false starts are not profiled (None: NULL in MySQL)


# ---------------------------------------------------------------- notebook 04: saved models on new data

def test_saved_models_reproduce_the_labels(tmp_path, stage1, stage1_features, station_models, trip_model):
    """Saved and reloaded models give the same profiles."""
    store = ModelStore(str(tmp_path))
    store.save({**station_models, "trip": trip_model}, {"trained_at": "2024-03-20T00:00:00"})
    loaded = store.load()
    before, _ = station_profiles.assign(*stage1_features, station_models)
    after, _ = station_profiles.assign(*stage1_features, loaded)
    pd.testing.assert_frame_equal(before, after)
    assert trip_profiles.assign(stage1.trips, loaded["trip"]).equals(trip_profiles.assign(stage1.trips, trip_model))
    assert store.describe()["usage"]["profiles"] == station_profiles.ORDER["usage"]


def test_stage2_window_gets_profiles(stations, station_models, trip_model):
    """A 7-day window that ends in stage 2 (both files, as in the database at that moment)."""
    from tests.conftest import DATASET, read_stage
    t1, s1 = read_stage(DATASET / "stage1_offline.jsonl")
    t2, s2 = read_stage(DATASET / "stage2_online.jsonl")
    w = data.Window(datetime(2024, 3, 15, 18), datetime(2024, 3, 22, 18))
    trips = pd.concat([t1, t2])
    trips = trips[(trips["ended_at"] >= w.start) & (trips["ended_at"] < w.end)]
    status = pd.concat([s1, s2])
    status = status[status["ts"] < w.end]
    tables = data.Tables(stations, data.prepare_trips(trips, stations), data.prepare_intervals(status, w), w)
    labels, silhouette = station_profiles.assign(*station_profiles.station_features(tables), station_models)
    assert labels["usage_profile"].nunique() == 4 and silhouette is not None
    sizes = labels["usage_profile"].value_counts()
    assert sizes.min() >= 5                            # no profile collapses on new data


# ---------------------------------------------------------------- anomalies

def test_extreme_station_is_flagged_as_anomaly(stage1_features, station_models):
    """A station with extreme values is flagged, and few stations are."""
    f = stage1_features[0].copy()
    f.loc["JC008", ["turnover", "net_flow", "empty_share"]] = [40.0, 0.9, 0.9]
    z = np.hstack([station_profiles.matrix(f, station_models["usage"]), station_profiles.matrix(f, station_models["oper"])])
    score, flagged = anomalies.detect(z, f.index)
    assert flagged["JC008"] and score.idxmax() == "JC008"
    assert flagged.sum() <= 0.1 * len(flagged)
