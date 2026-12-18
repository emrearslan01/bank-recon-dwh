-- 31_dwh_facts.sql
-- Star schema, part 2: the facts (the numbers).
--
-- For every fact the GRAIN is stated first: what exactly is one row?
-- The primary key enforces the grain, and foreign keys guarantee that every
-- fact row points to an existing dimension row.

-- ---------------------------------------------------------- fact_loan_balance
-- GRAIN: one loan x one month-end (Core Banking side).
CREATE TABLE dwh.fact_loan_balance (
    date_sk               INTEGER       NOT NULL REFERENCES dwh.dim_date (date_sk),
    loan_sk               INTEGER       NOT NULL REFERENCES dwh.dim_loan (loan_sk),
    customer_sk           INTEGER       NOT NULL REFERENCES dwh.dim_customer (customer_sk),
    product_sk            INTEGER       NOT NULL REFERENCES dwh.dim_product (product_sk),
    currency_sk           INTEGER       NOT NULL REFERENCES dwh.dim_currency (currency_sk),
    outstanding_orig_ccy  NUMERIC(18,2) NOT NULL,
    fx_rate               NUMERIC(8,4)  NOT NULL,
    outstanding_pln       NUMERIC(18,2) NOT NULL,
    days_past_due         INTEGER       NOT NULL,
    dpd_bucket            TEXT          NOT NULL,
    is_npl                BOOLEAN       NOT NULL,
    PRIMARY KEY (loan_sk, date_sk)
);
INSERT INTO dwh.fact_loan_balance
SELECT
    d.date_sk,
    l.loan_sk,
    cu.customer_sk,
    p.product_sk,
    cy.currency_sk,
    b.outstanding_orig_ccy,
    fx.fx_rate,
    round(b.outstanding_orig_ccy * fx.fx_rate, 2),
    b.days_past_due,
    CASE
        WHEN b.days_past_due = 0   THEN '0'
        WHEN b.days_past_due <= 30 THEN '1-30'
        WHEN b.days_past_due <= 90 THEN '31-90'
        ELSE '90+'
    END,
    b.days_past_due > 90          -- the bank's NPL definition: more than 90 days past due
FROM staging.core_loan_balances AS b
JOIN dwh.dim_date      AS d  ON d.full_date    = b.snapshot_date
JOIN dwh.dim_loan      AS l  ON l.loan_id      = b.loan_id
JOIN dwh.dim_customer  AS cu ON cu.customer_id = l.customer_id
JOIN dwh.dim_product   AS p  ON p.product      = l.product
JOIN dwh.dim_currency  AS cy ON cy.currency    = l.currency
JOIN dwh.fx_rate_daily AS fx ON fx.date_sk = d.date_sk AND fx.currency_sk = cy.currency_sk;

COMMENT ON TABLE  dwh.fact_loan_balance                      IS 'Core Banking loan balances. Grain: one loan x one month-end.';
COMMENT ON COLUMN dwh.fact_loan_balance.date_sk              IS 'Month-end date (key of dim_date).';
COMMENT ON COLUMN dwh.fact_loan_balance.loan_sk              IS 'Loan (key of dim_loan).';
COMMENT ON COLUMN dwh.fact_loan_balance.customer_sk          IS 'Borrower (key of dim_customer).';
COMMENT ON COLUMN dwh.fact_loan_balance.product_sk           IS 'Loan product (key of dim_product).';
COMMENT ON COLUMN dwh.fact_loan_balance.currency_sk          IS 'Loan currency (key of dim_currency).';
COMMENT ON COLUMN dwh.fact_loan_balance.outstanding_orig_ccy IS 'Outstanding principal in the loan currency.';
COMMENT ON COLUMN dwh.fact_loan_balance.fx_rate              IS 'NBP mid rate valid at the month-end (1 for PLN).';
COMMENT ON COLUMN dwh.fact_loan_balance.outstanding_pln      IS 'Outstanding principal in PLN = outstanding_orig_ccy x fx_rate. The trusted portfolio balance.';
COMMENT ON COLUMN dwh.fact_loan_balance.days_past_due        IS 'Days since the oldest unpaid instalment was due (0 = not late).';
COMMENT ON COLUMN dwh.fact_loan_balance.dpd_bucket           IS 'Days-past-due bucket: 0, 1-30, 31-90 or 90+.';
COMMENT ON COLUMN dwh.fact_loan_balance.is_npl               IS 'True when the loan is non-performing (days_past_due > 90).';

-- ----------------------------------------------------------- fact_transaction
-- GRAIN: one transaction.
CREATE TABLE dwh.fact_transaction (
    txn_id           TEXT          PRIMARY KEY,
    date_sk          INTEGER       NOT NULL REFERENCES dwh.dim_date (date_sk),
    loan_sk          INTEGER       NOT NULL REFERENCES dwh.dim_loan (loan_sk),
    customer_sk      INTEGER       NOT NULL REFERENCES dwh.dim_customer (customer_sk),
    product_sk       INTEGER       NOT NULL REFERENCES dwh.dim_product (product_sk),
    currency_sk      INTEGER       NOT NULL REFERENCES dwh.dim_currency (currency_sk),
    txn_ts           TIMESTAMP     NOT NULL,
    txn_type         TEXT          NOT NULL,
    amount_orig_ccy  NUMERIC(18,2) NOT NULL,
    fx_rate          NUMERIC(8,4)  NOT NULL,
    amount_pln       NUMERIC(18,2) NOT NULL
);
INSERT INTO dwh.fact_transaction
SELECT
    t.txn_id,
    d.date_sk,
    l.loan_sk,
    cu.customer_sk,
    p.product_sk,
    cy.currency_sk,
    t.txn_ts,
    t.txn_type,
    t.amount_orig_ccy,
    fx.fx_rate,
    round(t.amount_orig_ccy * fx.fx_rate, 2)
FROM staging.core_transactions AS t
JOIN dwh.dim_date      AS d  ON d.full_date    = t.txn_ts::date
JOIN dwh.dim_loan      AS l  ON l.loan_id      = t.loan_id
JOIN dwh.dim_customer  AS cu ON cu.customer_id = l.customer_id
JOIN dwh.dim_product   AS p  ON p.product      = l.product
JOIN dwh.dim_currency  AS cy ON cy.currency    = l.currency
JOIN dwh.fx_rate_daily AS fx ON fx.date_sk = d.date_sk AND fx.currency_sk = cy.currency_sk;

COMMENT ON TABLE  dwh.fact_transaction                 IS 'Core Banking loan transactions. Grain: one transaction.';
COMMENT ON COLUMN dwh.fact_transaction.txn_id          IS 'Transaction identifier from Core Banking (degenerate dimension).';
COMMENT ON COLUMN dwh.fact_transaction.date_sk         IS 'Transaction date (key of dim_date).';
COMMENT ON COLUMN dwh.fact_transaction.loan_sk         IS 'Loan (key of dim_loan).';
COMMENT ON COLUMN dwh.fact_transaction.customer_sk     IS 'Borrower (key of dim_customer).';
COMMENT ON COLUMN dwh.fact_transaction.product_sk      IS 'Loan product (key of dim_product).';
COMMENT ON COLUMN dwh.fact_transaction.currency_sk     IS 'Loan currency (key of dim_currency).';
COMMENT ON COLUMN dwh.fact_transaction.txn_ts          IS 'Transaction timestamp.';
COMMENT ON COLUMN dwh.fact_transaction.txn_type        IS 'DISBURSEMENT, REPAYMENT, FEE or WRITE_OFF.';
COMMENT ON COLUMN dwh.fact_transaction.amount_orig_ccy IS 'Amount in the loan currency (always positive; the type gives the direction).';
COMMENT ON COLUMN dwh.fact_transaction.fx_rate         IS 'NBP mid rate valid on the transaction date (1 for PLN).';
COMMENT ON COLUMN dwh.fact_transaction.amount_pln      IS 'Amount in PLN = amount_orig_ccy x fx_rate.';

-- ------------------------------------------------------------ fact_gl_balance
-- GRAIN: one loan_ref x one month-end (General Ledger side).
-- GL entries are summed per loan and month. entry_count is kept because
-- "two entries where one is expected" is a signal for duplicate postings.
-- Entries WITHOUT a loan_ref cannot be attached to a loan; they are handled
-- by the reconciliation as orphan entries (recon.orphan_gl).
CREATE TABLE dwh.fact_gl_balance (
    date_sk         INTEGER       NOT NULL REFERENCES dwh.dim_date (date_sk),
    loan_sk         INTEGER       NOT NULL REFERENCES dwh.dim_loan (loan_sk),
    product_sk      INTEGER       NOT NULL REFERENCES dwh.dim_product (product_sk),
    gl_balance_pln  NUMERIC(18,2) NOT NULL,
    entry_count     INTEGER       NOT NULL,
    PRIMARY KEY (loan_sk, date_sk)
);
INSERT INTO dwh.fact_gl_balance
SELECT
    d.date_sk,
    l.loan_sk,
    min(p.product_sk),          -- a loan is posted to one account, so min() just picks it
    sum(g.amount_pln),
    count(*)
FROM staging.gl_entries AS g
-- month-end of the posting date: first day of next month minus one day
JOIN dwh.dim_date    AS d ON d.full_date = (date_trunc('month', g.posting_date) + interval '1 month - 1 day')::date
JOIN dwh.dim_loan    AS l ON l.loan_id   = g.loan_ref
JOIN dwh.dim_product AS p ON p.gl_account = g.gl_account
WHERE g.loan_ref IS NOT NULL
GROUP BY d.date_sk, l.loan_sk;

COMMENT ON TABLE  dwh.fact_gl_balance                IS 'General Ledger loan balances. Grain: one loan_ref x one month-end (entries without loan_ref excluded).';
COMMENT ON COLUMN dwh.fact_gl_balance.date_sk        IS 'Month-end of the posting date (key of dim_date).';
COMMENT ON COLUMN dwh.fact_gl_balance.loan_sk        IS 'Loan named in loan_ref (key of dim_loan).';
COMMENT ON COLUMN dwh.fact_gl_balance.product_sk     IS 'Product that owns the GL account of the entries (key of dim_product).';
COMMENT ON COLUMN dwh.fact_gl_balance.gl_balance_pln IS 'Sum of the GL entries for this loan and month-end, in PLN.';
COMMENT ON COLUMN dwh.fact_gl_balance.entry_count    IS 'Number of GL entries summed into this row (normally 1).';

-- Refresh planner statistics after the big inserts, so later queries are fast.
ANALYZE dwh.fact_loan_balance;
ANALYZE dwh.fact_transaction;
ANALYZE dwh.fact_gl_balance;
