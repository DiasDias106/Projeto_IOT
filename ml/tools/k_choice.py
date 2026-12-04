# ==================================================================================================
# FOURTH SERVICE - Machine Learning
# tools/k_choice.py: compares values of k for the station profiles (run by hand, not by the service).
# ==================================================================================================
"""Choice of k for the station profiles: other values of k on the stage 1 data (same features, scaling and seed as the service).

For each k it prints the silhouette, the bootstrap stability (adjusted Rand index, 100 resamples) and
the cluster sizes; for the usage model it also shows where the stations of the four k = 4 profiles go.
Run from ml/ (python tools/k_choice.py) or in the ml image (see ml/README.md).
"""
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# Settings of the app: from .env on the host (.env.example if there is none); in the image, from Compose
_root = Path(__file__).resolve().parents[2]
_env_file = _root / ".env" if (_root / ".env").exists() else _root / ".env.example"
if _env_file.exists():
    for _line in _env_file.read_text(encoding="utf-8").splitlines():
        _key, _sep, _value = _line.partition("=")
        if _sep and _value and not _line.lstrip().startswith("#"):
            os.environ.setdefault(_key.strip(), _value.strip())
from app import data, station_profiles as sp  # noqa: E402

DATASET = Path(__file__).resolve().parents[2] / "dataset-IdC-2627"
STAGE1 = data.Window(datetime(2024, 3, 13), datetime(2024, 3, 20))
KS = {"usage": range(3, 7), "oper": range(2, 6)}


def read_stage1(stations: pd.DataFrame) -> data.Tables:
    """Reads the stage 1 file directly (no database) into the tables of data.py."""
    events = pd.read_json(DATASET / "stage1_offline.jsonl", lines=True, dtype=False, convert_dates=False)
    trips = events[events["type"] == "trip_ended"].rename(columns={"ride_id": "trip_id"})[list(data.TRIP_COLUMNS)]
    for col in ("started_at", "ended_at"):
        trips[col] = pd.to_datetime(trips[col].str[:19])
    status = events[events["type"] == "station_status"][["seq", "station_id", "ts", *data.STATUS_COLUMNS]].copy()
    status["ts"] = pd.to_datetime(status["ts"].str[:19])
    return data.Tables(stations, data.prepare_trips(trips, stations), data.prepare_intervals(status, STAGE1), STAGE1)


def scaled(features: pd.DataFrame, columns: list[str]) -> np.ndarray:
    """Scaled feature matrix, prepared as in station_profiles (medians, log1p, standard scaler)."""
    x = features[columns].astype(float)
    x = x.fillna(x.median())
    logs = [c for c in sp.LOG_FEATURES if c in columns]
    x[logs] = np.log1p(x[logs])
    return StandardScaler().fit_transform(x)


def main() -> None:
    """Prints silhouette, stability and cluster sizes for each k."""
    stations = pd.DataFrame(json.load(open(DATASET / "stations.json"))).set_index("station_id").sort_index()
    features, _, _ = sp.station_features(read_stage1(stations))
    for kind, columns in (("usage", sp.USAGE_FEATURES), ("oper", sp.OPER_FEATURES)):
        z = scaled(features, columns)
        print(f"\n{kind}: k, silhouette, stability, cluster sizes")
        labels = {}
        for k in KS[kind]:
            labels[k] = KMeans(n_clusters=k, n_init=sp.N_INIT, random_state=sp.SEED).fit_predict(z)
            sizes = sorted((int(n) for n in np.bincount(labels[k])), reverse=True)
            print(f"  k={k}  {silhouette_score(z, labels[k]):.3f}  {sp.bootstrap_stability(z, k):.2f}  {sizes}")
        if kind == "usage":
            k4 = sp.K["usage"]
            names = sp.name_usage_clusters(features.groupby(labels[k4])[columns].median())
            profile = pd.Series([names[int(c)] for c in labels[k4]], index=features.index, name="k=4 profile")
            for k in KS[kind]:
                if k != k4:
                    print(f"\nk=4 profiles (rows) against the k={k} clusters (columns)")
                    print(pd.crosstab(profile, pd.Series(labels[k], index=features.index, name="")).to_string())


if __name__ == "__main__":
    main()
