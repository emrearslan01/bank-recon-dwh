"""Shared pytest fixtures.

Tests that need PostgreSQL ask for the `db` fixture. If the database is
not running they are SKIPPED (not failed), so the pure-Python tests can
still run on a machine without Docker.
"""

import psycopg
import pytest

from generator import breaks
from generator import generate as generator
from pipeline import load as loader
from pipeline.db import get_connection, run_sql_file
from pipeline.run import TRANSFORM_FILES, build_recon


@pytest.fixture(scope="session")
def db():
    """A database with the pipeline run once for the whole test session.

    Later steps add their SQL files here, so every database test sees the
    same, freshly built data.
    """
    try:
        conn = get_connection()
    except psycopg.OperationalError:
        pytest.skip("PostgreSQL is not running (start it with: docker compose up -d)")

    generator.generate()        # data/raw/*.csv
    breaks.inject_breaks()      # GL breaks + ground truth
    run_sql_file(conn, "00_schemas.sql")
    run_sql_file(conn, "10_src_tables.sql")
    loader.load_all(conn)
    for filename in TRANSFORM_FILES:
        run_sql_file(conn, filename)
    run_sql_file(conn, "40_dq_checks.sql")
    build_recon(conn)
    run_sql_file(conn, "60_marts.sql")

    yield conn
    conn.close()
