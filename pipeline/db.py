"""Database helper: one place that knows how to connect to PostgreSQL.

Every other module calls get_connection() instead of building its own
connection string, so the settings live in exactly one place (.env).
"""

import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

# Project root = the folder above "pipeline/". Using Path keeps this
# working on both Windows (backslashes) and Linux (forward slashes).
PROJECT_ROOT = Path(__file__).resolve().parent.parent
SQL_DIR = PROJECT_ROOT / "sql"

# Read KEY=VALUE lines from .env into environment variables.
# Variables that are already set (e.g. in GitHub Actions) are NOT overwritten.
load_dotenv(PROJECT_ROOT / ".env")


def get_connection() -> psycopg.Connection:
    """Open a new PostgreSQL connection using the PG* settings.

    The defaults match .env.example, so a fresh clone works without edits.
    """
    return psycopg.connect(
        host=os.getenv("PGHOST", "localhost"),
        port=os.getenv("PGPORT", "5432"),
        dbname=os.getenv("PGDATABASE", "kestrel"),
        user=os.getenv("PGUSER", "kestrel"),
        password=os.getenv("PGPASSWORD", "kestrel"),
    )


def run_sql_file(conn: psycopg.Connection, filename: str) -> None:
    """Execute every statement in sql/<filename> and commit.

    The whole file runs in one transaction: if any statement fails,
    nothing from that file is applied (all or nothing).
    """
    sql_text = (SQL_DIR / filename).read_text(encoding="utf-8")
    try:
        conn.execute(sql_text)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
