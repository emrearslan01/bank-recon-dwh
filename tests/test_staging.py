"""Tests for sql/20_staging.sql (Step 6). Needs PostgreSQL."""

import pytest

from pipeline import load as loader

# Expected data type of every staging column (as reported by PostgreSQL).
EXPECTED_TYPES = {
    "core_customers": {
        "customer_id": "text", "full_name": "text", "segment": "text", "city": "text",
        "onboarding_date": "date", "loaded_at": "timestamp with time zone",
    },
    "core_loans": {
        "loan_id": "text", "customer_id": "text", "product": "text", "currency": "text",
        "principal": "numeric", "interest_rate": "numeric", "start_date": "date",
        "maturity_date": "date", "status": "text", "write_off_date": "date",
        "loaded_at": "timestamp with time zone",
    },
    "core_loan_balances": {
        "loan_id": "text", "snapshot_date": "date", "outstanding_orig_ccy": "numeric",
        "days_past_due": "integer", "loaded_at": "timestamp with time zone",
    },
    "core_transactions": {
        "txn_id": "text", "loan_id": "text", "txn_ts": "timestamp without time zone",
        "txn_type": "text", "amount_orig_ccy": "numeric", "loaded_at": "timestamp with time zone",
    },
    "gl_entries": {
        "entry_id": "text", "posting_date": "date", "gl_account": "text", "loan_ref": "text",
        "amount_pln": "numeric", "description": "text", "loaded_at": "timestamp with time zone",
    },
    "fx_rates": {
        "rate_date": "date", "currency": "text", "mid_rate": "numeric", "source": "text",
        "loaded_at": "timestamp with time zone",
    },
}


def scalar(db, query: str):
    return db.execute(query).fetchone()[0]


@pytest.mark.parametrize("table", loader.TABLES)
def test_row_count_equals_src(db, table):
    assert scalar(db, f"SELECT count(*) FROM staging.{table}") == scalar(db, f"SELECT count(*) FROM src.{table}")


@pytest.mark.parametrize("table", loader.TABLES)
def test_column_types(db, table):
    rows = db.execute(
        "SELECT column_name, data_type FROM information_schema.columns "
        "WHERE table_schema = 'staging' AND table_name = %s",
        (table,),
    ).fetchall()
    assert dict(rows) == EXPECTED_TYPES[table]


def test_codes_are_standardised(db):
    def values(query):
        return {row[0] for row in db.execute(query)}

    assert values("SELECT DISTINCT segment FROM staging.core_customers") == {"RETAIL", "SME"}
    assert values("SELECT DISTINCT product FROM staging.core_loans") == {"MORTGAGE", "CONSUMER", "SME_LOAN"}
    assert values("SELECT DISTINCT currency FROM staging.core_loans") == {"PLN", "EUR", "CHF"}
    assert values("SELECT DISTINCT status FROM staging.core_loans") == {"ACTIVE", "CLOSED", "WRITTEN_OFF"}
    assert values("SELECT DISTINCT txn_type FROM staging.core_transactions") == {
        "DISBURSEMENT", "REPAYMENT", "FEE", "WRITE_OFF"}
    assert values("SELECT DISTINCT gl_account FROM staging.gl_entries") == {"14010", "14020", "14030"}


def test_totals_survive_the_type_conversion(db):
    """Casting text to numeric must not change any amount."""
    src_total = scalar(db, "SELECT sum(amount_pln::numeric) FROM src.gl_entries")
    staging_total = scalar(db, "SELECT sum(amount_pln) FROM staging.gl_entries")
    assert src_total == staging_total

    src_total = scalar(db, "SELECT sum(outstanding_orig_ccy::numeric) FROM src.core_loan_balances")
    staging_total = scalar(db, "SELECT sum(outstanding_orig_ccy) FROM staging.core_loan_balances")
    assert src_total == staging_total


def test_nulls_are_kept(db):
    # Orphan GL entries keep loan_ref NULL; loans that are not written off have no write_off_date.
    assert scalar(db, "SELECT count(*) FROM staging.gl_entries WHERE loan_ref IS NULL") == scalar(
        db, "SELECT count(*) FROM src.gl_entries WHERE loan_ref IS NULL")
    assert scalar(
        db, "SELECT count(*) FROM staging.core_loans WHERE (status = 'WRITTEN_OFF') <> (write_off_date IS NOT NULL)"
    ) == 0


def test_every_staging_column_has_a_comment(db):
    missing = db.execute(
        """
        SELECT c.table_name, c.column_name
        FROM information_schema.columns AS c
        WHERE c.table_schema = 'staging'
          AND col_description(format('%I.%I', c.table_schema, c.table_name)::regclass,
                              c.ordinal_position) IS NULL
        """
    ).fetchall()
    assert missing == []
