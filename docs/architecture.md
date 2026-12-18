# Architecture

## Data flow

```mermaid
flowchart TD
    subgraph Sources
        G[generator/generate.py<br/>Core Banking CSV]
        B[generator/breaks.py<br/>General Ledger CSV with injected breaks]
        N[generator/fetch_nbp.py<br/>NBP Table A rates]
        T[(ground truth<br/>breaks.csv)]
    end

    subgraph PostgreSQL 16
        SRC[src<br/>10_src_tables.sql]
        STG[staging<br/>20_staging.sql]
        DWH[dwh<br/>30_dwh_dimensions.sql<br/>31_dwh_facts.sql]
        DQ[dq<br/>40_dq_checks.sql]
        REC[recon<br/>50_recon.sql]
        MART[mart<br/>60_marts.sql]
    end

    G --> SRC
    B --> SRC
    N --> SRC
    B -.-> T
    SRC --> STG --> DWH
    STG --> DQ
    DWH --> DQ
    DWH --> REC
    DQ --> MART
    REC --> MART
    DWH --> MART
    REC --> E[pipeline/evaluate.py<br/>precision, recall, explained %]
    T -.-> E
    E --> RPT[docs/recon_evaluation.md]
    MART --> X[pipeline/export.py]
    X --> PQ[app/public/data/*.parquet] --> APP[React app, DuckDB-WASM<br/>GitHub Pages]
    X --> CSV[powerbi/data/*.csv] --> PBI[Power BI]
```

The dotted lines are the ground truth. It goes only to the evaluation step; the pipeline itself never reads it.

## Layers

| Schema | SQL file | What happens | Why a separate layer |
|---|---|---|---|
| `src` | `10_src_tables.sql` | CSV files are loaded with `COPY`, every column as `TEXT` | A load can never fail on a bad value; the raw data stays available for audit |
| `staging` | `20_staging.sql` | `trim`, `upper`, empty text to `NULL`, casts to `DATE` / `NUMERIC` / `INTEGER` | One place for cleaning; everything after it can trust the types |
| `dwh` | `30_…`, `31_…` | Dimensions with surrogate keys, three facts, daily FX rate helper | A model built for questions, not for the source systems |
| `dq` | `40_dq_checks.sql` | 35 checks; each counts the rows that break a rule | Problems are found before they reach a report; an `ERROR` stops the pipeline |
| `recon` | `50_recon.sql` | `FULL OUTER JOIN` of Core and GL, ordered `CASE` rules, waterfall | The business logic of the project, in one file |
| `mart` | `60_marts.sql` | Aggregates per screen, labels instead of keys | Reports read small, ready tables; no rule is defined twice |

## Star schema

```mermaid
erDiagram
    dim_date ||--o{ fact_loan_balance : "date_sk"
    dim_loan ||--o{ fact_loan_balance : "loan_sk"
    dim_customer ||--o{ fact_loan_balance : "customer_sk"
    dim_product ||--o{ fact_loan_balance : "product_sk"
    dim_currency ||--o{ fact_loan_balance : "currency_sk"
    dim_date ||--o{ fact_gl_balance : "date_sk"
    dim_loan ||--o{ fact_gl_balance : "loan_sk"
    dim_product ||--o{ fact_gl_balance : "product_sk"
    dim_date ||--o{ fact_transaction : "date_sk"
    dim_loan ||--o{ fact_transaction : "loan_sk"
    dim_customer ||--o{ fact_transaction : "customer_sk"
    dim_product ||--o{ fact_transaction : "product_sk"
    dim_currency ||--o{ fact_transaction : "currency_sk"
    dim_date ||--o{ fx_rate_daily : "date_sk"
    dim_currency ||--o{ fx_rate_daily : "currency_sk"

    dim_date {
        int date_sk PK "YYYYMMDD"
        date full_date
        text year_month
        boolean is_month_end
        boolean is_business_day
    }
    dim_loan {
        int loan_sk PK
        text loan_id
        text product
        text currency
        text status
        date write_off_date
    }
    dim_customer {
        int customer_sk PK
        text customer_id
        text segment
        text city
    }
    dim_product {
        int product_sk PK
        text product
        text gl_account
    }
    dim_currency {
        int currency_sk PK
        text currency
        boolean is_foreign
    }
    fact_loan_balance {
        int loan_sk PK
        int date_sk PK
        numeric outstanding_orig_ccy
        numeric fx_rate
        numeric outstanding_pln
        int days_past_due
        text dpd_bucket
        boolean is_npl
    }
    fact_gl_balance {
        int loan_sk PK
        int date_sk PK
        numeric gl_balance_pln
        int entry_count
    }
    fact_transaction {
        text txn_id PK
        int date_sk
        int loan_sk
        numeric amount_pln
    }
    fx_rate_daily {
        int date_sk PK
        int currency_sk PK
        numeric fx_rate
    }
```

- **Grain** of both balance facts: one loan at one month-end. The same grain on both sides is what makes the reconciliation a simple join.
- **`date_sk`** is the date as a number (`20260131`): readable, sortable, and stable.
- **`fx_rate_daily`** has a rate for every calendar day (the last published rate on or before that day), so a join on a weekend date still finds a rate.

## Pipeline run

`python -m pipeline.run all` runs these steps in order; each one is also a command of its own.

| Step | Command | Output |
|---|---|---|
| 1 | `check` | connection test, six schemas |
| 2 | `generate` | `data/raw/*.csv`, `data/ground_truth/breaks.csv` |
| 3 | `load` | `src` tables (TRUNCATE + COPY, one transaction) |
| 4 | `transform` | `staging` and `dwh` |
| 5 | `dq` | `dq.check_results`; exit code 1 on a failed `ERROR` check |
| 6 | `recon` | `recon.loan_month`, `recon.orphan_gl`, `recon.waterfall` |
| 7 | `evaluate` | `docs/recon_evaluation.md` |
| 8 | `export` | `mart` tables, Parquet and CSV files |
| 9 | `docs` | `docs/data_dictionary.md` |

## Automation

| Workflow | Trigger | What it does |
|---|---|---|
| `pipeline.yml` | every push | PostgreSQL 16 service, full pipeline, reproducibility check, 120 tests, app build |
| `deploy-app.yml` | push to `main` | builds the React app and publishes it to GitHub Pages |

## Web app

The app is static. In the browser it starts DuckDB-WASM, downloads the 13 Parquet files (about 4 MB) and creates one table per file. Every chart is a SQL query against those tables, so there is no backend to host or to break.
