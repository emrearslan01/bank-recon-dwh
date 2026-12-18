-- 30_dwh_dimensions.sql
-- Star schema, part 1: the dimensions (the "who / what / when" of the facts).
--
-- Every dimension has a SURROGATE KEY (*_sk): a meaningless integer made by
-- the warehouse. Facts join on these integers. The business key from the
-- source (customer_id, loan_id, ...) is kept as a normal column.
--
-- Facts are dropped first because they reference the dimensions.

DROP TABLE IF EXISTS dwh.fact_loan_balance, dwh.fact_transaction, dwh.fact_gl_balance CASCADE;
DROP TABLE IF EXISTS dwh.fx_rate_daily CASCADE;
DROP TABLE IF EXISTS dwh.dim_date, dwh.dim_customer, dwh.dim_product, dwh.dim_currency, dwh.dim_loan CASCADE;

-- ------------------------------------------------------------------- dim_date
-- One row per calendar day. date_sk is the date written as a number
-- (2025-01-31 -> 20250131): still an integer key, but readable.
CREATE TABLE dwh.dim_date (
    date_sk          INTEGER PRIMARY KEY,
    full_date        DATE    NOT NULL UNIQUE,
    year             INTEGER NOT NULL,
    quarter          INTEGER NOT NULL,
    month            INTEGER NOT NULL,
    year_month       TEXT    NOT NULL,
    day_of_week      INTEGER NOT NULL,
    is_month_end     BOOLEAN NOT NULL,
    is_business_day  BOOLEAN NOT NULL
);
INSERT INTO dwh.dim_date
SELECT
    to_char(d, 'YYYYMMDD')::integer,
    d::date,
    extract(year    from d)::integer,
    extract(quarter from d)::integer,
    extract(month   from d)::integer,
    to_char(d, 'YYYY-MM'),
    extract(isodow  from d)::integer,
    -- month-end: tomorrow is in a different month
    extract(month from d) <> extract(month from d + interval '1 day'),
    -- business day: NBP published (or will publish) a rate for this day.
    -- The rate file contains exactly Monday-Friday minus Polish holidays.
    EXISTS (SELECT 1 FROM staging.fx_rates AS r WHERE r.rate_date = d::date)
FROM generate_series(
    (SELECT date_trunc('year', min(snapshot_date)) FROM staging.core_loan_balances),
    (SELECT max(snapshot_date) FROM staging.core_loan_balances),
    interval '1 day'
) AS d;

COMMENT ON TABLE  dwh.dim_date                 IS 'Date dimension: one row per calendar day of the reporting period.';
COMMENT ON COLUMN dwh.dim_date.date_sk         IS 'Surrogate key: the date as an integer YYYYMMDD.';
COMMENT ON COLUMN dwh.dim_date.full_date       IS 'The calendar date.';
COMMENT ON COLUMN dwh.dim_date.year            IS 'Calendar year.';
COMMENT ON COLUMN dwh.dim_date.quarter         IS 'Calendar quarter (1-4).';
COMMENT ON COLUMN dwh.dim_date.month           IS 'Calendar month (1-12).';
COMMENT ON COLUMN dwh.dim_date.year_month      IS 'Year and month as text YYYY-MM, for labels and sorting.';
COMMENT ON COLUMN dwh.dim_date.day_of_week     IS 'ISO day of week: 1 = Monday ... 7 = Sunday.';
COMMENT ON COLUMN dwh.dim_date.is_month_end    IS 'True on the last calendar day of a month.';
COMMENT ON COLUMN dwh.dim_date.is_business_day IS 'True on Polish business days (Monday-Friday, not a public holiday).';

-- --------------------------------------------------------------- dim_customer
CREATE TABLE dwh.dim_customer (
    customer_sk        INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id        TEXT    NOT NULL UNIQUE,
    full_name          TEXT,
    segment            TEXT    NOT NULL,
    city               TEXT,
    onboarding_date    DATE,
    onboarding_cohort  INTEGER
);
INSERT INTO dwh.dim_customer (customer_id, full_name, segment, city, onboarding_date, onboarding_cohort)
SELECT customer_id, full_name, segment, city, onboarding_date, extract(year from onboarding_date)::integer
FROM staging.core_customers
ORDER BY customer_id;   -- fixed order -> the same surrogate keys on every run

COMMENT ON TABLE  dwh.dim_customer                   IS 'Customer dimension: one row per customer.';
COMMENT ON COLUMN dwh.dim_customer.customer_sk       IS 'Surrogate key.';
COMMENT ON COLUMN dwh.dim_customer.customer_id       IS 'Business key from Core Banking.';
COMMENT ON COLUMN dwh.dim_customer.full_name         IS 'Person name (RETAIL) or company name (SME).';
COMMENT ON COLUMN dwh.dim_customer.segment           IS 'Customer segment: RETAIL or SME.';
COMMENT ON COLUMN dwh.dim_customer.city              IS 'City of residence / registered office.';
COMMENT ON COLUMN dwh.dim_customer.onboarding_date   IS 'Date the customer joined the bank.';
COMMENT ON COLUMN dwh.dim_customer.onboarding_cohort IS 'Year the customer joined the bank (for cohort analysis).';

-- ---------------------------------------------------------------- dim_product
CREATE TABLE dwh.dim_product (
    product_sk    INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    product       TEXT NOT NULL UNIQUE,
    product_name  TEXT NOT NULL,
    gl_account    TEXT NOT NULL UNIQUE
);
INSERT INTO dwh.dim_product (product, product_name, gl_account) VALUES
    ('MORTGAGE', 'Mortgage loans', '14010'),
    ('CONSUMER', 'Consumer loans', '14020'),
    ('SME_LOAN', 'SME loans',      '14030');

COMMENT ON TABLE  dwh.dim_product              IS 'Product dimension: one row per loan product, with its GL account.';
COMMENT ON COLUMN dwh.dim_product.product_sk   IS 'Surrogate key.';
COMMENT ON COLUMN dwh.dim_product.product      IS 'Product code from Core Banking: MORTGAGE, CONSUMER or SME_LOAN.';
COMMENT ON COLUMN dwh.dim_product.product_name IS 'Product name for reports.';
COMMENT ON COLUMN dwh.dim_product.gl_account   IS 'General Ledger account that carries this product.';

-- --------------------------------------------------------------- dim_currency
CREATE TABLE dwh.dim_currency (
    currency_sk    INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    currency       TEXT    NOT NULL UNIQUE,
    currency_name  TEXT    NOT NULL,
    is_foreign     BOOLEAN NOT NULL
);
INSERT INTO dwh.dim_currency (currency, currency_name, is_foreign) VALUES
    ('PLN', 'Polish zloty', false),
    ('EUR', 'Euro',         true),
    ('CHF', 'Swiss franc',  true);

COMMENT ON TABLE  dwh.dim_currency               IS 'Currency dimension: one row per loan currency.';
COMMENT ON COLUMN dwh.dim_currency.currency_sk   IS 'Surrogate key.';
COMMENT ON COLUMN dwh.dim_currency.currency      IS 'ISO currency code: PLN, EUR or CHF.';
COMMENT ON COLUMN dwh.dim_currency.currency_name IS 'Currency name for reports.';
COMMENT ON COLUMN dwh.dim_currency.is_foreign    IS 'True for currencies other than PLN (the balance needs an FX rate).';

-- ------------------------------------------------------------------- dim_loan
CREATE TABLE dwh.dim_loan (
    loan_sk         INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    loan_id         TEXT          NOT NULL UNIQUE,
    customer_id     TEXT          NOT NULL,
    product         TEXT          NOT NULL,
    currency        TEXT          NOT NULL,
    principal       NUMERIC(18,2),
    interest_rate   NUMERIC(8,4),
    start_date      DATE,
    maturity_date   DATE,
    status          TEXT          NOT NULL,
    write_off_date  DATE
);
INSERT INTO dwh.dim_loan (loan_id, customer_id, product, currency, principal, interest_rate,
                          start_date, maturity_date, status, write_off_date)
SELECT loan_id, customer_id, product, currency, principal, interest_rate,
       start_date, maturity_date, status, write_off_date
FROM staging.core_loans
ORDER BY loan_id;

COMMENT ON TABLE  dwh.dim_loan                IS 'Loan dimension: one row per loan with its contract attributes.';
COMMENT ON COLUMN dwh.dim_loan.loan_sk        IS 'Surrogate key.';
COMMENT ON COLUMN dwh.dim_loan.loan_id        IS 'Business key from Core Banking.';
COMMENT ON COLUMN dwh.dim_loan.customer_id    IS 'Business key of the borrower (see dim_customer).';
COMMENT ON COLUMN dwh.dim_loan.product        IS 'Product code (see dim_product).';
COMMENT ON COLUMN dwh.dim_loan.currency       IS 'Loan currency code (see dim_currency).';
COMMENT ON COLUMN dwh.dim_loan.principal      IS 'Amount lent at the start, in the loan currency.';
COMMENT ON COLUMN dwh.dim_loan.interest_rate  IS 'Annual interest rate as a fraction (0.0750 = 7.5%).';
COMMENT ON COLUMN dwh.dim_loan.start_date     IS 'Disbursement date.';
COMMENT ON COLUMN dwh.dim_loan.maturity_date  IS 'Contractual end date.';
COMMENT ON COLUMN dwh.dim_loan.status         IS 'Status at the end of the period: ACTIVE, CLOSED or WRITTEN_OFF.';
COMMENT ON COLUMN dwh.dim_loan.write_off_date IS 'Date of write-off; NULL unless status is WRITTEN_OFF.';

-- -------------------------------------------------------------- fx_rate_daily
-- Helper table: the FX rate TO USE on every calendar day, for every currency.
--   * business day      -> the NBP rate of that day
--   * weekend / holiday -> the last NBP rate before that day
--   * PLN               -> always 1
-- With this table a fact only needs a simple join on (date, currency).
CREATE TABLE dwh.fx_rate_daily (
    date_sk      INTEGER      NOT NULL REFERENCES dwh.dim_date (date_sk),
    currency_sk  INTEGER      NOT NULL REFERENCES dwh.dim_currency (currency_sk),
    fx_rate      NUMERIC(8,4) NOT NULL,
    rate_date    DATE,
    PRIMARY KEY (date_sk, currency_sk)
);
INSERT INTO dwh.fx_rate_daily
SELECT
    d.date_sk,
    c.currency_sk,
    CASE WHEN c.is_foreign THEN coalesce(before.mid_rate, after.mid_rate) ELSE 1 END,
    CASE WHEN c.is_foreign THEN coalesce(before.rate_date, after.rate_date) END
FROM dwh.dim_date AS d
CROSS JOIN dwh.dim_currency AS c
-- LATERAL = "for each row on the left, run this small query".
-- Last published rate on or before the day:
LEFT JOIN LATERAL (
    SELECT r.mid_rate, r.rate_date
    FROM staging.fx_rates AS r
    WHERE r.currency = c.currency AND r.rate_date <= d.full_date
    ORDER BY r.rate_date DESC
    LIMIT 1
) AS before ON true
-- Fallback for days before the first published rate (only 2025-01-01):
LEFT JOIN LATERAL (
    SELECT r.mid_rate, r.rate_date
    FROM staging.fx_rates AS r
    WHERE r.currency = c.currency AND r.rate_date > d.full_date
    ORDER BY r.rate_date ASC
    LIMIT 1
) AS after ON true;

COMMENT ON TABLE  dwh.fx_rate_daily             IS 'FX rate to use per calendar day and currency (last NBP rate on or before the day; PLN = 1).';
COMMENT ON COLUMN dwh.fx_rate_daily.date_sk     IS 'Calendar day (key of dim_date).';
COMMENT ON COLUMN dwh.fx_rate_daily.currency_sk IS 'Currency (key of dim_currency).';
COMMENT ON COLUMN dwh.fx_rate_daily.fx_rate     IS 'PLN per 1 unit of the currency, valid on this day.';
COMMENT ON COLUMN dwh.fx_rate_daily.rate_date   IS 'Business day whose NBP rate was used; NULL for PLN.';
