# Financial-tracker

Local-first CLI that ingests bank and credit-card CSV exports, writes a normalized ledger, and prints monthly and year-to-date reports.

## Setup

```bash
uv sync
cp config.example.yaml config.yaml
```

Edit `config.yaml` with your category, transfer, and cashback patterns. `config.yaml` and everything under `data/` are gitignored.

## Data layout

Drop exports into `data/inbox/<person>/`. Filenames should follow:

```text
<person>_<acct_type>_<account>_<year>_<start>_<end>.csv
```

Example: `john_cc_rewards_2026_01-01_12-20.CSV`


Supported v1 formats, detected by header row:

- ABT checking
- Capital One HYSA
- Capital One / Discover credit card
- Citi credit card

## Commands

```bash
uv run fin-tracker ingest
uv run fin-tracker report --month 2026-03
uv run fin-tracker report --month 2026-03 --person john
uv run fin-tracker reclassify
uv run fin-tracker review
uv run fin-tracker review --list
```

`--config` and `--data-dir` default to `./config.yaml` and `./data`.

`ingest` is idempotent: file SHA-256 hashes live in `data/state.json`, and transaction identity is a deterministic `Txn_ID`. Re-running on the same files is a no-op. Processed files move to `data/archive/<person>/`.

`report` prints, for the target month and for YTD through that month:

- Total Income
- Total Expenses
- Net Savings (`Income + Expenses`)
- Net Transferred to Brokerage
- Spending by category

Money in is positive. Money out is negative. Credit-card bill payments and transfers between your own accounts are `Type=Transfer` and are excluded from income, expenses, and savings. Person-to-person movements such as `I/B TRANSFER` stay in cash flow.

If you change `config.yaml`, reclassify the existing ledger. A normal ingest does not rewrite Type or Category on rows that are already stored:

```bash
uv run fin-tracker reclassify
```

`review` reclassifies first, then walks remaining `UNCATEGORIZED` rows. It lists the categories from `config.yaml` once at the start. Type a category name or number at `Choice:`, or use `t` transfer, `i` investment, `s` skip, `q` quit, and `?` help. After a category, `Remember this merchant for next time?` saves that merchant text to `config.yaml`.

## Server deployment

Example systemd units for an periodic ingest:

```ini
# /etc/systemd/system/fin-tracker.service
[Unit]
Description=fin-tracker ingest

[Service]
Type=oneshot
WorkingDirectory=/opt/fin-tracker
ExecStart=/opt/fin-tracker/.venv/bin/fin-tracker ingest --config /opt/fin-tracker/config.yaml --data-dir /opt/fin-tracker/data
```

```ini
# /etc/systemd/system/fin-tracker.timer
[Unit]
Description=Run fin-tracker ingest hourly

[Timer]
OnCalendar=hourly
Persistent=true

[Install]
WantedBy=timers.target
```

```bash
sudo systemctl enable --now fin-tracker.timer
```

A non-zero ingest exit status means a file failed to parse or the data-dir lock was busy. Failed files stay in the inbox.

## Testing & Verification

```bash
uv run pytest
uv run ruff check .
uv run mypy src tests
```

Tests use synthetic fixtures in `tests/fixtures/`. Do not put real statements, `config.yaml`, or files from `data/` into git.

See [ARCHITECTURE.md](ARCHITECTURE.md) before changing schemas, adapters, classification, or deduplication.
