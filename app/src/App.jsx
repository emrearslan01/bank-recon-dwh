import { useEffect, useState } from 'react'
import { NavLink, Route, Routes } from 'react-router-dom'
import { initDatabase, runQuery } from './db.js'
import Overview from './pages/Overview.jsx'
import Reconciliation from './pages/Reconciliation.jsx'
import DataQuality from './pages/DataQuality.jsx'
import SqlPlayground from './pages/SqlPlayground.jsx'
import About from './pages/About.jsx'

const PAGES = [
  { path: '/', title: 'Overview' },
  { path: '/reconciliation', title: 'Reconciliation' },
  { path: '/data-quality', title: 'Data Quality' },
  { path: '/sql', title: 'SQL Playground' },
  { path: '/about', title: 'About' },
]

export default function App() {
  // 'loading' -> 'ready' (or 'error') while DuckDB starts and loads the data
  const [status, setStatus] = useState('loading')
  const [errorMessage, setErrorMessage] = useState('')
  const [months, setMonths] = useState([]) // all month-ends, e.g. ['2025-01', ...]
  const [month, setMonth] = useState('') // the month selected in the side rail

  useEffect(() => {
    initDatabase()
      .then(() => runQuery('SELECT year_month FROM recon_summary ORDER BY year_month'))
      .then(({ rows }) => {
        const all = rows.map((row) => row.year_month)
        setMonths(all)
        setMonth(all[all.length - 1]) // start on the latest month
        setStatus('ready')
      })
      .catch((error) => {
        setErrorMessage(error.message)
        setStatus('error')
      })
  }, [])

  return (
    <div className="app">
      <aside className="rail">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">K</span>
          <div>
            <div className="brand-name">Kestrel Bank</div>
            <div className="brand-sub">Loan portfolio DWH</div>
          </div>
        </div>
        <nav className="nav" aria-label="Main">
          {PAGES.map((page, index) => (
            <NavLink key={page.path} to={page.path} end className="nav-link">
              <span className="nav-number">{String(index + 1).padStart(2, '0')}</span>
              {page.title}
            </NavLink>
          ))}
        </nav>
        {status === 'ready' && (
          <label className="month-select">
            <span>Month-end</span>
            <select value={month} onChange={(event) => setMonth(event.target.value)} aria-label="Month-end">
              {months.map((value) => (
                <option key={value} value={value}>{value}</option>
              ))}
            </select>
          </label>
        )}
        <p className="rail-note">
          Synthetic data for a fictional bank. FX rates: NBP Table A. Everything runs in your browser.
        </p>
      </aside>

      <div className="main">
        <main className="content">
        {status === 'loading' && (
          <div className="state-box" role="status">
            <div className="spinner" aria-hidden="true" />
            <p><strong>Starting the in-browser database…</strong></p>
            <p className="muted">Loading DuckDB and 13 Parquet files (about 4 MB). No server is involved.</p>
          </div>
        )}
        {status === 'error' && (
          <div className="state-box error" role="alert">
            <p><strong>The data could not be loaded.</strong></p>
            <p className="muted">{errorMessage}</p>
            <p className="muted">Run <code>python -m pipeline.run all</code> to create the files in <code>app/public/data</code>.</p>
          </div>
        )}
        {status === 'ready' && (
          <Routes>
            <Route path="/" element={<Overview month={month} />} />
            <Route path="/reconciliation" element={<Reconciliation month={month} />} />
            <Route path="/data-quality" element={<DataQuality />} />
            <Route path="/sql" element={<SqlPlayground />} />
            <Route path="/about" element={<About />} />
          </Routes>
        )}
      </main>

      <footer className="footer">
        Built with PostgreSQL, Python, DuckDB-WASM and React
      </footer>
      </div>
    </div>
  )
}
