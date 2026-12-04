# ==================================================================================================
# FOURTH SERVICE - Machine Learning
# models.py: saves and loads the trained models (joblib files in the ml_models volume).
# ==================================================================================================
"""Saved models (joblib), one file per model as in the notebooks' models/ folder.

Each file holds a dict with the features, the fitted scaler and K-Means model, the cluster names and
the training metadata, so the profiles can be assigned to new data without clustering again.
"""
from __future__ import annotations

import os
import threading

import joblib

FILES = {
    "usage": "station_usage_kmeans.joblib",
    "oper": "station_oper_kmeans.joblib",
    "rhythm": "station_rhythm_kmeans.joblib",
    "trip": "trip_kmeans.joblib",
}


class ModelStore:
    """Saves and loads the model files, with a cache in memory."""
    def __init__(self, directory: str):
        """Folder of the model files; nothing is loaded yet."""
        self.directory = directory
        self._cache: tuple[tuple, dict] | None = None
        self._lock = threading.Lock()

    def _path(self, kind: str) -> str:
        """Path of the file of one model."""
        return os.path.join(self.directory, FILES[kind])

    def save(self, models: dict[str, dict], meta: dict) -> None:
        """Writes every model to its file."""
        os.makedirs(self.directory, exist_ok=True)
        with self._lock:
            for kind in FILES:
                # Write a .tmp file and rename it: a crash never leaves half a file
                tmp = self._path(kind) + ".tmp"
                joblib.dump({**models[kind], **meta}, tmp)
                os.replace(tmp, self._path(kind))
            self._cache = None

    def load(self) -> dict[str, dict] | None:
        """All models, or None if any file is missing. Cached until a file changes."""
        paths = [self._path(k) for k in FILES]
        if not all(os.path.exists(p) for p in paths):
            return None
        stamp = tuple(os.stat(p).st_mtime_ns for p in paths)   # modification times: reload only after a change
        with self._lock:
            if self._cache is None or self._cache[0] != stamp:
                self._cache = (stamp, {k: joblib.load(self._path(k)) for k in FILES})
            return self._cache[1]

    def describe(self) -> dict:
        """Summary of the saved models, for GET /models."""
        models = self.load()
        if models is None:
            return {"trained": False}
        out = {"trained": True}
        for kind, m in models.items():
            out[kind] = {"file": FILES[kind], "trained_at": m.get("trained_at"), "window": m.get("window"),
                         "k": len(m["order"]), "profiles": m["order"],
                         "silhouette": round(m["silhouette"], 3) if m.get("silhouette") is not None else None,
                         "stability_ari": round(m["stability"], 2) if m.get("stability") is not None else None,
                         "k_choice": m.get("k_choice"),   # chosen k, why, and the measures of every k tested
                         "sklearn": m.get("sklearn")}
        return out
