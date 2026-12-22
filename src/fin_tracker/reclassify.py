"""Rebuild Type and Category on an existing ledger from current config."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from fin_tracker.categorizer import apply_classification
from fin_tracker.config import (
    AppConfig,
    infer_account_from_filename,
    infer_account_kind_from_filename,
)
from fin_tracker.models import AccountKind, BalanceSnapshot, ParsedTxn, Transaction


def collect_account_kinds(
    archive_files: Sequence[tuple[str, str]],
    balances: Sequence[BalanceSnapshot],
    config: AppConfig,
) -> dict[tuple[str, str], AccountKind]:
    """Map ``(person, account)`` to an account kind.

    Archive filenames are the primary source. Balance snapshots fill in bank
    accounts whose archive name cannot be parsed. Credit-card vs bank is the
    distinction classification needs; bank files use checking sign rules.
    """
    kinds: dict[tuple[str, str], AccountKind] = {}
    for person, filename in archive_files:
        try:
            account = infer_account_from_filename(filename, config)
        except ValueError:
            continue
        kind = infer_account_kind_from_filename(filename, config)
        if kind is None:
            continue
        kinds[(person, account)] = kind
    for snap in balances:
        kinds.setdefault((snap.person, snap.account), AccountKind.CHECKING)
    return kinds


def reclassify_transactions(
    transactions: Sequence[Transaction],
    kinds: Mapping[tuple[str, str], AccountKind],
    config: AppConfig,
) -> tuple[Transaction, ...]:
    """Return ledger rows with Type and Category recomputed from ``config``."""
    updated: list[Transaction] = []
    missing: set[tuple[str, str]] = set()
    for txn in transactions:
        kind = kinds.get((txn.person, txn.account))
        if kind is None:
            missing.add((txn.person, txn.account))
            continue
        parsed = ParsedTxn(
            date=txn.date,
            person=txn.person,
            account=txn.account,
            description=txn.description,
            amount=txn.amount,
            account_kind=kind,
        )
        updated.append(apply_classification(parsed, config, txn.txn_id))
    if missing:
        rendered = ", ".join(f"{person}/{account}" for person, account in sorted(missing))
        raise ValueError(f"cannot determine account kind for: {rendered}")
    return tuple(sorted(updated, key=lambda txn: (txn.date, txn.person, txn.account, txn.txn_id)))
