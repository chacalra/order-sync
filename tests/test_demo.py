"""The demo's store and sheet."""

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import demo.app
from demo import store


@pytest.fixture
def shop(world, tmp_path, monkeypatch):
    """The store, sending its orders to the service under test."""
    monkeypatch.setattr(store.saved, "path", tmp_path / "store.json")
    monkeypatch.setattr(store.saved, "data", {"log": [], "last": None})
    monkeypatch.setattr(store, "SECRET", "test-secret")
    monkeypatch.setattr(store.send, "__defaults__", ("test-secret",))
    monkeypatch.setattr(store.requests, "post", lambda url, **k: world.web.post("/webhooks/shopify", content=k["data"], headers=k["headers"]))
    return TestClient(demo.app.app)


def test_buying_something(world, shop):
    assert "Ridge mug" in shop.get("/").text
    shop.post("/basket/mug")
    shop.post("/basket/mug")
    assert "$136" in shop.post("/basket/vase").text
    page = shop.post("/checkout", data={"name": "Nora Quinn", "email": "nora@mail.example"})
    assert "Thank you, Nora" in page.text and "$136" in page.text
    assert "empty" in shop.get("/basket").text

    world.wait(0)
    assert world.rows()[1][:4] == ["#1041", "Nora Quinn", "2 x Ridge mug, 1 x Dune vases", 136.0]
    panel = world.web.get("/", auth=("", "test-password")).text
    assert "Nora Quinn" in panel and "136.00" in panel


def test_an_empty_basket_cannot_be_bought(world, shop):
    shop.post("/basket/nonsense")
    shop.post("/checkout", data={"name": "Nora"})
    assert world.queue.counts()["received"] == 0


def test_the_first_orders(world, shop):
    store.open_shop()
    store.open_shop()  # only the first time
    world.wait(0)
    assert len(world.delivered()) == len(store.HOURS_AGO)


def test_every_shopper_fills_every_column(world):
    for name, basket in store.SHOPPERS:
        order = store.make_order(1041, name, store.lines(basket.replace(" ", ".")), datetime.now(timezone.utc))
        row = world.config.syncs["orders/create"].row(order)
        assert all(row.values()), row


def test_the_controls(world, shop):
    shop.post("/controls/order")
    shop.post("/controls/repeat")
    page = shop.post("/controls/fake").text
    assert "already received" in page and "wrong signature" in page
    world.wait(0)
    assert len(world.delivered()) == 1 and "Priya Raman" in shop.get("/sheet").text

    shop.post("/controls/power")
    assert "not responding" in shop.get("/sheet").text
    shop.post("/controls/order")
    world.wait(0)
    shop.post("/controls/power")
    world.wait(10)
    assert len(world.delivered()) == 2
    assert shop.post("/controls/nonsense").status_code == 404
