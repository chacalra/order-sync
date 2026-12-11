"""The waiting line: every order is written to disk before anything else."""

import sqlite3
import time
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    id           INTEGER PRIMARY KEY,
    topic        TEXT NOT NULL,
    key          TEXT NOT NULL,            -- the order's own ID
    label        TEXT NOT NULL,
    body         TEXT NOT NULL,            -- as the store sent it
    status       TEXT NOT NULL DEFAULT 'waiting',  -- waiting, sending, delivered, failed
    attempts     INTEGER NOT NULL DEFAULT 0,
    error        TEXT NOT NULL DEFAULT '',
    received_at  REAL NOT NULL,
    delivered_at REAL,
    next_at      REAL NOT NULL,            -- when to try
    hold_until   REAL NOT NULL DEFAULT 0,  -- never try before this, not even by hand
    UNIQUE (topic, key)                    -- the same order cannot get in twice
)
"""


class Queue:
    def __init__(self, path, now=time.time):
        self.path, self.now = path, now
        with self._db() as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.execute(SCHEMA)

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:  # saves the changes, or undoes them if something fails
                yield db
        finally:
            db.close()

    def add(self, topic, key, label, body) -> bool:
        """False if that order was already here."""
        now = self.now()
        with self._db() as db:
            return db.execute(
                "INSERT OR IGNORE INTO orders (topic, key, label, body, received_at, next_at) VALUES (?, ?, ?, ?, ?, ?)",
                (topic, key, label, body, now, now),
            ).rowcount == 1

    def take(self):
        """The oldest order in line, marked as being sent. None if it is not its time yet:
        the rest wait behind it, so that they arrive in order."""
        with self._db() as db:
            return db.execute(
                """UPDATE orders SET status = 'sending', attempts = attempts + 1
                   WHERE id = (SELECT min(id) FROM orders WHERE status = 'waiting') AND next_at <= ?
                   RETURNING *""",
                (self.now(),),
            ).fetchone()

    def delivered(self, id):
        with self._db() as db:
            db.execute("UPDATE orders SET status = 'delivered', error = '', delivered_at = ? WHERE id = ?", (self.now(), id))

    def postpone(self, id, seconds, error, hold=0):
        self._unsent(id, "waiting", error, seconds, hold)

    def failed(self, id, error, hold=0):
        self._unsent(id, "failed", error, 0, hold)

    def _unsent(self, id, status, error, seconds, hold):
        now = self.now()
        with self._db() as db:
            db.execute(
                "UPDATE orders SET status = ?, error = ?, hold_until = ?, next_at = ? WHERE id = ?",
                (status, error, now + hold, now + max(seconds, hold), id),
            )

    def retry(self, id=None):
        """Try again now: one order, or all that are not delivered."""
        with self._db() as db:
            db.execute(
                """UPDATE orders SET status = 'waiting', attempts = 0, next_at = max(?, hold_until)
                   WHERE status IN ('waiting', 'failed') AND (? IS NULL OR id = ?)""",
                (self.now(), id, id),
            )

    def recover(self, hold):
        """After a restart: orders that were being sent may or may not have reached the sheet."""
        until = self.now() + hold
        with self._db() as db:
            db.execute(
                "UPDATE orders SET status = 'waiting', hold_until = ?, next_at = ? WHERE status = 'sending'",
                (until, until),
            )

    def counts(self) -> dict:
        with self._db() as db:
            n = dict(db.execute("SELECT status, count(*) FROM orders GROUP BY status").fetchall())
        return {
            "received": sum(n.values()),
            "delivered": n.get("delivered", 0),
            "waiting": n.get("waiting", 0) + n.get("sending", 0),
            "failed": n.get("failed", 0),
        }

    def latest(self, limit=50):
        """Newest first, but whatever is not delivered goes on top."""
        with self._db() as db:
            return db.execute(
                """SELECT id, label, status, attempts, error, received_at, delivered_at FROM orders
                   ORDER BY CASE status WHEN 'failed' THEN 0 WHEN 'delivered' THEN 2 ELSE 1 END, id DESC LIMIT ?""",
                (limit,),
            ).fetchall()
