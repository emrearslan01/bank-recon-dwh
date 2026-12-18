"""Tests for sql/60_marts.sql and pipeline/export.py (Step 11). Needs PostgreSQL."""

import pandas as pd
import pytest

from pipeline import export as exporter


def scalar(db, query: str):
    return db.execute(query).fetchone()[0]


# ---- Marts tie back to the layers below ------------------------------------
def test_portfolio_monthly_totals_match_the_fact(db):
    assert scalar(db, "SELECT sum(balance_pln) FROM mart.portfolio_monthly") == scalar(
        db, "SELECT sum(outstanding_pln) FROM dwh.fact_loan_balance")
    assert scalar(db, "SELECT sum(loan_count) FROM mart.portfolio_monthly") == scalar(
        db, "SELECT count(*) FROM dwh.fact_loan_balance")
    assert scalar(db, "SELECT sum(npl_balance_pln) FROM mart.portfolio_monthly") == scalar(
        db, "SELECT sum(outstanding_pln) FROM dwh.fact_loan_balance WHERE is_npl")
    assert scalar(db, "SELECT count(DISTINCT month_end) FROM mart.portfolio_monthly") == 24


def test_dpd_distribution(db):
    assert scalar(db, "SELECT sum(balance_pln) FROM mart.dpd_distribution") == scalar(
        db, "SELECT sum(outstanding_pln) FROM dwh.fact_loan_balance")
    # The shares of the four buckets add up to 1 in every month.
    worst = scalar(
        db,
        "SELECT max(abs(total - 1)) FROM (SELECT sum(balance_share) AS total "
        "FROM mart.dpd_distribution GROUP BY month_end) AS m",
    )
    assert worst < 0.00001


def test_recon_summary(db):
    assert scalar(db, "SELECT count(*) FROM mart.recon_summary") == 24
    # net gap = GL - Core, and explained + unexplained = gross gap
    assert scalar(
        db,
        "SELECT count(*) FROM mart.recon_summary "
        "WHERE net_gap_pln <> gl_total_pln - core_total_pln OR explained_pln + unexplained_pln <> gross_gap_pln",
    ) == 0
    assert scalar(db, "SELECT sum(core_total_pln) FROM mart.recon_summary") == scalar(
        db, "SELECT sum(outstanding_pln) FROM dwh.fact_loan_balance")
    assert scalar(db, "SELECT sum(gl_total_pln) FROM mart.recon_summary") == scalar(
        db, "SELECT sum(amount_pln) FROM staging.gl_entries")
    # Overall explained share is the 85-95% from the evaluation.
    overall = scalar(db, "SELECT 100 * sum(explained_pln) / sum(gross_gap_pln) FROM mart.recon_summary")
    assert 85 <= overall <= 95


def test_recon_breaks(db):
    expected = scalar(db, "SELECT count(*) FROM recon.loan_month WHERE break_type <> 'MATCHED'") + scalar(
        db, "SELECT count(*) FROM recon.orphan_gl")
    assert scalar(db, "SELECT count(*) FROM mart.recon_breaks") == expected
    assert scalar(db, "SELECT count(*) FROM mart.recon_breaks WHERE break_type = 'MATCHED'") == 0
    # The net gap of a month = sum of its breaks + the rounding step.
    assert scalar(
        db,
        """
        SELECT count(*) FROM mart.recon_summary AS s
        WHERE s.net_gap_pln <> (SELECT sum(diff_pln) FROM mart.recon_breaks AS b WHERE b.month_end = s.month_end)
                             + (SELECT amount_pln FROM mart.recon_waterfall AS w
                                WHERE w.month_end = s.month_end AND w.step_name = 'ROUNDING')
        """,
    ) == 0


def test_recon_loan_history_covers_every_loan_with_a_break(db):
    assert scalar(db, "SELECT count(DISTINCT loan_id) FROM mart.recon_loan_history") == scalar(
        db, "SELECT count(DISTINCT loan_id) FROM mart.recon_breaks WHERE loan_id IS NOT NULL")


def test_dq_latest(db):
    assert scalar(db, "SELECT count(DISTINCT run_id) FROM mart.dq_latest") == 1
    assert scalar(db, "SELECT max(run_id) FROM mart.dq_latest") == scalar(
        db, "SELECT max(run_id) FROM dq.check_results")


def test_mart_tables_have_comments(db):
    missing = db.execute(
        """
        SELECT c.table_name, c.column_name
        FROM information_schema.columns AS c
        WHERE c.table_schema = 'mart'
          AND col_description(format('%I.%I', c.table_schema, c.table_name)::regclass,
                              c.ordinal_position) IS NULL
        """
    ).fetchall()
    assert missing == []


# ---- Export ----------------------------------------------------------------
@pytest.fixture(scope="module")
def exported(db, tmp_path_factory):
    parquet_dir = tmp_path_factory.mktemp("parquet")
    csv_dir = tmp_path_factory.mktemp("csv")
    counts = exporter.export_all(db, parquet_dir, csv_dir)
    return parquet_dir, csv_dir, counts


def test_every_export_is_written_in_both_formats(db, exported):
    parquet_dir, csv_dir, counts = exported
    assert set(counts) == set(exporter.EXPORTS)
    for name, (table, _) in exporter.EXPORTS.items():
        rows_in_db = scalar(db, f"SELECT count(*) FROM {table}")
        assert len(pd.read_parquet(parquet_dir / f"{name}.parquet")) == rows_in_db
        assert len(pd.read_csv(csv_dir / f"{name}.csv")) == rows_in_db


def test_parquet_types_are_browser_friendly(exported):
    parquet_dir, _, _ = exported
    fact = pd.read_parquet(parquet_dir / "fact_loan_balance.parquet")
    assert str(fact["outstanding_pln"].dtype) == "float64"   # NUMERIC -> float
    assert str(fact["loan_sk"].dtype) == "int32"             # no 64-bit integers (BigInt in JavaScript)
    assert str(fact["is_npl"].dtype) == "bool"


def test_export_keeps_the_totals(db, exported):
    parquet_dir, _, _ = exported
    fact = pd.read_parquet(parquet_dir / "fact_loan_balance.parquet")
    in_db = float(scalar(db, "SELECT sum(outstanding_pln) FROM dwh.fact_loan_balance"))
    assert fact["outstanding_pln"].sum() == pytest.approx(in_db, rel=1e-12)
