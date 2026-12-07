# FIRST SERVICE - MQTT Broker (Mosquitto)

The only way in for the station data: Client 1 publishes here, the Processor and Node-RED subscribe.
MQTT over TLS only, one user per client, and an ACL that limits each user to its own topics.

## How it works

```mermaid
flowchart LR
    subgraph boot["1. Container start (entrypoint.sh)"]
        direction TB
        ENV[".env values<br/>(passed by docker-compose.yml)"] --> RENDER["render(): fill the ${...} names<br/>in mosquitto.conf and acl"]
        ENV --> PASSWD["mosquitto_passwd:<br/>3 users, passwords hashed"]
        RENDER --> RUN["exec mosquitto"]
        PASSWD --> RUN
    end

    subgraph broker["2. Every connection and message"]
        direction TB
        TLS["TLS 1.2 on MQTT_PORT<br/>certificate signed by the group CA"] --> AUTH{"user and password?<br/>(no anonymous access)"}
        AUTH -- "wrong" --> REFUSED["connection refused"]
        AUTH -- "ok" --> ACL{"ACL: may this user<br/>publish / read this topic?"}
        ACL -- "no" --> DROPPED["message not delivered"]
        ACL -- "yes" --> DELIVER["deliver, or keep it for an offline<br/>QoS 1 subscriber (up to 50 000)"]
    end

    RUN --> TLS
    C1["Client 1<br/>(host)"] -- "status/&lt;id&gt;, trips/started, trips/ended" --> TLS
    PROC["Processor"] -- "internal/status/&lt;id&gt;, internal/live_summary" --> TLS
    DELIVER -- "status/+, trips/*" --> PROC
    DELIVER -- "internal/#" --> NR["Node-RED"]
    DELIVER <--> VOL[("mosquitto_data volume<br/>sessions and queues, saved every 60 s")]
```

## Who may do what (acl)

All topics start with `TOPIC_PREFIX` (`idc/fc15`).

| User | Publishes | Subscribes |
|---|---|---|
| Client 1 | `status/+`, `trips/started`, `trips/ended` | nothing |
| Processor | `internal/#` | `status/+`, `trips/started`, `trips/ended` |
| Node-RED | nothing | `internal/#` |

The Processor may also read `$SYS/broker/uptime`, used by the healthcheck of the broker container.

## Topics

Each arrow is one topic, with its QoS and retain flag as they are set in the code.

```mermaid
flowchart LR
    C1["Client 1<br/>(stage 2 replay)"]
    PROC["Processor"]
    NR["Node-RED<br/>(dashboard)"]

    subgraph B["Mosquitto (idc/fc15/...)"]
        direction TB
        T1["status/&lt;station_id&gt;"]
        T2["trips/started"]
        T3["trips/ended"]
        T4["internal/status/&lt;station_id&gt;"]
        T5["internal/live_summary"]
    end

    C1 -- "QoS 1" --> T1
    C1 -- "QoS 1" --> T2
    C1 -- "QoS 1" --> T3
    T1 -- "QoS 1, persistent session" --> PROC
    T2 -- "QoS 1, persistent session" --> PROC
    T3 -- "QoS 1, persistent session" --> PROC
    PROC -- "QoS 1, retained<br/>after each commit" --> T4
    PROC -- "QoS 0, every 2 s" --> T5
    T4 -- "QoS 1" --> NR
    T5 -- "QoS 1 (delivered at 0)" --> NR
```

| Topic | Publisher | Subscriber | QoS | Retained | Why |
|---|---|---|---|---|---|
| `status/<station_id>` | Client 1 | Processor | 1 | no | no state change is lost; a copy delivered twice is ignored (`seq` is unique) |
| `trips/started`, `trips/ended` | Client 1 | Processor | 1 | no | same; `trip_id` is the key of the row |
| `internal/status/<station_id>` | Processor | Node-RED | 1 | yes | a dashboard that opens gets the last state of every station at once |
| `internal/live_summary` | Processor | Node-RED | 0 | no | sent again 2 s later, so a lost one does not matter |

Client 1 and the Processor use `clean_session=False` with a fixed client id. If the Processor is
offline, the broker keeps its session and queues the QoS 1 messages for it (up to 50 000). If the
broker is offline, Client 1 keeps what it publishes in its own queue (paho) and sends it on reconnect.

## Test: broker restart during the replay

`tools/broker_report.py` replays the stage 2 file with Client 1, restarts the broker halfway through, and
checks that every message is still published, acknowledged (PUBACK) and stored once in MySQL. Run it
with the platform up and stage 1 only (it refuses to run if stage 2 is already in the database):

```bash
bash mosquitto/tools/broker_report.sh                        # speed 1200, broker restart halfway
bash mosquitto/tools/broker_report.sh --no-restart --label plain
```

The graphs and a `summary.json` go to `mosquitto/reports/<label>/` (ignored by git). The graphs below
are from a run at `--speed 1200` (the replay took 3.6 min) on 2026-12-07:

| Check | Result |
|---|---|
| messages in the file | 19 856 (6722 status, 6565 trip_started, 6569 trip_ended) |
| published / acknowledged / stored | 19 856 / 19 856 / 19 856 |
| stored per type = file per type | yes |
| rejected | 0 |
| broker restart at 108 s | broker back after 1.6 s, Client 1 reconnected after 3.6 s (session resumed) |

![Published, acknowledged and stored](docs/timeline.png)

The three lines stay together: the Processor stores each message about as fast as it arrives. The
red band is the restart, from the `docker compose restart` until Client 1 is connected again.

![Messages per second](docs/rate.png)

During the restart nothing is acknowledged. Client 1 keeps the messages in its own queue, and when it
is back the broker acknowledges them all at once (the orange spike), so nothing is lost.

## Files

| File | Content |
|---|---|
| `config/entrypoint.sh` | builds the password file, fills in the templates from `.env`, starts the broker |
| `config/mosquitto.conf` | template: TLS listener, no anonymous access, queue sizes, persistence |
| `config/acl` | template: the topics of each user |
| `tools/broker_report.py` | the restart test above: replay, broker restart, counts in MySQL, graphs |
| `tools/broker_report.sh` | runs it in the Client 1 environment (`.venv`), installs matplotlib if missing |
| `docs/` | the graphs shown here |

Test it with `python scripts/infra_tests.py security` (TLS, passwords and ACL) while the stack is running.
