"""Ollenby, a made-up online store. It sends its orders exactly as Shopify does:
same fields, same headers, same kind of signature."""

import json
import os
import time
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs

import requests
from fastapi import APIRouter, Cookie, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from order_sync.main import DEMO_SECRET
from order_sync.shopify import sign

from .saved import Saved

SECRET = os.environ.get("SHOPIFY_WEBHOOK_SECRET", "").strip() or DEMO_SECRET
CONNECTOR = os.environ.get("CONNECTOR_URL", "http://localhost:8101")

PRODUCTS = {
    "mug": ("Ridge mug", 24, "Hand-painted stoneware"),
    "teapot": ("Morning teapot", 64, "Two cups, brushed glaze"),
    "bowls": ("Everyday bowls", 52, "Set of four"),
    "board": ("Paddle board", 42, "Oiled oak, for bread and cheese"),
    "napkins": ("Linen napkins", 38, "Set of six, washed linen"),
    "vase": ("Dune vases", 88, "Set of three, raw clay"),
    "cushion": ("Rust cushion", 45, "Heavy linen, feather filled"),
    "candle": ("Amber candle", 28, "Fig and cedar, in glass"),
}
# Other people who buy: the name, and what is in the basket.
SHOPPERS = [
    ("Priya Raman", "mug mug"), ("Daniel Foster", "teapot"), ("Ingrid Solberg", "napkins candle"),
    ("Marcus Hale", "board"), ("Lucía Ferrer", "bowls bowls"), ("Owen Gallagher", "vase"),
    ("Hannah Weiss", "cushion cushion candle"), ("Tomás Rivas", "mug mug mug mug"), ("Elena Marchetti", "teapot mug mug"),
    ("Samir Haddad", "candle candle"), ("Grace Whitlock", "board napkins"), ("Jonas Lindqvist", "bowls"),
]
FIRST = 1041  # order number
HOURS_AGO = [29.4, 26.1, 11.7, 7.3, 1.4]

router = APIRouter()
templates = Jinja2Templates(Path(__file__).parent / "templates")
saved = Saved("store.json", {"log": [], "last": None})


# --- The shop

def lines(basket: str) -> list:
    """"mug.mug.vase" -> what they are, how many and how much."""
    wanted = Counter(slug for slug in basket.split(".") if slug in PRODUCTS)
    return [{"slug": s, "title": PRODUCTS[s][0], "price": PRODUCTS[s][1], "quantity": n} for s, n in wanted.items()]


def page(request, name, basket="", **values):
    items = lines(basket)
    values |= {"items": items, "count": sum(i["quantity"] for i in items), "total": sum(i["quantity"] * i["price"] for i in items)}
    return templates.TemplateResponse(request, name, values)


def with_basket(url, basket):
    response = RedirectResponse(url, 303)
    response.set_cookie("basket", basket, samesite="lax")
    return response


@router.get("/", response_class=HTMLResponse)
def home(request: Request, basket: str = Cookie("")):
    return page(request, "store.html", basket, products=PRODUCTS)


@router.get("/basket", response_class=HTMLResponse)
def see_basket(request: Request, basket: str = Cookie("")):
    return page(request, "basket.html", basket)


@router.post("/basket/{slug}")
def add(slug: str, basket: str = Cookie("")):
    return with_basket("/basket", f"{basket}.{slug}".strip("."))


@router.post("/basket/{slug}/remove")
def remove(slug: str, basket: str = Cookie("")):
    return with_basket("/basket", ".".join(s for s in basket.split(".") if s != slug))


@router.post("/checkout")
async def checkout(request: Request, basket: str = Cookie("")):
    form = parse_qs((await request.body()).decode())
    items = lines(basket)
    if not items:
        return RedirectResponse("/", 303)
    place(form.get("name", ["Guest"])[0], items)
    return with_basket("/thanks", "")


@router.get("/thanks", response_class=HTMLResponse)
def thanks(request: Request):
    if not saved.data["last"]:
        return RedirectResponse("/", 303)
    return page(request, "thanks.html", order=saved.data["last"])


# --- The orders

def make_order(number: int, name: str, items: list, when: datetime) -> dict:
    first, _, last = name.strip().partition(" ")
    email = f"{first.lower()}@mail.example"
    return {
        "id": 5_550_000_000_000 + number,
        "name": f"#{number}",
        "order_number": number,
        "created_at": when.astimezone().isoformat(timespec="seconds"),
        "currency": "USD",
        "email": email,
        "financial_status": "pending",
        "total_price": f"{sum(i['quantity'] * i['price'] for i in items):.2f}",
        "customer": {"first_name": first, "last_name": last, "email": email},
        "line_items": [{"title": i["title"], "quantity": i["quantity"], "price": f"{i['price']:.2f}"} for i in items],
    }


def send(order: dict, what: str, secret=SECRET) -> str:
    """Tells the connector about an order, and notes what it answered."""
    body = json.dumps(order).encode()
    headers = {
        "Content-Type": "application/json",
        "X-Shopify-Topic": "orders/create",
        "X-Shopify-Hmac-SHA256": sign(secret, body),
        "X-Shopify-Shop-Domain": "ollenby.example",
        "X-Shopify-Webhook-Id": str(uuid.uuid4()),
    }
    try:
        r = requests.post(f"{CONNECTOR}/webhooks/shopify", data=body, headers=headers, timeout=5)
        answer = r.json().get("result") or r.json().get("detail")
    except (requests.RequestException, ValueError):
        answer = "no answer"
    saved.data["log"] = [[f"{what} {order['name']}", answer], *saved.data["log"]][:8]
    saved.save()
    return answer


def place(name: str, items: list, when=None) -> str:
    number = saved.data["last"]["order_number"] + 1 if saved.data["last"] else FIRST
    saved.data["last"] = make_order(number, name, items, when or datetime.now(timezone.utc))
    return send(saved.data["last"], "Order")


def somebody_buys(when=None):
    number = saved.data["last"]["order_number"] + 1 if saved.data["last"] else FIRST
    name, basket = SHOPPERS[(number - FIRST) % len(SHOPPERS)]
    return place(name, lines(basket.replace(" ", ".")), when)


def open_shop():
    """The first time it starts, a few people have already bought something."""
    if saved.data["last"]:
        return
    for hours in HOURS_AGO:
        answer = somebody_buys(datetime.now(timezone.utc) - timedelta(hours=hours))
        while answer == "no answer":  # the connector is still starting
            time.sleep(1)
            answer = send(saved.data["last"], "Order")


def send_again():
    """Stores do this: if they are not sure we got the notice, they send it twice."""
    if saved.data["last"]:
        send(saved.data["last"], "Repeat of")


def send_fake():
    send(make_order(9999, "Nobody", lines("mug"), datetime.now(timezone.utc)), "Fake", secret="not-the-secret")
