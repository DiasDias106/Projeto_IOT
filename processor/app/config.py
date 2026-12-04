# ==================================================================================================
# SECOND SERVICE - Processor
# config.py: settings of the Processor, read from the environment (.env).
# ==================================================================================================
"""Processor configuration, read from environment variables: the values are in .env (see .env.example),
passed by docker-compose.yml. There are no defaults in the code."""
from __future__ import annotations

import os
from dataclasses import dataclass


def env(name: str) -> str:
    """Value of an environment variable; stops the Processor if it is missing."""
    value = os.environ.get(name)
    if value is None or value == "":
        raise RuntimeError(f"Missing environment variable: {name} (see .env.example)")
    return value


@dataclass(frozen=True)
class Config:
    """Every setting of the Processor."""
    topic_prefix: str
    mqtt_host: str
    mqtt_port: int
    mqtt_user: str
    mqtt_password: str
    ca_cert: str
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str
    ml_url: str
    profile_update_hours: int
    summary_interval_s: float
    dataset_dir: str
    worker_threads: int
    writer_batch_size: int
    writer_flush_s: float

    @classmethod
    def from_env(cls) -> "Config":
        """Reads every setting from the environment."""
        return cls(
            topic_prefix=env("TOPIC_PREFIX"),
            mqtt_host=env("MQTT_HOST"),
            mqtt_port=int(env("MQTT_PORT")),
            mqtt_user=env("MQTT_USER"),
            mqtt_password=env("MQTT_PASSWORD"),
            ca_cert=env("CA_CERT"),
            db_host=env("DB_HOST"),
            db_port=int(env("DB_PORT")),
            db_name=env("DB_NAME"),
            db_user=env("DB_USER"),
            db_password=env("DB_PASSWORD"),
            ml_url=env("ML_URL"),
            profile_update_hours=int(env("PROFILE_UPDATE_HOURS")),
            summary_interval_s=float(env("SUMMARY_INTERVAL_S")),
            dataset_dir=env("DATASET_DIR"),
            worker_threads=max(1, int(env("WORKER_THREADS"))),
            writer_batch_size=max(1, int(env("WRITER_BATCH_SIZE"))),
            writer_flush_s=float(env("WRITER_FLUSH_S")),
        )

    # Topics (design-plan.md, section 2)
    @property
    def topic_status_sub(self) -> str:
        """Topic of the station messages (one per station)."""
        return f"{self.topic_prefix}/status/+"

    @property
    def topic_trips_sub(self) -> str:
        """Topic of the trip messages (started and ended)."""
        return f"{self.topic_prefix}/trips/+"

    @property
    def topic_live_summary(self) -> str:
        """Topic of the live summary for the dashboard."""
        return f"{self.topic_prefix}/internal/live_summary"

    def topic_internal_status(self, station_id: str) -> str:
        """Topic of the newest state of one station, for the dashboard."""
        return f"{self.topic_prefix}/internal/status/{station_id}"
