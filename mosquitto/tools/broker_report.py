# ==================================================================================================
# FIRST SERVICE - MQTT Broker (Mosquitto)
# tools/broker_report.py: replays stage 2 and measures it end to end (run by hand, not part of the service).
# ==================================================================================================
"""Stage 2 replay with measurements, and an optional broker restart halfway.

Follows every message at three points, once per second:

  published      Client 1 handed it to paho (publish() called)
  acknowledged   the broker confirmed it (PUBACK, QoS 1)
  stored         it is in MySQL (status rows, trip starts and ends, and rejected messages)

and writes to mosquitto/reports/<label>/:

  timeline.png   the three counts over time, with the broker restart shaded
  rate.png       messages per second published and stored
  summary.json   totals, per-type counts and the checks (stored = lines in the file, nothing rejected)

Run it with the platform up and stage 2 not loaded yet, from the project folder:

    bash scripts/setup.sh --no-install --reset && bash scripts/run.sh     # stage 1 only
    bash mosquitto/tools/broker_report.sh                                 # speed 1200, restart halfway
    bash mosquitto/tools/broker_report.sh --no-restart --label plain

Client 1 runs inside this process (client1/publisher.py), so its counters can be read every second.
MySQL is read with the read-only Node-RED user, inside the db container. The broker's own statistics
($SYS) are not used: the ACL lets the clients read only the uptime (for the healthcheck).
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import sys
import threading
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "client1"))
import publisher  # noqa: E402  (loads .env and sets up logging)

import matplotlib  # noqa: E402

matplotlib.use("Agg")   # files only, no window
import matplotlib.pyplot as plt  # noqa: E402

log = logging.getLogger("broker_report")
OUT = ROOT / "mosquitto" / "reports"
TYPES = ("station_status", "trip_started", "trip_ended")


# ---------------------------------------------------------------- MySQL (read only)

def mysql(sql: str) -> list[list[str]]:
    """Runs SELECTs in the db container as the read-only Node-RED user (TLS); one list per row."""
    env = dict(os.environ, MYSQL_PWD=os.environ["DB_NODERED_PASSWORD"])   # not on the command line
    cmd = ["docker", "compose", "exec", "-T", "-e", "MYSQL_PWD", "db",
           "mysql", "-h", "127.0.0.1", "--ssl-mode=REQUIRED", "-u", os.environ["DB_NODERED_USER"],
           "-N", "-B", "-D", os.environ["DB_NAME"], "-e", sql]
    out = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, timeout=60, check=True)
    return [line.split("\t") for line in out.stdout.strip().splitlines()]


def stored_by_type(first_seq: int) -> dict[str, int]:
    """Messages of the file (seq >= first_seq) that reached MySQL, per type, plus the rejected ones."""
    rows = mysql(
        f"SELECT COUNT(*) FROM station_status WHERE seq >= {first_seq}; "
        f"SELECT COUNT(*) FROM trips WHERE seq_start >= {first_seq}; "
        f"SELECT COUNT(*) FROM trips WHERE seq_end >= {first_seq}; "
        f"SELECT COUNT(*) FROM rejected_messages WHERE seq >= {first_seq};")
    counts = [int(r[0]) for r in rows]
    return dict(zip(TYPES + ("rejected",), counts))


# ---------------------------------------------------------------- the file

def read_file(path: Path) -> tuple[int, Counter, float]:
    """(first seq, messages per type, seconds of event time from the first to the last message)."""
    first_seq, types, first_ts, last_ts = None, Counter(), None, None
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            msg = json.loads(line)
            ts = datetime.fromisoformat(msg["ts"])
            first_seq = msg["seq"] if first_seq is None else min(first_seq, msg["seq"])
            first_ts = first_ts or ts
            last_ts = ts
            types[msg["type"]] += 1
    return first_seq, types, (last_ts - first_ts).total_seconds()


# ---------------------------------------------------------------- the run

class Run:
    """Client 1 in a thread, a sampler for its counters and one for MySQL, and the broker restart."""

    def __init__(self, args: argparse.Namespace, first_seq: int):
        self.args, self.first_seq = args, first_seq
        self.stats = publisher.Stats()
        self.conn = publisher.Connection(self.stats)
        self.stop = threading.Event()      # stops the samplers
        self.done = threading.Event()      # the replay loop has published the last line
        self.t0 = 0.0
        self.client_samples: list[tuple[float, int, int, bool]] = []   # t, published, acked, connected
        self.db_samples: list[tuple[float, int]] = []                  # t, stored
        self.restart: dict[str, float] = {}

    def now(self) -> float:
        return time.monotonic() - self.t0

    def stored(self) -> int:
        return sum(v for k, v in stored_by_type(self.first_seq).items())

    def sample_client(self) -> None:
        while not self.stop.is_set():
            self.client_samples.append((self.now(), self.stats.published, self.stats.acked,
                                        self.conn.connected.is_set()))
            self.stop.wait(1.0)

    def sample_db(self) -> None:
        while not self.stop.is_set():
            try:
                self.db_samples.append((self.now(), self.stored()))
            except subprocess.SubprocessError as exc:
                log.warning("MySQL not read (%s)", exc)
            self.stop.wait(2.0)

    def restart_broker(self) -> None:
        """At --restart-at seconds: restart the broker container, then wait for Client 1 to reconnect."""
        if self.stop.wait(self.args.restart_at):
            return
        log.info("restarting the broker (docker compose restart mosquitto)")
        self.restart["start"] = self.now()
        subprocess.run(["docker", "compose", "restart", "mosquitto"], cwd=ROOT, check=True,
                       capture_output=True, timeout=120)
        self.restart["broker_back"] = self.now()
        while not self.conn.connected.is_set() and not self.stop.is_set():
            time.sleep(0.2)
        self.restart["client_back"] = self.now()
        log.info("broker back after %.1f s; Client 1 reconnected after %.1f s",
                 self.restart["broker_back"] - self.restart["start"],
                 self.restart["client_back"] - self.restart["start"])

    def replay(self, client) -> None:
        publisher.replay(client, self.args.file, self.args.speed, self.stats, stop=threading.Event())
        self.done.set()

    def go(self, expected: int) -> dict:
        p_args = publisher.parse_args(["--speed", str(self.args.speed), "--file", str(self.args.file)])
        client = publisher.make_client(p_args, self.conn)
        client.connect_async(p_args.host, p_args.port, keepalive=60)
        client.loop_start()
        self.conn.connected.wait(30)
        if self.conn.fatal or not self.conn.connected.is_set():
            sys.exit(f"Client 1 could not connect: {self.conn.fatal or 'timeout'}")

        self.t0 = time.monotonic()
        threads = [threading.Thread(target=self.sample_client, daemon=True),
                   threading.Thread(target=self.sample_db, daemon=True),
                   threading.Thread(target=self.replay, args=(client,), daemon=True)]
        if not self.args.no_restart:
            threads.append(threading.Thread(target=self.restart_broker, daemon=True))
        for t in threads:
            t.start()

        self.done.wait()
        replay_s = self.now()
        log.info("replay finished in %.1f s; waiting for the PUBACKs and for MySQL", replay_s)
        publisher.wait_for_acks(self.stats, timeout_s=120)
        # Wait until MySQL holds every message, or the count stops growing for 30 s
        last, still_since, deadline = -1, self.now(), self.now() + 300
        while self.now() < deadline:
            n = self.db_samples[-1][1] if self.db_samples else 0
            if n >= expected:
                break
            if n != last:
                last, still_since = n, self.now()
            elif self.now() - still_since > 30:
                break
            time.sleep(1.0)
        time.sleep(2.5)   # one more MySQL sample
        self.stop.set()
        client.disconnect()
        client.loop_stop()
        return {"replay_s": round(replay_s, 1), "end_s": round(self.now(), 1)}


# ---------------------------------------------------------------- graphs

def shade_restart(ax, restart: dict) -> None:
    if restart:
        ax.axvspan(restart["start"], restart["client_back"], color="#d62728", alpha=0.15,
                   label=f"broker restart: Client 1 offline "
                         f"{restart['client_back'] - restart['start']:.1f} s")


def timeline(run: Run, expected: int, out: Path) -> None:
    fig, ax = plt.subplots(figsize=(10, 5.5))
    t, pub, ack, _ = zip(*run.client_samples)
    ax.plot(t, pub, label="published by Client 1", color="#1f77b4", lw=2)
    ax.plot(t, ack, label="acknowledged by the broker (PUBACK)", color="#ff7f0e", lw=2, ls="--")
    if run.db_samples:
        td, st = zip(*run.db_samples)
        ax.plot(td, st, label="stored in MySQL", color="#2ca02c", lw=2)
    ax.axhline(expected, color="grey", ls=":", lw=1, label=f"messages in the file ({expected:,})")
    shade_restart(ax, run.restart)
    ax.set_xlabel("seconds since the start of the replay")
    ax.set_ylabel("messages (cumulative)")
    ax.set_title(f"Stage 2 replay at --speed {run.args.speed:g}: published, acknowledged and stored")
    ax.legend(loc="upper left")
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(out / "timeline.png", dpi=150)
    plt.close(fig)


def per_second(samples: list[tuple[float, int]]) -> tuple[list[float], list[float]]:
    xs, ys = [], []
    for (t1, n1), (t2, n2) in zip(samples, samples[1:]):
        if t2 > t1:
            xs.append(t2)
            ys.append((n2 - n1) / (t2 - t1))
    return xs, ys


def rate(run: Run, out: Path) -> None:
    fig, ax = plt.subplots(figsize=(10, 4.5))
    x, y = per_second([(t, p) for t, p, _, _ in run.client_samples])
    ax.plot(x, y, label="published per second", color="#1f77b4", lw=1.5)
    x, y = per_second([(t, a) for t, _, a, _ in run.client_samples])
    ax.plot(x, y, label="acknowledged per second", color="#ff7f0e", lw=1.2, ls="--")
    x, y = per_second(run.db_samples)
    ax.plot(x, y, label="stored per second", color="#2ca02c", lw=1.5)
    shade_restart(ax, run.restart)
    ax.set_xlabel("seconds since the start of the replay")
    ax.set_ylabel("messages per second")
    ax.set_title("Throughput: the backlog of the restart is delivered when the broker is back")
    ax.legend(loc="upper left")
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(out / "rate.png", dpi=150)
    plt.close(fig)


# ---------------------------------------------------------------- main

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Replays stage 2 and measures it end to end.")
    p.add_argument("--speed", type=float, default=1200.0, help="replay speed (default 1200: about 4 min)")
    p.add_argument("--restart-at", type=float, default=None,
                   help="seconds after the start to restart the broker (default: halfway)")
    p.add_argument("--no-restart", action="store_true", help="do not restart the broker")
    p.add_argument("--label", default="restart", help="folder name under mosquitto/reports/")
    p.add_argument("--file", type=Path, default=ROOT / "dataset-IdC-2627" / "stage2_online.jsonl")
    args = p.parse_args(argv)
    if args.speed <= 0:
        p.error("--speed must be positive (the timing of the replay is what is measured)")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    first_seq, types, span_s = read_file(args.file)
    expected = sum(types.values())
    if args.restart_at is None:
        args.restart_at = round(span_s / args.speed / 2)

    before = stored_by_type(first_seq)
    if sum(before.values()):
        sys.exit(f"stage 2 is already in the database ({sum(before.values())} messages): start from stage 1 "
                 "with 'bash scripts/setup.sh --no-install --reset' and 'bash scripts/run.sh'")
    log.info("%d messages, about %.0f s at --speed %g; broker restart: %s", expected, span_s / args.speed,
             args.speed, "none" if args.no_restart else f"at {args.restart_at:g} s")

    run = Run(args, first_seq)
    times = run.go(expected)

    after = stored_by_type(first_seq)
    stored = sum(after[t] for t in TYPES)
    checks = {
        "all published": run.stats.published == expected,
        "all acknowledged": run.stats.acked >= run.stats.published,
        "stored = messages in the file": stored == expected,
        "stored per type = file per type": all(after[t] == types[t] for t in TYPES),
        "nothing rejected": after["rejected"] == 0,
    }
    summary = {
        "speed": args.speed, "messages_in_file": expected, "file_per_type": dict(types),
        "published": run.stats.published, "acknowledged": run.stats.acked,
        "stored": stored, "stored_per_type": {t: after[t] for t in TYPES}, "rejected": after["rejected"],
        "client1_disconnects": run.stats.disconnects, "max_lag_s": round(run.stats.max_lag_s, 2),
        "restart": {k: round(v, 1) for k, v in run.restart.items()}, **times,
        "checks": checks,
    }

    out = OUT / args.label
    out.mkdir(parents=True, exist_ok=True)
    timeline(run, expected, out)
    rate(run, out)
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(f"\nStage 2 at --speed {args.speed:g}: {expected} messages in the file")
    print(f"  published {run.stats.published}, acknowledged {run.stats.acked}, stored {stored}, "
          f"rejected {after['rejected']}, Client 1 disconnects {run.stats.disconnects}")
    if run.restart:
        r = run.restart
        print(f"  broker restart at {r['start']:.0f} s: broker back after {r['broker_back'] - r['start']:.1f} s, "
              f"Client 1 reconnected after {r['client_back'] - r['start']:.1f} s")
    for name, ok in checks.items():
        print(f"  [{'ok' if ok else 'FAIL'}] {name}")
    print(f"  graphs and summary in {out.relative_to(ROOT)}")
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
