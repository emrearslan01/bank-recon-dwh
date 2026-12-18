-- 40_dq_checks.sql
-- Data quality checks. Results are stored in dq.check_results.
--
-- How every check works:
--   a SELECT counts the rows that BREAK a rule ("failed rows").
--   0 failed rows            -> status PASS
--   > 0 and severity ERROR   -> status FAIL  (the data cannot be trusted)
--   > 0 and severity WARN    -> status WARN  (worth knowing, not a blocker)
--
-- The table keeps history: every run gets a new run_id and old results stay.

CREATE TABLE IF NOT EXISTS dq.check_results (
    run_id       INTEGER     NOT NULL,
    check_name   TEXT        NOT NULL,
    layer        TEXT        NOT NULL,
    table_name   TEXT        NOT NULL,
    severity     TEXT        NOT NULL,
    description  TEXT        NOT NULL,
    failed_rows  BIGINT      NOT NULL,
    status       TEXT,
    checked_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (run_id, check_name)
);
COMMENT ON TABLE  dq.check_results             IS 'Result of every data quality check, one row per check per run.';
COMMENT ON COLUMN dq.check_results.run_id      IS 'Number of the check run (1, 2, 3, ...). The highest run_id is the latest run.';
COMMENT ON COLUMN dq.check_results.check_name  IS 'Short unique name of the check.';
COMMENT ON COLUMN dq.check_results.layer       IS 'Pipeline layer the check looks at: staging, dwh or cross-layer.';
COMMENT ON COLUMN dq.check_results.table_name  IS 'Main table the check looks at.';
COMMENT ON COLUMN dq.check_results.severity    IS 'ERROR = must be zero; WARN = informational finding.';
COMMENT ON COLUMN dq.check_results.description IS 'The rule in plain words.';
COMMENT ON COLUMN dq.check_results.failed_rows IS 'Number of rows that break the rule (0 = rule holds).';
COMMENT ON COLUMN dq.check_results.status      IS 'PASS, FAIL (ERROR check with failed rows) or WARN (WARN check with failed rows).';
COMMENT ON COLUMN dq.check_results.checked_at  IS 'Timestamp of the check run.';

-- The run_id of THIS run: one more than the highest stored run_id.
-- A temporary table is the plain-SQL way to keep a value for later statements.
CREATE TEMP TABLE dq_run ON COMMIT DROP AS
SELECT coalesce(max(run_id), 0) + 1 AS run_id FROM dq.check_results;

-- =========================================================== 1. NOT NULL keys
INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'loans_key_not_null', 'staging', 'core_loans', 'ERROR',
       'loan_id and customer_id are filled',
       (SELECT count(*) FROM staging.core_loans WHERE loan_id IS NULL OR customer_id IS NULL)
FROM dq_run;

INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'balances_key_not_null', 'staging', 'core_loan_balances', 'ERROR',
       'loan_id, snapshot_date and balance are filled',
       (SELECT count(*) FROM staging.core_loan_balances
        WHERE loan_id IS NULL OR snapshot_date IS NULL OR outstanding_orig_ccy IS NULL)
FROM dq_run;

INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'transactions_key_not_null', 'staging', 'core_transactions', 'ERROR',
       'txn_id, loan_id, txn_ts and amount are filled',
       (SELECT count(*) FROM staging.core_transactions
        WHERE txn_id IS NULL OR loan_id IS NULL OR txn_ts IS NULL OR amount_orig_ccy IS NULL)
FROM dq_run;

INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'gl_key_not_null', 'staging', 'gl_entries', 'ERROR',
       'entry_id, posting_date, gl_account and amount are filled',
       (SELECT count(*) FROM staging.gl_entries
        WHERE entry_id IS NULL OR posting_date IS NULL OR gl_account IS NULL OR amount_pln IS NULL)
FROM dq_run;

-- ============================================================== 2. Uniqueness
-- count(*) - count(DISTINCT key) = number of surplus rows.
INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'customers_unique', 'staging', 'core_customers', 'ERROR',
       'customer_id is unique',
       (SELECT count(*) - count(DISTINCT customer_id) FROM staging.core_customers)
FROM dq_run;

INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'loans_unique', 'staging', 'core_loans', 'ERROR',
       'loan_id is unique',
       (SELECT count(*) - count(DISTINCT loan_id) FROM staging.core_loans)
FROM dq_run;

INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'balances_grain_unique', 'staging', 'core_loan_balances', 'ERROR',
       'one row per loan per month-end',
       (SELECT count(*) - count(DISTINCT (loan_id, snapshot_date)) FROM staging.core_loan_balances)
FROM dq_run;

INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'transactions_unique', 'staging', 'core_transactions', 'ERROR',
       'txn_id is unique',
       (SELECT count(*) - count(DISTINCT txn_id) FROM staging.core_transactions)
FROM dq_run;

INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'gl_entries_unique', 'staging', 'gl_entries', 'ERROR',
       'entry_id is unique',
       (SELECT count(*) - count(DISTINCT entry_id) FROM staging.gl_entries)
FROM dq_run;

-- =================================================== 3. Referential integrity
-- LEFT JOIN + "IS NULL" finds rows whose parent does not exist.
INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'loans_have_customer', 'staging', 'core_loans', 'ERROR',
       'every loan belongs to an existing customer',
       (SELECT count(*) FROM staging.core_loans AS l
        LEFT JOIN staging.core_customers AS c USING (customer_id)
        WHERE c.customer_id IS NULL)
FROM dq_run;

INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'balances_have_loan', 'staging', 'core_loan_balances', 'ERROR',
       'every balance row belongs to an existing loan',
       (SELECT count(*) FROM staging.core_loan_balances AS b
        LEFT JOIN staging.core_loans AS l USING (loan_id)
        WHERE l.loan_id IS NULL)
FROM dq_run;

INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'transactions_have_loan', 'staging', 'core_transactions', 'ERROR',
       'every transaction belongs to an existing loan',
       (SELECT count(*) FROM staging.core_transactions AS t
        LEFT JOIN staging.core_loans AS l USING (loan_id)
        WHERE l.loan_id IS NULL)
FROM dq_run;

INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'gl_loan_ref_exists', 'staging', 'gl_entries', 'ERROR',
       'a filled loan_ref points to an existing loan',
       (SELECT count(*) FROM staging.gl_entries AS g
        LEFT JOIN staging.core_loans AS l ON l.loan_id = g.loan_ref
        WHERE g.loan_ref IS NOT NULL AND l.loan_id IS NULL)
FROM dq_run;

INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'fact_balance_keys_resolve', 'dwh', 'fact_loan_balance', 'ERROR',
       'every fact row joins to all five dimensions',
       (SELECT count(*) FROM dwh.fact_loan_balance AS f
        LEFT JOIN dwh.dim_date     AS d  USING (date_sk)
        LEFT JOIN dwh.dim_loan     AS l  USING (loan_sk)
        LEFT JOIN dwh.dim_customer AS cu USING (customer_sk)
        LEFT JOIN dwh.dim_product  AS p  USING (product_sk)
        LEFT JOIN dwh.dim_currency AS cy USING (currency_sk)
        WHERE d.date_sk IS NULL OR l.loan_sk IS NULL OR cu.customer_sk IS NULL
           OR p.product_sk IS NULL OR cy.currency_sk IS NULL)
FROM dq_run;

-- ============================================================ 4. Valid values
INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'loan_codes_valid', 'staging', 'core_loans', 'ERROR',
       'product, currency and status contain only known codes',
       (SELECT count(*) FROM staging.core_loans
        WHERE product  NOT IN ('MORTGAGE', 'CONSUMER', 'SME_LOAN')
           OR currency NOT IN ('PLN', 'EUR', 'CHF')
           OR status   NOT IN ('ACTIVE', 'CLOSED', 'WRITTEN_OFF'))
FROM dq_run;

INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'chf_only_mortgage', 'staging', 'core_loans', 'ERROR',
       'CHF loans exist only as mortgages (product rule)',
       (SELECT count(*) FROM staging.core_loans WHERE currency = 'CHF' AND product <> 'MORTGAGE')
FROM dq_run;

INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'write_off_date_consistent', 'staging', 'core_loans', 'ERROR',
       'write_off_date is filled exactly when status is WRITTEN_OFF',
       (SELECT count(*) FROM staging.core_loans
        WHERE (status = 'WRITTEN_OFF') <> (write_off_date IS NOT NULL))
FROM dq_run;

INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'balance_not_negative', 'dwh', 'fact_loan_balance', 'ERROR',
       'outstanding balance and days past due are not negative',
       (SELECT count(*) FROM dwh.fact_loan_balance WHERE outstanding_orig_ccy < 0 OR days_past_due < 0)
FROM dq_run;

INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'balance_not_above_principal', 'dwh', 'fact_loan_balance', 'ERROR',
       'outstanding balance is never higher than the amount lent',
       (SELECT count(*) FROM dwh.fact_loan_balance AS f
        JOIN dwh.dim_loan AS l USING (loan_sk)
        WHERE f.outstanding_orig_ccy > l.principal)
FROM dq_run;

INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'snapshot_is_month_end', 'dwh', 'fact_loan_balance', 'ERROR',
       'every balance snapshot is dated on a month-end',
       (SELECT count(*) FROM dwh.fact_loan_balance AS f
        JOIN dwh.dim_date AS d USING (date_sk)
        WHERE NOT d.is_month_end)
FROM dq_run;

INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'transaction_amount_positive', 'dwh', 'fact_transaction', 'ERROR',
       'transaction amounts are greater than zero',
       (SELECT count(*) FROM dwh.fact_transaction WHERE amount_orig_ccy <= 0)
FROM dq_run;

INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'gl_account_matches_product', 'staging', 'gl_entries', 'ERROR',
       'a loan is posted on the GL account of its product',
       (SELECT count(*) FROM staging.gl_entries AS g
        JOIN staging.core_loans AS l ON l.loan_id = g.loan_ref
        JOIN dwh.dim_product    AS p ON p.product = l.product
        WHERE g.gl_account <> p.gl_account)
FROM dq_run;

-- ================================================ 5. Consistency over time
-- DPD consistency: days past due can only fall sharply if the customer paid.
-- lag() reads the value of the PREVIOUS month-end of the same loan.
INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'dpd_drop_needs_repayment', 'dwh', 'fact_loan_balance', 'ERROR',
       'days past due falls by more than 31 only in a month with a repayment',
       (WITH with_previous AS (
            SELECT f.loan_sk, d.year_month, f.days_past_due,
                   lag(f.days_past_due) OVER (PARTITION BY f.loan_sk ORDER BY f.date_sk) AS previous_dpd
            FROM dwh.fact_loan_balance AS f
            JOIN dwh.dim_date AS d USING (date_sk)
        )
        SELECT count(*) FROM with_previous AS w
        WHERE w.previous_dpd - w.days_past_due > 31
          AND NOT EXISTS (
              SELECT 1 FROM dwh.fact_transaction AS t
              JOIN dwh.dim_date AS td USING (date_sk)
              WHERE t.loan_sk = w.loan_sk AND t.txn_type = 'REPAYMENT' AND td.year_month = w.year_month))
FROM dq_run;

-- Roll-forward: previous balance - repayments of the month = new balance.
INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'balance_roll_forward', 'dwh', 'fact_loan_balance', 'ERROR',
       'previous month-end balance minus repayments equals this month-end balance',
       (WITH with_previous AS (
            SELECT f.loan_sk, d.year_month, f.outstanding_orig_ccy,
                   lag(f.outstanding_orig_ccy) OVER (PARTITION BY f.loan_sk ORDER BY f.date_sk) AS previous_balance
            FROM dwh.fact_loan_balance AS f
            JOIN dwh.dim_date AS d USING (date_sk)
        ),
        repaid AS (
            SELECT t.loan_sk, td.year_month, sum(t.amount_orig_ccy) AS repaid
            FROM dwh.fact_transaction AS t
            JOIN dwh.dim_date AS td USING (date_sk)
            WHERE t.txn_type = 'REPAYMENT'
            GROUP BY t.loan_sk, td.year_month
        )
        SELECT count(*) FROM with_previous AS w
        LEFT JOIN repaid AS r USING (loan_sk, year_month)
        WHERE w.previous_balance IS NOT NULL
          AND w.previous_balance - coalesce(r.repaid, 0) <> w.outstanding_orig_ccy)
FROM dq_run;

-- ================================================================ 6. FX rates
INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'fx_rate_for_every_month_end', 'cross-layer', 'fx_rates', 'ERROR',
       'every EUR/CHF month-end has an NBP rate at most 7 days old',
       (SELECT count(*) FROM (
            SELECT DISTINCT b.snapshot_date, l.currency
            FROM staging.core_loan_balances AS b
            JOIN staging.core_loans AS l USING (loan_id)
            WHERE l.currency <> 'PLN'
        ) AS needed
        WHERE NOT EXISTS (
            SELECT 1 FROM staging.fx_rates AS r
            WHERE r.currency = needed.currency
              AND r.rate_date BETWEEN needed.snapshot_date - 7 AND needed.snapshot_date))
FROM dq_run;

INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'fx_rate_plausible', 'staging', 'fx_rates', 'ERROR',
       'EUR and CHF rates are between 3.5 and 5.5 PLN',
       (SELECT count(*) FROM staging.fx_rates WHERE mid_rate IS NULL OR mid_rate NOT BETWEEN 3.5 AND 5.5)
FROM dq_run;

INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'fx_rate_carried_forward', 'staging', 'fx_rates', 'WARN',
       'rates that are not published by NBP yet (last rate repeated)',
       (SELECT count(*) FROM staging.fx_rates WHERE source <> 'NBP')
FROM dq_run;

-- ===================================================== 7. Row counts by layer
-- Nothing may be lost or multiplied on the way src -> staging -> dwh.
INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'rowcount_loans', 'cross-layer', 'core_loans', 'ERROR',
       'same number of loans in src, staging and dwh',
       abs((SELECT count(*) FROM src.core_loans) - (SELECT count(*) FROM staging.core_loans))
     + abs((SELECT count(*) FROM staging.core_loans) - (SELECT count(*) FROM dwh.dim_loan))
FROM dq_run;

INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'rowcount_customers', 'cross-layer', 'core_customers', 'ERROR',
       'same number of customers in src, staging and dwh',
       abs((SELECT count(*) FROM src.core_customers) - (SELECT count(*) FROM staging.core_customers))
     + abs((SELECT count(*) FROM staging.core_customers) - (SELECT count(*) FROM dwh.dim_customer))
FROM dq_run;

INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'rowcount_balances', 'cross-layer', 'core_loan_balances', 'ERROR',
       'same number of balance rows in src, staging and dwh',
       abs((SELECT count(*) FROM src.core_loan_balances) - (SELECT count(*) FROM staging.core_loan_balances))
     + abs((SELECT count(*) FROM staging.core_loan_balances) - (SELECT count(*) FROM dwh.fact_loan_balance))
FROM dq_run;

INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'rowcount_transactions', 'cross-layer', 'core_transactions', 'ERROR',
       'same number of transactions in src, staging and dwh',
       abs((SELECT count(*) FROM src.core_transactions) - (SELECT count(*) FROM staging.core_transactions))
     + abs((SELECT count(*) FROM staging.core_transactions) - (SELECT count(*) FROM dwh.fact_transaction))
FROM dq_run;

INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'rowcount_gl_entries', 'cross-layer', 'gl_entries', 'ERROR',
       'same number of GL entries in src and staging; all entries with a loan reach the dwh',
       abs((SELECT count(*) FROM src.gl_entries) - (SELECT count(*) FROM staging.gl_entries))
     + abs((SELECT count(*) FROM staging.gl_entries WHERE loan_ref IS NOT NULL)
           - (SELECT coalesce(sum(entry_count), 0) FROM dwh.fact_gl_balance))
FROM dq_run;

-- ================================================= 8. GL findings (warnings)
-- These are real findings in the GL data. They do not stop the pipeline;
-- the reconciliation (next step) explains them.
INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'gl_entry_without_loan_ref', 'staging', 'gl_entries', 'WARN',
       'GL entries on loan accounts that name no loan',
       (SELECT count(*) FROM staging.gl_entries WHERE loan_ref IS NULL)
FROM dq_run;

INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'gl_multiple_entries_per_loan_month', 'dwh', 'fact_gl_balance', 'WARN',
       'loan-months with more than one GL entry (possible duplicate posting)',
       (SELECT count(*) FROM dwh.fact_gl_balance WHERE entry_count > 1)
FROM dq_run;

INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'gl_posting_not_on_month_end', 'staging', 'gl_entries', 'WARN',
       'GL balance entries posted on a day that is not a month-end',
       (SELECT count(*) FROM staging.gl_entries AS g
        JOIN dwh.dim_date AS d ON d.full_date = g.posting_date
        WHERE NOT d.is_month_end)
FROM dq_run;

-- ============================================================ Set the status
UPDATE dq.check_results
SET status = CASE
                 WHEN failed_rows = 0    THEN 'PASS'
                 WHEN severity = 'ERROR' THEN 'FAIL'
                 ELSE 'WARN'
             END
WHERE run_id = (SELECT run_id FROM dq_run);
