"""What comes in from the store."""

import pytest
from conftest import SECRET

from order_sync.shopify import sign


def test_an_order_reaches_the_sheet(world):
    assert world.order().json() == {"result": "received"}
    world.wait(0)
    assert world.rows() == [
        ["Order", "Customer", "Items", "Total", "Date", "Order ID"],
        ["#1001", "John Smith", "1 x Aviator sunglasses, 2 x Lens Protection Plan", 404.95, "2021-12-31 19:00", "1001"],
    ]


def test_signature_matches_openssl():
    # printf '{"id":1}' | openssl dgst -sha256 -hmac test-secret -binary | base64
    assert sign(SECRET, b'{"id":1}') == "H19jdkTt0bdVHJbmH87mtfSa7ud+merMEAWsvbbRGkY="


@pytest.mark.parametrize("signature", ["", "fake", "ñ".encode("latin-1"), sign("another-secret", b"x")])
def test_wrong_signature_is_rejected(world, signature):
    assert world.order(signature=signature).status_code == 401
    assert world.queue.counts()["received"] == 0


def test_changed_body_is_rejected(world):
    good = sign(SECRET, b'{"id": 1, "total_price": "10.00"}')
    assert world.post(b'{"id": 1, "total_price": "99.00"}', good).status_code == 401


def test_same_notice_twice_is_one_order(world):
    assert world.order().json() == {"result": "received"}
    assert world.order().json() == {"result": "already received"}
    world.wait(0)
    world.order()
    world.wait(0)
    assert world.delivered() == ["1001"]


def test_other_notices_are_ignored(world):
    assert world.order(topic="products/update").json() == {"result": "ignored"}
    assert world.queue.counts()["received"] == 0


@pytest.mark.parametrize("body", [b"not json", b"\xff", b"[]", b"{}", b'{"id": null}'])
def test_strange_bodies(world, body):
    assert world.post(body).status_code == 400


def test_huge_body(world):
    assert world.post(b"x" * 2_000_001).status_code == 413


def test_status_page_needs_the_password(world):
    assert world.web.get("/").status_code == 401
    assert world.web.get("/", auth=("owner", "wrong")).status_code == 401
    assert world.web.post("/retry").status_code == 401
    world.order()
    page = world.web.get("/", auth=("owner", "test-password"))
    assert page.status_code == 200 and "#1001" in page.text


def test_other_websites_cannot_press_the_buttons(world):
    r = world.web.post("/retry", auth=("owner", "test-password"), headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403


def test_names_cannot_inject_html(world):
    world.order(name="<script>alert(1)</script>")
    page = world.web.get("/", auth=("owner", "test-password")).text
    assert "<script>alert" not in page and "&lt;script&gt;alert" in page
