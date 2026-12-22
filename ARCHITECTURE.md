# Architecture

`fin-tracker` is a local-first CLI that ingests bank and credit-card CSV exports, writes a normalized ledger, and prints monthly and year-to-date reports. This document is the contract for schemas, sign conventions, deduplication, classification, and crash-safe writes. Read it before changing adapters, the ledger, or report math.

## Goals and constraints

- Deterministic, idempotent ingest. Re-running on the same files is a no-op.
- `Decimal` for every money value. Never `float`.
- Pure parsing, classification, dedup, report math, and reminder payload building. Filesystem I/O lives in `inbox.py`, `ledger.py`, and `cli.py`. Discord HTTP I/O lives in `notify.py`.
- Runtime dependencies stay small: stdlib plus `pydantic` (config validation) and `pyyaml`.
- Real statements, account numbers, member names, and `config.yaml` never enter git.

## Layout

```
data/inbox/<person>/*.csv     # drop exports here (`.csv` / `.CSV`)
data/archive/<person>/        # successfully processed files
data/transactions.csv         # global ledger
data/balances.csv             # checking / HYSA snapshots
data/state.json               # SHA-256 of every processed file
data/.lock                    # exclusive ingest lock
config.yaml                   # local rules (gitignored)
config.example.yaml           # committed template with generic patterns
```

`Person` is the inbox subdirectory name (`data/inbox/john/file.csv` → `john`). `Account` is inferred from the filename, with an optional override in `config.yaml`.

Filename convention: `<person>_<acct_type>_<account>_<date_range>.csv`

Example: `john_cc_rewards_2026_01-01_12-20.CSV` → account `rewards`.

Config may map a filename pattern or exact stem to a canonical account name and `AccountKind` (`checking`, `hysa`, or `credit_card`).

## Module map

| Module | Role | I/O |
|---|---|---|
| `cli.py` | `argparse` entrypoint, logging, exit codes | CLI / stderr |
| `ingest.py` | Coordinates one ingest run | none directly |
| `inbox.py` | Discover, hash, lock, archive input files | yes |
| `ledger.py` | Atomic CSV / JSON reads and writes | yes |
| `adapters/` | Header detection and row parsing | none |
| `categorizer.py` | Assign `Type` and `Category` | none |
| `dedup.py` | Occurrence index, `Txn_ID`, merge | none |
| `reporter.py` | Build and render Month + YTD reports | none |
| `notify.py` | Discord reminder payloads and webhook POST | HTTP |
| `models.py` | Frozen domain types | none |
| `config.py` | Pydantic schema, `parse_config(text)` | none |

`cli.py` loads config from disk and passes text or objects into the pure layer. Tests call the pure functions with in-memory strings and fixtures.

## Data flow

```
inbox CSV
  → hash; skip+archive if hash already in state.json
  → detect adapter from normalized headers
  → parse rows into ParsedTxn + BalanceSnapshot
  → classify Type / Category
  → assign occurrence index and Txn_ID
  → merge with existing ledger (Txn_ID is the key)
  → atomic write: transactions.csv, balances.csv, state.json
  → archive source file
```

Each file is parsed independently. One bad file does not block the rest of the run. Failed files stay in the inbox; ingest logs the error to stderr and exits `1`.

## Sign convention

Money **in** is positive. Money **out** is negative.

Every amount is a `Decimal` quantized to two decimal places (`ROUND_HALF_EVEN` is unnecessary for bank exports that already have at most two decimals; values are stored with `quantize(Decimal("0.01"))`).

Credit-card adapters always compute:

- Debit (purchase / outflow): `-abs(Debit)`
- Credit (payment, refund, cashback): `+abs(Credit)`

That rule covers Citi, whose `Credit` column is already negative (`-62.82` becomes `+62.82`).

## Output schemas

### `data/transactions.csv`

Exact columns, in this order:

`Date,Person,Account,Description,Amount,Type,Category,Txn_ID`

| Column | Rule |
|---|---|
| `Date` | ISO `YYYY-MM-DD`. Credit cards use **Transaction Date**, not Posted Date. |
| `Person` | Inbox parent directory. |
| `Account` | Filename inference or config override. |
| `Description` | Original text, stripped. Blank / missing → `""`. Never raise. |
| `Amount` | Signed decimal with two places, e.g. `-20.90`, `2172.69`. |
| `Type` | `Income` \| `Expense` \| `Transfer` |
| `Category` | Config match, else `UNCATEGORIZED`. Transfers use `transfer` or `investment`. Cashback uses `cashback`. |
| `Txn_ID` | First 16 hex chars of a SHA-256 digest (see below). |

Rows are written sorted by `(Date, Person, Account, Txn_ID)` so two identical runs produce byte-identical files.

### `data/balances.csv`

Columns: `Date,Person,Account,Balance`

One end-of-day row per `(Date, Person, Account)`. Credit-card adapters emit no balances.

### `data/state.json`

```json
{
  "version": 1,
  "files": {
    "<sha256 hex of file bytes>": {
      "path": "inbox/john/example.csv",
      "archived_as": "archive/john/example.csv",
      "processed_at": "2026-12-20T21:00:00Z"
    }
  }
}
```

The key is the content hash, not the filename. Renaming a file does not cause a re-import. Replacing a file with different bytes is a new ingest.

## Adapter contract

Every adapter implements the `BankAdapter` protocol in `adapters/base.py`:

- `name`: stable adapter id (`abt_checking`, `capital_one_hysa`, `capital_one_cc`, `citi_cc`)
- `matches(headers) -> bool`: compare **normalized** headers
- `parse(rows, *, person, account) -> ParseResult`

`ParseResult` holds `transactions: tuple[ParsedTxn, ...]` and `balances: tuple[BalanceSnapshot, ...]`.

Header normalization: strip a UTF-8 BOM if present, strip each cell, lowercase. Detection is exact equality of the normalized header tuple. Unknown headers are a hard error for that file.

Shared parse helpers (pure):

- `parse_decimal(text) -> Decimal` — reject empty / non-numeric with a row error
- `parse_date(text, fmt) -> date`
- `normalize_description(value) -> str` — `None` or whitespace → `""`

Adapters do **not** compute `Txn_ID` or the occurrence index. That happens once in `dedup.py` after parse, so the four adapters cannot drift.

Adapters must not copy these source columns into any output: Citi `Member Name`, HYSA `Account Number`, Capital One / Discover `Card No.`, or account numbers embedded in HYSA descriptions.

Blank CSV lines (common at the end of Capital One / Discover exports) are skipped.

### `abt_checking`

Headers: `Date,Ref/Check,Description,Amount,Balance,Memo,Category`

- Date format `MM/DD/YYYY`
- `Amount` is already signed
- Rows whose description is `Daily Ledger Bal` (empty `Amount`, populated `Balance`) are **not** transactions. They become balance snapshots.
- Other rows with a `Balance` may also contribute a snapshot; the ledger keeps one end-of-day value per account (see Balance policy).

### `capital_one_hysa`

Headers: `Account Number,Transaction Description,Transaction Date,Transaction Type,Transaction Amount,Balance`

- Date format `MM/DD/YY` (two-digit year, windowed as 2000–2099)
- `Transaction Amount` is unsigned
- `Transaction Type` `Credit` → `+abs(amount)`; `Debit` → `-abs(amount)`
- Every data row with a `Balance` is a candidate snapshot

### `capital_one_cc`

Also covers Discover exports that use the same schema.

Headers: `Transaction Date,Posted Date,Card No.,Description,Category,Debit,Credit`

- Date format `YYYY-MM-DD` from `Transaction Date`
- `Debit` and `Credit` are unsigned; apply `-abs` / `+abs`
- A row has either Debit or Credit populated, not both
- Source `Category` is ignored; classification uses `config.yaml`

### `citi_cc`

Headers: `Status,Date,Description,Debit,Credit,Member Name`

- Date format `MM/DD/YYYY`
- Ingest only rows where `Status.strip().lower() == "cleared"`. Skip `Pending` and any other status.
- `Debit` is positive; `Credit` is negative. Still apply `-abs` / `+abs`.

## Balance policy

- **Checking (`abt_checking`)**: use the `Daily Ledger Bal` row for that date. If several exist, keep the last one in file order.
- **HYSA (`capital_one_hysa`)**: these exports are newest-first. For each date, keep the **first** row in file order; that is the latest balance of the day.
- Snapshots merge by `(Date, Person, Account)`. A later ingest of an overlapping export replaces the stored balance for that key.
- Output is sorted by `(Date, Person, Account)`.

## Deduplication and `Txn_ID`

Legitimate same-day duplicates (two identical transit fares) must both be kept. Re-importing the same file, or ingesting an overlapping date-range export, must not duplicate rows.

Occurrence index is assigned **per ingest file**, after parse, in file order:

1. Build key `(date, NORM_DESC, amount)` where `NORM_DESC` is the description uppercased with internal whitespace collapsed.
2. The first time that key appears in the file, occurrence = `0`; the second time, `1`; and so on.

```
Txn_ID = sha256(
    f"{person}|{account}|{date.isoformat()}|{NORM_DESC}|{amount:.2f}|{occurrence}"
).hexdigest()[:16]
```

`Txn_ID` does **not** include the source filename. Overlapping exports (Jan–Dec 20, then Jan–Dec 31) produce the same ids for the overlapping rows.

Merge rule: load existing `transactions.csv` into a dict keyed by `Txn_ID`. Insert new ids only. Existing rows are left unchanged (classification is not rewritten on re-ingest). After merge, rewrite the full sorted file atomically.

If two different real-world transactions ever hashed to the same id, the second would be dropped. The occurrence index plus person/account/date/description/amount makes that collision vanishingly unlikely for personal-scale data.

## Classification

All pattern matches are case-insensitive substring checks against the normalized description. Config lists are evaluated in order. First match wins.

1. `transfers.investment` → `Type=Transfer`, `Category=investment`
2. `transfers.internal` → `Type=Transfer`, `Category=transfer`
   One list covers credit-card bill payments **and** checking/HYSA internal transfers.
   Person-to-person bank movements such as `I/B TRANSFER` are not internal transfers.
   They stay in cash flow: checking/HYSA inflows are Income and outflows are Expense.
3. `cashback` patterns, and only when `Amount > 0` → `Type=Income`, `Category=cashback`
4. Ordered `categories` rules set `Category`. If nothing matches, `Category=UNCATEGORIZED`.
   `Type` then comes from the account kind:
   - **Credit card**: always `Expense`. A merchant refund is a **positive** Expense that offsets spending. Bill payments and cashback never reach this step; they matched earlier.
   - **Checking / HYSA**: `Income` if `Amount > 0`, `Expense` if `Amount < 0`. Zero-amount rows are rejected at parse time.

Credit-card credits therefore split as:

| Kind | Examples (generic) | Result |
|---|---|---|
| Bill payment | `MOBILE PYMT`, `ONLINE PAYMENT, THANK YOU` | Transfer / transfer |
| Cashback | `CASH BACK`, `CASHBACK BONUS REDEMPTION` | Income / cashback |
| Merchant refund | any other CC credit | Expense / matched category, positive amount |

Put more specific category patterns first. `COSTCO GAS` must appear before `COSTCO` so gas does not land in groceries.

`config.example.yaml` uses generic patterns only. Real employer names and account identifiers belong in gitignored `config.yaml`.

## Brokerage tracking

A transfer whose description matches `transfers.investment` is stored as `Type=Transfer`, `Category=investment`.

Report line **Net Transferred to Brokerage** =

```
-sum(Amount)  where Type=Transfer and Category=investment
```

A checking outflow of `-500.00` therefore contributes `+500.00` transferred to brokerage. An inflow from brokerage (`+500.00`) reduces the net. The list is extensible in config; v1 ships with the brokerage money-link pattern in the example file.

Internal transfers (`Category=transfer`) are excluded from Income, Expenses, Net Savings, and the brokerage line.

Person-to-person transfers are household cash flow. An incoming `I/B TRANSFER FM` is Income; an outgoing `I/B TRANSFER TO` is Expense. Category comes from config, or `UNCATEGORIZED` until `review` assigns one.

## Reports

`fin-tracker report [--month YYYY-MM] [--person NAME]`

- `--month` defaults to the current calendar month.
- The Month window is that calendar month.
- YTD runs from January 1 of that year through the last day of the target month.
- `--person` filters both windows.

For each window, print:

- **Total Income**: sum of `Amount` where `Type=Income`
- **Total Expenses**: sum of `Amount` where `Type=Expense` (refunds are positive, so they reduce the magnitude of a negative expense total; the printed figure is the signed sum)
- **Net Savings**: `Total Income + Total Expenses`
- **Net Transferred to Brokerage**: as above
- **Spending breakdown by Category**: Expense rows only, net of refunds, grouped by `Category`
- **Uncategorized**: count and signed total of rows with `Category=UNCATEGORIZED`

`build_report(...)` returns a `Report` dataclass. `render_report(report) -> str` formats text. Tests assert on the dataclass.

## Ingest write order and crash safety

1. Acquire an exclusive lock (`fcntl.flock` on `data/.lock`). A second ingest exits non-zero rather than interleaving writes.
2. Discover `data/inbox/<person>/*` whose suffix is `.csv` case-insensitively. Ignore other files.
3. For each file, compute SHA-256 of the raw bytes.
   - Hash already in `state.json`: log duplicate, archive, continue.
   - Unknown headers or parse error: log, leave the file in the inbox, mark the run failed, continue with other files.
4. After parsing every eligible file, merge transactions and balances in memory.
5. Write, each via temp file in the same directory then `os.replace`:
   1. `transactions.csv`
   2. `balances.csv`
   3. `state.json`
6. Archive each successfully processed source file to `data/archive/<person>/`. If that name exists, append `_<hash8>` before the suffix.
7. Release the lock.

A crash between steps 5 and 6 is safe: the next run sees the file hash in `state.json` (if step 5.3 finished) or re-parses and Txn_ID-dedups (if it did not). A crash during `os.replace` leaves the previous complete file in place.

`report` does not take the ingest lock; it reads the last fully replaced CSVs.

`reclassify` and `review` take the ingest lock, recompute Type/Category from the current config, and rewrite `transactions.csv`. `review` then walks remaining `UNCATEGORIZED` rows. A saved review answer appends a pattern to `config.yaml`.

`remind cc` and `remind upload` do not take the ingest lock and do not read `data/`. They build a Discord webhook payload and POST it unless `--dry-run` is set. The webhook URL comes from `FIN_TRACKER_DISCORD_WEBHOOK` when that variable is set, otherwise from `notifications.discord_webhook_url`.

## CLI

```
fin-tracker ingest [--config PATH] [--data-dir PATH]
fin-tracker report [--month YYYY-MM] [--person NAME] [--config PATH] [--data-dir PATH]
fin-tracker reclassify [--config PATH] [--data-dir PATH]
fin-tracker review [--list] [--config PATH] [--data-dir PATH]
fin-tracker remind {cc,upload} [--dry-run] [--config PATH]
```

Defaults: `./config.yaml` and `./data`. A systemd timer or cron job can point both flags at server paths.

Exit codes: `0` success; `1` one or more files failed, the lock was busy, or a Discord webhook POST failed; `2` usage / config error, including a missing webhook URL.

## Testing contract

- Fixtures in `tests/fixtures/` are synthetic and anonymized.
- Cover all four formats, including an uppercase `.CSV` fixture, a brokerage transfer, a pending Citi row, a blank description, same-day duplicate charges, `Daily Ledger Bal` rows, a trailing blank line, and CRLF line endings.
- Idempotency: ingest twice into a temp data dir; `transactions.csv` and `balances.csv` are byte-identical; the second run writes nothing new.
- No real personal data in tests, docs examples that quote rows, or `config.example.yaml`.
