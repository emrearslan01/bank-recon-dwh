"""Score the reconciliation against the ground truth.

Usage:
    python -m pipeline.run evaluate

Compares what the reconciliation FOUND (recon.loan_month, recon.orphan_gl)
with what the generator really INJECTED (data/ground_truth/breaks.csv) and
writes docs/recon_evaluation.md.

Two questions are answered:

1. Is each break type detected correctly?
       precision = of the rows the engine labelled X, how many really are X
       recall    = of the rows that really are X, how many did the engine label X

2. How much of the Core-vs-GL gap is explained?
       explained % = sum of |diff| with a named break type
                     / sum of |diff| of all rows outside the tolerance
   Absolute values are used on purpose. With signed values a missing
   posting (-) and a duplicate (+) would cancel out and hide each other.
"""

from pathlib import Path

import pandas as pd
import psycopg

from pipeline.db import PROJECT_ROOT

TRUTH_PATH = PROJECT_ROOT / "data" / "ground_truth" / "breaks.csv"
REPORT_PATH = PROJECT_ROOT / "docs" / "recon_evaluation.md"

# A manual adjustment leaves no trace in the data, so the correct answer of
# the engine for such a row is UNEXPLAINED.
TRUTH_TO_EXPECTED = {"MANUAL_ADJUSTMENT": "UNEXPLAINED"}

BREAK_TYPES = ["MISSING_IN_GL", "DUPLICATE_POSTING", "WRITE_OFF_TIMING", "FX_RATE_DATE",
               "CUT_OFF", "ORPHAN_GL", "UNEXPLAINED"]


def read_table(conn: psycopg.Connection, query: str) -> pd.DataFrame:
    """Run a query and return the result as a DataFrame."""
    cursor = conn.execute(query)
    columns = [column.name for column in cursor.description]
    return pd.DataFrame(cursor.fetchall(), columns=columns)


def load_labels(conn: psycopg.Connection, truth_path: Path) -> pd.DataFrame:
    """One row per reconciled item with two labels: predicted and expected.

    Loan-level items are matched on (loan_id, month_end).
    Orphan GL entries have no loan, so they are matched on (month_end, amount).
    """
    truth = pd.read_csv(truth_path)
    truth["expected"] = truth["break_type"].replace(TRUTH_TO_EXPECTED)

    # ---- loan-level -------------------------------------------------------
    found = read_table(
        conn,
        "SELECT loan_id, month_end::text AS month_end, break_type AS predicted, "
        "       diff_pln::float8 AS diff_pln FROM recon.loan_month",
    )
    truth_loans = truth.dropna(subset=["loan_id"])[["loan_id", "month_end", "expected"]]
    # outer join: also catches a ground-truth row the recon does not contain at all
    loans = found.merge(truth_loans, on=["loan_id", "month_end"], how="outer")
    loans["predicted"] = loans["predicted"].fillna("MATCHED")
    loans["expected"] = loans["expected"].fillna("MATCHED")   # not in the answer key = no break
    loans["diff_pln"] = loans["diff_pln"].fillna(0.0)

    # ---- orphan entries ---------------------------------------------------
    found_orphans = read_table(
        conn, "SELECT month_end::text AS month_end, amount_pln::float8 AS diff_pln FROM recon.orphan_gl")
    found_orphans["predicted"] = "ORPHAN_GL"
    truth_orphans = truth[truth["break_type"] == "ORPHAN_GL"][["month_end", "expected_diff_pln"]]
    truth_orphans = truth_orphans.rename(columns={"expected_diff_pln": "diff_pln"})
    truth_orphans["expected"] = "ORPHAN_GL"
    orphans = found_orphans.merge(truth_orphans, on=["month_end", "diff_pln"], how="outer")
    orphans["predicted"] = orphans["predicted"].fillna("MATCHED")
    orphans["expected"] = orphans["expected"].fillna("MATCHED")

    columns = ["month_end", "predicted", "expected", "diff_pln"]
    return pd.concat([loans[columns], orphans[columns]], ignore_index=True)


def score_by_type(labels: pd.DataFrame) -> pd.DataFrame:
    """Precision and recall for every break type."""
    rows = []
    for break_type in BREAK_TYPES:
        predicted = labels["predicted"] == break_type
        expected = labels["expected"] == break_type
        true_positives = int((predicted & expected).sum())
        rows.append(
            {
                "break_type": break_type,
                "injected": int(expected.sum()),
                "detected": int(predicted.sum()),
                "correct": true_positives,
                "precision": true_positives / predicted.sum() if predicted.sum() else 0.0,
                "recall": true_positives / expected.sum() if expected.sum() else 0.0,
            }
        )
    return pd.DataFrame(rows)


def explained_share(labels: pd.DataFrame) -> dict:
    """How much of the gross gap has a named reason (absolute amounts)."""
    breaks = labels[labels["predicted"] != "MATCHED"]
    gross = breaks["diff_pln"].abs().sum()
    unexplained = breaks.loc[breaks["predicted"] == "UNEXPLAINED", "diff_pln"].abs().sum()
    return {
        "gross_gap_pln": gross,
        "explained_pln": gross - unexplained,
        "unexplained_pln": unexplained,
        "explained_pct": 100 * (gross - unexplained) / gross,
        "net_gap_pln": labels["diff_pln"].sum(),     # signed: what the totals show
    }


def explained_by_month(labels: pd.DataFrame) -> pd.DataFrame:
    breaks = labels[labels["predicted"] != "MATCHED"].copy()
    breaks["abs_diff"] = breaks["diff_pln"].abs()
    breaks["abs_unexplained"] = breaks["abs_diff"].where(breaks["predicted"] == "UNEXPLAINED", 0.0)
    monthly = breaks.groupby("month_end")[["abs_diff", "abs_unexplained"]].sum()
    monthly["explained_pct"] = 100 * (1 - monthly["abs_unexplained"] / monthly["abs_diff"])
    return monthly.reset_index()


def evaluate(conn: psycopg.Connection, truth_path: Path = TRUTH_PATH) -> dict:
    """Calculate all metrics. Returns a dict that tests and the report use."""
    labels = load_labels(conn, truth_path)
    return {
        "scores": score_by_type(labels),
        "explained": explained_share(labels),
        "monthly": explained_by_month(labels),
        "items": len(labels),
        "accuracy": float((labels["predicted"] == labels["expected"]).mean()),
    }


def write_report(result: dict, report_path: Path = REPORT_PATH) -> None:
    scores, explained, monthly = result["scores"], result["explained"], result["monthly"]
    injected = scores[scores["break_type"] != "UNEXPLAINED"]

    lines = [
        "# Reconciliation evaluation",
        "",
        "Generated by `python -m pipeline.run evaluate`. Do not edit by hand.",
        "",
        "## Headline numbers",
        "",
        f"- **{explained['explained_pct']:.1f}%** of the gross Core-vs-GL gap is explained automatically.",
        f"- **Precision {injected['precision'].min():.2f} / recall {injected['recall'].min():.2f}** "
        "(lowest value over all injected break types).",
        f"- {result['items']:,} loan-months and GL entries reconciled; "
        f"{result['accuracy'] * 100:.2f}% received the correct label.",
        "",
        "## Break detection vs ground truth",
        "",
        "| Break type | Injected | Detected | Correct | Precision | Recall |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in scores.itertuples():
        lines.append(
            f"| `{row.break_type}` | {row.injected:,} | {row.detected:,} | {row.correct:,} "
            f"| {row.precision:.3f} | {row.recall:.3f} |"
        )
    lines += [
        "",
        "`UNEXPLAINED` is compared with the injected manual adjustments, which leave no trace in the",
        "data: labelling them UNEXPLAINED is the correct answer.",
        "",
        "## How much of the gap is explained",
        "",
        "| Measure | PLN |",
        "|---|---:|",
        f"| Gross gap (sum of absolute differences outside the tolerance) | {explained['gross_gap_pln']:,.2f} |",
        f"| Explained by a named break type | {explained['explained_pln']:,.2f} |",
        f"| Unexplained | {explained['unexplained_pln']:,.2f} |",
        f"| **Explained %** | **{explained['explained_pct']:.1f}%** |",
        f"| Net gap (signed, GL minus Core, all months added) | {explained['net_gap_pln']:,.2f} |",
        "",
        "The gross gap uses absolute values. In the net gap, missing postings (negative) and duplicate",
        "postings (positive) cancel each other out, so it understates the real problem.",
        "",
        f"Explained % per month ranges from {monthly['explained_pct'].min():.1f}% "
        f"to {monthly['explained_pct'].max():.1f}%.",
        "",
        "| Month-end | Gross gap (PLN) | Explained % |",
        "|---|---:|---:|",
    ]
    for row in monthly.itertuples():
        lines.append(f"| {row.month_end} | {row.abs_diff:,.2f} | {row.explained_pct:.1f}% |")
    lines += [
        "",
        "## How to read these numbers",
        "",
        "The breaks are synthetic: the generator that injects them and the rules that detect them were",
        "written from the same definitions, and every loan-month carries at most one break. Scores",
        "close to 1.00 are therefore expected. They prove that the rules are implemented correctly and",
        "do not confuse one break type with another, even with rounding noise in the data. They do not",
        "predict the score on real bank data, where breaks overlap, have unknown causes and new",
        "patterns appear. In a real project the unexplained items would be reviewed by accountants and",
        "turned into new rules.",
        "",
    ]
    report_path.write_text("\n".join(lines), encoding="utf-8", newline="\n")
