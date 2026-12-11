"""A small local sheet that answers like Google Sheets, and can be turned off."""

import re
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from .saved import Saved

router = APIRouter()
templates = Jinja2Templates(Path(__file__).parent / "templates")
saved = Saved("sheet.json", {"on": True, "lose_reply": False, "tabs": {}})


def error(code, message):
    return JSONResponse({"error": {"code": code, "message": message}}, code)


def rows(tab):
    return saved.data["tabs"].setdefault(tab, [])


def column(letters):
    n = 0
    for c in letters:
        n = n * 26 + ord(c) - 64
    return n - 1


@router.api_route("/v4/spreadsheets/{sheet}/values/{path:path}", methods=["GET", "PUT", "POST"])
async def values(request: Request, path: str):
    if not saved.data["on"]:
        return error(503, "The service is currently unavailable.")
    tab, cells = re.fullmatch(r"'(.+)'!([^!]+?)(?::append)?", path).groups()

    if request.method == "GET":  # a whole row (1:1) or a whole column (B:B)
        start = cells.split(":")[0]
        if start.isdigit():
            found = rows(tab)[int(start) - 1 : int(start)]
        else:
            n = column(start)
            found = [[r[n]] if len(r) > n and r[n] != "" else [] for r in rows(tab)]
        return {"values": found} if found else {}

    new = [["" if v is None else v for v in row] for row in (await request.json())["values"]]
    lost = False
    if request.method == "PUT":  # only used for the titles
        rows(tab)[:1] = new
    else:
        rows(tab).extend(new)
        lost, saved.data["lose_reply"] = saved.data["lose_reply"], False
    saved.save()
    return error(503, "Deadline exceeded.") if lost else {"updates": {"updatedRows": len(new)}}


def power():
    saved.data["on"] = not saved.data["on"]
    saved.save()


def lose_reply():
    """The next row is written, but the answer never gets back."""
    saved.data["lose_reply"] = True
    saved.save()


@router.get("/sheet", response_class=HTMLResponse)
def page(request: Request):
    return templates.TemplateResponse(request, "sheet.html", {"on": saved.data["on"], "tabs": saved.data["tabs"]})
