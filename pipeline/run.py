"""Pipeline command line.

Usage:
    python -m pipeline.run check       # test the database connection, create schemas
    python -m pipeline.run generate    # create the source CSV files (with breaks) in data/raw/
    python -m pipeline.run load        # create the src tables and COPY the CSV files into them
    python -m pipeline.run transform   # run the SQL files that build staging and the dwh star schema

More commands (dq, recon, export, all) are added in later steps.
"""

import argparse
import sys

import psycopg

from generator import breaks
from generator import generate as generator
from pipeline import load as loader
from pipeline.db import get_connection, run_sql_file

# The schemas that 00_schemas.sql must create.
EXPECTED_SCHEMAS = ["src", "staging", "dwh", "dq", "recon", "mart"]

# SQL files of the transform step, executed in this order.
TRANSFORM_FILES = ["20_staging.sql", "30_dwh_dimensions.sql", "31_dwh_facts.sql"]


def check() -> None:
    """Connect to PostgreSQL, create the schemas and confirm they exist."""
    try:
        conn = get_connection()
    except psycopg.OperationalError as error:
        print("ERROR: could not connect to PostgreSQL.")
        print("Is the database running?  ->  docker compose up -d")
        print(f"Details: {error}")
        sys.exit(1)

    # "with conn" closes the connection when the block ends.
    with conn:
        version = conn.execute("SELECT version()").fetchone()[0]
        print(f"Connected: {version.split(',')[0]}")

        run_sql_file(conn, "00_schemas.sql")

        # Ask the database which of our schemas really exist.
        rows = conn.execute(
            "SELECT schema_name FROM information_schema.schemata "
            "WHERE schema_name = ANY(%s)",
            (EXPECTED_SCHEMAS,),
        ).fetchall()
        found = {row[0] for row in rows}

    for schema in EXPECTED_SCHEMAS:
        status = "OK" if schema in found else "MISSING"
        print(f"  schema {schema:<8} {status}")

    missing = [s for s in EXPECTED_SCHEMAS if s not in found]
    if missing:
        print(f"ERROR: missing schemas: {missing}")
        sys.exit(1)
    print("Check passed.")


def load() -> None:
    """Create the src tables and load all CSV files into them."""
    with get_connection() as conn:
        run_sql_file(conn, "00_schemas.sql")
        run_sql_file(conn, "10_src_tables.sql")
        counts = loader.load_all(conn)
    print("Loaded CSV files into schema src (row counts match the files):")
    for table, count in counts.items():
        print(f"  src.{table:<20} {count:>8,} rows")


def transform() -> None:
    """Run the transformation SQL files in order."""
    with get_connection() as conn:
        for filename in TRANSFORM_FILES:
            print(f"Running sql/{filename} ...")
            run_sql_file(conn, filename)
    print("Transform finished.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Kestrel Bank pipeline runner")
    parser.add_argument("command", choices=["check", "generate", "load", "transform"], help="what to run")
    args = parser.parse_args()

    if args.command == "check":
        check()
    elif args.command == "generate":
        generator.main()   # clean data
        breaks.main()      # then inject the deliberate GL errors
    elif args.command == "load":
        load()
    elif args.command == "transform":
        transform()


if __name__ == "__main__":
    main()
