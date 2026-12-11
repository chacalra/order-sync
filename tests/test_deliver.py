"""The sheet fails, the server restarts, answers get lost: each order arrives, once."""

import demo.sheet
from order_sync import main


def states(world):
    return [(o["label"], o["status"]) for o in sorted(world.queue.latest(), key=lambda o: o["id"])]


def test_the_sheet_goes_down_and_comes_back(world):
    world.order(1001)
    world.wait(0)
    world.turn_sheet(on=False)
    for number in (1002, 1003, 1004):
        world.order(number)
        world.wait(1)
    assert world.delivered() == ["1001"]
    assert world.queue.counts() == {"received": 4, "delivered": 1, "waiting": 3, "failed": 0}

    world.turn_sheet(on=True)
    world.wait(60)
    assert world.delivered() == ["1001", "1002", "1003", "1004"]  # in order
    assert world.queue.counts() == {"received": 4, "delivered": 4, "waiting": 0, "failed": 0}
    world.wait(3600)
    assert len(world.delivered()) == 4


def test_waits_longer_each_time(world):
    world.turn_sheet(on=False)
    world.order()
    tried = []
    for _ in range(1100):
        before = world.queue.latest()[0]["attempts"]
        world.wait(1)
        if world.queue.latest()[0]["attempts"] > before:
            tried.append(world.clock)
    gaps = [b - a for a, b in zip(tried, tried[1:])]
    assert gaps == [3, 5, 10, 30, 60, 300, 300, 300]


def test_restart_with_orders_waiting(world):
    world.turn_sheet(on=False)
    for number in (1001, 1002):
        world.order(number)
    world.wait(0)
    world.start()
    world.turn_sheet(on=True)
    world.wait(10)
    assert world.delivered() == ["1001", "1002"]


def test_row_written_but_the_answer_was_lost(world):
    demo.sheet.saved.data["lose_reply"] = True
    world.order()
    world.wait(0)
    assert world.delivered() == ["1001"]  # it is there, but we do not know
    assert states(world) == [("#1001", "waiting")]
    world.wait(199)  # Google might still be writing it: too soon to look
    world.queue.retry()
    world.worker.deliver_due()
    assert states(world) == [("#1001", "waiting")]
    world.wait(1)
    assert states(world) == [("#1001", "delivered")]
    assert world.delivered() == ["1001"]


def test_crash_right_after_writing_the_row(world, monkeypatch):
    world.order()
    monkeypatch.setattr(world.queue, "delivered", lambda id: (_ for _ in ()).throw(SystemExit))
    try:
        world.wait(0)
    except SystemExit:
        pass
    assert states(world) == [("#1001", "sending")] and world.delivered() == ["1001"]
    world.start()
    world.wait(199)
    assert states(world) == [("#1001", "waiting")]
    world.wait(1)
    assert states(world) == [("#1001", "delivered")] and world.delivered() == ["1001"]


def test_gives_up_in_the_end_and_can_be_retried_by_hand(world):
    world.turn_sheet(on=False)
    world.order()
    for _ in range(world.config.give_up_after - 1):
        world.wait(300)
    assert states(world) == [("#1001", "waiting")]
    world.wait(300)
    assert states(world) == [("#1001", "failed")]
    page = world.web.get("/", auth=("", "test-password")).text
    assert "Tried 300 times" in page and "Try again" in page

    world.turn_sheet(on=True)
    world.wait(30_000)
    assert states(world) == [("#1001", "failed")]
    world.web.post("/retry/1", auth=("", "test-password"))
    world.wait(0)
    assert states(world) == [("#1001", "delivered")] and world.delivered() == ["1001"]


def test_one_bad_order_does_not_stop_the_rest(world):
    world.order(1001, total_price="a lot")
    world.order(1002)
    world.wait(0)
    assert states(world) == [("#1001", "failed"), ("#1002", "delivered")]
    assert '"Total"' in world.queue.latest()[0]["error"]


def test_the_owner_can_move_and_add_columns(world):
    demo.sheet.saved.data["tabs"]["Orders"] = [["Order ID", "Shipped?", "Order", "Date", "Customer", "Items", "Total"]]
    world.order()
    world.wait(0)
    row = world.rows()[1]
    assert (row[0], row[1], row[2], row[6]) == ("1001", "", "#1001", 404.95)
    world.queue.retry()
    world.order()
    world.wait(0)
    assert len(world.rows()) == 2


def test_a_missing_column_is_explained(world):
    demo.sheet.saved.data["tabs"]["Orders"] = [["Order", "Date"]]
    world.order()
    world.wait(0)
    assert states(world) == [("#1001", "failed")]
    assert "must have each of these titles" in world.queue.latest()[0]["error"]


def test_the_real_thread(world):
    import time

    with world.web:
        assert world.web.get("/health").status_code == 200
        world.order()
        for _ in range(50):
            if world.delivered():
                break
            time.sleep(0.1)
    assert world.delivered() == ["1001"]


def test_live_mode_refuses_to_start_half_configured(monkeypatch, capsys):
    import pytest

    monkeypatch.setenv("MODE", "live")
    monkeypatch.setenv("SHOPIFY_WEBHOOK_SECRET", "something")
    monkeypatch.delenv("GOOGLE_SHEET_ID", raising=False)
    with pytest.raises(SystemExit, match="GOOGLE_SHEET_ID"):
        main.app()
