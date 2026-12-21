"""Tests for CSV adapters, header detection, and parse helpers."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from fin_tracker.adapters.base import (
    detect_adapter,
    normalize_description,
    parse_csv_text,
    parse_date,
    parse_decimal,
    parse_mdy_yy,
    read_csv_text,
)
from fin_tracker.models import AccountKind, ParseError

FIXTURES = Path(__file__).parent / "fixtures"


def _read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_normalize_description_blank() -> None:
    assert normalize_description(None) == ""
    assert normalize_description("   ") == ""
    assert normalize_description("  Cafe  ") == "Cafe"


def test_parse_decimal_quantizes_and_rejects_junk() -> None:
    assert parse_decimal("52.1") == Decimal("52.10")
    assert parse_decimal("-1600") == Decimal("-1600.00")
    with pytest.raises(ParseError):
        parse_decimal("")
    with pytest.raises(ParseError):
        parse_decimal("abc")


def test_parse_dates() -> None:
    assert parse_date("03/04/2026", "%m/%d/%Y") == date(2026, 3, 4)
    assert parse_mdy_yy("03/31/26") == date(2026, 3, 31)
    with pytest.raises(ParseError):
        parse_mdy_yy("13/01/26")


def test_detect_all_four_formats() -> None:
    cases = {
        "abt_checking.csv": "abt_checking",
        "capital_one_hysa.csv": "capital_one_hysa",
        "capital_one_cc.csv": "capital_one_cc",
        "discover_cc.csv": "capital_one_cc",
        "citi_cc.CSV": "citi_cc",
    }
    for filename, expected in cases.items():
        headers, _rows = read_csv_text(_read(filename))
        assert detect_adapter(headers).name == expected


def test_detect_unknown_headers() -> None:
    with pytest.raises(ParseError, match="unrecognized"):
        detect_adapter(["foo", "bar"])


def test_bom_and_header_whitespace() -> None:
    headers, _rows = read_csv_text(
        "\ufeff Date , Ref/Check , Description , Amount , Balance , Memo , Category \n"
    )
    assert headers[0] == "date"
    assert detect_adapter(headers).name == "abt_checking"


def test_abt_checking_skips_ledger_bal_and_keeps_signed_amounts() -> None:
    result = parse_csv_text(_read("abt_checking.csv"), person="alex", account="checking")
    descriptions = [txn.description for txn in result.transactions]
    assert "Daily Ledger Bal" not in descriptions
    assert descriptions.count("CITY TRANSIT") == 2
    payroll = next(txn for txn in result.transactions if txn.description == "PAYROLL ACME")
    assert payroll.amount == Decimal("2000.00")
    assert payroll.account_kind is AccountKind.CHECKING
    brokerage = next(txn for txn in result.transactions if "SCHWAB" in txn.description)
    assert brokerage.amount == Decimal("-500.00")
    assert len(result.balances) == 4
    march_3 = [snap for snap in result.balances if snap.date == date(2026, 3, 3)]
    assert march_3[-1].balance == Decimal("500.00")


def test_abt_checking_crlf() -> None:
    raw = (FIXTURES / "abt_checking.csv").read_bytes()
    assert b"\r\n" in raw
    result = parse_csv_text(raw.decode("utf-8"), person="alex", account="checking")
    assert len(result.transactions) == 5
    assert len(result.balances) == 4


def test_hysa_credit_debit_and_redacts_account_tails() -> None:
    result = parse_csv_text(_read("capital_one_hysa.csv"), person="alex", account="hysa")
    assert len(result.transactions) == 4
    interest = result.transactions[0]
    assert interest.amount == Decimal("12.34")
    assert interest.date == date(2026, 3, 31)
    withdrawal = result.transactions[1]
    assert withdrawal.amount == Decimal("-200.00")
    assert "0000" not in withdrawal.description
    assert "XXX" in withdrawal.description
    assert all(snap.account == "hysa" for snap in result.balances)
    # Newest-first file: first snapshot of a date is the later balance.
    march_31 = [snap for snap in result.balances if snap.date == date(2026, 3, 31)]
    assert march_31[0].balance == Decimal("1012.34")


def test_capital_one_cc_signs_blank_description_and_duplicates() -> None:
    result = parse_csv_text(_read("capital_one_cc.csv"), person="alex", account="rewards")
    assert result.balances == ()
    payment = next(txn for txn in result.transactions if "MOBILE PYMT" in txn.description)
    assert payment.amount == Decimal("50.00")
    cashback = next(txn for txn in result.transactions if txn.description == "CASH BACK")
    assert cashback.amount == Decimal("15.00")
    refund = next(txn for txn in result.transactions if txn.description == "CITY OF EXAMPLE")
    assert refund.amount == Decimal("8.25")
    blank = next(txn for txn in result.transactions if txn.description == "")
    assert blank.amount == Decimal("-4.50")
    transit = [txn for txn in result.transactions if txn.description == "CITY TRANSIT"]
    assert len(transit) == 2
    gas = next(txn for txn in result.transactions if "COSTCO GAS" in txn.description)
    assert gas.amount == Decimal("-20.90")
    # Trailing blank line is skipped: 8 data rows.
    assert len(result.transactions) == 8


def test_discover_uses_capital_one_cc_adapter() -> None:
    result = parse_csv_text(_read("discover_cc.csv"), person="alex", account="discover")
    assert len(result.transactions) == 3
    payment = next(txn for txn in result.transactions if "INTERNET PAYMENT" in txn.description)
    assert payment.amount == Decimal("49.70")


def test_citi_skips_pending_and_normalizes_negative_credit() -> None:
    result = parse_csv_text(_read("citi_cc.CSV"), person="alex", account="warehouse")
    descriptions = [txn.description for txn in result.transactions]
    assert "PENDING MERCHANT" not in descriptions
    payment = next(txn for txn in result.transactions if "THANK YOU" in txn.description)
    assert payment.amount == Decimal("25.00")
    cashback = next(txn for txn in result.transactions if "CASH BACK" in txn.description)
    assert cashback.amount == Decimal("5.00")
    gas = next(txn for txn in result.transactions if "COSTCO GAS" in txn.description)
    assert gas.amount == Decimal("-20.90")
    blank = next(txn for txn in result.transactions if txn.description == "")
    assert blank.amount == Decimal("-4.50")
    assert len(result.transactions) == 6
    assert all(txn.account_kind is AccountKind.CREDIT_CARD for txn in result.transactions)


def test_citi_blank_cleared_row_without_amount_errors() -> None:
    text = "Status,Date,Description,Debit,Credit,Member Name\nCleared,03/07/2026,,,\n"
    with pytest.raises(ParseError, match="missing both Debit and Credit"):
        parse_csv_text(text, person="alex", account="warehouse")
