import { useState } from 'react'
import DataTable from './DataTable.jsx'

// A headline number: label on top, big value, optional note below.
export function KpiCard({ label, value, note }) {
  return (
    <div className="card kpi">
      <div className="kpi-label">{label}</div>
      <div className="kpi-value">{value}</div>
      {note && <div className="kpi-note">{note}</div>}
    </div>
  )
}

// A titled box around a chart. If `table` is given, a button switches
// between the chart and the same numbers as a table (accessibility: the
// data must be readable without relying on colour or hovering).
export function ChartCard({ title, subtitle, legend, table, children }) {
  const [showTable, setShowTable] = useState(false)
  return (
    <section className="card chart-card">
      <div className="card-head">
        <div>
          <h2>{title}</h2>
          {subtitle && <p className="muted">{subtitle}</p>}
        </div>
        {table && (
          <button type="button" className="button ghost" onClick={() => setShowTable(!showTable)}>
            {showTable ? 'Show chart' : 'Show data'}
          </button>
        )}
      </div>
      {legend && !showTable && <Legend items={legend} />}
      {showTable ? <DataTable columns={table.columns} rows={table.rows} /> : children}
    </section>
  )
}

// Colour key for a chart. The text stays in the normal text colour; only
// the small square carries the series colour.
export function Legend({ items }) {
  return (
    <ul className="legend">
      {items.map((item) => (
        <li key={item.label}>
          <span className="swatch" style={{ background: item.color }} aria-hidden="true" />
          {item.label}
        </li>
      ))}
    </ul>
  )
}

// PASS / WARN / FAIL with an icon AND a word, never colour alone.
export function StatusBadge({ status }) {
  const icon = { PASS: '✓', WARN: '!', FAIL: '✕' }[status] ?? '?'
  return (
    <span className={`badge badge-${status.toLowerCase()}`}>
      <span aria-hidden="true">{icon}</span> {status}
    </span>
  )
}

export function Loading() {
  return <p className="muted">Loading…</p>
}

export function QueryError({ message }) {
  return <p className="error-text" role="alert">Query failed: {message}</p>
}
