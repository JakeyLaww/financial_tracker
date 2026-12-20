"""CLI entrypoint. Full ingest/report commands land in later milestones."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence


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


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 2
    print(f"{args.command} is not implemented yet", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
