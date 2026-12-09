#!/usr/bin/env python3
"""
Telemetry Collector für llama-swap

Robustheit:
- Timeout pro HTTP-Anfrage (Default 10s, per Konfiguration/Env steuerbar)
- Retries mit exponentiellem Backoff nur bei Verbindungs-/Timeout-Fehlern
  (HTTP-Fehler wie 4xx/5xx werden NICHT erneut versucht)
- Deduplizierung erfolgt in der Datenbank-Schicht (UNIQUE auf request_id)
"""

import json
import logging
import re
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import requests

from src.config import (
    ACTIVITY_LIMIT,
    COLLECTOR_MAX_RETRIES,
    LLAMASWAP_TIMEOUT,
    LLAMASWAP_URL,
    RETRY_BACKOFF_SECONDS,
)

logger = logging.getLogger(__name__)

# Metrikname laut Prometheus-Textformat (inkl. ':'-Namensraum)
_METRIC_NAME_RE = re.compile(r"^([a-zA-Z_:][a-zA-Z0-9_:]*)")


def _parse_prom_line(line: str) -> Optional[Tuple[str, float]]:
    """Eine Prometheus-Textzeile als (metrik_name, wert) parsen.

    Robust gegen Label-Werte mit Leerzeichen, z. B.
    ``llamaswap_gpu_memory_used_bytes{id="0",name="Navi 31 [Radeon RX 7900
    XT/...] card0 (gfx11000)"} 2.26230272e+10`` — ein einfacher
    Whitespace-Split hatte früher '31' (Teil des GPU-Namens) als Wert
    geliefert und damit falsche VRAM-/Temperatur-Messwerte verursacht.

    Gibt None zurück für Kommentare, Leerzeilen und Zeilen ohne
    numerischen Wert.
    """
    if not line or line.startswith("#"):
        return None
    match = _METRIC_NAME_RE.match(line)
    if not match:
        return None
    name = match.group(1)
    rest = line[match.end():]

    if rest.startswith("{"):
        # Label-Block unter Berücksichtigung von Anführungszeichen schließen
        # (Label-Werte dürfen Leerzeichen und '}' enthalten).
        i, in_quotes, escaped = 1, False, False
        while i < len(rest):
            ch = rest[i]
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_quotes = not in_quotes
            elif ch == "}" and not in_quotes:
                break
            i += 1
        rest = rest[i + 1:]

    parts = rest.split()
    if not parts:
        return None
    try:
        return name, float(parts[0])
    except ValueError:
        return None

# Fehler, die einen erneuten Versuch rechtfertigen (netzwerkseitig, nicht serverseitig)
RETRYABLE_EXCEPTIONS = (
    requests.exceptions.ConnectionError,
    requests.exceptions.Timeout,
)


class LlamaSwapCollector:
    """Collector für llama-swap Telemetry-Daten."""

    def __init__(
        self,
        base_url: str = LLAMASWAP_URL,
        timeout: float = LLAMASWAP_TIMEOUT,
        max_retries: int = COLLECTOR_MAX_RETRIES,
        retry_backoff: float = RETRY_BACKOFF_SECONDS,
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max(0, max_retries)
        self.retry_backoff = retry_backoff
        self.session = requests.Session()
        # letzter Fehler pro Endpoint, für Diagnose/CLI verfügbar
        self.last_errors: Dict[str, str] = {}

    def _request(self, endpoint: str, params: Optional[Dict[str, Any]] = None) -> requests.Response:
        """
        HTTP-GET mit Timeout und Retries bei Verbindungs-/Timeout-Fehlern.

        Raises:
            requests.exceptions.RequestException: wenn alle Versuche fehlschlagen
                oder der Server eine HTTP-Fehlerantwort liefert.
        """
        url = f"{self.base_url}{endpoint}"
        last_exception: Optional[Exception] = None

        for attempt in range(1, self.max_retries + 2):  # erster Versuch + Retries
            try:
                response = self.session.get(url, params=params, timeout=self.timeout)
                response.raise_for_status()
                self.last_errors.pop(endpoint, None)
                return response
            except RETRYABLE_EXCEPTIONS as exc:
                last_exception = exc
                if attempt <= self.max_retries:
                    sleep_for = self.retry_backoff * (2 ** (attempt - 1))
                    logger.warning(
                        "Verbindungsproblem bei %s (Versuch %d/%d): %s – neuer Versuch in %.1fs",
                        endpoint, attempt, self.max_retries + 1, exc, sleep_for,
                    )
                    time.sleep(sleep_for)
                    continue
                logger.error("%s nicht erreichbar nach %d Versuchen: %s",
                             endpoint, self.max_retries + 1, exc)
                raise
            except requests.exceptions.RequestException as exc:
                # HTTP-Fehler (4xx/5xx) oder Antwortfehler: nicht erneut versuchen
                logger.error("HTTP-Fehler bei %s: %s", endpoint, exc)
                raise

        # Defensiver Fallback: wird normaler Weise nicht erreicht
        raise last_exception if last_exception else requests.exceptions.RequestException(endpoint)

    def _get_json(self, endpoint: str, params: Optional[Dict[str, Any]] = None) -> Any:
        """GET mit JSON-Antwort; gibt bei Fehler None zurück (nach Retry-Erschöpfung)."""
        try:
            response = self._request(endpoint, params=params)
            return response.json()
        except requests.exceptions.RequestException as exc:
            self.last_errors[endpoint] = str(exc)
            logger.error("Fehler beim Abrufen von %s: %s", endpoint, exc)
            return None

    def get_models(self) -> List[Dict]:
        """Abholen der Modell-Informationen."""
        data = self._get_json("/v1/models")
        if isinstance(data, dict):
            return data.get("data", [])
        return []

    def get_activity(self, limit: int = ACTIVITY_LIMIT) -> List[Dict]:
        """Abholen der Aktivitätsdaten.

        Der Default kommt aus der Konfiguration (ACTIVITY_LIMIT, aktuell 500):
        Die API liefert ohne Parameter nur 25 Requests; limit=1000 wurde live
        als serverseitig unzulässig beobachtet (leere Antwort).
        """
        data = self._get_json("/api/metrics/activity", params={"limit": limit})
        if isinstance(data, dict):
            return data.get("data", [])
        return []

    def get_system_metrics(self) -> Dict[str, float]:
        """Abholen der System-Metriken (Prometheus-Textformat) als Dict.

        Labels werden abgeschnitten ('name{label="x"}' -> 'name'); bei
        mehrfachem Auftreten (z. B. cpu_util_percent pro Core) wird der
        Mittelwert gebildet. Das Parsing ist robust gegen Label-Werte mit
        Leerzeichen (z. B. GPU-Name 'Navi 31 [Radeon RX 7900 XT/...]'),
        siehe _parse_prom_line.
        """
        try:
            response = self._request("/metrics")
        except requests.exceptions.RequestException as exc:
            self.last_errors["/metrics"] = str(exc)
            logger.error("Fehler beim Abrufen der System-Metriken: %s", exc)
            return {}

        values_by_name: Dict[str, List[float]] = {}
        for line in response.text.split("\n"):
            parsed = _parse_prom_line(line.strip())
            if parsed is None:
                continue
            name, value = parsed
            values_by_name.setdefault(name, []).append(value)
        return {name: sum(vals) / len(vals) for name, vals in values_by_name.items()}

    def get_stats(self) -> Dict:
        """Abholen der Statistiken."""
        data = self._get_json("/api/metrics/stats")
        return data if isinstance(data, dict) else {}

    def collect_all(self) -> Dict:
        """Sammeln aller Daten in einem Snapshot."""
        return {
            "models": self.get_models(),
            "activity": self.get_activity(),
            "system_metrics": self.get_system_metrics(),
            "stats": self.get_stats(),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }


# Beispielhafte Nutzung
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    collector = LlamaSwapCollector()
    data = collector.collect_all()
    print(json.dumps(data, indent=2, default=str))