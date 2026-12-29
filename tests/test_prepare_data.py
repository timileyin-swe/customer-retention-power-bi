"""Checks each cleaning rule on a small workbook where the right answer is known."""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from prepare_data import SOURCE_COLUMNS, build_all, build_products, clean, tidy


def sheet(*rows):
    return tidy(pd.DataFrame(rows, columns=list(SOURCE_COLUMNS)).astype({"InvoiceDate": "datetime64[ns]"}))


def row(invoice, code, quantity, when, price=2.0, customer=1, name="MUG", country="United Kingdom"):
    return (invoice, code, name, quantity, when, price, customer, country)


FIRST = [
    row("1", "10001", 5, "2010-01-05 09:00"),
    row("2", "10001", 1, "2010-12-09 10:00", customer=2),
]
SECOND = [
    row("2", "10001", 1, "2010-12-09 10:00", customer=2),
    row("3", "10001", 3, "2010-12-10 09:00"),
]


def test_days_in_both_sheets_are_counted_once():
    lines, log = clean(sheet(*FIRST), sheet(*SECOND))
    assert sorted(lines["invoice"]) == ["1", "2", "3"]
    assert log.set_index("rule").loc["Repeated in both yearly sheets", "rows"] == -1


@pytest.mark.parametrize("extra", [
    row("4", "10001", 1, "2010-12-11", price=0),
    row("A5", "B", 1, "2010-12-11", price=-50),
    row("6", "POST", 1, "2010-12-11"),
    row("7", "TEST001", 1, "2010-12-11"),
    row("8", "M", 1, "2010-12-11"),
    row("9", "gift_0001_20", 1, "2010-12-11"),
])
def test_rows_that_are_not_product_sales_are_removed(extra):
    lines, _ = clean(sheet(*FIRST), sheet(*SECOND, extra))
    assert len(lines) == 3


def test_exact_duplicate_lines_are_removed():
    lines, _ = clean(sheet(*FIRST), sheet(*SECOND, SECOND[1]))
    assert len(lines) == 3


def test_log_adds_up_to_the_final_rows_and_value():
    _, log = clean(sheet(*FIRST), sheet(*SECOND, row("6", "POST", 1, "2010-12-11")))
    assert log["rows"][:-1].sum() == log["rows"].iloc[-1]
    assert log["value_gbp"][:-1].sum() == pytest.approx(log["value_gbp"].iloc[-1])


def test_cancellations_reduce_revenue_but_are_not_orders():
    cancelled = row("C9", "10001", -3, "2010-12-12")
    tables, _ = build_all(sheet(*FIRST), sheet(*SECOND, cancelled))
    customer = tables["customers"].set_index("customer_id").loc[1]
    assert customer["orders"] == 2
    assert customer["net_revenue"] == 10.0
    assert set(tables["sales"]["line_type"]) == {"Sale", "Cancellation"}


def test_sales_without_a_customer_id_keep_their_revenue():
    anonymous = row("10", "10001", 4, "2010-12-12", customer=None)
    tables, _ = build_all(sheet(*FIRST), sheet(*SECOND, anonymous))
    assert tables["sales"]["amount"].sum() == 26.0
    assert len(tables["customers"]) == 2


def test_months_since_first_purchase():
    tables, _ = build_all(sheet(*FIRST), sheet(*SECOND))
    months = tables["sales"].set_index("invoice")["months_since_first"]
    assert months["1"] == 0
    assert months["3"] == 11


def test_cancelling_something_bought_before_the_data_starts_has_no_month():
    early = row("C0", "10001", -1, "2009-12-01")
    tables, _ = build_all(sheet(early, *FIRST), sheet(*SECOND))
    assert pd.isna(tables["sales"].set_index("invoice")["months_since_first"]["C0"])


@pytest.mark.parametrize("last_bought, status", [
    ("2010-09-11", "Active"),
    ("2010-09-10", "Slipping away"),
    ("2010-06-13", "Slipping away"),
    ("2010-06-12", "Lapsed"),
])
def test_customer_status_boundaries(last_bought, status):
    # The last date in the data is 10 December 2010.
    tables, _ = build_all(sheet(*FIRST, row("20", "10001", 1, last_bought, customer=9)), sheet(*SECOND))
    assert tables["customers"].set_index("customer_id").loc[9, "status"] == status


def test_products_with_the_same_name_stay_separate():
    lines = sheet(row("1", "10001", 1, "2010-01-01"), row("1", "10002", 1, "2010-01-01"))
    assert list(build_products(lines)["product"]) == ["Mug (10001)", "Mug (10002)"]
