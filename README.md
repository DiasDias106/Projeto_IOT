# Bike-Sharing Infrastructure Management

IoT platform that monitors and analyses the Citi Bike network in Jersey City and Hoboken.

## Team (Internet of Things 2026/27, FCUL, group 15.)

| Name | Student number |
|---|---|
| Francisco Dias | fc68462 |
| Luís Lima | fc62214 |
| Tiago Freitas | fc67976 |


## Architecture

Docker Compose services on one private network. Every connection uses TLS, with certificates signed by the group's own CA.

| Service | Technology | Role | Host port |
|---|---|---|---|
| `client1` | Python, paho-mqtt (runs on the host) | Replays `stage2_online.jsonl` (waits `Δts / speed`, QoS 1, reconnects) | none |
| `mosquitto` | Eclipse Mosquitto | MQTT broker, user and password, ACL per client | 1883 (TLS) |
| `processor` | Python, paho-mqtt, mysql-connector | Loads stage 1, validates, computes distance, kWh and cost, stores, notifies | none |
| `db` | MySQL 8.4 | Storage. Only the processor writes data | none |
| `ml` | Flask, scikit-learn, joblib | Station and trip profiles from the course notebooks (K-Means), anomalous stations ([ml/README.md](ml/README.md)) | none |
| `nodered` | Node-RED + dashboard | Operator dashboard, editor login | 1880 (HTTPS) |

Full design: [design-plan.md](design-plan.md). Processor details: [processor/PLAN.md](processor/PLAN.md). Architecture decisions (for the report): [docs/architecture-decisions.md](docs/architecture-decisions.md).

## Install

Linux (Fedora, Debian/Ubuntu, Arch), macOS or Git Bash on Windows:

```bash
git clone https://github.com/DiasDias106/Projeto_IOT.git
cd Projeto_IOT
bash scripts/setup.sh
```

`setup.sh` installs git, openssl, Python and Docker with Compose when they are missing. It then creates `certs/`, `.env` and `.venv`. It prints the Node-RED editor password once: save it. You can run it again safely, because it only adds what is missing. On Windows, install Docker Desktop and Python 3.12+ first.

Options: `--start` also starts the services (`scripts/run.sh`), and `--reset` deletes the database volume first (all data).

## Run

Order: start the services (the processor loads stage 1 by itself), open the dashboard (Client 2), then start Client 1.

```bash
bash scripts/run.sh             # start, wait until ready, print the URLs
bash scripts/run.sh restart     # restart, wait, print the URLs
bash scripts/run.sh status      # state of the services and the URLs
bash scripts/run.sh stop        # stop (data kept)
bash scripts/run.sh logs processor
```

On the first start the processor loads stage 1 (about 5 s) and asks the ML service to train the profiles (about 10 s). A restart does not load it again. During stage 2 the profiles are updated every 6 h of event time.

Replay stage 2 (Client 1) in another terminal:

```bash
. .venv/bin/activate                    # Windows: .venv\Scripts\activate
python client1/publisher.py --speed 600  # 600 = 10 h of data per minute (about 7 min); 0 = no waiting
```

After a `git pull`, run `bash scripts/run.sh restart`: Node-RED reads `flows.json` only at start. After a schema change (`db/init/`), recreate the database with `docker compose down -v`. This deletes the data.

## Dashboard

https://localhost:1880/ui. The editor is at https://localhost:1880 (user `admin`). The browser warns about the certificate because the group CA signs it: import `certs/ca.crt` into the browser, or accept the warning.

| Tab | Content | Source |
|---|---|---|
| Historical Analytics | trip volume (member / casual), energy, duration by user type, time of day (night 00-06, morning 06-12, afternoon 12-18, evening 18-24), revenue, and a sortable table of every station: departures, arrivals, net flow, casual and e-bike share, occupancy, share of time empty and full. Filters: dates, quality flag and granularity (hourly, daily, day of week or hour of day, the last two as an average per day) | MySQL, refreshed every 60 s and on Apply |
| Live Operations | bikes in use, bikes and e-bikes available, stations empty / full now, stage 2 energy and duration; trips, energy and duration per hour over the last 24 h of event time; alerts (empty or full for more than 1 h, high demand in the last 3 h, no departure in 24 h); occupancy tiles for all 83 stations | `internal/live_summary` and `internal/status/<id>` (every 2 s), MySQL every 10 s |
| Station Profiles | station map coloured by profile (black: last status flagged); profile table with automatic descriptions; anomalous stations (Isolation Forest); stations per profile and silhouette per training; stations that changed profile | `internal/status/<id>` + `station_clusters`, every 30 s |

## MQTT topics

| Topic | Publisher | Subscriber |
|---|---|---|
| `idc/fc15/status/<station_id>` | client1 | processor |
| `idc/fc15/trips/started` | client1 | processor |
| `idc/fc15/trips/ended` | client1 | processor |
| `idc/fc15/internal/live_summary` | processor, every 2 s | nodered |
| `idc/fc15/internal/status/<station_id>` | processor, retained | nodered |

## Database

Schema: [db/init/01_schema.sql](db/init/01_schema.sql). Users: [db/init/02_users.sh](db/init/02_users.sh). All users must use TLS. The `processor` user writes the data, `ml` reads everything and writes only the profiles (`station_clusters`, `trip_profiles`), and `nodered` only reads.

| Table / view | Content |
|---|---|
| `stations` | 83 reference stations |
| `station_status` | one row per status message (`seq` unique), with `quality_flag` |
| `trips` | created at `trip_started`, completed at `trip_ended`, with distance, kWh, cost and `quality_flag` |
| `station_clusters` | one set of rows per profile update, key `(station_id, trained_at)`: usage, operation and rhythm profile, features, anomaly score |
| `trip_profiles` | profile of each completed trip |
| `rejected_messages` | messages that cannot be stored, with the raw payload and the reason |
| `ingest_log` | dataset files loaded to the end |
| `v_data_quality` | issues per station: shows which sensors send bad data |

## Data quality

Invalid data is never deleted.

- **Flagged in place.** Trips, first match wins: `MISSING_END` > `MISSING_START` > `INVALID_DURATION` > `OUT_OF_AREA` > `OUTLIER_SHORT` (< 60 s) > `OUTLIER_LONG` (> 3 h) > `OK`. Trips still open after 3 h become `NEVER_ENDED`. Station status: `NEGATIVE_COUNT` > `EBIKES_GT_BIKES` > `OVER_CAPACITY` > `OK`.
- **Rejected** (cannot fit the table): `INVALID_JSON`, `MISSING_FIELD`, `INVALID_VALUE`, `UNKNOWN_STATION`, `TOPIC_MISMATCH` and others, stored in `rejected_messages`.

Dashboard queries use `WHERE quality_flag = 'OK'`.

## Node-RED connections

Credentials come from the container's environment. `settings.js` writes `flows_cred.json` at every start with only the references `${MQTT_USER}`, `${MQTT_PASSWORD}`, `${DB_USER}` and `${DB_PASSWORD}`. No password is stored in the flows, and nothing needs to be typed in the editor. Before you click *Deploy*, reload any editor tab that was open before a restart, or the old flows overwrite `flows.json`.

- **MQTT** (`mqtt in` node): server `mosquitto`, port `1883`, *Use TLS* with CA `/certs/ca.crt` and *Verify server certificate*. It can only subscribe to `idc/fc15/internal/#`.
- **MySQL** (`Stackhero-MySQL` node): host `db`, port `3306`, database `bikesharing`, *Encrypt connection*. The SQL goes in `msg.topic`, the parameters in `msg.payload`. `node-red-node-mysql` does not support TLS, so it cannot be used.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `port 1883` or `1880` already in use | another program uses it: `sudo ss -ltnp 'sport = :1883'` (a local mosquitto: `sudo systemctl disable --now mosquitto`) |
| ports in use, but `docker ps` shows nothing | two Docker engines (Docker Desktop and the system one): `docker context use default` |
| `Access denied for user ''` in Node-RED | Node-RED runs old flows: `bash scripts/run.sh restart`. `docker compose logs` also shows old lines: add `--since 5m` |
| dashboard empty | wait up to 60 s after start, or check `bash scripts/run.sh logs nodered` |
| `CERTIFICATE_VERIFY_FAILED` | certificates from an older version: `bash scripts/setup.sh --no-install` regenerates them |

## Tests and tools

```bash
. .venv/bin/activate
pip install -r processor/requirements.txt
(cd processor && python -m pytest tests)               # 57 unit tests
python scripts/eda_offline.py                          # stage 1 cleaning statistics for the report
python scripts/infra_tests.py security                 # broker TLS, authentication and ACL
python scripts/infra_tests.py listen --expect 19856    # with: python client1/publisher.py --speed 0
```

ML tests (11, compared with the course notebooks) and the notebooks themselves: [ml/README.md](ml/README.md).

## Report (LaTeX)

The report is in `latex/` (`main.tex`). If the compiled PDF has formatting problems (for example, tables or references in the wrong place), run the full build from `latex/`:

```bash
cd latex
pdflatex main.tex
bibtex main
pdflatex main.tex
pdflatex main.tex
```

The report has no references, so `bibtex` prints "I found no \citation commands": that is expected, and the two `pdflatex` runs after it still fix the layout.

## Repository layout

```
docker-compose.yml      the cloud services
.env.example            variables (setup.sh creates .env from it)
design-plan.md          solution design
docs/architecture-decisions.md   architecture decisions and their evidence (for the report)
scripts/                setup, run, certificates, .env, EDA, infrastructure tests, mock data
certs/                  TLS certificates (generated locally, never committed)
mosquitto/config/       mosquitto.conf, acl, entrypoint.sh
db/init/                SQL schema and users (run on the first start only)
processor/              processor (app/), plan (PLAN.md), unit tests (tests/)
ml/                     ML service (app/), course notebooks (notebooks/), tests (tests/)
nodered/data/           settings.js (HTTPS, login) and flows.json (dashboard)
client1/                stage 2 publisher (runs on the host)
dataset-IdC-2627/       stations.json, stage1_offline.jsonl, stage2_online.jsonl
```

## Dataset

Citi Bike open data, 13 to 22 March 2024, 83 stations (53 in Jersey City, 30 in Hoboken). Timestamps are local time (UTC−04:00).

| File | Period | Messages |
|---|---|---|
| `stage1_offline.jsonl` | 13–19 March | 53,724 (`seq` 1–53,724) |
| `stage2_online.jsonl` | 20–22 March | 19,856 (`seq` 53,725–73,580) |
