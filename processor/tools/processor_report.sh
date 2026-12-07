#!/usr/bin/env bash
# ==================================================================================================
# SECOND SERVICE - Processor
# tools/processor_report.sh: runs tools/processor_report.py on the host, in the Client 1 environment (.venv).
# ==================================================================================================
# The platform must be running (best after stage 2). From the project folder:
#   bash processor/tools/processor_report.sh
# The graphs go to processor/reports/ (ignored by git).
set -euo pipefail
cd "$(dirname "$0")/../.."
if [ -x .venv/Scripts/python.exe ]; then PY=.venv/Scripts/python.exe; else PY=.venv/bin/python; fi
[ -x "$PY" ] || { echo "Python environment not found: run 'bash scripts/setup.sh' first" >&2; exit 1; }
# matplotlib is only needed here, so it is installed for this tool and not in client1/requirements.txt
"$PY" -c "import matplotlib" 2>/dev/null ||
  "$PY" -m pip install -q --disable-pip-version-check matplotlib==3.9.2
exec "$PY" processor/tools/processor_report.py "$@"
