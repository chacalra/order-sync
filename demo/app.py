"""Everything the demo needs: the store, the sheet, and a page to make things go wrong."""

import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import sheet, store


@asynccontextmanager
async def lifespan(_):
    threading.Thread(target=store.open_shop, daemon=True).start()
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(store.router)
app.include_router(sheet.router)
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"))

ACTIONS = {
    "power": sheet.power,
    "lose-reply": sheet.lose_reply,
    "order": store.somebody_buys,
    "repeat": store.send_again,
    "fake": store.send_fake,
}


@app.get("/controls", response_class=HTMLResponse)
def controls(request: Request):
    return store.templates.TemplateResponse(request, "controls.html", {
        "status_url": os.environ.get("STATUS_URL", "http://localhost:8101"),
        "on": sheet.saved.data["on"], "lose_reply": sheet.saved.data["lose_reply"], "log": store.saved.data["log"],
    })


@app.post("/controls/{action}")
def act(action: str):
    if action not in ACTIONS:
        raise HTTPException(404)
    ACTIONS[action]()
    return RedirectResponse("/controls", 303)
