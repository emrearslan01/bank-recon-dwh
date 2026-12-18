-- 50_recon.sql
-- Reconciliation of Core Banking (fact_loan_balance) against the General
-- Ledger (fact_gl_balance), per loan and month-end.
--
--   diff = GL balance - Core balance      (positive = GL shows MORE than Core)
--
-- Output tables:
--   recon.loan_month  one row per loan x month-end, with a break_type
--   recon.orphan_gl   GL entries that name no loan
--   recon.waterfall   per month: Core total -> each break type -> GL total
--
-- The tolerance (1 PLN) is read from recon.settings, which the Python
-- runner fills from config/settings.yaml before this file runs.

DROP TABLE IF EXISTS recon.loan_month, recon.orphan_gl, recon.waterfall CASCADE;

-- ------------------------------------------------------------------ Step 1
-- Put Core and GL side by side.
-- FULL OUTER JOIN keeps rows that exist on only one side:
--   only in Core -> the GL columns are NULL   (balance not posted)
--   only in GL   -> the Core columns are NULL (GL carries a balance Core does not have)
CREATE TEMP TABLE recon_base ON COMMIT DROP AS
SELECT
    loan_sk,
    date_sk,
    core.outstanding_orig_ccy            AS core_orig_ccy,
    coalesce(core.outstanding_pln, 0)    AS core_balance_pln,
    coalesce(gl.gl_balance_pln, 0)       AS gl_balance_pln,
    coalesce(gl.entry_count, 0)          AS gl_entry_count,
    coalesce(gl.gl_balance_pln, 0) - coalesce(core.outstanding_pln, 0) AS diff_pln
FROM dwh.fact_loan_balance AS core
FULL OUTER JOIN dwh.fact_gl_balance AS gl USING (loan_sk, date_sk);

-- ------------------------------------------------------------------ Step 2
-- Helper for the FX rule: number the NBP business days 1, 2, 3, ... per
-- currency. "5 business days earlier" is then simply day_no - 5.
CREATE TEMP TABLE fx_days ON COMMIT DROP AS
SELECT currency, rate_date, mid_rate,
       row_number() OVER (PARTITION BY currency ORDER BY rate_date) AS day_no
FROM staging.fx_rates;

-- Helper for the cut-off rule: repayments made on the last calendar day of
-- a month (date_sk of the transaction = date_sk of the month-end).
CREATE TEMP TABLE last_day_repayments ON COMMIT DROP AS
SELECT t.loan_sk, t.date_sk, sum(t.amount_pln) AS repayment_pln
FROM dwh.fact_transaction AS t
JOIN dwh.dim_date AS d USING (date_sk)
WHERE t.txn_type = 'REPAYMENT' AND d.is_month_end
GROUP BY t.loan_sk, t.date_sk;

-- ------------------------------------------------------------------ Step 3
-- Classify every loan-month. The CASE checks the rules from top to bottom
-- and stops at the FIRST one that is true, so the order matters.
CREATE TABLE recon.loan_month AS
SELECT
    b.date_sk,
    b.loan_sk,
    d.full_date                 AS month_end,
    l.loan_id,
    l.product,
    l.currency,
    b.core_balance_pln,
    b.gl_balance_pln,
    b.diff_pln,
    b.gl_entry_count,
    CASE
        -- 1. Difference is within the tolerance: nothing to explain.
        WHEN abs(b.diff_pln) <= s.tolerance_pln
            THEN 'MATCHED'
        -- 2. Core has a balance, the GL has no entry at all.
        WHEN b.gl_entry_count = 0
            THEN 'MISSING_IN_GL'
        -- 3. More than one GL entry and the GL total is twice the Core balance.
        WHEN b.gl_entry_count > 1 AND abs(b.gl_balance_pln - 2 * b.core_balance_pln) <= s.tolerance_pln
            THEN 'DUPLICATE_POSTING'
        -- 4. Loan was written off in Core on or before this month-end, GL still carries it.
        WHEN l.status = 'WRITTEN_OFF' AND l.write_off_date <= d.full_date AND b.gl_balance_pln > 0
            THEN 'WRITE_OFF_TIMING'
        -- 5. FX loan: the GL amount equals the Core amount converted with the
        --    rate of another business day close to the month-end.
        WHEN fx.rate_date IS NOT NULL
            THEN 'FX_RATE_DATE'
        -- 6. The difference equals a repayment made on the last day of the month.
        WHEN abs(b.diff_pln - r.repayment_pln) <= s.tolerance_pln
            THEN 'CUT_OFF'
        -- 7. No rule fits.
        ELSE 'UNEXPLAINED'
    END                         AS break_type,
    CASE
        WHEN abs(b.diff_pln) <= s.tolerance_pln
            THEN 'Core and GL agree within the tolerance.'
        WHEN b.gl_entry_count = 0
            THEN 'Core balance has no GL entry for this month-end.'
        WHEN b.gl_entry_count > 1 AND abs(b.gl_balance_pln - 2 * b.core_balance_pln) <= s.tolerance_pln
            THEN format('GL has %s entries and the total is twice the Core balance.', b.gl_entry_count)
        WHEN l.status = 'WRITTEN_OFF' AND l.write_off_date <= d.full_date AND b.gl_balance_pln > 0
            THEN format('Written off in Core on %s, but the GL still carries the balance.', l.write_off_date)
        WHEN fx.rate_date IS NOT NULL
            THEN format('GL used the %s rate of %s (%s) instead of the month-end rate %s.',
                        l.currency, fx.rate_date, fx.mid_rate, fxd.fx_rate)
        WHEN abs(b.diff_pln - r.repayment_pln) <= s.tolerance_pln
            THEN format('Repayment of %s PLN on the last day of the month is not in the GL yet.', r.repayment_pln)
        ELSE 'No rule explains this difference.'
    END                         AS explanation
FROM recon_base AS b
CROSS JOIN recon.settings   AS s                 -- one row: the tolerance
JOIN dwh.dim_date           AS d  ON d.date_sk = b.date_sk
JOIN dwh.dim_loan           AS l  ON l.loan_sk = b.loan_sk
JOIN dwh.dim_currency       AS cy ON cy.currency = l.currency
-- the correct rate of this month-end and the business day it comes from
JOIN dwh.fx_rate_daily      AS fxd ON fxd.date_sk = b.date_sk AND fxd.currency_sk = cy.currency_sk
LEFT JOIN fx_days           AS correct_day ON correct_day.currency = l.currency
                                          AND correct_day.rate_date = fxd.rate_date
LEFT JOIN last_day_repayments AS r ON r.loan_sk = b.loan_sk AND r.date_sk = b.date_sk
-- FX rule: look for ONE other business day within +/- 5 business days whose
-- rate reproduces the GL amount. LATERAL runs this small search per row.
LEFT JOIN LATERAL (
    SELECT other.rate_date, other.mid_rate
    FROM fx_days AS other
    WHERE cy.is_foreign
      AND b.core_orig_ccy IS NOT NULL
      AND abs(b.diff_pln) > s.tolerance_pln
      AND other.currency = l.currency
      AND other.day_no BETWEEN correct_day.day_no - 5 AND correct_day.day_no + 5
      AND other.day_no <> correct_day.day_no
      AND abs(round(b.core_orig_ccy * other.mid_rate, 2) - b.gl_balance_pln) <= s.tolerance_pln
    ORDER BY abs(other.day_no - correct_day.day_no)     -- prefer the closest day
    LIMIT 1
) AS fx ON true;

ALTER TABLE recon.loan_month ADD PRIMARY KEY (loan_sk, date_sk);

COMMENT ON TABLE  recon.loan_month                  IS 'Core vs GL reconciliation. Grain: one loan x one month-end (every loan-month that exists in Core or in the GL).';
COMMENT ON COLUMN recon.loan_month.date_sk          IS 'Month-end (key of dim_date).';
COMMENT ON COLUMN recon.loan_month.loan_sk          IS 'Loan (key of dim_loan).';
COMMENT ON COLUMN recon.loan_month.month_end        IS 'Month-end date.';
COMMENT ON COLUMN recon.loan_month.loan_id          IS 'Loan business key.';
COMMENT ON COLUMN recon.loan_month.product          IS 'Loan product code.';
COMMENT ON COLUMN recon.loan_month.currency         IS 'Loan currency code.';
COMMENT ON COLUMN recon.loan_month.core_balance_pln IS 'Balance according to Core Banking in PLN (0 if Core has no row).';
COMMENT ON COLUMN recon.loan_month.gl_balance_pln   IS 'Balance according to the General Ledger in PLN (0 if the GL has no entry).';
COMMENT ON COLUMN recon.loan_month.diff_pln         IS 'gl_balance_pln - core_balance_pln. Positive = GL shows more than Core.';
COMMENT ON COLUMN recon.loan_month.gl_entry_count   IS 'Number of GL entries behind gl_balance_pln.';
COMMENT ON COLUMN recon.loan_month.break_type       IS 'MATCHED, MISSING_IN_GL, DUPLICATE_POSTING, WRITE_OFF_TIMING, FX_RATE_DATE, CUT_OFF or UNEXPLAINED.';
COMMENT ON COLUMN recon.loan_month.explanation      IS 'The reason for the difference in plain words.';

-- ------------------------------------------------------------------ Step 4
-- GL entries without a loan: they cannot be matched to anything in Core.
CREATE TABLE recon.orphan_gl AS
SELECT
    g.entry_id,
    d.date_sk,
    d.full_date        AS month_end,
    g.posting_date,
    g.gl_account,
    g.amount_pln,
    g.description,
    'ORPHAN_GL'::text  AS break_type
FROM staging.gl_entries AS g
JOIN dwh.dim_date AS d ON d.full_date = (date_trunc('month', g.posting_date) + interval '1 month - 1 day')::date
WHERE g.loan_ref IS NULL;

ALTER TABLE recon.orphan_gl ADD PRIMARY KEY (entry_id);

COMMENT ON TABLE  recon.orphan_gl              IS 'GL entries on loan accounts that name no loan. Grain: one GL entry.';
COMMENT ON COLUMN recon.orphan_gl.entry_id     IS 'GL entry identifier.';
COMMENT ON COLUMN recon.orphan_gl.date_sk      IS 'Month-end of the posting date (key of dim_date).';
COMMENT ON COLUMN recon.orphan_gl.month_end    IS 'Month-end of the posting date.';
COMMENT ON COLUMN recon.orphan_gl.posting_date IS 'Accounting date of the entry.';
COMMENT ON COLUMN recon.orphan_gl.gl_account   IS 'GL account the entry was posted on.';
COMMENT ON COLUMN recon.orphan_gl.amount_pln   IS 'Amount in PLN; the whole amount is a difference to Core.';
COMMENT ON COLUMN recon.orphan_gl.description  IS 'Free-text description from the GL.';
COMMENT ON COLUMN recon.orphan_gl.break_type   IS 'Always ORPHAN_GL.';

-- ------------------------------------------------------------------ Step 5
-- Waterfall per month:
--   CORE_TOTAL + (one step per break type) = GL_TOTAL
-- Every month gets every step, also when the amount is 0, so charts always
-- have the same bars. ROUNDING collects the tiny differences of MATCHED rows;
-- without it the waterfall would not close to the grosz.
CREATE TABLE recon.waterfall AS
WITH steps (step_order, step_name) AS (
    VALUES (1, 'CORE_TOTAL'),
           (2, 'MISSING_IN_GL'),
           (3, 'DUPLICATE_POSTING'),
           (4, 'WRITE_OFF_TIMING'),
           (5, 'FX_RATE_DATE'),
           (6, 'CUT_OFF'),
           (7, 'ORPHAN_GL'),
           (8, 'UNEXPLAINED'),
           (9, 'ROUNDING'),
           (10, 'GL_TOTAL')
),
amounts AS (
    -- Core total
    SELECT date_sk, 'CORE_TOTAL' AS step_name, sum(core_balance_pln) AS amount_pln,
           count(*) FILTER (WHERE core_balance_pln <> 0) AS item_count
    FROM recon.loan_month GROUP BY date_sk
    UNION ALL
    -- one step per break type; MATCHED rows are shown as ROUNDING
    SELECT date_sk,
           CASE WHEN break_type = 'MATCHED' THEN 'ROUNDING' ELSE break_type END,
           sum(diff_pln),
           count(*) FILTER (WHERE diff_pln <> 0)
    FROM recon.loan_month GROUP BY 1, 2
    UNION ALL
    SELECT date_sk, 'ORPHAN_GL', sum(amount_pln), count(*)
    FROM recon.orphan_gl GROUP BY date_sk
    UNION ALL
    -- GL total, taken independently from the GL entries (not from the recon
    -- tables), so the waterfall is a real control.
    SELECT d.date_sk, 'GL_TOTAL', sum(g.amount_pln), count(*)
    FROM staging.gl_entries AS g
    JOIN dwh.dim_date AS d ON d.full_date = (date_trunc('month', g.posting_date) + interval '1 month - 1 day')::date
    GROUP BY d.date_sk
)
SELECT
    m.date_sk,
    m.full_date                  AS month_end,
    st.step_order,
    st.step_name,
    coalesce(a.amount_pln, 0)    AS amount_pln,
    coalesce(a.item_count, 0)    AS item_count
FROM (SELECT date_sk, full_date FROM dwh.dim_date WHERE is_month_end) AS m
CROSS JOIN steps AS st
LEFT JOIN amounts AS a ON a.date_sk = m.date_sk AND a.step_name = st.step_name
ORDER BY m.date_sk, st.step_order;

ALTER TABLE recon.waterfall ADD PRIMARY KEY (date_sk, step_order);

COMMENT ON TABLE  recon.waterfall            IS 'Waterfall from the Core total to the GL total. Grain: one month-end x one step.';
COMMENT ON COLUMN recon.waterfall.date_sk    IS 'Month-end (key of dim_date).';
COMMENT ON COLUMN recon.waterfall.month_end  IS 'Month-end date.';
COMMENT ON COLUMN recon.waterfall.step_order IS 'Position of the step in the waterfall (1 = Core total, 10 = GL total).';
COMMENT ON COLUMN recon.waterfall.step_name  IS 'CORE_TOTAL, a break type, ROUNDING (differences within tolerance) or GL_TOTAL.';
COMMENT ON COLUMN recon.waterfall.amount_pln IS 'Total for CORE_TOTAL / GL_TOTAL; contribution to the gap (sum of differences) for the other steps.';
COMMENT ON COLUMN recon.waterfall.item_count IS 'Number of loan-months or GL entries behind the amount.';
