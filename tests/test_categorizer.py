"""Tests for ordered classification rules."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from fin_tracker.categorizer import classify
from fin_tracker.config import parse_config
from fin_tracker.models import AccountKind, ParsedTxn, TxnType

CONFIG = parse_config(
    (Path(__file__).resolve().parents[1] / "config.example.yaml").read_text(encoding="utf-8")
)


def _txn(
    description: str,
    amount: str,
    kind: AccountKind,
) -> ParsedTxn:
    return ParsedTxn(
        date=date(2026, 3, 1),
        person="alex",
        account="acct",
        description=description,
        amount=Decimal(amount),
        account_kind=kind,
    )


def test_costco_gas_matches_before_costco() -> None:
    gas = classify(_txn("COSTCO GAS #1000", "-20.90", AccountKind.CREDIT_CARD), CONFIG)
    groceries = classify(_txn("COSTCO WHSE #1000", "-40.25", AccountKind.CREDIT_CARD), CONFIG)
    assert gas == (TxnType.EXPENSE, "gas")
    assert groceries == (TxnType.EXPENSE, "groceries")


def test_cc_bill_payment_is_transfer() -> None:
    for description in (
        "CAPITAL ONE MOBILE PYMT",
        "CAPITAL ONE ONLINE PYMT",
        "INTERNET PAYMENT - THANKYOU",
        "ONLINE PAYMENT, THANK YOU",
    ):
        result = classify(_txn(description, "50.00", AccountKind.CREDIT_CARD), CONFIG)
        assert result == (TxnType.TRANSFER, "transfer")


def test_cc_cashback_is_income() -> None:
    for description in (
        "CASH BACK",
        "CREDIT-CASH BACK REWARD",
        "CASHBACK BONUS REDEMPTION PYMT/STMT CRDT",
    ):
        result = classify(_txn(description, "15.00", AccountKind.CREDIT_CARD), CONFIG)
        assert result == (TxnType.INCOME, "cashback")


def test_cc_merchant_refund_is_positive_expense() -> None:
    result = classify(_txn("CITY OF EXAMPLE", "8.25", AccountKind.CREDIT_CARD), CONFIG)
    assert result == (TxnType.EXPENSE, "UNCATEGORIZED")


def test_investment_beats_internal_and_categories() -> None:
    result = classify(
        _txn("SCHWAB BROKERAGE MONEYLINK", "-500.00", AccountKind.CHECKING),
        CONFIG,
    )
    assert result == (TxnType.TRANSFER, "investment")


def test_internal_bank_transfers() -> None:
    for description in (
        "CAPITAL ONE MOBILE PMT",
        "CITI CARD ONLINE PAYMENT",
        "DISCOVER E-PAYMENT",
        "CAPITAL ONE TRANSFER",
        "Preauthorized Withdrawal to EXAMPLE BANK",
        "Preauthorized Deposit from EXAMPLE BANK",
    ):
        amount = "-10.00" if "Deposit" not in description else "10.00"
        result = classify(_txn(description, amount, AccountKind.CHECKING), CONFIG)
        assert result == (TxnType.TRANSFER, "transfer")


def test_checking_income_and_expense() -> None:
    income = classify(_txn("PAYROLL ACME", "2000.00", AccountKind.CHECKING), CONFIG)
    expense = classify(_txn("CORNER CAFE", "-6.12", AccountKind.HYSA), CONFIG)
    assert income == (TxnType.INCOME, "payroll")
    assert expense == (TxnType.EXPENSE, "dining")


def test_uncategorized_fallback() -> None:
    result = classify(_txn("MYSTERY MERCHANT", "-3.00", AccountKind.CHECKING), CONFIG)
    assert result == (TxnType.EXPENSE, "UNCATEGORIZED")


def test_ib_transfer_is_household_cash_flow() -> None:
    incoming = classify(_txn("I/B TRANSFER FM SOMEONE", "25.00", AccountKind.CHECKING), CONFIG)
    outgoing = classify(_txn("I/B TRANSFER TO SOMEONE", "-40.00", AccountKind.CHECKING), CONFIG)
    assert incoming == (TxnType.INCOME, "UNCATEGORIZED")
    assert outgoing == (TxnType.EXPENSE, "UNCATEGORIZED")


def test_cashback_requires_positive_amount() -> None:
    result = classify(_txn("CASH BACK", "-15.00", AccountKind.CREDIT_CARD), CONFIG)
    assert result[0] is TxnType.EXPENSE
    assert result[1] != "cashback"


def test_matching_is_case_insensitive() -> None:
    result = classify(_txn("costco gas downtown", "-12.00", AccountKind.CREDIT_CARD), CONFIG)
    assert result == (TxnType.EXPENSE, "gas")
