"""Paths and database settings shared by the pipeline steps."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "raw"
DBT_DIR = ROOT / "dbt"
CHARTS_DIR = ROOT / "docs" / "charts"

# Every schema the rebuild owns. They are all dropped at the start of a rebuild,
# so a model or table deleted from the code can never linger in the database.
MANAGED_SCHEMAS = ("raw", "seeds", "staging", "intermediate", "marts", "audit")


def conninfo() -> str:
    """libpq connection string from the standard PG* environment variables."""
    return " ".join(
        f"{k}={os.environ.get(env, default)}"
        for k, env, default in [
            ("host", "PGHOST", "localhost"),
            ("port", "PGPORT", "5432"),
            ("user", "PGUSER", "hyreflow"),
            ("password", "PGPASSWORD", "hyreflow"),
            ("dbname", "PGDATABASE", "analytics"),
        ]
    )
