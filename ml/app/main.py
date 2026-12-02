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
service = ProfileService(ModelStore(os.environ.get("MODEL_DIR", "/srv/models")))
_busy = threading.Lock()   # one training or assignment at a time


def _run(action):
    if not _busy.acquire(blocking=False):
        return jsonify(error="a training or assignment is already running"), 409
    try:
        conn = db.connect()
        try:
            return jsonify(action(conn))
        finally:
            conn.close()
    except NotReady as exc:
        log.warning("request refused: %s", exc)
        return jsonify(error=str(exc)), 422
    finally:
        _busy.release()


@app.get("/health")
def health():
    return jsonify(status="ok")


@app.post("/train")
def train():
    return _run(service.train)


@app.post("/assign")
def assign():
    at = request.args.get("at")
    try:
        at_ts = datetime.fromisoformat(at).replace(tzinfo=None) if at else None
    except ValueError:
        return jsonify(error="at must be an ISO date and time"), 400
    return _run(lambda conn: service.assign(conn, at_ts))


@app.get("/clusters")
def clusters():
    conn = db.connect()
    try:
        return jsonify(service.latest(conn))
    finally:
        conn.close()


@app.get("/models")
def models():
    return jsonify(service.store.describe())


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=5000,
        ssl_context=(os.environ.get("TLS_CERT", "/certs/server.crt"),
                     os.environ.get("TLS_KEY", "/certs/server.key")),
        threaded=True,
    )
