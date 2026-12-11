"""Reads the settings (see .env.example) and starts everything."""

import os
import sys
from pathlib import Path

import requests

from . import config, sheets
from .app import create_app
from .queue import Queue
from .worker import Worker

DEMO_SECRET = "demo-secret"


def app():
    try:
        return build()
    except config.ConfigError as e:
        sys.exit(f"\n{e}\n")


def build():
    env = {name: os.environ.get(name, "").strip() for name in
           ("MODE", "SHOPIFY_WEBHOOK_SECRET", "GOOGLE_SHEET_ID", "GOOGLE_KEY_FILE", "STATUS_PASSWORD", "DEMO_SHEET_URL")}
    demo = []

    if env["MODE"] == "live":
        missing = [k for k, v in env.items() if not v and k != "DEMO_SHEET_URL"]
        if missing:
            raise config.ConfigError(f"MODE is live, but these are empty in .env: {', '.join(missing)}")
    elif env["MODE"] != "demo":
        raise config.ConfigError("MODE must be demo or live")

    if not env["SHOPIFY_WEBHOOK_SECRET"]:
        env["SHOPIFY_WEBHOOK_SECRET"] = DEMO_SECRET
        demo.append("a made-up store")
    if env["GOOGLE_SHEET_ID"]:
        try:
            sheet = sheets.google(env["GOOGLE_KEY_FILE"], env["GOOGLE_SHEET_ID"])
        except (OSError, ValueError) as e:
            raise config.ConfigError(f"Cannot read Google's key file ({env['GOOGLE_KEY_FILE']}): {e}") from e
    else:
        sheet = sheets.Sheet(requests.Session(), "demo", env["DEMO_SHEET_URL"], settle_seconds=3)
        demo.append("a local sheet")

    settings = config.load(os.environ.get("SYNC_FILE", "sync.toml"))
    database = Path(os.environ.get("DATABASE_FILE", "data/orders.db"))
    database.parent.mkdir(parents=True, exist_ok=True)
    queue = Queue(database)
    worker = Worker(queue, settings, sheet)
    return create_app(settings, queue, worker, env["SHOPIFY_WEBHOOK_SECRET"], env["STATUS_PASSWORD"], " and ".join(demo))
