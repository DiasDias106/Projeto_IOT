# FIFTH SERVICE - Dashboard (Node-RED)

The operator dashboard (Client 2) and the flow editor, over HTTPS. Node-RED never writes: it reads the
live topics of the Processor from the broker and queries MySQL with a read-only user.

## How it works

```mermaid
flowchart LR
    BROKER{{"Broker<br/>internal/# only"}}
    DB[("MySQL<br/>read-only user, TLS")]

    subgraph nr["Node-RED (data/flows.json; settings.js: HTTPS, editor login)"]
        LIVE["Live Operations<br/>KPIs, 24 h trends, alarms,<br/>occupancy tiles"]
        PROFILES["Station Profiles<br/>map, usage, operation and<br/>rhythm profiles, anomalies,<br/>profile changes"]
        HIST["Historical Analytics<br/>volume, energy, revenue,<br/>station table, filters"]
        HEALTH["System Health<br/>broker, database, live feed,<br/>ML, data quality"]
        LIVE -- "link: feed and broker state" --> HEALTH
    end

    BROKER -- "internal/live_summary (every 2 s)" --> LIVE
    BROKER -- "internal/status/&lt;id&gt; (retained)" --> LIVE
    BROKER -- "internal/status/&lt;id&gt; (retained)" --> PROFILES
    DB -- "every 10 s" --> LIVE
    DB -- "every 30 and 60 s" --> PROFILES
    DB -- "every 60 s and on Apply" --> HIST
    DB -- "every 10 and 30 s" --> HEALTH
    nr -- "HTTPS NODERED_PORT/ui" --> USER["Operator's browser"]
```

## Inside each page (flow tab)

Every page follows the same pattern: a timer or an MQTT message starts it, a function node writes the SQL,
the MySQL node runs it, and another function node shapes the rows for the widgets.

```mermaid
flowchart LR
    TRIGGER["inject (timer)<br/>or mqtt in"] --> SQL["function:<br/>SQL in msg.topic,<br/>parameters in msg.payload"]
    SQL --> MYSQL["Stackhero-MySQL<br/>(TLS)"]
    MYSQL --> SHAPE["function:<br/>rows to chart / table data"]
    SHAPE --> UI["dashboard widgets<br/>(ui_chart, ui_template, worldmap, ...)"]
    TRIGGER -. "live values (no SQL)" .-> SHAPE
```

The broker, database and topic names come from `.env` through the container's environment
(`${MQTT_HOST}`, `${DB_NAME}`, ...). `settings.js` writes `flows_cred.json` at every start with only
`${...}` references, so no password is stored in the flows.

## Files

| File | Content |
|---|---|
| `Dockerfile` | Node-RED with the dashboard, MySQL and map nodes |
| `data/settings.js` | HTTPS, editor login (bcrypt hash from `.env`), credentials from the environment |
| `data/flows.json` | the four pages: queries, functions and widgets |

Node-RED reads `flows.json` only at start: after a `git pull`, run `bash scripts/run.sh restart`.
