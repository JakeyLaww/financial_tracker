"""Capital One high-yield savings CSV adapter."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

from fin_tracker.adapters.base import (
    cell,
    is_blank_row,
    normalize_description,
    normalize_headers,
    parse_decimal,
    parse_mdy_yy,
)
from fin_tracker.models import (
    AccountKind,
    BalanceSnapshot,
    ParsedTxn,
    ParseError,
    ParseResult,
)

HEADERS = (
    "account number",
    "transaction description",
    "transaction date",
    "transaction type",
    "transaction amount",
    "balance",
)
_EMBEDDED_ACCOUNT = re.compile(r"\bXXX\d+\b", re.IGNORECASE)


def _redact_embedded_accounts(description: str) -> str:
    return _EMBEDDED_ACCOUNT.sub("XXX", description)


class CapitalOneHysaAdapter:
    name = "capital_one_hysa"
    account_kind = AccountKind.HYSA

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
            try:
                txn_date = parse_mdy_yy(cell(row, "transaction date"))
                description = _redact_embedded_accounts(
                    normalize_description(cell(row, "transaction description"))
                )
                raw_amount = parse_decimal(cell(row, "transaction amount"))
                txn_type = cell(row, "transaction type").strip().lower()
                if txn_type == "credit":
                    amount = abs(raw_amount)
                elif txn_type == "debit":
                    amount = -abs(raw_amount)
                else:
                    raise ParseError(f"unknown Transaction Type {cell(row, 'transaction type')!r}")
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
                balance_text = cell(row, "balance").strip()
                if balance_text:
                    balances.append(
                        BalanceSnapshot(
                            date=txn_date,
                            person=person,
                            account=account,
                            balance=parse_decimal(balance_text),
                        )
                    )
            except ParseError as exc:
                raise ParseError(f"capital_one_hysa row {index}: {exc}") from exc
        return ParseResult(tuple(transactions), tuple(balances))
