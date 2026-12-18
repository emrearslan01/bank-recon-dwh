import { useEffect, useState } from 'react'
import { runQuery } from './db.js'

// React hook: run a SQL query and re-run it whenever the SQL text changes.
// Returns { rows, columns, loading, error }.
export function useQuery(sql) {
  const [state, setState] = useState({ rows: [], columns: [], loading: true, error: null })

  useEffect(() => {
    if (!sql) return
    let cancelled = false // ignore a result that arrives after the SQL changed again
    setState((previous) => ({ ...previous, loading: true, error: null }))
    runQuery(sql)
      .then((result) => {
        if (!cancelled) setState({ ...result, loading: false, error: null })
      })
      .catch((error) => {
        if (!cancelled) setState({ rows: [], columns: [], loading: false, error: error.message })
      })
    return () => {
      cancelled = true
    }
  }, [sql])

  return state
}
