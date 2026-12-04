# ==================================================================================================
# FOURTH SERVICE - Machine Learning
# tests/test_profiles.py: the profiles on the offline dataset match the reference values.
# ==================================================================================================
"""Profiles on the offline dataset (no database needed): tables, features, profiles, saved models.

Expected values are reference results measured on stage 1.
"""
from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from app import anomalies, choose_k, data, station_profiles, trip_profiles
from app.models import ModelStore


# ---------------------------------------------------------------- tables

def test_trips_table(stage1):
    """Trip counts and flags of stage 1."""
    t = stage1.trips
    assert len(t) == 18579
    assert int(t["flag_short"].sum()) == 356 and int(t["flag_long"].sum()) == 91
    assert int(t["round_trip"].sum()) == 1057
    assert int((~t["start_in_network"]).sum()) == 14 and int((~t["end_in_network"]).sum()) == 105
    assert t["distance_km"].notna().sum() == 18574          # 5 trips have no end location


def test_status_intervals(stage1):
    """Number of state intervals of stage 1."""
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


# ---------------------------------------------------------------- station profiles

def test_station_features(stage1_features):
    """Station features of stage 1."""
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


<<<<<<< HEAD
def test_k_choice_of_the_station_profiles(station_models):
    """Every k from 2 to ML_K_MAX is measured and kept with the model; on stage 1 the profiles
    overlap, so the elbow decides."""
    assert [station_models[kind]["k_choice"]["k"] for kind in ("usage", "oper", "rhythm")] == [4, 4, 2]
    assert {station_models[kind]["k_choice"]["reason"] for kind in ("usage", "oper", "rhythm")} == {"elbow"}
    usage = {s["k"]: s for s in station_models["usage"]["k_choice"]["scores"]}
    assert list(usage) == list(range(2, choose_k.K_MAX + 1))
    assert usage[2]["silhouette"] == pytest.approx(0.274, abs=0.001)       # the best, but the profiles overlap
    assert station_models["usage"]["k_choice"]["elbow"] == 5
    assert not usage[5]["valid"] and round(usage[5]["min_share"] * 83) == 4   # a profile of 4 stations
    assert usage[4]["chosen"] and usage[4]["stability"] == pytest.approx(0.60, abs=0.005)
    oper = station_models["oper"]["k_choice"]["scores"]
    assert max(s["stability"] for s in oper) < choose_k.MIN_STABILITY      # no k is stable enough: size only
    rhythm = {s["k"]: s for s in station_models["rhythm"]["k_choice"]["scores"]}
    assert not rhythm[3]["valid"] and rhythm[3]["stability"] < choose_k.MIN_STABILITY


def test_station_profiles(stage1_features, station_models):
    """Profile sizes, names of known stations and silhouettes on stage 1."""
=======
def test_station_profiles(stage1_features, station_models):
    """Profile sizes, known stations and silhouettes of stage 1."""
>>>>>>> master
    labels, _ = station_profiles.assign(*stage1_features, station_models)
    assert labels["usage_profile"].value_counts().to_dict() == {
        "Short trips": 37, "Morning destination": 17, "Casual users": 15, "Net sender": 14}
    assert labels["oper_profile"].value_counts().to_dict() == {
        "Rarely empty": 29, "Low occupancy": 25, "Often empty": 15, "Often full": 14}
    assert labels["rhythm_profile"].value_counts().to_dict() == {"Evening destination": 56, "Morning destination": 27}
    assert labels.loc["JC115", "usage_profile"] == "Morning destination"     # Grove St PATH
    assert labels.loc["JC019", "usage_profile"] == "Net sender"              # Hilltop
    assert labels.loc["HB103", "usage_profile"] == "Casual users"            # South Waterfront Walkway
    assert labels.loc["JC009", "usage_profile"] == "Short trips"             # Hamilton Park
    assert station_models["usage"]["silhouette"] == pytest.approx(0.204, abs=0.001)
    assert station_models["oper"]["silhouette"] == pytest.approx(0.194, abs=0.001)
    assert station_models["rhythm"]["silhouette"] == pytest.approx(0.209, abs=0.001)


def test_profile_ids_follow_turnover(stage1_features, station_models):
    """Usage profile ids go from the least to the most used."""
    f = stage1_features[0]
    labels, _ = station_profiles.assign(*stage1_features, station_models)
    turnover = f.groupby(labels["usage_id"])["turnover"].median()
    assert list(turnover.index) == list(range(len(station_models["usage"]["order"])))
    assert turnover.is_monotonic_increasing


def test_station_without_trips_still_gets_a_profile(stage1_features, station_models):
    """Missing features are filled, so every station gets a profile."""
    f, dep_share, arr_share = (x.copy() for x in stage1_features)
    f.loc["JC008", station_profiles.USAGE_FEATURES] = np.nan
    dep_share.loc["JC008"] = 1 / 24
    labels, _ = station_profiles.assign(f, dep_share, arr_share, station_models)
    assert labels.loc["JC008", "usage_profile"] in station_models["usage"]["order"]


# ---------------------------------------------------------------- trip profiles

def test_trip_profiles(stage1, trip_model):
<<<<<<< HEAD
    """k chosen from the stage 1 trips and the trip profile sizes."""
    assert trip_model["k_choice"]["k"] == 4 and trip_model["k_choice"]["reason"] == "elbow"
=======
    """Trip profile sizes of stage 1."""
>>>>>>> master
    names = trip_profiles.assign(stage1.trips, trip_model)
    assert int(names.notna().sum()) == 18132
    assert names.value_counts().to_dict() == {
        "Short trips": 6709, "Long distances": 5177, "Fast trips": 4799, "Round trips": 1447}
    short = stage1.trips["flag_short"]
    assert names[short].map(lambda v: v is None).all()   # false starts are not profiled (None: NULL in MySQL)


# ---------------------------------------------------------------- saved models on new data

def test_saved_models_reproduce_the_labels(tmp_path, stage1, stage1_features, station_models, trip_model):
    """Saved and reloaded models give the same profiles."""
    store = ModelStore(str(tmp_path))
    store.save({**station_models, "trip": trip_model}, {"trained_at": "2024-03-20T00:00:00"})
    loaded = store.load()
    before, _ = station_profiles.assign(*stage1_features, station_models)
    after, _ = station_profiles.assign(*stage1_features, loaded)
    pd.testing.assert_frame_equal(before, after)
    assert trip_profiles.assign(stage1.trips, loaded["trip"]).equals(trip_profiles.assign(stage1.trips, trip_model))
    assert store.describe()["usage"]["profiles"] == station_models["usage"]["order"]
    assert store.describe()["usage"]["k_choice"]["k"] == len(station_models["usage"]["order"])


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
    assert labels["usage_profile"].nunique() == len(station_models["usage"]["order"]) and silhouette is not None
    sizes = labels["usage_profile"].value_counts()
    assert sizes.min() >= 5                            # no profile collapses on new data


def test_k_choice_rows_for_mysql(station_models, trip_model):
    """One row per model and k tested, with exactly one chosen k per model and its reason."""
    from app.service import k_choice_rows
    at = datetime(2024, 3, 20)
    rows = k_choice_rows({**station_models, "trip": trip_model}, at)
    ks = range(2, choose_k.K_MAX + 1)
    assert len(rows) == 4 * len(ks)
    chosen = {(r[1], r[3]): r[10] for r in rows if r[9]}
    assert chosen == {("usage", 4): "elbow", ("oper", 4): "elbow", ("rhythm", 2): "elbow", ("trip", 4): "elbow"}
    assert {r[2] for r in rows} == {"kmeans"} and all(r[0] == at for r in rows)
    assert all(r[10] is None for r in rows if not r[9])


# ---------------------------------------------------------------- anomalies

def test_extreme_station_is_flagged_as_anomaly(stage1_features, station_models):
    """A station with extreme values is flagged, and few stations are."""
    f = stage1_features[0].copy()
    f.loc["JC008", ["turnover", "net_flow", "empty_share"]] = [40.0, 0.9, 0.9]
    z = np.hstack([station_profiles.matrix(f, station_models["usage"]), station_profiles.matrix(f, station_models["oper"])])
    score, flagged = anomalies.detect(z, f.index)
    assert flagged["JC008"] and score.idxmax() == "JC008"
    assert flagged.sum() <= 0.1 * len(flagged)
