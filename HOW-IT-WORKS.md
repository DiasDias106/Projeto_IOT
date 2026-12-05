# How the platform works

Installation, running and tests: [README.md](README.md). Why each choice was made, with evidence:
[architecture-decisions.md](architecture-decisions.md). Processor details: [processor/PLAN.md](processor/PLAN.md).
ML details: [ml/README.md](ml/README.md).

The values below are the defaults of `.env.example`; every one of them can be changed in `.env`.

## Services

Docker Compose services on one private network. Every connection uses TLS, with certificates signed by the
group's own CA.

| Service | Technology | Role | Host port |
|---|---|---|---|
| `client1` | Python, paho-mqtt (runs on the host) | Replays `stage2_online.jsonl` (waits `Δts / speed`, QoS 1, reconnects) | none |
| `mosquitto` | Eclipse Mosquitto | MQTT broker, user and password, ACL per client | `MQTT_PORT` (8883, TLS) |
| `processor` | Python, paho-mqtt, mysql-connector | Loads stage 1, validates, computes distance, kWh and cost, stores, notifies | none |
| `db` | MySQL 8.4 | Storage. Only the processor writes data | none |
| `ml` | Flask, scikit-learn, joblib | Station and trip profiles (K-Means), anomalous stations (Isolation Forest) | none |
| `nodered` | Node-RED + dashboard | Operator dashboard, editor login | `NODERED_PORT` (1880, HTTPS) |

On the first start the processor loads stage 1 (about 5 s) and asks the ML service to train the profiles
(about 10 s). A restart does not load it again. During stage 2 the profiles are updated every
`PROFILE_UPDATE_HOURS` (6) hours of event time.

After a `git pull`, run `bash scripts/run.sh restart`: Node-RED reads `flows.json` only at start.

## Dashboard

| Page | Content | Source |
|---|---|---|
| Historical Analytics | trip volume (member / casual), energy, duration by user type, time of day (night 00-06, morning 06-12, afternoon 12-18, evening 18-24), revenue, and a sortable table of every station: departures, arrivals, net flow, casual and e-bike share, occupancy, share of time empty and full. Filters: dates, quality flag and granularity (hourly, daily, day of week or hour of day, the last two as an average per day) | MySQL, refreshed every 60 s and on Apply |
| Live Operations | bikes in use, bikes and e-bikes available, stations empty / full now, stage 2 energy and duration; trips, energy and duration per hour over the last 24 h of event time; alerts (empty or full for more than 1 h, high demand in the last 3 h, no departure in 24 h); occupancy tiles for all 83 stations | `internal/live_summary` (every `SUMMARY_INTERVAL_S`, 2 s) and `internal/status/<id>`, MySQL every 10 s |
| Station Profiles | station map coloured by usage profile (black: last status flagged); usage, operation and weekday rhythm profiles, with the names given by the ML service; anomalous stations (Isolation Forest); stations per usage profile and silhouette per training; stations that changed profile | `internal/status/<id>` + `station_clusters`, every 30 s |
| System Health | state of the broker, the database, the live feed, the event stream and the ML profiles; stored data per stage; data quality flags; stations with data issues; least recently reporting stations; rejected messages | the processor's topics and MySQL |

The colour of a card shows where its data comes from, the same on every page (legend on the status bar). The
Colours switch next to Active alarms turns them off and on; the browser remembers the choice.

| Colour | Data | Cards |
|---|---|---|
| default (blue-grey) | read from the dataset, as given | trips, duration, time of day, occupancy, stations |
| sand | calculated with the energy and tariff assumptions | energy, cost, revenue |
| green | result of the platform's rules | alarms, data quality flags, stations with data issues, rejected messages |
| purple | machine learning | station profiles and map, profile evolution, the anomaly and profile of a station in the occupancy tiles, the ML row in System Health |

## MQTT topics

All topics start with `TOPIC_PREFIX` (`idc/fc15`).

| Topic | Publisher | Subscriber |
|---|---|---|
| `idc/fc15/status/<station_id>` | client1 | processor |
| `idc/fc15/trips/started` | client1 | processor |
| `idc/fc15/trips/ended` | client1 | processor |
| `idc/fc15/internal/live_summary` | processor, every `SUMMARY_INTERVAL_S` | nodered |
| `idc/fc15/internal/status/<station_id>` | processor, retained | nodered |

The ACL ([mosquitto/config/acl](mosquitto/config/acl)) gives each user only these topics. The broker's start
script fills in the user names and the prefix from `.env`.

## Database

Schema: [db/init/01_schema.sql](db/init/01_schema.sql). Users: [db/init/02_users.sh](db/init/02_users.sh). All
users must use TLS. The `processor` user writes the data, `ml` reads everything and writes only the profiles
(`station_clusters`, `trip_profiles`) and the choice of k (`k_choice`), and `nodered` only reads.

| Table / view | Content |
|---|---|
| `stations` | 83 reference stations |
| `station_status` | one row per status message (`seq` unique), with `quality_flag` |
| `trips` | created at `trip_started`, completed at `trip_ended`, with distance, kWh, cost and `quality_flag` |
| `station_clusters` | one set of rows per profile update, key `(station_id, trained_at)`: usage, operation and rhythm profile, features, anomaly score |
| `trip_profiles` | profile of each completed trip |
| `k_choice` | measures of every k tested for each ML model at each training, and the k chosen |
| `rejected_messages` | messages that cannot be stored, with the raw payload and the reason |
| `ingest_log` | dataset files loaded to the end |
| `v_data_quality` | issues per station: shows which sensors send bad data |

The schema is created only with the database. After a change in `db/init/`, recreate it with
`bash scripts/setup.sh --reset` (this deletes the data).

## Data quality

Invalid data is never deleted.

- **Flagged in place.** Trips, first match wins: `MISSING_END` > `MISSING_START` > `INVALID_DURATION` >
  `OUT_OF_AREA` > `OUTLIER_SHORT` (< `OUTLIER_SHORT_S`, 60 s) > `OUTLIER_LONG` (> `OUTLIER_LONG_S`, 3 h) > `OK`.
  Trips still open after `OUTLIER_LONG_S` become `NEVER_ENDED`. Station status: `NEGATIVE_COUNT` >
  `EBIKES_GT_BIKES` > `OVER_CAPACITY` > `OK`.
- **Rejected** (cannot fit the table): `OVERSIZE` (> `MAX_PAYLOAD_BYTES`), `INVALID_JSON`, `MISSING_FIELD`,
  `INVALID_VALUE`, `UNKNOWN_STATION`, `TOPIC_MISMATCH` and others, stored in `rejected_messages`.

Dashboard queries use `WHERE quality_flag = 'OK'`.

## Energy and cost

Set in `.env` and used by the processor (per trip) and the ML service (station features):

- Energy: `EBIKE_WH_PER_KM` (15 Wh) per km of straight-line distance, electric bikes only.
- Cost, minutes rounded up. Members: `MEMBER_INCLUDED_MIN` (45) included, then `MEMBER_EXTRA_PER_MIN_USD`
  (0.20). Casual users: `CASUAL_UNLOCK_USD` (4.50) with `CASUAL_INCLUDED_MIN` (30) included, then
  `CASUAL_EXTRA_PER_MIN_USD` (0.30). Electric bikes add `EBIKE_SURCHARGE_MEMBER_PER_MIN_USD` (0.25) or
  `EBIKE_SURCHARGE_CASUAL_PER_MIN_USD` (0.35) on every minute.

## Node-RED connections

Node-RED takes its connections from the container's environment (that is, from `.env`). In `flows.json` the
broker is `${MQTT_HOST}:${MQTT_PORT}`, the database `${DB_HOST}:${DB_PORT}/${DB_NAME}` and the topics
`${TOPIC_LIVE_SUMMARY}` and `${TOPIC_INTERNAL_STATUS}` (built from `TOPIC_PREFIX` in `docker-compose.yml`).
`settings.js` writes `flows_cred.json` at every start with only the references `${MQTT_USER}`,
`${MQTT_PASSWORD}`, `${DB_USER}` and `${DB_PASSWORD}`. No password is stored in the flows, and nothing needs
to be typed in the editor. Before you click *Deploy*, reload any editor tab that was open before a restart,
or the old flows overwrite `flows.json`.

- **MQTT** (`mqtt in` node): *Use TLS* with CA `/certs/ca.crt` and *Verify server certificate*. It can only
  subscribe to `<TOPIC_PREFIX>/internal/#`.
- **MySQL** (`Stackhero-MySQL` node): *Encrypt connection*. The SQL goes in `msg.topic`, the parameters in
  `msg.payload`. `node-red-node-mysql` does not support TLS, so it cannot be used.

## Dataset

Citi Bike open data, 13 to 22 March 2024, 83 stations (53 in Jersey City, 30 in Hoboken). Timestamps are
local time (UTC−04:00, `DATA_TZ`).

| File | Period | Messages |
|---|---|---|
| `stage1_offline.jsonl` | 13–19 March | 53,724 (`seq` 1–53,724) |
| `stage2_online.jsonl` | 20–22 March | 19,856 (`seq` 53,725–73,580) |
