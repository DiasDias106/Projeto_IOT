# FOURTH SERVICE - Machine Learning

Station and trip profiles from the course notebooks (`notebooks/`, 01 to 04), served over HTTPS inside
the Docker network.

## How it works

```mermaid
flowchart TB
    PROC["Processor (scheduler.py)"] -- "POST /train<br/>once, after stage 1" --> TRAIN
    PROC -- "POST /assign<br/>every 6 h of event time" --> ASSIGN

    subgraph api["main.py: Flask over HTTPS, one job at a time (a second one gets 409)"]
        TRAIN["train()"]
        ASSIGN["assign()"]
    end

    subgraph training["Training (service.py)"]
        T1["data.py: stage 1 trips and status<br/>from MySQL (7 days)"] --> T2["station features (station_profiles.py)<br/>trip features (trip_profiles.py)"]
        T2 --> T3["K-Means fits: usage k=4, operation k=3,<br/>rhythm k=3, trips k=6; clusters named by rules"]
    end

    subgraph assignment["Assignment (service.py)"]
        A1["data.py: the last 7 days of event time"] --> A2["station features"]
        A2 --> A3["profile of each station<br/>with the saved models (no refit)"]
        A2 --> A4["anomalies.py: Isolation Forest (5 %)"]
        A5["new completed trips"] --> A6["trip profile of each trip"]
    end

    TRAIN --> T1
    T3 --> SAVE[("models.py: joblib files<br/>ml_models volume")]
    T3 -- "then the first assignment" --> ASSIGN
    ASSIGN --> A1
    ASSIGN --> A5
    SAVE -. "load" .-> A3
    SAVE -. "load" .-> A6
    A3 --> SC[("station_clusters<br/>one set of rows per assignment")]
    A4 --> SC
    A6 --> TP[("trip_profiles")]
    SC --> NR["Node-RED reads them from MySQL<br/>(Station Profiles page)"]
```

1. **Training, once.** When stage 1 has been loaded, the processor calls `POST /train`. The service reads
   the 7 days of stage 1 from MySQL, fits the notebook models with the notebook parameters, and saves them
   with joblib in `/srv/models` (volume `ml_models`). Then it makes the first assignment.
2. **Assignment, every 6 h of event time** (`PROFILE_UPDATE_HOURS`). The processor calls `POST /assign`.
   The service computes the station features over the last 7 days of event time (the same length as the
   training data), assigns every station to the saved profiles, flags anomalous stations, and gives a
   profile to every trip completed since the last call. The models are not refitted, so a profile keeps
   its meaning and its evolution can be compared.

Each assignment adds one set of rows to `station_clusters`. Trip profiles go to `trip_profiles`.

## Profiles

| Model | Features | k | Profiles (id = position) |
|---|---|---|---|
| Station usage | turnover, net flow, morning and evening peak balance, weekend share, median duration and distance, e-bike, casual and round-trip shares | 4 | 0 Low-use, 1 Leisure, 2 Busy residential, 3 Commuter destination |
| Station operation | occupancy, share of time empty and full, disabled bikes, e-bike energy per day | 3 | 0 Often empty, 1 Balanced, 2 Often full |
| Station rhythm | share of weekday departures and arrivals in each hour (48 values) | 3 | 0 Morning origin, 1 Morning destination, 2 All-day mix |
| Trip | log duration, log distance, speed; e-bike, member, round trip, weekend | 6 | 0 Short classic hop, 1 Classic ride, 2 Short e-bike hop, 3 E-bike ride, 4 Long, slow ride, 5 Loop / round trip |

Profiles are named by rules on the clusters (notebooks 02 and 03), not by the cluster numbers K-Means
returns. Usage ids follow turnover (0 = least used), as the dashboard expects. Trips under 1 min, over
3 h or without a distance get no profile.

Our additions to the notebooks: anomalous stations (Isolation Forest, 5 %, on the standardised usage and
operation features), and a drift check that compares the share of each trip profile in the last 24 h
with the range of daily shares seen in stage 1 for the same day type (weekday or weekend).

## Code

| File | Notebook | Content |
|---|---|---|
| `app/data.py` | 01 | trips table (distance, speed, energy, flags) and status intervals of a time window, from MySQL |
| `app/station_profiles.py` | 02 | station features, the three station models, names, bootstrap stability |
| `app/trip_profiles.py` | 03 | trip features, the trip model, names, normal range of daily shares |
| `app/models.py` | 02, 03 | saves and loads the models (joblib) |
| `app/service.py` | 04 | training, assignment, drift check, writes to MySQL |
| `app/anomalies.py` | | Isolation Forest |
| `app/main.py` | | Flask API over HTTPS |
| `tools/k_choice.py` | 02 | other values of k on stage 1 (not part of the service, see below) |

## API

| Endpoint | Result |
|---|---|
| `GET /health` | `{"status": "ok"}` |
| `POST /train` | fits on stage 1, saves the models, first assignment |
| `POST /assign` | assigns the stations and the new trips; optional `?at=<ISO time>` (default: the next full hour after the newest data) |
| `GET /clusters` | profiles of every station in the newest assignment |
| `GET /models` | saved models: training window, k, profiles, silhouette, stability |

One training or assignment runs at a time; a second request gets 409. From the host:

```bash
docker compose exec ml python -c "import json,os,ssl,urllib.request; print(json.dumps(json.load(urllib.request.urlopen('https://ml:' + os.environ['ML_PORT'] + '/models', context=ssl.create_default_context(cafile='/certs/ca.crt'))), indent=1))"
```

## Choice of k

As the course suggests, we tried other values of k on the stage 1 data and compared the resulting
profiles (`ml/tools/k_choice.py`, same features, scaling and seed as notebook 02):

| Model | k | Silhouette | Stability (ARI) | Cluster sizes |
|---|---|---|---|---|
| usage | 3 | 0.270 | 0.58 | 51, 16, 16 |
| usage | **4** | 0.204 | 0.60 | 37, 17, 15, 14 |
| usage | 5 | 0.212 | 0.66 | 33, 19, 19, 8, 4 |
| usage | 6 | 0.218 | 0.64 | 34, 16, 15, 8, 5, 5 |
| operation | 2 | 0.223 | 0.43 | 42, 41 |
| operation | **3** | 0.219 | 0.42 | 42, 24, 17 |
| operation | 4 | 0.194 | 0.39 | 29, 25, 15, 14 |
| operation | 5 | 0.214 | 0.44 | 27, 26, 18, 9, 3 |

- Usage, k = 3: the best silhouette, but 16 of the 17 Commuter destinations fall in the same cluster
  as the Busy residential stations, so the profile that matters most for rebalancing is lost.
- Usage, k = 5 or 6: Busy residential and Commuter destination barely change (33 of 37 and 17 of 17
  stay together at k = 5). Only Leisure and Low-use are reorganised, and the new small groups (4 to
  8 stations) hold the least used stations and a few atypical ones, such as Liberty Light Rail and
  Grant Ave & MLK Dr, which the Isolation Forest already flags. The stability rises only a little.
  We keep k = 4.
- Operation: the stability stays between 0.39 and 0.44 for any k from 2 to 5, and k = 3 is the
  smallest k that isolates both the often-empty and the often-full stations. We keep k = 3.

```bash
docker compose run --rm --no-deps -v "$PWD/ml/tools:/srv/tools:ro" -v "$PWD/dataset-IdC-2627:/dataset-IdC-2627:ro" \
  ml python tools/k_choice.py
```

## Tests

11 tests on the dataset files, no database needed. They check that the service reproduces the notebook
results (tables, features, profile sizes, silhouette, trip profiles), that the saved models give the same
labels, and that a 7-day window in stage 2 still has every usage profile. Run them in the `ml` image
(no local Python needed):

```bash
docker compose run --rm --no-deps -v "$PWD/ml/tests:/srv/tests:ro" -v "$PWD/dataset-IdC-2627:/dataset-IdC-2627:ro" \
  ml sh -c "pip install -q --root-user-action=ignore pytest && python -m pytest -q -p no:cacheprovider tests"
```

Or locally with Python 3.12 or 3.13: `pip install -r ml/requirements.txt pytest`, then
`cd ml && python -m pytest tests`.

## Notebooks

The four course notebooks, executed on the dataset. The only change is in notebook 01, which reads the
raw files from `dataset-IdC-2627/` instead of `data/raw/`. Their outputs (`data/processed/`, `models/`)
are not committed; the service builds its own models. To run them (Python 3.12 or 3.13):

```bash
pip install -r ml/requirements.txt jupyter matplotlib scipy
cd ml/notebooks && jupyter notebook       # run 01 to 04 in order
```
