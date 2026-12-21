"""Shared adapter protocol, header detection, and parse helpers."""

from __future__ import annotations

import csv
import io
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Protocol

from fin_tracker.models import AccountKind, ParseError, ParseResult

TWOPLACES = Decimal("0.01")
_BOM = "\ufeff"


class BankAdapter(Protocol):
    name: str
    account_kind: AccountKind

    def matches(self, headers: Sequence[str]) -> bool:
        """Return True if ``headers`` are already normalized."""
        ...

    def parse(
        self,
        rows: Sequence[Mapping[str, str]],
        *,
        person: str,
        account: str,
    ) -> ParseResult: ...


def normalize_header_cell(value: str) -> str:
    return value.replace(_BOM, "").strip().lower()


def normalize_headers(headers: Sequence[str]) -> tuple[str, ...]:
    return tuple(normalize_header_cell(h) for h in headers)


def normalize_description(value: str | None) -> str:
    if value is None:
        return ""
    return value.strip()


def parse_decimal(text: str | None) -> Decimal:
    if text is None or not str(text).strip():
        raise ParseError("missing decimal value")
    try:
        amount = Decimal(str(text).strip())
    except InvalidOperation as exc:
        raise ParseError(f"invalid decimal value: {text!r}") from exc
    if not amount.is_finite():
        raise ParseError(f"non-finite decimal value: {text!r}")
    return amount.quantize(TWOPLACES)


def parse_date(text: str | None, fmt: str) -> date:
    if text is None or not str(text).strip():
        raise ParseError("missing date value")
    try:
        return datetime.strptime(str(text).strip(), fmt).date()
    except ValueError as exc:
        raise ParseError(f"invalid date {text!r} for format {fmt}") from exc


def parse_mdy_yy(text: str | None) -> date:
    """Parse ``MM/DD/YY`` with years windowed to 2000-2099."""
    if text is None or not str(text).strip():
        raise ParseError("missing date value")
    parts = str(text).strip().split("/")
    if len(parts) != 3:
        raise ParseError(f"invalid MM/DD/YY date: {text!r}")
    try:
        month, day, year = (int(p) for p in parts)
    except ValueError as exc:
        raise ParseError(f"invalid MM/DD/YY date: {text!r}") from exc
    if year < 100:
        year += 2000
    if not 2000 <= year <= 2099:
        raise ParseError(f"year out of range in date: {text!r}")
    try:
        return date(year, month, day)
    except ValueError as exc:
        raise ParseError(f"invalid MM/DD/YY date: {text!r}") from exc


def is_blank_row(row: Mapping[str, str]) -> bool:
    return all(not (value or "").strip() for value in row.values())


def cell(row: Mapping[str, str], key: str) -> str:
    return row.get(key, "")


def read_csv_text(text: str) -> tuple[tuple[str, ...], list[dict[str, str]]]:
    """Parse CSV text into normalized headers and canonicalized row dicts."""
    if text.startswith(_BOM):
        text = text[len(_BOM) :]
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ParseError("CSV is missing a header row")
    headers = normalize_headers(reader.fieldnames)
    rows: list[dict[str, str]] = []
    for raw in reader:
        canonical = {
            normalize_header_cell(key or ""): "" if value is None else str(value)
            for key, value in raw.items()
        }
        rows.append(canonical)
    return headers, rows


def detect_adapter(headers: Sequence[str]) -> BankAdapter:
    from fin_tracker.adapters.abt_checking import AbtCheckingAdapter
    from fin_tracker.adapters.capital_one_cc import CapitalOneCcAdapter
    from fin_tracker.adapters.capital_one_hysa import CapitalOneHysaAdapter
    from fin_tracker.adapters.citi_cc import CitiCcAdapter

    adapters: tuple[BankAdapter, ...] = (
        AbtCheckingAdapter(),
        CapitalOneHysaAdapter(),
        CapitalOneCcAdapter(),
        CitiCcAdapter(),
    )
    normalized = normalize_headers(headers)
    for adapter in adapters:
        if adapter.matches(normalized):
            return adapter
    raise ParseError(f"unrecognized CSV headers: {tuple(headers)!r}")


def parse_csv_text(text: str, *, person: str, account: str) -> ParseResult:
    headers, rows = read_csv_text(text)
    adapter = detect_adapter(headers)
    return adapter.parse(rows, person=person, account=account)
