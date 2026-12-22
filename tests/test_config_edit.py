"""Tests for appending review rules to config YAML."""

from __future__ import annotations

from pathlib import Path

from fin_tracker.config import parse_config
from fin_tracker.config_edit import add_category_pattern, add_transfer_pattern

EXAMPLE = (Path(__file__).resolve().parents[1] / "config.example.yaml").read_text(encoding="utf-8")


def test_add_pattern_to_existing_category() -> None:
    updated = add_category_pattern(EXAMPLE, "dining", "TACO SHOP")
    config = parse_config(updated)
    dining = next(rule for rule in config.categories if rule.category == "dining")
    assert "TACO SHOP" in dining.patterns
    assert "CAFE" in dining.patterns
    assert "# First matching rule wins." in updated


def test_add_new_category_rule() -> None:
    updated = add_category_pattern(EXAMPLE, "family", "I/B TRANSFER")
    config = parse_config(updated)
    family = next(rule for rule in config.categories if rule.category == "family")
    assert family.patterns == ("I/B TRANSFER",)


def test_add_pattern_is_idempotent() -> None:
    once = add_category_pattern(EXAMPLE, "dining", "CAFE")
    twice = add_category_pattern(once, "dining", "CAFE")
    assert parse_config(once).categories == parse_config(twice).categories


def test_add_internal_transfer_pattern() -> None:
    updated = add_transfer_pattern(EXAMPLE, "internal", "ZELLE TO ROOMMATE")
    config = parse_config(updated)
    assert "ZELLE TO ROOMMATE" in config.transfers.internal


def test_add_pattern_preserves_notifications() -> None:
    updated = add_category_pattern(EXAMPLE, "dining", "TACO SHOP")
    config = parse_config(updated)
    assert "notifications:" in updated
    assert config.notifications.mention_everyone is False
    assert config.notifications.discord_webhook_url is None
