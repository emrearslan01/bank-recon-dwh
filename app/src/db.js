// DuckDB-WASM: a SQL database that runs inside the browser.
//
// On start the app downloads the Parquet files from /data, loads each one
// as a table, and from then on every screen gets its numbers by running
// SQL here. There is no backend server.

import * as duckdb from '@duckdb/duckdb-wasm'
import { DataType } from 'apache-arrow'

// "?url" tells Vite: do not bundle this file, just give me its final URL.
// This way the DuckDB engine is served from our own site (no CDN needed).
import mvpWasm from '@duckdb/duckdb-wasm/dist/duckdb-mvp.wasm?url'
import mvpWorker from '@duckdb/duckdb-wasm/dist/duckdb-browser-mvp.worker.js?url'
import ehWasm from '@duckdb/duckdb-wasm/dist/duckdb-eh.wasm?url'
import ehWorker from '@duckdb/duckdb-wasm/dist/duckdb-browser-eh.worker.js?url'

// One table per exported Parquet file (see pipeline/export.py).
export const TABLES = [
  'portfolio_monthly',
  'dpd_distribution',
  'recon_summary',
  'recon_waterfall',
  'recon_breaks',
  'recon_loan_history',
  'dq_latest',
  'fact_loan_balance',
  'dim_date',
  'dim_customer',
  'dim_product',
  'dim_currency',
  'dim_loan',
]

let connection = null

// Start DuckDB and load all tables. Called once from App.jsx.
export async function initDatabase() {
  // DuckDB ships two builds; selectBundle picks the fastest one this browser supports.
  const bundle = await duckdb.selectBundle({
    mvp: { mainModule: mvpWasm, mainWorker: mvpWorker },
    eh: { mainModule: ehWasm, mainWorker: ehWorker },
  })
  // The database runs in a Web Worker, so heavy queries never freeze the page.
  const worker = new Worker(bundle.mainWorker)
  const logger = new duckdb.ConsoleLogger(duckdb.LogLevel.WARNING)
  const db = new duckdb.AsyncDuckDB(logger, worker)
  await db.instantiate(bundle.mainModule)
  // Return sum()/count() results as ordinary JavaScript numbers. Without this,
  // DuckDB sends 64-bit and 128-bit integers that JavaScript cannot chart.
  // (Our largest total is about 1e9 PLN, far below the 9e15 limit of a double.)
  await db.open({ query: { castBigIntToDouble: true, castDecimalToDouble: true } })

  // Download all Parquet files in parallel and hand them to DuckDB.
  await Promise.all(
    TABLES.map(async (name) => {
      const response = await fetch(`${import.meta.env.BASE_URL}data/${name}.parquet`)
      if (!response.ok) throw new Error(`Could not load data/${name}.parquet (HTTP ${response.status})`)
      const bytes = new Uint8Array(await response.arrayBuffer())
      await db.registerFileBuffer(`${name}.parquet`, bytes)
    }),
  )

  connection = await db.connect()
  for (const name of TABLES) {
    await connection.query(`CREATE TABLE ${name} AS SELECT * FROM '${name}.parquet'`)
  }
}

// DuckDB returns Arrow values. Turn them into plain JavaScript values that
// React and the charts can use directly.
function toPlainValue(value, type) {
  if (value === null || value === undefined) return null
  if (DataType.isDate(type)) return new Date(value).toISOString().slice(0, 10)
  if (DataType.isTimestamp(type)) return new Date(value).toISOString().slice(0, 19).replace('T', ' ')
  if (DataType.isDecimal(type)) return Number(value) / 10 ** type.scale
  if (typeof value === 'bigint') return Number(value) // count(*) arrives as BigInt
  return value
}

// Run a SQL query. Returns { columns: [names], rows: [objects] }.
export async function runQuery(sql) {
  const result = await connection.query(sql)
  const fields = result.schema.fields
  const rows = result.toArray().map((arrowRow) => {
    const row = {}
    for (const field of fields) {
      row[field.name] = toPlainValue(arrowRow[field.name], field.type)
    }
    return row
  })
  return { columns: fields.map((field) => field.name), rows }
}

// Put a text value safely into SQL: wrap in quotes and double any quote inside.
export function sqlText(value) {
  return `'${String(value).replaceAll("'", "''")}'`
}
