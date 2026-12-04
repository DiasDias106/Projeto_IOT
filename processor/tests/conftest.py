# ==================================================================================================
# SECOND SERVICE - Processor
# tests/conftest.py: loads the settings of .env.example before the tests.
# ==================================================================================================
"""The app reads its settings from the environment (.env). The tests use the reference values of
.env.example, loaded here before any app module is imported, so they do not depend on the local .env."""
from __future__ import annotations

import os
from pathlib import Path

EXAMPLE = Path(__file__).resolve().parents[2] / ".env.example"

for line in EXAMPLE.read_text(encoding="utf-8").splitlines():
    key, sep, value = line.partition("=")
    if sep and value and not line.lstrip().startswith("#"):
        os.environ[key.strip()] = value.strip()
