"""The web side: receives the store's notifications and shows the status page."""

import json
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.templating import Jinja2Templates

from .config import Config, RowError
from .queue import Queue
from .shopify import signature_ok
from .worker import Worker

MAX_BODY = 2_000_000  # bytes
templates = Jinja2Templates(Path(__file__).parent / "templates")


async def raw_body(request: Request) -> bytes:
    """The body exactly as it came: the signature is calculated over these bytes."""
    return await request.body()


def create_app(config: Config, queue: Queue, worker: Worker, store_secret: str, password: str, demo: str = "") -> FastAPI:
    @asynccontextmanager
    async def lifespan(_):
        worker.start()
        yield
        worker.stop()

    app = FastAPI(lifespan=lifespan, max_body_size=MAX_BODY, docs_url=None, redoc_url=None, openapi_url=None)

    @app.post("/webhooks/shopify")
    def receive(
        body: bytes = Depends(raw_body),
        x_shopify_hmac_sha256: str = Header(""),
        x_shopify_topic: str = Header(""),
    ):
        if not signature_ok(store_secret, body, x_shopify_hmac_sha256):
            raise HTTPException(401, "wrong signature")
        sync = config.syncs.get(x_shopify_topic)
        if not sync:
            return {"result": "ignored"}
        try:
            data = json.loads(body)
        except ValueError as e:
            raise HTTPException(400, "not JSON") from e
        key = sync.key(data)
        if not key:
            raise HTTPException(400, "no ID")
        # It is on disk before we answer: from here on, a restart does not lose it.
        new = queue.add(x_shopify_topic, key, sync.title(data), body.decode())
        return {"result": "received" if new else "already received"}

    # --- The owner's page

    columns = list(dict.fromkeys(name for sync in config.syncs.values() for name in sync.show))

    def owner(request: Request, login: HTTPBasicCredentials | None = Depends(HTTPBasic(auto_error=False))):
        if password and not (login and secrets.compare_digest(login.password.encode(), password.encode())):
            raise HTTPException(401, headers={"WWW-Authenticate": "Basic"})
        # Other websites cannot press our buttons.
        if request.method == "POST" and request.headers.get("sec-fetch-site", "none") not in ("same-origin", "none"):
            raise HTTPException(403)

    def cells(order) -> list:
        sync = config.syncs.get(order["topic"])
        try:
            row = sync.row(json.loads(order["body"]))
        except (RowError, AttributeError):  # a strange order, or one no longer in sync.toml
            return [""] * len(columns)
        return [row.get(name, "") for name in columns]

    @app.get("/", response_class=HTMLResponse, dependencies=[Depends(owner)])
    def status(request: Request):
        orders = [dict(o) | {"cells": cells(o)} for o in queue.latest()]
        numbers = {name for o in orders for name, cell in zip(columns, o["cells"]) if isinstance(cell, float)}
        return templates.TemplateResponse(request, "status.html", {
            "title": config.title, "counts": queue.counts(), "orders": orders,
            "columns": columns, "numbers": numbers, "demo": demo,
        })

    @app.post("/retry", dependencies=[Depends(owner)])
    def retry_all():
        queue.retry()
        return RedirectResponse("/", 303)

    @app.post("/retry/{id}", dependencies=[Depends(owner)])
    def retry(id: int):
        queue.retry(id)
        return RedirectResponse("/", 303)

    @app.get("/health")
    def health():
        if not worker.is_alive():
            raise HTTPException(503)
        return {"ok": True}

    return app
