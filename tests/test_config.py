"""sync.toml: which field goes to which column."""

import pytest
from conftest import ORDER

from order_sync.config import ConfigError, RowError, load

GOOD = """
retry_after_seconds = [1]
give_up_after_tries = 5
[[sync]]
topic = "orders/create"
label = "{name}"
tab = "Orders"
unique = "ID"
[sync.columns]
"ID" = "{id}"
"""


def read(tmp_path, text):
    (tmp_path / "sync.toml").write_text(text)
    return load(tmp_path / "sync.toml")


def row(tmp_path, column, data):
    return read(tmp_path, GOOD + column).syncs["orders/create"].row({"id": 1} | data)


def test_the_included_file_fills_every_column():
    row = load("sync.toml").syncs["orders/create"].row(ORDER)
    assert all(value != "" for value in row.values()), row


def test_big_ids_keep_all_their_digits():
    assert load("sync.toml").syncs["orders/create"].row(ORDER)["Order ID"] == "820982911946154508"


@pytest.mark.parametrize("column, data, expected", [
    ('"X" = "{email}"', {"email": "ana@example.com"}, "ana@example.com"),
    ('"X" = "{customer.first_name} {customer.last_name}"', {"customer": {"first_name": "Ana", "last_name": None}}, "Ana"),
    ('"X" = "{customer.first_name}"', {"customer": None}, ""),  # a sale without a customer
    ('"X" = "From the store"', {}, "From the store"),
    ('"X" = { number = "{total}" }', {"total": "1234.50"}, 1234.5),
    ('"X" = { number = "{total}" }', {}, ""),
    ('"X" = { date = "{at}" }', {"at": "2026-12-10T09:05:00-03:00"}, "2026-12-10 09:05"),
    ('"X" = { date = "{at}" }', {"at": None}, ""),
    ('"X" = { list = "items", each = "{n} x {t}" }', {"items": [{"n": 2, "t": "Mug"}, {"n": 1, "t": "Towel"}]}, "2 x Mug, 1 x Towel"),
    ('"X" = { list = "items", each = "{n}" }', {}, ""),
])
def test_columns(tmp_path, column, data, expected):
    assert row(tmp_path, column, data)["X"] == expected


def test_a_wrong_value_names_the_column(tmp_path):
    with pytest.raises(RowError, match='"X"'):
        row(tmp_path, '"X" = { date = "{at}" }', {"at": "yesterday"})


def test_several_kinds_of_data(tmp_path):
    syncs = read(tmp_path, GOOD + GOOD.split("= 5")[1].replace("orders/create", "customers/create")).syncs
    assert set(syncs) == {"orders/create", "customers/create"}


@pytest.mark.parametrize("text", [
    "", "x = ", GOOD.split("[[")[0], GOOD.replace("[1]", "[0]"), GOOD.replace("= 5", "= 0"),
    GOOD.replace('unique = "ID"', 'unique = "Other"'), GOOD.replace('tab = "Orders"', ""),
    GOOD.replace('tab =', 'show = ["Nope"]\ntab ='),
    GOOD + '"X" = { money = "{total}" }', GOOD + GOOD.split("= 5")[1],
])
def test_mistakes_in_the_file_stop_it_at_start(tmp_path, text):
    with pytest.raises(ConfigError):
        read(tmp_path, text)
