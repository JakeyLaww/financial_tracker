"""Monthly and YTD report math and text rendering."""

from __future__ import annotations

import calendar
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from fin_tracker.categorizer import INVESTMENT_CATEGORY, UNCATEGORIZED
from fin_tracker.models import Transaction, TxnType

ZERO = Decimal("0.00")


@dataclass(frozen=True, slots=True)
class PeriodSummary:
    label: str
    start: date
    end: date
    total_income: Decimal
    total_expenses: Decimal
    net_savings: Decimal
    brokerage_net: Decimal
    spending_by_category: tuple[tuple[str, Decimal], ...]
    uncategorized_count: int
    uncategorized_total: Decimal


@dataclass(frozen=True, slots=True)
class Report:
    month: PeriodSummary
    ytd: PeriodSummary
    person: str | None


def parse_month(value: str) -> tuple[int, int]:
    try:
        year_text, month_text = value.split("-", maxsplit=1)
        year = int(year_text)
        month = int(month_text)
    except ValueError as exc:
        raise ValueError(f"month must be YYYY-MM, got {value!r}") from exc
    if month < 1 or month > 12 or year < 1:
        raise ValueError(f"month must be YYYY-MM, got {value!r}")
    return year, month


def month_bounds(year: int, month: int) -> tuple[date, date]:
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last_day)


def _in_window(txn: Transaction, start: date, end: date, person: str | None) -> bool:
    if person is not None and txn.person != person:
        return False
    return start <= txn.date <= end


def summarize_period(
    transactions: Sequence[Transaction],
    *,
    label: str,
    start: date,
    end: date,
    person: str | None,
) -> PeriodSummary:
    income = ZERO
    expenses = ZERO
    brokerage = ZERO
    uncategorized_count = 0
    uncategorized_total = ZERO
    spending: dict[str, Decimal] = {}

    for txn in transactions:
        if not _in_window(txn, start, end, person):
            continue
        if txn.category == UNCATEGORIZED:
            uncategorized_count += 1
            uncategorized_total += txn.amount
        if txn.type is TxnType.INCOME:
            income += txn.amount
        elif txn.type is TxnType.EXPENSE:
            expenses += txn.amount
            spending[txn.category] = spending.get(txn.category, ZERO) + txn.amount
        elif txn.type is TxnType.TRANSFER and txn.category == INVESTMENT_CATEGORY:
            brokerage -= txn.amount

    return PeriodSummary(
        label=label,
        start=start,
        end=end,
        total_income=income,
        total_expenses=expenses,
        net_savings=income + expenses,
        brokerage_net=brokerage,
        spending_by_category=tuple(sorted(spending.items())),
        uncategorized_count=uncategorized_count,
        uncategorized_total=uncategorized_total,
    )


def build_report(
    transactions: Sequence[Transaction],
    *,
    year: int,
    month: int,
    person: str | None = None,
) -> Report:
    month_start, month_end = month_bounds(year, month)
    ytd_start = date(year, 1, 1)
    month_label = f"{year:04d}-{month:02d}"
    return Report(
        month=summarize_period(
            transactions,
            label=month_label,
            start=month_start,
            end=month_end,
            person=person,
        ),
        ytd=summarize_period(
            transactions,
            label=f"{year:04d} YTD",
            start=ytd_start,
            end=month_end,
            person=person,
        ),
        person=person,
    )


def _fmt(amount: Decimal) -> str:
    return f"{amount:.2f}"


def _render_period(period: PeriodSummary) -> list[str]:
    lines = [
        f"{period.label} ({period.start.isoformat()} to {period.end.isoformat()})",
        f"  Total Income:                  {_fmt(period.total_income)}",
        f"  Total Expenses:                {_fmt(period.total_expenses)}",
        f"  Net Savings:                   {_fmt(period.net_savings)}",
        f"  Net Transferred to Brokerage:  {_fmt(period.brokerage_net)}",
        "  Spending by Category:",
    ]
    if period.spending_by_category:
        for category, amount in period.spending_by_category:
            lines.append(f"    {category:<28} {_fmt(amount)}")
    else:
        lines.append("    (none)")
    lines.append(
        "  Uncategorized: "
        f"{period.uncategorized_count} transactions totaling "
        f"{_fmt(period.uncategorized_total)}"
    )
    return lines


def render_report(report: Report) -> str:
    header = "fin-tracker report"
    if report.person is not None:
        header += f" for {report.person}"
    lines = [header, ""]
    lines.extend(_render_period(report.month))
    lines.append("")
    lines.extend(_render_period(report.ytd))
    return "\n".join(lines) + "\n"
