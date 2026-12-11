"""Writes rows to Google Sheets.

https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets.values

The demo sheet (demo/sheet.py) answers the same three requests, so the demo and
the real thing run this same code.
"""

from urllib.parse import quote

import requests
from google.auth.exceptions import GoogleAuthError, TransportError
from google.auth.transport.requests import AuthorizedSession
from google.oauth2.service_account import Credentials

GOOGLE = "https://sheets.googleapis.com"
TIMEOUT = 30


class TryLater(Exception):
    """The sheet is not available right now."""


class MaybeWritten(TryLater):
    """We sent the row but got no answer: it may be in the sheet, or not."""


class NeedsOwner(Exception):
    """Trying again will not help until somebody fixes it."""


class Sheet:
    def __init__(self, session, sheet_id, base_url=GOOGLE, settle_seconds=200):
        self.session = session
        self.url = f"{base_url}/v4/spreadsheets/{sheet_id}/values/"
        # Google may take up to 180 s to finish a request. After a lost answer we
        # wait longer than that before looking whether the row is there.
        self.settle_seconds = settle_seconds

    def add_once(self, tab: str, row: dict, unique: str):
        """Adds the row, unless the sheet already has one with that unique value."""
        headers = [str(h) for h in (self._read(tab, "1:1") or [[]])[0]]
        if not headers:
            headers = list(row)
            self._write("PUT", tab, "A1", "", [headers])
        missing = [name for name in row if headers.count(name) != 1]
        if missing or not headers[0]:
            raise NeedsOwner(f'Row 1 of the tab "{tab}" must have each of these titles once, from column A: {", ".join(row)}')

        column = _letter(headers.index(unique))
        already = {str(cells[0]) for cells in self._read(tab, f"{column}:{column}") if cells}
        if str(row[unique]) in already:
            return
        # None leaves a cell alone: the owner can have columns of their own.
        self._write("POST", tab, "A1", ":append", [[row.get(h) for h in headers]], insertDataOption="INSERT_ROWS")

    def _read(self, tab, cells):
        return self._call("GET", tab, cells, "").get("values", [])

    def _write(self, method, tab, cells, action, values, **params):
        # RAW: text stays text. A customer called "=1+1" is not run as a formula.
        params["valueInputOption"] = "RAW"
        return self._call(method, tab, cells, action, params=params, json={"values": values})

    def _call(self, method, tab, cells, action, **kwargs):
        tab = tab.replace("'", "''")
        url = self.url + quote(f"'{tab}'!{cells}", safe="") + action
        unavailable = MaybeWritten if action == ":append" else TryLater
        try:
            r = self.session.request(method, url, timeout=TIMEOUT, **kwargs)
        except GoogleAuthError as e:
            if isinstance(e, TransportError) or getattr(e, "retryable", False):
                raise TryLater("Google's sign-in is not answering") from e
            raise NeedsOwner(f"Google did not accept the key: {e}") from e
        except requests.RequestException as e:
            raise unavailable("The sheet is not answering") from e
        if r.status_code >= 500 or r.status_code == 408:
            raise unavailable(f"The sheet is not available (error {r.status_code})")
        if r.status_code == 429:
            raise TryLater("Too many requests to the sheet, slowing down")
        if r.status_code >= 400:
            raise NeedsOwner(_explain(r))
        try:
            return r.json()
        except ValueError as e:
            raise unavailable("The sheet sent an answer I cannot read") from e


def google(key_file, sheet_id) -> Sheet:
    key = Credentials.from_service_account_file(key_file, scopes=["https://www.googleapis.com/auth/spreadsheets"])
    return Sheet(AuthorizedSession(key), sheet_id)


def _explain(response) -> str:
    help = {
        401: "Google did not accept the key.",
        403: "No permission. Is the sheet shared, as editor, with the email inside the key file?",
        404: "Google cannot find the sheet. Is GOOGLE_SHEET_ID right?",
        400: "Google rejected the request. Is the tab's name right?",
    }.get(response.status_code, "The sheet rejected the order.")
    try:
        detail = response.json()["error"]["message"]
    except (ValueError, KeyError, TypeError):
        detail = ""
    return f"{help} (error {response.status_code}) {detail}".strip()


def _letter(index: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA"""
    letters = ""
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        letters = chr(65 + rest) + letters
    return letters
