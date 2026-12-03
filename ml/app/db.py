"""MySQL connection over TLS (user ml: reads everything, writes only the profiles).
The settings come from .env through docker-compose.yml."""
from __future__ import annotations

import os

import mysql.connector


def connect():
    return mysql.connector.connect(
        host=os.environ["DB_HOST"],
        port=int(os.environ["DB_PORT"]),
        database=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        ssl_ca=os.environ["CA_CERT"],
        ssl_verify_cert=True,
        ssl_verify_identity=True,
        autocommit=False,
    )
