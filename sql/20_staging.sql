-- 20_staging.sql
-- Staging layer: typed, cleaned 1:1 copies of the src tables.
--
-- What happens here (and nothing else):
--   * trim()            remove spaces around text
--   * upper()           standardise codes (segment, product, currency, ...)
--   * nullif(x, '')     empty text becomes NULL
--   * ::date, ::numeric convert text to real data types
--   * loaded_at         when this row was written to staging
--
-- NO business logic: no joins, no filters, no calculations. Every src row
-- becomes exactly one staging row. If a value cannot be converted, the
-- statement fails and names the bad value.
--
-- Money is NUMERIC(18,2), never FLOAT: NUMERIC stores decimal numbers
-- exactly, FLOAT would create rounding errors of fractions of a grosz.

-- ------------------------------------------------------------------ customers
DROP TABLE IF EXISTS staging.core_customers CASCADE;
CREATE TABLE staging.core_customers (
    customer_id      TEXT        NOT NULL,
    full_name        TEXT,
    segment          TEXT,
    city             TEXT,
    onboarding_date  DATE,
    loaded_at        TIMESTAMPTZ NOT NULL
);
INSERT INTO staging.core_customers
SELECT
    trim(customer_id),
    trim(full_name),
    upper(trim(segment)),
    trim(city),
    nullif(trim(onboarding_date), '')::date,
    now()
FROM src.core_customers;

COMMENT ON TABLE  staging.core_customers                 IS 'Cleaned and typed copy of src.core_customers: one row per customer.';
COMMENT ON COLUMN staging.core_customers.customer_id     IS 'Customer identifier, e.g. C000001.';
COMMENT ON COLUMN staging.core_customers.full_name       IS 'Person name (RETAIL) or company name (SME).';
COMMENT ON COLUMN staging.core_customers.segment         IS 'Customer segment in upper case: RETAIL or SME.';
COMMENT ON COLUMN staging.core_customers.city            IS 'City of residence / registered office.';
COMMENT ON COLUMN staging.core_customers.onboarding_date IS 'Date the customer joined the bank.';
COMMENT ON COLUMN staging.core_customers.loaded_at       IS 'Timestamp when the row was loaded into staging.';

-- ---------------------------------------------------------------------- loans
DROP TABLE IF EXISTS staging.core_loans CASCADE;
CREATE TABLE staging.core_loans (
    loan_id         TEXT          NOT NULL,
    customer_id     TEXT,
    product         TEXT,
    currency        TEXT,
    principal       NUMERIC(18,2),
    interest_rate   NUMERIC(8,4),
    start_date      DATE,
    maturity_date   DATE,
    status          TEXT,
    write_off_date  DATE,
    loaded_at       TIMESTAMPTZ   NOT NULL
);
INSERT INTO staging.core_loans
SELECT
    trim(loan_id),
    trim(customer_id),
    upper(trim(product)),
    upper(trim(currency)),
    nullif(trim(principal), '')::numeric(18,2),
    nullif(trim(interest_rate), '')::numeric(8,4),
    nullif(trim(start_date), '')::date,
    nullif(trim(maturity_date), '')::date,
    upper(trim(status)),
    nullif(trim(write_off_date), '')::date,
    now()
FROM src.core_loans;

COMMENT ON TABLE  staging.core_loans                IS 'Cleaned and typed copy of src.core_loans: one row per loan.';
COMMENT ON COLUMN staging.core_loans.loan_id        IS 'Loan identifier, e.g. L0000001.';
COMMENT ON COLUMN staging.core_loans.customer_id    IS 'Borrower; refers to core_customers.customer_id.';
COMMENT ON COLUMN staging.core_loans.product        IS 'Product in upper case: MORTGAGE, CONSUMER or SME_LOAN.';
COMMENT ON COLUMN staging.core_loans.currency       IS 'Loan currency in upper case: PLN, EUR or CHF.';
COMMENT ON COLUMN staging.core_loans.principal      IS 'Amount lent at the start, in the loan currency.';
COMMENT ON COLUMN staging.core_loans.interest_rate  IS 'Annual interest rate as a fraction (0.0750 = 7.5%).';
COMMENT ON COLUMN staging.core_loans.start_date     IS 'Disbursement date.';
COMMENT ON COLUMN staging.core_loans.maturity_date  IS 'Contractual end date.';
COMMENT ON COLUMN staging.core_loans.status         IS 'Status at the end of the period: ACTIVE, CLOSED or WRITTEN_OFF.';
COMMENT ON COLUMN staging.core_loans.write_off_date IS 'Date of write-off; NULL unless status is WRITTEN_OFF.';
COMMENT ON COLUMN staging.core_loans.loaded_at      IS 'Timestamp when the row was loaded into staging.';

-- -------------------------------------------------------------- loan balances
DROP TABLE IF EXISTS staging.core_loan_balances CASCADE;
CREATE TABLE staging.core_loan_balances (
    loan_id               TEXT          NOT NULL,
    snapshot_date         DATE          NOT NULL,
    outstanding_orig_ccy  NUMERIC(18,2),
    days_past_due         INTEGER,
    loaded_at             TIMESTAMPTZ   NOT NULL
);
INSERT INTO staging.core_loan_balances
SELECT
    trim(loan_id),
    trim(snapshot_date)::date,
    nullif(trim(outstanding_orig_ccy), '')::numeric(18,2),
    nullif(trim(days_past_due), '')::integer,
    now()
FROM src.core_loan_balances;

COMMENT ON TABLE  staging.core_loan_balances                      IS 'Cleaned and typed copy of src.core_loan_balances: one row per loan per month-end.';
COMMENT ON COLUMN staging.core_loan_balances.loan_id              IS 'Loan; refers to core_loans.loan_id.';
COMMENT ON COLUMN staging.core_loan_balances.snapshot_date        IS 'Month-end date of the snapshot.';
COMMENT ON COLUMN staging.core_loan_balances.outstanding_orig_ccy IS 'Outstanding principal in the loan currency.';
COMMENT ON COLUMN staging.core_loan_balances.days_past_due        IS 'Days since the oldest unpaid instalment was due (0 = not late).';
COMMENT ON COLUMN staging.core_loan_balances.loaded_at            IS 'Timestamp when the row was loaded into staging.';

-- --------------------------------------------------------------- transactions
DROP TABLE IF EXISTS staging.core_transactions CASCADE;
CREATE TABLE staging.core_transactions (
    txn_id           TEXT          NOT NULL,
    loan_id          TEXT,
    txn_ts           TIMESTAMP,
    txn_type         TEXT,
    amount_orig_ccy  NUMERIC(18,2),
    loaded_at        TIMESTAMPTZ   NOT NULL
);
INSERT INTO staging.core_transactions
SELECT
    trim(txn_id),
    trim(loan_id),
    nullif(trim(txn_ts), '')::timestamp,
    upper(trim(txn_type)),
    nullif(trim(amount_orig_ccy), '')::numeric(18,2),
    now()
FROM src.core_transactions;

COMMENT ON TABLE  staging.core_transactions                 IS 'Cleaned and typed copy of src.core_transactions: one row per transaction.';
COMMENT ON COLUMN staging.core_transactions.txn_id          IS 'Transaction identifier, e.g. T00000001.';
COMMENT ON COLUMN staging.core_transactions.loan_id         IS 'Loan; refers to core_loans.loan_id.';
COMMENT ON COLUMN staging.core_transactions.txn_ts          IS 'Transaction timestamp (local bank time, no time zone).';
COMMENT ON COLUMN staging.core_transactions.txn_type        IS 'Type in upper case: DISBURSEMENT, REPAYMENT, FEE or WRITE_OFF.';
COMMENT ON COLUMN staging.core_transactions.amount_orig_ccy IS 'Amount in the loan currency (always positive; the type gives the direction).';
COMMENT ON COLUMN staging.core_transactions.loaded_at       IS 'Timestamp when the row was loaded into staging.';

-- ----------------------------------------------------------------- GL entries
DROP TABLE IF EXISTS staging.gl_entries CASCADE;
CREATE TABLE staging.gl_entries (
    entry_id      TEXT          NOT NULL,
    posting_date  DATE,
    gl_account    TEXT,
    loan_ref      TEXT,
    amount_pln    NUMERIC(18,2),
    description   TEXT,
    loaded_at     TIMESTAMPTZ   NOT NULL
);
INSERT INTO staging.gl_entries
SELECT
    trim(entry_id),
    nullif(trim(posting_date), '')::date,
    trim(gl_account),
    nullif(trim(loan_ref), ''),          -- manual entries have no loan: keep them as NULL
    nullif(trim(amount_pln), '')::numeric(18,2),
    trim(description),
    now()
FROM src.gl_entries;

COMMENT ON TABLE  staging.gl_entries              IS 'Cleaned and typed copy of src.gl_entries: one row per GL entry.';
COMMENT ON COLUMN staging.gl_entries.entry_id     IS 'GL entry identifier, e.g. G00000001.';
COMMENT ON COLUMN staging.gl_entries.posting_date IS 'Accounting date of the entry.';
COMMENT ON COLUMN staging.gl_entries.gl_account   IS 'GL account: 14010 mortgages, 14020 consumer loans, 14030 SME loans.';
COMMENT ON COLUMN staging.gl_entries.loan_ref     IS 'Loan the entry belongs to; NULL for manual entries without a loan.';
COMMENT ON COLUMN staging.gl_entries.amount_pln   IS 'Amount in PLN.';
COMMENT ON COLUMN staging.gl_entries.description  IS 'Free-text description of the entry.';
COMMENT ON COLUMN staging.gl_entries.loaded_at    IS 'Timestamp when the row was loaded into staging.';

-- ------------------------------------------------------------------- FX rates
DROP TABLE IF EXISTS staging.fx_rates CASCADE;
CREATE TABLE staging.fx_rates (
    rate_date  DATE         NOT NULL,
    currency   TEXT         NOT NULL,
    mid_rate   NUMERIC(8,4),
    source     TEXT,
    loaded_at  TIMESTAMPTZ  NOT NULL
);
INSERT INTO staging.fx_rates
SELECT
    trim(rate_date)::date,
    upper(trim(currency)),
    nullif(trim(mid_rate), '')::numeric(8,4),
    upper(trim(source)),
    now()
FROM src.fx_rates;

COMMENT ON TABLE  staging.fx_rates           IS 'Cleaned and typed copy of src.fx_rates: one row per currency per business day.';
COMMENT ON COLUMN staging.fx_rates.rate_date IS 'Business day the rate applies to.';
COMMENT ON COLUMN staging.fx_rates.currency  IS 'Currency code in upper case: EUR or CHF (PLN per 1 unit).';
COMMENT ON COLUMN staging.fx_rates.mid_rate  IS 'NBP mid rate in PLN.';
COMMENT ON COLUMN staging.fx_rates.source    IS 'NBP = published rate; CARRIED_FORWARD = last published rate repeated for a future date.';
COMMENT ON COLUMN staging.fx_rates.loaded_at IS 'Timestamp when the row was loaded into staging.';
