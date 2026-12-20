import {
  Bar, BarChart, CartesianGrid, LabelList, Line, LineChart, ReferenceLine,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { ChartCard, KpiCard, Loading, QueryError } from '../components/Cards.jsx'
import { SERIES, TooltipBox, axisLine, axisTick, gridProps } from '../components/chartParts.jsx'
import { sqlText } from '../db.js'
import { formatCompact, formatInt, formatPercent, formatPln, formatSignedCompact, label } from '../format.js'
import { useQuery } from '../useQuery.js'

const PRODUCTS = ['MORTGAGE', 'CONSUMER', 'SME_LOAN']

export default function Overview({ month }) {
  // KPI numbers of the selected month.
  // NPL ratio of a total = sum of NPL balance / sum of balance (never an average of ratios).
  const kpi = useQuery(`
    SELECT sum(balance_pln)                           AS balance_pln,
           sum(loan_count)                            AS loan_count,
           sum(npl_balance_pln) / sum(balance_pln)    AS npl_ratio
    FROM portfolio_monthly
    WHERE year_month = ${sqlText(month)}`)

  const recon = useQuery(`
    SELECT net_gap_pln, gross_gap_pln, explained_pct
    FROM recon_summary WHERE year_month = ${sqlText(month)}`)

  // One row per month with one column per product (for the stacked bars).
  const trend = useQuery(`
    SELECT year_month,
           sum(balance_pln) FILTER (WHERE product = 'MORTGAGE') AS MORTGAGE,
           sum(balance_pln) FILTER (WHERE product = 'CONSUMER') AS CONSUMER,
           sum(balance_pln) FILTER (WHERE product = 'SME_LOAN') AS SME_LOAN,
           sum(balance_pln)                                     AS total,
           100 * sum(npl_balance_pln) / sum(balance_pln)        AS npl_pct
    FROM portfolio_monthly
    GROUP BY year_month ORDER BY year_month`)

  const dpd = useQuery(`
    SELECT dpd_bucket, balance_pln, loan_count, 100 * balance_share AS share_pct
    FROM dpd_distribution
    WHERE year_month = ${sqlText(month)} ORDER BY bucket_order`)

  const error = kpi.error || recon.error || trend.error || dpd.error
  if (error) return <QueryError message={error} />
  if (kpi.loading || recon.loading || trend.loading || dpd.loading) return <Loading />

  const k = kpi.rows[0]
  const r = recon.rows[0]

  return (
    <>
      <h1>Portfolio overview <span className="muted">· {month}</span></h1>

      <div className="grid kpis">
        <KpiCard label="Loan portfolio (Core)" value={`${formatCompact(k.balance_pln)} PLN`} note={formatPln(k.balance_pln)} />
        <KpiCard label="Loans with a balance" value={formatInt(k.loan_count)} />
        <KpiCard label="NPL ratio" value={formatPercent(k.npl_ratio)} note="Balance more than 90 days past due" />
        <KpiCard
          label="Core vs GL gap (net)"
          value={`${formatSignedCompact(r.net_gap_pln)} PLN`}
          note={`Gross ${formatCompact(r.gross_gap_pln)} PLN · ${r.explained_pct.toFixed(1)}% explained`}
        />
      </div>

      <div className="grid two">
        <ChartCard
          title="Portfolio by product"
          subtitle="Outstanding balance at month-end, PLN"
          legend={PRODUCTS.map((product) => ({ label: label(product), color: SERIES[product] }))}
          table={{
            columns: [
              { key: 'year_month', title: 'Month' },
              ...PRODUCTS.map((product) => ({ key: product, title: label(product), align: 'right', format: formatInt })),
              { key: 'total', title: 'Total', align: 'right', format: formatInt },
            ],
            rows: trend.rows,
          }}
        >
          <ResponsiveContainer width="100%" height={300}>
            <BarChart data={trend.rows} margin={{ top: 16, right: 8, bottom: 0, left: 0 }}>
              <CartesianGrid {...gridProps} />
              <XAxis dataKey="year_month" tick={axisTick} axisLine={axisLine} tickLine={false} minTickGap={24} />
              <YAxis tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatCompact} width={56} />
              <Tooltip
                cursor={{ fill: 'var(--hover)' }}
                content={({ active, payload, label: monthLabel }) =>
                  active && payload?.length ? (
                    <TooltipBox
                      title={monthLabel}
                      rows={[
                        ...PRODUCTS.map((product) => ({
                          label: label(product), color: SERIES[product], value: formatPln(payload[0].payload[product]),
                        })),
                        { label: 'Total', value: formatPln(payload[0].payload.total) },
                      ]}
                    />
                  ) : null
                }
              />
              {/* stroke in the surface colour = a 2px gap between the stacked segments */}
              {PRODUCTS.map((product, index) => (
                <Bar
                  key={product} dataKey={product} stackId="portfolio" fill={SERIES[product]}
                  stroke="var(--surface)" strokeWidth={2} maxBarSize={24} isAnimationActive={false}
                  radius={index === PRODUCTS.length - 1 ? [4, 4, 0, 0] : 0}
                />
              ))}
              <ReferenceLine x={month} stroke="var(--text-secondary)" strokeWidth={1.5} strokeDasharray="6 4" />
            </BarChart>
          </ResponsiveContainer>
        </ChartCard>

        <ChartCard
          title="NPL ratio"
          subtitle="Share of the balance more than 90 days past due, %"
          table={{
            columns: [
              { key: 'year_month', title: 'Month' },
              { key: 'npl_pct', title: 'NPL ratio', align: 'right', format: (value) => `${value.toFixed(2)}%` },
            ],
            rows: trend.rows,
          }}
        >
          <ResponsiveContainer width="100%" height={300}>
            <LineChart data={trend.rows} margin={{ top: 16, right: 16, bottom: 0, left: 0 }}>
              <CartesianGrid {...gridProps} />
              <XAxis dataKey="year_month" tick={axisTick} axisLine={axisLine} tickLine={false} minTickGap={24} />
              <YAxis
                tick={axisTick} axisLine={false} tickLine={false} width={48}
                domain={[0, 6]} ticks={[0, 2, 4, 6]} tickFormatter={(value) => `${value}%`}
              />
              <Tooltip
                cursor={{ stroke: 'var(--text-secondary)', strokeWidth: 1 }}
                content={({ active, payload, label: monthLabel }) =>
                  active && payload?.length ? (
                    <TooltipBox title={monthLabel} rows={[{ label: 'NPL ratio', value: `${payload[0].value.toFixed(2)}%` }]} />
                  ) : null
                }
              />
              <ReferenceLine x={month} stroke="var(--text-secondary)" strokeWidth={1.5} strokeDasharray="6 4" />
              <Line
                type="monotone" dataKey="npl_pct" stroke="var(--series-1)" strokeWidth={2} dot={false}
                activeDot={{ r: 5, stroke: 'var(--surface)', strokeWidth: 2 }} isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </ChartCard>
      </div>

      <ChartCard
        title={`Days past due · ${month}`}
        subtitle="Share of the outstanding balance per days-past-due bucket"
        table={{
          columns: [
            { key: 'dpd_bucket', title: 'Days past due' },
            { key: 'balance_pln', title: 'Balance (PLN)', align: 'right', format: formatInt },
            { key: 'loan_count', title: 'Loans', align: 'right', format: formatInt },
            { key: 'share_pct', title: 'Share', align: 'right', format: (value) => `${value.toFixed(2)}%` },
          ],
          rows: dpd.rows,
        }}
      >
        <ResponsiveContainer width="100%" height={200}>
          <BarChart data={dpd.rows} layout="vertical" margin={{ top: 8, right: 64, bottom: 0, left: 8 }}>
            <CartesianGrid stroke="var(--grid)" horizontal={false} />
            <XAxis type="number" domain={[0, 100]} tick={axisTick} axisLine={false} tickLine={false} tickFormatter={(value) => `${value}%`} />
            <YAxis type="category" dataKey="dpd_bucket" tick={axisTick} axisLine={axisLine} tickLine={false} width={56} />
            <Tooltip
              cursor={{ fill: 'var(--hover)' }}
              content={({ active, payload }) =>
                active && payload?.length ? (
                  <TooltipBox
                    title={`${payload[0].payload.dpd_bucket} days past due`}
                    rows={[
                      { label: 'Balance', value: formatPln(payload[0].payload.balance_pln) },
                      { label: 'Loans', value: formatInt(payload[0].payload.loan_count) },
                      { label: 'Share', value: `${payload[0].payload.share_pct.toFixed(2)}%` },
                    ]}
                  />
                ) : null
              }
            />
            <Bar dataKey="share_pct" fill="var(--series-1)" maxBarSize={20} radius={[0, 4, 4, 0]} isAnimationActive={false}>
              <LabelList dataKey="share_pct" position="right" formatter={(value) => `${value.toFixed(1)}%`} fill="var(--text-primary)" fontSize={12} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </ChartCard>
    </>
  )
}
