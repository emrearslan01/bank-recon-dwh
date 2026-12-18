"""Tests for sql/10_src_tables.sql and pipeline/load.py (Step 5). Needs PostgreSQL."""

import pandas as pd
import pytest

from pipeline import load as loader


def scalar(db, query: str):
    """Run a query that returns one value."""
    return db.execute(query).fetchone()[0]


@pytest.mark.parametrize("table", loader.TABLES)
def test_row_counts_match_csv(db, table):
    rows_in_file = len(pd.read_csv(loader.RAW_DIR / f"{table}.csv"))
    assert scalar(db, f"SELECT count(*) FROM src.{table}") == rows_in_file


def test_load_is_idempotent(db):
    """Loading again must not duplicate rows (TRUNCATE before COPY)."""
    before = scalar(db, "SELECT count(*) FROM src.core_loans")
    loader.load_all(db)
    assert scalar(db, "SELECT count(*) FROM src.core_loans") == before


def test_empty_csv_fields_become_null(db):
    """Orphan GL entries have no loan_ref: empty in the CSV, NULL in the table."""
    gl = pd.read_csv(loader.RAW_DIR / "gl_entries.csv")
    orphans_in_file = int(gl["loan_ref"].isna().sum())
    assert orphans_in_file > 0
    assert scalar(db, "SELECT count(*) FROM src.gl_entries WHERE loan_ref IS NULL") == orphans_in_file
    assert scalar(db, "SELECT count(*) FROM src.gl_entries WHERE loan_ref = ''") == 0


def test_polish_letters_survive(db):
    """UTF-8 check: city names like Łódź and Kraków must arrive unchanged."""
    cities = {row[0] for row in db.execute("SELECT DISTINCT city FROM src.core_customers")}
    assert {"Łódź", "Kraków", "Gdańsk", "Wrocław"} <= cities


def test_every_table_and_column_has_a_comment(db):
    missing = db.execute(
        """
        SELECT c.table_name, c.column_name
        FROM information_schema.columns AS c
        WHERE c.table_schema = 'src'
          AND col_description(format('%I.%I', c.table_schema, c.table_name)::regclass,
                              c.ordinal_position) IS NULL
        """
    ).fetchall()
    assert missing == []
    tables_without_comment = scalar(
        db,
        """
        SELECT count(*) FROM information_schema.tables
        WHERE table_schema = 'src'
          AND obj_description(format('%I.%I', table_schema, table_name)::regclass) IS NULL
        """,
    )
    assert tables_without_comment == 0
