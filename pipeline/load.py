"""Load the source CSV files into the src schema with PostgreSQL COPY.

Usage:
    python -m pipeline.run load

For every table:
    1. TRUNCATE the table (so a re-run never creates duplicates)
    2. COPY the CSV file into it
    3. compare the row count in the table with the row count in the file
"""

import csv
from pathlib import Path

import psycopg
from psycopg import sql

from pipeline.db import PROJECT_ROOT

RAW_DIR = PROJECT_ROOT / "data" / "raw"

# Table name in src = CSV file name without ".csv".
TABLES = [
    "core_customers",
    "core_loans",
    "core_loan_balances",
    "core_transactions",
    "gl_entries",
    "fx_rates",
]


def read_header(path: Path) -> list[str]:
    """Column names from the first line of the CSV file."""
    with open(path, encoding="utf-8", newline="") as file:
        return next(csv.reader(file))


def count_csv_rows(path: Path) -> int:
    """Number of data rows in a CSV file (header not counted).

    csv.reader is used instead of counting lines, so a quoted value that
    contains a line break would still be counted as one row.
    """
    with open(path, encoding="utf-8", newline="") as file:
        return sum(1 for _ in csv.reader(file)) - 1


def load_table(conn: psycopg.Connection, table: str, raw_dir: Path) -> int:
    """TRUNCATE + COPY one table. Returns the number of rows loaded."""
    path = raw_dir / f"{table}.csv"
    columns = read_header(path)

    # sql.Identifier quotes names safely ("src"."core_loans"); never build
    # SQL by pasting strings together.
    table_name = sql.Identifier("src", table)
    column_list = sql.SQL(", ").join(sql.Identifier(column) for column in columns)
    copy_statement = sql.SQL(
        "COPY {} ({}) FROM STDIN WITH (FORMAT csv, HEADER true, ENCODING 'UTF8')"
    ).format(table_name, column_list)

    with conn.cursor() as cur:
        cur.execute(sql.SQL("TRUNCATE TABLE {}").format(table_name))
        # COPY ... FROM STDIN: Python sends the file content to the server
        # in blocks. Much faster than one INSERT per row.
        with cur.copy(copy_statement) as copy:
            with open(path, "rb") as file:
                while block := file.read(1024 * 1024):
                    copy.write(block)

        cur.execute(sql.SQL("SELECT count(*) FROM {}").format(table_name))
        rows_in_table = cur.fetchone()[0]

    rows_in_file = count_csv_rows(path)
    if rows_in_table != rows_in_file:
        raise RuntimeError(f"{table}: {rows_in_file} rows in CSV but {rows_in_table} rows in src.{table}")
    return rows_in_table


def load_all(conn: psycopg.Connection, raw_dir: Path = RAW_DIR) -> dict:
    """Load every source table in ONE transaction (all or nothing)."""
    counts = {}
    try:
        for table in TABLES:
            counts[table] = load_table(conn, table, raw_dir)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return counts
