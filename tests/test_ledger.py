"""Tests for atomic ledger persistence and inbox helpers."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from fin_tracker.inbox import (
    LockBusyError,
    archive_destination,
    discover_inbox_files,
    ingest_lock,
    sha256_bytes,
)
from fin_tracker.ledger import (
    IngestState,
    ProcessedFile,
    atomic_write_text,
    load_balances,
    load_state,
    load_transactions,
    save_balances,
    save_state,
    save_transactions,
)
from fin_tracker.models import BalanceSnapshot, Transaction, TxnType


def test_round_trip_transactions_and_balances(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    txn = Transaction(
        date=date(2026, 3, 1),
        person="alex",
        account="checking",
        description="PAYROLL ACME",
        amount=Decimal("2000.00"),
        type=TxnType.INCOME,
        category="payroll",
        txn_id="abcd1234abcd1234",
    )
    snap = BalanceSnapshot(
        date=date(2026, 3, 1),
        person="alex",
        account="checking",
        balance=Decimal("1700.00"),
    )
    save_transactions(data_dir, (txn,))
    save_balances(data_dir, (snap,))
    assert load_transactions(data_dir) == (txn,)
    assert load_balances(data_dir) == (snap,)
    text = (data_dir / "transactions.csv").read_text(encoding="utf-8")
    assert text.startswith("Date,Person,Account,Description,Amount,Type,Category,Txn_ID\n")


def test_state_round_trip(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    state = IngestState(
        version=1,
        files={
            "abc": ProcessedFile(
                path="inbox/alex/a.csv",
                archived_as="archive/alex/a.csv",
                processed_at="2026-12-20T21:00:00Z",
            )
        },
    )
    save_state(data_dir, state)
    loaded = load_state(data_dir)
    assert loaded.files["abc"].archived_as == "archive/alex/a.csv"


def test_atomic_write_replaces_existing(tmp_path: Path) -> None:
    path = tmp_path / "out.txt"
    atomic_write_text(path, "one\n")
    atomic_write_text(path, "two\n")
    assert path.read_text(encoding="utf-8") == "two\n"


def test_discover_csv_case_insensitive(tmp_path: Path) -> None:
    inbox = tmp_path / "inbox" / "alex"
    inbox.mkdir(parents=True)
    (inbox / "alex_cc_warehouse_2026_03-01_03-31.CSV").write_text("x", encoding="utf-8")
    (inbox / "notes.txt").write_text("ignore", encoding="utf-8")
    found = discover_inbox_files(tmp_path)
    assert len(found) == 1
    assert found[0].path.suffix == ".CSV"
    assert found[0].person == "alex"


def test_archive_destination_adds_hash_when_name_exists(tmp_path: Path) -> None:
    dest_dir = tmp_path / "archive" / "alex"
    dest_dir.mkdir(parents=True)
    (dest_dir / "file.csv").write_text("old", encoding="utf-8")
    dest = archive_destination(tmp_path, "alex", "file.csv", "abcdef123456")
    assert dest.name == "file_abcdef12.csv"


def test_ingest_lock_is_exclusive(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    with ingest_lock(data_dir), pytest.raises(LockBusyError), ingest_lock(data_dir):
        raise AssertionError("second lock should not be acquired")


def test_sha256_is_stable() -> None:
    assert sha256_bytes(b"abc") == sha256_bytes(b"abc")
    assert sha256_bytes(b"abc") != sha256_bytes(b"abd")
