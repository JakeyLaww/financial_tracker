"""Assign Type and Category from config rules. Pure functions only."""

from __future__ import annotations

from fin_tracker.config import AppConfig
from fin_tracker.models import AccountKind, ParsedTxn, Transaction, TxnType

UNCATEGORIZED = "UNCATEGORIZED"
TRANSFER_CATEGORY = "transfer"
INVESTMENT_CATEGORY = "investment"
CASHBACK_CATEGORY = "cashback"


def _matches(description: str, patterns: tuple[str, ...]) -> bool:
    haystack = description.casefold()
    return any(pattern.casefold() in haystack for pattern in patterns)


def classify(txn: ParsedTxn, config: AppConfig) -> tuple[TxnType, str]:
    description = txn.description
    if _matches(description, config.transfers.investment):
        return TxnType.TRANSFER, INVESTMENT_CATEGORY
    if _matches(description, config.transfers.internal):
        return TxnType.TRANSFER, TRANSFER_CATEGORY
    if txn.amount > 0 and _matches(description, config.cashback):
        return TxnType.INCOME, CASHBACK_CATEGORY

    category = UNCATEGORIZED
    for rule in config.categories:
        if _matches(description, rule.patterns):
            category = rule.category
            break

    if txn.account_kind is AccountKind.CREDIT_CARD:
        return TxnType.EXPENSE, category
    if txn.amount > 0:
        return TxnType.INCOME, category
    return TxnType.EXPENSE, category


def classify_all(
    transactions: tuple[ParsedTxn, ...] | list[ParsedTxn],
    config: AppConfig,
) -> tuple[tuple[ParsedTxn, TxnType, str], ...]:
    return tuple((txn, *classify(txn, config)) for txn in transactions)


def apply_classification(
    txn: ParsedTxn,
    config: AppConfig,
    txn_id: str,
) -> Transaction:
    txn_type, category = classify(txn, config)
    return Transaction(
        date=txn.date,
        person=txn.person,
        account=txn.account,
        description=txn.description,
        amount=txn.amount,
        type=txn_type,
        category=category,
        txn_id=txn_id,
    )
