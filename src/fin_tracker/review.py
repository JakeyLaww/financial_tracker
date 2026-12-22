"""Pure helpers for reviewing uncategorized ledger rows."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from fin_tracker.categorizer import (
    CASHBACK_CATEGORY,
    INVESTMENT_CATEGORY,
    TRANSFER_CATEGORY,
    UNCATEGORIZED,
)
from fin_tracker.config import AppConfig
from fin_tracker.models import AccountKind, Transaction, TxnType

SKIP = "skip"
QUIT = "quit"
TRANSFER = "transfer"
INVESTMENT = "investment"
HELP = "help"

_SKIP_ALIASES = {SKIP, "s"}
_QUIT_ALIASES = {QUIT, "q"}
_TRANSFER_ALIASES = {TRANSFER, "t"}
_INVESTMENT_ALIASES = {INVESTMENT, "i"}
_HELP_ALIASES = {HELP, "h", "?"}
_RESERVED_ANSWERS = {
    UNCATEGORIZED.casefold(),
    CASHBACK_CATEGORY,
    "category",
    "categories",
}


@dataclass(frozen=True, slots=True)
class ReviewDecision:
    txn_type: TxnType
    category: str
    save_pattern: str | None
    transfer_kind: str | None


def pending_review(transactions: Sequence[Transaction]) -> tuple[Transaction, ...]:
    return tuple(txn for txn in transactions if txn.category == UNCATEGORIZED)


def known_categories(config: AppConfig) -> tuple[str, ...]:
    seen: list[str] = []
    for rule in config.categories:
        if rule.category not in seen:
            seen.append(rule.category)
    return tuple(seen)


def format_review_help(categories: Sequence[str]) -> str:
    lines = [
        "Review uncategorized transactions.",
        "Type a category name or number. You can also type a new category name.",
        "",
        "Categories:",
    ]
    if categories:
        for index, category in enumerate(categories, start=1):
            lines.append(f"  {index:>2}  {category}")
    else:
        lines.append("  (none in config.yaml yet)")
    lines.extend(
        [
            "",
            "Other choices:",
            "  t   transfer     money between your own accounts",
            "  i   investment   brokerage transfer",
            "  s   skip         leave this row uncategorized",
            "  q   quit         stop reviewing",
            "  ?   help         show this list again",
        ]
    )
    return "\n".join(lines)


def default_type_for(amount_positive: bool, kind: AccountKind) -> TxnType:
    if kind is AccountKind.CREDIT_CARD:
        return TxnType.EXPENSE
    if amount_positive:
        return TxnType.INCOME
    return TxnType.EXPENSE


def resolve_review_choice(answer: str, categories: Sequence[str]) -> str:
    """Normalize a review answer to quit, skip, help, transfer, investment, or a category."""
    choice = answer.strip()
    if choice == "":
        raise ValueError("type a category name or number, or s to skip / q to quit")
    lowered = choice.casefold()
    if lowered in _QUIT_ALIASES:
        return QUIT
    if lowered in _SKIP_ALIASES:
        return SKIP
    if lowered in _HELP_ALIASES:
        return HELP
    if lowered in _TRANSFER_ALIASES:
        return TRANSFER
    if lowered in _INVESTMENT_ALIASES:
        return INVESTMENT
    if lowered in _RESERVED_ANSWERS:
        raise ValueError(
            f"{choice!r} is not a category name. "
            "Type a name such as personal, or a number from the list"
        )
    if choice.isdigit():
        index = int(choice)
        if 1 <= index <= len(categories):
            return categories[index - 1]
        raise ValueError(f"no category numbered {choice}")
    for category in categories:
        if category.casefold() == lowered:
            return category
    return choice


def decision_for_answer(
    txn: Transaction,
    kind: AccountKind,
    answer: str,
    pattern: str | None,
    categories: Sequence[str] = (),
) -> ReviewDecision | None:
    """Return a decision, or None for skip. ``quit`` and ``help`` are handled by the caller."""
    choice = resolve_review_choice(answer, categories)
    if choice in {SKIP, QUIT, HELP}:
        return None
    save_pattern = pattern.strip() if pattern is not None and pattern.strip() else None
    if choice == TRANSFER:
        return ReviewDecision(TxnType.TRANSFER, TRANSFER_CATEGORY, save_pattern, "internal")
    if choice == INVESTMENT:
        return ReviewDecision(TxnType.TRANSFER, INVESTMENT_CATEGORY, save_pattern, "investment")
    return ReviewDecision(
        default_type_for(txn.amount > 0, kind),
        choice,
        save_pattern,
        None,
    )


def apply_decision(txn: Transaction, decision: ReviewDecision) -> Transaction:
    return Transaction(
        date=txn.date,
        person=txn.person,
        account=txn.account,
        description=txn.description,
        amount=txn.amount,
        type=decision.txn_type,
        category=decision.category,
        txn_id=txn.txn_id,
    )


def replace_transaction(
    transactions: Sequence[Transaction],
    updated: Transaction,
) -> tuple[Transaction, ...]:
    replaced = [updated if txn.txn_id == updated.txn_id else txn for txn in transactions]
    return tuple(replaced)


def format_review_row(index: int, total: int, txn: Transaction) -> str:
    description = txn.description if txn.description else "(no description)"
    return (
        f"[{index}/{total}] {txn.date.isoformat()}  {txn.account}  "
        f"{description}  {txn.amount:.2f}\n"
        f"  current: {txn.type.value} / {txn.category}"
    )
