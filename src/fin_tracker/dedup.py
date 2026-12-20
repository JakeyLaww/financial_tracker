"""Txn_ID assignment, occurrence indexing, and ledger merges."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from datetime import date
from decimal import Decimal

from fin_tracker.models import AccountKind, BalanceSnapshot, ParsedTxn, Transaction


def normalize_desc_for_id(description: str) -> str:
    return " ".join(description.upper().split())


def make_txn_id(
    *,
    person: str,
    account: str,
    txn_date: date,
    description: str,
    amount: Decimal,
    occurrence: int,
) -> str:
    payload = (
        f"{person}|{account}|{txn_date.isoformat()}|"
        f"{normalize_desc_for_id(description)}|{amount:.2f}|{occurrence}"
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def assign_txn_ids(transactions: Sequence[ParsedTxn]) -> tuple[tuple[ParsedTxn, str], ...]:
    """Assign per-file occurrence indexes and deterministic Txn_IDs."""
    counts: dict[tuple[date, str, Decimal], int] = {}
    assigned: list[tuple[ParsedTxn, str]] = []
    for txn in transactions:
        key = (txn.date, normalize_desc_for_id(txn.description), txn.amount)
        occurrence = counts.get(key, 0)
        counts[key] = occurrence + 1
        txn_id = make_txn_id(
            person=txn.person,
            account=txn.account,
            txn_date=txn.date,
            description=txn.description,
            amount=txn.amount,
            occurrence=occurrence,
        )
        assigned.append((txn, txn_id))
    return tuple(assigned)


def merge_transactions(
    existing: Sequence[Transaction],
    incoming: Sequence[Transaction],
) -> tuple[Transaction, ...]:
    by_id = {txn.txn_id: txn for txn in existing}
    for txn in incoming:
        by_id.setdefault(txn.txn_id, txn)
    return tuple(
        sorted(by_id.values(), key=lambda txn: (txn.date, txn.person, txn.account, txn.txn_id))
    )


def collapse_balances(
    snapshots: Sequence[BalanceSnapshot],
    kind: AccountKind,
) -> tuple[BalanceSnapshot, ...]:
    """Keep one end-of-day snapshot per (Date, Person, Account)."""
    chosen: dict[tuple[date, str, str], BalanceSnapshot] = {}
    for snap in snapshots:
        key = (snap.date, snap.person, snap.account)
        if kind is AccountKind.HYSA:
            chosen.setdefault(key, snap)
        else:
            chosen[key] = snap
    return tuple(chosen.values())


def merge_balances(
    existing: Sequence[BalanceSnapshot],
    incoming: Sequence[BalanceSnapshot],
) -> tuple[BalanceSnapshot, ...]:
    merged = {(snap.date, snap.person, snap.account): snap for snap in existing}
    for snap in incoming:
        merged[(snap.date, snap.person, snap.account)] = snap
    return tuple(sorted(merged.values(), key=lambda snap: (snap.date, snap.person, snap.account)))
