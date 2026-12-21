"""CLI entrypoint for ingest and report commands."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from pydantic import ValidationError

from fin_tracker.config import AppConfig, parse_config
from fin_tracker.ingest import run_ingest
from fin_tracker.ledger import load_transactions
from fin_tracker.reporter import build_report, parse_month, render_report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fin-tracker",
        description="Ingest bank CSVs and print monthly / YTD finance reports.",
    )
    parser.add_argument(
        "--config",
        default="config.yaml",
        help="Path to config YAML (default: ./config.yaml)",
    )
    parser.add_argument(
        "--data-dir",
        default="data",
        help="Path to the data directory (default: ./data)",
    )
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("ingest", help="Ingest CSVs from the inbox")
    report = sub.add_parser("report", help="Print Monthly and YTD summary")
    report.add_argument("--month", help="Target month as YYYY-MM")
    report.add_argument("--person", help="Filter to a single person")
    return parser


def load_config_file(path: Path) -> AppConfig:
    return parse_config(path.read_text(encoding="utf-8"))


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 2

    data_dir = Path(args.data_dir)

    if args.command == "ingest":
        config_path = Path(args.config)
        if not config_path.is_file():
            print(f"config file not found: {config_path}", file=sys.stderr)
            return 2
        try:
            config = load_config_file(config_path)
        except (OSError, ValueError, ValidationError) as exc:
            print(f"invalid config {config_path}: {exc}", file=sys.stderr)
            return 2
        result = run_ingest(data_dir, config)
        for message in result.messages:
            print(message, file=sys.stderr)
        return result.exit_code

    month_value = args.month
    if month_value is None:
        today = date.today()
        year, month = today.year, today.month
    else:
        try:
            year, month = parse_month(month_value)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2

    report = build_report(
        load_transactions(data_dir),
        year=year,
        month=month,
        person=args.person,
    )
    sys.stdout.write(render_report(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
