# ==================================================================================================
# FOURTH SERVICE - Machine Learning
# station_profiles.py: station profiles with K-Means (usage, operation, weekday rhythm).
# ==================================================================================================
"""Station profiles.

Three clusterings of the stations, each answering its own question with its own features:

  usage   how much and how people use the station: 10 features       K-Means
  oper    what state the station is in (time-weighted): 5 features   K-Means
  rhythm  shape of the weekday: share of departures and of arrivals
          in each hour of the day (48 values)                        K-Means

Skewed positive features are log-transformed (log1p) and the usage and operation features are
<<<<<<< HEAD
standardised. The number of profiles k of each model is chosen from the data (choose_k.py). K-Means
cluster numbers are arbitrary, so every cluster is named from the features where it differs most
from all the stations (names.py). The fitted scaler, model and names are saved, and new data is
assigned to the same profiles with predict(), without clustering again.
=======
standardised. K-Means cluster numbers are arbitrary, so every cluster is named with rules on its
profile. The fitted scaler, model and names are saved, and new
data is assigned to the same profiles with predict(), without clustering again.
>>>>>>> master
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

from . import choose_k, names as naming
from .data import NotReady, Tables

SEED = 42             # fixed seed: the same profiles on every run
N_INIT = 50           # K-Means restarts
BOOT_N_INIT = 10      # K-Means restarts of each bootstrap model (stability)
STABILITY_BOOTS = 100  # bootstrap samples per k
USAGE_FEATURES = ["turnover", "net_flow", "am_balance", "pm_balance", "weekend_share",
                  "med_duration", "med_distance", "ebike_share", "casual_share", "round_share"]
OPER_FEATURES = ["occupancy", "empty_share", "full_share", "bikes_disabled", "energy_wh_day"]
LOG_FEATURES = ["turnover", "med_duration", "bikes_disabled", "energy_wh_day"]
REPORT_ONLY = ["departures", "arrivals", "docks_disabled", "energy_kwh_week"]   # reported, not clustered
AM_PEAK, PM_PEAK = range(7, 10), range(16, 20)
HOURS = range(24)

# Phrases that name a profile when a feature is high or low (names.py), the name of a profile close
# to the average, and the value that orders the profile ids: usage ids follow the turnover, so id 0
# is the least used profile, as the dashboard expects.
PHRASES = {
    "usage": {"turnover": ("high demand", "low use"), "net_flow": ("net receiver", "net sender"),
              "am_balance": ("morning destination", "morning origin"),
              "pm_balance": ("evening destination", "evening origin"),
              "weekend_share": ("weekend use", "weekday use"), "med_duration": ("long trips", "short trips"),
              "med_distance": ("long distances", "short distances"), "ebike_share": ("e-bikes", "classic bikes"),
              "casual_share": ("casual users", "members"), "round_share": ("round trips", "one-way trips")},
    "oper": {"occupancy": ("high occupancy", "low occupancy"), "empty_share": ("often empty", "rarely empty"),
             "full_share": ("often full", "rarely full"), "bikes_disabled": ("disabled bikes", None),
             "energy_wh_day": ("high energy", "low energy")},
    "rhythm": {"am_dep": ("morning origin", None), "am_arr": ("morning destination", None),
               "pm_dep": ("evening origin", None), "pm_arr": ("evening destination", None)},
}
NEUTRAL = {"usage": "average use", "oper": "balanced", "rhythm": "all-day mix"}


# ---------------------------------------------------------------- features

def _peak_balance(dep: pd.DataFrame, arr: pd.DataFrame, index: pd.Index, hours: range) -> pd.Series:
    """(arrivals - departures) / (arrivals + departures) on weekdays within the given hours."""
    d = dep[~dep["is_weekend"] & dep["hour"].isin(hours)].groupby("start_station_id").size()
    a = arr[~arr["end_weekend"] & arr["end_hour"].isin(hours)].groupby("end_station_id").size()
    d, a = d.reindex(index, fill_value=0), a.reindex(index, fill_value=0)
    return ((a - d) / (a + d).replace(0, np.nan)).fillna(0)


def usage_features(trips: pd.DataFrame, stations: pd.DataFrame, days: float) -> pd.DataFrame:
    """Usage features of each station: how much and how it is used."""
    dep = trips[trips["start_in_network"]]
    arr = trips[trips["end_in_network"]]
    u = pd.DataFrame(index=stations.index)
    u["departures"] = dep.groupby("start_station_id").size()
    u["arrivals"] = arr.groupby("end_station_id").size()
    u = u.fillna(0)
    u["turnover"] = (u["departures"] + u["arrivals"]) / stations["capacity"] / days
    u["net_flow"] = (u["arrivals"] - u["departures"]) / (u["arrivals"] + u["departures"]).replace(0, np.nan)
    u["am_balance"] = _peak_balance(dep, arr, stations.index, AM_PEAK)
    u["pm_balance"] = _peak_balance(dep, arr, stations.index, PM_PEAK)
    by_start = dep.groupby("start_station_id")
    u["weekend_share"] = by_start["is_weekend"].mean()
    normal = dep[~dep["flag_short"] & ~dep["flag_long"]]          # no false starts, no trips over 3 h
    u["med_duration"] = normal.groupby("start_station_id")["duration_min"].median()
    u["med_distance"] = normal[~normal["round_trip"]].groupby("start_station_id")["distance_km"].median()
    u["ebike_share"] = by_start["is_ebike"].mean()
    u["casual_share"] = 1 - by_start["is_member"].mean()
    u["round_share"] = by_start["round_trip"].mean()
    return u.astype(float)


def _time_weighted_mean(iv: pd.DataFrame, col: str) -> pd.Series:
    """Average of col per station, weighting each interval by its duration."""
    d = iv.dropna(subset=[col])
    return (d[col].astype(float) * d["duration_s"]).groupby(d["station_id"]).sum() / \
        d.groupby("station_id")["duration_s"].sum()


def operation_features(intervals: pd.DataFrame, trips: pd.DataFrame, stations: pd.DataFrame,
                       days: float) -> pd.DataFrame:
    """Operation features of each station: time-weighted state, disabled bikes, energy."""
    o = pd.DataFrame(index=stations.index)
    for col, name in (("occupancy", "occupancy"), ("is_empty", "empty_share"), ("is_full", "full_share"),
                      ("bikes_disabled", "bikes_disabled"), ("docks_disabled", "docks_disabled")):
        o[name] = _time_weighted_mean(intervals, col) if len(intervals) else np.nan
    dep = trips[trips["start_in_network"]]
    o["energy_wh_day"] = dep.groupby("start_station_id")["energy_wh"].sum() / days
    o["energy_kwh_week"] = o["energy_wh_day"] * 7 / 1000
    return o.astype(float)


def _hour_counts(df: pd.DataFrame, station_col: str, hour_col: str, index: pd.Index) -> pd.DataFrame:
    """Trips per station and hour of the day (24 columns)."""
    counts = df.groupby([station_col, hour_col]).size()
    table = counts.unstack(fill_value=0) if len(counts) else pd.DataFrame(index=index)
    return table.reindex(index=index, columns=HOURS, fill_value=0)


def hourly_shares(trips: pd.DataFrame, stations: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Share of each station's weekday departures (and arrivals) in each hour. A station without
    weekday trips gets a flat day (1/24 per hour)."""
    dep = trips[trips["start_in_network"] & ~trips["is_weekend"]]
    arr = trips[trips["end_in_network"] & ~trips["end_weekend"]]
    shares = []
    for df, station_col, hour_col in ((dep, "start_station_id", "hour"), (arr, "end_station_id", "end_hour")):
        h = _hour_counts(df, station_col, hour_col, stations.index).astype(float)
        shares.append(h.div(h.sum(axis=1).replace(0, np.nan), axis=0).fillna(1 / 24))
    return shares[0], shares[1]


def station_features(tables: Tables) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """(usage + operation features, weekday departure shares, weekday arrival shares)."""
    days = tables.window.days
    features = usage_features(tables.trips, tables.stations, days).join(
        operation_features(tables.intervals, tables.trips, tables.stations, days))
    dep_share, arr_share = hourly_shares(tables.trips, tables.stations)
    return features, dep_share, arr_share


<<<<<<< HEAD
# ---------------------------------------------------------------- names of the rhythm profiles
=======
# ---------------------------------------------------------------- naming rules
>>>>>>> master

def rhythm_description(dep_share: pd.DataFrame, arr_share: pd.DataFrame) -> pd.DataFrame:
    """Share of the weekday departures and arrivals of each station in the morning and evening peaks
    (the features that name the rhythm profiles)."""
    am, pm = list(AM_PEAK), list(PM_PEAK)
    return pd.DataFrame({"am_dep": dep_share[am].sum(axis=1), "am_arr": arr_share[am].sum(axis=1),
                         "pm_dep": dep_share[pm].sum(axis=1), "pm_arr": arr_share[pm].sum(axis=1)})


# ---------------------------------------------------------------- fit and assign

<<<<<<< HEAD
def _choose(z: np.ndarray, kind: str, stability_boots: int) -> choose_k.Choice:
    """K-Means with k chosen from the data (choose_k.py)."""
    return choose_k.choose(z, choose_k.kmeans(N_INIT), choose_k.kmeans(BOOT_N_INIT), stability_boots, name=kind)


def _model_entry(choice: choose_k.Choice, names: dict[int, str], order: list[str]) -> dict:
    """The fitted model, its names and its measures, as saved in the model file."""
    s = choice.chosen
    return {"model": choice.model, "names": names, "order": order, "silhouette": s.silhouette,
            "stability": s.stability, "k_choice": choice.summary()}
=======
def bootstrap_stability(z: np.ndarray, k: int, n_boot: int = 100, seed: int = SEED) -> float:
    """Mean adjusted Rand index between the reference clustering and models fitted on bootstrap
    samples of the stations. 1 = always the same grouping."""
    rng = np.random.default_rng(seed)
    reference = KMeans(n_clusters=k, n_init=N_INIT, random_state=seed).fit_predict(z)
    scores = []
    for b in range(n_boot):
        sample = rng.choice(len(z), size=len(z), replace=True)   # stations drawn with replacement
        model = KMeans(n_clusters=k, n_init=10, random_state=b).fit(z[sample])
        scores.append(adjusted_rand_score(reference, model.predict(z)))
    return float(np.mean(scores))
>>>>>>> master


def matrix(features: pd.DataFrame, m: dict) -> np.ndarray:
    """Model input: missing values replaced by the training medians, log1p, then the saved scaler."""
    x = features[m["features"]].astype(float).fillna(pd.Series(m["medians"]))
    logs = [c for c in m["log_features"] if c in x.columns]
    x[logs] = np.log1p(x[logs])
    return m["scaler"].transform(x)


def _fit_scaled(features: pd.DataFrame, columns: list[str], kind: str, stability_boots: int) -> dict:
    """Fits one scaled K-Means model (usage or operation), with k chosen from the data, and names
    its clusters."""
    x = features[columns].astype(float)
    medians = x.median()
    x = x.fillna(medians)
    logs = [c for c in LOG_FEATURES if c in columns]
    x[logs] = np.log1p(x[logs])   # skewed features
    scaler = StandardScaler().fit(x)
    z = scaler.transform(x)
    choice = _choose(z, kind, stability_boots)
    order_by = features["turnover"] if kind == "usage" else features["occupancy"]   # ids: least used / emptiest first
    names, order = naming.name_clusters(pd.DataFrame(z, columns=columns, index=features.index),
                                        choice.model.labels_, PHRASES[kind], NEUTRAL[kind], order_by)
    return {"kind": kind, "features": columns, "log_features": logs, "medians": medians.to_dict(),
            "scaler": scaler, **_model_entry(choice, names, order)}


def fit(features: pd.DataFrame, dep_share: pd.DataFrame, arr_share: pd.DataFrame,
        stability_boots: int = STABILITY_BOOTS) -> dict[str, dict]:
    """The three station models, fitted on the training window (the offline dataset)."""
    if len(features) <= choose_k.K_MIN:
        raise NotReady("not enough stations to cluster")
    models = {"usage": _fit_scaled(features, USAGE_FEATURES, "usage", stability_boots),
              "oper": _fit_scaled(features, OPER_FEATURES, "oper", stability_boots)}
    shares = np.hstack([dep_share.to_numpy(), arr_share.to_numpy()])     # shares: no scaling needed
    choice = _choose(shares, "rhythm", stability_boots)
    desc = rhythm_description(dep_share, arr_share)
    names, order = naming.name_clusters(desc, choice.model.labels_, PHRASES["rhythm"], NEUTRAL["rhythm"],
                                        desc["am_arr"] - desc["am_dep"])   # ids: from morning origins to destinations
    models["rhythm"] = {"kind": "rhythm",
                        "features": [f"dep_h{x:02d}" for x in HOURS] + [f"arr_h{x:02d}" for x in HOURS],
                        **_model_entry(choice, names, order)}
    return models


def assign(features: pd.DataFrame, dep_share: pd.DataFrame, arr_share: pd.DataFrame,
           models: dict[str, dict]) -> tuple[pd.DataFrame, float | None]:
    """Profile name and id of every station with the saved models, and the silhouette of the usage
    profiles on these features (how well the fixed profiles still separate the stations)."""
    out = pd.DataFrame(index=features.index)
    z_usage = matrix(features, models["usage"])
    inputs = {"usage": z_usage, "oper": matrix(features, models["oper"]),
              "rhythm": np.hstack([dep_share.reindex(features.index).to_numpy(),
                                   arr_share.reindex(features.index).to_numpy()])}
    for kind, z in inputs.items():
        m = models[kind]
        labels = m["model"].predict(z)
        out[f"{kind}_profile"] = [m["names"][int(c)] for c in labels]
        out[f"{kind}_id"] = [m["order"].index(m["names"][int(c)]) for c in labels]
    # The silhouette needs at least 2 profiles in use and fewer profiles than stations
    used = np.unique(out["usage_id"])
    silhouette = float(silhouette_score(z_usage, out["usage_id"])) if 1 < len(used) < len(out) else None
    return out, silhouette


def summary(models: dict[str, dict], features: pd.DataFrame, labels: pd.DataFrame) -> dict:
    """Sizes, validity scores and median features per profile, for the API and the logs."""
    out = {}
    for kind in ("usage", "oper", "rhythm"):
        m = models[kind]
        col = f"{kind}_profile"
        sizes = labels[col].value_counts()
        choice = m["k_choice"]
        entry = {"k": len(m["order"]), "k_chosen_by": choice["reason"], "elbow": choice["elbow"],
                 "silhouette": round(m["silhouette"], 3),
                 "stability_ari": None if m.get("stability") is None else round(m["stability"], 2),
                 "stations": {p: int(sizes.get(p, 0)) for p in m["order"]}}
        if kind != "rhythm":
            med = features.groupby(labels[col])[m["features"]].median()
            entry["medians"] = {p: {f: round(float(v), 3) for f, v in med.loc[p].items()}
                                for p in m["order"] if p in med.index}
        out[kind] = entry
    return out
