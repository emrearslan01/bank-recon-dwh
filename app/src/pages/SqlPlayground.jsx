import { useState } from 'react'
import DataTable from '../components/DataTable.jsx'
import { TABLES, runQuery } from '../db.js'

// Ready-made queries, so a visitor has something to run immediately.
const EXAMPLES = [
  {
    title: 'NPL ratio by product',
    sql: `-- NPL ratio per product at the last month-end
SELECT product,
       round(sum(balance_pln))                                   AS balance_pln,
       round(100 * sum(npl_balance_pln) / sum(balance_pln), 2)   AS npl_ratio_pct
FROM portfolio_monthly
WHERE year_month = (SELECT max(year_month) FROM portfolio_monthly)
GROUP BY product
ORDER BY npl_ratio_pct DESC;`,
  },
  {
    title: 'Largest breaks',
    sql: `-- The ten largest Core vs GL differences of the last month
SELECT break_type, loan_id, currency,
       round(core_balance_pln, 2) AS core_pln,
       round(gl_balance_pln, 2)   AS gl_pln,
       round(diff_pln, 2)         AS diff_pln
FROM recon_breaks
WHERE year_month = (SELECT max(year_month) FROM recon_breaks)
ORDER BY abs(diff_pln) DESC
LIMIT 10;`,
  },
  {
    title: 'Month-over-month growth',
    sql: `-- Window function: portfolio growth versus the previous month
WITH monthly AS (
  SELECT year_month, sum(balance_pln) AS balance_pln
  FROM portfolio_monthly
  GROUP BY year_month
)
SELECT year_month,
       round(balance_pln) AS balance_pln,
       round(100 * (balance_pln / lag(balance_pln) OVER (ORDER BY year_month) - 1), 2) AS growth_pct
FROM monthly
ORDER BY year_month;`,
  },
  {
    title: 'Star schema join',
    sql: `-- Fact + dimensions: top 10 cities by balance at the last month-end
SELECT c.city,
       count(DISTINCT f.loan_sk)     AS loans,
       round(sum(f.outstanding_pln)) AS balance_pln
FROM fact_loan_balance f
JOIN dim_customer c ON c.customer_sk = f.customer_sk
WHERE f.date_sk = (SELECT max(date_sk) FROM fact_loan_balance)
GROUP BY c.city
ORDER BY balance_pln DESC
LIMIT 10;`,
  },
  {
    title: 'Explained share per month',
    sql: `-- How much of the gross gap do the reconciliation rules explain?
SELECT year_month, break_count,
       round(gross_gap_pln)     AS gross_gap_pln,
       round(unexplained_pln)   AS unexplained_pln,
       round(explained_pct, 1)  AS explained_pct
FROM recon_summary
ORDER BY year_month;`,
  },
]

export default function SqlPlayground() {
  const [sql, setSql] = useState(EXAMPLES[0].sql)
  const [result, setResult] = useState(null) // { columns, rows, ms }
  const [error, setError] = useState('')
  const [running, setRunning] = useState(false)

  async function run(text) {
    setRunning(true)
    setError('')
    const started = performance.now()
    try {
      const { columns, rows } = await runQuery(text)
      setResult({ columns, rows, ms: Math.round(performance.now() - started) })
    } catch (queryError) {
      setResult(null)
      setError(queryError.message)
    }
    setRunning(false)
  }

  function useExample(example) {
    setSql(example.sql)
    run(example.sql)
  }

  return (
    <>
      <h1>SQL playground</h1>
      <p className="muted">
        The whole warehouse export runs in your browser with DuckDB-WASM. Write any SELECT; nothing is sent to a server.
      </p>

      <div className="sql-layout">
        <section className="card">
          <div className="button-row" style={{ marginBottom: 12 }}>
            {EXAMPLES.map((example) => (
              <button key={example.title} type="button" className="button ghost" onClick={() => useExample(example)}>
                {example.title}
              </button>
            ))}
          </div>
          <textarea
            className="sql-input" spellCheck="false" aria-label="SQL query"
            value={sql}
            onChange={(event) => setSql(event.target.value)}
            // Ctrl+Enter (Cmd+Enter on a Mac) runs the query
            onKeyDown={(event) => (event.ctrlKey || event.metaKey) && event.key === 'Enter' && run(sql)}
          />
          <div className="button-row" style={{ marginTop: 12 }}>
            <button type="button" className="button" disabled={running} onClick={() => run(sql)}>
              {running ? 'Running…' : 'Run query'}
            </button>
            <span className="muted small">Ctrl + Enter</span>
            {result && (
              <span className="muted small">
                {result.rows.length.toLocaleString('en-US')} rows · {result.ms} ms
              </span>
            )}
          </div>
        </section>

        <aside className="card">
          <h2>Tables</h2>
          <p className="muted small">Click a table to see its first rows.</p>
          <ul className="table-list">
            {TABLES.map((name) => (
              <li key={name}>
                <button type="button" onClick={() => useExample({ sql: `SELECT * FROM ${name} LIMIT 20;` })}>{name}</button>
              </li>
            ))}
          </ul>
        </aside>
      </div>

      {error && (
        <section className="card" role="alert">
          <h2>Query error</h2>
          <pre className="error-text" style={{ whiteSpace: 'pre-wrap', margin: '8px 0 0' }}>{error}</pre>
        </section>
      )}
      {result && (
        <section className="card">
          <DataTable
            columns={result.columns.map((name) => ({
              key: name,
              title: name,
              align: typeof result.rows[0]?.[name] === 'number' ? 'right' : undefined,
            }))}
            rows={result.rows}
            maxRows={200}
          />
        </section>
      )}
    </>
  )
}
