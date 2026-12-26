import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import requests

import util.alerts as alerts_module
from util.alerts import load_dotenv, send_ntfy_alerts

NTFY_KEYS = ("NTFY_URL", "NTFY_TOPIC", "NTFY_TOKEN", "NTFY_USER", "NTFY_PASSWORD")


@pytest.fixture(autouse=True)
def _clean_ntfy_env(monkeypatch):
    for key in NTFY_KEYS:
        monkeypatch.delenv(key, raising=False)
    # .env des Repos soll in diesen Tests nicht ungewollt greifen.
    monkeypatch.setattr(alerts_module, "_DOTENV_LOADED", True)
    yield
    monkeypatch.setattr(alerts_module, "_DOTENV_LOADED", False)


def _fake_post(monkeypatch):
    response = MagicMock()
    response.raise_for_status.return_value = None
    post = MagicMock(return_value=response)
    monkeypatch.setattr(alerts_module.requests, "post", post)
    return post


def test_send_uses_env_url_topic_and_token(monkeypatch):
    post = _fake_post(monkeypatch)
    monkeypatch.setenv("NTFY_URL", "http://ntfy:7777")
    monkeypatch.setenv("NTFY_TOPIC", "ai-monitor")
    monkeypatch.setenv("NTFY_TOKEN", "secret-token")

    assert send_ntfy_alerts(["GPU heiß"]) is True
    _, kwargs = post.call_args
    assert post.call_args.args[0] == "http://ntfy:7777/ai-monitor"
    assert kwargs["headers"]["Authorization"] == "Bearer secret-token"
    assert "GPU heiß" in kwargs["data"].decode("utf-8")


def test_ntfy_url_override_base_appends_topic(monkeypatch):
    post = _fake_post(monkeypatch)
    monkeypatch.setenv("NTFY_TOPIC", "ai-monitor")
    monkeypatch.setenv("NTFY_URL", "http://env:7777")

    assert send_ntfy_alerts(["x"], ntfy_url="http://cli:7777") is True
    assert post.call_args.args[0] == "http://cli:7777/ai-monitor"


def test_ntfy_url_override_full_topic_url_used_as_is(monkeypatch):
    post = _fake_post(monkeypatch)
    monkeypatch.setenv("NTFY_TOPIC", "ai-monitor")
    monkeypatch.setenv("NTFY_URL", "http://env:7777")

    assert send_ntfy_alerts(["x"], ntfy_url="http://cli:7777/mein-topic") is True
    assert post.call_args.args[0] == "http://cli:7777/mein-topic"


def test_post_failure_returns_false(monkeypatch):
    monkeypatch.setattr(
        alerts_module.requests,
        "post",
        MagicMock(side_effect=requests.ConnectionError("unreachable")),
    )
    assert send_ntfy_alerts(["x"]) is False


def test_empty_alerts_send_nothing(monkeypatch):
    post = _fake_post(monkeypatch)
    assert send_ntfy_alerts([]) is True
    post.assert_not_called()


def test_load_dotenv_sets_missing_only(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# Kommentar\nNTFY_URL=http://from-file:7777\nNTFY_TOPIC=\"mein-topic\"\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("NTFY_URL", "http://already:7777")
    monkeypatch.setattr(alerts_module, "_DOTENV_LOADED", False)

    load_dotenv(env_file)

    assert os.getenv("NTFY_URL") == "http://already:7777"  # nicht überschrieben
    assert os.getenv("NTFY_TOPIC") == "mein-topic"  # Anführungszeichen entfernt
    monkeypatch.setattr(alerts_module, "_DOTENV_LOADED", False)
