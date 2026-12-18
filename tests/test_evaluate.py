"""Tests for pipeline/evaluate.py (Step 10). Needs PostgreSQL."""

import pytest

from pipeline import evaluate as evaluator


@pytest.fixture(scope="module")
def result(db):
    return evaluator.evaluate(db)


def test_precision_and_recall_at_least_090(result):
    """Done-when criterion: >= 0.9 for each injected break type."""
    for row in result["scores"].itertuples():
        assert row.injected > 0, row.break_type
        assert row.precision >= 0.9, row.break_type
        assert row.recall >= 0.9, row.break_type


def test_explained_between_85_and_95_percent(result):
    """Done-when criterion: 85-95% of the gap explained, and never 100%."""
    assert 85 <= result["explained"]["explained_pct"] <= 95
    assert result["explained"]["unexplained_pln"] > 0


def test_amounts_add_up(result):
    explained = result["explained"]
    assert explained["explained_pln"] + explained["unexplained_pln"] == pytest.approx(explained["gross_gap_pln"])
    # Offsetting errors: the gross gap is much larger than the net gap.
    assert explained["gross_gap_pln"] > abs(explained["net_gap_pln"])


def test_report_is_written(result, tmp_path):
    report = tmp_path / "recon_evaluation.md"
    evaluator.write_report(result, report)
    text = report.read_text(encoding="utf-8")
    assert "# Reconciliation evaluation" in text
    for break_type in evaluator.BREAK_TYPES:
        assert f"`{break_type}`" in text
