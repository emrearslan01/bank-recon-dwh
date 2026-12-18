# PLAN.md — Kestrel Bank: Loan Portfolio DWH & Reconciliation

> **Working rules**
> - Work **one step at a time**, in the order below. Start a step only after the previous step's *Done when* criteria pass.
> - Plan first: write the plan for each step, review it, then implement.
> - After each step: run the checks, commit (`feat(step-N): ...`), and append that step's notes to `docs/LEARNING.md` (format at the end of this file).
> - The owner (Yunus) must be able to explain every line in an interview. Prefer clear, boring, well-commented code over clever code. No unnecessary abstractions.
> - Everything must run on **Windows 11** (PowerShell) and in GitHub Actions (Linux).

---

## 1. Business problem

Kestrel Bank (fictional) runs two systems:

- **Core Banking** — customers, loans, monthly loan balances, account transactions.
- **General Ledger (GL)** — accounting; Finance reports the loan portfolio from here.

Every month-end, Risk (from Core) and Finance (from GL) report different totals for the loan portfolio.

**Business question:**
> *Can management trust the monthly loan portfolio report — and when Core Banking and the GL disagree, where exactly does the difference come from?*

**Deliverables that answer it:**
1. A data warehouse (star schema) with one trusted definition of portfolio balance, NPL ratio etc.
2. Automated data quality checks.
3. A reconciliation engine that splits the Core-vs-GL gap into explained reasons, plus an "unexplained" remainder.
4. A React web app (main showcase, runs in the browser, no server) and a Power BI report.

**Headline metric for README/CV:** `% of the Core-vs-GL gap explained automatically` and `precision/recall of break detection vs. ground truth`.

---

## 2. Tech stack

| Area | Choice |
|---|---|
| Database | PostgreSQL 16 in Docker (`docker-compose.yml`) |
| Data generation & pipeline runner | Python 3.12, `pandas`, `numpy`, `psycopg[binary]`, `pyarrow`, `requests`, `pytest` |
| Transformations | Plain SQL files, executed in order by the Python runner |
| Export | Parquet files (`pyarrow`) |
| Web app | React 18 + Vite (JavaScript), `@duckdb/duckdb-wasm`, `recharts`, `react-router-dom` (HashRouter, for GitHub Pages) |
| BI | Power BI Desktop (built manually by Yunus from the Parquet/CSV exports) |
| CI/CD | GitHub Actions: run pipeline + tests on every push; build app and deploy to GitHub Pages |

Random seed: `42` everywhere, so every run produces identical data.

---

## 3. Repository structure

```
bank-recon-dwh/
├── PLAN.md
├── README.md
├── docker-compose.yml
├── requirements.txt
├── .env.example                 # PG connection settings
├── .gitignore
├── config/
│   └── settings.yaml            # sizes, date range, break rates, tolerance
├── generator/
│   ├── fetch_nbp.py             # real NBP Table A rates (EUR, CHF) → data/reference/fx_rates.csv
│   ├── generate.py              # creates source CSVs + ground truth
│   └── breaks.py                # injects the deliberate errors
├── data/
│   ├── reference/fx_rates.csv   # committed (cached real NBP rates)
│   ├── raw/                     # generated CSVs (gitignored)
│   └── ground_truth/            # injected break labels (gitignored)
├── sql/
│   ├── 00_schemas.sql
│   ├── 10_src_tables.sql
│   ├── 20_staging.sql
│   ├── 30_dwh_dimensions.sql
│   ├── 31_dwh_facts.sql
│   ├── 40_dq_checks.sql
│   ├── 50_recon.sql
│   └── 60_marts.sql
├── pipeline/
│   ├── db.py                    # connection helper
│   ├── load.py                  # COPY CSV → src
│   ├── run.py                   # CLI: python -m pipeline.run [generate|load|transform|dq|recon|export|all]
│   ├── export.py                # marts → app/public/data/*.parquet and powerbi/data/*.csv
│   └── evaluate.py              # recon results vs ground truth → precision/recall report
├── tests/
│   ├── test_generator.py
│   ├── test_dq.py
│   └── test_recon.py
├── app/                         # React + Vite dashboard
├── powerbi/
│   ├── data/                    # CSV exports for Power BI
│   └── README.md                # model + DAX measures to build manually
├── docs/
│   ├── architecture.md          # Mermaid diagrams
│   ├── data_dictionary.md       # every table/column, generated from SQL comments
│   ├── LEARNING.md              # step-by-step explanations for Yunus
│   └── img/                     # screenshots / GIFs
└── .github/workflows/
    ├── pipeline.yml
    └── deploy-app.yml
```

---

## 4. Source data specification (`src` schema)

Period: **2025-01-01 → 2026-12-31** (24 month-ends). Sizes in `config/settings.yaml`.

| Table | Rows (approx.) | Columns |
|---|---|---|
| `src.core_customers` | 6,000 | customer_id, full_name, segment (`RETAIL`/`SME`), city (real Polish cities, weighted), onboarding_date |
| `src.core_loans` | 9,000 | loan_id, customer_id, product (`MORTGAGE`/`CONSUMER`/`SME_LOAN`), currency (`PLN` ~85%, `EUR` ~10%, `CHF` ~5%, CHF only for MORTGAGE), principal, interest_rate, start_date, maturity_date, status (`ACTIVE`/`CLOSED`/`WRITTEN_OFF`), write_off_date |
| `src.core_loan_balances` | ~150,000 | loan_id, snapshot_date (month-end), outstanding_orig_ccy, days_past_due |
| `src.core_transactions` | ~200,000 | txn_id, loan_id, txn_ts, txn_type (`DISBURSEMENT`/`REPAYMENT`/`FEE`/`WRITE_OFF`), amount_orig_ccy |
| `src.gl_entries` | ~150,000 | entry_id, posting_date, gl_account, loan_ref (nullable), amount_pln, description |
| `src.fx_rates` | ~500 | rate_date, currency, mid_rate (NBP Table A) |

**Realism rules**
- Balances amortise from repayments; a share of loans become delinquent (days_past_due grows month to month), some reach 90+ and some get written off.
- NPL ratio (balance with DPD > 90 / total) should land around 3–6%.
- GL account mapping: `14010` mortgages, `14020` consumer, `14030` SME loans. GL posts each loan's month-end balance in PLN using the **month-end NBP rate**.
- FX rates: `fetch_nbp.py` downloads real NBP Table A EUR and CHF mid rates (API limit: max 93 days per request → loop) and caches to `data/reference/fx_rates.csv`, which is committed. If the API is unreachable, use the cached file.

---

## 5. Deliberate errors (the "breaks")

Injected by `generator/breaks.py` into the GL side only. Every injected break is written to `data/ground_truth/breaks.csv` (loan_id, month_end, break_type, expected_diff_pln) so the recon engine can be scored.

| break_type | What happens | Rate (per month) |
|---|---|---|
| `CUT_OFF` | A repayment made on the last day of the month is posted in GL the next month | ~0.5% of active loans |
| `FX_RATE_DATE` | FX loan posted with a rate from 1–5 business days before/after month-end | ~3% of EUR/CHF loans |
| `MISSING_IN_GL` | Loan balance not posted at all | ~0.3% |
| `DUPLICATE_POSTING` | Same GL entry posted twice | ~0.2% |
| `WRITE_OFF_TIMING` | Loan written off in Core, GL still carries the balance 1–2 more months | all write-offs, ~40% chance |
| `ORPHAN_GL` | Manual GL entry with no loan_ref | 3–8 entries per month |
| *(noise)* | Rounding differences < 1 PLN | ~2% of loans |

Rule: `UNEXPLAINED` must not be zero. Add a small number of untagged manual adjustments so the result looks real (target: 85–95% of gap explained).

---

## 6. Pipeline layers

### `staging` (`20_staging.sql`)
Typed, cleaned 1:1 copies of `src`: trim strings, cast dates/numerics, standardise codes, add `loaded_at`. No business logic.

### `dwh` — star schema (`30_`, `31_`)
Dimensions (surrogate keys `*_sk`):
- `dim_date` (every day in range; year, quarter, month, is_month_end, is_business_day)
- `dim_customer` (segment, city, onboarding cohort)
- `dim_product` (product, GL account)
- `dim_currency`

Facts:
- `fact_loan_balance` — **grain: one loan × one month-end.** Measures: outstanding_orig_ccy, fx_rate, outstanding_pln, days_past_due, dpd_bucket (`0`, `1-30`, `31-90`, `90+`), is_npl.
- `fact_transaction` — **grain: one transaction.** Measures: amount_orig_ccy, amount_pln.
- `fact_gl_balance` — **grain: one loan_ref × one month-end** (GL side, aggregated from entries, keeping entry_count).

Every table and column gets a `COMMENT ON` (used to generate `docs/data_dictionary.md`).

### `dq` — data quality (`40_dq_checks.sql`)
Store results in `dq.check_results(run_id, check_name, layer, table_name, severity, failed_rows, status, checked_at)`.
Checks: not-null on keys, uniqueness of grain, referential integrity (fact → dims), negative balances, DPD consistency (DPD can't drop by more than 31 days unless repayment), FX rate present for every FX month-end, row-count reconciliation src vs staging vs dwh.

### `recon` (`50_recon.sql`)
`recon.loan_month` — one row per loan × month-end: core_balance_pln, gl_balance_pln, diff_pln, break_type, explanation.

Classification rules, applied **in this order** (first match wins):
1. `abs(diff) <= tolerance` (1 PLN) → `MATCHED`
2. No GL row → `MISSING_IN_GL`
3. GL entry_count > 1 and GL ≈ 2 × core → `DUPLICATE_POSTING`
4. Core status WRITTEN_OFF and GL > 0 → `WRITE_OFF_TIMING`
5. FX loan and GL ≈ core_orig × rate of a date within ±5 business days → `FX_RATE_DATE`
6. diff ≈ a REPAYMENT on the last calendar day of the month → `CUT_OFF`
7. otherwise → `UNEXPLAINED`

Plus `recon.orphan_gl` for GL entries with no loan_ref → `ORPHAN_GL`.

`recon.waterfall` — per month: Core total → each break type's contribution → GL total.

### `mart` (`60_marts.sql`)
- `mart.portfolio_monthly` — month, product, segment, currency: balance_pln, loan_count, npl_balance, npl_ratio
- `mart.dpd_distribution` — month × dpd_bucket
- `mart.recon_summary` — month: core_total, gl_total, gap, explained, unexplained, explained_pct
- `mart.recon_waterfall`
- `mart.recon_breaks` — break-level detail for drill-down
- `mart.dq_latest` — latest DQ run

### Export (`pipeline/export.py`)
All marts + `dwh.fact_loan_balance` + dimensions → `app/public/data/*.parquet` and `powerbi/data/*.csv`.

### Evaluate (`pipeline/evaluate.py`)
Compare `recon.loan_month` with `data/ground_truth/breaks.csv`: precision and recall per break_type, and % of gap explained. Write `docs/recon_evaluation.md` (used in README).

---

## 7. React app (`app/`)

Static site, no backend. Loads Parquet files with DuckDB-WASM in the browser and queries them with SQL.

**Screens**
1. **Overview** — KPI cards (portfolio PLN, loans, NPL ratio, Core-vs-GL gap), portfolio trend by product, NPL trend, DPD distribution. Month selector.
2. **Reconciliation** — waterfall chart Core → break types → GL for the selected month; table by break type; click a type → list of loans; click a loan → its Core vs GL history.
3. **Data Quality** — check list with pass/fail, failed row counts, layer.
4. **SQL Playground** — text area + Run; example queries; shows results as a table. Only the exported tables are available.
5. **About** — business problem, architecture diagram, link to GitHub repo and README.

**Design:** clean, professional, banking style (neutral palette, one accent colour), responsive, number formatting in PLN with thousands separators. Show a loading state while DuckDB initialises.

Deployed to GitHub Pages by `deploy-app.yml`, base path set via Vite config.

---

## 8. Power BI (`powerbi/`)

Built manually by Yunus. The repository only contains `powerbi/README.md` with:
- Which CSVs to import, relationships (star schema) to create
- DAX measures to write: `Portfolio Balance`, `NPL Balance`, `NPL Ratio`, `Portfolio MoM %`, `Recon Gap`, `Explained %`
- Three report pages to build: Portfolio, Credit Risk, Reconciliation

---

## 9. Steps and "Done when" criteria

| # | Step | Done when |
|---|---|---|
| 1 | Repo skeleton, Docker PostgreSQL, requirements, `.env.example`, `pipeline/db.py`, `00_schemas.sql` | `docker compose up -d` works; `python -m pipeline.run check` connects and creates schemas |
| 2 | `fetch_nbp.py` + cached `fx_rates.csv` | CSV has EUR and CHF for every business day in range |
| 3 | `generate.py` (clean data, no breaks) | CSVs created; `test_generator.py` passes (row counts, determinism, NPL ratio 3–6%) |
| 4 | `breaks.py` + ground truth | Breaks injected at configured rates; ground truth file written |
| 5 | `10_src_tables.sql` + `load.py` | All CSVs loaded with `COPY`; row counts match CSVs |
| 6 | Staging | Staging row counts = src; types correct |
| 7 | DWH dimensions + facts | Grain unique; FK integrity holds; `COMMENT ON` everywhere |
| 8 | DQ checks | `dq.check_results` populated; `test_dq.py` passes |
| 9 | Recon + waterfall | Waterfall balances exactly (Core + contributions = GL) for every month |
| 10 | Evaluate | Precision and recall ≥ 0.9 for each injected break type; explained 85–95%; report written |
| 11 | Marts + export | Parquet and CSV files written |
| 12 | React app | All 5 screens work locally (`npm run dev`) with real exported data |
| 13 | GitHub Actions | Pipeline + tests green; app deployed to Pages |
| 14 | Docs | README, architecture.md (Mermaid), data_dictionary.md complete |
| 15 | Power BI guide | `powerbi/README.md` written; Yunus builds the report |

---

## 10. README requirements

Top of README: one-line pitch, live demo link, GIF of the app, 3 headline numbers (e.g. gap explained %, precision/recall, number of DQ checks).
Then: Business problem → Architecture diagram → Data model (star schema diagram) → Reconciliation logic → Results → How to run (Windows + Docker, 5 commands max) → Project structure → What I would do next.

---

## 11. `docs/LEARNING.md` format (append after every step)

```
## Step N — <title>

### English
What we built, why this design, which alternatives were rejected and why.
Key code explained (short snippets).

### Türkçe
Aynı içeriğin Türkçe açıklaması (teknik terimler İngilizce kalsın).

### Glossary (EN → TR)
| Term | Türkçe |

### Interview questions
- Q: ... 
  A: ...
```
