# Power BI report: build guide

The report is built by hand in Power BI Desktop (Windows). This guide lists every step: load the CSV files, build the model, add the measures, lay out three pages, and check the numbers.

The CSV files in `powerbi/data/` are written by `python -m pipeline.run export`. They contain the same data as the web app.

## 1. Load the data

**Get data → Text/CSV**, or **Get data → Folder** and pick `powerbi/data`. Load these 11 files:

| File | Rows | Role |
|---|---:|---|
| `fact_loan_balance.csv` | 153,826 | fact: one loan at one month-end |
| `dim_date.csv` | 730 | dimension |
| `dim_loan.csv` | 9,000 | dimension |
| `dim_customer.csv` | 6,000 | dimension |
| `dim_product.csv` | 3 | dimension |
| `dim_currency.csv` | 3 | dimension |
| `recon_summary.csv` | 24 | mart: one row per month |
| `recon_waterfall.csv` | 240 | mart: ten waterfall steps per month |
| `recon_breaks.csv` | 2,988 | mart: one row per break |
| `recon_loan_history.csv` | 40,655 | mart: Core vs GL per loan with a break |
| `dq_latest.csv` | 35 | mart: data quality results |

`portfolio_monthly.csv` and `dpd_distribution.csv` are not needed: Power BI calculates the same numbers from the fact table with measures.

### Check the column types in Power Query

Open **Transform data** and check every table before loading.

> **Locale trap.** The files use a dot as the decimal separator (`26445.54`) and ISO dates (`2025-01-31`). On a Polish or Turkish Windows, Power BI may read `26445.54` as text or as 2,644,554. If the amounts look wrong: select the column → right-click → **Change type → Using locale…** → *Decimal number*, locale *English (United States)*. Or set it once for the file: **File → Options → Current file → Regional settings → English (United States)** before importing.

| Column pattern | Type |
|---|---|
| `*_sk`, `year`, `quarter`, `month`, `day_of_week`, `days_past_due`, `*_count`, `step_order`, `failed_rows`, `run_id` | Whole number |
| `*_pln`, `outstanding_orig_ccy`, `principal` | Fixed decimal number |
| `fx_rate`, `interest_rate`, `explained_pct` | Decimal number |
| `full_date`, `month_end`, `start_date`, `maturity_date`, `write_off_date`, `onboarding_date` | Date |
| `is_npl`, `is_month_end`, `is_business_day`, `is_foreign` | True/False |
| `year_month`, `dpd_bucket`, `gl_account`, all ids and codes | Text |

Two columns need attention:

- `dim_product[gl_account]` (`14010`) and `dim_date[year_month]` (`2025-01`) must be **Text**. Power BI guesses a number and a date.
- `fact_loan_balance[dpd_bucket]` must be **Text**. The value `1-30` is otherwise read as a date.

## 2. Build the model

Open the **Model view**. Delete any relationship that Power BI created by itself, then create these. All are **many-to-one (\*:1)**, cross-filter direction **Single**.

| From (many side) | To (one side) |
|---|---|
| `fact_loan_balance[date_sk]` | `dim_date[date_sk]` |
| `fact_loan_balance[loan_sk]` | `dim_loan[loan_sk]` |
| `fact_loan_balance[customer_sk]` | `dim_customer[customer_sk]` |
| `fact_loan_balance[product_sk]` | `dim_product[product_sk]` |
| `fact_loan_balance[currency_sk]` | `dim_currency[currency_sk]` |
| `recon_summary[month_end]` | `dim_date[full_date]` |
| `recon_waterfall[month_end]` | `dim_date[full_date]` |
| `recon_breaks[month_end]` | `dim_date[full_date]` |

Then:

1. Select `dim_date` → **Table tools → Mark as date table** → date column `full_date`. Time-intelligence functions such as `DATEADD` need this.
2. `dim_date[year_month]` needs no sort column: text like `2025-01` already sorts in the right order.
3. Select `recon_waterfall[step_name]` → **Sort by column** → `step_order`. Otherwise the waterfall is sorted alphabetically.
4. Hide all `*_sk` columns in the fact table (right-click → **Hide in report view**). Report users pick fields from dimensions.

`recon_loan_history` and `dq_latest` stay without relationships: the first is filtered by a loan slicer of its own, the second has no date.

**Why a star schema in Power BI?** Filters flow from the dimensions (one side) to the fact (many side). One slicer on `dim_date[year_month]` then filters the balances and the three reconciliation tables at the same time.

## 3. Measures

Create an empty table for the measures: **Home → Enter data →** name it `_Measures` → Load. Then **New measure** for each of these.

### Portfolio

```dax
Portfolio Balance =
// A balance is a snapshot: it must not be added up over several months.
// Take only the last month-end inside the current filter.
VAR LastSnapshot = MAX ( fact_loan_balance[date_sk] )
RETURN
    CALCULATE (
        SUM ( fact_loan_balance[outstanding_pln] ),
        fact_loan_balance[date_sk] = LastSnapshot
    )
```

```dax
Loan Count =
VAR LastSnapshot = MAX ( fact_loan_balance[date_sk] )
RETURN
    CALCULATE (
        DISTINCTCOUNT ( fact_loan_balance[loan_sk] ),
        fact_loan_balance[date_sk] = LastSnapshot
    )
```

```dax
NPL Balance =
// Non-performing loans: more than 90 days past due (flag set in the warehouse).
CALCULATE ( [Portfolio Balance], fact_loan_balance[is_npl] = TRUE () )
```

```dax
NPL Ratio =
// DIVIDE returns blank instead of an error when the balance is zero.
DIVIDE ( [NPL Balance], [Portfolio Balance] )
```

```dax
Balance Previous Month =
CALCULATE ( [Portfolio Balance], DATEADD ( dim_date[full_date], -1, MONTH ) )
```

```dax
MoM Growth =
DIVIDE ( [Portfolio Balance] - [Balance Previous Month], [Balance Previous Month] )
```

Format `NPL Ratio` and `MoM Growth` as **Percentage**, two decimals.

### Reconciliation

```dax
Core Total = SUM ( recon_summary[core_total_pln] )
```

```dax
GL Total = SUM ( recon_summary[gl_total_pln] )
```

```dax
Net Gap =
// GL minus Core. Positive and negative breaks cancel each other out.
SUM ( recon_summary[net_gap_pln] )
```

```dax
Gross Gap =
// Sum of absolute differences: the amount that has to be explained.
SUM ( recon_summary[gross_gap_pln] )
```

```dax
Explained % =
// Divide the sums. Never average the monthly percentages.
DIVIDE ( SUM ( recon_summary[explained_pln] ), SUM ( recon_summary[gross_gap_pln] ) )
```

```dax
Break Count = COUNTROWS ( recon_breaks )
```

```dax
Break Amount = SUM ( recon_breaks[diff_pln] )
```

```dax
Bridge Amount =
// Waterfall steps without the two totals, so the chart starts at zero
// (= Core total) and ends at the net gap (= GL total - Core total).
CALCULATE (
    SUM ( recon_waterfall[amount_pln] ),
    NOT recon_waterfall[step_name] IN { "CORE_TOTAL", "GL_TOTAL" }
)
```

`Core Total`, `GL Total` and `Net Gap` are meant for **one selected month**. Use them on a page with a single-select month slicer.

### Data quality

```dax
DQ Checks = COUNTROWS ( dq_latest )
```

```dax
DQ Passed = CALCULATE ( COUNTROWS ( dq_latest ), dq_latest[status] = "PASS" )
```

```dax
DQ Warnings = CALCULATE ( COUNTROWS ( dq_latest ), dq_latest[status] = "WARN" ) + 0
```

```dax
DQ Failed = CALCULATE ( COUNTROWS ( dq_latest ), dq_latest[status] = "FAIL" ) + 0
```

`+ 0` shows 0 instead of a blank card when no row matches.

## 4. Pages

Put a **slicer** on `dim_date[year_month]` on pages 1 and 2 (style: Dropdown, **Single select** on), and sync it: **View → Sync slicers**.

### Page 1: Portfolio

| Visual | Fields |
|---|---|
| Card × 4 | `Portfolio Balance`, `Loan Count`, `NPL Ratio`, `MoM Growth` |
| Stacked column chart | X: `dim_date[year_month]`, Y: `Portfolio Balance`, Legend: `dim_product[product_name]` |
| Line chart | X: `dim_date[year_month]`, Y: `NPL Ratio` |
| Bar chart | Y: `fact_loan_balance[dpd_bucket]`, X: `Portfolio Balance` |
| Donut or bar | `dim_currency[currency]` or `dim_customer[segment]` by `Portfolio Balance` |

The two trend charts must show all months although one month is selected in the slicer: select the slicer → **Format → Edit interactions** → set both trend charts to **None**.

### Page 2: Reconciliation

| Visual | Fields |
|---|---|
| Card × 4 | `Core Total`, `GL Total`, `Net Gap`, `Explained %` |
| Waterfall chart | Category: `recon_waterfall[step_name]`, Y: `Bridge Amount` |
| Table | `recon_breaks[break_type]`, `Break Count`, `Break Amount` |
| Table (detail) | `recon_breaks[loan_id]`, `product`, `currency`, `core_balance_pln`, `gl_balance_pln`, `diff_pln`, `explanation` |
| Line chart (optional) | X: `dim_date[year_month]`, Y: `Explained %`, interaction with the slicer set to **None** |

Waterfall settings: sort by `step_name` ascending (it follows `step_order` after step 2.3). The "Total" column that Power BI adds at the end is the net gap. Clicking a row in the break-type table filters the detail table: that is the drill-down.

### Page 3: Data quality

| Visual | Fields |
|---|---|
| Card × 4 | `DQ Checks`, `DQ Passed`, `DQ Warnings`, `DQ Failed` |
| Table | `dq_latest[status]`, `check_name`, `layer`, `table_name`, `severity`, `failed_rows`, `description` |
| Slicer | `dq_latest[layer]` |

Conditional formatting on `status` (**Format → Cell elements → Icons**): a rule per value, so the status is an icon and a word, not only a colour.

## 5. Control numbers

If the report shows these numbers, the types, relationships and measures are right. They are calculated from the CSV files in this folder.

**Month 2026-12 selected**

| Measure | Expected |
|---|---:|
| `Portfolio Balance` | 1,178,128,491.26 |
| `Loan Count` | 6,976 |
| `NPL Balance` | 53,914,408.72 |
| `NPL Ratio` | 4.58% |
| `Balance Previous Month` | 1,197,755,149.54 |
| `MoM Growth` | −1.64% |
| `Portfolio Balance`, Mortgage loans | 894,545,471.89 |
| `Portfolio Balance`, segment SME | 221,942,097.61 |
| `Portfolio Balance`, DPD bucket `0` | 1,098,532,153.35 |
| `Core Total` | 1,178,128,491.26 |
| `GL Total` | 1,177,487,459.06 |
| `Net Gap` | −641,032.20 |
| `Gross Gap` | 10,856,648.78 |
| `Explained %` | 93.91% |
| `Break Count` | 102 |
| Waterfall total | −641,032.20 |
| `Break Amount`, Missing in GL | −5,493,496.27 |

**No month selected (all 24 months)**

| Measure | Expected |
|---|---:|
| `Portfolio Balance` | 1,178,128,491.26 (the last month-end, not a sum) |
| `Gross Gap` | 194,090,924.38 |
| `Explained %` | 91.59% |
| `Break Count` | 2,988 |
| `DQ Checks` / `DQ Passed` / `DQ Warnings` / `DQ Failed` | 35 / 32 / 3 / 0 |

Typical mistakes and what they look like:

| Symptom | Cause |
|---|---|
| Balance about 26 billion with no month selected | `Portfolio Balance` is a plain `SUM` without the last-snapshot filter |
| Amounts 100 times too large, or text | decimal separator read with the wrong locale (section 1) |
| `Balance Previous Month` is blank | `dim_date` is not marked as a date table |
| Waterfall bar of 1.18 billion | the chart uses `amount_pln` and not `Bridge Amount` |
| `Break Amount` total is −641,025.68, not −641,032.20 | correct: breaks exclude the matched rows; the 6.52 PLN difference is the `ROUNDING` step |

## 6. Add the report to the repository

1. Save the file as `powerbi/kestrel_bank.pbix`.
2. Export one screenshot per page to `docs/img/` (`powerbi-portfolio.png`, `powerbi-reconciliation.png`, `powerbi-data-quality.png`).
3. Add the screenshots to the main `README.md` and commit.

A `.pbix` file is binary: git cannot show its changes, so the screenshots are what a visitor of the repository actually sees.
