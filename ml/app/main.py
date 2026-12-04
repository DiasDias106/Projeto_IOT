# ==================================================================================================
# FOURTH SERVICE - Machine Learning
# main.py: HTTPS API (Flask). The Processor calls it to train and assign the profiles.
# ==================================================================================================
"""ML service in Flask over HTTPS (station and trip profiles, notebooks 01 to 04).

  GET  /health     -> {"status": "ok"}
  POST /train      -> fits the profiles on the offline dataset, saves the models, first assignment
  POST /assign     -> assigns the stations (last 7 days) and the new trips to the saved profiles
                      (trains first when no model is saved). Optional ?at=<ISO event time>
  GET  /clusters   -> profiles of every station in the newest assignment
  GET  /models     -> the saved models: training window, k, profiles, silhouette, stability
"""
from __future__ import annotations

import logging
import os
import threading
from datetime import datetime

from flask import Flask, jsonify, request

from . import db
from .data import NotReady
from .models import ModelStore
from .service import ProfileService

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
log = logging.getLogger(__name__)
app = Flask(__name__)
# The models are saved in MODEL_DIR (the ml_models Docker volume)
service = ProfileService(ModelStore(os.environ["MODEL_DIR"]))
_busy = threading.Lock()   # one training or assignment at a time


def _run(action):
    """Runs a training or an assignment with its own database connection, one at a time."""
    if not _busy.acquire(blocking=False):
        # Another request is still running: refuse instead of waiting
        return jsonify(error="a training or assignment is already running"), 409
    try:
        conn = db.connect()
        try:
            return jsonify(action(conn))
        finally:
            conn.close()
    except NotReady as exc:   # the data the request needs is not loaded yet
        log.warning("request refused: %s", exc)
        return jsonify(error=str(exc)), 422
    finally:
        _busy.release()


@app.get("/health")
def health():
    """Health check: Docker and the Processor use it to know the service is up."""
    return jsonify(status="ok")


@app.post("/train")
def train():
    """Trains the profiles on the stage 1 data and saves the models."""
    return _run(service.train)


@app.post("/assign")
def assign():
    """Assigns the stations and the new trips to the saved profiles."""
    at = request.args.get("at")   # optional event time of the assignment (default: newest data)
    try:
        at_ts = datetime.fromisoformat(at).replace(tzinfo=None) if at else None
    except ValueError:
        return jsonify(error="at must be an ISO date and time"), 400
    return _run(lambda conn: service.assign(conn, at_ts))


@app.get("/clusters")
def clusters():
    """Profile of every station in the newest assignment."""
    conn = db.connect()
    try:
        return jsonify(service.latest(conn))
    finally:
        conn.close()


@app.get("/models")
def models():
    """Summary of the saved models."""
    return jsonify(service.store.describe())


if __name__ == "__main__":
    # HTTPS only, with the certificate of the ml service (signed by the group CA)
    app.run(
        host="0.0.0.0",
        port=int(os.environ["ML_PORT"]),
        ssl_context=(os.environ["TLS_CERT"], os.environ["TLS_KEY"]),
        threaded=True,
    )
