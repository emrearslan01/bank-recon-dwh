# Kestrel Bank: Loan Portfolio DWH & Reconciliation

A data warehouse that reconciles a bank's loan balances between **Core Banking** and the **General Ledger**, explains every difference with SQL rules, and measures how good those rules are.

**[Live demo](https://emrearslan01.github.io/bank-recon-dwh/)** · runs fully in the browser (DuckDB-WASM), no backend

[![pipeline](https://github.com/emrearslan01/bank-recon-dwh/actions/workflows/pipeline.yml/badge.svg)](https://github.com/emrearslan01/bank-recon-dwh/actions/workflows/pipeline.yml)
[![deploy-app](https://github.com/emrearslan01/bank-recon-dwh/actions/workflows/deploy-app.yml/badge.svg)](https://github.com/emrearslan01/bank-recon-dwh/actions/workflows/deploy-app.yml)

![Demo of the web app](docs/img/demo.gif)

| 91.6% | 1.00 / 1.00 | 35 |
|:---:|:---:|:---:|
| of the gross Core-vs-GL gap is explained automatically | precision / recall of break detection against the ground truth | data quality checks after every load |

PostgreSQL 16 · SQL · Python · Docker · React · DuckDB-WASM · GitHub Actions · Power BI

> Kestrel Bank is fictional. All customers and loans are synthetic (seed 42, fully reproducible). The EUR and CHF exchange rates are real NBP Table A mid rates.

## Business problem

A bank keeps every loan in two systems:

- **Core Banking** holds the loan itself: schedule, payments, days past due.
- **General Ledger (GL)** holds the accounting view of the same balance.

At every month-end the two must agree. In practice they never fully do: a repayment is booked one day late, a foreign-currency loan is converted with the wrong day's rate, an entry is posted twice, a written-off loan is still in the ledger. Before the books are closed, finance has to explain the difference, loan by loan.

This project builds the warehouse that does that work:

1. load both systems and the FX rates,
2. model them as a star schema,
3. check the data quality,
4. compare Core and GL per loan and month and **name the reason** for each difference,
5. report what is explained and what is not.

## Architecture

```mermaid
flowchart LR
    A[Core Banking CSV] --> S[src<br/>raw, all TEXT]
    B[General Ledger CSV] --> S
    C[NBP FX rates] --> S
    S --> ST[staging<br/>cleaned, typed]
    ST --> D[dwh<br/>star schema]
    D --> Q[dq<br/>35 checks]
    D --> R[recon<br/>Core vs GL rules]
    Q --> M[mart<br/>reporting tables]
    R --> M
    M --> P[Parquet] --> W[React app<br/>DuckDB-WASM]
    M --> V[CSV] --> BI[Power BI]
```

Every layer is a PostgreSQL schema, and every transformation is a plain SQL file in `sql/`, numbered in run order. Python only orchestrates: generate, `COPY`, run the SQL files, export. More detail: [docs/architecture.md](docs/architecture.md).

## Data model

```mermaid
erDiagram
    dim_date     ||--o{ fact_loan_balance : date_sk
    dim_loan     ||--o{ fact_loan_balance : loan_sk
    dim_customer ||--o{ fact_loan_balance : customer_sk
    dim_product  ||--o{ fact_loan_balance : product_sk
    dim_currency ||--o{ fact_loan_balance : currency_sk
    dim_date     ||--o{ fact_gl_balance : date_sk
    dim_loan     ||--o{ fact_gl_balance : loan_sk
    dim_product  ||--o{ fact_gl_balance : product_sk
    dim_date     ||--o{ fact_transaction : date_sk
    dim_loan     ||--o{ fact_transaction : loan_sk

    fact_loan_balance {
        int loan_sk PK
        int date_sk PK
        numeric outstanding_pln
        int days_past_due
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
        numeric amount_pln
    }
```

| Table | Grain | Rows |
|---|---|---:|
| `fact_loan_balance` | one loan at one month-end (Core) | 153,826 |
| `fact_gl_balance` | one loan at one month-end (GL) | 153,625 |
| `fact_transaction` | one transaction (disbursement, repayment, fee, write-off) | 187,670 |
| `dim_loan` / `dim_customer` | one loan / one customer | 9,000 / 6,000 |
| `dim_date` | one day, 2025-01-01 to 2026-12-31 | 730 |

All columns are described in [docs/data_dictionary.md](docs/data_dictionary.md), which is generated from the `COMMENT ON` statements in the SQL.

## Reconciliation logic

Core and GL are joined with a `FULL OUTER JOIN` per loan and month-end, so a row that exists on only one side is kept. The difference is always **`diff = GL − Core`** in PLN. Ordered `CASE` rules then name the break; the first rule that matches wins ([sql/50_recon.sql](sql/50_recon.sql)).

| # | Break type | Rule | Typical cause |
|---|---|---|---|
| 1 | `MATCHED` | difference within 1 PLN | rounding |
| 2 | `MISSING_IN_GL` | Core balance, no GL entry | posting job failed |
| 3 | `DUPLICATE_POSTING` | more than one GL entry and GL = 2 × Core | entry posted twice |
| 4 | `WRITE_OFF_TIMING` | loan written off in Core, GL still shows a balance | write-off booked late |
| 5 | `FX_RATE_DATE` | GL equals Core converted with another day's NBP rate | wrong rate date |
| 6 | `CUT_OFF` | difference equals the repayments of the last day of the month | payment booked next day |
| 7 | `UNEXPLAINED` | none of the above | manual adjustment |
| – | `ORPHAN_GL` | GL entry on a loan account that names no loan | manual entry |

The result per month is a waterfall from the Core total to the GL total, one step per break type.

## Results

The generator writes down which break it injected where (`data/ground_truth/breaks.csv`). The pipeline never reads that file; only the evaluation step compares it with the result.

| Break type | Injected | Detected | Precision | Recall |
|---|---:|---:|---:|---:|
| `CUT_OFF` | 768 | 768 | 1.000 | 1.000 |
| `FX_RATE_DATE` | 737 | 737 | 1.000 | 1.000 |
| `MISSING_IN_GL` | 457 | 457 | 1.000 | 1.000 |
| `DUPLICATE_POSTING` | 304 | 304 | 1.000 | 1.000 |
| `WRITE_OFF_TIMING` | 256 | 256 | 1.000 | 1.000 |
| `ORPHAN_GL` | 148 | 148 | 1.000 | 1.000 |

- **Gross gap** over 24 months (sum of absolute differences): 194.1 million PLN.
- **Explained** by a named break type: 177.8 million PLN = **91.6%** (75.2% to 96.8% per month).
- **Unexplained**: 16.3 million PLN, 318 manual adjustments that were injected without any pattern on purpose. Labelling them `UNEXPLAINED` is the correct answer.
- The **net gap** is only +8.8 million PLN, because missing and duplicate postings cancel each other out. That is why the gross gap is the honest measure.

A perfect score is expected here and is not the point: the breaks are synthetic and the rules were written for them. The point is the method: ground truth, precision and recall per type, and an explained share on the gross gap. Full report: [docs/recon_evaluation.md](docs/recon_evaluation.md).

Other checks: 35 data quality checks (32 pass, 3 known warnings), 120 automated tests, and CI regenerates everything on each push and fails if the report changes.

## How to run

Requirements: Docker Desktop, Python 3.12+, and Node.js 20+ for the web app. The commands are the same in Windows PowerShell and on Linux/macOS, except the two marked lines.

```powershell
docker compose up -d                           # 1. start PostgreSQL 16
python -m venv .venv                           # 2. create a virtual environment
.venv\Scripts\Activate.ps1                     # 3. activate it   (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt                # 4. install the packages
python -m pipeline.run all                     # 5. run the whole pipeline (about 30 seconds)
```

Optional:

```powershell
Copy-Item .env.example .env                    # only if you want other connection settings (Linux/macOS: cp)
pytest                                         # 120 tests
python -m pipeline.run dq                      # a single step; see pipeline/run.py for all commands
```

Web app (uses the Parquet files already in the repository, no database needed):

```powershell
cd app
npm install
npm run dev
```

## Project structure

```
├── config/settings.yaml      all parameters: seed, sizes, break rates, tolerance
├── generator/                synthetic Core + GL data, NBP rates, break injection
├── sql/                      00 schemas → 10 src → 20 staging → 30/31 dwh → 40 dq → 50 recon → 60 marts
├── pipeline/                 run.py (CLI), load, evaluate, export, data dictionary
├── tests/                    pytest: 120 tests, most run against PostgreSQL
├── app/                      React + DuckDB-WASM web app
├── powerbi/                  CSV export and build guide for the Power BI report (powerbi/README.md)
├── docs/                     architecture, data dictionary, evaluation report, learning notes
└── .github/workflows/        CI pipeline and GitHub Pages deployment
```

## Known limits

- The data is synthetic. Real reconciliations have more break types, and they overlap.
- One loan-month gets one break type (the first matching rule). A second error on the same loan in the same month is not reported separately.
- The period ends on 2026-12-31, but the rates were fetched on 2026-12-18. The last 14 rate rows are carried forward and marked `CARRIED_FORWARD` (a data quality warning shows them).
- The pipeline is a full reload every run. That is fine for 150,000 rows and keeps the code simple.

## What I would do next

- Incremental loads (only the new month) and slowly changing dimensions for customer attributes.
- Allow several break types on one loan-month and split the difference between them.
- Interest accruals and fees in the GL, not only principal.
- Orchestration with Airflow or Dagster and dbt-style tests instead of plain SQL files.
- A tolerance per currency and product instead of one global value.
