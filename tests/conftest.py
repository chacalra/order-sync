import json
from pathlib import Path

import pytest
import requests
from fastapi.testclient import TestClient

import demo.app
import demo.sheet
from order_sync import config
from order_sync.app import create_app
from order_sync.queue import Queue
from order_sync.sheets import Sheet
from order_sync.shopify import sign
from order_sync.worker import Worker

SECRET = "test-secret"
# The example order of Shopify's documentation, shortened.
ORDER = json.loads((Path(__file__).parent / "shopify_order.json").read_text())


class World:
    """The whole service, with the demo sheet, and a clock the tests can move."""

    def __init__(self, folder):
        self.clock, self.folder = 1_000_000.0, folder
        self.config = config.load("sync.toml")
        self.start()

    def start(self):
        """Called again in the middle of a test, it is a restart."""
        self.queue = Queue(self.folder / "orders.db", now=lambda: self.clock)
        self.sheet = Sheet(TestClient(demo.app.app), "demo", base_url="", settle_seconds=200)
        self.worker = Worker(self.queue, self.config, self.sheet)
        self.queue.recover(hold=200)  # what the worker does when it starts
        # Without "with", the worker's thread does not start: the tests call it.
        self.web = TestClient(create_app(self.config, self.queue, self.worker, SECRET, "test-password"))

    def order(self, number=1001, signature=None, topic="orders/create", **fields):
        return self.post(json.dumps(ORDER | {"id": number, "name": f"#{number}"} | fields).encode(), signature, topic)

    def post(self, body, signature=None, topic="orders/create"):
        headers = {"X-Shopify-Topic": topic, "X-Shopify-Hmac-SHA256": sign(SECRET, body) if signature is None else signature}
        return self.web.post("/webhooks/shopify", content=body, headers=headers)

    def wait(self, seconds):
        self.clock += seconds
        self.worker.deliver_due()

    def turn_sheet(self, on):
        demo.sheet.saved.data["on"] = on

    def rows(self):
        return demo.sheet.saved.data["tabs"].get("Orders", [])

    def delivered(self):
        """The order IDs in the sheet, without the titles."""
        return [row[5] for row in self.rows()[1:]]


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(demo.sheet.saved, "path", tmp_path / "sheet.json")
    monkeypatch.setattr(demo.sheet.saved, "data", {"on": True, "lose_reply": False, "tabs": {}})
    return World(tmp_path)


class Google:
    """Stands in for Google: gives the answers it is told, and notes what it was asked."""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url.split("/values/")[1], kwargs))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        code, body = answer
        r = requests.Response()
        r.status_code, r._content = code, json.dumps(body).encode()
        return r
