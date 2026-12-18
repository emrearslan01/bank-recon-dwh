"""Tests for the star schema: sql/30_dwh_dimensions.sql and sql/31_dwh_facts.sql (Step 7).

Needs PostgreSQL.
"""

import pytest

DIMENSIONS = {            # table -> business key that must be unique
    "dim_date": "full_date",
    "dim_customer": "customer_id",
    "dim_product": "product",
    "dim_currency": "currency",
    "dim_loan": "loan_id",
}
FACT_GRAIN = {            # table -> columns that define one row
    "fact_loan_balance": "loan_sk, date_sk",
    "fact_transaction": "txn_id",
    "fact_gl_balance": "loan_sk, date_sk",
}
FOREIGN_KEYS = [          # (fact, key column, dimension)
    ("fact_loan_balance", "date_sk", "dim_date"),
    ("fact_loan_balance", "loan_sk", "dim_loan"),
    ("fact_loan_balance", "customer_sk", "dim_customer"),
    ("fact_loan_balance", "product_sk", "dim_product"),
    ("fact_loan_balance", "currency_sk", "dim_currency"),
    ("fact_transaction", "date_sk", "dim_date"),
    ("fact_transaction", "loan_sk", "dim_loan"),
    ("fact_transaction", "customer_sk", "dim_customer"),
    ("fact_transaction", "product_sk", "dim_product"),
    ("fact_transaction", "currency_sk", "dim_currency"),
    ("fact_gl_balance", "date_sk", "dim_date"),
    ("fact_gl_balance", "loan_sk", "dim_loan"),
    ("fact_gl_balance", "product_sk", "dim_product"),
]


def scalar(db, query: str):
    return db.execute(query).fetchone()[0]


# ---- Grain ----------------------------------------------------------------
@pytest.mark.parametrize("table, key", DIMENSIONS.items())
def test_dimension_business_key_is_unique(db, table, key):
    assert scalar(db, f"SELECT count(*) - count(DISTINCT {key}) FROM dwh.{table}") == 0


@pytest.mark.parametrize("table, grain", FACT_GRAIN.items())
def test_fact_grain_is_unique(db, table, grain):
    duplicates = scalar(
        db, f"SELECT count(*) FROM (SELECT 1 FROM dwh.{table} GROUP BY {grain} HAVING count(*) > 1) AS d")
    assert duplicates == 0


# ---- Referential integrity ------------------------------------------------
@pytest.mark.parametrize("fact, key, dimension", FOREIGN_KEYS)
def test_fact_keys_exist_in_dimension(db, fact, key, dimension):
    orphans = scalar(
        db,
        f"SELECT count(*) FROM dwh.{fact} AS f "
        f"LEFT JOIN dwh.{dimension} AS d USING ({key}) WHERE d.{key} IS NULL",
    )
    assert orphans == 0


def test_foreign_key_constraints_are_declared(db):
    """The database itself enforces the 13 fact -> dimension relationships (+2 on fx_rate_daily)."""
    count = scalar(
        db,
        "SELECT count(*) FROM information_schema.table_constraints "
        "WHERE table_schema = 'dwh' AND constraint_type = 'FOREIGN KEY'",
    )
    assert count == len(FOREIGN_KEYS) + 2


# ---- No rows lost or multiplied by the joins -------------------------------
def test_row_counts_match_staging(db):
    assert scalar(db, "SELECT count(*) FROM dwh.dim_customer") == scalar(db, "SELECT count(*) FROM staging.core_customers")
    assert scalar(db, "SELECT count(*) FROM dwh.dim_loan") == scalar(db, "SELECT count(*) FROM staging.core_loans")
    assert scalar(db, "SELECT count(*) FROM dwh.fact_loan_balance") == scalar(
        db, "SELECT count(*) FROM staging.core_loan_balances")
    assert scalar(db, "SELECT count(*) FROM dwh.fact_transaction") == scalar(
        db, "SELECT count(*) FROM staging.core_transactions")


def test_gl_fact_keeps_every_entry_with_a_loan(db):
    """GL entries are aggregated, so compare entry counts and totals, not rows."""
    staging = db.execute(
        "SELECT count(*), sum(amount_pln) FROM staging.gl_entries WHERE loan_ref IS NOT NULL").fetchone()
    fact = db.execute("SELECT sum(entry_count), sum(gl_balance_pln) FROM dwh.fact_gl_balance").fetchone()
    assert tuple(fact) == tuple(staging)


# ---- Dimension content ----------------------------------------------------
def test_dim_date(db):
    assert scalar(db, "SELECT count(*) FROM dwh.dim_date") == 730          # 2025 + 2026
    assert scalar(db, "SELECT count(*) FROM dwh.dim_date WHERE is_month_end") == 24
    assert scalar(db, "SELECT count(*) FROM dwh.dim_date WHERE is_business_day AND day_of_week > 5") == 0
    assert scalar(db, "SELECT is_business_day FROM dwh.dim_date WHERE full_date = '2025-01-06'") is False  # Epiphany


def test_fx_rate_daily(db):
    # Every day x currency has a rate; PLN is always 1.
    assert scalar(db, "SELECT count(*) FROM dwh.fx_rate_daily") == 730 * 3
    assert scalar(
        db,
        "SELECT count(*) FROM dwh.fx_rate_daily JOIN dwh.dim_currency USING (currency_sk) "
        "WHERE currency = 'PLN' AND fx_rate <> 1",
    ) == 0
    # Saturday 2025-05-31 uses the rate of Friday 2025-05-30.
    assert str(scalar(db, "SELECT max(rate_date) FROM dwh.fx_rate_daily WHERE date_sk = 20250531")) == "2025-05-30"


# ---- Measures -------------------------------------------------------------
def test_balance_measures(db):
    wrong_pln = scalar(
        db, "SELECT count(*) FROM dwh.fact_loan_balance WHERE outstanding_pln <> round(outstanding_orig_ccy * fx_rate, 2)")
    wrong_npl = scalar(db, "SELECT count(*) FROM dwh.fact_loan_balance WHERE is_npl <> (days_past_due > 90)")
    wrong_bucket = scalar(
        db,
        """
        SELECT count(*) FROM dwh.fact_loan_balance
        WHERE NOT (   (dpd_bucket = '0'     AND days_past_due = 0)
                   OR (dpd_bucket = '1-30'  AND days_past_due BETWEEN 1 AND 30)
                   OR (dpd_bucket = '31-90' AND days_past_due BETWEEN 31 AND 90)
                   OR (dpd_bucket = '90+'   AND days_past_due > 90))
        """,
    )
    assert (wrong_pln, wrong_npl, wrong_bucket) == (0, 0, 0)


def test_npl_ratio_in_dwh(db):
    ratios = db.execute(
        """
        SELECT sum(outstanding_pln) FILTER (WHERE is_npl) / sum(outstanding_pln)
        FROM dwh.fact_loan_balance GROUP BY date_sk
        """
    ).fetchall()
    assert len(ratios) == 24
    assert all(0.03 <= ratio[0] <= 0.06 for ratio in ratios)


# ---- Documentation --------------------------------------------------------
def test_every_dwh_table_and_column_has_a_comment(db):
    columns = db.execute(
        """
        SELECT c.table_name, c.column_name
        FROM information_schema.columns AS c
        WHERE c.table_schema = 'dwh'
          AND col_description(format('%I.%I', c.table_schema, c.table_name)::regclass,
                              c.ordinal_position) IS NULL
        """
    ).fetchall()
    tables = db.execute(
        """
        SELECT table_name FROM information_schema.tables
        WHERE table_schema = 'dwh'
          AND obj_description(format('%I.%I', table_schema, table_name)::regclass) IS NULL
        """
    ).fetchall()
    assert columns == [] and tables == []
