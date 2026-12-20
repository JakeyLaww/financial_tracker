"""Shared helpers for ingest and report tests."""

from __future__ import annotations

import shutil
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"
EXAMPLE_CONFIG = Path(__file__).resolve().parents[1] / "config.example.yaml"

FIXTURE_INBOX_NAMES = {
    "abt_checking.csv": "alex_bank_checking_2026_03-01_03-31.csv",
    "capital_one_hysa.csv": "alex_bank_hysa_2026_03-01_03-31.csv",
    "capital_one_cc.csv": "alex_cc_rewards_2026_03-01_03-31.csv",
    "discover_cc.csv": "alex_cc_discover_2026_03-01_03-31.csv",
    "citi_cc.CSV": "alex_cc_warehouse_2026_03-01_03-31.CSV",
}


def prepare_workspace(tmp_path: Path) -> tuple[Path, Path]:
    data_dir = tmp_path / "data"
    inbox = data_dir / "inbox" / "alex"
    inbox.mkdir(parents=True)
    (data_dir / "archive").mkdir(parents=True)
    config_path = tmp_path / "config.yaml"
    shutil.copy(EXAMPLE_CONFIG, config_path)
    for fixture_name, inbox_name in FIXTURE_INBOX_NAMES.items():
        shutil.copy(FIXTURES / fixture_name, inbox / inbox_name)
    return data_dir, config_path
