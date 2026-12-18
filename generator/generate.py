"""Generate the synthetic source data for Kestrel Bank (clean, no breaks).

Usage:
    python -m pipeline.run generate        (or: python -m generator.generate)

Writes six CSV files to data/raw/:
    core_customers.csv, core_loans.csv, core_loan_balances.csv,
    core_transactions.csv, gl_entries.csv, fx_rates.csv

How the data is made
--------------------
1. Customers and loans are drawn at random (seed 42 -> always the same).
2. Every loan is SIMULATED month by month from its start date:
     - normal month:     the instalment is paid, the balance goes down
     - delinquent month: nothing is paid, days past due (DPD) grows
     - a delinquent loan can "cure" (pay again) or, after 180+ DPD,
       be written off
   Balances and transactions come from the same simulation, so they
   always agree with each other.
3. The General Ledger posts every month-end balance in PLN, using the
   NBP rate of the month-end. In this step Core and GL match exactly;
   the deliberate errors are added later by breaks.py.

Simplification: transactions carry PRINCIPAL only. A REPAYMENT of 500
reduces the outstanding balance by exactly 500. Interest is used to
calculate a realistic instalment plan, but interest income itself is not
part of this project (in a real bank it is posted to other GL accounts).
"""

import calendar
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SETTINGS_PATH = PROJECT_ROOT / "config" / "settings.yaml"
FX_REFERENCE_PATH = PROJECT_ROOT / "data" / "reference" / "fx_rates.csv"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "data" / "raw"

# Real Polish cities with population in thousands (used as weights).
CITIES = {
    "Warszawa": 1860, "Kraków": 800, "Wrocław": 670, "Łódź": 660, "Poznań": 540,
    "Gdańsk": 490, "Szczecin": 390, "Bydgoszcz": 330, "Lublin": 330, "Białystok": 290,
    "Katowice": 280, "Gdynia": 240, "Częstochowa": 210, "Radom": 200, "Rzeszów": 200,
    "Toruń": 195, "Sosnowiec": 190, "Kielce": 185, "Gliwice": 170, "Olsztyn": 170,
}
FIRST_NAMES = [
    "Anna", "Katarzyna", "Maria", "Agnieszka", "Małgorzata", "Ewa", "Barbara", "Magdalena",
    "Joanna", "Aleksandra", "Zofia", "Julia", "Monika", "Natalia", "Karolina",
    "Piotr", "Krzysztof", "Andrzej", "Tomasz", "Jan", "Paweł", "Michał", "Marcin",
    "Jakub", "Adam", "Łukasz", "Mateusz", "Wojciech", "Kamil", "Rafał",
]
# Surnames that have the same form for men and women.
LAST_NAMES = [
    "Nowak", "Wójcik", "Kowalczyk", "Woźniak", "Mazur", "Krawczyk", "Kaczmarek", "Zając",
    "Król", "Wieczorek", "Wróbel", "Stępień", "Dudek", "Adamczyk", "Pawlak", "Sikora",
    "Walczak", "Baran", "Michalak", "Szewczyk", "Pietrzak", "Duda", "Marciniak", "Bąk",
    "Włodarczyk", "Chmiel", "Kubiak", "Wilk", "Lis", "Kołodziej",
]
COMPANY_SUFFIXES = ["Sp. z o.o.", "Transport", "Budownictwo", "Handel", "Usługi", "Logistyka"]

# Rough rates, only used to turn a PLN-sized loan amount into EUR/CHF.
APPROX_RATE = {"PLN": 1.0, "EUR": 4.3, "CHF": 4.6}


# --------------------------------------------------------------------------
# Small date helpers
# --------------------------------------------------------------------------
def month_end(year: int, month: int) -> date:
    """Last calendar day of a month, e.g. (2025, 2) -> 2025-02-28."""
    return date(year, month, calendar.monthrange(year, month)[1])


def next_month(year: int, month: int) -> tuple[int, int]:
    return (year + 1, 1) if month == 12 else (year, month + 1)


def random_dates(rng, first: date, last: date, size: int) -> list[date]:
    """`size` random dates between first and last (both included)."""
    offsets = rng.integers(0, (last - first).days + 1, size=size)
    return [first + timedelta(days=int(offset)) for offset in offsets]


# --------------------------------------------------------------------------
# 1. Loans and customers
# --------------------------------------------------------------------------
def make_loans(rng, settings) -> pd.DataFrame:
    """Draw the static attributes of every loan (no balances yet)."""
    gen = settings["generator"]
    n_loans = settings["sizes"]["loans"]
    last_start = date.fromisoformat(gen["last_start_date"])

    products = list(gen["product_mix"].keys())
    product_of_loan = rng.choice(products, size=n_loans, p=list(gen["product_mix"].values()))

    rows = []
    for i in range(n_loans):
        product = str(product_of_loan[i])
        cfg = gen["products"][product]

        currencies = list(cfg["currency_probs"].keys())
        currency = str(rng.choice(currencies, p=list(cfg["currency_probs"].values())))

        # Log-normal: most loans near the median, a few much larger.
        principal_pln = cfg["median_principal_pln"] * np.exp(rng.normal(0, 0.5))
        principal = round(principal_pln / APPROX_RATE[currency], -2)  # nearest 100

        rate_low, rate_high = cfg["interest_rate"][currency]
        term_low, term_high = cfg["term_months"]
        term_months = int(rng.integers(term_low, term_high + 1))

        first_start = date.fromisoformat(cfg["first_start_date"])
        start_date = random_dates(rng, first_start, last_start, 1)[0]

        # Maturity = same day of month, term_months later.
        total = start_date.year * 12 + (start_date.month - 1) + term_months
        mat_year, mat_month = total // 12, total % 12 + 1
        mat_day = min(start_date.day, calendar.monthrange(mat_year, mat_month)[1])

        # Day of month on which the instalment is due. 0 means "last day of month".
        is_eom_payer = rng.random() < gen["eom_payer_share"]
        pay_day = 0 if is_eom_payer else int(rng.integers(1, 29))

        rows.append(
            {
                "loan_id": f"L{i + 1:07d}",
                "product": product,
                "currency": currency,
                "principal": float(max(principal, 1000.0)),
                "interest_rate": round(float(rng.uniform(rate_low, rate_high)), 4),
                "start_date": start_date,
                "maturity_date": date(mat_year, mat_month, mat_day),
                "term_months": term_months,  # helper columns, not exported
                "pay_day": pay_day,
            }
        )
    return pd.DataFrame(rows)


def make_customers(rng, settings, loans: pd.DataFrame) -> pd.DataFrame:
    """Create customers and give every loan a customer_id (changes `loans`).

    SME_LOAN loans go to SME customers; mortgages and consumer loans go to
    RETAIL customers. A customer can have several loans or none.
    """
    n_customers = settings["sizes"]["customers"]
    n_sme = int(n_customers * settings["generator"]["sme_customer_share"])
    period_start = date.fromisoformat(settings["period"]["start_date"])

    customer_ids = [f"C{i + 1:06d}" for i in range(n_customers)]
    segments = ["SME"] * n_sme + ["RETAIL"] * (n_customers - n_sme)
    sme_ids = np.array(customer_ids[:n_sme])
    retail_ids = np.array(customer_ids[n_sme:])

    is_sme_loan = (loans["product"] == "SME_LOAN").to_numpy()
    owner = np.empty(len(loans), dtype=object)
    owner[is_sme_loan] = rng.choice(sme_ids, size=is_sme_loan.sum())
    owner[~is_sme_loan] = rng.choice(retail_ids, size=(~is_sme_loan).sum())
    loans["customer_id"] = owner

    cities = rng.choice(
        list(CITIES.keys()), size=n_customers,
        p=np.array(list(CITIES.values())) / sum(CITIES.values()),
    )
    first_names = rng.choice(FIRST_NAMES, size=n_customers)
    last_names = rng.choice(LAST_NAMES, size=n_customers)
    suffixes = rng.choice(COMPANY_SUFFIXES, size=n_customers)

    # A customer is onboarded some time BEFORE their first loan starts.
    first_loan_start = loans.groupby("customer_id")["start_date"].min().to_dict()
    days_before = rng.integers(0, 1500, size=n_customers)
    no_loan_dates = random_dates(rng, date(2012, 1, 1), period_start, n_customers)

    rows = []
    for i, customer_id in enumerate(customer_ids):
        if segments[i] == "SME":
            full_name = f"{last_names[i]} {suffixes[i]}"
        else:
            full_name = f"{first_names[i]} {last_names[i]}"

        if customer_id in first_loan_start:
            onboarding = first_loan_start[customer_id] - timedelta(days=int(days_before[i]))
        else:
            onboarding = no_loan_dates[i]

        rows.append(
            {
                "customer_id": customer_id,
                "full_name": full_name,
                "segment": segments[i],
                "city": str(cities[i]),
                "onboarding_date": onboarding,
            }
        )
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------
# 2. Month-by-month simulation of one loan
# --------------------------------------------------------------------------
def simulate_loan(rng, loan, gen, period_start: date, period_end: date):
    """Simulate one loan from its start date to the end of the period.

    Returns (status, write_off_date, balance_rows, transaction_rows).
    The simulation starts at the loan's start date (maybe years before the
    period) so that the opening balance and DPD are realistic, but only
    rows INSIDE the reporting period are returned.
    """
    loan_id = loan["loan_id"]
    balance = loan["principal"]
    monthly_rate = loan["interest_rate"] / 12
    # Annuity formula: the fixed monthly instalment (principal + interest).
    instalment = balance * monthly_rate / (1 - (1 + monthly_rate) ** -loan["term_months"])

    default_prob = gen["products"][loan["product"]]["monthly_default_prob"]
    cure = gen["cure_prob"]
    fees = gen["fees"]

    balances = []       # (loan_id, snapshot_date, outstanding, dpd)
    transactions = []   # (loan_id, date, txn_type, amount)
    status = "ACTIVE"
    write_off_date = None
    first_missed_due = None   # due date of the oldest unpaid instalment
    dpd = 0

    start = loan["start_date"]
    if start >= period_start:
        transactions.append((loan_id, start, "DISBURSEMENT", balance))
        fee = round(balance * fees["origination_rate"], 2)
        transactions.append((loan_id, start, "FEE", fee))

    year, month = start.year, start.month
    is_start_month = True
    while True:
        snapshot = month_end(year, month)
        if snapshot > period_end:
            break

        if not is_start_month:  # the first instalment is due the month after the start
            due = snapshot if loan["pay_day"] == 0 else date(year, month, loan["pay_day"])
            u_default, u_cure, u_write_off = rng.random(3)
            pays = True

            if first_missed_due is None:
                # Healthy loan: small chance to miss this instalment.
                if u_default < default_prob:
                    first_missed_due = due
                    pays = False
            else:
                # Delinquent loan: write off, cure, or stay delinquent.
                # `dpd` still holds the value from the previous month-end.
                if dpd > gen["write_off_min_dpd"] and u_write_off < gen["write_off_prob"]:
                    write_off_date = date(year, month, 25)
                    if write_off_date >= period_start:
                        transactions.append((loan_id, write_off_date, "WRITE_OFF", balance))
                    balance = 0.0
                    status = "WRITTEN_OFF"
                    break

                if dpd <= 30:
                    cure_prob = cure["dpd_up_to_30"]
                elif dpd <= 90:
                    cure_prob = cure["dpd_31_to_90"]
                else:
                    cure_prob = cure["dpd_over_90"]

                if u_cure < cure_prob:
                    first_missed_due = None   # back to normal
                else:
                    pays = False

            if pays:
                interest = balance * monthly_rate
                principal_part = round(instalment - interest, 2)
                # Last instalment: pay off whatever is left (also avoids tiny leftovers).
                if principal_part >= balance - 1.0:
                    principal_part = balance
                balance = round(balance - principal_part, 2)
                if due >= period_start:
                    transactions.append((loan_id, due, "REPAYMENT", principal_part))
            elif snapshot >= period_start:
                transactions.append((loan_id, date(year, month, 20), "FEE", float(fees["late_fee"])))

            if loan["product"] == "SME_LOAN" and snapshot >= period_start:
                transactions.append((loan_id, date(year, month, 10), "FEE", float(fees["sme_service_fee"])))

        if balance == 0:
            status = "CLOSED"   # fully repaid: no balance row from now on
            break

        dpd = (snapshot - first_missed_due).days if first_missed_due else 0
        if snapshot >= period_start:
            balances.append((loan_id, snapshot, balance, dpd))

        year, month = next_month(year, month)
        is_start_month = False

    return status, write_off_date, balances, transactions


# --------------------------------------------------------------------------
# 3. General Ledger
# --------------------------------------------------------------------------
def month_end_rates(fx: pd.DataFrame, month_ends: list[date]) -> dict:
    """FX rate to use for each (currency, month-end).

    Rule: the LAST published rate ON OR BEFORE the month-end. A month-end
    on a Saturday therefore uses Friday's rate. PLN is always 1.
    """
    rates = {}
    for snapshot in month_ends:
        rates[("PLN", snapshot)] = 1.0
        for currency in ["EUR", "CHF"]:
            eligible = fx[(fx["currency"] == currency) & (fx["rate_date"] <= snapshot)]
            rates[(currency, snapshot)] = float(eligible.sort_values("rate_date")["mid_rate"].iloc[-1])
    return rates


def make_gl_entries(balances: pd.DataFrame, loans: pd.DataFrame, fx: pd.DataFrame, settings) -> pd.DataFrame:
    """One GL entry per loan per month-end: the balance converted to PLN."""
    month_ends = sorted(balances["snapshot_date"].unique())
    rates = month_end_rates(fx, month_ends)

    merged = balances.merge(loans[["loan_id", "product", "currency"]], on="loan_id")
    rate = [rates[(c, d)] for c, d in zip(merged["currency"], merged["snapshot_date"])]

    gl = pd.DataFrame(
        {
            "posting_date": merged["snapshot_date"],
            "gl_account": merged["product"].map(settings["gl_accounts"]),
            "loan_ref": merged["loan_id"],
            "amount_pln": (merged["outstanding_orig_ccy"] * rate).round(2),
            "description": "Month-end loan balance",
        }
    )
    gl = gl.sort_values(["posting_date", "loan_ref"]).reset_index(drop=True)
    gl.insert(0, "entry_id", [f"G{i + 1:08d}" for i in range(len(gl))])
    return gl


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def generate(output_dir: Path = DEFAULT_OUTPUT_DIR) -> dict:
    """Create all CSV files in output_dir. Returns {table name: row count}."""
    settings = yaml.safe_load(SETTINGS_PATH.read_text(encoding="utf-8"))
    period_start = date.fromisoformat(settings["period"]["start_date"])
    period_end = date.fromisoformat(settings["period"]["end_date"])

    # One random generator for everything. Same seed + same order of calls
    # = identical data on every run and every machine.
    rng = np.random.default_rng(settings["seed"])

    loans = make_loans(rng, settings)
    customers = make_customers(rng, settings, loans)

    balance_rows, txn_rows, statuses, write_off_dates = [], [], [], []
    for loan in loans.to_dict("records"):
        status, write_off_date, loan_balances, loan_txns = simulate_loan(
            rng, loan, settings["generator"], period_start, period_end
        )
        statuses.append(status)
        write_off_dates.append(write_off_date)
        balance_rows.extend(loan_balances)
        txn_rows.extend(loan_txns)

    loans["status"] = statuses
    loans["write_off_date"] = write_off_dates

    balances = pd.DataFrame(
        balance_rows, columns=["loan_id", "snapshot_date", "outstanding_orig_ccy", "days_past_due"]
    )

    transactions = pd.DataFrame(txn_rows, columns=["loan_id", "txn_date", "txn_type", "amount_orig_ccy"])
    # Add a time of day between 08:00 and 17:59 so txn_ts is a real timestamp.
    seconds = rng.integers(8 * 3600, 18 * 3600, size=len(transactions))
    transactions["txn_ts"] = [
        datetime.combine(day, datetime.min.time()) + timedelta(seconds=int(s))
        for day, s in zip(transactions["txn_date"], seconds)
    ]
    transactions = transactions.sort_values(["txn_ts", "loan_id", "txn_type"]).reset_index(drop=True)
    transactions["txn_id"] = [f"T{i + 1:08d}" for i in range(len(transactions))]
    transactions = transactions[["txn_id", "loan_id", "txn_ts", "txn_type", "amount_orig_ccy"]]

    fx = pd.read_csv(FX_REFERENCE_PATH)
    fx["rate_date"] = pd.to_datetime(fx["rate_date"]).dt.date
    gl_entries = make_gl_entries(balances, loans, fx, settings)

    loans = loans[
        ["loan_id", "customer_id", "product", "currency", "principal", "interest_rate",
         "start_date", "maturity_date", "status", "write_off_date"]
    ]

    tables = {
        "core_customers": customers,
        "core_loans": loans,
        "core_loan_balances": balances,
        "core_transactions": transactions,
        "gl_entries": gl_entries,
        "fx_rates": fx,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    for name, table in tables.items():
        # UTF-8 for Polish letters; "\n" line endings so Windows and Linux
        # produce byte-identical files.
        table.to_csv(output_dir / f"{name}.csv", index=False, encoding="utf-8", lineterminator="\n")

    return {name: len(table) for name, table in tables.items()}


def main() -> None:
    counts = generate()
    print(f"Wrote CSV files to {DEFAULT_OUTPUT_DIR}")
    for name, count in counts.items():
        print(f"  {name:<20} {count:>8,} rows")


if __name__ == "__main__":
    main()
