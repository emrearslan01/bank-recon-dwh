"""Inject deliberate errors ("breaks") into the General Ledger file.

Usage:
    python -m pipeline.run generate     (runs generate.py, then this file)

Input : data/raw/*.csv written by generate.py (Core and GL match exactly)
Output: data/raw/gl_entries.csv            - overwritten, now with breaks
        data/ground_truth/breaks.csv       - the "answer key":
            loan_id, month_end, break_type, expected_diff_pln

Only the GL side is changed. Core Banking stays correct, as if the errors
happened in the accounting process.

Sign convention used in the whole project:
    diff = GL balance - Core balance      (positive = GL shows MORE than Core)

Rules:
- A loan-month gets at most ONE break, so the answer key is unambiguous.
- Rounding noise (< 1 PLN) is NOT a break and is not in the answer key.
- MANUAL_ADJUSTMENT is in the answer key, but it leaves no trace in the GL
  data. The reconciliation engine cannot explain it -> UNEXPLAINED.
"""

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from generator.generate import DEFAULT_OUTPUT_DIR, PROJECT_ROOT, SETTINGS_PATH, month_end_rates

DEFAULT_TRUTH_DIR = PROJECT_ROOT / "data" / "ground_truth"

ORPHAN_DESCRIPTIONS = [
    "Manual adjustment", "Reclassification", "Prior period correction", "Suspense clearing",
]


def load_core_view(raw_dir: Path) -> pd.DataFrame:
    """One row per loan x month-end with everything needed to build breaks.

    Columns: entry_id, snapshot_date, gl_account, loan_id, currency,
             outstanding_orig_ccy, rate, core_pln, gl_pln
    gl_pln starts equal to core_pln; the break functions then change it.
    """
    balances = pd.read_csv(raw_dir / "core_loan_balances.csv")
    loans = pd.read_csv(raw_dir / "core_loans.csv")
    gl = pd.read_csv(raw_dir / "gl_entries.csv")

    gl = gl.rename(columns={"loan_ref": "loan_id", "posting_date": "snapshot_date", "amount_pln": "core_pln"})
    view = balances.merge(gl, on=["loan_id", "snapshot_date"]).merge(loans[["loan_id", "currency"]], on="loan_id")
    view["gl_pln"] = view["core_pln"]
    view["break_type"] = None      # filled when a break is applied to the row
    view["expected_diff"] = 0.0
    # Sort so that the random choices below do not depend on file order.
    return view.sort_values(["snapshot_date", "loan_id"]).reset_index(drop=True)


def pick(rng, candidates: pd.Index, how_many: int) -> list:
    """Choose `how_many` row labels at random (fewer if not enough candidates)."""
    how_many = min(how_many, len(candidates))
    if how_many == 0:
        return []
    return list(rng.choice(candidates.to_numpy(), size=how_many, replace=False))


def free_rows(view: pd.DataFrame, month: str) -> pd.DataFrame:
    """Rows of one month-end that have no break yet."""
    return view[(view["snapshot_date"] == month) & view["break_type"].isna()]


def mark(view: pd.DataFrame, row, break_type: str, new_gl_pln: float) -> None:
    """Apply a break to one row: change the GL amount and record the answer."""
    view.at[row, "gl_pln"] = new_gl_pln
    view.at[row, "break_type"] = break_type
    view.at[row, "expected_diff"] = round(new_gl_pln - view.at[row, "core_pln"], 2)


# --------------------------------------------------------------------------
# The break types
# --------------------------------------------------------------------------
def add_cut_off(rng, view, month, transactions, rate) -> None:
    """A repayment made on the LAST DAY of the month is missing in the GL.

    Core already shows the lower balance; GL still shows the balance before
    the repayment. (Next month the GL balance is right again.)
    """
    last_day = transactions[
        (transactions["txn_type"] == "REPAYMENT") & (transactions["txn_date"] == month)
    ].set_index("loan_id")["amount_orig_ccy"]

    rows = free_rows(view, month)
    n = round(len(rows) * rate)
    eligible = rows[rows["loan_id"].isin(last_day.index)]
    for row in pick(rng, eligible.index, n):
        repayment_pln = round(last_day[view.at[row, "loan_id"]] * view.at[row, "rate"], 2)
        mark(view, row, "CUT_OFF", round(view.at[row, "core_pln"] + repayment_pln, 2))


def add_fx_rate_date(rng, view, month, fx_by_currency, rate, max_days, tolerance) -> None:
    """An EUR/CHF balance is converted with the rate of a WRONG day.

    The wrong day is 1..max_days business days before or after the correct
    rate date. Days whose rate gives a difference below the tolerance are
    skipped (nobody would notice that break).
    """
    rows = free_rows(view, month)
    fx_rows = rows[rows["currency"] != "PLN"]
    offsets = [k for k in range(-max_days, max_days + 1) if k != 0]

    for row in pick(rng, fx_rows.index, round(len(fx_rows) * rate)):
        dates, rates = fx_by_currency[view.at[row, "currency"]]
        # Position of the correct rate: the last rate date on or before month-end.
        correct = int(np.searchsorted(dates, np.datetime64(month), side="right")) - 1
        for k in rng.permutation(offsets):
            wrong = correct + int(k)
            if not 0 <= wrong < len(dates):
                continue
            new_gl = round(view.at[row, "outstanding_orig_ccy"] * rates[wrong], 2)
            if abs(new_gl - view.at[row, "core_pln"]) > tolerance:
                mark(view, row, "FX_RATE_DATE", new_gl)
                break


def add_missing(rng, view, month, rate) -> None:
    """The loan balance is not posted in the GL at all (GL = 0)."""
    rows = free_rows(view, month)
    for row in pick(rng, rows.index, round(len(rows) * rate)):
        mark(view, row, "MISSING_IN_GL", 0.0)


def add_duplicates(rng, view, month, rate) -> None:
    """The same GL entry is posted twice (GL = 2 x Core)."""
    rows = free_rows(view, month)
    for row in pick(rng, rows.index, round(len(rows) * rate)):
        mark(view, row, "DUPLICATE_POSTING", round(2 * view.at[row, "core_pln"], 2))


def add_manual_adjustments(rng, view, month, count_range, share_range) -> None:
    """Someone changed a GL balance by hand. No rule can explain this."""
    rows = free_rows(view, month)
    n = int(rng.integers(count_range[0], count_range[1] + 1))
    for row in pick(rng, rows.index, n):
        share = rng.uniform(share_range[0], share_range[1]) * rng.choice([-1, 1])
        mark(view, row, "MANUAL_ADJUSTMENT", round(view.at[row, "core_pln"] * (1 + share), 2))


def add_rounding_noise(rng, view, month, rate) -> None:
    """Tiny differences below 1 PLN. Realistic, but NOT a break."""
    rows = free_rows(view, month)
    for row in pick(rng, rows.index, round(len(rows) * rate)):
        cents = int(rng.integers(1, 100)) * int(rng.choice([-1, 1]))   # -99..-1 or 1..99
        view.at[row, "gl_pln"] = round(view.at[row, "core_pln"] + cents / 100, 2)
        view.at[row, "break_type"] = "NOISE"   # reserved, so no real break lands here


def make_write_off_timing(rng, view, loans, month_ends, chance, months_range) -> pd.DataFrame:
    """Loan written off in Core, but the GL keeps the balance 1-2 more months.

    Core has no balance row after the write-off, so these are EXTRA GL
    entries that repeat the last posted balance.
    """
    last_row = view.sort_values("snapshot_date").groupby("loan_id").tail(1).set_index("loan_id")

    # Eligible: written off AND has a balance inside the period that the GL
    # can keep carrying (loans written off before the period have none).
    written_off = loans[loans["write_off_date"].notna() & loans["loan_id"].isin(last_row.index)]
    written_off = written_off.sort_values("loan_id").set_index("loan_id")
    chosen = sorted(pick(rng, written_off.index, round(len(written_off) * chance)))

    extra = []
    for loan_id in chosen:
        loan = written_off.loc[loan_id]
        n_months = int(rng.integers(months_range[0], months_range[1] + 1))
        last = last_row.loc[loan_id]
        later = [m for m in month_ends if m >= loan["write_off_date"]][:n_months]
        for month in later:
            extra.append(
                {
                    "posting_date": month,
                    "gl_account": last["gl_account"],
                    "loan_ref": loan_id,
                    "amount_pln": last["core_pln"],
                    "description": "Month-end loan balance",
                }
            )
    return pd.DataFrame(extra)


def make_orphans(rng, month_ends, accounts, count_range, amount_range) -> pd.DataFrame:
    """Manual GL entries on loan accounts that name no loan (loan_ref empty)."""
    extra = []
    for month in month_ends:
        for _ in range(int(rng.integers(count_range[0], count_range[1] + 1))):
            amount = round(rng.uniform(amount_range[0], amount_range[1]) * rng.choice([-1, 1]), 2)
            extra.append(
                {
                    "posting_date": month,
                    "gl_account": str(rng.choice(accounts)),
                    "loan_ref": None,
                    "amount_pln": amount,
                    "description": str(rng.choice(ORPHAN_DESCRIPTIONS)),
                }
            )
    return pd.DataFrame(extra)


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def inject_breaks(raw_dir: Path = DEFAULT_OUTPUT_DIR, truth_dir: Path = DEFAULT_TRUTH_DIR) -> dict:
    """Rewrite gl_entries.csv with breaks and write the ground truth file.

    Returns {break_type: number of injected breaks}.
    """
    settings = yaml.safe_load(SETTINGS_PATH.read_text(encoding="utf-8"))
    cfg = settings["breaks"]
    tolerance = settings["recon"]["tolerance_pln"]
    # Own random generator (seed + 1): changing a break rate never changes
    # the Core data produced by generate.py.
    rng = np.random.default_rng(settings["seed"] + 1)

    view = load_core_view(raw_dir)
    loans = pd.read_csv(raw_dir / "core_loans.csv")
    transactions = pd.read_csv(raw_dir / "core_transactions.csv")
    transactions["txn_date"] = transactions["txn_ts"].str[:10]
    month_ends = sorted(view["snapshot_date"].unique())

    # FX rates: the correct month-end rate per row, and the full list per
    # currency (needed to find the rate of a "wrong" day).
    fx = pd.read_csv(raw_dir / "fx_rates.csv")
    fx["rate_date"] = pd.to_datetime(fx["rate_date"]).dt.date
    rates = month_end_rates(fx, [date.fromisoformat(m) for m in month_ends])
    view["rate"] = [rates[(c, date.fromisoformat(m))] for c, m in zip(view["currency"], view["snapshot_date"])]
    fx_by_currency = {}
    for currency in ["EUR", "CHF"]:
        one = fx[fx["currency"] == currency].sort_values("rate_date")
        fx_by_currency[currency] = (one["rate_date"].to_numpy(dtype="datetime64[D]"), one["mid_rate"].to_numpy())

    # --- Breaks that change an existing loan-month (one break per row) ---
    for month in month_ends:
        add_cut_off(rng, view, month, transactions, cfg["cut_off_rate"])
        add_fx_rate_date(rng, view, month, fx_by_currency, cfg["fx_rate_date_rate"],
                         cfg["fx_rate_date_max_days"], tolerance)
        add_missing(rng, view, month, cfg["missing_in_gl_rate"])
        add_duplicates(rng, view, month, cfg["duplicate_posting_rate"])
        add_manual_adjustments(rng, view, month, cfg["manual_adjustments_per_month"],
                               cfg["manual_adjustment_share"])
        add_rounding_noise(rng, view, month, cfg["rounding_noise_rate"])

    # --- Breaks that add GL entries where Core has no row ---
    write_off_extra = make_write_off_timing(rng, view, loans, month_ends,
                                            cfg["write_off_timing_chance"], cfg["write_off_timing_months"])
    orphan_extra = make_orphans(rng, month_ends, list(settings["gl_accounts"].values()),
                                settings["sizes"]["orphan_gl_per_month"], cfg["orphan_amount_pln"])

    # --- Build the new GL file ---
    is_missing = view["break_type"] == "MISSING_IN_GL"
    is_duplicate = view["break_type"] == "DUPLICATE_POSTING"

    base = view[~is_missing].copy()
    # A duplicate keeps the ORIGINAL amount in the first entry ...
    base.loc[is_duplicate, "gl_pln"] = base.loc[is_duplicate, "core_pln"]
    base = base.rename(columns={"snapshot_date": "posting_date", "loan_id": "loan_ref", "gl_pln": "amount_pln"})
    base["description"] = "Month-end loan balance"
    columns = ["entry_id", "posting_date", "gl_account", "loan_ref", "amount_pln", "description"]
    base = base[columns]

    # ... and gets a second, identical entry with a new entry_id.
    second = base[base["entry_id"].isin(view.loc[is_duplicate, "entry_id"])].drop(columns="entry_id")

    new_entries = pd.concat([second, write_off_extra, orphan_extra], ignore_index=True)
    first_new_id = len(view) + 1   # clean entry ids are G00000001 .. G<number of rows>
    new_entries.insert(0, "entry_id", [f"G{first_new_id + i:08d}" for i in range(len(new_entries))])

    gl = pd.concat([base, new_entries], ignore_index=True)
    gl = gl.sort_values(["posting_date", "entry_id"]).reset_index(drop=True)
    gl.to_csv(raw_dir / "gl_entries.csv", index=False, encoding="utf-8", lineterminator="\n")

    # --- Ground truth (the answer key) ---
    changed = view[view["break_type"].notna() & (view["break_type"] != "NOISE")]
    truth_rows = changed.rename(columns={"snapshot_date": "month_end", "expected_diff": "expected_diff_pln"})
    truth_rows = truth_rows[["loan_id", "month_end", "break_type", "expected_diff_pln"]]

    truth_write_off = pd.DataFrame(
        {
            "loan_id": write_off_extra["loan_ref"],
            "month_end": write_off_extra["posting_date"],
            "break_type": "WRITE_OFF_TIMING",
            "expected_diff_pln": write_off_extra["amount_pln"],   # Core balance is 0
        }
    )
    truth_orphan = pd.DataFrame(
        {
            "loan_id": None,
            "month_end": orphan_extra["posting_date"],
            "break_type": "ORPHAN_GL",
            "expected_diff_pln": orphan_extra["amount_pln"],
        }
    )
    truth = pd.concat([truth_rows, truth_write_off, truth_orphan], ignore_index=True)
    truth = truth.sort_values(["month_end", "break_type", "loan_id", "expected_diff_pln"]).reset_index(drop=True)

    truth_dir.mkdir(parents=True, exist_ok=True)
    truth.to_csv(truth_dir / "breaks.csv", index=False, encoding="utf-8", lineterminator="\n")

    return truth["break_type"].value_counts().sort_index().to_dict()


def main() -> None:
    counts = inject_breaks()
    print(f"Injected breaks into {DEFAULT_OUTPUT_DIR / 'gl_entries.csv'}")
    print(f"Ground truth written to {DEFAULT_TRUTH_DIR / 'breaks.csv'}")
    for break_type, count in counts.items():
        print(f"  {break_type:<20} {count:>6,}")


if __name__ == "__main__":
    main()
