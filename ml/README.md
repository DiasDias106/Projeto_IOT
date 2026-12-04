# FOURTH SERVICE - Machine Learning

Station and trip profiles (K-Means) and anomalous stations (Isolation Forest), served over HTTPS inside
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
        T2 --> T3["K-Means for each model, k = 2 to ML_K_MAX:<br/>k chosen from the data (choose_k.py),<br/>profiles named from their features (names.py)"]
    end

    subgraph assignment["Assignment (service.py)"]
        A1["data.py: the last 7 days of event time"] --> A2["station features"]
        A2 --> A3["profile of each station<br/>with the saved models (no refit)"]
        A2 --> A4["anomalies.py: Isolation Forest (5 %)"]
        A5["new completed trips"] --> A6["trip profile of each trip"]
    end

    TRAIN --> T1
    T3 --> SAVE[("models.py: joblib files<br/>ml_models volume")]
    T3 --> KC[("k_choice<br/>measures of every k tested")]
    T3 -- "then the first assignment" --> ASSIGN
    ASSIGN --> A1
    ASSIGN --> A5
    SAVE -. "load" .-> A3
    SAVE -. "load" .-> A6
    A3 --> SC[("station_clusters<br/>one set of rows per assignment")]
    A4 --> SC
    A6 --> TP[("trip_profiles")]
    SC --> NR["Node-RED reads them from MySQL<br/>(Station Profiles page)"]
    KC -.-> NR
```

1. **Training, once.** When stage 1 has been loaded, the processor calls `POST /train`. The service reads
<<<<<<< HEAD
   the 7 days of stage 1 from MySQL and fits the four models, each with its number of profiles k chosen
   from the data ([Choice of k](#choice-of-k)). It saves them with joblib in `/srv/models` (volume
   `ml_models`), writes the measures of every k tested to `k_choice`, and makes the first assignment.
=======
   the 7 days of stage 1 from MySQL, fits the models, and saves them
   with joblib in `/srv/models` (volume `ml_models`). Then it makes the first assignment.
>>>>>>> master
2. **Assignment, every 6 h of event time** (`PROFILE_UPDATE_HOURS`). The processor calls `POST /assign`.
   The service computes the station features over the last 7 days of event time (the same length as the
   training data), assigns every station to the saved profiles, flags anomalous stations, and gives a
   profile to every trip completed since the last call. The models are not refitted, so a profile keeps
   its meaning and its evolution can be compared.

Each assignment adds one set of rows to `station_clusters`. Trip profiles go to `trip_profiles`.

## Profiles

| Model | Features | k on stage 1 | Profiles on stage 1 (id = position) |
|---|---|---|---|
| Station usage | turnover, net flow, morning and evening peak balance, weekend share, median duration and distance, e-bike, casual and round-trip shares | 4 | 0 Net sender, 1 Casual users, 2 Short trips, 3 Morning destination |
| Station operation | occupancy, share of time empty and full, disabled bikes, e-bike energy per day | 4 | 0 Low occupancy, 1 Often empty, 2 Rarely empty, 3 Often full |
| Station rhythm | share of weekday departures and arrivals in each hour (48 values) | 2 | 0 Evening destination, 1 Morning destination |
| Trip | log duration, log distance, speed; e-bike, member, round trip, weekend | 4 | 0 Short trips, 1 Fast trips, 2 Long distances, 3 Round trips |

<<<<<<< HEAD
k is chosen from the training data, so it can change with other data or other settings. K-Means numbers
its clusters at random, so each profile is named from the features where it differs most from all the
data (`app/names.py`): the mean of each feature in the profile, in standard deviations from the mean of
all the points. The largest difference, of at least 0.5, gives the name, with a phrase for a high or a
low value (a low net flow is "net sender"). Two profiles with the same name also get their next
feature ("high demand, members"). A profile within 0.5 standard deviations of the data in every
feature gets the neutral name of its model (average use, balanced, all-day mix, typical trips).

Profile ids follow one value: the turnover for usage (0 = least used, as the dashboard expects), the
occupancy for operation, the morning arrivals minus departures for rhythm, the median duration for
trips. Trips under 1 min, over 3 h or without a distance get no profile.
=======
Profiles are named by rules on the clusters, not by the cluster numbers K-Means
returns. Usage ids follow turnover (0 = least used), as the dashboard expects. Trips under 1 min, over
3 h or without a distance get no profile.
>>>>>>> master

Also: anomalous stations (Isolation Forest, 5 %, on the standardised usage and
operation features), and a drift check that compares the share of each trip profile in the last 24 h
with the range of daily shares seen in stage 1 for the same day type (weekday or weekend).

## Code

<<<<<<< HEAD
| File | Notebook | Content |
|---|---|---|
| `app/data.py` | 01 | trips table (distance, speed, energy, flags) and status intervals of a time window, from MySQL |
| `app/station_profiles.py` | 02 | station features, the three station models |
| `app/trip_profiles.py` | 03 | trip features, the trip model, normal range of daily shares |
| `app/choose_k.py` | | choice of k: inertia, silhouette, bootstrap stability, size of the smallest profile |
| `app/names.py` | | names of the profiles, from the features where they differ most |
| `app/models.py` | 02, 03 | saves and loads the models (joblib) |
| `app/service.py` | 04 | training, assignment, drift check, writes to MySQL |
| `app/anomalies.py` | | Isolation Forest |
| `app/main.py` | | Flask API over HTTPS |
| `tools/k_choice.py` | | the choice of k on stage 1, without the database (not part of the service, see below) |
=======
| File | Content |
|---|---|
| `app/data.py` | trips table (distance, speed, energy, flags) and status intervals of a time window, from MySQL |
| `app/station_profiles.py` | station features, the three station models, names, bootstrap stability |
| `app/trip_profiles.py` | trip features, the trip model, names, normal range of daily shares |
| `app/models.py` | saves and loads the models (joblib) |
| `app/service.py` | training, assignment, drift check, writes to MySQL |
| `app/anomalies.py` | Isolation Forest |
| `app/main.py` | Flask API over HTTPS |
| `tools/k_choice.py` | other values of k on stage 1 (not part of the service, see below) |
>>>>>>> master

## API

| Endpoint | Result |
|---|---|
| `GET /health` | `{"status": "ok"}` |
| `POST /train` | fits on stage 1, saves the models, first assignment |
| `POST /assign` | assigns the stations and the new trips; optional `?at=<ISO time>` (default: the next full hour after the newest data) |
| `GET /clusters` | profiles of every station in the newest assignment |
| `GET /models` | saved models: training window, k, profiles, silhouette, stability, and the measures of every k tested |

One training or assignment runs at a time; a second request gets 409. From the host:

```bash
docker compose exec ml python -c "import json,os,ssl,urllib.request; print(json.dumps(json.load(urllib.request.urlopen('https://ml:' + os.environ['ML_PORT'] + '/models', context=ssl.create_default_context(cafile='/certs/ca.crt'))), indent=1))"
```

## Choice of k

<<<<<<< HEAD
The number of profiles k of each model is chosen from the training data (`app/choose_k.py`). Every k
from 2 to `ML_K_MAX` is fitted and measured:
=======
As the course suggests, we tried other values of k on the stage 1 data and compared the resulting
profiles (`ml/tools/k_choice.py`, same features, scaling and seed as the service):
>>>>>>> master

| Measure | What it says |
|---|---|
| inertia | sum of the squared distances to the centres; it always falls as k grows (elbow method) |
| silhouette | −1 to 1: above 0.5 the profiles are clearly separated, at 0.2 to 0.3 they overlap |
| stability | mean adjusted Rand index (ARI) between the clustering of all the data and models fitted on bootstrap samples: 1 = the same grouping every time, 0 = no better than chance. Stations: 100 samples of the 83 stations. Trips: 20 samples, on a random sample of 4,000 trips (also used for the silhouette) |
| smallest | share of the points in the smallest profile |

Rule, with the settings of `.env`:

1. **Valid k.** The smallest profile has at least `ML_MIN_CLUSTER_SHARE` of the points (0.05, so at least 5
   of the 83 stations: a smaller group is a handful of atypical points, not a profile), and the stability
   is at least `ML_MIN_STABILITY` (0.5: below it, resampled data does not give back the same broad
   groups). When no k reaches that stability, the stability does not separate the values of k, and only
   the size counts.
2. **Clearly separated profiles.** When the best silhouette of the valid k reaches `ML_CLEAR_SILHOUETTE`
   (0.5), that k wins. This finds the groups even at the top of the range, where the elbow cannot show.
3. **Overlapping profiles.** Otherwise the silhouette does not decide: it favours k = 2, which only
   splits the data in two. The elbow decides instead. It is the point of the inertia curve farthest
   below the straight line between its first and last points, with both axes scaled to 0..1. The
   valid k closest to it wins, and ties go to the smaller k.

The chosen k, the reason and the measures of every k are saved with the model (`GET /models`), written
to the log, and written to the MySQL table `k_choice` (one row per model and k at each training), which
the dashboard can read. A model is built by a factory `(k, seed) -> estimator`, and `k_choice` has an
`algorithm` column, so another clustering method can be added without changing the rule.

On stage 1, with the settings of `.env.example`, every model overlaps: the best silhouette is 0.274
(usage, k = 2) and 0.336 (trips, k = 2), so the elbow decides each one. The usage measures:

| k | Inertia | Silhouette | Stability | Smallest | Valid |
|---|---|---|---|---|---|
| 2 | 637.33 | 0.274 | 0.78 | 30.1 % | yes |
| 3 | 542.76 | 0.270 | 0.58 | 19.3 % | yes |
| **4** | 472.79 | 0.204 | 0.60 | 16.9 % | yes |
| 5 | 421.49 | 0.212 | 0.66 | 4.8 % | no |
| 6 | 379.02 | 0.218 | 0.64 | 6.0 % | yes |
| 7 | 342.13 | 0.209 | 0.58 | 3.6 % | no |
| 8 | 317.74 | 0.241 | 0.61 | 2.4 % | no |
| 9 | 296.92 | 0.206 | 0.54 | 2.4 % | no |
| 10 | 278.14 | 0.186 | 0.53 | 2.4 % | no |

| Model | Elbow | Chosen | Why |
|---|---|---|---|
| usage | 5 | 4 | k = 5 has a profile of 4 stations (4.8 %); 4 and 6 are equally close, and 4 is smaller |
| operation | 5 | 4 | no k reaches a stability of 0.5 (0.39 to 0.48), so only the size counts; k = 5 to 10 have a profile of 3 stations |
| rhythm | 5 | 2 | k = 3 has a stability of 0.49, and k = 4 to 10 have a profile of 1 to 4 stations: only k = 2 is valid |
| trip | 4 | 4 | valid: smallest profile 8.0 %, stability 0.95 |

To see the measures of every model on stage 1 without the database:

```bash
docker compose run --rm --no-deps -v "$PWD/ml/tools:/srv/tools:ro" -v "$PWD/dataset-IdC-2627:/dataset-IdC-2627:ro" \
  ml python tools/k_choice.py
```

The models are trained once, so a new setting in `.env` applies at the next training: recreate the
container with the new settings, then ask for a training (fitting the four models on stage 1 took 45 s
on a Ryzen 7 5800H, outside Docker):

```bash
docker compose up -d ml
docker compose exec ml python -c "import json,os,ssl,urllib.request as u; r = u.Request('https://ml:' + os.environ['ML_PORT'] + '/train', method='POST'); print(json.dumps(json.load(u.urlopen(r, context=ssl.create_default_context(cafile='/certs/ca.crt'), timeout=300))['models'], indent=1))"
```

## Tests

<<<<<<< HEAD
22 tests on the dataset files and on synthetic data, no database needed. They take about a minute,
because the station models use 100 bootstrap samples per k, as the service does. They check:

- the tables and features of stage 1;
- the choice of k and the profiles on stage 1 (the tables above), and the rows written to `k_choice`;
- on synthetic data, that the rule finds 3, 6 and 10 well separated groups, does not make a profile of
  a group of 4 points, and uses the elbow when the groups overlap; the names of the profiles;
- that the saved models give the same labels, and that a 7-day window in stage 2 still has every
  usage profile.

Run them in the `ml` image
=======
11 tests on the dataset files, no database needed. They check the tables, features, profile sizes,
silhouette and trip profiles of stage 1 against reference values, that the saved models give the same
labels, and that a 7-day window in stage 2 still has every usage profile. Run them in the `ml` image
>>>>>>> master
(no local Python needed):

```bash
docker compose run --rm --no-deps -v "$PWD/ml/tests:/srv/tests:ro" -v "$PWD/dataset-IdC-2627:/dataset-IdC-2627:ro" \
  ml sh -c "pip install -q --root-user-action=ignore pytest && python -m pytest -q -p no:cacheprovider tests"
```

Or locally with Python 3.12 or 3.13: `pip install -r ml/requirements.txt pytest`, then
`cd ml && python -m pytest tests`.

