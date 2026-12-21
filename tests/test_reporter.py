"""Tests for monthly / YTD report math against ingested fixtures."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from fin_tracker.cli import main
from fin_tracker.ledger import load_transactions
from fin_tracker.reporter import build_report, parse_month, render_report
from tests.helpers import prepare_workspace


def _ingest(tmp_path: Path) -> Path:
    data_dir, config_path = prepare_workspace(tmp_path)
    assert main(["--config", str(config_path), "--data-dir", str(data_dir), "ingest"]) == 0
    return data_dir


def test_parse_month_rejects_bad_values() -> None:
    with pytest.raises(ValueError, match="YYYY-MM"):
        parse_month("2026/03")


def test_march_and_ytd_totals(tmp_path: Path) -> None:
    data_dir = _ingest(tmp_path)
    report = build_report(load_transactions(data_dir), year=2026, month=3, person="alex")

    assert report.month.total_income == Decimal("2038.73")
    assert report.month.total_expenses == Decimal("-105.42")
    assert report.month.net_savings == Decimal("1933.31")
    assert report.month.brokerage_net == Decimal("500.00")
    assert report.month.uncategorized_count == 3
    assert report.month.uncategorized_total == Decimal("-0.75")
    assert dict(report.month.spending_by_category) == {
        "UNCATEGORIZED": Decimal("-0.75"),
        "dining": Decimal("-6.12"),
        "gas": Decimal("-41.80"),
        "groceries": Decimal("-40.25"),
        "transit": Decimal("-16.50"),
    }

    assert report.ytd.total_income == Decimal("2048.73")
    assert report.ytd.total_expenses == Decimal("-105.42")
    assert report.ytd.net_savings == Decimal("1943.31")
    assert report.ytd.brokerage_net == Decimal("500.00")


def test_person_filter_excludes_other_people(tmp_path: Path) -> None:
    data_dir = _ingest(tmp_path)
    report = build_report(load_transactions(data_dir), year=2026, month=3, person="other")
    assert report.month.total_income == Decimal("0.00")
    assert report.month.total_expenses == Decimal("0.00")
    assert report.month.brokerage_net == Decimal("0.00")


def test_cli_report_prints_month_and_ytd(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data_dir = _ingest(tmp_path)
    code = main(["--data-dir", str(data_dir), "report", "--month", "2026-03"])
    captured = capsys.readouterr()
    assert code == 0
    assert "Total Income:" in captured.out
    assert "2038.73" in captured.out
    assert "Net Transferred to Brokerage:" in captured.out
    assert "2026 YTD" in captured.out
    rendered = render_report(build_report(load_transactions(data_dir), year=2026, month=3))
    assert "Uncategorized: 3 transactions totaling -0.75" in rendered


def test_cli_report_rejects_bad_month(tmp_path: Path) -> None:
    code = main(["--data-dir", str(tmp_path), "report", "--month", "March"])
    assert code == 2
