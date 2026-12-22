"""Tests for reclassify and review commands."""

from __future__ import annotations

from pathlib import Path

import pytest

from fin_tracker.cli import main
from fin_tracker.config_edit import add_category_pattern
from fin_tracker.ledger import load_transactions
from fin_tracker.review import pending_review
from tests.helpers import prepare_workspace


def _ingest(tmp_path: Path) -> tuple[Path, Path]:
    data_dir, config_path = prepare_workspace(tmp_path)
    assert main(["--config", str(config_path), "--data-dir", str(data_dir), "ingest"]) == 0
    return data_dir, config_path


def test_reclassify_picks_up_new_category_rule(tmp_path: Path) -> None:
    data_dir, config_path = _ingest(tmp_path)
    before = load_transactions(data_dir)
    mystery = [txn for txn in before if txn.description == "CITY OF EXAMPLE"]
    assert mystery
    assert all(txn.category == "UNCATEGORIZED" for txn in mystery)

    text = config_path.read_text(encoding="utf-8")
    config_path.write_text(
        add_category_pattern(text, "civic", "CITY OF EXAMPLE"),
        encoding="utf-8",
    )
    assert main(["--config", str(config_path), "--data-dir", str(data_dir), "reclassify"]) == 0
    after = load_transactions(data_dir)
    updated = [txn for txn in after if txn.description == "CITY OF EXAMPLE"]
    assert updated
    assert all(txn.category == "civic" for txn in updated)
    assert [txn.txn_id for txn in updated] == [txn.txn_id for txn in mystery]


def test_review_list_prints_uncategorized(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data_dir, config_path = _ingest(tmp_path)
    code = main(["--config", str(config_path), "--data-dir", str(data_dir), "review", "--list"])
    captured = capsys.readouterr()
    assert code == 0
    pending = pending_review(load_transactions(data_dir))
    assert pending
    assert pending[0].description in captured.out


def test_review_assigns_category_and_saves_rule(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    data_dir, config_path = _ingest(tmp_path)
    pending = pending_review(load_transactions(data_dir))
    target = next(txn for txn in pending if txn.description)
    answers: list[str] = []
    for txn in pending:
        if txn.txn_id == target.txn_id:
            answers.extend(["shopping", "y", "q"])
            break
        answers.append("s")
    replies = iter(answers)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("sys.stdin.readline", lambda: next(replies) + "\n")

    code = main(["--config", str(config_path), "--data-dir", str(data_dir), "review"])
    captured = capsys.readouterr()
    assert code == 0
    updated = next(txn for txn in load_transactions(data_dir) if txn.txn_id == target.txn_id)
    assert updated.category == "shopping"
    assert target.description in config_path.read_text(encoding="utf-8")
    assert "saved shopping" in captured.err


def test_review_help_lists_categories(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    data_dir, config_path = _ingest(tmp_path)
    replies = iter(["?", "q"])
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("sys.stdin.readline", lambda: next(replies) + "\n")
    code = main(["--config", str(config_path), "--data-dir", str(data_dir), "review"])
    captured = capsys.readouterr()
    assert code == 0
    assert "dining" in captured.err
    assert "Choice:" in captured.err
    assert "s   skip" in captured.err
    assert "q   quit" in captured.err


def test_review_without_tty_requires_list(tmp_path: Path) -> None:
    data_dir, config_path = _ingest(tmp_path)
    code = main(["--config", str(config_path), "--data-dir", str(data_dir), "review"])
    assert code == 2
