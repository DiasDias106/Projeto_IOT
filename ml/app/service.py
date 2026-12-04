# ==================================================================================================
# FOURTH SERVICE - Machine Learning
# service.py: trains the profiles, assigns stations and trips to them, writes the results to MySQL.
# ==================================================================================================
"""Training and assignment of the profiles, with the writes to MySQL.

train()   fits the station and trip models on the offline dataset (stage 1, as the specification
          asks), saves them with joblib and makes the first assignment.
assign()  computes the station features over the last WINDOW_DAYS of event time (the same length
          as the training data, so the features are comparable), assigns every station to the saved
          profiles, flags anomalous stations and gives a profile to every trip completed since the
          last call. Profiles are never re-clustered on new data, so a profile keeps its meaning and
          its evolution over time can be compared (notebook 04, section 6).
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import sklearn
from mysql.connector import Error as MySQLError, errorcode

from . import anomalies, data, station_profiles, trip_profiles
from .models import ModelStore

log = logging.getLogger(__name__)
INSERT_BATCH = 2000   # trip profiles written per INSERT
CLUSTERINGS = ("usage", "oper", "rhythm", "trip")


def _round(v, digits: int = 4):
    """Rounds a number for JSON; None and NaN become None."""
    return None if v is None or pd.isna(v) else round(float(v), digits)


def display_features(tables: data.Tables, features: pd.DataFrame) -> pd.DataFrame:
    """Values the dashboard shows for each station (in the units it already uses)."""
    st, days = tables.stations, tables.window.days
    dep = tables.trips[tables.trips["start_in_network"]]
    normal = dep[~dep["flag_short"] & ~dep["flag_long"]]
    out = pd.DataFrame(index=st.index)
    out["trips_per_dock_per_day"] = features["departures"] / st["capacity"] / days
    out["net_flow"] = (features["arrivals"] - features["departures"]) / days        # bikes per day
    out["net_flow_per_dock"] = out["net_flow"] / st["capacity"]
    out["mean_duration_s"] = normal.groupby("start_station_id")["duration_s"].mean()
    out["pct_ebike"] = features["ebike_share"]
    out["pct_casual"] = features["casual_share"]
    out["occupancy_rate"] = features["occupancy"]
    out["pct_time_empty"] = features["empty_share"]
    out["pct_time_full"] = features["full_share"]
    return out.astype(float).fillna(0.0)


def k_choice_rows(models: dict[str, dict], trained_at: datetime) -> list[tuple]:
    """Rows of the k_choice table: every k tested by every clustering model at this training."""
    rows = []
    for kind in CLUSTERINGS:
        c = models[kind]["k_choice"]
        rows += [(trained_at, kind, c["algorithm"], s["k"], s["inertia"], s["silhouette"], s["stability"],
                  s["min_share"], s["valid"], s["chosen"], c["reason"] if s["chosen"] else None)
                 for s in c["scores"]]
    return rows


class ProfileService:
    """Trains the profile models and assigns stations and trips to them."""
    def __init__(self, store: ModelStore):
        """Keeps the store of the saved models."""
        self.store = store

    # ------------------------------------------------------------ training

    def train(self, conn) -> dict:
        """Fits every model on stage 1, saves them and makes the first assignment."""
        # Training data: the whole days of stage 1
        window = data.offline_window(conn)
        if window is None:
            raise data.NotReady("the offline dataset (stage 1) is not loaded yet")
        tables = data.load_tables(conn, window)
        features, dep_share, arr_share = station_profiles.station_features(tables)
        models = station_profiles.fit(features, dep_share, arr_share)
        models["trip"] = trip_profiles.fit(tables.trips)

        labels, _ = station_profiles.assign(features, dep_share, arr_share, models)
        kept = tables.trips[trip_profiles.keep(tables.trips)]
        trip_names = trip_profiles.assign(kept, models["trip"])
        trip_table = trip_profiles.profile_table(kept, trip_names).reindex(models["trip"]["order"])
        trip_choice = models["trip"]["k_choice"]
        meta = {"trained_at": window.end.isoformat(), "window": window.as_dict(), "sklearn": sklearn.__version__,
                "training_summary": {
                    **station_profiles.summary(models, features, labels),
                    "trip": {"k": len(models["trip"]["order"]), "k_chosen_by": trip_choice["reason"],
                             "elbow": trip_choice["elbow"], "weight": trip_profiles.WEIGHT,
                             "silhouette": round(models["trip"]["silhouette"], 3),
                             "trips": {p: {c: _round(v, 3) for c, v in row.items()}
                                       for p, row in trip_table.iterrows()}}}}
        self.store.save(models, meta)
        log.info("models trained on %s to %s and saved", window.start, window.end)
        self._save_k_choice(conn, window.end, models)

        cur = conn.cursor()
        try:   # trip profiles always come from the current models
            cur.execute("DELETE FROM trip_profiles")
            conn.commit()
        finally:
            cur.close()
        first = self.assign(conn, at=window.end)
        return {"status": "trained", "window": window.as_dict(), "models": meta["training_summary"],
                "first_assignment": first}

    def _save_k_choice(self, conn, trained_at: datetime, models: dict[str, dict]) -> None:
        """Writes the measures of every k tested to k_choice (replacing a training on the same data)."""
        cur = conn.cursor()
        try:
            cur.execute("DELETE FROM k_choice WHERE trained_at = %s", (trained_at,))
            cur.executemany("INSERT INTO k_choice (trained_at, model, algorithm, k, inertia, silhouette, stability, "
                            "min_share, valid, chosen, reason) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                            k_choice_rows(models, trained_at))
            conn.commit()
        except MySQLError as exc:
            conn.rollback()
            if exc.errno != errorcode.ER_NO_SUCH_TABLE:
                raise
            # A database created before this table: the profiles still work
            log.warning("no k_choice table (run scripts/setup.sh --reset); the choice of k is only in "
                        "the logs and in GET /models")
        finally:
            cur.close()

    # ------------------------------------------------------------ assignment

    def assign(self, conn, at: datetime | None = None) -> dict:
        """Assigns every station and the new trips to the saved profiles, at event time `at`."""
        models = self.store.load()
        if models is None:
            log.info("no saved models: training first")
            self.train(conn)
            models = self.store.load()
        if at is None:
            latest = data.latest_event_time(conn)
            if latest is None:
                raise data.NotReady("no data")
            at = data.next_hour(latest)
        # Window with the same length as the training data, ending at `at`
        w = models["usage"]["window"]
        length = datetime.fromisoformat(w["end"]) - datetime.fromisoformat(w["start"])
        window = data.Window(at - length, at)
        model_at = datetime.fromisoformat(models["usage"]["trained_at"])

        # Features of the window, profile of each station, anomalous stations
        tables = data.load_tables(conn, window)
        features, dep_share, arr_share = station_profiles.station_features(tables)
        labels, silhouette = station_profiles.assign(features, dep_share, arr_share, models)
        z = np.hstack([station_profiles.matrix(features, models["usage"]),
                       station_profiles.matrix(features, models["oper"])])
        score, flagged = anomalies.detect(z, features.index)
        shown = display_features(tables, features)
        k = len(models["usage"]["order"])

        def stored(sid: str) -> str:
            """JSON with the features of one station (stored in station_clusters.features)."""
            values = {c: _round(shown.at[sid, c]) for c in shown.columns}
            values.update({c: _round(features.at[sid, c]) for c in
                           station_profiles.USAGE_FEATURES + station_profiles.OPER_FEATURES + station_profiles.REPORT_ONLY})
            values.update(anomaly_score=_round(score[sid]), is_anomaly=bool(flagged[sid]))
            return json.dumps(values)

        # One row per station in station_clusters
        rows = [(sid, window.end, int(labels.at[sid, "usage_id"]), k, _round(silhouette),
                 labels.at[sid, "usage_profile"], labels.at[sid, "oper_profile"], labels.at[sid, "rhythm_profile"],
                 model_at, stored(sid)) for sid in features.index]
        previous = self._previous_profiles(conn, window.end)
        cur = conn.cursor()
        try:   # same event time as an earlier assignment: replace that set
            cur.execute("DELETE FROM station_clusters WHERE trained_at = %s", (window.end,))
            cur.executemany("INSERT INTO station_clusters (station_id, trained_at, cluster, k, silhouette, profile, "
                            "oper_profile, rhythm_profile, model_at, features) "
                            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)", rows)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()

        profiled = self._profile_new_trips(conn, window.end, tables.stations, models["trip"], model_at)
        # Stations whose usage profile changed since the previous assignment
        changed = sorted(sid for sid, p in previous.items() if sid in labels.index and labels.at[sid, "usage_profile"] != p)
        return {
            "status": "assigned", "at": window.end.isoformat(), "window": window.as_dict(),
            "model_trained_at": model_at.isoformat(),
            "usage_silhouette": _round(silhouette, 3),
            "stations": {kind: labels[f"{kind}_profile"].value_counts().reindex(models[kind]["order"], fill_value=0)
                         .astype(int).to_dict() for kind in ("usage", "oper", "rhythm")},
            "changed_usage_profile": changed,
            "anomalies": sorted(features.index[flagged].tolist()),
            "trips_profiled": profiled,
            "trip_shares_last_24h": self._trip_drift(conn, window.end, models["trip"]),
        }

    def _previous_profiles(self, conn, at: datetime) -> dict[str, str]:
        """Usage profile of each station in the assignment before `at`."""
        cur = conn.cursor()
        try:
            cur.execute("SELECT station_id, profile FROM station_clusters WHERE trained_at = "
                        "(SELECT MAX(trained_at) FROM station_clusters WHERE trained_at < %s)", (at,))
            rows = cur.fetchall()
            conn.commit()
        finally:
            cur.close()
        return dict(rows)

    def _profile_new_trips(self, conn, until: datetime, stations: pd.DataFrame, m: dict, model_at: datetime) -> int:
        """Gives a profile to the trips that have none yet; returns how many were written."""
        trips = data.load_unprofiled_trips(conn, until, stations)
        if trips.empty:
            return 0
        names = trip_profiles.assign(trips, m)
        rows = [(rid, None if name is None else m["order"].index(name), name, model_at)
                for rid, name in zip(trips["ride_id"], names)]
        cur = conn.cursor()
        try:
            for i in range(0, len(rows), INSERT_BATCH):   # in batches: thousands of trips on the first run
                cur.executemany("INSERT INTO trip_profiles (trip_id, profile_id, profile, model_at) "
                                "VALUES (%s, %s, %s, %s)", rows[i:i + INSERT_BATCH])
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()
        return len(rows)

    def _trip_drift(self, conn, at: datetime, m: dict) -> dict:
        """Share of each trip profile in the last 24 h, and whether it is outside the range seen on
        the training days of the same type (weekday or weekend)."""
        cur = conn.cursor()
        try:
            cur.execute("SELECT p.profile, COUNT(*) FROM trip_profiles p JOIN trips t ON t.trip_id = p.trip_id "
                        "WHERE p.profile IS NOT NULL AND t.started_at >= %s AND t.started_at < %s GROUP BY p.profile",
                        (at - timedelta(days=1), at))
            counts = dict(cur.fetchall())
            conn.commit()
        finally:
            cur.close()
        total = sum(counts.values())
        if not total:
            return {}
        # Compare with the training days of the same type (weekday or weekend)
        day_type = "weekend" if (at - timedelta(hours=12)).weekday() >= 5 else "weekday"
        normal = m.get("daily_share_range", {}).get(day_type, {})
        out = {}
        for p in m["order"]:
            share = counts.get(p, 0) / total
            lo, hi = normal.get(p, [0.0, 1.0])
            out[p] = {"share": round(share, 3), "normal": [lo, hi], "outside": not (lo <= share <= hi)}
        return out

    # ------------------------------------------------------------ queries

    def latest(self, conn) -> list[dict]:
        """Every station with its profiles from the newest assignment."""
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute("SELECT c.station_id, s.name, s.lat, s.lon, c.cluster, c.profile, c.oper_profile, "
                        "c.rhythm_profile, c.k, c.silhouette, c.trained_at, c.model_at, c.features "
                        "FROM station_clusters c JOIN stations s USING (station_id) "
                        "WHERE c.trained_at = (SELECT MAX(trained_at) FROM station_clusters) ORDER BY c.station_id")
            rows = cur.fetchall()
            conn.commit()
        finally:
            cur.close()
        for r in rows:   # dates and the features column as JSON-friendly values
            for col in ("trained_at", "model_at"):
                r[col] = r[col].isoformat() if r[col] else None
            if isinstance(r["features"], (str, bytes)):
                r["features"] = json.loads(r["features"])
        return rows
