# IoT 2026/27 project, group 15

Francisco Dias (fc68462), Luís Lima (fc62214), Tiago Freitas (fc67976).

This file explains how to install, run and test the platform. How it works (dashboard pages, MQTT topics,
database, data quality): [HOW-IT-WORKS.md](HOW-IT-WORKS.md). Design decisions and their evidence:
[architecture-decisions.md](architecture-decisions.md).

## What you need

- **Linux or macOS:** nothing. `setup.sh` installs Git, OpenSSL, Python and Docker if they are missing
  (Fedora, Debian/Ubuntu, Arch, macOS with Homebrew).
- **Windows:** install [Docker Desktop](https://www.docker.com/products/docker-desktop/) (and start it),
  [Python 3.12+](https://www.python.org/downloads/) and [Git for Windows](https://git-scm.com/download/win).
  Run every command below in **Git Bash**.
- Ports **8883** (MQTT over TLS) and **1880** (dashboard) free on the host.

## 1. Install (once)

In the project folder:

```bash
bash scripts/setup.sh
```

It creates the TLS certificates (`certs/`), the settings file with random passwords (`.env`) and a Python
environment (`.venv`). At the end it prints the **Node-RED editor password once: save it.**
Running it again is safe: it only adds what is missing.

## 2. Start the services

```bash
bash scripts/run.sh
```

It starts the five Docker services and waits until they are ready. The first time it builds the images and
loads stage 1, which takes about 2 minutes. Then it prints the addresses.

## 3. Open the dashboard

- Dashboard: https://localhost:1880/ui
- Node-RED editor: https://localhost:1880 (user `admin`, password from step 1)

The browser warns about the certificate, because the group's own CA signs it. Accept the warning, or import
`certs/ca.crt` into the browser.

## 4. Replay stage 2 (Client 1)

In a **second terminal**, in the project folder:

```bash
. .venv/bin/activate
```

On Windows (Git Bash) the activation is `. .venv/Scripts/activate`. Then:

```bash
python client1/publisher.py
```

At the default speed (600×, set in `.env`) the three days take about 7 minutes. The dashboard updates
while it runs. `--speed 0` sends without waiting.

## 5. Stop, restart, start over

| Command | What it does |
|---|---|
| `bash scripts/run.sh stop` | stops the services; the data is kept |
| `bash scripts/run.sh` | starts them again |
| `bash scripts/run.sh status` | shows the state of the services and the addresses |
| `bash scripts/run.sh logs processor` | follows the logs of one service (`mosquitto`, `db`, `ml`, `processor`, `nodered`) |
| `bash scripts/setup.sh --reset` | **deletes all the data** and starts from zero (stage 1 is loaded again) |

## Tests

All test commands run from the project folder, with the Python environment active (step 4).

### Before the first test (once)

```bash
pip install -r processor/requirements.txt
```

### Processor unit tests (services not needed)

57 tests: distance, energy and cost calculations, validation of every message type, quality flags, and
one test that runs all 73,580 dataset messages through the validation.

```bash
cd processor
python -m pytest tests
cd ..
```

Expected: `57 passed`.

### ML tests (Docker needed; services not needed)

<<<<<<< HEAD
22 tests: the tables and features of stage 1, the choice of k (on stage 1 and on synthetic data), the
profiles and their names, and that the saved models give the same results. They take about a minute and
run inside the `ml` image:
=======
11 tests: the tables, profiles and silhouette of stage 1 match the reference values, and the
saved models give the same results. They run inside the `ml` image:
>>>>>>> master

```bash
docker compose run --rm --no-deps -v "$PWD/ml/tests:/srv/tests:ro" -v "$PWD/dataset-IdC-2627:/dataset-IdC-2627:ro" ml sh -c "pip install -q --root-user-action=ignore pytest && python -m pytest -q -p no:cacheprovider tests"
```

Expected: `11 passed`.

### Broker security (services running)

10 checks: wrong password, anonymous client and plain MQTT without TLS are refused, a client without the
group CA does not trust the broker, and every user can only use its own topics (ACL).

```bash
python scripts/infra_tests.py security
```

Expected: `10/10 tests passed`.

### Message delivery of stage 2 (services running, two terminals)

A test subscriber counts every stage 2 message that reaches the broker, while Client 1 sends them as fast
as possible. This also stores stage 2 in the database, like a normal replay.

Terminal 1, start the counter first:

```bash
python scripts/infra_tests.py listen --expect 19856
```

Terminal 2, then send stage 2:

```bash
python client1/publisher.py --speed 0
```

Terminal 1 stops 20 s after the last message. Expected: `[PASS] expected 19856 unique seq`.

### Stage 1 data analysis (optional, services not needed)

Prints the cleaning statistics of stage 1 (flags, rejected messages, duration percentiles):

```bash
python scripts/eda_offline.py
```

## Settings

Every setting is in `.env`: ports, users and passwords, topic prefix, intervals, data thresholds, tariff
and energy assumptions, time zone. `.env.example` explains each one; the code has no other values.
After changing a value, run `bash scripts/run.sh` again. The database users and passwords are created
only with the database: after changing them, run `bash scripts/setup.sh --reset`.

## Troubleshooting

| Problem | Solution |
|---|---|
| port 8883 or 1880 already in use | another program uses it. Find it with `sudo ss -ltnp 'sport = :8883'`, or change `MQTT_PORT` / `NODERED_PORT` in `.env` |
| ports in use, but `docker ps` shows nothing | two Docker engines (Docker Desktop and the system one): `docker context use default` |
| `.env lacks: ...` when starting | `.env` is older than the code: `bash scripts/setup.sh --no-install` adds the new settings |
| `Access denied for user ''` in Node-RED | Node-RED runs old flows: `bash scripts/run.sh restart` |
| dashboard empty | wait up to 60 s after the start, or check `bash scripts/run.sh logs nodered` |
| `CERTIFICATE_VERIFY_FAILED` | certificates from an older version: `bash scripts/setup.sh --no-install` makes new ones |
| changes in `db/init/` have no effect | the schema is created only with the database: `bash scripts/setup.sh --reset` |

## Project folders

```
docker-compose.yml          the five services
.env.example                every setting, explained (setup.sh copies it to .env)
README.md                   this file: install, run, test
HOW-IT-WORKS.md             dashboard, topics, database, data quality, dataset
architecture-decisions.md   design decisions and their evidence
design-plan.md              original design
scripts/                    setup.sh, run.sh, infrastructure tests, certificates, EDA
certs/                      TLS certificates (made by setup.sh, never in git)
mosquitto/config/           broker configuration, ACL, start script
db/init/                    SQL schema and database users
processor/                  Processor (app/), unit tests (tests/), PLAN.md
ml/                         ML service (app/), tests, tools, README.md
nodered/data/               Node-RED settings and flows (the dashboard)
client1/                    Client 1, the stage 2 publisher (runs on the host)
dataset-IdC-2627/           stations and the two stages of the dataset
latex/                      the report (main.tex)
```

## Report

The report is `latex/main.tex`. To build the PDF, from `latex/`:

```bash
pdflatex main.tex
bibtex main
pdflatex main.tex
pdflatex main.tex
```

Or `latexmk -pdf main.tex`. Packages and editor setup: [latex/AGENTS.md](latex/AGENTS.md).
