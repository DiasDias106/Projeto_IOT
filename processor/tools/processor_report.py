# ==================================================================================================
# SECOND SERVICE - Processor
# tools/processor_report.py: graphs of what the Processor stored (run by hand, not part of the service).
# ==================================================================================================
"""Graphs of the Processor's output, read from MySQL.

Writes to processor/reports/:

  quality.png    quality flags, as a share of the rows of each source (stage 1 file, stage 2 over MQTT):
                 the same rules give about the same shares on both
  calc.png       cost against duration (members, casual users) and energy against distance (e-bikes):
                 the tariff and the 15 Wh/km of calc.py, as stored
  summary.json   counts, and the check that cost and energy recomputed with processor/app/calc.py
                 are equal to the stored values

Read only (the Node-RED user, inside the db container). Run it with the platform up, from the project
folder, best after stage 2:

    bash processor/tools/processor_report.sh
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")
sys.path.insert(0, str(ROOT))
from processor.app import calc  # noqa: E402  (the same functions the Workers use)

import matplotlib  # noqa: E402

matplotlib.use("Agg")   # files only, no window
import matplotlib.pyplot as plt  # noqa: E402

OUT = ROOT / "processor" / "reports"

# Colours: one per source, one per bike type; text in grey, not in the series colour
BLUE, ORANGE = "#257de0", "#f47230"
TEXT, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
SOURCES = {"stage1": ("stage 1 (file)", BLUE), "mqtt": ("stage 2 (MQTT)", ORANGE)}
BIKES = {"classic_bike": ("classic", BLUE), "electric_bike": ("electric", ORANGE)}
MAX_MIN = 90    # the cost panels show trips up to 90 min (the tariff steps are at 30 and 45 min)

plt.rcParams.update({"axes.edgecolor": MUTED, "axes.labelcolor": TEXT, "xtick.color": MUTED,
                     "ytick.color": MUTED, "axes.titlecolor": TEXT, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.grid": True, "grid.color": GRID,
                     "axes.axisbelow": True})


def mysql(sql: str) -> list[list[str]]:
    """Runs a SELECT in the db container as the read-only Node-RED user (TLS); one list per row."""
    env = dict(os.environ, MYSQL_PWD=os.environ["DB_NODERED_PASSWORD"])   # not on the command line
    cmd = ["docker", "compose", "exec", "-T", "-e", "MYSQL_PWD", "db",
           "mysql", "-h", "127.0.0.1", "--ssl-mode=REQUIRED", "-u", os.environ["DB_NODERED_USER"],
           "-N", "-B", "-D", os.environ["DB_NAME"], "-e", sql]
    out = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, timeout=120, check=True)
    return [line.split("\t") for line in out.stdout.strip().splitlines()]


# ---------------------------------------------------------------- quality flags

def flag_counts() -> dict[str, dict[str, dict[str, int]]]:
    """{table: {source: {flag: rows}}}; open trips (flag NULL) are left out."""
    counts: dict[str, dict[str, dict[str, int]]] = {"station_status": {}, "trips": {}}
    for table in counts:
        rows = mysql(f"SELECT source, quality_flag, COUNT(*) FROM {table} "
                     "WHERE quality_flag IS NOT NULL GROUP BY source, quality_flag")
        for source, flag, n in rows:
            counts[table].setdefault(source, {})[flag] = int(n)
    return counts


def quality(counts: dict, rejected: int, out: Path) -> None:
    """Horizontal bars: share of each flag (not OK) in the rows of its table, per source."""
    flags = [(t, f) for t in counts for f in sorted({f for s in counts[t].values() for f in s} - {"OK"},
                                                     key=lambda f: -sum(s.get(f, 0) for s in counts[t].values()))]
    fig, ax = plt.subplots(figsize=(10, 0.55 * len(flags) + 1.8))
    h = 0.38
    for i, (source, (name, colour)) in enumerate(SOURCES.items()):
        ys, xs, labels = [], [], []
        for j, (table, flag) in enumerate(flags):
            by_flag = counts[table].get(source, {})
            total = sum(by_flag.values())
            n = by_flag.get(flag, 0)
            ys.append(j + (i - 0.5) * h)
            xs.append(100 * n / total if total else 0)
            labels.append(f"{xs[-1]:.2f} % ({n})")
        ax.barh(ys, xs, height=h - 0.04, color=colour, label=name)
        for y, x, lab in zip(ys, xs, labels):
            ax.text(x, y, " " + lab, va="center", fontsize=8, color=TEXT)
    ax.set_yticks(range(len(flags)), [f"{f}\n({'status' if t == 'station_status' else 'trips'})"
                                      for t, f in flags], fontsize=9)
    ax.invert_yaxis()
    ax.set_xlabel("% of the rows of the table from that source")
    ax.set_xlim(0, max(ax.get_xlim()[1] * 1.15, 1))
    ax.grid(axis="y", visible=False)
    ok = {t: sum(s.get("OK", 0) for s in counts[t].values()) for t in counts}
    tot = {t: sum(sum(s.values()) for s in counts[t].values()) for t in counts}
    ax.set_title("Quality flags set by the Workers (rows kept, not deleted)\n"
                 f"OK: {ok['station_status']:,} of {tot['station_status']:,} status rows, "
                 f"{ok['trips']:,} of {tot['trips']:,} trips; rejected messages: {rejected}",
                 fontsize=11)
    ax.legend(loc="lower right", frameon=False)
    fig.tight_layout()
    fig.savefig(out / "quality.png", dpi=150)
    plt.close(fig)


# ---------------------------------------------------------------- cost and energy

def ok_trips() -> list[dict]:
    rows = mysql("SELECT member_casual, rideable_type, duration_s, cost_usd, distance_km, energy_kwh "
                 "FROM trips WHERE quality_flag = 'OK'")
    return [{"user": u, "bike": b, "duration_s": int(d), "cost": float(c),
             "distance": None if km == "NULL" else float(km), "energy": None if e == "NULL" else float(e)}
            for u, b, d, c, km, e in rows]


def check_calc(trips: list[dict]) -> dict:
    """Cost and energy recomputed with calc.py; mismatches over half a cent / 0.1 Wh."""
    cost_bad = sum(abs(calc.trip_cost_usd(t["user"], t["bike"], t["duration_s"]) - t["cost"]) > 0.005
                   for t in trips)
    with_energy = [t for t in trips if t["distance"] is not None and t["energy"] is not None]
    energy_bad = sum(abs(calc.energy_kwh(t["bike"], t["distance"]) - t["energy"]) > 1e-4 for t in with_energy)
    return {"trips_ok": len(trips), "cost_mismatches": cost_bad,
            "trips_with_energy": len(with_energy), "energy_mismatches": energy_bad}


def calc_graph(trips: list[dict], out: Path) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.8))
    included = {"member": calc.MEMBER_INCLUDED_MIN, "casual": calc.CASUAL_INCLUDED_MIN}
    for ax, user in zip(axes[:2], ("member", "casual")):
        for bike, (name, colour) in BIKES.items():
            pts = [(t["duration_s"] / 60, t["cost"]) for t in trips
                   if t["user"] == user and t["bike"] == bike and t["duration_s"] <= MAX_MIN * 60]
            n = sum(t["user"] == user and t["bike"] == bike for t in trips)
            ax.scatter([p[0] for p in pts], [p[1] for p in pts], s=6, color=colour, alpha=0.5,
                       linewidths=0, label=f"{name} ({n:,} trips)")
        ax.axvline(included[user], color=MUTED, linestyle=":", linewidth=1)
        lo, hi = ax.get_ylim()
        ax.text(included[user], lo + 0.55 * (hi - lo), f" {included[user]} min included",
                color=MUTED, fontsize=8, va="center")
        ax.set_title(f"{'Members' if user == 'member' else 'Casual users'}: cost of a trip", fontsize=11)
        ax.set_xlabel(f"duration (min, trips up to {MAX_MIN} min shown)")
        ax.set_ylabel("cost (US$)")
        ax.set_xlim(0, MAX_MIN)
        ax.legend(loc="upper left", frameon=False, markerscale=2.5)
    ax = axes[2]
    pts = [(t["distance"], 1000 * t["energy"]) for t in trips
           if t["bike"] == "electric_bike" and t["distance"] is not None and t["energy"] is not None]
    ax.scatter([p[0] for p in pts], [p[1] for p in pts], s=6, color=ORANGE, alpha=0.5, linewidths=0)
    ax.set_title(f"E-bikes: energy = {calc.EBIKE_WH_PER_KM:g} Wh/km x distance ({len(pts):,} trips)",
                 fontsize=11)
    ax.set_xlabel("straight-line distance between stations (km)")
    ax.set_ylabel("energy (Wh)")
    fig.tight_layout()
    fig.savefig(out / "calc.png", dpi=150)
    plt.close(fig)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    counts = flag_counts()
    rejected = int(mysql("SELECT COUNT(*) FROM rejected_messages")[0][0])
    quality(counts, rejected, OUT)
    trips = ok_trips()
    check = check_calc(trips)
    calc_graph(trips, OUT)
    summary = {"flags": counts, "rejected": rejected, "calc_check": check}
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"{check['trips_ok']} OK trips: cost recomputed with calc.py differs on {check['cost_mismatches']}, "
          f"energy on {check['energy_mismatches']} of {check['trips_with_energy']}; rejected {rejected}")
    print(f"graphs and summary in {OUT.relative_to(ROOT)}")
    return 0 if check["cost_mismatches"] == check["energy_mismatches"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
