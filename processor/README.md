# SECOND SERVICE - Processor

Loads the data, validates it, computes distance, energy and cost, stores it in MySQL, asks the ML service
for the profiles and sends the live numbers to the dashboard. One Python process with several threads.
Design details, flags and tests: [PLAN.md](PLAN.md).

## How a message goes through it

```mermaid
flowchart TB
    subgraph load["(1) Data loading"]
        FILE["stage1_offline.jsonl<br/>bootstrap.py, once"]
        MQTT["MQTT status/+, trips/*<br/>listener.py (T1), QoS 1, persistent session"]
    end
    FILE --> RAW[["raw queue"]]
    MQTT --> RAW

    subgraph store["(2) Database"]
        RAW --> WORKER{"Workers T2 x WORKER_THREADS (worker.py)<br/>size, JSON, type, fields, topic, station"}
        WORKER -- "cannot fit a table" --> REJ["rejected row<br/>reason: INVALID_JSON, UNKNOWN_STATION, ..."]
        WORKER -- "valid" --> CALC["calc.py: distance, kWh, cost<br/>quality_flag (first match wins)"]
        REJ --> CLEAN[["clean queue"]]
        CALC --> CLEAN
        CLEAN --> WRITER["Writer T3 (writer.py), the only MySQL writer<br/>batch of 500 rows or 0.5 s, one transaction,<br/>idempotent; retried if MySQL is down"]
        WRITER --> DB[("MySQL<br/>station_status, trips,<br/>rejected_messages")]
    end

    subgraph out["(3) ML calls and (4) dashboard updates"]
        WRITER -- "station state changed" --> STATUS["internal/status/&lt;id&gt;<br/>QoS 1, retained"]
        WRITER -- "live numbers, at most once per second" --> COUNTERS["counters.py snapshot"]
        COUNTERS --> SCHED["Scheduler T4 (scheduler.py)<br/>every SUMMARY_INTERVAL_S (2 s)"]
        SCHED --> SUMMARY["internal/live_summary"]
        SCHED -- "every 6 h of event time" --> ML["ml_client.py: POST /assign<br/>HTTPS to the ML service"]
    end

    STATUS --> BROKER{{"Broker, then Node-RED"}}
    SUMMARY --> BROKER
```

## Start-up and shutdown

```mermaid
sequenceDiagram
    participant Main as main.py
    participant DB as MySQL
    participant Threads as Writer + Workers
    participant ML as ML service

    Main->>DB: ingest_log: is stage 1 (same SHA-256) loaded?
    alt not loaded yet
        Main->>DB: insert the 83 stations (stations.json)
    end
    Main->>Threads: start the Writer, then the Workers
    alt not loaded yet
        Main->>Threads: feed every line of stage 1 (raw queue)
        Threads->>DB: validated rows, in batches
        Main->>DB: ingest_log row (once everything is committed)
    end
    Main->>Main: start the Listener (MQTT) and the Scheduler
    opt stage 1 just loaded, or no profiles yet
        Main-)ML: POST /train (in the background)
    end
    Note over Main: logs Processor ready (scripts/run.sh waits for it)
    Note over Main,Threads: SIGTERM: disconnect MQTT, empty the queues (max 15 s), stop the threads
```

A crash while loading stage 1 leaves no `ingest_log` row, so the next start loads it again. The writes are
idempotent, so nothing is stored twice.

## What it stored: graphs

`tools/processor_report.py` reads MySQL (read only) and draws what the Processor stored. It also
recomputes the cost and the energy of every trip with `app/calc.py` and compares them with the stored
values. Run it with the platform up, best after stage 2:

```bash
bash processor/tools/processor_report.sh
```

The graphs and a `summary.json` go to `processor/reports/` (ignored by git). The graphs below are from
2026-12-07, with stage 1 and stage 2 loaded. Cost and energy recomputed with `calc.py`: 0 differences
on 24 508 trips with the `OK` flag. Rejected messages: 0.

![Quality flags per source](docs/quality.png)

The Workers apply the same rules to the stage 1 file and to the MQTT messages, so each flag has about
the same share in both. Flagged rows are kept, never deleted. `OVER_CAPACITY` is the most common issue:
the bikes and docks of the message (available and disabled) add up to more than the station's capacity.

![Cost and energy of the trips](docs/calc.png)

Each point is a trip. Members ride a classic bike free for 45 min, then pay 0.20 US$/min. Casual users
pay 4.50 US$, which includes 30 min, then 0.30 US$/min. E-bikes add 0.25 (member) or 0.35 (casual)
US$ per minute from the first minute. The energy is 15 Wh per km of straight-line distance between the
two stations, so all e-bike points are on one line. The tariff and the 15 Wh/km are assumptions (see
`.env.example` and the report).

## Files

| File | Content |
|---|---|
| `app/main.py` | starts the threads in order, stops them cleanly |
| `app/bootstrap.py` | stations and stage 1, once (`ingest_log`) |
| `app/listener.py`, `app/mqtt_client.py` | MQTT over TLS: receives stage 2 |
| `app/worker.py` | validation, flags, rejected messages |
| `app/calc.py` | distance (Haversine), energy, cost |
| `app/writer.py` | batched writes to MySQL, station updates on MQTT, live numbers |
| `app/counters.py` | the live numbers shared by the Writer and the Scheduler |
| `app/scheduler.py`, `app/ml_client.py` | live summary every 2 s, calls to the ML service |
| `app/config.py`, `app/contracts.py`, `app/db.py`, `app/threads.py` | settings, data types, MySQL connection, thread base class |
| `tests/` | 57 unit tests (no services needed) |
| `tools/processor_report.py`, `.sh` | graphs of the stored data, check of the cost and energy |
| `docs/` | the graphs shown here |
