"""Discord webhook reminder payloads and HTTP delivery."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Literal

ReminderKind = Literal["cc", "upload"]

_MESSAGES: dict[ReminderKind, str] = {
    "cc": "Credit card reminder: please pay off the credit cards.",
    "upload": "Statement reminder: please upload last month's bank and credit card CSVs.",
}

_USER_AGENT = "fin-tracker"


class DiscordNotifyError(Exception):
    """Raised when a Discord webhook POST fails."""


def build_reminder_payload(kind: ReminderKind, mention_everyone: bool) -> dict[str, Any]:
    """Return a Discord webhook JSON payload for ``kind``."""
    message = _MESSAGES[kind]
    content = f"@everyone {message}" if mention_everyone else message
    parse = ["everyone"] if mention_everyone else []
    return {
        "username": "Finance Reminder Bot",
        "content": content,
        "allowed_mentions": {"parse": parse},
    }


def send_discord_webhook(url: str, payload: dict[str, Any], timeout: float = 10.0) -> None:
    """POST ``payload`` to a Discord webhook URL.

    Discord rejects Python's default urllib User-Agent with HTTP 403, so this
    request sends a stable ``fin-tracker`` agent string.
    """
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "User-Agent": _USER_AGENT,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = int(getattr(response, "status", response.getcode()))
            if status < 200 or status >= 300:
                raise DiscordNotifyError(f"discord webhook returned HTTP {status}")
    except urllib.error.HTTPError as exc:
        raise DiscordNotifyError(f"discord webhook returned HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise DiscordNotifyError(f"discord webhook request failed: {exc.reason}") from exc
