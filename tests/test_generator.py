"""Tests for generator/generate.py (Step 3).

The generator runs once into a temporary folder (not data/raw), so the
tests never touch the real pipeline files. No database needed.
"""

import hashlib
from pathlib import Path

import pandas as pd
import pytest
import yaml

from generator.generate import generate

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SETTINGS = yaml.safe_load((PROJECT_ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))

TABLES = ["core_customers", "core_loans", "core_loan_balances", "core_transactions", "gl_entries", "fx_rates"]


@pytest.fixture(scope="module")
def raw_dir(tmp_path_factory) -> Path:
    """Generate the data once and share it between all tests in this file."""
    folder = tmp_path_factory.mktemp("raw")
    generate(folder)
    return folder


@pytest.fixture(scope="module")
def data(raw_dir) -> dict:
    return {name: pd.read_csv(raw_dir / f"{name}.csv") for name in TABLES}


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---- Row counts -----------------------------------------------------------
def test_row_counts(data):
    assert len(data["core_customers"]) == SETTINGS["sizes"]["customers"]
    assert len(data["core_loans"]) == SETTINGS["sizes"]["loans"]
    # "Approximately" in the plan = within 15% of the target.
    assert 150_000 * 0.85 <= len(data["core_loan_balances"]) <= 150_000 * 1.15
    assert 200_000 * 0.85 <= len(data["core_transactions"]) <= 200_000 * 1.15
    # Clean data: exactly one GL entry per Core balance row.
    assert len(data["gl_entries"]) == len(data["core_loan_balances"])


# ---- Determinism ----------------------------------------------------------
def test_determinism(raw_dir, tmp_path):
    """A second run must produce byte-identical files (seed 42)."""
    generate(tmp_path)
    for name in TABLES:
        assert file_hash(raw_dir / f"{name}.csv") == file_hash(tmp_path / f"{name}.csv"), name


# ---- Keys and grain -------------------------------------------------------
def test_primary_keys_are_unique(data):
    assert data["core_customers"]["customer_id"].is_unique
    assert data["core_loans"]["loan_id"].is_unique
    assert data["core_transactions"]["txn_id"].is_unique
    assert data["gl_entries"]["entry_id"].is_unique
    # Grain of balances: one row per loan per month-end.
    assert not data["core_loan_balances"].duplicated(["loan_id", "snapshot_date"]).any()


def test_foreign_keys(data):
    loan_ids = set(data["core_loans"]["loan_id"])
    assert set(data["core_loans"]["customer_id"]) <= set(data["core_customers"]["customer_id"])
    assert set(data["core_loan_balances"]["loan_id"]) <= loan_ids
    assert set(data["core_transactions"]["loan_id"]) <= loan_ids
    assert set(data["gl_entries"]["loan_ref"]) <= loan_ids


def test_24_month_ends(data):
    snapshots = pd.to_datetime(data["core_loan_balances"]["snapshot_date"])
    assert snapshots.nunique() == 24
    assert snapshots.dt.is_month_end.all()


# ---- Business rules -------------------------------------------------------
def test_currency_rules(data):
    loans = data["core_loans"]
    # CHF loans exist only as mortgages; consumer loans are PLN only.
    assert (loans.loc[loans["currency"] == "CHF", "product"] == "MORTGAGE").all()
    assert (loans.loc[loans["product"] == "CONSUMER", "currency"] == "PLN").all()
    share = loans["currency"].value_counts(normalize=True)
    assert abs(share["PLN"] - 0.85) < 0.03
    assert abs(share["EUR"] - 0.10) < 0.03
    assert abs(share["CHF"] - 0.05) < 0.02


def test_sme_loans_belong_to_sme_customers(data):
    merged = data["core_loans"].merge(data["core_customers"], on="customer_id")
    is_sme_loan = merged["product"] == "SME_LOAN"
    assert (merged.loc[is_sme_loan, "segment"] == "SME").all()
    assert (merged.loc[~is_sme_loan, "segment"] == "RETAIL").all()


def test_balances_are_positive_and_below_principal(data):
    merged = data["core_loan_balances"].merge(data["core_loans"], on="loan_id")
    assert (merged["outstanding_orig_ccy"] > 0).all()
    assert (merged["outstanding_orig_ccy"] <= merged["principal"]).all()
    assert (merged["days_past_due"] >= 0).all()


def test_write_offs(data):
    loans = data["core_loans"]
    written_off = loans["status"] == "WRITTEN_OFF"
    # write_off_date is filled exactly for written-off loans.
    assert loans.loc[written_off, "write_off_date"].notna().all()
    assert loans.loc[~written_off, "write_off_date"].isna().all()
    # After the write-off date the loan has no more balance rows.
    merged = data["core_loan_balances"].merge(loans[written_off], on="loan_id")
    assert (merged["snapshot_date"] < merged["write_off_date"]).all()


def test_npl_ratio_between_3_and_6_percent(data):
    """NPL ratio = PLN balance with DPD > 90 / total PLN balance, per month."""
    gl = data["gl_entries"].rename(columns={"loan_ref": "loan_id", "posting_date": "snapshot_date"})
    merged = data["core_loan_balances"].merge(gl, on=["loan_id", "snapshot_date"])
    merged["npl_pln"] = merged["amount_pln"].where(merged["days_past_due"] > 90, 0)
    monthly = merged.groupby("snapshot_date")[["npl_pln", "amount_pln"]].sum()
    ratio = monthly["npl_pln"] / monthly["amount_pln"]
    low, high = SETTINGS["npl"]["target_ratio"]
    assert ratio.between(low, high).all(), ratio.round(4).to_dict()


def test_balance_roll_forward(data):
    """This month's balance = last month's balance - this month's repayments.

    This is the classic "roll-forward" control: it proves that balances and
    transactions tell the same story.
    """
    balances = data["core_loan_balances"].sort_values(["loan_id", "snapshot_date"]).copy()
    balances["month"] = balances["snapshot_date"].str[:7]
    balances["previous"] = balances.groupby("loan_id")["outstanding_orig_ccy"].shift(1)

    txns = data["core_transactions"]
    repayments = txns[txns["txn_type"] == "REPAYMENT"].copy()
    repayments["month"] = repayments["txn_ts"].str[:7]
    repaid = repayments.groupby(["loan_id", "month"], as_index=False)["amount_orig_ccy"].sum()

    merged = balances.merge(repaid, on=["loan_id", "month"], how="left").fillna({"amount_orig_ccy": 0})
    merged = merged[merged["previous"].notna()]  # first row of a loan has no previous month
    difference = merged["previous"] - merged["amount_orig_ccy"] - merged["outstanding_orig_ccy"]
    assert (difference.abs() < 0.005).all()


def test_core_and_gl_match_before_breaks(data):
    """PLN loans: GL amount equals the Core balance exactly (no breaks yet)."""
    gl = data["gl_entries"].rename(columns={"loan_ref": "loan_id", "posting_date": "snapshot_date"})
    merged = data["core_loan_balances"].merge(gl, on=["loan_id", "snapshot_date"])
    merged = merged.merge(data["core_loans"][["loan_id", "currency"]], on="loan_id")
    pln = merged[merged["currency"] == "PLN"]
    assert (pln["amount_pln"] == pln["outstanding_orig_ccy"]).all()
    # FX loans are converted, so the PLN amount must be larger than the original amount.
    fx = merged[merged["currency"] != "PLN"]
    assert (fx["amount_pln"] > fx["outstanding_orig_ccy"] * 3.5).all()
