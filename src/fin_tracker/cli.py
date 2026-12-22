"""CLI entrypoint for ingest, report, reclassify, review, and remind commands."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import cast

from pydantic import ValidationError

from fin_tracker.config import AppConfig, parse_config, resolve_discord_webhook_url
from fin_tracker.config_edit import add_category_pattern, add_transfer_pattern
from fin_tracker.inbox import LockBusyError, discover_archive_files, ingest_lock
from fin_tracker.ingest import run_ingest
from fin_tracker.ledger import load_balances, load_transactions, save_transactions
from fin_tracker.models import AccountKind, Transaction
from fin_tracker.notify import (
    DiscordNotifyError,
    ReminderKind,
    build_reminder_payload,
    send_discord_webhook,
)
from fin_tracker.reclassify import collect_account_kinds, reclassify_transactions
from fin_tracker.reporter import build_report, parse_month, render_report
from fin_tracker.review import (
    HELP,
    QUIT,
    SKIP,
    apply_decision,
    decision_for_answer,
    format_review_help,
    format_review_row,
    known_categories,
    pending_review,
    replace_transaction,
    resolve_review_choice,
)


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
    sub.add_parser("reclassify", help="Rewrite Type and Category from the current config")
    review = sub.add_parser("review", help="Review uncategorized transactions")
    review.add_argument(
        "--list",
        action="store_true",
        help="Print uncategorized rows and exit",
    )
    remind = sub.add_parser("remind", help="Send a Discord reminder")
    remind.add_argument("kind", choices=("cc", "upload"), help="Reminder to send")
    remind.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the webhook payload without sending",
    )
    return parser


def load_config_file(path: Path) -> AppConfig:
    return parse_config(path.read_text(encoding="utf-8"))


def _load_required_config(path: Path) -> AppConfig | int:
    if not path.is_file():
        print(f"config file not found: {path}", file=sys.stderr)
        return 2
    try:
        return load_config_file(path)
    except (OSError, ValueError, ValidationError) as exc:
        print(f"invalid config {path}: {exc}", file=sys.stderr)
        return 2


def _account_kinds(data_dir: Path, config: AppConfig) -> dict[tuple[str, str], AccountKind]:
    archive_files = tuple(
        (item.person, item.path.name) for item in discover_archive_files(data_dir)
    )
    return collect_account_kinds(archive_files, load_balances(data_dir), config)


def _reclassify_ledger(data_dir: Path, config: AppConfig) -> tuple[Transaction, ...]:
    kinds = _account_kinds(data_dir, config)
    updated = reclassify_transactions(load_transactions(data_dir), kinds, config)
    save_transactions(data_dir, updated)
    return updated


def _run_reclassify(data_dir: Path, config_path: Path) -> int:
    loaded = _load_required_config(config_path)
    if isinstance(loaded, int):
        return loaded
    try:
        with ingest_lock(data_dir):
            updated = _reclassify_ledger(data_dir, loaded)
    except LockBusyError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"reclassified {len(updated)} transactions", file=sys.stderr)
    return 0


def _prompt(message: str) -> str:
    sys.stderr.write(message)
    sys.stderr.flush()
    return sys.stdin.readline()


def _run_review(data_dir: Path, config_path: Path, list_only: bool) -> int:
    loaded = _load_required_config(config_path)
    if isinstance(loaded, int):
        return loaded
    try:
        with ingest_lock(data_dir):
            return _run_review_locked(data_dir, config_path, loaded, list_only)
    except LockBusyError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1


def _run_review_locked(
    data_dir: Path,
    config_path: Path,
    config: AppConfig,
    list_only: bool,
) -> int:
    transactions = _reclassify_ledger(data_dir, config)
    pending = pending_review(transactions)
    if not pending:
        print("no uncategorized transactions", file=sys.stderr)
        return 0
    if list_only:
        for index, txn in enumerate(pending, start=1):
            print(format_review_row(index, len(pending), txn))
        return 0
    if not sys.stdin.isatty():
        print("review needs a terminal; use --list to print rows", file=sys.stderr)
        return 2

    kinds = _account_kinds(data_dir, config)
    categories = known_categories(config)
    remaining = list(pending)
    total = len(remaining)
    reviewed = 0
    print(format_review_help(categories), file=sys.stderr)
    print(file=sys.stderr)
    for index, txn in enumerate(remaining, start=1):
        kind = kinds[(txn.person, txn.account)]
        print(format_review_row(index, total, txn), file=sys.stderr)
        decision = None
        while decision is None:
            answer = _prompt("  Choice: ")
            try:
                choice = resolve_review_choice(answer, categories)
            except ValueError as exc:
                print(f"  {exc}", file=sys.stderr)
                continue
            if choice == QUIT:
                leftover = len(pending_review(transactions))
                print(f"reviewed {reviewed}; {leftover} still uncategorized", file=sys.stderr)
                return 0
            if choice == HELP:
                print(format_review_help(categories), file=sys.stderr)
                continue
            if choice == SKIP:
                break
            try:
                preview = decision_for_answer(txn, kind, answer, txn.description, categories)
            except ValueError as exc:
                print(f"  {exc}", file=sys.stderr)
                continue
            if preview is None:
                break
            pattern = txn.description.strip()
            save = False
            if pattern:
                save_answer = _prompt("  Remember this merchant for next time? [Y/n]: ")
                save = save_answer.strip().casefold() not in {"n", "no"}
            decision = decision_for_answer(txn, kind, answer, pattern if save else None, categories)
        if decision is None:
            continue
        transactions = replace_transaction(transactions, apply_decision(txn, decision))
        save_transactions(data_dir, transactions)
        if decision.save_pattern is not None:
            text = config_path.read_text(encoding="utf-8")
            if decision.transfer_kind is None:
                text = add_category_pattern(text, decision.category, decision.save_pattern)
            else:
                text = add_transfer_pattern(text, decision.transfer_kind, decision.save_pattern)
            config_path.write_text(text, encoding="utf-8")
            categories = known_categories(parse_config(text))
        print(f"  saved {decision.category}", file=sys.stderr)
        reviewed += 1
    leftover = len(pending_review(transactions))
    print(f"reviewed {reviewed}; {leftover} still uncategorized", file=sys.stderr)
    return 0


def _run_remind(config_path: Path, kind: str, dry_run: bool) -> int:
    loaded = _load_required_config(config_path)
    if isinstance(loaded, int):
        return loaded
    webhook = resolve_discord_webhook_url(loaded)
    if webhook is None:
        print("discord webhook URL is not configured", file=sys.stderr)
        return 2
    payload = build_reminder_payload(
        cast(ReminderKind, kind),
        loaded.notifications.mention_everyone,
    )
    if dry_run:
        json.dump(payload, sys.stdout, indent=2)
        sys.stdout.write("\n")
        return 0
    try:
        send_discord_webhook(webhook, payload)
    except DiscordNotifyError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"sent {kind} reminder", file=sys.stderr)
    return 0


def _run_report(data_dir: Path, month_value: str | None, person: str | None) -> int:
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
        person=person,
    )
    sys.stdout.write(render_report(report))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 2

    data_dir = Path(args.data_dir)
    config_path = Path(args.config)

    if args.command == "ingest":
        loaded = _load_required_config(config_path)
        if isinstance(loaded, int):
            return loaded
        result = run_ingest(data_dir, loaded)
        for message in result.messages:
            print(message, file=sys.stderr)
        return result.exit_code

    if args.command == "reclassify":
        return _run_reclassify(data_dir, config_path)

    if args.command == "review":
        return _run_review(data_dir, config_path, args.list)

    if args.command == "report":
        return _run_report(data_dir, args.month, args.person)

    if args.command == "remind":
        return _run_remind(config_path, args.kind, args.dry_run)

    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
