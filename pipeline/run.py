"""Pipeline command line.

Usage:
    python -m pipeline.run check       # test the database connection, create schemas
    python -m pipeline.run generate    # create the source CSV files (with breaks) in data/raw/
    python -m pipeline.run load        # create the src tables and COPY the CSV files into them
    python -m pipeline.run transform   # run the SQL files that build staging and the dwh star schema
    python -m pipeline.run dq          # run the data quality checks and print the results
    python -m pipeline.run recon       # reconcile Core vs GL and build the waterfall
    python -m pipeline.run evaluate    # score the reconciliation against the ground truth
    python -m pipeline.run export      # build the marts and write Parquet + CSV files
    python -m pipeline.run docs        # write docs/data_dictionary.md from the SQL comments
    python -m pipeline.run all         # everything above, in this order
"""

import argparse
import sys

import psycopg
import yaml

from generator import breaks
from generator import generate as generator
from pipeline import data_dictionary
from pipeline import evaluate as evaluator
from pipeline import export as exporter
from pipeline import load as loader
from pipeline.db import PROJECT_ROOT, get_connection, run_sql_file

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


def dq() -> None:
    """Run the data quality checks and print the latest results.

    Exits with code 1 if an ERROR check failed, so a scheduler or CI job
    stops here instead of building reports on bad data.
    """
    with get_connection() as conn:
        run_sql_file(conn, "40_dq_checks.sql")
        rows = conn.execute(
            """
            SELECT status, severity, layer, check_name, failed_rows
            FROM dq.check_results
            WHERE run_id = (SELECT max(run_id) FROM dq.check_results)
            ORDER BY layer, table_name, check_name
            """
        ).fetchall()

    for status, severity, layer, check_name, failed_rows in rows:
        print(f"  {status:<5} {severity:<6} {layer:<12} {check_name:<36} {failed_rows:>7,}")

    statuses = [row[0] for row in rows]
    print(f"{len(rows)} checks: {statuses.count('PASS')} passed, "
          f"{statuses.count('WARN')} warnings, {statuses.count('FAIL')} failed.")
    if "FAIL" in statuses:
        sys.exit(1)


def build_recon(conn: psycopg.Connection) -> None:
    """Write the tolerance from settings.yaml to the database, then run the recon SQL.

    SQL files cannot read YAML, so the one setting they need is stored in a
    one-row table. The number still lives in exactly one place: settings.yaml.
    """
    settings = yaml.safe_load((PROJECT_ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))
    conn.execute("DROP TABLE IF EXISTS recon.settings")
    conn.execute("CREATE TABLE recon.settings (tolerance_pln NUMERIC(18,2) NOT NULL)")
    conn.execute("COMMENT ON TABLE recon.settings IS 'Reconciliation settings copied from config/settings.yaml (one row).'")
    conn.execute("COMMENT ON COLUMN recon.settings.tolerance_pln IS "
                 "'Differences up to this amount in PLN count as MATCHED.'")
    conn.execute("INSERT INTO recon.settings VALUES (%s)", (settings["recon"]["tolerance_pln"],))
    run_sql_file(conn, "50_recon.sql")


def recon() -> None:
    """Run the reconciliation and print a summary by break type."""
    with get_connection() as conn:
        build_recon(conn)
        rows = conn.execute(
            """
            SELECT break_type, count(*), sum(diff_pln) FROM recon.loan_month GROUP BY break_type
            UNION ALL
            SELECT 'ORPHAN_GL', count(*), sum(amount_pln) FROM recon.orphan_gl
            ORDER BY 1
            """
        ).fetchall()
    print("Reconciliation Core vs GL (all months):")
    for break_type, count, diff in rows:
        print(f"  {break_type:<18} {count:>8,} items   diff {diff:>18,.2f} PLN")


def evaluate() -> None:
    """Compare the reconciliation with the ground truth and write the report."""
    with get_connection() as conn:
        result = evaluator.evaluate(conn)
    evaluator.write_report(result)
    print(result["scores"].to_string(index=False, float_format=lambda value: f"{value:.3f}"))
    print(f"Explained: {result['explained']['explained_pct']:.1f}% of the gross gap")
    print(f"Report written to {evaluator.REPORT_PATH}")


def export() -> None:
    """Build the mart tables and write them to Parquet and CSV files."""
    with get_connection() as conn:
        run_sql_file(conn, "60_marts.sql")
        counts = exporter.export_all(conn)
    print(f"Exported to {exporter.PARQUET_DIR} (parquet) and {exporter.CSV_DIR} (csv):")
    for name, count in counts.items():
        print(f"  {name:<20} {count:>8,} rows")


def docs() -> None:
    """Write the data dictionary from the table and column comments."""
    with get_connection() as conn:
        table_count = data_dictionary.write_dictionary(conn)
    print(f"{table_count} tables documented in {data_dictionary.DICTIONARY_PATH}")


def run_all() -> None:
    """The whole pipeline, from an empty database to the exported files."""
    steps = [check, generator.main, breaks.main, load, transform, dq, recon, evaluate, export, docs]
    for step in steps:
        print(f"\n=== {step.__module__.split('.')[-1]}.{step.__name__} ===")
        step()


def main() -> None:
    parser = argparse.ArgumentParser(description="Kestrel Bank pipeline runner")
    parser.add_argument("command", choices=["check", "generate", "load", "transform", "dq", "recon", "evaluate", "export", "docs", "all"], help="what to run")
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
    elif args.command == "dq":
        dq()
    elif args.command == "recon":
        recon()
    elif args.command == "evaluate":
        evaluate()
    elif args.command == "export":
        export()
    elif args.command == "docs":
        docs()
    elif args.command == "all":
        run_all()


if __name__ == "__main__":
    main()
