"""Citi credit-card CSV adapter."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from fin_tracker.adapters.base import (
    cell,
    is_blank_row,
    normalize_description,
    normalize_headers,
    parse_date,
    parse_decimal,
)
from fin_tracker.adapters.capital_one_cc import signed_cc_amount
from fin_tracker.models import AccountKind, ParsedTxn, ParseError, ParseResult

HEADERS = (
    "status",
    "date",
    "description",
    "debit",
    "credit",
    "member name",
)
_DATE_FMT = "%m/%d/%Y"


class CitiCcAdapter:
    name = "citi_cc"
    account_kind = AccountKind.CREDIT_CARD

    def matches(self, headers: Sequence[str]) -> bool:
        return normalize_headers(headers) == HEADERS

    def parse(
        self,
        rows: Sequence[Mapping[str, str]],
        *,
        person: str,
        account: str,
    ) -> ParseResult:
        transactions: list[ParsedTxn] = []
        for index, row in enumerate(rows, start=2):
            if is_blank_row(row):
                continue
            status = cell(row, "status").strip().lower()
            if status != "cleared":
                continue
            try:
                txn_date = parse_date(cell(row, "date"), _DATE_FMT)
                description = normalize_description(cell(row, "description"))
                side, raw = signed_cc_amount(cell(row, "debit"), cell(row, "credit"))
                magnitude = abs(parse_decimal(raw))
                amount = -magnitude if side == "debit" else magnitude
                if amount == 0:
                    raise ParseError("zero-amount transactions are not allowed")
                transactions.append(
                    ParsedTxn(
                        date=txn_date,
                        person=person,
                        account=account,
                        description=description,
                        amount=amount,
                        account_kind=self.account_kind,
                    )
                )
            except ParseError as exc:
                raise ParseError(f"citi_cc row {index}: {exc}") from exc
        return ParseResult(tuple(transactions), ())
