"""Tests for domain models and config parsing."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from fin_tracker.config import (
    infer_account_from_filename,
    infer_account_kind_from_filename,
    parse_config,
    resolve_discord_webhook_url,
)
from fin_tracker.models import (
    AccountKind,
    BalanceSnapshot,
    ParsedTxn,
    Transaction,
    TxnType,
)

EXAMPLE_CONFIG = Path(__file__).resolve().parents[1] / "config.example.yaml"


def test_parsed_txn_is_frozen() -> None:
    txn = ParsedTxn(
        date=date(2026, 3, 1),
        person="alex",
        account="checking",
        description="PAYROLL ACME",
        amount=Decimal("10.00"),
        account_kind=AccountKind.CHECKING,
    )
    with pytest.raises(AttributeError):
        txn.amount = Decimal("1.00")  # type: ignore[misc]


def test_transaction_and_balance_fields() -> None:
    txn = Transaction(
        date=date(2026, 3, 1),
        person="alex",
        account="checking",
        description="",
        amount=Decimal("-1.00"),
        type=TxnType.EXPENSE,
        category="UNCATEGORIZED",
        txn_id="abcd1234abcd1234",
    )
    snap = BalanceSnapshot(
        date=date(2026, 3, 1),
        person="alex",
        account="checking",
        balance=Decimal("100.00"),
    )
    assert txn.type is TxnType.EXPENSE
    assert snap.balance == Decimal("100.00")


def test_example_config_parses() -> None:
    config = parse_config(EXAMPLE_CONFIG.read_text(encoding="utf-8"))
    assert "SCHWAB BROKERAGE MONEYLINK" in config.transfers.investment
    assert config.categories[0].category == "gas"
    assert config.categories[0].patterns[0] == "COSTCO GAS"
    assert config.categories[1].category == "groceries"
    assert config.notifications.discord_webhook_url is None
    assert config.notifications.mention_everyone is False


def test_empty_config_uses_defaults() -> None:
    config = parse_config("")
    assert config.transfers.investment == ()
    assert config.categories == ()
    assert config.notifications.discord_webhook_url is None
    assert config.notifications.mention_everyone is False


def test_notifications_blank_webhook_is_none() -> None:
    config = parse_config("notifications:\n  discord_webhook_url: '  '\n")
    assert config.notifications.discord_webhook_url is None


def test_webhook_env_overrides_config() -> None:
    config = parse_config("notifications:\n  discord_webhook_url: https://example.invalid/config\n")
    resolved = resolve_discord_webhook_url(
        config,
        {"FIN_TRACKER_DISCORD_WEBHOOK": "https://example.invalid/env"},
    )
    assert resolved == "https://example.invalid/env"


def test_webhook_falls_back_to_config() -> None:
    config = parse_config("notifications:\n  discord_webhook_url: https://example.invalid/config\n")
    assert resolve_discord_webhook_url(config, {}) == "https://example.invalid/config"


def test_config_rejects_unknown_keys() -> None:
    with pytest.raises(ValidationError):
        parse_config("unexpected: true\n")


def test_config_rejects_blank_category() -> None:
    with pytest.raises(ValidationError):
        parse_config("categories:\n  - category: '  '\n    patterns: [X]\n")


def test_infer_account_from_filename() -> None:
    config = parse_config(EXAMPLE_CONFIG.read_text(encoding="utf-8"))
    assert (
        infer_account_from_filename("alex_cc_warehouse_2026_01-01_12-20.CSV", config) == "warehouse"
    )
    assert (
        infer_account_from_filename("alex_bank_ABT-checking_2026_01-01_12-20.csv", config)
        == "ABT-checking"
    )


def test_infer_account_override() -> None:
    config = parse_config(
        "accounts:\n"
        "  - filename_contains: warehouse\n"
        "    account: citi_warehouse\n"
        "    kind: credit_card\n"
    )
    assert (
        infer_account_from_filename("alex_cc_warehouse_2026_01-01_12-20.CSV", config)
        == "citi_warehouse"
    )


def test_infer_account_kind_from_filename() -> None:
    config = parse_config(EXAMPLE_CONFIG.read_text(encoding="utf-8"))
    assert (
        infer_account_kind_from_filename("alex_cc_warehouse_2026_01-01_12-20.CSV", config)
        is AccountKind.CREDIT_CARD
    )
    assert (
        infer_account_kind_from_filename("alex_bank_checking_2026_01-01_12-20.csv", config)
        is AccountKind.CHECKING
    )


def test_infer_account_rejects_bad_filename() -> None:
    config = parse_config("")
    with pytest.raises(ValueError, match="does not match"):
        infer_account_from_filename("statement.csv", config)
