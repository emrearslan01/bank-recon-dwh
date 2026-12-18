// A plain HTML table.
//   columns: [{ key, title, align: 'right' | undefined, format: (value, row) => text }]
//   rows:    array of objects
//   onRowClick / selectedKey / rowKey: optional, make rows clickable
export default function DataTable({ columns, rows, onRowClick, rowKey, selectedKey, maxRows = 500 }) {
  const visible = rows.slice(0, maxRows)
  return (
    <div className="table-wrap">
      <table className="table">
        <thead>
          <tr>
            {columns.map((column) => (
              <th key={column.key} className={column.align === 'right' ? 'num' : ''}>{column.title}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {visible.map((row, index) => {
            const key = rowKey ? rowKey(row) : index
            const clickable = Boolean(onRowClick)
            return (
              <tr
                key={key}
                className={`${clickable ? 'clickable' : ''} ${selectedKey !== undefined && key === selectedKey ? 'selected' : ''}`}
                onClick={clickable ? () => onRowClick(row) : undefined}
                // keyboard users can open a row with Enter
                tabIndex={clickable ? 0 : undefined}
                onKeyDown={clickable ? (event) => event.key === 'Enter' && onRowClick(row) : undefined}
              >
                {columns.map((column) => {
                  const value = row[column.key]
                  const text = column.format ? column.format(value, row) : value === null ? '–' : String(value)
                  return <td key={column.key} className={column.align === 'right' ? 'num' : ''}>{text}</td>
                })}
              </tr>
            )
          })}
          {visible.length === 0 && (
            <tr><td colSpan={columns.length} className="muted">No rows.</td></tr>
          )}
        </tbody>
      </table>
      {rows.length > maxRows && (
        <p className="muted small">Showing the first {maxRows} of {rows.length.toLocaleString('en-US')} rows.</p>
      )}
    </div>
  )
}
