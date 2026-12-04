# Architecture Decisions

Bike-Sharing Infrastructure Management, IdC 2026/27, group 15.

This document records the main architecture decisions of the platform, why each was taken, which
alternatives were considered and what it costs. It is the source for the architecture, communication
and security sections of the report. Each decision lists the evidence that it works, measured on the
running system.

Related documents: [design-plan.md](design-plan.md) (original design),
[processor/PLAN.md](processor/PLAN.md) (processor details), [README.md](README.md) (how to run).

## Summary

| # | Decision | Choice |
|---|---|---|
| 1 | Deployment | Docker Compose, five services on one private network |
| 2 | Message broker | Eclipse Mosquitto 2.0, MQTT over TLS on port 8883 |
| 3 | Transport security | TLS on every connection, certificates signed by a group CA |
| 4 | Authentication and authorisation | One user per client, no anonymous access, least-privilege ACL and DB grants |
| 5 | Topic design | `idc/fc15/{status/<id>, trips/started, trips/ended}` in, `idc/fc15/internal/...` out |
| 6 | Delivery guarantee | QoS 1 with persistent sessions, idempotent storage |
| 7 | Broker queue limits | Raised so that a burst of the full online dataset is never dropped |
| 8 | Client 1 (station emulator) | Replays the file unchanged, timing anchored to the start, auto-reconnect |
| 9 | Processor | One process, four thread roles connected by two queues |
| 10 | Stage 1 and stage 2 ingestion | The same pipeline for both; stage 1 loaded exactly once |
| 11 | Database | MySQL 8.4, relational schema with a trip lifecycle row |
| 12 | Data quality | Keep and flag suspicious data; dead-letter table for unusable messages |
| 13 | Time | Event time drives the logic; wall clock only for the live refresh |
| 14 | Dashboard data paths | Live values pushed over MQTT; history queried from MySQL |
| 15 | ML service | Separate Flask service over HTTPS; station and trip profiles (K-Means), trained once on stage 1 and assigned every 6 h of event time; Isolation Forest anomalies |
| 16 | Dashboard technology | Node-RED with node-red-dashboard, worldmap and a TLS-capable MySQL node |
| 17 | Start-up order | Health checks on every service; dependents wait until they are healthy |
| 18 | Reproducibility and testing | Setup and run scripts, generated secrets, automated tests |

---

## 1. Deployment: Docker Compose with five services

**Context.** The specification requires a containerised cloud platform with an MQTT broker, a
subscriber/processor, a database, an ML processor and a dashboard.

**Decision.** One `docker-compose.yml` with the services `mosquitto`, `processor`, `db`, `ml` and
`nodered` on a single private bridge network. Only two ports are published on the host: 8883 (MQTT
over TLS, for Client 1) and 1880 (HTTPS, for the operators). MySQL (3306) and the ML API (5000) are
reachable only inside the network. Client 1 runs on the host, as the specification allows, because
it represents devices outside the cloud.

**Alternatives.** Running the services directly on the host (harder to reproduce, conflicts with
local installations); one container with everything (no isolation, against the microservices model).

**Consequences.** Any group member starts the whole platform with one command. The attack surface on
the host is two TLS ports. Data lives in named volumes (`db_data`, `mosquitto_data`, `ml_models`) and survives
restarts; the schema only runs on an empty volume, so a schema change needs
`bash scripts/setup.sh --reset`.

## 2. Message broker: Mosquitto over TLS on port 8883

**Context.** The specification names Mosquitto, port 1883 and remote access from the host, and also
requires all communication to be secure.

**Decision.** The official `eclipse-mosquitto:2.0.20` image with our own configuration: a single TLS
listener on 8883 (TLS 1.2 or newer), no plain-text listener, persistence enabled.

**Alternatives.** TLS on 1883, the port the specification names. 1883 is the IANA-registered port for
plain MQTT and 8883 the one for MQTT over TLS, so the group uses 8883: a client that sees the port
expects TLS. There is no plain listener, so no unencrypted MQTT is possible. The port is `MQTT_PORT`
in `.env`.

**Evidence.** A plain-text MQTT CONNECT on the broker port receives no CONNACK (the TLS handshake
fails).

## 3. Transport security: TLS everywhere with a group CA

**Context.** Confidentiality, integrity and authenticity are required for all communication.

**Decision.** `scripts/gen-certs.sh` (OpenSSL) creates a group certificate authority and one server
certificate per service, each with the service's DNS names in the Subject Alternative Name
(`mosquitto`, `db`, `ml`, `nodered`, plus `localhost` for the two published services). Every client
verifies the server certificate and host name against the group CA:

| Connection | Protocol |
|---|---|
| Client 1 → broker, processor → broker, Node-RED → broker | MQTT over TLS |
| Processor → MySQL, ML → MySQL, Node-RED → MySQL | MySQL TLS (`require_secure_transport=ON`) |
| Processor → ML | HTTPS |
| Operator browser → Node-RED | HTTPS |

Node-RED trusts the group CA through `NODE_EXTRA_CA_CERTS`, which covers its MySQL and MQTT
connections. Each container mounts only its own key. Private keys and the CA key are never committed.

**Alternatives.** Self-signed certificates per service (each client would need to trust each one);
a public CA such as Let's Encrypt (needs public DNS names, not possible on a laptop); TLS only on the
external links (the specification asks for all communications).

**Evidence.** A client without the group CA fails with `CERTIFICATE_VERIFY_FAILED` on MQTT and with
`HANDSHAKE_SSL_ERROR` on MySQL. MySQL connections negotiate TLS 1.3.

## 4. Authentication and authorisation: least privilege

**Decision.**

- **MQTT.** Anonymous access is disabled. Each client has its own user (`client1`, `processor`,
  `nodered`). The password file and the ACL (user names and topic prefix) are built from `.env` when
  the broker container starts, so no password is stored in the repository. The ACL gives each user
  only what it needs:

  | User | May publish | May subscribe |
  |---|---|---|
  | `client1` | `idc/fc15/status/+`, `idc/fc15/trips/started`, `idc/fc15/trips/ended` | nothing |
  | `processor` | `idc/fc15/internal/#` | the three station topics |
  | `nodered` | nothing | `idc/fc15/internal/#` |

- **MySQL.** One user per service, all with `REQUIRE SSL`. The processor reads and writes the data;
  the ML service reads everything and writes only the profiles (`station_clusters`, `trip_profiles`)
  and the choice of k (`k_choice`);
  Node-RED is read-only.
- **Secrets.** `scripts/gen-env.py` creates `.env` with random passwords and a bcrypt hash for the
  Node-RED editor. `.env` is ignored by git. Node-RED flows hold only references
  (`${DB_PASSWORD}`, `${MQTT_PASSWORD}`), never the values.
- **Configuration.** Every setting is in `.env`, not only the secrets: hosts, ports, topic prefix,
  intervals, data thresholds, energy and tariff assumptions, the dataset time zone. The code has no
  defaults (a missing value stops the service with its name). Node-RED reads its broker, database
  and topics as `${...}`; `mosquitto/config/entrypoint.sh` writes the listener port and the ACL from
  `.env`. Kept in the code on purpose: ML hyperparameters (k, seeds,
  anomaly share), the data contract (fields, flags, id formats) and internal timings (queues,
  retries).

**Consequences.** A stolen Client 1 password cannot read data or forge internal topics; the
dashboard cannot change the database.

**Evidence.** 10/10 automated checks pass (`python scripts/infra_tests.py security`): wrong password,
anonymous client, plain MQTT and an unknown CA are refused; `client1` cannot publish to `internal/#`
or outside `idc/fc15`; `nodered` cannot read station data. `nodered` and `ml` get `INSERT command
denied` on the data tables.

## 5. Topic design

**Decision.**

| Topic | Publisher | Subscriber | Notes |
|---|---|---|---|
| `idc/fc15/status/<station_id>` | Client 1 | Processor | one topic per station |
| `idc/fc15/trips/started` | Client 1 | Processor | |
| `idc/fc15/trips/ended` | Client 1 | Processor | complete trip record |
| `idc/fc15/internal/status/<station_id>` | Processor | Node-RED | QoS 1, **retained**: latest state per station |
| `idc/fc15/internal/live_summary` | Processor | Node-RED | every 2 s: KPIs for the live dashboard |

The first three are the ones given in the specification. The internal topics let the live dashboard
update without polling the database. Retained station messages mean a dashboard that opens (or
reconnects) gets the state of all 83 stations at once. The processor also rejects a message whose
topic does not match its payload (`TOPIC_MISMATCH`), so one station cannot report for another.

## 6. Delivery guarantee: QoS 1 plus idempotent storage

**Context.** Station updates and trips must not be lost, even if the broker or a client restarts.

**Decision.** All station messages use QoS 1 (at least once) with persistent sessions
(`clean_session=False`), so messages published or queued while a client is disconnected are
delivered when it reconnects. Duplicates, which QoS 1 allows, are made harmless by the database:
`station_status.seq` is unique, `trips.trip_id` is the primary key, and rejected messages are unique
by payload hash. Every write is an `INSERT ... ON DUPLICATE KEY UPDATE`, so storing a message twice
gives the same result as storing it once.

**Alternatives.** QoS 2 (exactly once in the broker, but four packets per message and still not
end-to-end exactly once if the consumer crashes after receiving); QoS 0 (loses messages on any
disconnection).

**Consequences.** Effectively exactly-once storage with the cheaper QoS 1.

**Evidence.** The broker was restarted in the middle of a replay: Client 1 and the subscriber
reconnected with their sessions and 19,856 of 19,856 messages arrived, with no loss and no
duplicates. A MySQL restart during a replay also loses nothing (the writer retries the batch).

## 7. Broker queue limits

**Context.** Found during load testing: with Client 1 at full speed (about 2,400 messages/s), the
subscriber received only 16,940 of 19,856 messages (about 15 % lost), although the broker had
acknowledged all of them. By default Mosquitto queues at most 1,000 QoS 1 messages per subscriber
and silently drops the rest.

**Decision.** `max_queued_messages 50000` (the whole online dataset fits), `max_inflight_messages
100`, and `autosave_interval 60` so that sessions and queues are written to disk every minute instead
of every 30 minutes.

**Evidence.** After the change, 19,856 of 19,856 messages at about 2,500 messages/s, with no loss
and no duplicates. This is one of the challenges worth describing in the report.

## 8. Client 1: station emulator

**Decision.** `client1/publisher.py` reads `stage2_online.jsonl` and publishes each line on the
topic of its type, with QoS 1.

- **Payload unchanged.** The original `ts` is kept; the processor works in event time (decision 13).
- **Timing anchored to the start.** The wait for each message is `t0 + (ts − ts0) / speed − now`,
  not `Δts / speed` added message by message. Delays (for example during a reconnection) do not
  accumulate: the publisher catches up and stays aligned. Messages with the same `ts` go out together.
  The speed factor is configurable (`--speed 60` replays one hour per minute; `--speed 0` sends
  without waiting, for load tests).
- **Reconnection.** Automatic, with a 1 to 30 s back-off. With a persistent session, messages
  published while disconnected wait in the client queue and are sent on reconnection.
- **Clean stop.** At the end it waits for every acknowledgement (PUBACK). On Ctrl+C it prints the
  last `seq`, so a replay can resume with `--from-seq`. Wrong credentials stop it immediately
  instead of retrying forever.

**Evidence.** At `--speed 3600` the three days take 72.1 s against 71.9 s in theory, with a maximum
lag of 0.08 s. The dataset is time-ordered (no timestamp goes backwards), which the anchored timing
relies on.

## 9. Processor: one process, four thread roles, two queues

**Context.** The specification places the MQTT subscriber and the processor in the same service. The
processor must receive messages, validate them, compute derived values, store them, notify the
dashboard and trigger the ML profiles.

**Decision.** One Python process with separate roles connected by thread-safe queues:

| Role | Count | Job | Never does |
|---|---|---|---|
| T1 Listener | 1 | MQTT network loop; puts raw bytes in the raw queue | parse, compute, touch MySQL |
| T2 Worker | `WORKER_THREADS` (2) | validate, set `quality_flag`, compute distance, kWh and cost | touch MySQL |
| T3 Writer | 1 | owns the only MySQL connection; batched, idempotent writes; publishes station updates | compute |
| T4 Scheduler | 1 | publishes `live_summary` every 2 s; requests a profile update every 6 h of event time | block T1 to T3 |

The listener only enqueues, so it never blocks the MQTT keep-alive, even when MySQL is slow. A
single writer avoids concurrent transactions and lock contention, and writes in batches (up to 500
rows or 0.5 s), one transaction per batch. Several workers are safe because every write is
independent of message order: a `trip_ended` processed before its `trip_started` gives the same row.

**Alternatives.** Separate containers for subscriber and processor with a second broker hop (more
moving parts, no benefit at this volume); writing to MySQL inside the MQTT callback (blocks the
network loop and loses messages under load); asyncio (fine, but the MQTT and MySQL client libraries
used are blocking).

**Derived values** (assumptions of section 2.1 of the specification): Haversine distance between the
stations' reference coordinates (0 for round trips); energy `15 Wh/km × distance` for electric bikes
only; cost with minutes rounded up, member `0.20 $/min` after 45 min, casual `4.50 $ + 0.30 $/min`
after 30 min, e-bike surcharge on every minute (`0.25 $` member, `0.35 $` casual).

**Evidence.** Stage 1 (53,724 messages) loads in about 35 s in Docker. 57 unit tests pass.

## 10. Stage 1 and stage 2 through the same pipeline

**Decision.** At start-up the processor feeds every line of `stage1_offline.jsonl` into the same raw
queue that MQTT messages use. Both stages therefore go through the same validation, cleaning rules
and writer. Stage 1 is loaded only once: when the writer has committed everything, a row with the
file's SHA-256 is written to `ingest_log`. On the next start that row is found and the file is
skipped. A crash during the load leaves no row, so the next start loads it again, which is safe
because all writes are idempotent. The first training is requested after stage 1 is committed.

**Consequences.** One code path to test and explain; restarts never duplicate data.

**Evidence.** After stage 1 the database holds exactly the dataset: 83 stations, 16,560 status rows
(= `station_status` messages) and 18,585 trips (= `trip_started` messages), with 0 rejected
messages. After stage 2: 23,282 status rows and 25,150 trips, again the exact totals.

## 11. Database: MySQL 8.4

**Context.** The data is relational (stations, their status history, trips between stations, cluster
assignments), and the dashboards need aggregations by time, station and user type.

**Decision.** MySQL 8.4 (official image), InnoDB, primary and foreign keys and indexes for the
dashboard queries.

| Table | Key | Design choice |
|---|---|---|
| `stations` | `station_id` | reference data from `stations.json` |
| `station_status` | `id`, unique `seq` | one row per change; a state is valid until the next row of the same station |
| `trips` | `trip_id` (= `ride_id`) | created at `trip_started` with `ended_at = NULL`, completed at `trip_ended` |
| `station_clusters` | `(station_id, trained_at)` | one set of rows per profile assignment: keeps the history of the profiles |
| `trip_profiles` | `trip_id` | profile of each completed trip, written once by the ML service |
| `k_choice` | `(trained_at, model, algorithm, k)` | measures of every k tested at each training, written once by the ML service |
| `rejected_messages` | `id`, unique payload hash | dead-letter table (decision 12) |
| `ingest_log` | `dataset` | stage 1 completion marker (decision 10) |
| `v_data_quality` | view | data-quality issues per station |

- **Trip lifecycle row.** "Bikes in use" is a single query (`ended_at IS NULL`), survives a processor
  restart and needs no extra table. Trips that start in stage 1 and end in stage 2 need no special
  case.
- **No foreign key from `trips` to `stations`.** Some trips start or end outside the 83 stations;
  they are kept and flagged `OUT_OF_AREA` instead of being rejected.
- **Timestamps** are stored as `DATETIME` in local time (UTC−04:00), as received. There is no
  daylight-saving change between 13 and 22 March 2024.

**Alternatives.** PostgreSQL (equally suitable; MySQL was the course reference and is the
specification's example); a time-series database (good for status series, poor for
trips and joins); MongoDB (no joins or foreign keys for a clearly relational model).

## 12. Data quality: keep and flag, never delete

**Context.** The specification lists real imperfections: trips without an end station, trips outside
the area, very short or very long trips, update gaps and rebalancing.

**Decision.** Nothing is deleted. Messages that fit their table but have a suspicious value are
stored with a `quality_flag`; the dashboards filter with `quality_flag = 'OK'` by default and can show
everything. Messages that cannot be stored (invalid JSON, missing field, unknown station, topic
mismatch, oversized payload) go to `rejected_messages` with the raw bytes and the reason, for audit
and replay.

- Trip flags, first match wins: `MISSING_END`, `MISSING_START`, `INVALID_DURATION`, `OUT_OF_AREA`,
  `OUTLIER_SHORT` (< 60 s, Citi Bike's own false-start rule), `OUTLIER_LONG` (> 3 h), `OK`. Trips
  still open 3 h after starting are closed as `NEVER_ENDED`, so they stop counting as bikes in use; a
  later `trip_ended` overwrites the flag.
- Status flags: `NEGATIVE_COUNT`, `EBIKES_GT_BIKES`, `OVER_CAPACITY`, `OK`.
- Gaps between status updates: a state stays valid until the next update (forward fill), which is
  how the time spent empty or full is computed.
- Rebalancing (bike counts changing without a trip) is not turned into trips.

**Evidence.** Stage 1: 18,061 `OK` trips, 354 `OUTLIER_SHORT`, 64 `MISSING_END`, 51 `OUTLIER_LONG`,
41 `OUT_OF_AREA`, 7 `MISSING_START`, 1 `INVALID_DURATION`. These match the exploratory analysis of
the dataset (`scripts/eda_offline.py`).

## 13. Event time drives the logic

**Decision.** Everything that depends on time uses the message timestamp (`ts`), not the processor's
clock: the 6-hour profile update, trip closing (`NEVER_ENDED`), time empty or full, and the live
KPIs. The wall clock is used only to send `live_summary` every 2 s.

**Consequences.** Results do not depend on the replay speed: three days replayed in 72 s produce the
same rows, flags and profile updates as a real-time replay.

## 14. Dashboard data paths: push for live, query for history

**Decision.** The live dashboard (stage 2) receives its data over MQTT: the retained per-station
topics and `live_summary`, every 2 s. Trends and alerts that need history (trips, energy and
duration per hour over the last 24 h of event time, high-demand and idle stations) are queried from
MySQL every 10 s. The historical dashboard (stage 1) runs SQL queries when it opens, every 60 s and
when the operator applies new filters.

**Consequences.** The live view updates within 2 s without polling the database for station state.
Because the historical view always reads the database, data arriving in stage 2 appears in the
stage 1 dashboard automatically, as the professor required. Its period, granularity and quality
filter are set by the operator.

**Dashboard content, mapped to the specification.**

| Requirement | Where |
|---|---|
| Hourly, daily and weekly trends in trips | Trip Volume, granularity filter: hourly timeline, daily, day of week and hour of day (the last two as an average per day, since the data covers 1 or 2 of each weekday) |
| Energy per hour, day and week | Energy Consumption, same granularity filter |
| Average and total duration for selected periods | Trip Duration: totals and averages by user type for the chosen dates |
| Trips by time of day | Time of Day, with the specification's four windows, by user type |
| Estimated cost over time | Revenue, same granularity filter, by user type |
| Patterns per station and user type; frequently empty or full | Station Utilisation table: departures, arrivals, net flow, casual and e-bike share, occupancy, share of time empty (highlighted from 20 %) and full (from 10 %) |
| Live active trips and station occupancy | Live Metrics, and occupancy tiles for all 83 stations |
| Aggregated metrics over time | Trips, energy and average duration per hour, last 24 h of event time |
| Cluster assignments and their evolution | Map coloured by profile, profile table, stations per profile and silhouette per training, stations that changed profile |
| Patterns and anomalies for operators | Alerts (empty or full for more than 1 h, high demand in the last 3 h, no departure in 24 h) and the anomalous stations |

## 15. ML service: profiles trained once, assigned every 6 h

**Context.** The specification asks for station profiles by clustering, their evolution in stage 2
and patterns for the operators.

**Decision.** A separate container (Flask over HTTPS) ([ml/README.md](ml/README.md)):

<<<<<<< HEAD
| Module | Notebook | Role |
|---|---|---|
| `data.py` | 01 | trips table (distance, speed, energy, flags) and status intervals of a time window, from MySQL |
| `station_profiles.py` | 02 | station features; K-Means for usage, operation and weekday rhythm |
| `trip_profiles.py` | 03 | trip features; K-Means |
| `choose_k.py` | ours | k of each model, chosen from the data (inertia, silhouette, bootstrap stability, size) |
| `names.py` | ours | names of the profiles, from the features where they differ most |
| `models.py` | 02, 03 | the models saved with joblib in a named volume |
| `service.py` | 04 | training, assignment, drift check, writes to MySQL |
| `anomalies.py` | ours | Isolation Forest on the station features |

- **Training, once** (`POST /train`), after stage 1 is loaded: the 7 days of stage 1 (log1p on
  skewed features, missing values replaced by the median, `StandardScaler`, K-Means with a fixed
  seed). The number of profiles k of each model is chosen from the data: k = 2 to `ML_K_MAX` is
  valid when its smallest profile has at least 5 % of the points and its bootstrap stability
  (adjusted Rand index) is at least 0.5; clearly separated profiles (silhouette of 0.5 or more) take
  the best silhouette, otherwise the valid k closest to the elbow of the inertia curve wins
  ([ml/README.md](ml/README.md#choice-of-k)). Each profile is named from the features where it
  differs most from all the data (for example, the usage profile with the highest weekday-morning
  balance of arrivals over departures is "Morning destination"), so a name never depends on the
  number K-Means gives a cluster. The measures of every k are saved with the models and in `k_choice`.
=======
| Module | Role |
|---|---|
| `data.py` | trips table (distance, speed, energy, flags) and status intervals of a time window, from MySQL |
| `station_profiles.py` | station features; K-Means for usage (k = 4), operation (k = 3) and weekday rhythm (k = 3) |
| `trip_profiles.py` | trip features; K-Means (k = 6) |
| `models.py` | the models saved with joblib in a named volume |
| `service.py` | training, assignment, drift check, writes to MySQL |
| `anomalies.py` | Isolation Forest on the station features |

- **Training, once** (`POST /train`), after stage 1 is loaded: the 7 days of stage 1 (log1p on
  skewed features, missing values replaced by the median,
  `StandardScaler`, K-Means with a fixed seed). Clusters are named by rules on their profile (for
  example, the usage cluster with the highest weekday-morning balance of arrivals over departures is
  "Commuter destination"),
  so a name never depends on the number K-Means gives a cluster. Silhouette and bootstrap stability
  (adjusted Rand index over 100 resamples) are saved with the models.
>>>>>>> master
- **Assignment, every 6 h of event time** (`POST /assign`, `PROFILE_UPDATE_HOURS`): the station
  features over the last 7 days of event time, the same length as the training data, go through the
  saved models with `predict`. The models are never refitted on new data, so a profile keeps its
  meaning and its evolution can be followed. Each assignment adds a set of rows to `station_clusters`
  (usage profile id and name, operation and rhythm profiles, features and anomaly score in the JSON
  column), and every trip completed since the previous assignment gets its profile in
  `trip_profiles`.
- **Drift check**: the share of each trip profile in the last 24 h is compared with the
  range of daily shares seen in stage 1 for the same day type (weekday or weekend).
- **Anomalous stations (Isolation Forest)**, kept from our first version, on the standardised usage
  and operation features with an expected share of 5 % (about 4 of 83 stations). It answers a
  different question from the profiles: which stations behave unlike any other.
- Usage profile ids follow turnover (0 = least used), so the dashboard queries did not change. The
  dashboard shows up to 20 usage profiles.

**Alternatives.** Our first version re-ran K-Means every 6 h and chose k by silhouette; the profiles
<<<<<<< HEAD
could change meaning between trainings, which made their evolution hard to read. Loading the joblib
files written by the notebooks would require running them before every deployment and ties the
files to the notebook's scikit-learn version; the service trains the same models from the database
instead, and the tests check that the results match the notebooks. Our second version fixed k by
hand (usage 4, operation 3, rhythm 3, trips 6) after comparing a few values on stage 1: data with
more or fewer profiles would never have been detected, so k is now chosen by a rule on the same
measures.

**Evidence.** 22 unit tests (`ml/tests/`, on the dataset files and on synthetic data): 18,579 trips
and 16,559 status intervals; on stage 1 the rule chooses k = 4 for usage (37, 17, 15 and 14 stations,
silhouette 0.204, stability 0.60), 4 for operation (29, 25, 15 and 14; 0.194, 0.39), 2 for rhythm
(56 and 27; 0.209, 0.84) and 4 for trips (18,132 profiled trips; 0.269, 0.95). On synthetic data it
finds 3, 6 and 10 well separated groups, does not make a profile of a group of 4 points, and uses
the elbow when the groups overlap. The tests also check that the saved models give the same labels
after loading, and that a 7-day window ending in stage 2 still has every usage profile, with at
least 5 stations each.

The choice on stage 1 (`ml/tools/k_choice.py`, table in [ml/README.md](ml/README.md#choice-of-k)):
the best silhouette of every model is under 0.5 (at most 0.336, trips at k = 2), so the elbow decides.
For usage, the elbow at k = 5 has a profile of 4 stations, so k = 4. For operation, no k reaches a
stability of 0.5 (0.39 to 0.48), so only the size counts: k = 4. For rhythm, only k = 2 is valid
(k = 3 has a stability of 0.49).
=======
could change meaning between trainings, which made their evolution hard to read. Shipping model files
trained elsewhere would require building them before every deployment and ties them to one
scikit-learn version; the service trains its models from the database instead.

**Evidence.** 11 unit tests (`ml/tests/`, on the dataset files) check the results on
stage 1: 18,579 trips and 16,559 status intervals; usage profiles of 37, 17, 15 and 14
stations (silhouette 0.204, stability 0.60), operation 42, 24 and 17 (0.219, 0.42), rhythm 47, 18
and 18 (0.138, 0.49); 18,132 profiled trips in six profiles (silhouette 0.23). They also check that
the saved models give the same labels after loading, and that a 7-day window ending in stage 2
still has all four usage profiles with at least 5 stations each.

Other values of k on stage 1 (`ml/tools/k_choice.py`, table in [ml/README.md](ml/README.md#choice-of-k)):
for usage, k = 3 has the best silhouette (0.27) but puts 16 of the 17 Commuter destinations in the
Busy residential cluster; k = 5 and 6 keep those two profiles and only split Leisure and Low-use
into small groups of 4 to 8 stations, with a stability close to k = 4 (0.66 and 0.64 against 0.60).
For operation, the stability stays between 0.39 and 0.44 for k = 2 to 5. We keep k = 4 for usage and k = 3 for operation.
>>>>>>> master

With the earlier fixed k (usage 4, operation 3, rhythm 3, trips 6), on the platform (fresh
database, stage 2 replayed at `--speed 1200`; to be measured again with the choice of k from the
data): the training takes about 11 s
(models and first assignment, which profiles the 18,579 stage 1 trips) and each assignment 1 to 2 s.
11 assignments ran, one every 6 h of event time. The usage profiles stayed between 35 and 38 stations
(Busy residential), 17 and 20 (Commuter destination), 13 and 17 (Leisure) and 10 and 13 (Low-use);
0 to 6 stations changed usage profile per assignment. Liberty Light Rail, Grant Ave & MLK Dr and
Bergen Ave & Stegman St were flagged as anomalous in every assignment. On the last day, the drift
check found more short e-bike hops than on any stage 1 weekday (27.5 % of the trips, against 18 % to
23 %). The dashboard needed no change.

## 16. Dashboard technology: Node-RED

**Decision.** Node-RED 4.0 (the technology suggested by the specification) with `node-red-dashboard`
for the charts, `node-red-contrib-web-worldmap` for the station map and
`node-red-contrib-stackhero-mysql` for MySQL. The editor requires a login (bcrypt hash from `.env`);
both editor and dashboard are served over HTTPS only.

The default `node-red-node-mysql` node was replaced because it cannot use TLS, and MySQL refuses
connections without it. The Stackhero node uses the `mysql2` driver with TLS, and the certificate is
verified against the group CA (`NODE_EXTRA_CA_CERTS`). Node versions are pinned in the Dockerfile.

## 17. Start-up order with health checks

**Decision.** Every service has a health check that tests the real protocol, and dependents wait for
`service_healthy`:

| Service | Health check |
|---|---|
| `mosquitto` | authenticated TLS subscription to `$SYS/broker/uptime` |
| `db` | `mysqladmin ping` over TCP (127.0.0.1) |
| `ml` | HTTPS `GET /health`, verified with the CA |
| `nodered` | the image's own HTTPS check |

The database check uses TCP on purpose. During initialisation MySQL runs a temporary server that
answers on the local socket only, so a socket-based check reported "healthy" too early and the
processor's first connection failed.

**Consequences.** The processor only starts when the broker, the database and ML are ready; Node-RED
only when the broker and the database are ready. Each client also retries on its own, so a later
restart of any service recovers without intervention.

## 18. Reproducibility and testing

**Decision.**

- `bash scripts/setup.sh` checks or installs the prerequisites (Linux, macOS; checks only on
  Windows), creates the Python virtual environment, the certificates and `.env`.
  `bash scripts/run.sh` starts the services, waits until stage 1 is loaded and prints the addresses.
- `python scripts/infra_tests.py security` checks TLS, authentication and the ACL;
  `python scripts/infra_tests.py listen --expect 19856` counts what Client 1 delivers.
- `processor/tests/`: 57 unit tests (calculations, validation, flags), including one that runs all
  73,580 dataset messages through validation.
- `ml/tests/`: 11 tests of the ML service on the dataset files (decision 15).

**Evidence.** From a fresh clone on Windows 11 with Docker Desktop, `setup.sh` and `run.sh` bring the
platform up in about 1 min 40 s (image builds included), with stage 1 loaded and the dashboard
showing data.

---

## Limitations and open points

- **MQTT port.** The specification names 1883; the broker uses 8883, the standard port for MQTT over
  TLS (decision 2). Setting `MQTT_PORT=1883` in `.env` moves it back.
- **Flask development server** in the ML service. Enough for this load; a production deployment
  would use a WSGI server such as gunicorn.
- **Single instance of each service.** No broker or database replication; the volumes are the only
  persistence.
- **Certificates** are valid for 825 days and are not rotated automatically.
- **ML.** The silhouette scores are modest (0.19 to 0.27 for the chosen k on stage 1): station and
  trip behaviour is a continuum rather than well-separated groups. The operation profiles are the
  roughest: no k reaches a bootstrap adjusted Rand index of 0.5 (0.39 for the chosen k), against
  0.60 for usage, 0.84 for rhythm and 0.95 for trips. The models are trained on a single
  week of March, so seasonal patterns are not covered.
