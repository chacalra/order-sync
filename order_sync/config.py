"""Reads sync.toml and turns a store's order into a row for the sheet."""

import re
import tomllib
from dataclasses import dataclass
from datetime import datetime


class ConfigError(Exception):
    """Something in sync.toml or .env is missing or wrong."""


class RowError(Exception):
    """This order cannot be turned into a row."""


@dataclass(frozen=True)
class Sync:
    topic: str
    label: str
    tab: str
    unique: str
    columns: dict
    show: tuple = ()  # the columns that the status page shows

    def row(self, data: dict) -> dict:
        """{"Column": value} for one order."""
        row = {}
        for name, rule in self.columns.items():
            try:
                row[name] = _value(rule, data)
            except (ValueError, TypeError, AttributeError) as e:
                raise RowError(f'Could not fill the column "{name}": {e}') from e
        if not row[self.unique]:
            raise RowError(f'The column "{self.unique}" came out empty')
        return row

    def key(self, data: dict) -> str:
        return _fill(self.columns[self.unique], data)

    def title(self, data: dict) -> str:
        return _fill(self.label, data)


@dataclass(frozen=True)
class Config:
    title: str
    retry_after: list  # seconds; the last one repeats
    give_up_after: int  # tries
    syncs: dict  # by topic


def load(path) -> Config:
    try:
        with open(path, "rb") as f:
            raw = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise ConfigError(f"{path}: {e}") from e

    retry_after = raw.get("retry_after_seconds")
    if not retry_after or not all(isinstance(s, (int, float)) and s > 0 for s in retry_after):
        raise ConfigError("sync.toml: retry_after_seconds must be a list of seconds")

    give_up_after = raw.get("give_up_after_tries")
    if not isinstance(give_up_after, int) or give_up_after < 1:
        raise ConfigError("sync.toml: give_up_after_tries must be a number")

    syncs = {}
    for block in raw.get("sync", []):
        try:
            sync = Sync(**block)
        except TypeError as e:
            raise ConfigError(f"sync.toml: a [[sync]] block is wrong: {e}") from e
        for name, rule in sync.columns.items():
            if not isinstance(rule, str) and set(rule) not in ({"number"}, {"date"}, {"list", "each"}):
                raise ConfigError(f'sync.toml: I do not understand the column "{name}"')
        # The unique column is compared as text with what the sheet already has.
        if not isinstance(sync.columns.get(sync.unique), str):
            raise ConfigError(f'sync.toml: unique = "{sync.unique}" must be one of the plain text columns')
        if unknown := set(sync.show) - set(sync.columns):
            raise ConfigError(f"sync.toml: show has columns that do not exist: {', '.join(unknown)}")
        if sync.topic in syncs:
            raise ConfigError(f"sync.toml: {sync.topic} appears twice")
        syncs[sync.topic] = sync
    if not syncs:
        raise ConfigError("sync.toml: there is no [[sync]] block")
    return Config(raw.get("title", "Orders"), retry_after, give_up_after, syncs)


def _value(rule, data):
    if isinstance(rule, str):
        return _fill(rule, data)
    if "list" in rule:
        return ", ".join(_fill(rule["each"], item) for item in _find(data, rule["list"]) or [])
    if "number" in rule:
        text = _fill(rule["number"], data)
        return float(text) if text else ""
    text = _fill(rule["date"], data)
    return datetime.fromisoformat(text).strftime("%Y-%m-%d %H:%M") if text else ""


def _fill(template: str, data: dict) -> str:
    """"{customer.first_name}!" -> "Ana!". A field the store did not send is left blank."""

    def field(match):
        value = _find(data, match[1])
        return "" if value is None else str(value)

    return " ".join(re.sub(r"\{([\w.]+)\}", field, template).split())


def _find(data, path: str):
    for key in path.split("."):
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data
