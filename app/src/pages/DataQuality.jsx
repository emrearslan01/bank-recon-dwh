import { useState } from 'react'
import { KpiCard, Loading, QueryError, StatusBadge } from '../components/Cards.jsx'
import DataTable from '../components/DataTable.jsx'
import { formatInt } from '../format.js'
import { useQuery } from '../useQuery.js'

const LAYERS = ['all', 'staging', 'dwh', 'cross-layer']

export default function DataQuality() {
  const [layer, setLayer] = useState('all')
  const [onlyProblems, setOnlyProblems] = useState(false)

  // Results of the latest pipeline run. Problems first, then by layer.
  const checks = useQuery(`
    SELECT check_name, layer, table_name, severity, description, failed_rows, status, checked_at
    FROM dq_latest
    ORDER BY CASE status WHEN 'FAIL' THEN 1 WHEN 'WARN' THEN 2 ELSE 3 END, layer, check_name`)

  if (checks.error) return <QueryError message={checks.error} />
  if (checks.loading) return <Loading />

  const count = (status) => checks.rows.filter((row) => row.status === status).length
  const visible = checks.rows.filter(
    (row) => (layer === 'all' || row.layer === layer) && (!onlyProblems || row.status !== 'PASS'),
  )

  return (
    <>
      <h1>Data quality <span className="muted">· latest run {checks.rows[0].checked_at.slice(0, 16)} UTC</span></h1>

      <div className="grid kpis">
        <KpiCard label="Checks" value={checks.rows.length} note="Run after every load" />
        <KpiCard label="Passed" value={count('PASS')} note="No violating rows" />
        <KpiCard label="Warnings" value={count('WARN')} note="Known issues; the pipeline continues" />
        <KpiCard label="Failed" value={count('FAIL')} note="An ERROR check with violations stops the pipeline" />
      </div>

      <section className="card">
        <div className="card-head">
          <div>
            <h2>Check results</h2>
            <p className="muted">Each check is one SQL query that counts the rows breaking a rule. 0 rows = PASS.</p>
          </div>
          <div className="button-row">
            {LAYERS.map((name) => (
              <button
                key={name} type="button"
                className={`button ghost ${layer === name ? 'active' : ''}`}
                aria-pressed={layer === name}
                onClick={() => setLayer(name)}
              >
                {name === 'all' ? 'All layers' : name}
              </button>
            ))}
            <label className="muted">
              <input type="checkbox" checked={onlyProblems} onChange={(event) => setOnlyProblems(event.target.checked)} /> only problems
            </label>
          </div>
        </div>
        <DataTable
          columns={[
            { key: 'status', title: 'Status', format: (value) => <StatusBadge status={value} /> },
            { key: 'check_name', title: 'Check' },
            { key: 'layer', title: 'Layer' },
            { key: 'table_name', title: 'Table' },
            { key: 'severity', title: 'Severity' },
            { key: 'failed_rows', title: 'Violating rows', align: 'right', format: formatInt },
            { key: 'description', title: 'Rule' },
          ]}
          rows={visible}
          rowKey={(row) => row.check_name}
        />
      </section>
    </>
  )
}
