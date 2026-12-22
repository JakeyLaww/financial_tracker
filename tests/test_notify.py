"""Tests for Discord reminder payloads, webhook delivery, and the remind CLI."""

from __future__ import annotations

import json
import urllib.error
from email.message import Message
from pathlib import Path
from typing import Any

import pytest

from fin_tracker.cli import main
from fin_tracker.notify import DiscordNotifyError, build_reminder_payload, send_discord_webhook

WEBHOOK = "https://example.invalid/webhook"


class _FakeResponse:
    def __init__(self, status: int = 204) -> None:
        self.status = status

    def getcode(self) -> int:
        return self.status

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def _write_config(path: Path, *, webhook: str | None, mention_everyone: bool) -> None:
    url = "" if webhook is None else webhook
    path.write_text(
        "notifications:\n"
        f"  discord_webhook_url: {url}\n"
        f"  mention_everyone: {'true' if mention_everyone else 'false'}\n",
        encoding="utf-8",
    )


def test_cc_payload_without_mention() -> None:
    payload = build_reminder_payload("cc", mention_everyone=False)
    assert payload["username"] == "Finance Reminder Bot"
    assert payload["content"] == "Credit card reminder: please pay off the credit cards."
    assert payload["allowed_mentions"] == {"parse": []}


def test_upload_payload_with_everyone() -> None:
    payload = build_reminder_payload("upload", mention_everyone=True)
    assert payload["content"] == (
        "@everyone Statement reminder: please upload last month's bank and credit card CSVs."
    )
    assert payload["allowed_mentions"] == {"parse": ["everyone"]}


def test_send_discord_webhook_success(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    def fake_urlopen(request: Any, timeout: float = 10.0) -> _FakeResponse:
        captured["url"] = request.full_url
        captured["timeout"] = timeout
        captured["headers"] = {key.lower(): value for key, value in request.header_items()}
        captured["body"] = json.loads(request.data.decode("utf-8"))
        return _FakeResponse()

    monkeypatch.setattr("fin_tracker.notify.urllib.request.urlopen", fake_urlopen)
    payload = build_reminder_payload("cc", mention_everyone=False)
    send_discord_webhook(WEBHOOK, payload, timeout=3.5)
    assert captured["url"] == WEBHOOK
    assert captured["timeout"] == 3.5
    assert captured["headers"]["content-type"] == "application/json"
    assert captured["headers"]["user-agent"] == "fin-tracker"
    assert captured["body"] == payload


def test_send_discord_webhook_http_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_urlopen(request: Any, timeout: float = 10.0) -> _FakeResponse:
        raise urllib.error.HTTPError(WEBHOOK, 500, "fail", hdrs=Message(), fp=None)

    monkeypatch.setattr("fin_tracker.notify.urllib.request.urlopen", fake_urlopen)
    with pytest.raises(DiscordNotifyError, match="HTTP 500") as exc_info:
        send_discord_webhook(WEBHOOK, {"content": "hello"})
    assert WEBHOOK not in str(exc_info.value)


def test_remind_dry_run_prints_payload(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config_path = tmp_path / "config.yaml"
    _write_config(config_path, webhook=WEBHOOK, mention_everyone=True)

    def fail_urlopen(*args: object, **kwargs: object) -> None:
        raise AssertionError("dry-run must not send a webhook")

    monkeypatch.setattr("fin_tracker.notify.urllib.request.urlopen", fail_urlopen)
    code = main(["--config", str(config_path), "remind", "cc", "--dry-run"])
    captured = capsys.readouterr()
    assert code == 0
    payload = json.loads(captured.out)
    assert payload["content"].startswith("@everyone ")
    assert "Credit card reminder" in payload["content"]


def test_remind_missing_webhook_exits_2(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("FIN_TRACKER_DISCORD_WEBHOOK", raising=False)
    config_path = tmp_path / "config.yaml"
    _write_config(config_path, webhook=None, mention_everyone=False)
    code = main(["--config", str(config_path), "remind", "upload"])
    captured = capsys.readouterr()
    assert code == 2
    assert "discord webhook URL is not configured" in captured.err


def test_remind_env_overrides_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config_path = tmp_path / "config.yaml"
    _write_config(config_path, webhook="https://example.invalid/config", mention_everyone=False)
    monkeypatch.setenv("FIN_TRACKER_DISCORD_WEBHOOK", WEBHOOK)
    seen: list[str] = []

    def fake_urlopen(request: Any, timeout: float = 10.0) -> _FakeResponse:
        seen.append(request.full_url)
        return _FakeResponse()

    monkeypatch.setattr("fin_tracker.notify.urllib.request.urlopen", fake_urlopen)
    assert main(["--config", str(config_path), "remind", "upload"]) == 0
    assert seen == [WEBHOOK]


def test_remind_http_failure_exits_1(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config_path = tmp_path / "config.yaml"
    _write_config(config_path, webhook=WEBHOOK, mention_everyone=False)

    def fake_urlopen(request: Any, timeout: float = 10.0) -> _FakeResponse:
        raise urllib.error.HTTPError(WEBHOOK, 403, "forbidden", hdrs=Message(), fp=None)

    monkeypatch.setattr("fin_tracker.notify.urllib.request.urlopen", fake_urlopen)
    code = main(["--config", str(config_path), "remind", "cc"])
    captured = capsys.readouterr()
    assert code == 1
    assert "HTTP 403" in captured.err
    assert WEBHOOK not in captured.err
