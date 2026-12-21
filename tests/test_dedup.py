"""Tests for Txn_ID assignment, occurrence indexing, and merges."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from fin_tracker.dedup import (
    assign_txn_ids,
    collapse_balances,
    make_txn_id,
    merge_balances,
    merge_transactions,
    normalize_desc_for_id,
)
from fin_tracker.models import (
    AccountKind,
    BalanceSnapshot,
    ParsedTxn,
    Transaction,
    TxnType,
)


def _parsed(description: str, amount: str, day: int = 4) -> ParsedTxn:
    return ParsedTxn(
        date=date(2026, 3, day),
        person="alex",
        account="rewards",
        description=description,
        amount=Decimal(amount),
        account_kind=AccountKind.CREDIT_CARD,
    )


def test_normalize_desc_collapses_whitespace() -> None:
    assert normalize_desc_for_id("  costco   gas ") == "COSTCO GAS"


def test_same_day_duplicates_get_distinct_ids() -> None:
    assigned = assign_txn_ids((_parsed("CITY TRANSIT", "-2.75"), _parsed("CITY TRANSIT", "-2.75")))
    ids = [txn_id for _txn, txn_id in assigned]
    assert ids[0] != ids[1]
    assert len(ids[0]) == 16


def test_txn_id_is_stable_and_filename_independent() -> None:
    first = make_txn_id(
        person="alex",
        account="rewards",
        txn_date=date(2026, 3, 4),
        description="CITY TRANSIT",
        amount=Decimal("-2.75"),
        occurrence=0,
    )
    second = make_txn_id(
        person="alex",
        account="rewards",
        txn_date=date(2026, 3, 4),
        description="city  transit",
        amount=Decimal("-2.75"),
        occurrence=0,
    )
    assert first == second


def test_merge_keeps_existing_classification() -> None:
    existing = Transaction(
        date=date(2026, 3, 4),
        person="alex",
        account="rewards",
        description="CITY TRANSIT",
        amount=Decimal("-2.75"),
        type=TxnType.EXPENSE,
        category="transit",
        txn_id="aaaaaaaaaaaaaaaa",
    )
    incoming = Transaction(
        date=date(2026, 3, 4),
        person="alex",
        account="rewards",
        description="CITY TRANSIT",
        amount=Decimal("-2.75"),
        type=TxnType.EXPENSE,
        category="UNCATEGORIZED",
        txn_id="aaaaaaaaaaaaaaaa",
    )
    merged = merge_transactions((existing,), (incoming,))
    assert len(merged) == 1
    assert merged[0].category == "transit"


def test_collapse_checking_keeps_last_and_hysa_keeps_first() -> None:
    snaps = (
        BalanceSnapshot(date(2026, 3, 1), "alex", "acct", Decimal("1.00")),
        BalanceSnapshot(date(2026, 3, 1), "alex", "acct", Decimal("2.00")),
    )
    checking = collapse_balances(snaps, AccountKind.CHECKING)
    hysa = collapse_balances(snaps, AccountKind.HYSA)
    assert checking[0].balance == Decimal("2.00")
    assert hysa[0].balance == Decimal("1.00")


def test_merge_balances_later_snapshot_replaces() -> None:
    existing = (BalanceSnapshot(date(2026, 3, 1), "alex", "checking", Decimal("10.00")),)
    incoming = (BalanceSnapshot(date(2026, 3, 1), "alex", "checking", Decimal("11.00")),)
    merged = merge_balances(existing, incoming)
    assert merged[0].balance == Decimal("11.00")
