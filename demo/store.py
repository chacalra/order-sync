"""A made-up online store. It sends its orders exactly as Shopify does:
same fields, same headers, same kind of signature."""

import json
import os
import uuid
from datetime import datetime, timezone

import requests
from fastapi import APIRouter
from fastapi.responses import RedirectResponse

from order_sync.main import DEMO_SECRET
from order_sync.shopify import sign

from .saved import Saved

SECRET = os.environ.get("SHOPIFY_WEBHOOK_SECRET", "").strip() or DEMO_SECRET
CONNECTOR = os.environ.get("CONNECTOR_URL", "http://localhost:8101")
PRODUCTS = [("Ceramic mug", 18), ("Tea towel", 12), ("Linen apron", 34), ("Wooden spoon", 9)]
CUSTOMERS = [("Ana", "Duarte"), ("Tom", "Becker"), ("Mia", "Larsen"), ("Leo", "Costa"), ("Nora", "Quinn"), ("Sam", "Okoye")]

router = APIRouter()
saved = Saved("store.json", {"log": [], "last": None})


def make_order(number: int) -> dict:
    first, last = CUSTOMERS[number % len(CUSTOMERS)]
    lines = [(*PRODUCTS[number % 4], 1 + number % 2)]
    if number % 3 == 0:
        lines.append((*PRODUCTS[(number + 1) % 4], 1))
    total = f"{sum(price * n for _, price, n in lines):.2f}"
    return {
        "id": 5_550_000_000_000 + number,
        "name": f"#{number}",
        "order_number": number,
        "created_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "currency": "USD",
        "email": f"{first.lower()}@example.com",
        "financial_status": "paid",
        "total_price": total,
        "customer": {"first_name": first, "last_name": last, "email": f"{first.lower()}@example.com"},
        "line_items": [{"title": title, "quantity": n, "price": f"{price:.2f}"} for title, price, n in lines],
        "test": True,
    }


def send(order: dict, what: str, secret=SECRET):
    body = json.dumps(order).encode()
    headers = {
        "Content-Type": "application/json",
        "X-Shopify-Topic": "orders/create",
        "X-Shopify-Hmac-SHA256": sign(secret, body),
        "X-Shopify-Shop-Domain": "demo-store.example",
        "X-Shopify-Webhook-Id": str(uuid.uuid4()),
    }
    try:
        r = requests.post(f"{CONNECTOR}/webhooks/shopify", data=body, headers=headers, timeout=5)
        answer = r.json().get("result") or r.json().get("detail")
    except (requests.RequestException, ValueError):
        answer = "no answer"
    saved.data["log"] = [[f"{what} {order['name']}", answer], *saved.data["log"]][:8]
    saved.save()
    return RedirectResponse("/store", 303)


@router.post("/store/order")
def new_order():
    order = make_order(saved.data["last"]["order_number"] + 1 if saved.data["last"] else 1001)
    saved.data["last"] = order
    return send(order, "Order")


@router.post("/store/repeat")
def repeat():
    """Stores do this: if they are not sure we got the notice, they send it again."""
    if not saved.data["last"]:
        return new_order()
    return send(saved.data["last"], "Repeat of")


@router.post("/store/fake")
def fake():
    return send(make_order(9999), "Fake", secret="not-the-secret")
