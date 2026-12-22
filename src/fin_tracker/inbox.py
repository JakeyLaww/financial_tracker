"""Inbox discovery, hashing, locking, and archiving."""

from __future__ import annotations

import fcntl
import hashlib
import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path


class LockBusyError(RuntimeError):
    """Raised when another ingest already holds the data-dir lock."""


@dataclass(frozen=True, slots=True)
class InboxFile:
    person: str
    path: Path


def inbox_dir(data_dir: Path) -> Path:
    return data_dir / "inbox"


def archive_dir(data_dir: Path) -> Path:
    return data_dir / "archive"


def lock_path(data_dir: Path) -> Path:
    return data_dir / ".lock"


def _discover_person_csvs(root: Path) -> tuple[InboxFile, ...]:
    if not root.is_dir():
        return ()
    found: list[InboxFile] = []
    for person_dir in sorted(path for path in root.iterdir() if path.is_dir()):
        for path in sorted(person_dir.iterdir()):
            if path.is_file() and path.suffix.lower() == ".csv":
                found.append(InboxFile(person=person_dir.name, path=path))
    return tuple(found)


def discover_inbox_files(data_dir: Path) -> tuple[InboxFile, ...]:
    return _discover_person_csvs(inbox_dir(data_dir))


def discover_archive_files(data_dir: Path) -> tuple[InboxFile, ...]:
    return _discover_person_csvs(archive_dir(data_dir))


def read_bytes(path: Path) -> bytes:
    return path.read_bytes()


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def decode_csv_bytes(payload: bytes) -> str:
    return payload.decode("utf-8-sig")


def archive_destination(data_dir: Path, person: str, filename: str, digest: str) -> Path:
    dest_dir = archive_dir(data_dir) / person
    dest = dest_dir / filename
    if dest.exists():
        stem = Path(filename).stem
        suffix = Path(filename).suffix
        dest = dest_dir / f"{stem}_{digest[:8]}{suffix}"
    return dest


def archive_file(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    os.replace(source, destination)


@contextmanager
def ingest_lock(data_dir: Path) -> Iterator[None]:
    data_dir.mkdir(parents=True, exist_ok=True)
    fd = os.open(lock_path(data_dir), os.O_CREAT | os.O_RDWR, 0o644)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise LockBusyError(f"ingest lock is busy: {lock_path(data_dir)}") from exc
        yield
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
