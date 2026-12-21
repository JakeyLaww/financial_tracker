"""Capital One / Discover credit-card CSV adapter."""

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
from fin_tracker.models import AccountKind, ParsedTxn, ParseError, ParseResult

HEADERS = (
    "transaction date",
    "posted date",
    "card no.",
    "description",
    "category",
    "debit",
    "credit",
)
_DATE_FMT = "%Y-%m-%d"


def signed_cc_amount(debit_text: str, credit_text: str) -> tuple[str, str]:
    debit = debit_text.strip()
    credit = credit_text.strip()
    if debit and credit:
        raise ParseError("row has both Debit and Credit populated")
    if debit:
        return "debit", debit
    if credit:
        return "credit", credit
    raise ParseError("row is missing both Debit and Credit")


class CapitalOneCcAdapter:
    name = "capital_one_cc"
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
            try:
                txn_date = parse_date(cell(row, "transaction date"), _DATE_FMT)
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
                raise ParseError(f"capital_one_cc row {index}: {exc}") from exc
        return ParseResult(tuple(transactions), ())
