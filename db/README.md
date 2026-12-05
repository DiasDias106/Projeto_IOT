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

## Tables

```mermaid
erDiagram
    stations ||--o{ station_status : "reports"
    stations ||--o{ station_clusters : "profile per assignment"
    trips ||--o| trip_profiles : "profile"

    stations {
        varchar station_id PK
        varchar name
        double lat
        double lon
        smallint capacity
    }
    station_status {
        bigint seq UK "idempotent insert"
        varchar station_id FK
        datetime ts
        smallint num_bikes_available
        smallint num_docks_available
        enum quality_flag
        enum source "stage1 or mqtt"
    }
    trips {
        varchar trip_id PK "ride_id"
        datetime started_at
        datetime ended_at "NULL while open"
        varchar start_station_id
        varchar end_station_id
        double distance_km
        double energy_kwh
        decimal cost_usd
        enum quality_flag
    }
    station_clusters {
        varchar station_id PK
        datetime trained_at PK "event time of the assignment"
        varchar profile "usage"
        varchar oper_profile
        varchar rhythm_profile
        json features "with the anomaly score"
    }
    trip_profiles {
        varchar trip_id PK
        varchar profile
        datetime model_at
    }
    k_choice {
        datetime trained_at PK
        varchar model PK "usage, oper, rhythm, trip"
        varchar algorithm PK
        tinyint k PK
        double silhouette
        double stability
        boolean chosen
    }
    rejected_messages {
        bigint id PK
        enum reason
        varchar station_id
        blob payload "raw bytes, for audit"
    }
    ingest_log {
        varchar dataset PK
        char sha256 "stage 1 loaded once"
    }
```

`trips` has no foreign key to `stations`: some trips start or end outside the 83 stations
(`OUT_OF_AREA`). Rows with bad values are kept with a `quality_flag`; messages that cannot fit a table go
to `rejected_messages` (see [processor/PLAN.md](../processor/PLAN.md), section 3).

## Files

| File | Content |
|---|---|
| `init/01_schema.sql` | tables, keys and the `v_data_quality` view |
| `init/02_users.sh` | the `processor`, `ml` and `nodered` users and their rights |

Both run only when the database is created. After a change here, recreate it with
`bash scripts/setup.sh --reset` (this deletes the data).
