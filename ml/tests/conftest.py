# ==================================================================================================
# FOURTH SERVICE - Machine Learning
# tests/conftest.py: shared test data (the dataset files, no database).
# ==================================================================================================
"""Fixtures: the offline dataset read from the JSON files, in the shape the database returns.

Run from ml/:  python -m pytest -q
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

# The app reads its settings from the environment. Run on the host, the tests use the reference
# values of .env.example (loaded before the app is imported); in the container, docker-compose.yml
# passes the values of .env.
EXAMPLE = Path(__file__).resolve().parents[2] / ".env.example"
if EXAMPLE.exists():
    for line in EXAMPLE.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and value and not line.lstrip().startswith("#"):
            os.environ[key.strip()] = value.strip()

import pandas as pd  # noqa: E402
import pytest  # noqa: E402

from app import data, station_profiles, trip_profiles  # noqa: E402

DATASET = Path(__file__).resolve().parents[2] / "dataset-IdC-2627"
STAGE1_WINDOW = data.Window(datetime(2024, 3, 13), datetime(2024, 3, 20))


def read_stage(path: Path):
    """(raw trips, status rows) with the columns of the trips and station_status tables."""
    events = pd.read_json(path, lines=True, dtype=False, convert_dates=False)
    ended = events[events["type"] == "trip_ended"].rename(columns={"ride_id": "trip_id"})
    trips = ended[list(data.TRIP_COLUMNS)].copy()
    for col in ("started_at", "ended_at"):
        trips[col] = pd.to_datetime(trips[col].str[:19])      # local time, offset dropped (as stored)
    status = events[events["type"] == "station_status"][
        ["seq", "station_id", "ts", *data.STATUS_COLUMNS]].copy()
    status["ts"] = pd.to_datetime(status["ts"].str[:19])
    return trips, status


@pytest.fixture(scope="session")
def stations() -> pd.DataFrame:
    """The 83 stations from stations.json."""
    st = pd.DataFrame(json.load(open(DATASET / "stations.json")))
    return st.set_index("station_id")[["name", "city", "lat", "lon", "capacity"]].sort_index()


@pytest.fixture(scope="session")
def stage1(stations) -> data.Tables:
    """The stage 1 tables for the 7 days of the offline dataset."""
    trips, status = read_stage(DATASET / "stage1_offline.jsonl")
    return data.Tables(stations, data.prepare_trips(trips, stations),
                       data.prepare_intervals(status, STAGE1_WINDOW), STAGE1_WINDOW)


@pytest.fixture(scope="session")
def stage1_features(stage1):
    """Station features of stage 1."""
    return station_profiles.station_features(stage1)


@pytest.fixture(scope="session")
def station_models(stage1_features):
    """Station models fitted on stage 1, with as many bootstrap samples as the service (the
    stability decides which k are valid)."""
    return station_profiles.fit(*stage1_features)


@pytest.fixture(scope="session")
def trip_model(stage1):
    """Trip model fitted on stage 1."""
    return trip_profiles.fit(stage1.trips)
