from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import List, Optional
from urllib.parse import urlparse

import requests

logger = logging.getLogger(__name__)

_DOTENV_LOADED = False


def load_dotenv(path: Optional[Path] = None) -> None:
    """Lädt eine `.env`-Datei in `os.environ` (stdlib, ohne neue Dependency).

    Bereits gesetzte Umgebungsvariablen werden **nicht** überschrieben.
    Standardpfad: `<Repo-Root>/.env` (ein Verzeichnis über `util/`).
    Idempotent: Mehrfachaufrufe sind unschädlich.
    """
    global _DOTENV_LOADED
    if _DOTENV_LOADED:
        return
    _DOTENV_LOADED = True

    env_path = path or (Path(__file__).resolve().parent.parent / ".env")
    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return

    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def send_ntfy_alerts(
    alerts: list[str],
    ntfy_url: Optional[str] = None,
) -> bool:
    """
    Sendet Alerts an ntfy.

    Konfiguration via ENV (`.env` wird bei Bedarf automatisch geladen):
      - NTFY_URL (Default: http://192.168.178.183:7777)
      - NTFY_TOPIC (Default: ai-monitor)
      - NTFY_USER (optional)
      - NTFY_PASSWORD (optional)
      - NTFY_TOKEN (optional, alternativ zu User/Pass)

    `ntfy_url` überschreibt die Endpoint-Bildung aus der Umgebung:
    - Ohne Pfad (z. B. `http://host:7777`) wird `NTFY_TOPIC` angehängt.
    - Mit Pfad (z. B. `http://host:7777/mein-topic`) wird sie direkt verwendet.
    """
    load_dotenv()
    if not alerts:
        return True

    ntfy_topic = os.getenv("NTFY_TOPIC", "ai-monitor").strip() or "ai-monitor"
    ntfy_user = os.getenv("NTFY_USER")
    ntfy_password = os.getenv("NTFY_PASSWORD")
    ntfy_token = os.getenv("NTFY_TOKEN")

    if ntfy_url:
        parsed = urlparse(ntfy_url.strip())
        if parsed.path in ("", "/"):
            endpoint = f"{ntfy_url.rstrip('/')}/{ntfy_topic}"
        else:
            endpoint = ntfy_url.rstrip("/")
    else:
        ntfy_url_env = os.getenv(
            "NTFY_URL", "http://192.168.178.183:7777"
        ).rstrip("/")
        endpoint = f"{ntfy_url_env}/{ntfy_topic}"

    body = "\n".join(f"- {line}" for line in alerts)
    message = f"AI-Monitor Alerts ({len(alerts)}):\n{body}"

    headers = {
        "Title": "AI-Monitor Alert",
        "Priority": "high",
        "Tags": "warning,rotating_light",
    }
    auth = (ntfy_user, ntfy_password) if ntfy_user and ntfy_password else None
    if ntfy_token:
        headers["Authorization"] = f"Bearer {ntfy_token}"

    try:
        response = requests.post(
            endpoint,
            data=message.encode("utf-8"),
            headers=headers,
            auth=auth,
            timeout=5,
        )
        response.raise_for_status()
        logger.info("ntfy Alert gesendet: %s", endpoint)
        return True
    except requests.RequestException as exc:
        logger.exception("ntfy Versand fehlgeschlagen: %s", exc)
        return False
