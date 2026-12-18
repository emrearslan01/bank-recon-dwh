-- 60_marts.sql
-- Mart layer: small, report-ready tables for the web app and Power BI.
--
-- Marts contain NO new business rules. Every number is an aggregation of
-- the dwh / recon / dq tables, so a mart can always be traced back.
-- Text labels (product, segment, ...) are stored directly, so a chart can
-- read one table without joins.

DROP TABLE IF EXISTS mart.portfolio_monthly, mart.dpd_distribution, mart.recon_summary,
                     mart.recon_waterfall, mart.recon_breaks, mart.recon_loan_history,
                     mart.dq_latest CASCADE;

-- ---------------------------------------------------------- portfolio_monthly
CREATE TABLE mart.portfolio_monthly AS
SELECT
    d.full_date                                             AS month_end,
    d.year_month,
    p.product,
    cu.segment,
    cy.currency,
    sum(f.outstanding_pln)                                  AS balance_pln,
    count(*)                                                AS loan_count,
    coalesce(sum(f.outstanding_pln) FILTER (WHERE f.is_npl), 0) AS npl_balance_pln,
    count(*) FILTER (WHERE f.is_npl)                        AS npl_loan_count,
    round(coalesce(sum(f.outstanding_pln) FILTER (WHERE f.is_npl), 0) / sum(f.outstanding_pln), 6) AS npl_ratio
FROM dwh.fact_loan_balance AS f
JOIN dwh.dim_date     AS d  USING (date_sk)
JOIN dwh.dim_product  AS p  USING (product_sk)
JOIN dwh.dim_customer AS cu USING (customer_sk)
JOIN dwh.dim_currency AS cy USING (currency_sk)
GROUP BY d.full_date, d.year_month, p.product, cu.segment, cy.currency;

ALTER TABLE mart.portfolio_monthly ADD PRIMARY KEY (month_end, product, segment, currency);

COMMENT ON TABLE  mart.portfolio_monthly                 IS 'Loan portfolio per month-end, product, customer segment and currency (Core Banking view).';
COMMENT ON COLUMN mart.portfolio_monthly.month_end       IS 'Month-end date.';
COMMENT ON COLUMN mart.portfolio_monthly.year_month      IS 'Month as text YYYY-MM.';
COMMENT ON COLUMN mart.portfolio_monthly.product         IS 'Loan product code.';
COMMENT ON COLUMN mart.portfolio_monthly.segment         IS 'Customer segment: RETAIL or SME.';
COMMENT ON COLUMN mart.portfolio_monthly.currency        IS 'Loan currency code.';
COMMENT ON COLUMN mart.portfolio_monthly.balance_pln     IS 'Outstanding balance in PLN.';
COMMENT ON COLUMN mart.portfolio_monthly.loan_count      IS 'Number of loans with a balance.';
COMMENT ON COLUMN mart.portfolio_monthly.npl_balance_pln IS 'Outstanding balance in PLN of non-performing loans (days past due > 90).';
COMMENT ON COLUMN mart.portfolio_monthly.npl_loan_count  IS 'Number of non-performing loans.';
COMMENT ON COLUMN mart.portfolio_monthly.npl_ratio       IS 'npl_balance_pln / balance_pln for this row. For a total, divide the SUMS; never average this column.';

-- ----------------------------------------------------------- dpd_distribution
CREATE TABLE mart.dpd_distribution AS
SELECT
    d.full_date                 AS month_end,
    d.year_month,
    f.dpd_bucket,
    CASE f.dpd_bucket WHEN '0' THEN 1 WHEN '1-30' THEN 2 WHEN '31-90' THEN 3 ELSE 4 END AS bucket_order,
    sum(f.outstanding_pln)      AS balance_pln,
    count(*)                    AS loan_count,
    -- window function over the aggregate: this bucket / all buckets of the month
    round(sum(f.outstanding_pln) / sum(sum(f.outstanding_pln)) OVER (PARTITION BY d.full_date), 6) AS balance_share
FROM dwh.fact_loan_balance AS f
JOIN dwh.dim_date AS d USING (date_sk)
GROUP BY d.full_date, d.year_month, f.dpd_bucket;

ALTER TABLE mart.dpd_distribution ADD PRIMARY KEY (month_end, dpd_bucket);

COMMENT ON TABLE  mart.dpd_distribution               IS 'Portfolio by days-past-due bucket per month-end.';
COMMENT ON COLUMN mart.dpd_distribution.month_end     IS 'Month-end date.';
COMMENT ON COLUMN mart.dpd_distribution.year_month    IS 'Month as text YYYY-MM.';
COMMENT ON COLUMN mart.dpd_distribution.dpd_bucket    IS 'Days-past-due bucket: 0, 1-30, 31-90 or 90+.';
COMMENT ON COLUMN mart.dpd_distribution.bucket_order  IS 'Sort order of the bucket (1 = not late ... 4 = 90+).';
COMMENT ON COLUMN mart.dpd_distribution.balance_pln   IS 'Outstanding balance in PLN in this bucket.';
COMMENT ON COLUMN mart.dpd_distribution.loan_count    IS 'Number of loans in this bucket.';
COMMENT ON COLUMN mart.dpd_distribution.balance_share IS 'Share of the month''s total balance that is in this bucket.';

-- --------------------------------------------------------------- recon_breaks
-- Break-level detail for drill-down: every loan-month outside the tolerance
-- plus every orphan GL entry. MATCHED rows are left out.
CREATE TABLE mart.recon_breaks AS
SELECT
    month_end,
    to_char(month_end, 'YYYY-MM') AS year_month,
    break_type,
    loan_id,
    NULL::text          AS entry_id,
    product,
    currency,
    core_balance_pln,
    gl_balance_pln,
    diff_pln,
    explanation
FROM recon.loan_month
WHERE break_type <> 'MATCHED'
UNION ALL
SELECT
    o.month_end,
    to_char(o.month_end, 'YYYY-MM'),
    o.break_type,
    NULL,
    o.entry_id,
    p.product,
    'PLN',
    0,
    o.amount_pln,
    o.amount_pln,
    format('GL entry %s on account %s names no loan ("%s").', o.entry_id, o.gl_account, o.description)
FROM recon.orphan_gl AS o
JOIN dwh.dim_product AS p USING (gl_account);

COMMENT ON TABLE  mart.recon_breaks                  IS 'Every Core-vs-GL break: loan-months outside the tolerance and orphan GL entries.';
COMMENT ON COLUMN mart.recon_breaks.month_end        IS 'Month-end date.';
COMMENT ON COLUMN mart.recon_breaks.year_month       IS 'Month as text YYYY-MM.';
COMMENT ON COLUMN mart.recon_breaks.break_type       IS 'Break type assigned by the reconciliation.';
COMMENT ON COLUMN mart.recon_breaks.loan_id          IS 'Loan; NULL for orphan GL entries.';
COMMENT ON COLUMN mart.recon_breaks.entry_id         IS 'GL entry id; filled only for orphan GL entries.';
COMMENT ON COLUMN mart.recon_breaks.product          IS 'Loan product (for orphans: the product of the GL account).';
COMMENT ON COLUMN mart.recon_breaks.currency         IS 'Loan currency (PLN for orphan entries).';
COMMENT ON COLUMN mart.recon_breaks.core_balance_pln IS 'Balance according to Core Banking in PLN.';
COMMENT ON COLUMN mart.recon_breaks.gl_balance_pln   IS 'Balance according to the General Ledger in PLN.';
COMMENT ON COLUMN mart.recon_breaks.diff_pln         IS 'GL minus Core in PLN.';
COMMENT ON COLUMN mart.recon_breaks.explanation      IS 'Reason for the difference in plain words.';

-- --------------------------------------------------------- recon_loan_history
-- Core vs GL over time for every loan that has at least one break
-- (the "click a loan" view in the app).
CREATE TABLE mart.recon_loan_history AS
SELECT
    lm.loan_id,
    lm.month_end,
    lm.core_balance_pln,
    lm.gl_balance_pln,
    lm.diff_pln,
    lm.break_type
FROM recon.loan_month AS lm
WHERE lm.loan_id IN (SELECT loan_id FROM recon.loan_month WHERE break_type <> 'MATCHED');

ALTER TABLE mart.recon_loan_history ADD PRIMARY KEY (loan_id, month_end);

COMMENT ON TABLE  mart.recon_loan_history                  IS 'Month-by-month Core and GL balance of every loan that has at least one break.';
COMMENT ON COLUMN mart.recon_loan_history.loan_id          IS 'Loan business key.';
COMMENT ON COLUMN mart.recon_loan_history.month_end        IS 'Month-end date.';
COMMENT ON COLUMN mart.recon_loan_history.core_balance_pln IS 'Balance according to Core Banking in PLN.';
COMMENT ON COLUMN mart.recon_loan_history.gl_balance_pln   IS 'Balance according to the General Ledger in PLN.';
COMMENT ON COLUMN mart.recon_loan_history.diff_pln         IS 'GL minus Core in PLN.';
COMMENT ON COLUMN mart.recon_loan_history.break_type       IS 'Break type of this month (MATCHED when the month is fine).';

-- -------------------------------------------------------------- recon_summary
-- One row per month. "Gap" has two meanings, both are shown:
--   net_gap_pln   = GL total - Core total      (what the two reports show)
--   gross_gap_pln = sum of |difference|        (the real amount to explain)
-- explained_pct is based on the gross gap; see docs/recon_evaluation.md.
CREATE TABLE mart.recon_summary AS
WITH totals AS (
    SELECT month_end,
           sum(amount_pln) FILTER (WHERE step_name = 'CORE_TOTAL') AS core_total_pln,
           sum(amount_pln) FILTER (WHERE step_name = 'GL_TOTAL')   AS gl_total_pln
    FROM recon.waterfall GROUP BY month_end
),
breaks AS (
    SELECT month_end,
           count(*)                                                    AS break_count,
           sum(abs(diff_pln))                                          AS gross_gap_pln,
           sum(abs(diff_pln)) FILTER (WHERE break_type <> 'UNEXPLAINED') AS explained_pln,
           coalesce(sum(abs(diff_pln)) FILTER (WHERE break_type = 'UNEXPLAINED'), 0) AS unexplained_pln
    FROM mart.recon_breaks GROUP BY month_end
)
SELECT
    t.month_end,
    to_char(t.month_end, 'YYYY-MM')           AS year_month,
    t.core_total_pln,
    t.gl_total_pln,
    t.gl_total_pln - t.core_total_pln         AS net_gap_pln,
    b.gross_gap_pln,
    b.explained_pln,
    b.unexplained_pln,
    round(100 * b.explained_pln / b.gross_gap_pln, 2) AS explained_pct,
    b.break_count
FROM totals AS t
JOIN breaks AS b USING (month_end);

ALTER TABLE mart.recon_summary ADD PRIMARY KEY (month_end);

COMMENT ON TABLE  mart.recon_summary                 IS 'Reconciliation result per month-end: totals, gap and how much of it is explained.';
COMMENT ON COLUMN mart.recon_summary.month_end       IS 'Month-end date.';
COMMENT ON COLUMN mart.recon_summary.year_month      IS 'Month as text YYYY-MM.';
COMMENT ON COLUMN mart.recon_summary.core_total_pln  IS 'Loan portfolio according to Core Banking in PLN.';
COMMENT ON COLUMN mart.recon_summary.gl_total_pln    IS 'Loan portfolio according to the General Ledger in PLN.';
COMMENT ON COLUMN mart.recon_summary.net_gap_pln     IS 'GL total minus Core total (differences of opposite sign cancel out).';
COMMENT ON COLUMN mart.recon_summary.gross_gap_pln   IS 'Sum of absolute differences of all breaks (nothing cancels out).';
COMMENT ON COLUMN mart.recon_summary.explained_pln   IS 'Part of the gross gap with a named break type.';
COMMENT ON COLUMN mart.recon_summary.unexplained_pln IS 'Part of the gross gap that no rule explains.';
COMMENT ON COLUMN mart.recon_summary.explained_pct   IS 'explained_pln / gross_gap_pln in percent.';
COMMENT ON COLUMN mart.recon_summary.break_count     IS 'Number of breaks (loan-months outside the tolerance plus orphan GL entries).';

-- ------------------------------------------------------------ recon_waterfall
CREATE TABLE mart.recon_waterfall AS
SELECT month_end, to_char(month_end, 'YYYY-MM') AS year_month, step_order, step_name, amount_pln, item_count
FROM recon.waterfall;

ALTER TABLE mart.recon_waterfall ADD PRIMARY KEY (month_end, step_order);

COMMENT ON TABLE  mart.recon_waterfall            IS 'Waterfall from the Core total to the GL total per month-end.';
COMMENT ON COLUMN mart.recon_waterfall.month_end  IS 'Month-end date.';
COMMENT ON COLUMN mart.recon_waterfall.year_month IS 'Month as text YYYY-MM.';
COMMENT ON COLUMN mart.recon_waterfall.step_order IS 'Position of the step (1 = Core total, 10 = GL total).';
COMMENT ON COLUMN mart.recon_waterfall.step_name  IS 'CORE_TOTAL, a break type, ROUNDING or GL_TOTAL.';
COMMENT ON COLUMN mart.recon_waterfall.amount_pln IS 'Total (first and last step) or contribution to the gap (steps in between).';
COMMENT ON COLUMN mart.recon_waterfall.item_count IS 'Number of loan-months or GL entries behind the amount.';

-- ------------------------------------------------------------------ dq_latest
CREATE TABLE mart.dq_latest AS
SELECT run_id, check_name, layer, table_name, severity, description, failed_rows, status, checked_at
FROM dq.check_results
WHERE run_id = (SELECT max(run_id) FROM dq.check_results);

ALTER TABLE mart.dq_latest ADD PRIMARY KEY (check_name);

COMMENT ON TABLE  mart.dq_latest             IS 'Data quality results of the latest check run.';
COMMENT ON COLUMN mart.dq_latest.run_id      IS 'Number of the check run.';
COMMENT ON COLUMN mart.dq_latest.check_name  IS 'Short unique name of the check.';
COMMENT ON COLUMN mart.dq_latest.layer       IS 'Pipeline layer the check looks at.';
COMMENT ON COLUMN mart.dq_latest.table_name  IS 'Main table the check looks at.';
COMMENT ON COLUMN mart.dq_latest.severity    IS 'ERROR = must be zero; WARN = informational finding.';
COMMENT ON COLUMN mart.dq_latest.description IS 'The rule in plain words.';
COMMENT ON COLUMN mart.dq_latest.failed_rows IS 'Number of rows that break the rule.';
COMMENT ON COLUMN mart.dq_latest.status      IS 'PASS, FAIL or WARN.';
COMMENT ON COLUMN mart.dq_latest.checked_at  IS 'Timestamp of the check run.';
