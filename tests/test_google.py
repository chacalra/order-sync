"""The Google Sheets connector, against made-up answers with the shape of Google's."""

import pytest
import requests
from conftest import Google
from google.auth.exceptions import RefreshError, TransportError

from order_sync.sheets import MaybeWritten, NeedsOwner, Sheet, TryLater, _letter

ROW = {"Order": "=1+1", "Total": 24.0, "Order ID": "820982911946154508"}
TITLES = (200, {"range": "Orders!A1:Z1", "majorDimension": "ROWS", "values": [["Order", "Notes", "Total", "Order ID"]]})
NO_IDS = (200, {"range": "Orders!D1:D1000", "majorDimension": "ROWS", "values": [["Order ID"], [], ["777"]]})
DONE = (200, {"updates": {"updatedRows": 1}})


def google_error(code, message):
    return code, {"error": {"code": code, "message": message, "status": "X"}}


def add(*answers):
    google = Google(*answers)
    Sheet(google, "SHEET").add_once("Orders", ROW, "Order ID")
    return google.calls


def test_adds_the_row_under_the_right_titles():
    calls = add(TITLES, NO_IDS, DONE)
    assert [(method, url) for method, url, _ in calls] == [
        ("GET", "%27Orders%27%211%3A1"),
        ("GET", "%27Orders%27%21D%3AD"),
        ("POST", "%27Orders%27%21A1:append"),
    ]
    sent = calls[2][2]
    assert sent["json"] == {"values": [["=1+1", None, 24.0, "820982911946154508"]]}
    # RAW: so that "=1+1" is not run as a formula.
    assert sent["params"] == {"valueInputOption": "RAW", "insertDataOption": "INSERT_ROWS"}


def test_empty_sheet_gets_the_titles_first():
    calls = add((200, {"range": "Orders!A1:Z1"}), DONE, (200, {"values": [["Order ID"]]}), DONE)
    assert calls[1][0] == "PUT" and calls[1][2]["json"] == {"values": [["Order", "Total", "Order ID"]]}
    assert calls[3][2]["json"] == {"values": [["=1+1", 24.0, "820982911946154508"]]}


def test_a_row_that_is_already_there_is_not_added():
    assert len(add(TITLES, (200, {"values": [["Order ID"], ["820982911946154508"]]}))) == 2


@pytest.mark.parametrize("answer", [
    google_error(500, "Internal"), google_error(503, "The service is currently unavailable."),
    requests.ReadTimeout(), requests.ConnectionError(),
])
def test_no_clear_answer_after_sending_the_row(answer):
    with pytest.raises(MaybeWritten):
        add(TITLES, NO_IDS, answer)


@pytest.mark.parametrize("answer", [
    google_error(429, "Quota exceeded"), google_error(503, "Unavailable"), requests.ConnectTimeout(), TransportError(),
])
def test_problems_before_sending_the_row(answer):
    with pytest.raises(TryLater) as e:
        add(answer)
    assert not isinstance(e.value, MaybeWritten)


def test_quota_exceeded_means_the_row_was_not_written():
    with pytest.raises(TryLater) as e:
        add(TITLES, NO_IDS, google_error(429, "Quota exceeded"))
    assert not isinstance(e.value, MaybeWritten)


@pytest.mark.parametrize("answer, hint", [
    (google_error(403, "The caller does not have permission"), "shared"),
    (google_error(404, "Requested entity was not found."), "GOOGLE_SHEET_ID"),
    (google_error(400, "Unable to parse range: 'Orders'!1:1"), "tab"),
    (RefreshError("invalid_grant"), "did not accept the key"),
])
def test_problems_the_owner_has_to_fix(answer, hint):
    with pytest.raises(NeedsOwner, match=hint):
        add(answer)


def test_column_letters():
    assert [_letter(i) for i in (0, 25, 26, 51, 52, 701, 702)] == ["A", "Z", "AA", "AZ", "BA", "ZZ", "AAA"]
