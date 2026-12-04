# ==================================================================================================
# SECOND SERVICE - Processor
# ml_client.py: function (3), calls to the ML service (FOURTH SERVICE) over HTTPS.
# ==================================================================================================
"""Calls to the ML service over HTTPS (design-plan.md, section 5)."""
from __future__ import annotations

import logging

import requests

from .config import Config

log = logging.getLogger(__name__)


def _post(cfg: Config, path: str, timeout_s: float) -> dict | None:
    """Returns the ML response, or None on failure (must not stop the Processor)."""
    try:
        # verify=: the ML certificate must be signed by the group CA
        resp = requests.post(f"{cfg.ml_url}{path}", verify=cfg.ca_cert, timeout=timeout_s)
        resp.raise_for_status()
        return resp.json()
    except requests.RequestException as exc:
        log.warning("ML request %s failed: %s", path, exc)
        return None


def _brief(assignment: dict) -> str:
    """One-line summary of an ML assignment, for the logs."""
    return (f"at {assignment.get('at')}, usage profiles {assignment.get('stations', {}).get('usage')}, "
            f"{len(assignment.get('changed_usage_profile', []))} stations changed profile, "
            f"anomalies {assignment.get('anomalies')}, {assignment.get('trips_profiled')} trips profiled")


def request_training(cfg: Config, timeout_s: float = 300) -> dict | None:
    """POST /train: fits the profiles on stage 1, saves the models and makes the first assignment."""
    result = _post(cfg, "/train", timeout_s)
    if result:
        log.info("ML training done on %s; %s", result.get("window"), _brief(result.get("first_assignment", {})))
    return result


def request_assignment(cfg: Config, timeout_s: float = 300) -> dict | None:
    """POST /assign: assigns the stations (last 7 days) and the new trips to the saved profiles."""
    result = _post(cfg, "/assign", timeout_s)
    if result:
        log.info("ML profiles updated %s", _brief(result))
    return result
