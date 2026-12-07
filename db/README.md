# THIRD SERVICE - Database (MySQL)

MySQL 8.4, TLS only. It stores the station data, the trips and the ML profiles. Each service has its own
user with only the rights it needs: only the Processor writes the data.

## How it works

```mermaid
flowchart LR
    subgraph init["First start only (empty db_data volume)"]
        direction TB
        SCHEMA["init/01_schema.sql<br/>tables and the v_data_quality view"] --> USERS["init/02_users.sh<br/>one user per service, REQUIRE SSL"]
    end

    subgraph mysql["MySQL 8.4 (require_secure_transport = ON)"]
        DATA[("stations, station_status, trips,<br/>rejected_messages, ingest_log")]
        PROFILES[("station_clusters,<br/>trip_profiles, k_choice")]
        VIEW["v_data_quality<br/>(view over the 3 data tables)"]
        DATA --> VIEW
    end

    init --> mysql
    PROC["Processor"] -- "SELECT, INSERT, UPDATE, DELETE" --> DATA
    ML["ML"] -- "SELECT" --> DATA
    ML -- "SELECT, INSERT, DELETE" --> PROFILES
    NR["Node-RED"] -- "SELECT only" --> DATA
    NR -- "SELECT only" --> PROFILES
    NR -- "SELECT only" --> VIEW
```

## Tables (entity-relationship diagram)

All the columns of `init/01_schema.sql`. Solid lines are foreign keys; dotted lines are links by value
with no foreign key.

```mermaid
erDiagram
    stations ||--o{ station_status : "FK: reports its state"
    stations ||--o{ station_clusters : "FK: one profile per assignment"
    trips ||--o| trip_profiles : "FK: profile (ON DELETE CASCADE)"
    stations |o..o{ trips : "start_station_id (no FK)"
    stations |o..o{ trips : "end_station_id (no FK)"
    stations |o..o{ rejected_messages : "station_id, best effort (no FK)"

    stations {
        varchar station_id PK
        char station_uuid UK
        varchar name
        double lat
        double lon
        smallint capacity
        varchar city
    }
    station_status {
        bigint id PK
        bigint seq UK "idempotent insert"
        varchar station_id FK
        datetime ts "event time"
        smallint num_bikes_available "includes e-bikes"
        smallint num_ebikes_available
        smallint num_bikes_disabled
        smallint num_docks_available
        smallint num_docks_disabled
        tinyint is_installed
        tinyint is_renting
        tinyint is_returning
        enum quality_flag "OK, NEGATIVE_COUNT, EBIKES_GT_BIKES, OVER_CAPACITY"
        enum source "stage1 or mqtt"
    }
    trips {
        varchar trip_id PK "ride_id"
        enum rideable_type "classic_bike or electric_bike"
        enum member_casual
        datetime started_at
        datetime ended_at "NULL while open"
        int duration_s
        varchar start_station_id "no FK"
        varchar start_station_name
        varchar end_station_id "no FK"
        varchar end_station_name
        double start_lat
        double start_lng
        double end_lat
        double end_lng
        double distance_km "Haversine"
        double energy_kwh "e-bikes only"
        decimal cost_usd
        enum quality_flag "NULL while open"
        enum source "of the trip_ended message"
        bigint seq_start
        bigint seq_end
    }
    station_clusters {
        varchar station_id PK, FK
        datetime trained_at PK "event time of the assignment"
        tinyint cluster "usage profile id"
        tinyint k
        double silhouette
        varchar profile "usage"
        varchar oper_profile
        varchar rhythm_profile
        datetime model_at "end of the training data"
        json features "with the anomaly score"
    }
    trip_profiles {
        varchar trip_id PK, FK
        tinyint profile_id
        varchar profile "NULL if not profiled"
        datetime model_at
    }
    k_choice {
        datetime trained_at PK
        varchar model PK "usage, oper, rhythm, trip"
        varchar algorithm PK "kmeans"
        tinyint k PK
        double inertia "elbow"
        double silhouette
        double stability "adjusted Rand index"
        double min_share
        boolean valid
        boolean chosen
        varchar reason "silhouette or elbow"
    }
    rejected_messages {
        bigint id PK
        datetime received_at "processor clock, UTC"
        enum source
        varchar topic
        varchar msg_type
        bigint seq
        varchar station_id "no FK"
        datetime event_ts
        enum reason "OVERSIZE, INVALID_JSON, ..."
        varchar detail
        blob payload "raw bytes, for audit"
        char payload_sha256 "UK with reason"
    }
    ingest_log {
        varchar dataset PK
        char sha256
        int messages
        datetime completed_at "stage 1 loaded once"
    }
    v_data_quality {
        varchar station_id
        varchar origin "station_status, trips or rejected_messages"
        varchar issue "quality_flag or reason"
        bigint occurrences
        datetime first_seen
        datetime last_seen
    }
    station_status ||..o{ v_data_quality : "VIEW: flags not OK"
    trips ||..o{ v_data_quality : "VIEW: flags not OK, by start station"
    rejected_messages ||..o{ v_data_quality : "VIEW: by reason"
```

Why the links are like this:

- `trips` has no foreign key to `stations`: some trips start or end outside the 83 stations
  (`OUT_OF_AREA`), and the row must be stored anyway. `start_station_id` and `end_station_id` are two
  links to the same table, both optional.
- `rejected_messages.station_id` is only a guess from the payload or the topic, and may be a station
  that does not exist (`UNKNOWN_STATION`), so it has no foreign key either.
- `v_data_quality` is a view, not a table: it is computed from the three data tables each time it is
  read (`UNION ALL` of the rows with a bad `quality_flag` and of the rejected messages).
- Rows with bad values are kept with a `quality_flag`; messages that cannot fit a table go to
  `rejected_messages` (see [processor/PLAN.md](../processor/PLAN.md), section 3).

## Files

| File | Content |
|---|---|
| `init/01_schema.sql` | tables, keys and the `v_data_quality` view |
| `init/02_users.sh` | the `processor`, `ml` and `nodered` users and their rights |

Both run only when the database is created. After a change here, recreate it with
`bash scripts/setup.sh --reset` (this deletes the data).
