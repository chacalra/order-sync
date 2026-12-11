"""The demo's store and sheet."""

from fastapi.testclient import TestClient

import demo.app
from demo.store import make_order

web = TestClient(demo.app.app)


def test_the_demo_stores_orders_fill_every_column(world):
    for number in range(1001, 1013):
        row = world.config.syncs["orders/create"].row(make_order(number))
        assert all(row.values()), row


def test_the_pages_open_and_the_sheet_still_works_after(world):
    world.order()
    world.wait(0)
    for page in ("/", "/store", "/sheet"):
        assert web.get(page).status_code == 200
    assert "#1001" in web.get("/sheet").text
    web.post("/sheet/power")
    assert "The sheet is off" in web.get("/sheet").text
    web.post("/sheet/power")
    world.order(1002)
    world.wait(0)
    assert world.delivered() == ["1001", "1002"]
