"""Tests for sql/40_dq_checks.sql (Step 8). Needs PostgreSQL."""

import pytest

from pipeline.db import SQL_DIR

DQ_SQL = (SQL_DIR / "40_dq_checks.sql").read_text(encoding="utf-8")


def latest(db) -> dict:
    """Latest run as {check_name: (severity, failed_rows, status)}."""
    rows = db.execute(
        "SELECT check_name, severity, failed_rows, status FROM dq.check_results "
        "WHERE run_id = (SELECT max(run_id) FROM dq.check_results)"
    ).fetchall()
    return {name: (severity, failed, status) for name, severity, failed, status in rows}


def test_results_are_populated(db):
    results = latest(db)
    assert len(results) >= 30
    assert all(status in ("PASS", "WARN", "FAIL") for _, _, status in results.values())


def test_all_error_checks_pass(db):
    """The generated data is clean on the Core side: no ERROR check may fail."""
    failed = {name: r for name, r in latest(db).items() if r[2] == "FAIL"}
    assert failed == {}


def test_expected_warnings(db):
    """The GL breaks from Step 4 must show up as warnings."""
    results = latest(db)
    orphans = db.execute("SELECT count(*) FROM staging.gl_entries WHERE loan_ref IS NULL").fetchone()[0]
    assert results["gl_entry_without_loan_ref"] == ("WARN", orphans, "WARN")
    assert results["gl_multiple_entries_per_loan_month"][2] == "WARN"
    assert results["gl_multiple_entries_per_loan_month"][1] > 0


def test_status_follows_the_rule(db):
    for severity, failed_rows, status in latest(db).values():
        if failed_rows == 0:
            assert status == "PASS"
        else:
            assert status == ("FAIL" if severity == "ERROR" else "WARN")


def test_every_run_gets_a_new_run_id(db):
    before = db.execute("SELECT max(run_id) FROM dq.check_results").fetchone()[0]
    db.execute(DQ_SQL)
    after = db.execute("SELECT max(run_id) FROM dq.check_results").fetchone()[0]
    db.rollback()   # do not keep this extra run
    assert after == before + 1


# ---- Negative tests: break the data on purpose, the check must notice ------
# Each case runs inside a transaction that is rolled back, so the database
# is unchanged afterwards.
CORRUPTIONS = [
    ("balance_not_negative",
     "UPDATE dwh.fact_loan_balance SET outstanding_orig_ccy = -1 "
     "WHERE (loan_sk, date_sk) = (SELECT loan_sk, date_sk FROM dwh.fact_loan_balance LIMIT 1)"),
    ("loans_unique",
     "INSERT INTO staging.core_loans SELECT * FROM staging.core_loans LIMIT 1"),
    ("loans_have_customer",
     "DELETE FROM staging.core_customers "
     "WHERE customer_id = (SELECT customer_id FROM staging.core_loans LIMIT 1)"),
    ("loan_codes_valid",
     "UPDATE staging.core_loans SET currency = 'USD' "
     "WHERE loan_id = (SELECT loan_id FROM staging.core_loans LIMIT 1)"),
    ("fx_rate_for_every_month_end",
     "DELETE FROM staging.fx_rates WHERE rate_date BETWEEN '2025-06-20' AND '2025-06-30'"),
    ("balance_roll_forward",
     "DELETE FROM dwh.fact_transaction WHERE txn_id = "
     "(SELECT txn_id FROM dwh.fact_transaction WHERE txn_type = 'REPAYMENT' AND date_sk > 20250201 LIMIT 1)"),
    ("dpd_drop_needs_repayment",
     "UPDATE dwh.fact_loan_balance SET days_past_due = 0 "
     "WHERE (loan_sk, date_sk) = (SELECT loan_sk, max(date_sk) FROM dwh.fact_loan_balance "
     "                            WHERE days_past_due > 150 GROUP BY loan_sk LIMIT 1)"),
    ("rowcount_balances",
     "DELETE FROM dwh.fact_loan_balance "
     "WHERE (loan_sk, date_sk) = (SELECT loan_sk, date_sk FROM dwh.fact_loan_balance LIMIT 1)"),
]


@pytest.mark.parametrize("check_name, corruption", CORRUPTIONS)
def test_check_detects_bad_data(db, check_name, corruption):
    try:
        db.execute(corruption)
        db.execute(DQ_SQL)
        severity, failed_rows, status = latest(db)[check_name]
    finally:
        db.rollback()
    assert failed_rows > 0
    assert status == "FAIL"
