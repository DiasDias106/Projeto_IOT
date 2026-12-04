# ==================================================================================================
# FOURTH SERVICE - Machine Learning
# trip_profiles.py: trip profiles with K-Means on mixed features.
# ==================================================================================================
"""Trip profiles.

K-Means on mixed features: log duration, log(1 + distance) and speed (capped at 30 km/h), all
standardised, plus four yes/no features (e-bike, member, round trip, weekend) multiplied by a
weight. With weight 1 bike type and round trips shape the clusters while duration, distance and
<<<<<<< HEAD
speed still matter. The number of profiles k is chosen from the data (choose_k.py), and each
profile is named from the features where it differs most from all the trips (names.py). Trips
under 1 min, over 3 h or without a distance are not profiled.
=======
speed still matter; k = 6. Clusters are named with rules on
their profile. Trips under 1 min, over 3 h or without a distance are not profiled.
>>>>>>> master
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler

from . import choose_k, names as naming
from .data import NotReady

SEED = 42
N_INIT = 10
STABILITY_BOOTS = 20       # bootstrap samples per k
WEIGHT = 1.0
SPEED_CAP_KMH = 30          # higher straight-line speeds are data errors
SAMPLE = 4000               # silhouette and stability on a sample: slow on 18,000 points
NUM_FEATURES = ["log_duration", "log_distance", "speed"]
BIN_FEATURES = ["is_ebike", "is_member", "round_trip", "is_weekend"]
PEAK_HOURS = [7, 8, 9, 16, 17, 18, 19]
# Phrases that name a profile when a feature is high or low (names.py); profile ids follow the median duration
PHRASES = {"log_duration": ("long trips", "short trips"), "log_distance": ("long distances", "short distances"),
           "speed": ("fast trips", "slow trips"), "is_ebike": ("e-bikes", "classic bikes"),
           "is_member": ("members", "casual users"), "round_trip": ("round trips", "one-way trips"),
           "is_weekend": ("weekend trips", "weekday trips")}
NEUTRAL = "typical trips"


def keep(trips: pd.DataFrame) -> pd.Series:
    """True for the trips that get a profile (not too short, not too long, with a distance)."""
    return ~trips["flag_short"].astype(bool) & ~trips["flag_long"].astype(bool) & trips["distance_km"].notna()


def numeric(trips: pd.DataFrame) -> pd.DataFrame:
    """The three numeric features of each trip."""
    return pd.DataFrame({
        "log_duration": np.log(trips["duration_min"].astype(float)),
        "log_distance": np.log1p(trips["distance_km"].astype(float)),
        "speed": trips["speed_kmh"].astype(float).clip(upper=SPEED_CAP_KMH),
    }, index=trips.index)


def matrix(trips: pd.DataFrame, m: dict) -> np.ndarray:
    """Model input: the scaled numeric features plus the weighted yes/no features."""
    binary = trips[m["bin_features"]].astype(float).to_numpy()
    return np.hstack([m["scaler"].transform(numeric(trips)), m["weight"] * binary])


def profile_table(trips: pd.DataFrame, by) -> pd.DataFrame:
    """Medians and shares of each group of trips (used to name the clusters)."""
    t = trips.assign(peak_hour=trips["hour"].isin(PEAK_HOURS) & ~trips["is_weekend"].astype(bool),
                     round_trip=trips["round_trip"].astype(bool))
    return t.groupby(by).agg(
        trips=("ride_id", "size"), median_min=("duration_min", "median"), median_km=("distance_km", "median"),
        median_kmh=("speed_kmh", "median"), ebike_share=("is_ebike", "mean"), member_share=("is_member", "mean"),
        round_share=("round_trip", "mean"), weekend_share=("is_weekend", "mean"), peak_share=("peak_hour", "mean"))


def description(trips: pd.DataFrame) -> pd.DataFrame:
    """The features that name the trip profiles: the three numeric ones and the yes/no ones."""
    return numeric(trips).join(trips[BIN_FEATURES].astype(float))


def daily_share_range(trips: pd.DataFrame, profiles: pd.Series, order: list[str]) -> dict:
    """Range of the daily share of each profile, separately for weekdays and weekends: the normal
    range against which new days are compared."""
    t = pd.DataFrame({"day": trips["started_at"].dt.date, "weekend": trips["is_weekend"].astype(bool),
                      "profile": profiles})
    out = {}
    for day_type, part in (("weekday", t[~t["weekend"]]), ("weekend", t[t["weekend"]])):
        if part.empty:
            continue
        daily = pd.crosstab(part["day"], part["profile"], normalize="index").reindex(columns=order, fill_value=0)
        out[day_type] = {p: [round(float(daily[p].min()), 4), round(float(daily[p].max()), 4)] for p in order}
    return out


def fit(trips: pd.DataFrame, stability_boots: int = STABILITY_BOOTS) -> dict:
    """Fits the trip model on the stage 1 trips, with k chosen from the data, and names its clusters."""
    t = trips[keep(trips)]
    if len(t) < 10 * choose_k.K_MAX:
        raise NotReady("not enough trips to cluster")
    m = {"kind": "trip", "num_features": NUM_FEATURES, "bin_features": BIN_FEATURES, "weight": WEIGHT,
         "scaler": StandardScaler().fit(numeric(t))}
    z = matrix(t, m)
    # Silhouette and stability on a random sample of trips (much faster)
    choice = choose_k.choose(z, choose_k.kmeans(N_INIT), n_boot=stability_boots, sample=SAMPLE, name="trip")
    km = choice.model
    names, order = naming.name_clusters(description(t), km.labels_, PHRASES, NEUTRAL, t["duration_min"])
    profiles = pd.Series(km.labels_, index=t.index).map(names)
    m.update(model=km, names=names, order=order, trips=int(len(t)), silhouette=choice.chosen.silhouette,
             stability=choice.chosen.stability, k_choice=choice.summary(),
             daily_share_range=daily_share_range(t, profiles, order))
    return m


def assign(trips: pd.DataFrame, m: dict) -> pd.Series:
    """Profile name of every trip (None for trips that are not profiled)."""
    out = pd.Series([None] * len(trips), index=trips.index, dtype=object)   # Series(None) would hold NaN
    k = keep(trips)
    if k.any():
        labels = m["model"].predict(matrix(trips[k], m))
        out[k] = [m["names"][int(c)] for c in labels]
    return out
