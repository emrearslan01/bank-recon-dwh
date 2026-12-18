-- 10_src_tables.sql
-- Raw landing tables: one table per source CSV file.
--
-- Every column is TEXT on purpose. The src layer stores the data exactly
-- as the source systems delivered it. A bad date or number must not stop
-- the load; it is converted (and caught) in the staging layer.
--
-- DROP + CREATE keeps this file idempotent: running it again always
-- gives the same empty tables.

-- ---------------------------------------------------------------- Core Banking
DROP TABLE IF EXISTS src.core_customers CASCADE;
CREATE TABLE src.core_customers (
    customer_id      TEXT,
    full_name        TEXT,
    segment          TEXT,
    city             TEXT,
    onboarding_date  TEXT
);
COMMENT ON TABLE  src.core_customers                 IS 'Core Banking: one row per customer (raw).';
COMMENT ON COLUMN src.core_customers.customer_id     IS 'Customer identifier, e.g. C000001.';
COMMENT ON COLUMN src.core_customers.full_name       IS 'Person name (RETAIL) or company name (SME).';
COMMENT ON COLUMN src.core_customers.segment         IS 'Customer segment: RETAIL or SME.';
COMMENT ON COLUMN src.core_customers.city            IS 'City of residence / registered office.';
COMMENT ON COLUMN src.core_customers.onboarding_date IS 'Date the customer joined the bank (YYYY-MM-DD).';

DROP TABLE IF EXISTS src.core_loans CASCADE;
CREATE TABLE src.core_loans (
    loan_id         TEXT,
    customer_id     TEXT,
    product         TEXT,
    currency        TEXT,
    principal       TEXT,
    interest_rate   TEXT,
    start_date      TEXT,
    maturity_date   TEXT,
    status          TEXT,
    write_off_date  TEXT
);
COMMENT ON TABLE  src.core_loans                IS 'Core Banking: one row per loan (raw).';
COMMENT ON COLUMN src.core_loans.loan_id        IS 'Loan identifier, e.g. L0000001.';
COMMENT ON COLUMN src.core_loans.customer_id    IS 'Borrower; refers to core_customers.customer_id.';
COMMENT ON COLUMN src.core_loans.product        IS 'Product: MORTGAGE, CONSUMER or SME_LOAN.';
COMMENT ON COLUMN src.core_loans.currency       IS 'Loan currency: PLN, EUR or CHF.';
COMMENT ON COLUMN src.core_loans.principal      IS 'Amount lent at the start, in the loan currency.';
COMMENT ON COLUMN src.core_loans.interest_rate  IS 'Annual interest rate as a fraction (0.0750 = 7.5%).';
COMMENT ON COLUMN src.core_loans.start_date     IS 'Disbursement date (YYYY-MM-DD).';
COMMENT ON COLUMN src.core_loans.maturity_date  IS 'Contractual end date (YYYY-MM-DD).';
COMMENT ON COLUMN src.core_loans.status         IS 'Status at the end of the period: ACTIVE, CLOSED or WRITTEN_OFF.';
COMMENT ON COLUMN src.core_loans.write_off_date IS 'Date of write-off; empty unless status is WRITTEN_OFF.';

DROP TABLE IF EXISTS src.core_loan_balances CASCADE;
CREATE TABLE src.core_loan_balances (
    loan_id               TEXT,
    snapshot_date         TEXT,
    outstanding_orig_ccy  TEXT,
    days_past_due         TEXT
);
COMMENT ON TABLE  src.core_loan_balances                      IS 'Core Banking: month-end balance snapshot, one row per loan per month-end (raw).';
COMMENT ON COLUMN src.core_loan_balances.loan_id              IS 'Loan; refers to core_loans.loan_id.';
COMMENT ON COLUMN src.core_loan_balances.snapshot_date        IS 'Month-end date of the snapshot (YYYY-MM-DD).';
COMMENT ON COLUMN src.core_loan_balances.outstanding_orig_ccy IS 'Outstanding principal in the loan currency.';
COMMENT ON COLUMN src.core_loan_balances.days_past_due        IS 'Days since the oldest unpaid instalment was due (0 = not late).';

DROP TABLE IF EXISTS src.core_transactions CASCADE;
CREATE TABLE src.core_transactions (
    txn_id           TEXT,
    loan_id          TEXT,
    txn_ts           TEXT,
    txn_type         TEXT,
    amount_orig_ccy  TEXT
);
COMMENT ON TABLE  src.core_transactions                 IS 'Core Banking: loan account transactions, one row per transaction (raw).';
COMMENT ON COLUMN src.core_transactions.txn_id          IS 'Transaction identifier, e.g. T00000001.';
COMMENT ON COLUMN src.core_transactions.loan_id         IS 'Loan; refers to core_loans.loan_id.';
COMMENT ON COLUMN src.core_transactions.txn_ts          IS 'Transaction timestamp (YYYY-MM-DD HH:MM:SS).';
COMMENT ON COLUMN src.core_transactions.txn_type        IS 'DISBURSEMENT, REPAYMENT, FEE or WRITE_OFF.';
COMMENT ON COLUMN src.core_transactions.amount_orig_ccy IS 'Amount in the loan currency (always positive; the type gives the direction).';

-- ------------------------------------------------------------- General Ledger
DROP TABLE IF EXISTS src.gl_entries CASCADE;
CREATE TABLE src.gl_entries (
    entry_id      TEXT,
    posting_date  TEXT,
    gl_account    TEXT,
    loan_ref      TEXT,
    amount_pln    TEXT,
    description   TEXT
);
COMMENT ON TABLE  src.gl_entries              IS 'General Ledger: postings on the loan accounts, one row per entry (raw).';
COMMENT ON COLUMN src.gl_entries.entry_id     IS 'GL entry identifier, e.g. G00000001.';
COMMENT ON COLUMN src.gl_entries.posting_date IS 'Accounting date of the entry (YYYY-MM-DD).';
COMMENT ON COLUMN src.gl_entries.gl_account   IS 'GL account: 14010 mortgages, 14020 consumer loans, 14030 SME loans.';
COMMENT ON COLUMN src.gl_entries.loan_ref     IS 'Loan the entry belongs to; NULL for manual entries without a loan.';
COMMENT ON COLUMN src.gl_entries.amount_pln   IS 'Amount in PLN.';
COMMENT ON COLUMN src.gl_entries.description  IS 'Free-text description of the entry.';

-- ------------------------------------------------------------------ Reference
DROP TABLE IF EXISTS src.fx_rates CASCADE;
CREATE TABLE src.fx_rates (
    rate_date  TEXT,
    currency   TEXT,
    mid_rate   TEXT,
    source     TEXT
);
COMMENT ON TABLE  src.fx_rates           IS 'NBP Table A mid exchange rates, one row per currency per business day (raw).';
COMMENT ON COLUMN src.fx_rates.rate_date IS 'Business day the rate applies to (YYYY-MM-DD).';
COMMENT ON COLUMN src.fx_rates.currency  IS 'Currency code: EUR or CHF (PLN per 1 unit).';
COMMENT ON COLUMN src.fx_rates.mid_rate  IS 'NBP mid rate in PLN.';
COMMENT ON COLUMN src.fx_rates.source    IS 'NBP = published rate; CARRIED_FORWARD = last published rate repeated for a future date.';
