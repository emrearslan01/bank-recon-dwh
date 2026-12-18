"""Export the report tables to files.

Usage:
    python -m pipeline.run export

Writes every table in EXPORTS twice:
    app/public/data/<name>.parquet   read by the web app (DuckDB-WASM)
    powerbi/data/<name>.csv          imported into Power BI

Type handling for the files (the database keeps the exact types):
    NUMERIC   -> float   browsers and chart libraries work with floats
    integers  -> int32   a 64-bit integer becomes a BigInt in JavaScript,
                         which charts cannot plot
"""

from decimal import Decimal
from pathlib import Path

import pandas as pd
import psycopg

from pipeline.db import PROJECT_ROOT

PARQUET_DIR = PROJECT_ROOT / "app" / "public" / "data"
CSV_DIR = PROJECT_ROOT / "powerbi" / "data"

# file name -> (table, ORDER BY). A fixed order gives the same file on every run.
EXPORTS = {
    "portfolio_monthly":  ("mart.portfolio_monthly",  "month_end, product, segment, currency"),
    "dpd_distribution":   ("mart.dpd_distribution",   "month_end, bucket_order"),
    "recon_summary":      ("mart.recon_summary",      "month_end"),
    "recon_waterfall":    ("mart.recon_waterfall",    "month_end, step_order"),
    "recon_breaks":       ("mart.recon_breaks",       "month_end, break_type, loan_id, entry_id"),
    "recon_loan_history": ("mart.recon_loan_history", "loan_id, month_end"),
    "dq_latest":          ("mart.dq_latest",          "layer, table_name, check_name"),
    "fact_loan_balance":  ("dwh.fact_loan_balance",   "date_sk, loan_sk"),
    "dim_date":           ("dwh.dim_date",            "date_sk"),
    "dim_customer":       ("dwh.dim_customer",        "customer_sk"),
    "dim_product":        ("dwh.dim_product",         "product_sk"),
    "dim_currency":       ("dwh.dim_currency",        "currency_sk"),
    "dim_loan":           ("dwh.dim_loan",            "loan_sk"),
}


def read_table(conn: psycopg.Connection, table: str, order_by: str) -> pd.DataFrame:
    # Table names and ORDER BY come from the fixed EXPORTS dict above, never from user input.
    cursor = conn.execute(f"SELECT * FROM {table} ORDER BY {order_by}")
    columns = [column.name for column in cursor.description]
    return pd.DataFrame(cursor.fetchall(), columns=columns)


def simplify_types(frame: pd.DataFrame) -> pd.DataFrame:
    """Decimal -> float and int64 -> int32 (see the module docstring)."""
    for column in frame.columns:
        values = frame[column].dropna()
        if len(values) and isinstance(values.iloc[0], Decimal):
            frame[column] = frame[column].astype(float)
        elif pd.api.types.is_integer_dtype(frame[column]):
            frame[column] = frame[column].astype("int32")
    return frame


def export_all(conn: psycopg.Connection, parquet_dir: Path = PARQUET_DIR, csv_dir: Path = CSV_DIR) -> dict:
    """Write all exports. Returns {name: row count}."""
    parquet_dir.mkdir(parents=True, exist_ok=True)
    csv_dir.mkdir(parents=True, exist_ok=True)

    counts = {}
    for name, (table, order_by) in EXPORTS.items():
        frame = simplify_types(read_table(conn, table, order_by))
        frame.to_parquet(parquet_dir / f"{name}.parquet", index=False)
        frame.to_csv(csv_dir / f"{name}.csv", index=False, encoding="utf-8", lineterminator="\n")
        counts[name] = len(frame)
    return counts
