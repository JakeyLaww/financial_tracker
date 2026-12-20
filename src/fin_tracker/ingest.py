"""Coordinate one ingest run. Filesystem access goes through inbox/ledger."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from fin_tracker.adapters.base import detect_adapter, parse_csv_text, read_csv_text
from fin_tracker.categorizer import apply_classification
from fin_tracker.config import AppConfig, infer_account_from_filename
from fin_tracker.dedup import (
    assign_txn_ids,
    collapse_balances,
    merge_balances,
    merge_transactions,
)
from fin_tracker.inbox import (
    LockBusyError,
    archive_destination,
    archive_file,
    decode_csv_bytes,
    discover_inbox_files,
    ingest_lock,
    read_bytes,
    sha256_bytes,
)
from fin_tracker.ledger import (
    IngestState,
    ProcessedFile,
    load_balances,
    load_state,
    load_transactions,
    save_balances,
    save_state,
    save_transactions,
)
from fin_tracker.models import BalanceSnapshot, ParseError, Transaction


@dataclass(frozen=True, slots=True)
class IngestResult:
    exit_code: int
    messages: tuple[str, ...]
    processed: int
    failed: int
    duplicates: int


def _relative_to_data(data_dir: Path, path: Path) -> str:
    try:
        return path.relative_to(data_dir).as_posix()
    except ValueError:
        return path.as_posix()


def _utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def run_ingest(data_dir: Path, config: AppConfig) -> IngestResult:
    try:
        with ingest_lock(data_dir):
            return _run_ingest_locked(data_dir, config)
    except LockBusyError as exc:
        return IngestResult(1, (str(exc),), 0, 0, 0)


def _run_ingest_locked(data_dir: Path, config: AppConfig) -> IngestResult:
    messages: list[str] = []
    state = load_state(data_dir)
    existing_txns = load_transactions(data_dir)
    existing_balances = load_balances(data_dir)

    new_txns: list[Transaction] = []
    new_balances: list[BalanceSnapshot] = []
    pending_state = dict(state.files)
    to_archive: list[tuple[Path, Path]] = []
    processed = 0
    failed = 0
    duplicates = 0

    for inbox_file in discover_inbox_files(data_dir):
        source = inbox_file.path
        payload = read_bytes(source)
        digest = sha256_bytes(payload)
        dest = archive_destination(data_dir, inbox_file.person, source.name, digest)
        rel_source = _relative_to_data(data_dir, source)
        rel_dest = _relative_to_data(data_dir, dest)

        if digest in pending_state:
            duplicates += 1
            messages.append(f"duplicate {rel_source} (hash already processed); archiving")
            to_archive.append((source, dest))
            pending_state[digest] = ProcessedFile(
                path=rel_source,
                archived_as=rel_dest,
                processed_at=_utc_now(),
            )
            continue

        try:
            account = infer_account_from_filename(source.name, config)
            text = decode_csv_bytes(payload)
            parsed = parse_csv_text(text, person=inbox_file.person, account=account)
            headers, _rows = read_csv_text(text)
            kind = detect_adapter(headers).account_kind
        except (ParseError, ValueError) as exc:
            failed += 1
            messages.append(f"failed {rel_source}: {exc}")
            continue

        for parsed_txn, txn_id in assign_txn_ids(parsed.transactions):
            new_txns.append(apply_classification(parsed_txn, config, txn_id))
        if parsed.balances:
            new_balances.extend(collapse_balances(parsed.balances, kind))

        pending_state[digest] = ProcessedFile(
            path=rel_source,
            archived_as=rel_dest,
            processed_at=_utc_now(),
        )
        to_archive.append((source, dest))
        processed += 1
        messages.append(f"processed {rel_source}")

    save_transactions(data_dir, merge_transactions(existing_txns, new_txns))
    save_balances(data_dir, merge_balances(existing_balances, new_balances))
    save_state(data_dir, IngestState(version=state.version, files=pending_state))

    for source, dest in to_archive:
        archive_file(source, dest)
        messages.append(f"archived {_relative_to_data(data_dir, dest)}")

    return IngestResult(1 if failed else 0, tuple(messages), processed, failed, duplicates)
