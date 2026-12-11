"""Everything the demo needs, on one page: the store, the status page and the sheet."""

import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from . import sheet, store

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(store.router)
app.include_router(sheet.router)
templates = Jinja2Templates(Path(__file__).parent / "templates")


@app.get("/", response_class=HTMLResponse)
def everything(request: Request):
    return templates.TemplateResponse(request, "everything.html", {"status": os.environ.get("STATUS_URL", "http://localhost:8101")})


@app.get("/store", response_class=HTMLResponse)
def store_page(request: Request):
    return templates.TemplateResponse(request, "store.html", {"log": store.saved.data["log"], "products": store.PRODUCTS})


@app.get("/sheet", response_class=HTMLResponse)
def sheet_page(request: Request):
    return templates.TemplateResponse(request, "sheet.html", dict(sheet.saved.data))
