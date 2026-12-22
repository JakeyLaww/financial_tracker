# AGENTS.md

## Project Overview
Open-source, local-first personal finance CSV ingestion and reporting CLI in Python 3.12+.
Read `@ARCHITECTURE.md` before modifying schemas, adapters, or deduplication logic.

## Commands
- Install deps: `uv sync` (reads project's pyproject.toml and uv.lock file, creates .venv, and installs required packages)
- Run tests: `uv run pytest`(executes pytest runner inside venv)
- Lint & format: `uv run ruff check --fix . && uv run ruff format .` (scans code for bugs, violations, bad practices, and reformats)
- Type check: `uv run mypy src tests`(runs mypy static type checker across src/ and tests/ dirs)

## Coding Standards
- Python 3.12+, strict type hints everywhere, `Decimal` for all money (never `float`).
- Pure functions for parsing, classification, dedup, and report math.
- Keep filesystem I/O in `inbox.py` (discover, hash, lock, archive), `ledger.py` (CSV / `state.json`), and `cli.py` (config load, logging). Discord HTTP I/O lives in `notify.py`. `ingest.py` orchestrates a run and does not open files itself.
- Never commit real financial data. All test fixtures in `tests/fixtures/` must use synthetic, anonymized data.
- Every bug fix or new bank adapter requires a unit test in `tests/`.

## Verification
Before finishing any task, run `uv run ruff check .`, `uv run mypy src tests`, and `uv run pytest` and confirm all pass.