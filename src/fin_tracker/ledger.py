"""Atomic CSV / JSON persistence for the ledger, balances, and ingest state."""

from __future__ import annotations

import contextlib
import csv
import io
import json
import os
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from fin_tracker.models import BalanceSnapshot, ParseError, Transaction, TxnType

TRANSACTION_COLUMNS = (
    "Date",
    "Person",
    "Account",
    "Description",
    "Amount",
    "Type",
    "Category",
    "Txn_ID",
)
BALANCE_COLUMNS = ("Date", "Person", "Account", "Balance")
STATE_VERSION = 1


@dataclass(frozen=True, slots=True)
class ProcessedFile:
    path: str
    archived_as: str
    processed_at: str


@dataclass(frozen=True, slots=True)
class IngestState:
    version: int
    files: dict[str, ProcessedFile]


def transactions_path(data_dir: Path) -> Path:
    return data_dir / "transactions.csv"


def balances_path(data_dir: Path) -> Path:
    return data_dir / "balances.csv"


def state_path(data_dir: Path) -> Path:
    return data_dir / "state.json"


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except Exception:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp_name)
        raise


def _format_amount(amount: Decimal) -> str:
    return f"{amount:.2f}"


def render_transactions_csv(transactions: Sequence[Transaction]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer,
        fieldnames=TRANSACTION_COLUMNS,
        lineterminator="\n",
    )
    writer.writeheader()
    for txn in transactions:
        writer.writerow(
            {
                "Date": txn.date.isoformat(),
                "Person": txn.person,
                "Account": txn.account,
                "Description": txn.description,
                "Amount": _format_amount(txn.amount),
                "Type": txn.type.value,
                "Category": txn.category,
                "Txn_ID": txn.txn_id,
            }
        )
    return buffer.getvalue()


def render_balances_csv(balances: Sequence[BalanceSnapshot]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer,
        fieldnames=BALANCE_COLUMNS,
        lineterminator="\n",
    )
    writer.writeheader()
    for snap in balances:
        writer.writerow(
            {
                "Date": snap.date.isoformat(),
                "Person": snap.person,
                "Account": snap.account,
                "Balance": _format_amount(snap.balance),
            }
        )
    return buffer.getvalue()


def render_state_json(state: IngestState) -> str:
    payload = {
        "version": state.version,
        "files": {
            digest: {
                "path": record.path,
                "archived_as": record.archived_as,
                "processed_at": record.processed_at,
            }
            for digest, record in sorted(state.files.items())
        },
    }
    return json.dumps(payload, indent=2, sort_keys=True) + "\n"


def load_transactions(data_dir: Path) -> tuple[Transaction, ...]:
    path = transactions_path(data_dir)
    if not path.is_file():
        return ()
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            return ()
        rows: list[Transaction] = []
        for raw in reader:
            rows.append(
                Transaction(
                    date=date.fromisoformat(raw["Date"]),
                    person=raw["Person"],
                    account=raw["Account"],
                    description=raw["Description"],
                    amount=Decimal(raw["Amount"]),
                    type=TxnType(raw["Type"]),
                    category=raw["Category"],
                    txn_id=raw["Txn_ID"],
                )
            )
    return tuple(rows)


def load_balances(data_dir: Path) -> tuple[BalanceSnapshot, ...]:
    path = balances_path(data_dir)
    if not path.is_file():
        return ()
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            return ()
        rows: list[BalanceSnapshot] = []
        for raw in reader:
            rows.append(
                BalanceSnapshot(
                    date=date.fromisoformat(raw["Date"]),
                    person=raw["Person"],
                    account=raw["Account"],
                    balance=Decimal(raw["Balance"]),
                )
            )
    return tuple(rows)


def load_state(data_dir: Path) -> IngestState:
    path = state_path(data_dir)
    if not path.is_file():
        return IngestState(version=STATE_VERSION, files={})
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ParseError("state.json root must be an object")
    files_raw = payload.get("files", {})
    if not isinstance(files_raw, dict):
        raise ParseError("state.json files must be an object")
    files: dict[str, ProcessedFile] = {}
    for digest, record in files_raw.items():
        if not isinstance(record, dict):
            raise ParseError(f"state.json entry {digest!r} must be an object")
        files[str(digest)] = ProcessedFile(
            path=str(record["path"]),
            archived_as=str(record["archived_as"]),
            processed_at=str(record["processed_at"]),
        )
    version = int(payload.get("version", STATE_VERSION))
    return IngestState(version=version, files=files)


def save_transactions(data_dir: Path, transactions: Sequence[Transaction]) -> None:
    atomic_write_text(transactions_path(data_dir), render_transactions_csv(transactions))


def save_balances(data_dir: Path, balances: Sequence[BalanceSnapshot]) -> None:
    atomic_write_text(balances_path(data_dir), render_balances_csv(balances))


def save_state(data_dir: Path, state: IngestState) -> None:
    atomic_write_text(state_path(data_dir), render_state_json(state))
