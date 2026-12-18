"""Download real EUR and CHF exchange rates from the Polish central bank (NBP).

Usage:
    python -m generator.fetch_nbp

Output: data/reference/fx_rates.csv with columns
    rate_date, currency, mid_rate, source

- One row per currency per BUSINESS DAY in the configured period.
- source = NBP              -> real rate published by NBP (Table A, mid rate)
- source = CARRIED_FORWARD  -> NBP has no rate for that day yet (a future date),
                               so the last published rate is repeated.
                               Re-run the script later to replace these.

The CSV is committed to git. If the NBP API cannot be reached, the script
keeps the existing file, so the pipeline also works offline.
"""

import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests
import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SETTINGS_PATH = PROJECT_ROOT / "config" / "settings.yaml"
OUTPUT_PATH = PROJECT_ROOT / "data" / "reference" / "fx_rates.csv"

CURRENCIES = ["EUR", "CHF"]

# NBP API: Table A = mid rates of the main currencies.
NBP_URL = "https://api.nbp.pl/api/exchangerates/rates/a/{code}/{start}/{end}/?format=json"
MAX_DAYS_PER_REQUEST = 93  # API limit; longer ranges return HTTP 400

# Polish public holidays in 2025-2026. NBP publishes no rates on these days.
# Written out explicitly (instead of calculated) so the list is easy to read
# and check. Holidays that fall on a weekend are included for completeness.
POLISH_HOLIDAYS = {
    # 2025
    date(2025, 1, 1),    # New Year
    date(2025, 1, 6),    # Epiphany
    date(2025, 4, 20),   # Easter Sunday
    date(2025, 4, 21),   # Easter Monday
    date(2025, 5, 1),    # Labour Day
    date(2025, 5, 3),    # Constitution Day
    date(2025, 6, 8),    # Whit Sunday
    date(2025, 6, 19),   # Corpus Christi
    date(2025, 8, 15),   # Assumption / Armed Forces Day
    date(2025, 11, 1),   # All Saints
    date(2025, 11, 11),  # Independence Day
    date(2025, 12, 24),  # Christmas Eve (public holiday since 2025)
    date(2025, 12, 25),  # Christmas Day
    date(2025, 12, 26),  # Second day of Christmas
    # 2026
    date(2026, 1, 1),
    date(2026, 1, 6),
    date(2026, 4, 5),    # Easter Sunday
    date(2026, 4, 6),    # Easter Monday
    date(2026, 5, 1),
    date(2026, 5, 3),
    date(2026, 5, 24),   # Whit Sunday
    date(2026, 6, 4),    # Corpus Christi
    date(2026, 8, 15),
    date(2026, 11, 1),
    date(2026, 11, 11),
    date(2026, 12, 24),
    date(2026, 12, 25),
    date(2026, 12, 26),
}


def is_business_day(day: date) -> bool:
    """Monday-Friday and not a Polish public holiday."""
    return day.weekday() < 5 and day not in POLISH_HOLIDAYS


def business_days(start: date, end: date) -> list[date]:
    """All business days from start to end (both included)."""
    days = []
    day = start
    while day <= end:
        if is_business_day(day):
            days.append(day)
        day += timedelta(days=1)
    return days


def fetch_currency(code: str, start: date, end: date) -> list[dict]:
    """Download all published rates for one currency between start and end.

    The API allows at most 93 days per request, so we walk through the
    period in windows. Dates in the future are not requested at all.
    """
    end = min(end, date.today())  # NBP answers HTTP 400 for future dates
    rows = []
    window_start = start
    while window_start <= end:
        window_end = min(window_start + timedelta(days=MAX_DAYS_PER_REQUEST - 1), end)
        url = NBP_URL.format(code=code.lower(), start=window_start, end=window_end)
        response = requests.get(url, timeout=30)

        # 404 = "no rates in this window" (e.g. only a weekend). Not an error.
        if response.status_code != 404:
            response.raise_for_status()
            for rate in response.json()["rates"]:
                rows.append(
                    {
                        "rate_date": date.fromisoformat(rate["effectiveDate"]),
                        "currency": code,
                        "mid_rate": rate["mid"],
                    }
                )
        window_start = window_end + timedelta(days=1)
    return rows


def build_rate_table(published: pd.DataFrame, start: date, end: date) -> pd.DataFrame:
    """Turn the published rates into one row per currency per business day.

    Business days without a published rate (future dates) get the last
    published rate and source = CARRIED_FORWARD.
    """
    all_days = pd.DataFrame({"rate_date": business_days(start, end)})
    parts = []
    for code in CURRENCIES:
        one = published[published["currency"] == code]
        # Left join: keep every business day, even if NBP has no rate for it.
        merged = all_days.merge(one, on="rate_date", how="left")
        merged["source"] = merged["mid_rate"].notna().map(
            {True: "NBP", False: "CARRIED_FORWARD"}
        )
        merged["currency"] = code
        merged["mid_rate"] = merged["mid_rate"].ffill()  # repeat last known rate
        parts.append(merged)
    result = pd.concat(parts, ignore_index=True)
    return result[["rate_date", "currency", "mid_rate", "source"]]


def main() -> None:
    settings = yaml.safe_load(SETTINGS_PATH.read_text(encoding="utf-8"))
    start = date.fromisoformat(settings["period"]["start_date"])
    end = date.fromisoformat(settings["period"]["end_date"])

    try:
        rows = []
        for code in CURRENCIES:
            print(f"Downloading {code} rates from NBP ...")
            rows.extend(fetch_currency(code, start, end))
    except requests.RequestException as error:
        # Network problem: fall back to the committed file if we have one.
        print(f"WARNING: NBP API not reachable ({error}).")
        if OUTPUT_PATH.exists():
            print(f"Keeping cached file: {OUTPUT_PATH}")
            return
        print("ERROR: no cached fx_rates.csv either.")
        sys.exit(1)

    published = pd.DataFrame(rows)
    table = build_rate_table(published, start, end)

    if table["mid_rate"].isna().any():
        # Only possible if the very first business day has no rate.
        print("ERROR: some business days have no rate to carry forward.")
        sys.exit(1)

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    # lineterminator="\n" -> identical file on Windows and Linux (clean git diffs)
    table.to_csv(OUTPUT_PATH, index=False, lineterminator="\n")

    carried = (table["source"] == "CARRIED_FORWARD").sum()
    print(f"Wrote {len(table)} rows to {OUTPUT_PATH}")
    print(f"  from NBP: {len(table) - carried}, carried forward: {carried}")


if __name__ == "__main__":
    main()
