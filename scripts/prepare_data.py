"""Turn the raw Online Retail II workbook into the star schema the report loads.

Usage:
    python scripts/prepare_data.py online_retail_ii.zip data

Every rule that removes rows is recorded in data/cleaning_log.csv with its row
count and value, so the report's totals can be traced back to the source file.
"""

import io
import sys
import zipfile
from pathlib import Path

import pandas as pd

SOURCE_COLUMNS = {
    "Invoice": "invoice",
    "StockCode": "stock_code",
    "Description": "description",
    "Quantity": "quantity",
    "InvoiceDate": "invoice_time",
    "Price": "unit_price",
    "Customer ID": "customer_id",
    "Country": "country",
}

# Real products have a five-digit code or one of these. Everything else is
# postage, fees, manual adjustments, vouchers, samples or tests.
PRODUCT_CODE = r"^(?:\d{5}.*|DCGS.*|PADS|SP1002)$"

# A customer is active if they bought within 90 days of the last date in the
# data, slipping away up to 180 days, and lapsed after that.
ACTIVE_DAYS = 90
LAPSED_DAYS = 180


def read_workbook(path):
    """Return one frame per yearly sheet, with tidy column names and types."""
    path = Path(path)
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as archive:
            name = next(n for n in archive.namelist() if n.endswith(".xlsx"))
            source = io.BytesIO(archive.read(name))
    else:
        source = path
    sheets = pd.read_excel(source, sheet_name=None, engine="calamine")
    return [tidy(sheet) for sheet in sheets.values()]


def tidy(sheet):
    frame = sheet.rename(columns=SOURCE_COLUMNS)[list(SOURCE_COLUMNS.values())].copy()
    for column in ("invoice", "stock_code"):
        frame[column] = frame[column].astype(str).str.strip().str.upper()
    frame["description"] = frame["description"].astype("string").str.strip()
    frame["customer_id"] = frame["customer_id"].astype("Int64")
    return frame


def value(frame):
    return round(float((frame["quantity"] * frame["unit_price"]).sum()), 2)


def clean(first_year, second_year):
    """Apply the cleaning rules. Returns the sales lines and a log of each rule."""
    log = [("Rows in the source workbook", len(first_year) + len(second_year),
            round(value(first_year) + value(second_year), 2))]

    def drop(frame, mask, rule):
        log.append((rule, -int(mask.sum()), -value(frame[mask])))
        return frame[~mask]

    # The second sheet starts by repeating the last days of the first one.
    second_year = drop(
        second_year,
        second_year["invoice_time"] <= first_year["invoice_time"].max(),
        "Repeated in both yearly sheets",
    )
    lines = pd.concat([first_year, second_year], ignore_index=True)

    lines = drop(lines, lines.duplicated(), "Exact duplicate lines")
    lines = drop(lines, lines["invoice"].str.startswith("A"), "Bad debt adjustments")
    lines = drop(lines, lines["unit_price"] <= 0, "Zero price (stock corrections and giveaways)")
    lines = drop(
        lines,
        ~lines["stock_code"].str.match(PRODUCT_CODE),
        "Not products (postage, fees, vouchers, manual entries, tests)",
    )
    log.append(("Rows in the report", len(lines), value(lines)))
    return lines, pd.DataFrame(log, columns=["rule", "rows", "value_gbp"])


def build_sales(lines):
    sales = pd.DataFrame({
        "invoice": lines["invoice"],
        "date": lines["invoice_time"].dt.normalize(),
        "stock_code": lines["stock_code"],
        "customer_id": lines["customer_id"],
        "country": lines["country"].replace({"EIRE": "Ireland", "RSA": "South Africa", "Korea": "South Korea"}),
        "line_type": lines["invoice"].str.startswith("C").map({True: "Cancellation", False: "Sale"}),
        "quantity": lines["quantity"],
        "amount": (lines["quantity"] * lines["unit_price"]).round(2),
    })
    first_purchase = (
        sales[sales["line_type"] == "Sale"].groupby("customer_id")["date"].min().rename("first_purchase")
    )
    first = sales["customer_id"].map(first_purchase)
    months = (sales["date"].dt.year - first.dt.year) * 12 + sales["date"].dt.month - first.dt.month
    # Some early cancellations are for purchases made before the data starts.
    sales["months_since_first"] = months.astype("Int64").where(months >= 0)
    return sales.sort_values(["date", "invoice", "stock_code"], ignore_index=True)


def build_products(lines):
    """One row per product, using its most common description."""
    named = lines.dropna(subset=["description"])
    names = named.groupby("stock_code")["description"].agg(lambda d: d.value_counts().index[0])
    products = pd.DataFrame({"stock_code": sorted(lines["stock_code"].unique())})
    products["product"] = products["stock_code"].map(names).str.capitalize()
    products["product"] = products["product"].fillna("Unnamed " + products["stock_code"])
    # Several codes can share a description, and a report must not merge them.
    shared = products["product"].duplicated(keep=False)
    products.loc[shared, "product"] += " (" + products["stock_code"] + ")"
    return products


def build_customers(sales):
    """One row per identified customer who has bought at least once."""
    as_of = sales["date"].max()
    known = sales.dropna(subset=["customer_id"])
    bought = known[known["line_type"] == "Sale"]
    customers = bought.groupby("customer_id").agg(
        first_purchase=("date", "min"), last_purchase=("date", "max"), orders=("invoice", "nunique"))
    customers["net_revenue"] = known.groupby("customer_id")["amount"].sum().round(2)
    customers = customers.reset_index()
    customers["cohort_month"] = customers["first_purchase"].dt.to_period("M").dt.to_timestamp()
    customers["days_since_last"] = (as_of - customers["last_purchase"]).dt.days
    customers["status"] = pd.cut(
        customers["days_since_last"],
        [-1, ACTIVE_DAYS, LAPSED_DAYS, float("inf")],
        labels=["Active", "Slipping away", "Lapsed"],
    ).astype(str)
    # High value means the top fifth of customers by net revenue.
    cutoff = customers["net_revenue"].quantile(0.8)
    customers["value_tier"] = (customers["net_revenue"] >= cutoff).map({True: "High value", False: "Standard"})
    return customers


def build_dates(sales):
    days = pd.date_range(f"{sales['date'].min().year}-01-01", f"{sales['date'].max().year}-12-31")
    return pd.DataFrame({
        "date": days,
        "year": days.year,
        "month_number": days.month,
        "month_name": days.strftime("%b"),
        "month_start": days.to_period("M").to_timestamp(),
        "weekday_number": days.day_of_week + 1,
        "weekday": days.strftime("%a"),
    })


def build_all(first_year, second_year):
    lines, log = clean(first_year, second_year)
    sales = build_sales(lines)
    return {
        "sales": sales,
        "customers": build_customers(sales),
        "products": build_products(lines),
        "dates": build_dates(sales),
    }, log


def main(source, output):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    tables, log = build_all(*read_workbook(source))
    for name, table in tables.items():
        # Power BI reads millisecond timestamps reliably.
        table.to_parquet(output / f"{name}.parquet", index=False, coerce_timestamps="ms")
        print(f"{name:10} {len(table):>9,} rows")
    log.to_csv(output / "cleaning_log.csv", index=False, lineterminator="\n")
    print("\n" + log.to_string(index=False))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
