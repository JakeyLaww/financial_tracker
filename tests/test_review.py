"""Tests for review choice parsing and help text."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from fin_tracker.config import parse_config
from fin_tracker.models import AccountKind, Transaction, TxnType
from fin_tracker.review import (
    HELP,
    QUIT,
    SKIP,
    decision_for_answer,
    format_review_help,
    known_categories,
    resolve_review_choice,
)

CONFIG = parse_config(
    (Path(__file__).resolve().parents[1] / "config.example.yaml").read_text(encoding="utf-8")
)
CATEGORIES = known_categories(CONFIG)


def _txn() -> Transaction:
    return Transaction(
        date=date(2026, 3, 8),
        person="alex",
        account="rewards",
        description="CITY OF EXAMPLE",
        amount=Decimal("8.25"),
        type=TxnType.EXPENSE,
        category="UNCATEGORIZED",
        txn_id="abcd1234abcd1234",
    )


def test_help_lists_config_categories() -> None:
    text = format_review_help(CATEGORIES)
    assert "dining" in text
    assert "groceries" in text
    assert "q   quit" in text


def test_resolve_number_shortcut_and_name() -> None:
    assert resolve_review_choice("1", CATEGORIES) == CATEGORIES[0]
    assert resolve_review_choice("Dining", CATEGORIES) == "dining"
    assert resolve_review_choice("q", CATEGORIES) == QUIT
    assert resolve_review_choice("s", CATEGORIES) == SKIP
    assert resolve_review_choice("?", CATEGORIES) == HELP
    assert resolve_review_choice("shopping", CATEGORIES) == "shopping"


def test_resolve_rejects_category_word_and_blank() -> None:
    with pytest.raises(ValueError, match="not a category name"):
        resolve_review_choice("category", CATEGORIES)
    with pytest.raises(ValueError, match="s to skip"):
        resolve_review_choice("  ", CATEGORIES)


def test_numbered_choice_assigns_existing_category() -> None:
    decision = decision_for_answer(
        _txn(),
        AccountKind.CREDIT_CARD,
        "3",
        "CITY OF EXAMPLE",
        CATEGORIES,
    )
    assert decision is not None
    assert decision.category == CATEGORIES[2]
    assert decision.txn_type is TxnType.EXPENSE
