# ==================================================================================================
# FOURTH SERVICE - Machine Learning
# data.py: reads the stations, trips and station states of a time window from MySQL (notebook 01).
# ==================================================================================================
"""Data preparation (notebook 01): the tables the profiles are built from.

The tables have the same columns as the CSV files of notebook 01, but they are read from MySQL and
cover a time window [start, end):

  stations   station_id -> name, city, lat, lon, capacity
  trips      one row per trip completed in the window (ended_at inside it), with distance, speed,
             energy, time features and the notebook's flags (start/end in network, round trip,
             short, long)
  intervals  the state of every station over time: each status row lasts until the next row of the
             same station, the last one until the end of the window, and the state a station had
             when the window starts is carried into it
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

EARTH_RADIUS_KM = 6371.0088
# Same values as the Processor, from .env (see .env.example)
EBIKE_WH_PER_KM = float(os.environ["EBIKE_WH_PER_KM"])
SHORT_S = int(os.environ["OUTLIER_SHORT_S"])   # under 1 min: false start (undock and re-dock)
LONG_S = int(os.environ["OUTLIER_LONG_S"])     # over 3 h: bike not returned properly, or an exceptional ride



class NotReady(Exception):
    """The data a request needs is not there yet (the API answers 422)."""


STATUS_COLUMNS = {
    "num_bikes_available": "bikes", "num_ebikes_available": "ebikes", "num_bikes_disabled": "bikes_disabled",
    "num_docks_available": "docks", "num_docks_disabled": "docks_disabled",
}
TRIP_COLUMNS = ("trip_id", "rideable_type", "member_casual", "started_at", "ended_at", "duration_s",
                "start_station_id", "end_station_id", "start_lat", "start_lng", "end_lat", "end_lng")


@dataclass(frozen=True)
class Window:
    """Time window [start, end) of event time."""
    start: datetime
    end: datetime

    @property
    def days(self) -> float:
        """Length of the window in days."""
        return (self.end - self.start).total_seconds() / 86400

    def as_dict(self) -> dict:
        """Start and end as ISO text, for JSON."""
        return {"start": self.start.isoformat(), "end": self.end.isoformat()}


@dataclass
class Tables:
    """The three tables of one window (stations, trips, state intervals)."""
    stations: pd.DataFrame
    trips: pd.DataFrame
    intervals: pd.DataFrame
    window: Window


def floor_day(t: datetime) -> datetime:
    """Midnight at the start of the day of t."""
    return t.replace(hour=0, minute=0, second=0, microsecond=0)


def next_hour(t: datetime) -> datetime:
    """First full hour after t, so that the window [.., next_hour(t)) includes t."""
    return t.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)


def haversine_km(lat1, lon1, lat2, lon2):
    """Great-circle distance in km; works on whole columns at once."""
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(a))


def prepare_trips(raw: pd.DataFrame, stations: pd.DataFrame) -> pd.DataFrame:
    """Notebook 01, section 3. raw has the columns of the trips table (TRIP_COLUMNS)."""
    t = raw.rename(columns={"trip_id": "ride_id", "rideable_type": "bike_type", "member_casual": "user_type"}).copy()
    t["started_at"] = pd.to_datetime(t["started_at"])
    t["ended_at"] = pd.to_datetime(t["ended_at"])
    t["duration_s"] = pd.to_numeric(t["duration_s"], errors="coerce")
    for col in ("start_lat", "start_lng", "end_lat", "end_lng"):
        t[col] = pd.to_numeric(t[col], errors="coerce")

    # Flags of notebook 01: start and end inside the network, round trip
    in_network = set(stations.index)
    t["start_in_network"] = t["start_station_id"].isin(in_network)
    t["end_in_network"] = t["end_station_id"].isin(in_network)
    t["round_trip"] = t["start_station_id"].notna() & (t["start_station_id"] == t["end_station_id"])

    # Straight-line distance: official station coordinates where available, the trip's own otherwise
    s_lat = t["start_station_id"].map(stations["lat"]).fillna(t["start_lat"])
    s_lon = t["start_station_id"].map(stations["lon"]).fillna(t["start_lng"])
    e_lat = t["end_station_id"].map(stations["lat"]).fillna(t["end_lat"])
    e_lon = t["end_station_id"].map(stations["lon"]).fillna(t["end_lng"])
    t["distance_km"] = haversine_km(s_lat.astype(float), s_lon.astype(float), e_lat.astype(float), e_lon.astype(float))
    t.loc[t["round_trip"], "distance_km"] = 0.0
    t["speed_kmh"] = t["distance_km"] / (t["duration_s"] / 3600)
    t.loc[t["duration_s"] <= 0, "speed_kmh"] = np.nan

    # Energy: only e-bikes use a battery (Wh per km from .env)
    t["is_ebike"] = (t["bike_type"] == "electric_bike").astype(int)
    t["is_member"] = (t["user_type"] == "member").astype(int)
    t["energy_wh"] = EBIKE_WH_PER_KM * t["distance_km"] * t["is_ebike"]

    # Time features and the outlier flags (too short, too long)
    t["hour"] = t["started_at"].dt.hour
    t["is_weekend"] = t["started_at"].dt.dayofweek >= 5
    t["end_hour"] = t["ended_at"].dt.hour
    t["end_weekend"] = t["ended_at"].dt.dayofweek >= 5
    t["duration_min"] = t["duration_s"] / 60
    t["flag_short"] = t["duration_s"] < SHORT_S
    t["flag_long"] = t["duration_s"] > LONG_S
    return t


def prepare_intervals(status: pd.DataFrame, window: Window) -> pd.DataFrame:
    """Notebook 01, section 4. status: rows of station_status (with seq), including the last row
    before window.start of each station."""
    iv = status.rename(columns={"ts": "start", **STATUS_COLUMNS}).copy()
    iv["start"] = pd.to_datetime(iv["start"])
    iv = iv.sort_values(["station_id", "start", "seq"] if "seq" in iv else ["station_id", "start"], kind="stable")
    for col in STATUS_COLUMNS.values():
        iv[col] = iv[col].astype(int)

    # Each state lasts until the next row of the same station; then cut to the window
    iv["end"] = iv.groupby("station_id")["start"].shift(-1).fillna(pd.Timestamp(window.end))
    iv["start"] = iv["start"].clip(lower=pd.Timestamp(window.start))
    iv["end"] = iv["end"].clip(upper=pd.Timestamp(window.end))
    iv["duration_s"] = (iv["end"] - iv["start"]).dt.total_seconds()
    iv = iv[iv["duration_s"] > 0].copy()

    iv["occupancy"] = iv["bikes"] / (iv["bikes"] + iv["docks"]).replace(0, np.nan)
    iv["is_empty"] = iv["bikes"] == 0
    iv["is_full"] = iv["docks"] == 0
    return iv


# ---------------------------------------------------------------- MySQL

def _read(conn, sql: str, params: tuple = ()) -> pd.DataFrame:
    """Runs a SELECT and returns the rows as a DataFrame."""
    cur = conn.cursor()
    try:
        cur.execute(sql, params)
        cols = [c[0] for c in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=cols)
    finally:
        cur.close()


def load_stations(conn) -> pd.DataFrame:
    """The stations table, indexed by station_id."""
    st = _read(conn, "SELECT station_id, name, city, lat, lon, capacity FROM stations ORDER BY station_id")
    return st.set_index("station_id").astype({"lat": float, "lon": float, "capacity": int})


def load_tables(conn, window: Window) -> Tables:
    """Stations, trips and state intervals of one window, read from MySQL."""
    stations = load_stations(conn)
    raw = _read(conn, f"SELECT {', '.join(TRIP_COLUMNS)} FROM trips "
                      "WHERE ended_at >= %s AND ended_at < %s AND duration_s IS NOT NULL",
                (window.start, window.end))
    # Status rows in the window, plus the last row before it of each station (its state at the start)
    cols = "seq, station_id, ts, " + ", ".join(STATUS_COLUMNS)
    status = _read(conn, f"SELECT {cols} FROM station_status WHERE ts >= %s AND ts < %s "
                         f"UNION ALL "
                         f"SELECT {', '.join('s.' + c.strip() for c in cols.split(','))} FROM station_status s "
                         "JOIN (SELECT station_id, MAX(seq) AS seq FROM station_status WHERE ts < %s "
                         "GROUP BY station_id) prev USING (station_id, seq)",
                   (window.start, window.end, window.start))
    conn.commit()
    trips = prepare_trips(raw if len(raw) else pd.DataFrame(columns=TRIP_COLUMNS), stations)
    intervals = prepare_intervals(status, window) if len(status) else pd.DataFrame(
        columns=["station_id", "start", "end", "duration_s", "occupancy", "is_empty", "is_full",
                 *STATUS_COLUMNS.values()])
    return Tables(stations, trips, intervals, window)


def offline_window(conn) -> Window | None:
    """Whole days covered by the offline dataset (rows loaded from stage1_offline.jsonl)."""
    row = _read(conn, "SELECT MIN(t0) AS t0, MAX(t1) AS t1 FROM ("
                      "SELECT MIN(ts) AS t0, MAX(ts) AS t1 FROM station_status WHERE source = 'stage1' "
                      "UNION ALL SELECT MIN(ended_at), MAX(ended_at) FROM trips WHERE source = 'stage1') x").iloc[0]
    conn.commit()
    if pd.isna(row["t0"]) or pd.isna(row["t1"]):
        return None
    t0, t1 = pd.Timestamp(row["t0"]).to_pydatetime(), pd.Timestamp(row["t1"]).to_pydatetime()
    return Window(floor_day(t0), floor_day(t1) + timedelta(days=1))


def latest_event_time(conn) -> datetime | None:
    """Newest event time in the database (None when it is empty)."""
    row = _read(conn, "SELECT GREATEST(COALESCE((SELECT MAX(ts) FROM station_status), '1970-01-01'), "
                      "COALESCE((SELECT MAX(ended_at) FROM trips), '1970-01-01'), "
                      "COALESCE((SELECT MAX(started_at) FROM trips), '1970-01-01')) AS t").iloc[0]
    conn.commit()
    t = pd.Timestamp(row["t"])
    return None if t.year == 1970 else t.to_pydatetime()   # 1970: no rows at all


def load_unprofiled_trips(conn, until: datetime, stations: pd.DataFrame) -> pd.DataFrame:
    """Completed trips (ended before `until`) that have no row in trip_profiles yet."""
    raw = _read(conn, f"SELECT {', '.join('t.' + c for c in TRIP_COLUMNS)} FROM trips t "
                      "LEFT JOIN trip_profiles p ON p.trip_id = t.trip_id "
                      "WHERE p.trip_id IS NULL AND t.ended_at < %s AND t.duration_s IS NOT NULL", (until,))
    conn.commit()
    return prepare_trips(raw if len(raw) else pd.DataFrame(columns=TRIP_COLUMNS), stations)
