"""Frozen domain types for parsed rows, ledger records, and balances."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum


class TxnType(StrEnum):
    INCOME = "Income"
    EXPENSE = "Expense"
    TRANSFER = "Transfer"


class AccountKind(StrEnum):
    CHECKING = "checking"
    HYSA = "hysa"
    CREDIT_CARD = "credit_card"


@dataclass(frozen=True, slots=True)
class ParsedTxn:
    """A normalized transaction before classification and Txn_ID assignment."""

    date: date
    person: str
    account: str
    description: str
    amount: Decimal
    account_kind: AccountKind


@dataclass(frozen=True, slots=True)
class Transaction:
    """A fully classified ledger row."""

    date: date
    person: str
    account: str
    description: str
    amount: Decimal
    type: TxnType
    category: str
    txn_id: str


@dataclass(frozen=True, slots=True)
class BalanceSnapshot:
    date: date
    person: str
    account: str
    balance: Decimal


@dataclass(frozen=True, slots=True)
class ParseResult:
    transactions: tuple[ParsedTxn, ...]
    balances: tuple[BalanceSnapshot, ...]


class ParseError(ValueError):
    """Raised when a CSV row or file cannot be parsed."""
