"""Tests for generator/breaks.py (Step 4).

Generates clean data into a temporary folder, keeps a copy of the clean GL
(= the Core balance in PLN), injects the breaks and compares.
"""

import hashlib
from pathlib import Path

import pandas as pd
import pytest
import yaml

from generator.breaks import inject_breaks
from generator.generate import generate

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SETTINGS = yaml.safe_load((PROJECT_ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))
CFG = SETTINGS["breaks"]
TOLERANCE = SETTINGS["recon"]["tolerance_pln"]


@pytest.fixture(scope="module")
def result(tmp_path_factory) -> dict:
    raw_dir = tmp_path_factory.mktemp("raw")
    truth_dir = tmp_path_factory.mktemp("truth")
    generate(raw_dir)
    clean_gl = pd.read_csv(raw_dir / "gl_entries.csv")   # before breaks: equals Core in PLN
    inject_breaks(raw_dir, truth_dir)

    gl = pd.read_csv(raw_dir / "gl_entries.csv")
    truth = pd.read_csv(truth_dir / "breaks.csv")

    # Compare Core and GL per loan x month-end (outer join keeps one-sided rows).
    core = clean_gl.groupby(["loan_ref", "posting_date"], as_index=False)["amount_pln"].sum()
    core = core.rename(columns={"amount_pln": "core_pln"})
    gl_side = gl.dropna(subset=["loan_ref"]).groupby(["loan_ref", "posting_date"], as_index=False).agg(
        gl_pln=("amount_pln", "sum"), entry_count=("entry_id", "count")
    )
    compare = core.merge(gl_side, on=["loan_ref", "posting_date"], how="outer").fillna(
        {"core_pln": 0, "gl_pln": 0, "entry_count": 0}
    )
    compare["diff"] = (compare["gl_pln"] - compare["core_pln"]).round(2)
    compare = compare.rename(columns={"loan_ref": "loan_id", "posting_date": "month_end"})
    compare = compare.merge(truth.dropna(subset=["loan_id"]), on=["loan_id", "month_end"], how="left")

    return {"raw_dir": raw_dir, "truth_dir": truth_dir, "gl": gl, "truth": truth,
            "compare": compare, "core_rows": len(clean_gl), "loans": pd.read_csv(raw_dir / "core_loans.csv")}


def test_ground_truth_columns(result):
    assert list(result["truth"].columns) == ["loan_id", "month_end", "break_type", "expected_diff_pln"]


def test_one_break_per_loan_month(result):
    loan_level = result["truth"].dropna(subset=["loan_id"])
    assert not loan_level.duplicated(["loan_id", "month_end"]).any()


def test_expected_diff_equals_real_diff(result):
    """The answer key must describe what is really in the GL file."""
    broken = result["compare"].dropna(subset=["break_type"])
    assert ((broken["diff"] - broken["expected_diff_pln"]).abs() < 0.011).all()
    # Every real break is larger than the tolerance, otherwise recon could not see it.
    assert (broken["diff"].abs() > TOLERANCE).all()


def test_rows_without_break_still_match(result):
    """No break -> difference is zero or rounding noise below the tolerance."""
    untouched = result["compare"][result["compare"]["break_type"].isna()]
    assert (untouched["diff"].abs() < TOLERANCE).all()
    noise_share = (untouched["diff"] != 0).mean()
    assert abs(noise_share - CFG["rounding_noise_rate"]) < 0.005


def test_break_rates(result):
    """Number of breaks per type is close to the configured rate."""
    counts = result["truth"]["break_type"].value_counts()
    rows = result["core_rows"]
    assert counts["MISSING_IN_GL"] == pytest.approx(rows * CFG["missing_in_gl_rate"], rel=0.10)
    assert counts["DUPLICATE_POSTING"] == pytest.approx(rows * CFG["duplicate_posting_rate"], rel=0.10)
    assert counts["CUT_OFF"] == pytest.approx(rows * CFG["cut_off_rate"], rel=0.10)

    fx_loans = result["loans"][result["loans"]["currency"] != "PLN"]["loan_id"]
    fx_rows = result["compare"]["loan_id"].isin(fx_loans) & (result["compare"]["core_pln"] > 0)
    assert counts["FX_RATE_DATE"] == pytest.approx(fx_rows.sum() * CFG["fx_rate_date_rate"], rel=0.15)


def test_break_shapes(result):
    compare = result["compare"]
    missing = compare[compare["break_type"] == "MISSING_IN_GL"]
    assert (missing["entry_count"] == 0).all()

    duplicate = compare[compare["break_type"] == "DUPLICATE_POSTING"]
    assert (duplicate["entry_count"] == 2).all()
    assert ((duplicate["gl_pln"] - 2 * duplicate["core_pln"]).abs() < 0.011).all()

    fx_loans = set(result["loans"][result["loans"]["currency"] != "PLN"]["loan_id"])
    fx_breaks = compare[compare["break_type"] == "FX_RATE_DATE"]
    assert set(fx_breaks["loan_id"]) <= fx_loans

    cut_off = compare[compare["break_type"] == "CUT_OFF"]
    assert (cut_off["diff"] > 0).all()   # GL has not booked the repayment yet -> GL is higher


def test_write_off_timing(result):
    """GL carries a balance for a written-off loan where Core has none."""
    compare = result["compare"]
    late = compare[compare["break_type"] == "WRITE_OFF_TIMING"]
    assert len(late) > 0
    assert (late["core_pln"] == 0).all() and (late["gl_pln"] > 0).all()

    loans = result["loans"].set_index("loan_id")
    assert (loans.loc[late["loan_id"], "status"] == "WRITTEN_OFF").all()
    assert (late["month_end"].to_numpy() >= loans.loc[late["loan_id"], "write_off_date"].to_numpy()).all()
    assert late.groupby("loan_id").size().between(1, 2).all()   # 1-2 months

    # 40% of the written-off loans that still had a balance inside the period.
    period_loans = set(compare.loc[compare["core_pln"] > 0, "loan_id"])
    eligible = result["loans"][result["loans"]["write_off_date"].notna()
                               & result["loans"]["loan_id"].isin(period_loans)]
    assert late["loan_id"].nunique() == round(len(eligible) * CFG["write_off_timing_chance"])


def test_orphans(result):
    orphans = result["gl"][result["gl"]["loan_ref"].isna()]
    per_month = orphans.groupby("posting_date").size()
    low, high = SETTINGS["sizes"]["orphan_gl_per_month"]
    assert len(per_month) == 24
    assert per_month.between(low, high).all()
    assert (result["truth"]["break_type"] == "ORPHAN_GL").sum() == len(orphans)


def test_unexplained_exists(result):
    """Plan rule: UNEXPLAINED must not be zero."""
    assert (result["truth"]["break_type"] == "MANUAL_ADJUSTMENT").sum() > 0


def test_entry_ids_unique(result):
    assert result["gl"]["entry_id"].is_unique


def test_determinism(result, tmp_path):
    raw_dir, truth_dir = tmp_path / "raw", tmp_path / "truth"
    generate(raw_dir)
    inject_breaks(raw_dir, truth_dir)

    def file_hash(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    assert file_hash(raw_dir / "gl_entries.csv") == file_hash(result["raw_dir"] / "gl_entries.csv")
    assert file_hash(truth_dir / "breaks.csv") == file_hash(result["truth_dir"] / "breaks.csv")
