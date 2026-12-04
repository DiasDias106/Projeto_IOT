# ==================================================================================================
# SECOND SERVICE - Processor
# scheduler.py: T4 Scheduler, functions (3) and (4): ML updates and the live summary.
# ==================================================================================================
"""T4 Scheduler (PLAN.md, sections 1 and 6).

Every SUMMARY_INTERVAL_S (wall clock): publishes <TOPIC_PREFIX>/internal/live_summary.
Every PROFILE_UPDATE_HOURS of event time (newest stored ts): asks the ML service to assign the
stations and the new trips to the saved profiles (POST /assign). The profiles are trained once,
on stage 1, at start-up (POST /train, see main.py).
ML requests run in a short-lived thread, one at a time, so T1 to T3 are never blocked.
"""
from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timedelta, timezone

import paho.mqtt.client as mqtt

from . import ml_client
from .config import Config
from .counters import LiveCounters

log = logging.getLogger("T4-scheduler")


class Scheduler(threading.Thread):
    """T4: publishes the live summary and asks the ML service for profile updates."""
    def __init__(self, cfg: Config, counters: LiveCounters, mqtt_client: mqtt.Client,
                 stop: threading.Event):
        """Shares the live counters and the MQTT client with the other threads."""
        super().__init__(name="T4-scheduler", daemon=True)
        self.cfg = cfg
        self.counters = counters
        self.mqtt = mqtt_client
        self.stop_event = stop
        self.last_update_event_ts: datetime | None = None
        self._ml_busy = threading.Lock()

    def publish_summary(self) -> None:
        """Publishes the live summary (KPIs of the dashboard) on MQTT."""
        if not self.mqtt.is_connected():
            return
        data = self.counters.snapshot()
        if "active_trips" not in data:
            return   # the Writer has not built a snapshot yet
        data["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.mqtt.publish(self.cfg.topic_live_summary, json.dumps(data), qos=0)

    def _request(self, what: str, call, reason: str, event_ts: datetime | None) -> bool:
        """Runs one ML request in the background. False if one is already running.

        event_ts: event time the request covers (the next update is due PROFILE_UPDATE_HOURS later).
        """
        if not self._ml_busy.acquire(blocking=False):
            log.info("ML request already running; %s skipped (%s)", what, reason)
            return False
        self.last_update_event_ts = event_ts or self.counters.last_event_ts

        def run() -> None:
            """Runs the ML request, then frees the lock."""
            try:
                log.info("requesting ML %s (%s)", what, reason)
                call(self.cfg)
            finally:
                self._ml_busy.release()

        threading.Thread(target=run, name="T4-ml", daemon=True).start()
        return True

    def trigger_training(self, reason: str, event_ts: datetime | None = None) -> bool:
        """Asks the ML service to train the profiles (in the background)."""
        return self._request("training", ml_client.request_training, reason, event_ts)

    def trigger_update(self, reason: str) -> bool:
        """Asks the ML service to assign the profiles again (in the background)."""
        return self._request("profile update", ml_client.request_assignment, reason, None)

    def maybe_update_profiles(self) -> None:
        """Asks for a profile update every PROFILE_UPDATE_HOURS of event time."""
        now = self.counters.last_event_ts
        if now is None:
            return
        if self.last_update_event_ts is None:   # first call: start counting from now
            self.last_update_event_ts = now
            return
        if now - self.last_update_event_ts >= timedelta(hours=self.cfg.profile_update_hours):
            self.trigger_update(f"{self.cfg.profile_update_hours} h of event time, now at {now.isoformat()}")

    def run(self) -> None:
        """Loop: every SUMMARY_INTERVAL_S, the summary and the profile check."""
        log.info("starting")
        while not self.stop_event.wait(self.cfg.summary_interval_s):
            for fn in (self.publish_summary, self.maybe_update_profiles):
                try:
                    fn()
                except Exception:
                    log.exception("error in %s()", fn.__name__)
