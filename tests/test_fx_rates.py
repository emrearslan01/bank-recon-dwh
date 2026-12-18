"""Tests for data/reference/fx_rates.csv (Step 2).

These read the committed CSV only: no network and no database needed.
"""

from datetime import date
from pathlib import Path

import pandas as pd
import yaml

from generator.fetch_nbp import business_days

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FX_PATH = PROJECT_ROOT / "data" / "reference" / "fx_rates.csv"
SETTINGS = yaml.safe_load((PROJECT_ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))


def load_rates() -> pd.DataFrame:
    rates = pd.read_csv(FX_PATH)
    rates["rate_date"] = pd.to_datetime(rates["rate_date"]).dt.date
    return rates


def test_columns():
    assert list(load_rates().columns) == ["rate_date", "currency", "mid_rate", "source"]


def test_every_business_day_has_eur_and_chf():
    rates = load_rates()
    start = date.fromisoformat(SETTINGS["period"]["start_date"])
    end = date.fromisoformat(SETTINGS["period"]["end_date"])
    expected_days = set(business_days(start, end))

    for currency in ["EUR", "CHF"]:
        actual_days = set(rates.loc[rates["currency"] == currency, "rate_date"])
        assert actual_days == expected_days, f"{currency}: business days do not match"


def test_no_duplicates():
    rates = load_rates()
    assert not rates.duplicated(subset=["rate_date", "currency"]).any()


def test_rates_are_plausible():
    # EUR/PLN and CHF/PLN have been between 3.5 and 5.5 for years.
    rates = load_rates()
    assert rates["mid_rate"].notna().all()
    assert rates["mid_rate"].between(3.5, 5.5).all()


def test_source_values():
    rates = load_rates()
    assert set(rates["source"]) <= {"NBP", "CARRIED_FORWARD"}
    # Carried-forward rows are only allowed AFTER the last real NBP rate.
    last_real = rates.loc[rates["source"] == "NBP", "rate_date"].max()
    carried = rates[rates["source"] == "CARRIED_FORWARD"]
    assert (carried["rate_date"] > last_real).all()
