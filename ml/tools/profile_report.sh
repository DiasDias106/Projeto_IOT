#!/usr/bin/env bash
# ==================================================================================================
# FOURTH SERVICE - Machine Learning
# tools/profile_report.sh: runs tools/profile_report.py in the ml image (Docker network, saved models).
# ==================================================================================================
# The platform must be running. From the project folder:
#   bash ml/tools/profile_report.sh --label before                     # e.g. after stage 1
#   bash ml/tools/profile_report.sh --label after --compare before     # e.g. after stage 2
# The graphs go to ml/reports/<label>/ (ignored by git).
set -euo pipefail
cd "$(dirname "$0")/../.."
mkdir -p ml/reports
# MSYS_NO_PATHCONV=1 keeps Git Bash on Windows from rewriting the -v paths.
# The container runs as root: give the reports back to the user who ran the script.
MSYS_NO_PATHCONV=1 docker compose run --rm --no-deps \
  -v "$PWD/ml/tools:/srv/tools:ro" -v "$PWD/ml/reports:/srv/reports" \
  -e HOST_OWNER="$(id -u):$(id -g)" \
  ml sh -c 'pip install -q --root-user-action=ignore --disable-pip-version-check matplotlib==3.9.2 &&
            python tools/profile_report.py --out /srv/reports "$@"; status=$?
            chown -R "$HOST_OWNER" /srv/reports; exit $status' sh "$@"
