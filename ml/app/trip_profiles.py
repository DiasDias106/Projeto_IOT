# ==================================================================================================
# FOURTH SERVICE - Machine Learning
# trip_profiles.py: trip profiles with K-Means on mixed features (notebook 03).
# ==================================================================================================
"""Trip profiles (notebook 03).

K-Means on mixed features: log duration, log(1 + distance) and speed (capped at 30 km/h), all
standardised, plus four yes/no features (e-bike, member, round trip, weekend) multiplied by a
weight. With weight 1 bike type and round trips shape the clusters while duration, distance and
speed still matter; k = 6 (notebook 03, sections 3.2 and 3.3). Clusters are named with rules on
their profile. Trips under 1 min, over 3 h or without a distance are not profiled (notebook 03,
section 1).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

from .data import NotReady

SEED = 42
N_INIT = 10
K_TRIPS = 6
WEIGHT = 1.0
SPEED_CAP_KMH = 30          # higher straight-line speeds are data errors
SILHOUETTE_SAMPLE = 4000    # silhouette is slow on 18,000 points
NUM_FEATURES = ["log_duration", "log_distance", "speed"]
BIN_FEATURES = ["is_ebike", "is_member", "round_trip", "is_weekend"]
PEAK_HOURS = [7, 8, 9, 16, 17, 18, 19]
ORDER = ["Short classic hop", "Classic ride", "Short e-bike hop", "E-bike ride", "Long, slow ride", "Loop / round trip"]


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


def name_trip_clusters(p: pd.DataFrame) -> dict[int, str]:
    """1. highest round-trip share: loop; 2. longest median duration: long, slow ride; 3. the other
    four split into two classic and two e-bike clusters; in each pair the shorter distance is the hop."""
    names, left = {}, list(p.index)
    c = p.loc[left, "round_share"].idxmax(); names[int(c)] = "Loop / round trip"; left.remove(c)
    c = p.loc[left, "median_min"].idxmax(); names[int(c)] = "Long, slow ride"; left.remove(c)
    by_ebike = p.loc[left, "ebike_share"].sort_values()
    for pair, bike in [(list(by_ebike.index[:2]), "classic"), (list(by_ebike.index[2:]), "e-bike")]:
        short, long_ = p.loc[pair, "median_km"].sort_values().index
        names[int(short)] = f"Short {bike} hop"
        names[int(long_)] = f"{bike.capitalize()} ride"
    return names


def daily_share_range(trips: pd.DataFrame, profiles: pd.Series) -> dict:
    """Range of the daily share of each profile, separately for weekdays and weekends: the normal
    range against which new days are compared (notebook 04, section 6)."""
    t = pd.DataFrame({"day": trips["started_at"].dt.date, "weekend": trips["is_weekend"].astype(bool),
                      "profile": profiles})
    out = {}
    for day_type, part in (("weekday", t[~t["weekend"]]), ("weekend", t[t["weekend"]])):
        if part.empty:
            continue
        daily = pd.crosstab(part["day"], part["profile"], normalize="index").reindex(columns=ORDER, fill_value=0)
        out[day_type] = {p: [round(float(daily[p].min()), 4), round(float(daily[p].max()), 4)] for p in ORDER}
    return out


def fit(trips: pd.DataFrame) -> dict:
    """Fits the trip model on the stage 1 trips and names its clusters."""
    t = trips[keep(trips)]
    if len(t) < 10 * K_TRIPS:
        raise NotReady("not enough trips to cluster")
    m = {"kind": "trip", "num_features": NUM_FEATURES, "bin_features": BIN_FEATURES, "weight": WEIGHT,
         "scaler": StandardScaler().fit(numeric(t)), "order": ORDER}
    z = matrix(t, m)
    km = KMeans(n_clusters=K_TRIPS, n_init=N_INIT, random_state=SEED).fit(z)
    names = name_trip_clusters(profile_table(t, km.labels_))
    # Silhouette on a random sample of trips (much faster, nearly the same value)
    sample = np.random.default_rng(SEED).choice(len(t), size=min(SILHOUETTE_SAMPLE, len(t)), replace=False)
    profiles = pd.Series(km.labels_, index=t.index).map(names)
    m.update(model=km, names=names, trips=int(len(t)),
             silhouette=float(silhouette_score(z[sample], km.labels_[sample])),
             daily_share_range=daily_share_range(t, profiles))
    return m


def assign(trips: pd.DataFrame, m: dict) -> pd.Series:
    """Profile name of every trip (None for trips that are not profiled)."""
    out = pd.Series([None] * len(trips), index=trips.index, dtype=object)   # Series(None) would hold NaN
    k = keep(trips)
    if k.any():
        labels = m["model"].predict(matrix(trips[k], m))
        out[k] = [m["names"][int(c)] for c in labels]
    return out
