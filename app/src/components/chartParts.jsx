// Shared styling for all Recharts charts, so every chart looks the same.
// Colours are CSS variables (see styles.css): they switch with dark mode.

export const SERIES = {
  MORTGAGE: 'var(--series-1)',
  CONSUMER: 'var(--series-2)',
  SME_LOAN: 'var(--series-3)',
}

export const axisTick = { fill: 'var(--text-secondary)', fontSize: 12 }
export const gridProps = { stroke: 'var(--grid)', vertical: false }
export const axisLine = { stroke: 'var(--grid)' }

// Tooltip box shown on hover. `rows` = [{ label, value, color }]
export function TooltipBox({ title, rows }) {
  return (
    <div className="tooltip">
      <div className="tooltip-title">{title}</div>
      {rows.map((row) => (
        <div key={row.label} className="tooltip-row">
          <span>
            {row.color && <span className="swatch" style={{ background: row.color }} aria-hidden="true" />}
            {row.label}
          </span>
          <strong>{row.value}</strong>
        </div>
      ))}
    </div>
  )
}
