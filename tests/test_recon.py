"""Tests for sql/50_recon.sql (Step 9). Needs PostgreSQL.

These tests check the STRUCTURE of the reconciliation (it is complete and
it balances). How ACCURATE the classification is, is measured against the
ground truth in Step 10 (pipeline/evaluate.py).
"""

BREAK_TYPES = {"MATCHED", "MISSING_IN_GL", "DUPLICATE_POSTING", "WRITE_OFF_TIMING",
               "FX_RATE_DATE", "CUT_OFF", "UNEXPLAINED"}


def scalar(db, query: str):
    return db.execute(query).fetchone()[0]


def test_waterfall_balances_every_month(db):
    """Done-when criterion: Core + contributions = GL, exactly, for all 24 months."""
    rows = db.execute(
        """
        SELECT month_end,
               sum(amount_pln) FILTER (WHERE step_name <> 'GL_TOTAL') AS core_plus_steps,
               sum(amount_pln) FILTER (WHERE step_name =  'GL_TOTAL') AS gl_total
        FROM recon.waterfall GROUP BY month_end
        """
    ).fetchall()
    assert len(rows) == 24
    for month_end, core_plus_steps, gl_total in rows:
        assert core_plus_steps == gl_total, month_end   # NUMERIC: exact, no rounding slack


def test_waterfall_has_all_steps_every_month(db):
    assert scalar(db, "SELECT count(*) FROM recon.waterfall") == 24 * 10
    assert scalar(db, "SELECT count(DISTINCT step_name) FROM recon.waterfall") == 10


def test_waterfall_totals_match_the_facts(db):
    """CORE_TOTAL and GL_TOTAL must equal the totals of the source tables."""
    core = scalar(db, "SELECT sum(amount_pln) FROM recon.waterfall WHERE step_name = 'CORE_TOTAL'")
    gl = scalar(db, "SELECT sum(amount_pln) FROM recon.waterfall WHERE step_name = 'GL_TOTAL'")
    assert core == scalar(db, "SELECT sum(outstanding_pln) FROM dwh.fact_loan_balance")
    assert gl == scalar(db, "SELECT sum(amount_pln) FROM staging.gl_entries")


def test_every_loan_month_is_reconciled_once(db):
    """recon.loan_month = all loan-months in Core plus those only in the GL."""
    expected = scalar(
        db,
        """
        SELECT count(*) FROM (
            SELECT loan_sk, date_sk FROM dwh.fact_loan_balance
            UNION
            SELECT loan_sk, date_sk FROM dwh.fact_gl_balance
        ) AS both_sides
        """,
    )
    assert scalar(db, "SELECT count(*) FROM recon.loan_month") == expected


def test_break_type_is_always_set_and_known(db):
    found = {row[0] for row in db.execute("SELECT DISTINCT break_type FROM recon.loan_month")}
    assert found == BREAK_TYPES
    assert scalar(db, "SELECT count(*) FROM recon.loan_month WHERE explanation IS NULL") == 0


def test_diff_is_gl_minus_core(db):
    assert scalar(
        db, "SELECT count(*) FROM recon.loan_month WHERE diff_pln <> gl_balance_pln - core_balance_pln") == 0


def test_rules_hold_for_each_type(db):
    tolerance = scalar(db, "SELECT tolerance_pln FROM recon.settings")
    # MATCHED <=> difference within the tolerance
    assert scalar(
        db,
        f"SELECT count(*) FROM recon.loan_month WHERE (break_type = 'MATCHED') <> (abs(diff_pln) <= {tolerance})",
    ) == 0
    assert scalar(
        db, "SELECT count(*) FROM recon.loan_month WHERE break_type = 'MISSING_IN_GL' AND gl_entry_count <> 0") == 0
    assert scalar(
        db, "SELECT count(*) FROM recon.loan_month WHERE break_type = 'DUPLICATE_POSTING' AND gl_entry_count < 2") == 0
    assert scalar(
        db, "SELECT count(*) FROM recon.loan_month WHERE break_type = 'FX_RATE_DATE' AND currency = 'PLN'") == 0
    assert scalar(
        db, "SELECT count(*) FROM recon.loan_month WHERE break_type = 'WRITE_OFF_TIMING' AND core_balance_pln <> 0") == 0
    assert scalar(
        db, "SELECT count(*) FROM recon.loan_month WHERE break_type = 'CUT_OFF' AND diff_pln <= 0") == 0


def test_unexplained_is_not_zero(db):
    assert scalar(db, "SELECT count(*) FROM recon.loan_month WHERE break_type = 'UNEXPLAINED'") > 0


def test_orphan_gl(db):
    assert scalar(db, "SELECT count(*) FROM recon.orphan_gl") == scalar(
        db, "SELECT count(*) FROM staging.gl_entries WHERE loan_ref IS NULL")
    assert scalar(db, "SELECT count(DISTINCT month_end) FROM recon.orphan_gl") == 24


def test_recon_tables_have_comments(db):
    missing = db.execute(
        """
        SELECT c.table_name, c.column_name
        FROM information_schema.columns AS c
        WHERE c.table_schema = 'recon'
          AND col_description(format('%I.%I', c.table_schema, c.table_name)::regclass,
                              c.ordinal_position) IS NULL
        """
    ).fetchall()
    assert missing == []
