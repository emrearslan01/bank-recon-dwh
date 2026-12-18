-- 00_schemas.sql
-- One schema per pipeline layer. Data flows top to bottom:
--   src -> staging -> dwh -> (dq, recon) -> mart
--
-- IF NOT EXISTS makes this file idempotent: running it twice is safe.

CREATE SCHEMA IF NOT EXISTS src;      -- raw CSV data, loaded as-is with COPY
CREATE SCHEMA IF NOT EXISTS staging;  -- typed and cleaned 1:1 copies of src
CREATE SCHEMA IF NOT EXISTS dwh;      -- star schema: dimensions and facts
CREATE SCHEMA IF NOT EXISTS dq;       -- data quality check results
CREATE SCHEMA IF NOT EXISTS recon;    -- Core vs GL reconciliation
CREATE SCHEMA IF NOT EXISTS mart;     -- report-ready tables for the app and Power BI

COMMENT ON SCHEMA src     IS 'Raw source data from Core Banking and the General Ledger, loaded as-is from CSV.';
COMMENT ON SCHEMA staging IS 'Typed, cleaned 1:1 copies of src tables. No business logic.';
COMMENT ON SCHEMA dwh     IS 'Star schema: conformed dimensions and fact tables.';
COMMENT ON SCHEMA dq      IS 'Data quality check results per pipeline run.';
COMMENT ON SCHEMA recon   IS 'Core Banking vs General Ledger reconciliation results.';
COMMENT ON SCHEMA mart    IS 'Aggregated, report-ready tables exported to the web app and Power BI.';
