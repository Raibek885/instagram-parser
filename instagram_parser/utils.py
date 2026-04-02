from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Iterable


def normalize_input_url(url: str) -> str:
    clean = url.strip()
    if not clean:
        return clean
    if clean.startswith("http://") or clean.startswith("https://"):
        return clean
    return f"https://{clean.lstrip('/')}"


def parse_start_date(start_date: str) -> datetime:
    try:
        return datetime.strptime(start_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise ValueError("start_date must be in YYYY-MM-DD format.") from exc


def normalize_spaces(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "")).strip()


def dedupe_preserve_order(items: Iterable[Any]) -> list[Any]:
    seen: set[Any] = set()
    ordered: list[Any] = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        ordered.append(item)
    return ordered


def sort_indexed_columns(columns: Iterable[str]) -> list[str]:
    def sort_key(column: str) -> tuple[str, int]:
        prefix, _, suffix = column.partition("/")
        try:
            index = int(suffix)
        except ValueError:
            index = 0
        return prefix, index

    return sorted(columns, key=sort_key)
