import { useEffect, useState } from 'react'
import {
  Bar, BarChart, CartesianGrid, Cell, LabelList, Line, LineChart, ReferenceLine,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { ChartCard, KpiCard, Loading, QueryError } from '../components/Cards.jsx'
import DataTable from '../components/DataTable.jsx'
import { TooltipBox, axisLine, axisTick, gridProps } from '../components/chartParts.jsx'
import { sqlText } from '../db.js'
import { formatCompact, formatInt, formatPln, formatSignedCompact, label } from '../format.js'
import { useQuery } from '../useQuery.js'

// Turn the waterfall steps of one month into floating bars.
// Core total and GL total are about 1 billion PLN while the steps are a
// few million, so plotting the totals would make every step invisible.
// The chart therefore shows the BRIDGE OF THE GAP: it starts at 0 (= Core
// total), adds each step, and ends at the net gap (= GL total - Core total).
function buildBridge(steps) {
  const bars = []
  let running = 0
  for (const step of steps) {
    if (step.step_name === 'CORE_TOTAL' || step.step_name === 'GL_TOTAL') continue
    const start = running
    running += step.amount_pln
    bars.push({
      name: label(step.step_name),
      amount: step.amount_pln,
      items: step.item_count,
      range: [Math.min(start, running), Math.max(start, running)], // bar from..to
      kind: step.amount_pln >= 0 ? 'up' : 'down',
    })
  }
  bars.push({ name: 'Net gap', amount: running, items: null, range: [Math.min(0, running), Math.max(0, running)], kind: 'total' })
  return bars
}

const BRIDGE_COLOR = { up: 'var(--diverge-pos)', down: 'var(--diverge-neg)', total: 'var(--neutral-mark)' }

export default function Reconciliation({ month }) {
  const [breakType, setBreakType] = useState(null) // selected row in the break-type table
  const [loanId, setLoanId] = useState(null) // selected loan in the break list

  // A new month starts with nothing selected.
  useEffect(() => {
    setBreakType(null)
    setLoanId(null)
  }, [month])

  const summary = useQuery(`SELECT * FROM recon_summary WHERE year_month = ${sqlText(month)}`)
  const waterfall = useQuery(`
    SELECT step_order, step_name, amount_pln, item_count
    FROM recon_waterfall WHERE year_month = ${sqlText(month)} ORDER BY step_order`)
  const byType = useQuery(`
    SELECT break_type, count(*) AS breaks, sum(diff_pln) AS net_pln, sum(abs(diff_pln)) AS gross_pln
    FROM recon_breaks WHERE year_month = ${sqlText(month)}
    GROUP BY break_type ORDER BY gross_pln DESC`)
  const breaks = useQuery(
    breakType &&
      `SELECT coalesce(loan_id, entry_id) AS item_id, loan_id, product, currency,
              core_balance_pln, gl_balance_pln, diff_pln, explanation
       FROM recon_breaks
       WHERE year_month = ${sqlText(month)} AND break_type = ${sqlText(breakType)}
       ORDER BY abs(diff_pln) DESC`,
  )
  const history = useQuery(
    loanId &&
      `SELECT strftime(month_end, '%Y-%m') AS year_month, core_balance_pln, gl_balance_pln, diff_pln, break_type
       FROM recon_loan_history WHERE loan_id = ${sqlText(loanId)} ORDER BY month_end`,
  )

  const error = summary.error || waterfall.error || byType.error
  if (error) return <QueryError message={error} />
  if (summary.loading || waterfall.loading || byType.loading) return <Loading />

  const s = summary.rows[0]
  const bridge = buildBridge(waterfall.rows)
  const selectedBreak = breaks.rows.find((row) => row.loan_id === loanId)

  return (
    <>
      <h1>Core vs GL reconciliation <span className="muted">· {month}</span></h1>

      <div className="grid kpis">
        <KpiCard label="Core Banking total" value={`${formatCompact(s.core_total_pln)} PLN`} note={formatPln(s.core_total_pln)} />
        <KpiCard label="General Ledger total" value={`${formatCompact(s.gl_total_pln)} PLN`} note={formatPln(s.gl_total_pln)} />
        <KpiCard label="Net gap (GL − Core)" value={`${formatSignedCompact(s.net_gap_pln)} PLN`} note={`${formatInt(s.break_count)} breaks`} />
        <KpiCard label="Explained" value={`${s.explained_pct.toFixed(1)}%`} note={`of the gross gap, ${formatCompact(s.gross_gap_pln)} PLN`} />
      </div>

      <ChartCard
        title="Where the gap comes from"
        subtitle="Starts at the Core total (0). Each bar adds one break type; the last bar is the net gap to the GL total. PLN."
        legend={[
          { label: 'GL higher than Core', color: BRIDGE_COLOR.up },
          { label: 'GL lower than Core', color: BRIDGE_COLOR.down },
          { label: 'Net gap', color: BRIDGE_COLOR.total },
        ]}
        table={{
          columns: [
            { key: 'step_name', title: 'Step', format: label },
            { key: 'item_count', title: 'Items', align: 'right', format: formatInt },
            { key: 'amount_pln', title: 'Amount (PLN)', align: 'right', format: (value) => formatPln(value) },
          ],
          rows: waterfall.rows,
        }}
      >
        <ResponsiveContainer width="100%" height={340}>
          <BarChart data={bridge} margin={{ top: 24, right: 8, bottom: 0, left: 0 }}>
            <CartesianGrid {...gridProps} />
            <XAxis dataKey="name" tick={axisTick} axisLine={axisLine} tickLine={false} interval={0} angle={-20} textAnchor="end" height={64} />
            <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompact} width={64} padding={{ top: 24, bottom: 8 }} />
            <ReferenceLine y={0} stroke="var(--text-secondary)" strokeWidth={1} />
            <Tooltip
              cursor={{ fill: 'var(--hover)' }}
              content={({ active, payload }) =>
                active && payload?.length ? (
                  <TooltipBox
                    title={payload[0].payload.name}
                    rows={[
                      { label: 'Contribution', value: formatPln(payload[0].payload.amount) },
                      ...(payload[0].payload.items === null ? [] : [{ label: 'Items', value: formatInt(payload[0].payload.items) }]),
                    ]}
                  />
                ) : null
              }
            />
            <Bar dataKey="range" maxBarSize={24} radius={4} isAnimationActive={false}>
              {bridge.map((bar) => (
                <Cell key={bar.name} fill={BRIDGE_COLOR[bar.kind]} />
              ))}
              <LabelList dataKey="amount" position="top" formatter={(value) => formatSignedCompact(value).replace(' ', '\u00a0')} fill="var(--text-primary)" fontSize={12} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </ChartCard>

      <section className="card">
        <div className="card-head">
          <div>
            <h2>Breaks by type</h2>
            <p className="muted">Click a row to list its loans.</p>
          </div>
        </div>
        <DataTable
          columns={[
            { key: 'break_type', title: 'Break type', format: label },
            { key: 'breaks', title: 'Breaks', align: 'right', format: formatInt },
            { key: 'net_pln', title: 'Net difference (PLN)', align: 'right', format: (value) => formatPln(value) },
            { key: 'gross_pln', title: 'Gross difference (PLN)', align: 'right', format: (value) => formatPln(value) },
          ]}
          rows={byType.rows}
          rowKey={(row) => row.break_type}
          selectedKey={breakType}
          onRowClick={(row) => {
            setBreakType(row.break_type)
            setLoanId(null)
          }}
        />
      </section>

      {breakType && (
        <section className="card">
          <div className="card-head">
            <div>
              <h2>{label(breakType)} · {month}</h2>
              <p className="muted">
                {breakType === 'ORPHAN_GL'
                  ? 'GL entries that name no loan, largest first.'
                  : 'Largest differences first. Click a loan to see its Core and GL balance over time.'}
              </p>
            </div>
          </div>
          {breaks.error && <QueryError message={breaks.error} />}
          <DataTable
            columns={[
              { key: 'item_id', title: breakType === 'ORPHAN_GL' ? 'GL entry' : 'Loan' },
              { key: 'product', title: 'Product', format: label },
              { key: 'currency', title: 'Ccy' },
              { key: 'core_balance_pln', title: 'Core (PLN)', align: 'right', format: (value) => formatPln(value) },
              { key: 'gl_balance_pln', title: 'GL (PLN)', align: 'right', format: (value) => formatPln(value) },
              { key: 'diff_pln', title: 'GL − Core (PLN)', align: 'right', format: (value) => formatPln(value) },
              { key: 'explanation', title: 'Explanation' },
            ]}
            rows={breaks.rows}
            rowKey={(row) => row.item_id}
            selectedKey={loanId}
            onRowClick={breakType === 'ORPHAN_GL' ? undefined : (row) => setLoanId(row.loan_id)}
            maxRows={100}
          />
        </section>
      )}

      {loanId && !history.loading && (
        <ChartCard
          title={`Loan ${loanId} · Core vs GL`}
          subtitle={selectedBreak ? `${month}: ${selectedBreak.explanation}` : 'Balance in PLN at each month-end'}
          legend={[
            { label: 'Core Banking', color: 'var(--series-1)' },
            { label: 'General Ledger', color: 'var(--series-2)' },
          ]}
          table={{
            columns: [
              { key: 'year_month', title: 'Month' },
              { key: 'core_balance_pln', title: 'Core (PLN)', align: 'right', format: (value) => formatPln(value) },
              { key: 'gl_balance_pln', title: 'GL (PLN)', align: 'right', format: (value) => formatPln(value) },
              { key: 'diff_pln', title: 'GL − Core (PLN)', align: 'right', format: (value) => formatPln(value) },
              { key: 'break_type', title: 'Result', format: label },
            ],
            rows: history.rows,
          }}
        >
          <ResponsiveContainer width="100%" height={280}>
            <LineChart data={history.rows} margin={{ top: 16, right: 16, bottom: 0, left: 0 }}>
              <CartesianGrid {...gridProps} />
              <XAxis dataKey="year_month" tick={axisTick} axisLine={axisLine} tickLine={false} />
              <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompact} width={64} />
              <ReferenceLine x={month} stroke="var(--text-secondary)" strokeWidth={1.5} strokeDasharray="6 4" />
              <Tooltip
                cursor={{ stroke: 'var(--text-secondary)', strokeWidth: 1 }}
                content={({ active, payload, label: monthLabel }) =>
                  active && payload?.length ? (
                    <TooltipBox
                      title={`${monthLabel} · ${label(payload[0].payload.break_type)}`}
                      rows={[
                        { label: 'Core Banking', color: 'var(--series-1)', value: formatPln(payload[0].payload.core_balance_pln) },
                        { label: 'General Ledger', color: 'var(--series-2)', value: formatPln(payload[0].payload.gl_balance_pln) },
                        { label: 'GL − Core', value: formatPln(payload[0].payload.diff_pln) },
                      ]}
                    />
                  ) : null
                }
              />
              <Line type="linear" dataKey="core_balance_pln" stroke="var(--series-1)" strokeWidth={2} dot={false}
                activeDot={{ r: 5, stroke: 'var(--surface)', strokeWidth: 2 }} isAnimationActive={false} />
              <Line type="linear" dataKey="gl_balance_pln" stroke="var(--series-2)" strokeWidth={2} dot={false}
                activeDot={{ r: 5, stroke: 'var(--surface)', strokeWidth: 2 }} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>

          {/* The difference is tiny next to the balance, so the two lines above
              overlap. A second chart with its own scale shows the difference. */}
          <p className="muted" style={{ margin: '12px 0 0' }}>Difference GL − Core, PLN</p>
          <ResponsiveContainer width="100%" height={160}>
            <BarChart data={history.rows} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
              <CartesianGrid {...gridProps} />
              <XAxis dataKey="year_month" tick={axisTick} axisLine={axisLine} tickLine={false} />
              <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompact} width={64} />
              <ReferenceLine y={0} stroke="var(--text-secondary)" strokeWidth={1} />
              <Tooltip
                cursor={{ fill: 'var(--hover)' }}
                content={({ active, payload, label: monthLabel }) =>
                  active && payload?.length ? (
                    <TooltipBox
                      title={`${monthLabel} · ${label(payload[0].payload.break_type)}`}
                      rows={[{ label: 'GL − Core', value: formatPln(payload[0].payload.diff_pln) }]}
                    />
                  ) : null
                }
              />
              <Bar dataKey="diff_pln" maxBarSize={24} radius={[4, 4, 0, 0]} isAnimationActive={false}>
                {history.rows.map((row) => (
                  <Cell key={row.year_month} fill={row.diff_pln >= 0 ? BRIDGE_COLOR.up : BRIDGE_COLOR.down} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>
      )}
    </>
  )
}
