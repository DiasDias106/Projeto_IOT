#!/usr/bin/env bash
# ==================================================================================================
# FIRST SERVICE - MQTT Broker (Mosquitto)
# tools/broker_report.sh: runs tools/broker_report.py on the host, in the Client 1 environment (.venv).
# ==================================================================================================
# The platform must be running with stage 1 only. From the project folder:
#   bash mosquitto/tools/broker_report.sh                        # speed 1200, broker restart halfway
#   bash mosquitto/tools/broker_report.sh --no-restart --label plain
# The graphs go to mosquitto/reports/<label>/ (ignored by git).
set -euo pipefail
cd "$(dirname "$0")/../.."
if [ -x .venv/Scripts/python.exe ]; then PY=.venv/Scripts/python.exe; else PY=.venv/bin/python; fi
[ -x "$PY" ] || { echo "Python environment not found: run 'bash scripts/setup.sh' first" >&2; exit 1; }
# matplotlib is only needed here, so it is installed for this tool and not in client1/requirements.txt
"$PY" -c "import matplotlib" 2>/dev/null ||
  "$PY" -m pip install -q --disable-pip-version-check matplotlib==3.9.2
# .env (MQTT users, the read-only MySQL user of Node-RED) is read by client1/publisher.py
exec "$PY" mosquitto/tools/broker_report.py "$@"
