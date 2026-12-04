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

## Files

| File | Content |
|---|---|
| `config/entrypoint.sh` | builds the password file, fills in the templates from `.env`, starts the broker |
| `config/mosquitto.conf` | template: TLS listener, no anonymous access, queue sizes, persistence |
| `config/acl` | template: the topics of each user |

Test it with `python scripts/infra_tests.py security` (TLS, passwords and ACL) while the stack is running.
