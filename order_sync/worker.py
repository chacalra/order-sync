"""Takes orders from the queue and delivers them, one at a time."""

import json
import logging
import threading

from .config import Config
from .queue import Queue
from .sheets import MaybeWritten, Sheet, TryLater

log = logging.getLogger("uvicorn.error")


class Worker(threading.Thread):
    def __init__(self, queue: Queue, config: Config, sheet: Sheet):
        super().__init__(daemon=True)
        self.queue, self.config, self.sheet = queue, config, sheet
        self.stopping = threading.Event()

    def run(self):
        self.queue.recover(hold=self.sheet.settle_seconds)
        while not self.stopping.wait(0.5):
            try:
                self.deliver_due()
            except Exception:
                log.exception("Could not read the queue, trying again")

    def stop(self):
        self.stopping.set()
        self.join(timeout=8)

    def deliver_due(self):
        while not self.stopping.is_set() and (order := self.queue.take()):
            self.deliver(order)

    def deliver(self, order):
        id, tries, waits = order["id"], order["attempts"], self.config.retry_after
        try:
            sync = self.config.syncs.get(order["topic"])
            if not sync:
                raise LookupError(f"{order['topic']} is not in sync.toml")
            self.sheet.add_once(sync.tab, sync.row(json.loads(order["body"])), sync.unique)
        except TryLater as e:
            hold = self.sheet.settle_seconds if isinstance(e, MaybeWritten) else 0
            if tries < self.config.give_up_after:
                self.queue.postpone(id, waits[min(tries, len(waits)) - 1], str(e), hold)
                log.info("%s is waiting: %s", order["label"], e)
            else:
                self.queue.failed(id, f"{e}. Tried {tries} times.", hold)
                log.error("%s failed: %s", order["label"], e)
        except Exception as e:
            self.queue.failed(id, str(e))
            log.error("%s failed: %s", order["label"], e)
        else:
            self.queue.delivered(id)
            log.info("%s delivered", order["label"])
