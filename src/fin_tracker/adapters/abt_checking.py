"""American Bank & Trust checking CSV adapter."""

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
from fin_tracker.models import (
    AccountKind,
    BalanceSnapshot,
    ParsedTxn,
    ParseError,
    ParseResult,
)

HEADERS = (
    "date",
    "ref/check",
    "description",
    "amount",
    "balance",
    "memo",
    "category",
)
_DATE_FMT = "%m/%d/%Y"
_LEDGER_BAL = "daily ledger bal"


class AbtCheckingAdapter:
    name = "abt_checking"
    account_kind = AccountKind.CHECKING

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
        balances: list[BalanceSnapshot] = []
        for index, row in enumerate(rows, start=2):
            if is_blank_row(row):
                continue
            description = normalize_description(cell(row, "description"))
            amount_text = cell(row, "amount").strip()
            balance_text = cell(row, "balance").strip()
            try:
                txn_date = parse_date(cell(row, "date"), _DATE_FMT)
                if description.lower() == _LEDGER_BAL or not amount_text:
                    if not balance_text:
                        raise ParseError("Daily Ledger Bal row is missing Balance")
                    balances.append(
                        BalanceSnapshot(
                            date=txn_date,
                            person=person,
                            account=account,
                            balance=parse_decimal(balance_text),
                        )
                    )
                    continue
                amount = parse_decimal(amount_text)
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
                raise ParseError(f"abt_checking row {index}: {exc}") from exc
        return ParseResult(tuple(transactions), tuple(balances))
