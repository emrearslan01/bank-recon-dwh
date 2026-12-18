// Number formatting used across the app. All money is PLN.

const wholeNumber = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 })
const twoDecimals = new Intl.NumberFormat('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

// 1234567.891 -> "1,234,568"
export function formatInt(value) {
  return value === null || value === undefined ? '–' : wholeNumber.format(value)
}

// 1234567.891 -> "1,234,567.89 PLN"
export function formatPln(value) {
  return value === null || value === undefined ? '–' : `${twoDecimals.format(value)} PLN`
}

// Short form for KPI cards and chart axes: 1150000000 -> "1.15 bn", 5200000 -> "5.2 M"
export function formatCompact(value) {
  if (value === null || value === undefined) return '–'
  const size = Math.abs(value)
  if (size >= 1e9) return `${(value / 1e9).toFixed(2)} bn`
  if (size >= 1e6) return `${(value / 1e6).toFixed(1)} M`
  if (size >= 1e3) return `${(value / 1e3).toFixed(0)} K`
  return wholeNumber.format(value)
}

// Same as formatCompact but always with a sign: "+5.2 M" / "−81.0 M"
export function formatSignedCompact(value) {
  if (value === null || value === undefined) return '–'
  const sign = value > 0 ? '+' : value < 0 ? '−' : ''
  return `${sign}${formatCompact(Math.abs(value))}`
}

// 0.0458 -> "4.58%"
export function formatPercent(ratio, digits = 2) {
  return ratio === null || ratio === undefined ? '–' : `${(ratio * 100).toFixed(digits)}%`
}

// "MISSING_IN_GL" -> "Missing in GL"
const LABELS = {
  CORE_TOTAL: 'Core total',
  GL_TOTAL: 'GL total',
  MISSING_IN_GL: 'Missing in GL',
  DUPLICATE_POSTING: 'Duplicate posting',
  WRITE_OFF_TIMING: 'Write-off timing',
  FX_RATE_DATE: 'FX rate date',
  CUT_OFF: 'Cut-off',
  ORPHAN_GL: 'Orphan GL entry',
  UNEXPLAINED: 'Unexplained',
  ROUNDING: 'Rounding',
  MATCHED: 'Matched',
  MORTGAGE: 'Mortgage',
  CONSUMER: 'Consumer',
  SME_LOAN: 'SME loan',
}
export function label(code) {
  return LABELS[code] ?? code
}
