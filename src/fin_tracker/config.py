"""Pydantic config schema and pure helpers for account inference."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from fin_tracker.models import AccountKind

DISCORD_WEBHOOK_ENV = "FIN_TRACKER_DISCORD_WEBHOOK"

_FILENAME_RE = re.compile(
    r"^(?P<person>[^_]+)_(?P<acct_type>bank|cc)_(?P<account>.+)_"
    r"(?P<year>\d{4})_(?P<start>\d{2}-\d{2})_(?P<end>\d{2}-\d{2})$",
    re.IGNORECASE,
)


class CategoryRule(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    category: str
    patterns: tuple[str, ...]

    @field_validator("category")
    @classmethod
    def _category_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("category must be non-empty")
        return stripped

    @field_validator("patterns")
    @classmethod
    def _patterns_not_empty(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        cleaned = tuple(p.strip() for p in value if p.strip())
        if not cleaned:
            raise ValueError("each category rule needs at least one pattern")
        return cleaned


class TransfersConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    investment: tuple[str, ...] = ()
    internal: tuple[str, ...] = ()


class AccountOverride(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    filename_contains: str
    account: str
    kind: AccountKind | None = None

    @field_validator("filename_contains", "account")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("account override fields must be non-empty")
        return stripped


class NotificationsConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    discord_webhook_url: str | None = None
    mention_everyone: bool = False

    @field_validator("discord_webhook_url")
    @classmethod
    def _blank_url_is_none(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class AppConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    transfers: TransfersConfig = Field(default_factory=TransfersConfig)
    cashback: tuple[str, ...] = ()
    categories: tuple[CategoryRule, ...] = ()
    accounts: tuple[AccountOverride, ...] = ()
    notifications: NotificationsConfig = Field(default_factory=NotificationsConfig)


def parse_config(text: str) -> AppConfig:
    """Parse YAML config text into a validated ``AppConfig``."""
    loaded = yaml.safe_load(text)
    if loaded is None:
        loaded = {}
    if not isinstance(loaded, dict):
        raise ValueError("config root must be a mapping")
    return AppConfig.model_validate(loaded)


def resolve_discord_webhook_url(
    config: AppConfig,
    environ: Mapping[str, str] | None = None,
) -> str | None:
    """Return the Discord webhook URL, preferring ``FIN_TRACKER_DISCORD_WEBHOOK``."""
    env = os.environ if environ is None else environ
    override = env.get(DISCORD_WEBHOOK_ENV, "").strip()
    if override:
        return override
    return config.notifications.discord_webhook_url


def infer_account_kind_from_filename(filename: str, config: AppConfig) -> AccountKind | None:
    """Return the account kind implied by a statement filename, if known.

    Config overrides win when they set ``kind``. Otherwise ``cc`` filenames are
    credit cards and ``bank`` filenames use checking/HYSA sign rules.
    """
    name = Path(filename).name
    lowered = name.lower()
    for override in config.accounts:
        if override.filename_contains.lower() in lowered and override.kind is not None:
            return override.kind

    match = _FILENAME_RE.match(Path(name).stem)
    if match is None:
        return None
    if match.group("acct_type").lower() == "cc":
        return AccountKind.CREDIT_CARD
    return AccountKind.CHECKING


def infer_account_from_filename(filename: str, config: AppConfig) -> str:
    """Return the account name for an inbox CSV filename.

    Config overrides win when ``filename_contains`` is a case-insensitive
    substring of the file name. Otherwise the third underscore-separated
    field of the stem is used, allowing the account token itself to contain
    hyphens (``ABT-checking``) but not underscores.
    """
    name = Path(filename).name
    lowered = name.lower()
    for override in config.accounts:
        if override.filename_contains.lower() in lowered:
            return override.account

    stem = Path(name).stem
    match = _FILENAME_RE.match(stem)
    if match is None:
        raise ValueError(
            f"filename {name!r} does not match "
            "<person>_<acct_type>_<account>_<year>_<start>_<end>.csv"
        )
    return match.group("account")
