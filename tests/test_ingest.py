"""End-to-end ingest tests, including idempotency and failed files."""

from __future__ import annotations

import shutil
from pathlib import Path

from fin_tracker.cli import main
from fin_tracker.ledger import load_balances, load_transactions
from tests.helpers import FIXTURES, prepare_workspace


def test_ingest_twice_is_idempotent(tmp_path: Path) -> None:
    data_dir, config_path = prepare_workspace(tmp_path)
    args = ["--config", str(config_path), "--data-dir", str(data_dir), "ingest"]
    assert main(args) == 0
    first_txns = (data_dir / "transactions.csv").read_bytes()
    first_bals = (data_dir / "balances.csv").read_bytes()
    assert main(args) == 0
    assert (data_dir / "transactions.csv").read_bytes() == first_txns
    assert (data_dir / "balances.csv").read_bytes() == first_bals
    inbox = data_dir / "inbox" / "alex"
    assert list(inbox.iterdir()) == []
    archive = data_dir / "archive" / "alex"
    assert len(list(archive.iterdir())) == 5


def test_redropped_identical_file_does_not_duplicate_rows(tmp_path: Path) -> None:
    data_dir, config_path = prepare_workspace(tmp_path)
    args = ["--config", str(config_path), "--data-dir", str(data_dir), "ingest"]
    assert main(args) == 0
    before = load_transactions(data_dir)
    shutil.copy(
        FIXTURES / "abt_checking.csv",
        data_dir / "inbox" / "alex" / "alex_bank_checking_2026_03-01_03-31.csv",
    )
    assert main(args) == 0
    after = load_transactions(data_dir)
    assert after == before
    assert list((data_dir / "inbox" / "alex").iterdir()) == []


def test_same_day_duplicates_are_both_kept(tmp_path: Path) -> None:
    data_dir, config_path = prepare_workspace(tmp_path)
    assert main(["--config", str(config_path), "--data-dir", str(data_dir), "ingest"]) == 0
    txns = load_transactions(data_dir)
    rewards = [
        txn for txn in txns if txn.account == "rewards" and txn.description == "CITY TRANSIT"
    ]
    warehouse = [
        txn for txn in txns if txn.account == "warehouse" and txn.description == "CITY TRANSIT"
    ]
    checking = [
        txn for txn in txns if txn.account == "checking" and txn.description == "CITY TRANSIT"
    ]
    assert len(rewards) == 2
    assert len(warehouse) == 2
    assert len(checking) == 2
    assert rewards[0].txn_id != rewards[1].txn_id


def test_bad_file_stays_in_inbox_and_exits_1(tmp_path: Path) -> None:
    data_dir, config_path = prepare_workspace(tmp_path)
    bad = data_dir / "inbox" / "alex" / "alex_cc_bad_2026_03-01_03-31.csv"
    bad.write_text("not,a,known,header\n1,2,3,4\n", encoding="utf-8")
    code = main(["--config", str(config_path), "--data-dir", str(data_dir), "ingest"])
    assert code == 1
    assert bad.is_file()
    # Good files still ingest.
    assert load_transactions(data_dir)
    assert not (data_dir / "archive" / "alex" / bad.name).exists()


def test_uppercase_citi_csv_is_discovered(tmp_path: Path) -> None:
    data_dir, config_path = prepare_workspace(tmp_path)
    assert main(["--config", str(config_path), "--data-dir", str(data_dir), "ingest"]) == 0
    accounts = {txn.account for txn in load_transactions(data_dir)}
    assert "warehouse" in accounts
    balances = load_balances(data_dir)
    checking_march_1 = [
        snap
        for snap in balances
        if snap.account == "checking" and snap.date.isoformat() == "2026-03-01"
    ]
    assert checking_march_1[0].balance.to_eng_string() == "1700.00"


def test_missing_config_exits_2(tmp_path: Path) -> None:
    code = main(["--config", str(tmp_path / "missing.yaml"), "--data-dir", str(tmp_path), "ingest"])
    assert code == 2
