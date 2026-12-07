# ==================================================================================================
# FOURTH SERVICE - Machine Learning
# tools/profile_report.py: graphs of the profiles in one assignment (run by hand, not part of the service).
# ==================================================================================================
"""Graphs and measures of the station and trip profiles of one assignment, from the database.

Reads the saved models and the 7-day window of one assignment from MySQL, assigns the profiles again
with the saved models (the same result as the service), and writes to <out>/<label>/:

  stations_pca.png   the stations of each model on its first two principal components, coloured
                     by profile, with the K-Means centres
  silhouette.png     the silhouette of every station (and of a sample of trips), grouped by profile
  map.png            the stations on the map, coloured by profile, for each station model
  trips_pca.png      a sample of trips on the first two principal components, coloured by profile
  evolution.png      silhouette and stations per usage profile in every assignment so far
  summary.json       the measures (used by --compare)

With --compare <label of an earlier run>: prints the differences and writes comparison.png.
Run it in the ml image with ml/tools/profile_report.sh (see ml/README.md).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")   # files only, no window
import matplotlib.pyplot as plt  # noqa: E402
from sklearn.decomposition import PCA  # noqa: E402
from sklearn.metrics import silhouette_samples  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import data, station_profiles as sp, trip_profiles as tp  # noqa: E402

STATION_KINDS = ("usage", "oper", "rhythm")
KINDS = STATION_KINDS + ("trip",)
TITLES = {"usage": "Station usage", "oper": "Station operation", "rhythm": "Station rhythm (weekdays)",
          "trip": "Trips"}
TRIP_SAMPLE = 4000   # the same sample size the service uses for the trip silhouette
SEED = 42
OUT = Path(__file__).resolve().parents[1] / "reports"


def colour(i: int):
    """Colour of profile id i (the same id has the same colour in every graph and run)."""
    return plt.get_cmap("tab10")(i % 10)


# ---------------------------------------------------------------- data

def read(conn, sql: str, params: tuple = ()) -> pd.DataFrame:
    """Runs a SELECT and returns the rows as a DataFrame."""
    cur = conn.cursor()
    try:
        cur.execute(sql, params)
        cols = [c[0] for c in cur.description]
        out = pd.DataFrame(cur.fetchall(), columns=cols)
        conn.commit()
        return out
    finally:
        cur.close()


def window_of(at: datetime, models: dict) -> data.Window:
    """Window of an assignment: the length of the training data, ending at `at` (as service.assign)."""
    w = models["usage"]["window"]
    return data.Window(at - (datetime.fromisoformat(w["end"]) - datetime.fromisoformat(w["start"])), at)


def analyse(tables: data.Tables, models: dict) -> dict:
    """Profiles, model inputs and silhouette of every station and of a sample of trips."""
    features, dep, arr = sp.station_features(tables)
    labels, _ = sp.assign(features, dep, arr, models)
    inputs = {"usage": sp.matrix(features, models["usage"]), "oper": sp.matrix(features, models["oper"]),
              "rhythm": np.hstack([dep.reindex(features.index).to_numpy(), arr.reindex(features.index).to_numpy()])}
    out = {"stations": tables.stations.loc[features.index], "models": {}}
    for kind in STATION_KINDS:
        out["models"][kind] = _measures(inputs[kind], labels[f"{kind}_id"].to_numpy(), models[kind])

    m = models["trip"]
    trips = tables.trips[tp.keep(tables.trips)]
    names = tp.assign(trips, m)
    ids_all = names.map(m["order"].index).to_numpy()
    rng = np.random.default_rng(SEED)
    pick = np.sort(rng.choice(len(trips), size=min(TRIP_SAMPLE, len(trips)), replace=False))
    out["models"]["trip"] = _measures(tp.matrix(trips.iloc[pick], m), ids_all[pick], m)
    out["models"]["trip"]["sizes_all"] = np.bincount(ids_all, minlength=len(m["order"]))
    out["trips"] = len(trips)
    return out


def _measures(z: np.ndarray, ids: np.ndarray, m: dict) -> dict:
    """Silhouette of each point (NaN when fewer than 2 profiles are in use) and the model."""
    ids = ids.astype(int)
    used = np.unique(ids)
    s = silhouette_samples(z, ids) if 1 < len(used) < len(ids) else np.full(len(ids), np.nan)
    return {"z": z, "ids": ids, "s": s, "model": m}


def summary(result: dict, label: str, at: datetime, window: data.Window, changed: int | None) -> dict:
    """The measures of one run, as saved in summary.json."""
    out = {"label": label, "assignment_at": at.isoformat(), "window": window.as_dict(),
           "stations": int(len(result["stations"])), "trips_profiled": int(result["trips"]),
           "usage_profile_changed_since_first_assignment": changed, "models": {}}
    for kind in KINDS:
        r = result["models"][kind]
        m, ids, s = r["model"], r["ids"], r["s"]
        sizes = r.get("sizes_all", np.bincount(ids, minlength=len(m["order"])))
        out["models"][kind] = {
            "k": len(m["order"]),
            "silhouette": _round(np.nanmean(s)) if not np.isnan(s).all() else None,
            "silhouette_at_training": _round(m.get("silhouette")),
            "stability_at_training": _round(m.get("stability"), 2),
            "profiles": {name: {"id": i, "n": int(sizes[i]),
                                "silhouette": _round(np.nanmean(s[ids == i])) if (ids == i).any() else None}
                         for i, name in enumerate(m["order"])},
        }
    return out


def _round(v, digits: int = 3):
    """Rounded number for JSON; None and NaN become None."""
    return None if v is None or pd.isna(v) else round(float(v), digits)


# ---------------------------------------------------------------- graphs

def _legend_names(m: dict, ids: np.ndarray, sizes: np.ndarray | None = None) -> list[tuple[int, str]]:
    """(id, "id name (n)") of every profile of a model."""
    sizes = np.bincount(ids, minlength=len(m["order"])) if sizes is None else sizes
    return [(i, f"{i} {name} ({sizes[i]})") for i, name in enumerate(m["order"])]


def _title(kind: str, r: dict) -> str:
    """Model name, k and mean silhouette (and the silhouette at training)."""
    s, m = r["s"], r["model"]
    now = "-" if np.isnan(s).all() else f"{np.nanmean(s):.3f}"
    train = "" if m.get("silhouette") is None else f" (training {m['silhouette']:.3f})"
    return f"{TITLES[kind]}: k = {len(m['order'])}, silhouette {now}{train}"


def plot_pca(ax, kind: str, r: dict, point_size: float = 30, alpha: float = 0.85) -> None:
    """Points on the first two principal components, coloured by profile, with the K-Means centres."""
    z, ids, m = r["z"], r["ids"], r["model"]
    pca = PCA(n_components=2, random_state=SEED).fit(z)
    p = pca.transform(z)
    for i, text in _legend_names(m, ids, r.get("sizes_all")):
        mask = ids == i
        ax.scatter(p[mask, 0], p[mask, 1], s=point_size, color=colour(i), alpha=alpha, label=text,
                   edgecolors="none")
    centres = pca.transform(m["model"].cluster_centers_)
    for c, (x, y) in enumerate(centres):
        i = m["order"].index(m["names"][c])
        ax.scatter(x, y, s=180, marker="X", color=colour(i), edgecolors="black", linewidths=1.2, zorder=5)
    var = pca.explained_variance_ratio_
    ax.set(title=_title(kind, r), xlabel=f"PC1 ({var[0]:.0%} of the variance)",
           ylabel=f"PC2 ({var[1]:.0%} of the variance)")
    ax.legend(fontsize=8, loc="best", title="profile (n)", title_fontsize=8)
    ax.grid(alpha=0.3)


def plot_silhouette(ax, kind: str, r: dict) -> None:
    """Silhouette diagram: the silhouette of every point, sorted, one band per profile."""
    ids, s, m = r["ids"], r["s"], r["model"]
    ax.set_title(_title(kind, r), fontsize=10)
    if np.isnan(s).all():
        ax.text(0.5, 0.5, "fewer than 2 profiles in use", ha="center", transform=ax.transAxes)
        return
    y = 0
    gap = max(2, len(s) // 60)
    for i, name in enumerate(m["order"]):
        values = np.sort(s[ids == i])
        if not len(values):
            continue
        ax.fill_betweenx(np.arange(y, y + len(values)), 0, values, color=colour(i), alpha=0.85)
        ax.text(-0.02, y + len(values) / 2, f"{i} {name}\n{np.mean(values):.2f}", ha="right", va="center",
                fontsize=7, transform=ax.get_yaxis_transform())
        y += len(values) + gap
    ax.axvline(np.nanmean(s), color="red", linestyle="--", linewidth=1, label=f"mean {np.nanmean(s):.3f}")
    ax.axvline(0, color="black", linewidth=0.8)
    ax.set(xlim=(-1, 1), yticks=[], xlabel="silhouette (-1 to 1: higher = better separated)")
    ax.legend(fontsize=8, loc="lower right")


def plot_map(ax, kind: str, r: dict, stations: pd.DataFrame) -> None:
    """Stations on the map, coloured by profile."""
    ids, m = r["ids"], r["model"]
    for i, text in _legend_names(m, ids):
        mask = ids == i
        ax.scatter(stations["lon"].to_numpy()[mask], stations["lat"].to_numpy()[mask], s=40, color=colour(i),
                   label=text, edgecolors="black", linewidths=0.4)
    ax.set_aspect(1 / np.cos(np.radians(stations["lat"].mean())))   # metres east and north at the same scale
    ax.set(title=TITLES[kind], xlabel="longitude", ylabel="latitude")
    ax.legend(fontsize=7, loc="best")
    ax.grid(alpha=0.3)


def plot_evolution(path: Path, history: pd.DataFrame, models: dict, at: datetime) -> None:
    """Silhouette and stations per usage profile in every assignment (station_clusters).

    One evenly spaced tick per assignment, labelled with its event time: a time axis would spread a
    few days of assignments over the range of any outlying date."""
    m = models["usage"]
    times = sorted(pd.to_datetime(history["trained_at"]).unique())
    x = np.arange(len(times))
    where = {t: i for i, t in enumerate(times)}
    fig, (top, bottom) = plt.subplots(2, 1, figsize=(max(8, 0.6 * len(times) + 4), 7), sharex=True)
    sil = history.groupby("trained_at")["silhouette"].max().astype(float).reindex(times)
    top.plot(x, sil.to_numpy(), marker="o", label="usage silhouette of each assignment")
    if m.get("silhouette") is not None:
        top.axhline(m["silhouette"], color="grey", linestyle="--", label=f"at training ({m['silhouette']:.3f})")
    marker = where.get(pd.Timestamp(at))
    if marker is not None:
        top.axvline(marker, color="red", linestyle=":", label="this report")
    top.set(ylabel="silhouette", title="Usage profiles in every assignment (event time)")
    top.legend(fontsize=8)
    top.grid(alpha=0.3)
    counts = history.pivot_table(index="trained_at", columns="profile", values="n", aggfunc="sum",
                                 fill_value=0).reindex(times, fill_value=0)
    for name in sorted(counts.columns, key=lambda n: m["order"].index(n) if n in m["order"] else len(m["order"])):
        i = m["order"].index(name) if name in m["order"] else None
        bottom.plot(x, counts[name].to_numpy(), marker="o", color="grey" if i is None else colour(i),
                    label=name if i is None else f"{i} {name}")
    if marker is not None:
        bottom.axvline(marker, color="red", linestyle=":")
    bottom.set(ylabel="stations", xlabel="assignment (end of its 7-day window, event time)")
    bottom.set_xticks(x, [f"{pd.Timestamp(t):%Y-%m-%d %H:%M}" for t in times], rotation=45, ha="right", fontsize=8)
    bottom.legend(fontsize=8, ncol=2)
    bottom.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def write_graphs(out: Path, result: dict, history: pd.DataFrame | None, models: dict, at: datetime) -> None:
    """Writes every graph of one run to `out`."""
    fig, axes = plt.subplots(1, 3, figsize=(19, 6))
    for ax, kind in zip(axes, STATION_KINDS):
        plot_pca(ax, kind, result["models"][kind])
    fig.suptitle(f"Stations on the first two principal components (assignment at {at:%Y-%m-%d %H:%M}); "
                 "X = K-Means centre")
    fig.tight_layout()
    fig.savefig(out / "stations_pca.png", dpi=130)
    plt.close(fig)

    fig, axes = plt.subplots(1, 4, figsize=(24, 7))
    for ax, kind in zip(axes, KINDS):
        plot_silhouette(ax, kind, result["models"][kind])
    fig.suptitle(f"Silhouette of each station and of {len(result['models']['trip']['ids'])} trips "
                 f"(assignment at {at:%Y-%m-%d %H:%M}); number = mean of the profile")
    fig.tight_layout()
    fig.savefig(out / "silhouette.png", dpi=130)
    plt.close(fig)

    fig, axes = plt.subplots(1, 3, figsize=(19, 7))
    for ax, kind in zip(axes, STATION_KINDS):
        plot_map(ax, kind, result["models"][kind], result["stations"])
    fig.suptitle(f"Station profiles on the map (assignment at {at:%Y-%m-%d %H:%M})")
    fig.tight_layout()
    fig.savefig(out / "map.png", dpi=130)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(9, 7))
    plot_pca(ax, "trip", result["models"]["trip"], point_size=6, alpha=0.5)
    ax.set_title(_title("trip", result["models"]["trip"]) + f"\n{len(result['models']['trip']['ids'])} of "
                 f"{result['trips']} trips; legend: all the trips of the window", fontsize=10)
    fig.tight_layout()
    fig.savefig(out / "trips_pca.png", dpi=130)
    plt.close(fig)

    if history is not None and len(history):
        plot_evolution(out / "evolution.png", history, models, at)


# ---------------------------------------------------------------- comparison of two runs

def compare(before: dict, after: dict, path: Path) -> None:
    """Prints the differences between two runs and writes comparison.png."""
    a, b = before["label"], after["label"]
    print(f"\nComparison: {a} (assignment {before['assignment_at']}) -> {b} (assignment {after['assignment_at']})")
    print(f"  {'model':<8}{'silhouette ' + a:>22}{'silhouette ' + b:>22}{'change':>9}")
    for kind in KINDS:
        s0, s1 = before["models"][kind]["silhouette"], after["models"][kind]["silhouette"]
        diff = "-" if s0 is None or s1 is None else f"{s1 - s0:+.3f}"
        print(f"  {kind:<8}{_fmt(s0):>22}{_fmt(s1):>22}{diff:>9}")
    for kind in KINDS:
        print(f"  {kind} profiles (n, silhouette): {a} -> {b}")
        p0, p1 = before["models"][kind]["profiles"], after["models"][kind]["profiles"]
        for name in p1:
            x, y = p0.get(name, {}), p1[name]
            print(f"    {y['id']} {name:<28} n {x.get('n', '-')!s:>5} -> {y['n']!s:<5}  "
                  f"silhouette {_fmt(x.get('silhouette'))} -> {_fmt(y['silhouette'])}")
    changed = after.get("usage_profile_changed_since_first_assignment")
    if changed is not None:
        print(f"  stations whose usage profile changed since the first assignment: {changed} of {after['stations']}")

    fig, axes = plt.subplots(1, 5, figsize=(27, 5.5), gridspec_kw={"width_ratios": [1, 1.3, 1.3, 1, 1.3]})
    width = 0.38
    x = np.arange(len(KINDS))
    for j, (run, shade) in enumerate(((before, 0.45), (after, 0.9))):
        values = [run["models"][k]["silhouette"] or 0 for k in KINDS]
        bars = axes[0].bar(x + (j - 0.5) * width, values, width, label=run["label"], color=plt.cm.Blues(shade))
        axes[0].bar_label(bars, fmt="%.3f", fontsize=7)
    axes[0].set(xticks=x, xticklabels=KINDS, ylabel="mean silhouette", title="Silhouette per model")
    axes[0].legend(fontsize=8)
    for ax, kind in zip(axes[1:], KINDS):
        p0, p1 = before["models"][kind]["profiles"], after["models"][kind]["profiles"]
        names = list(p1)
        x = np.arange(len(names))
        for j, (p, alpha, label) in enumerate(((p0, 0.45, a), (p1, 1.0, b))):
            values = [(p.get(n, {}).get("silhouette") or 0) for n in names]
            bars = ax.bar(x + (j - 0.5) * width, values, width, alpha=alpha, label=label,
                          color=[colour(p1[n]["id"]) for n in names])
            ax.bar_label(bars, labels=[f"n={p.get(n, {}).get('n', '-')}" for n in names], fontsize=7)
        ax.axhline(0, color="black", linewidth=0.8)
        ax.set(xticks=x, title=f"{TITLES[kind]}: silhouette per profile", ylabel="mean silhouette")
        ax.set_xticklabels([f"{p1[n]['id']} {n}" for n in names], rotation=20, ha="right", fontsize=8)
        ax.legend(fontsize=8, title="pale = first run", title_fontsize=7)
    fig.suptitle(f"{a} -> {b}")
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def _fmt(v) -> str:
    """Silhouette as text."""
    return "-" if v is None else f"{v:.3f}"


# ---------------------------------------------------------------- main

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Command-line options."""
    p = argparse.ArgumentParser(description="Graphs of the station and trip profiles of one assignment.")
    p.add_argument("--label", help="name of the output folder (default: the time of the assignment)")
    p.add_argument("--at", help="assignment to show, as in station_clusters.trained_at (default: the newest)")
    p.add_argument("--out", type=Path, default=OUT, help=f"folder of the reports (default: {OUT})")
    p.add_argument("--compare", help="label (or folder) of an earlier run to compare with")
    return p.parse_args(argv)


def main() -> None:
    """Reads one assignment from MySQL, writes the graphs and the summary, compares if asked."""
    from app import db
    from app.models import ModelStore

    args = parse_args()
    models = ModelStore(os.environ.get("MODEL_DIR", "/srv/models")).load()
    if models is None:
        sys.exit("No saved models: the ML service has not been trained yet (load stage 1 first).")
    conn = db.connect()
    try:
        history = read(conn, "SELECT trained_at, profile, COUNT(*) AS n, MAX(silhouette) AS silhouette "
                             "FROM station_clusters GROUP BY trained_at, profile ORDER BY trained_at")
        if history.empty:
            sys.exit("No assignment in station_clusters yet.")
        history["trained_at"] = pd.to_datetime(history["trained_at"])
        times = sorted(history["trained_at"].unique())
        at = pd.Timestamp(args.at) if args.at else times[-1]
        if at not in times:
            sys.exit(f"No assignment at {at}. Assignments: " + ", ".join(f"{t:%Y-%m-%d %H:%M}" for t in times))
        at = at.to_pydatetime()
        first = read(conn, "SELECT a.station_id, a.profile = f.profile AS same FROM station_clusters a "
                           "JOIN station_clusters f ON f.station_id = a.station_id AND f.trained_at = %s "
                           "WHERE a.trained_at = %s", (pd.Timestamp(times[0]).to_pydatetime(), at))
        window = window_of(at, models)
        print(f"Assignment at {at:%Y-%m-%d %H:%M}: window {window.start:%Y-%m-%d %H:%M} to "
              f"{window.end:%Y-%m-%d %H:%M} ({len(times)} assignments so far)")
        tables = data.load_tables(conn, window)
    finally:
        conn.close()

    result = analyse(tables, models)
    label = args.label or f"{at:%Y-%m-%d_%H%M}"
    out = args.out / label
    out.mkdir(parents=True, exist_ok=True)
    changed = int((first["same"] == 0).sum()) if len(first) else None
    s = summary(result, label, at, window, changed)
    (out / "summary.json").write_text(json.dumps(s, indent=1), encoding="utf-8")
    write_graphs(out, result, history, models, at)
    for kind in KINDS:
        m = s["models"][kind]
        print(f"  {kind:<7} k = {m['k']}, silhouette {_fmt(m['silhouette'])} "
              f"(training {_fmt(m['silhouette_at_training'])}): "
              + ", ".join(f"{p['id']} {name} {p['n']}" for name, p in m["profiles"].items()))
    print(f"Graphs and summary.json in {out}")

    if args.compare:
        other = Path(args.compare)
        other = other if other.is_dir() else args.out / args.compare
        if not (other / "summary.json").exists():
            sys.exit(f"No summary.json in {other}")
        compare(json.loads((other / "summary.json").read_text(encoding="utf-8")), s, out / "comparison.png")
        print(f"Comparison graph: {out / 'comparison.png'}")


if __name__ == "__main__":
    main()
