# ==================================================================================================
# FOURTH SERVICE - Machine Learning
# tools/k_choice.py: shows the choice of k on the stage 1 data (run by hand, without the database).
# ==================================================================================================
<<<<<<< HEAD
"""Choice of k on the stage 1 data, read from the dataset files (no database).
=======
"""Choice of k for the station profiles: other values of k on the stage 1 data (same features, scaling and seed as the service).
>>>>>>> master

Fits the four clustering models as the service does at training (choose_k.py) and prints, for each
k tested, the inertia, the silhouette, the bootstrap stability (adjusted Rand index), the share of
the smallest cluster and whether the k is valid, then the chosen k, why, and the profile names.
Run from ml/ (python tools/k_choice.py) or in the ml image (see ml/README.md).
"""
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# Settings of the app: from .env on the host (.env.example if there is none); in the image, from Compose
_root = Path(__file__).resolve().parents[2]
_env_file = _root / ".env" if (_root / ".env").exists() else _root / ".env.example"
if _env_file.exists():
    for _line in _env_file.read_text(encoding="utf-8").splitlines():
        _key, _sep, _value = _line.partition("=")
        if _sep and _value and not _line.lstrip().startswith("#"):
            os.environ.setdefault(_key.strip(), _value.strip())
from app import data, station_profiles as sp, trip_profiles as tp  # noqa: E402

DATASET = Path(__file__).resolve().parents[2] / "dataset-IdC-2627"
STAGE1 = data.Window(datetime(2024, 3, 13), datetime(2024, 3, 20))


def read_stage1(stations: pd.DataFrame) -> data.Tables:
    """Reads the stage 1 file directly (no database) into the tables of data.py."""
    events = pd.read_json(DATASET / "stage1_offline.jsonl", lines=True, dtype=False, convert_dates=False)
    trips = events[events["type"] == "trip_ended"].rename(columns={"ride_id": "trip_id"})[list(data.TRIP_COLUMNS)]
    for col in ("started_at", "ended_at"):
        trips[col] = pd.to_datetime(trips[col].str[:19])
    status = events[events["type"] == "station_status"][["seq", "station_id", "ts", *data.STATUS_COLUMNS]].copy()
    status["ts"] = pd.to_datetime(status["ts"].str[:19])
    return data.Tables(stations, data.prepare_trips(trips, stations), data.prepare_intervals(status, STAGE1), STAGE1)


def show(kind: str, model: dict) -> None:
    """Prints the measures of every k and the choice of one model."""
    c = model["k_choice"]
    print(f"\n{kind}: k = {c['k']}, chosen by the {c['reason']} (elbow at k = {c['elbow']})")
    print("    k    inertia  silhouette  stability  smallest  valid")
    for r in c["scores"]:
        stability = "-" if r["stability"] is None else f"{r['stability']:.2f}"
        silhouette = "-" if r["silhouette"] is None else f"{r['silhouette']:.3f}"
        print(f"  {r['k']:3d} {r['inertia']:10.2f}  {silhouette:>10}  {stability:>9}  {r['min_share']:7.1%}  "
              f"{'yes' if r['valid'] else 'no':>5}{'  <- chosen' if r['chosen'] else ''}")
    print("  profiles (by id):", "; ".join(model["order"]))


def main() -> None:
    """Fits the station and trip models on stage 1 and prints their choice of k."""
    stations = pd.DataFrame(json.load(open(DATASET / "stations.json"))).set_index("station_id").sort_index()
    tables = read_stage1(stations)
    models = sp.fit(*sp.station_features(tables))
    for kind in ("usage", "oper", "rhythm"):
        show(kind, models[kind])
    show("trip", tp.fit(tables.trips))


if __name__ == "__main__":
    main()
