import { Fragment } from 'react'
import { Loading, QueryError, KpiCard } from '../components/Cards.jsx'
import { formatInt } from '../format.js'
import { useQuery } from '../useQuery.js'

const REPO_URL = 'https://github.com/emrearslan01/bank-recon-dwh'

// The pipeline, left to right. Each box is one PostgreSQL schema or tool.
const FLOW = [
  { name: 'Sources', text: 'Core Banking CSV, General Ledger CSV, NBP FX rates' },
  { name: 'src', text: 'Raw copy, every column TEXT' },
  { name: 'staging', text: 'Cleaned and typed' },
  { name: 'dwh', text: 'Star schema: 5 dimensions, 3 facts' },
  { name: 'dq + recon', text: '35 checks, Core vs GL rules' },
  { name: 'mart', text: 'Reporting tables' },
  { name: 'Parquet', text: 'DuckDB-WASM in this app; CSV for Power BI' },
]

export default function About() {
  // Headline numbers come from the data itself, not from typed-in text.
  const totals = useQuery(`
    SELECT (SELECT count(*) FROM dim_loan)                                  AS loans,
           (SELECT count(*) FROM fact_loan_balance)                         AS balance_rows,
           (SELECT count(*) FROM recon_breaks)                              AS breaks,
           (SELECT count(*) FROM dq_latest)                                 AS checks,
           (SELECT 100 * sum(explained_pln) / sum(gross_gap_pln) FROM recon_summary) AS explained_pct`)

  if (totals.error) return <QueryError message={totals.error} />
  if (totals.loading) return <Loading />
  const t = totals.rows[0]

  return (
    <>
      <h1>About this project</h1>

      <div className="grid kpis">
        <KpiCard label="Loans" value={formatInt(t.loans)} note={`${formatInt(t.balance_rows)} month-end balances, 24 months`} />
        <KpiCard label="Breaks classified" value={formatInt(t.breaks)} note="Core vs GL differences above 1 PLN" />
        <KpiCard label="Gap explained" value={`${t.explained_pct.toFixed(1)}%`} note="Of the gross gap, all months" />
        <KpiCard label="Data quality checks" value={formatInt(t.checks)} note="Run after every load" />
      </div>

      <section className="card">
        <div className="prose">
          <h2>The business problem</h2>
          <p>
            A bank keeps every loan in two systems. <strong>Core Banking</strong> holds the loan itself: schedule,
            payments, days past due. The <strong>General Ledger</strong> holds the accounting view of the same balance.
            The two should agree at every month-end, and in practice they never fully do: a payment is booked a day
            late, a foreign-currency loan is converted with yesterday's rate, an entry is posted twice.
          </p>
          <p>
            Finance must explain the difference before the books are closed. This project builds the data warehouse
            that does it: it loads both systems, compares them loan by loan, names the reason for each difference
            with SQL rules, and reports what is still unexplained.
          </p>

          <h3>How it is built</h3>
        </div>
        <div className="flow" role="list" aria-label="Pipeline stages">
          {FLOW.map((stage, index) => (
            <Fragment key={stage.name}>
              {index > 0 && <span className="flow-arrow" aria-hidden="true">→</span>}
              <div className="flow-box" role="listitem">
                <strong>{stage.name}</strong>
                <span>{stage.text}</span>
              </div>
            </Fragment>
          ))}
        </div>
        <div className="prose">
          <ul>
            <li><strong>PostgreSQL 16</strong> holds the warehouse; every transformation is a plain SQL file.</li>
            <li><strong>Python</strong> generates the data, loads it with <code>COPY</code>, runs the SQL in order and exports the marts.</li>
            <li><strong>Reconciliation</strong> is a <code>FULL OUTER JOIN</code> of Core and GL per loan and month, then ordered <code>CASE</code> rules; the first matching rule names the break.</li>
            <li><strong>Evaluation</strong>: the generator records which break it injected where. The rules are scored against that list (precision and recall per break type).</li>
            <li><strong>This app</strong> is static: React + DuckDB-WASM read the exported Parquet files in the browser.</li>
          </ul>

          <h3>About the data</h3>
          <p>
            Kestrel Bank is fictional and all customers and loans are synthetic (fixed random seed, fully
            reproducible). The EUR and CHF exchange rates are real: NBP Table A mid rates. About 8% of the gross gap
            is left unexplained on purpose (manual adjustments with no pattern), as in a real reconciliation.
          </p>
          <p>
            Source code, SQL and documentation: <a href={REPO_URL} target="_blank" rel="noreferrer">{REPO_URL.replace('https://', '')}</a>
          </p>
        </div>
      </section>
    </>
  )
}
