#!/usr/bin/env python3
"""
Diagnose-Engine für AI Observatory

Regeln (each returns a list of findings):
- http_error:     HTTP-Antworten >= 400, gruppiert pro (Modell, Statuscode)
- slow_request:   Anfragedauer > Schwellwert UND nicht durch Token-Volumen
                  (Kontextgroesse/Ladezeit) erklaert, gruppiert pro Modell
- cache_loss:     Cache-Verlust bei vergleichbaren Anfragen derselben Sitzung,
                  gruppiert pro Modell
- model_status:   Modelle mit Fehlerstatus; 'unloaded' ist normales
                  Idle-Verhalten von llama-swap und wird nicht bewertet
- memory_usage:   RAM-/VRAM-Auslastung über Schwellwert
- model_mismatch: ERFOLGREICHE Requests an Modelle, die nicht in der
                  Modellliste stehen (fehlgeschlagene Requests sind schon
                  über http_error abgedeckt und sonst Fehlalarm-Quelle)
- request_pattern: Ungewöhnlich hohe Request-Zahl pro Modell

Jeder Befund trägt:
- 'status':         'current' (frischer Zeitraum, Default letzte Stunde) oder
                    'historical' (aelter, aber im Anzeigefenster)
- 'recommendation': konkrete Handlungsempfehlung für den Operator
- gruppierte Befunde: 'count', 'first_seen', 'last_seen',
                    'example_request_ids' in den details
"""

import logging
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from src.database.schema import (
    get_latest_system_metrics,
    get_model_status,
    get_requests_since,
)

logger = logging.getLogger(__name__)

# Schwellwerte (für Tests und CLI konfigurierbar)
SLOW_THRESHOLD_MS = 10_000
VERY_SLOW_THRESHOLD_MS = 30_000
MEMORY_WARN_PERCENT = 80.0
MEMORY_CRITICAL_PERCENT = 90.0

# slow_request: Toleranz fuer die durch Token-Volumen erwartete Rechenzeit.
# Erwartete Dauer ~= input_tokens / prompt_per_second + output_tokens /
# tokens_per_second (live gegen llama-swap verifiziert: 48/48 Treffer).
# Nur wenn die tatsaechliche Dauer diese erwartete Rechenzeit deutlich
# uebersteigt, liegt echter Overhead (z. B. Modell-Ladezeit) vor.
SLOW_COMPUTE_TOLERANCE = 1.25
SLOW_OVERHEAD_TOLERANCE_MS = 5_000

# cache_loss: erst ab dieser Input-Groesse relevant (kleine Anfragen
# erzeugen keinen wiederverwendbaren Prefix-Cache).
CACHE_LOSS_MIN_INPUT_TOKENS = 500

# request_pattern: Schwelle fuer "hohe" Request-Zahl pro Modell im Fenster.
REQUEST_PATTERN_MIN = 100

# aktuelle vs. historische Befunde: Frische-Fenster in Stunden
DEFAULT_CURRENT_WINDOW_HOURS = 1.0

# Konkrete Handlungsempfehlungen pro Befundtyp (Doctor-Ausgabe)
ACTION_HINTS = {
    'http_error_404': 'Modellname/Endpoint in der Client-Konfiguration prüfen '
                      '(Request wurde mit 404 abgewiesen).',
    'http_error_4xx': 'Client-seitige Anfrage prüfen (Format/Parameter); der '
                      'Request wurde mit einem 4xx-Status abgewiesen.',
    'http_error_5xx': 'llama-swap- und Backend-Logs (llama-server) für das '
                      'Modell prüfen; Response-Capture aktivieren, falls '
                      'nicht vorhanden.',
    'slow_request': 'Modell-Ladezeit (Kaltstart) und GPU-Auslastung prüfen; '
                    'Tokens/s gegen den Erwartungswert dieses Modells '
                    'verglichen.',
    'cache_loss': 'Prefix-Cache-Konfiguration (keep/ssm) und Sitzungs-Affinität '
                  'für das Modell prüfen; llama-swap-Logs auf Cache-Eviction '
                  'kontrollieren.',
    'model_status_error': 'llama-swap-Logs und Modell-Konfiguration prüfen; '
                          'Modell bei Bedarf neu laden.',
    'model_status_unexpected': 'Unerwarteten Status in den llama-swap-Logs '
                               'einordnen; bei anhaltendem Status Modell neu '
                               'laden.',
    'memory_usage': 'Ungenutzte Modelle entladen oder Kontextgröße reduzieren; '
                    'VRAM-/RAM-Headroom beobachten.',
    'model_mismatch': 'llama-swap-Modell-Konfiguration/Aliases prüfen: Das '
                      'Modell bearbeitet erfolgreiche Requests, fehlt aber in '
                      '/v1/models.',
    'request_pattern': 'Informative Info: hohes Request-Volumen für dieses '
                       'Modell — bei Bedarf Rate-Limits oder Kalibrierung '
                       'der Schwelle prüfen.',
}


def _utc_z(dt: datetime) -> str:
    """ISO-Zeitstempel im 'Z'-Format, passend zu llama-swap-Angaben."""
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def since_iso(hours_back: int) -> str:
    """ISO-Zeitstempel (Z-Format) für 'vor hours_back Stunden'."""
    return _utc_z(datetime.now(timezone.utc) - timedelta(hours=hours_back))


def _parse_ts(value: Optional[str]) -> Optional[datetime]:
    """Zeitstempel (Z-Format oder ISO) robust nach UTC parsen."""
    if not value:
        return None
    try:
        dt = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
        return dt.replace(tzinfo=timezone.utc)
    except ValueError:
        pass
    try:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def _group_summary(reqs: List[Dict]) -> Dict[str, Any]:
    """Gemeinsame Felder gruppiert wiederkehrender Befunde."""
    ids = [r.get('request_id') for r in reqs]
    timestamps = sorted(r.get('timestamp') or '' for r in reqs if r.get('timestamp'))
    return {
        'count': len(reqs),
        'first_seen': timestamps[0] if timestamps else None,
        'last_seen': timestamps[-1] if timestamps else None,
        'example_request_ids': ids[:5],
    }


class DiagnosticEngine:
    """Diagnose-Engine für AI Observatory."""

    def __init__(
        self,
        slow_threshold_ms: int = SLOW_THRESHOLD_MS,
        very_slow_threshold_ms: int = VERY_SLOW_THRESHOLD_MS,
        memory_warn_percent: float = MEMORY_WARN_PERCENT,
        memory_critical_percent: float = MEMORY_CRITICAL_PERCENT,
        slow_compute_tolerance: float = SLOW_COMPUTE_TOLERANCE,
        slow_overhead_tolerance_ms: int = SLOW_OVERHEAD_TOLERANCE_MS,
        cache_loss_min_input_tokens: int = CACHE_LOSS_MIN_INPUT_TOKENS,
        current_window_hours: float = DEFAULT_CURRENT_WINDOW_HOURS,
    ):
        self.slow_threshold_ms = slow_threshold_ms
        self.very_slow_threshold_ms = very_slow_threshold_ms
        self.memory_warn_percent = memory_warn_percent
        self.memory_critical_percent = memory_critical_percent
        self.slow_compute_tolerance = slow_compute_tolerance
        self.slow_overhead_tolerance_ms = slow_overhead_tolerance_ms
        self.cache_loss_min_input_tokens = cache_loss_min_input_tokens
        self.current_window_hours = current_window_hours

    def run_diagnostics(self, db_path: str, hours_back: int = 24) -> List[Dict[str, Any]]:
        """Führe alle Diagnose-Regeln über das Zeitfenster [now - hours_back, now] aus.

        Returns:
            Liste von Diagnoseergebnissen (Dicts mit type/severity/message/
            details/status/recommendation).
        """
        try:
            # Ohne Limit: alle Requests im Zeitfenster auswerten (früher
            # stumm auf 5000 begrenzt, was z. B. Grouping-Counts verfälschte)
            requests = get_requests_since(db_path, since_iso(hours_back))
            models = get_model_status(db_path)
            metrics = get_latest_system_metrics(db_path, limit=1)
            now = datetime.now(timezone.utc)

            diagnostics: List[Dict[str, Any]] = []
            diagnostics.extend(self._check_http_errors(requests))
            diagnostics.extend(self._check_slow_requests(requests))
            diagnostics.extend(self._check_cache_losses(requests))
            diagnostics.extend(self._check_model_status(models, requests))
            diagnostics.extend(self._check_memory_usage(metrics, now))
            diagnostics.extend(self._check_model_mismatch(requests, models))
            diagnostics.extend(self._analyze_request_patterns(requests))
            return diagnostics

        except Exception as e:
            logger.error("Fehler bei der Diagnose: %s", e)
            return []

    # ------------------------------------------------------------------ Helfer

    def _mark_status(self, finding: Dict[str, Any],
                     observed_at: Optional[str]) -> Dict[str, Any]:
        """'current'/'historical' nach Frische des Beobachtungszeitpunkts.

        Nicht parsebare/fehlende Zeitstempel gelten als 'historical', damit
        unbekannte Daten nicht fälschlich als aktuell gelten.
        """
        ts = _parse_ts(observed_at)
        fresh = (ts is not None
                 and datetime.now(timezone.utc) - ts
                 <= timedelta(hours=self.current_window_hours))
        finding['status'] = 'current' if fresh else 'historical'
        return finding

    # ------------------------------------------------------------------ Regeln

    def _check_http_errors(self, requests: List[Dict]) -> List[Dict]:
        """HTTP-Fehler (Status >= 400), gruppiert pro (Modell, Statuscode)."""
        groups: Dict[Any, List[Dict]] = defaultdict(list)
        for req in requests:
            status_code = req.get('resp_status_code')
            if status_code and status_code >= 400:
                groups[(req.get('model'), status_code)].append(req)

        findings = []
        for (model, code), reqs in groups.items():
            summary = _group_summary(reqs)
            severity = 'high' if code >= 500 else 'medium'
            if code >= 500:
                hint_key = 'http_error_5xx'
            elif code == 404:
                hint_key = 'http_error_404'
            else:
                hint_key = 'http_error_4xx'
            example_id = summary['example_request_ids'][0] \
                if summary['example_request_ids'] else None
            example = f", z. B. Request {example_id}" if example_id is not None else ""
            findings.append({
                'type': 'http_error',
                'severity': severity,
                'message': (f'HTTP-Fehler {code} für Modell {model}: '
                            f'{summary["count"]}× (zuletzt: '
                            f'{summary["last_seen"] or "?"}){example}'),
                'details': {
                    'model': model,
                    'status_code': code,
                    **summary,
                },
                'recommendation': ACTION_HINTS[hint_key],
            })
            self._mark_status(findings[-1], summary['last_seen'])
        return findings

    @staticmethod
    def _expected_compute_ms(req: Dict) -> Optional[float]:
        """
        Erwartete Rechenzeit aus Token-Raten: input/pps + output/tps.

        Liefert None, wenn keine Raten vorliegen (dann greift die reine
        Schwellwert-Bewertung). input_tokens zaehlt nur die nicht gecachten
        Tokens; prompt_per_second bezieht sich auf dieselben Tokens.
        """
        pps = req.get('prompt_per_second') or 0
        tps = req.get('tokens_per_second') or 0
        inp = req.get('input_tokens') or 0
        out = req.get('output_tokens') or 0
        if pps <= 0 or tps <= 0 or (inp <= 0 and out <= 0):
            return None
        return inp / pps * 1000.0 + out / tps * 1000.0

    def _check_slow_requests(self, requests: List[Dict]) -> List[Dict]:
        """Lange Anfragen über der durch Token-Volumen erwarteten Rechenzeit,
        gruppiert pro Modell.

        Eine lange Dauer gilt nur dann als Befund, wenn sie die aus den
        Token-Raten erwartete Rechenzeit deutlich übersteigt. Große Anfragen,
        die allein durch ihr Volumen erklärt sind, werden nicht gemeldet.
        """
        groups: Dict[Any, List[Dict]] = defaultdict(list)
        for req in requests:
            duration = req.get('duration_ms')
            if not duration or duration <= self.slow_threshold_ms:
                continue
            expected_ms = self._expected_compute_ms(req)
            if (expected_ms is not None
                    and duration <= expected_ms * self.slow_compute_tolerance
                    + self.slow_overhead_tolerance_ms):
                # Dauer durch Token-Volumen/Kontextgröße erklärt -> kein Befund
                continue
            groups[req.get('model')].append(req)

        findings: List[Dict[str, Any]] = []
        for model, reqs in groups.items():
            # schlechtester Request der Gruppe bestimmt Schweregrad/Overhead
            worst = max(reqs, key=lambda r: r.get('duration_ms') or 0)
            duration = worst.get('duration_ms')
            severity = ('high' if duration > self.very_slow_threshold_ms
                        else 'medium')
            summary = _group_summary(reqs)
            details: Dict[str, Any] = {
                'model': model,
                'max_duration_ms': duration,
                **summary,
            }
            expected_ms = self._expected_compute_ms(worst)
            if expected_ms is not None:
                details['expected_compute_ms'] = round(expected_ms)
                details['overhead_ms'] = round(duration - expected_ms)
                message = (f'Langsame Anfragen für Modell {model}: '
                           f'{summary["count"]}×, max {duration}ms '
                           f'(+{round(duration - expected_ms)}ms über erwartet)')
            else:
                message = (f'Langsame Anfragen für Modell {model}: '
                           f'{summary["count"]}×, max {duration}ms')
            findings.append({
                'type': 'slow_request',
                'severity': severity,
                'message': message,
                'details': details,
                'recommendation': ACTION_HINTS['slow_request'],
            })
            self._mark_status(findings[-1], summary['last_seen'])
        return findings

    def _check_cache_losses(self, requests: List[Dict]) -> List[Dict]:
        """Cache-Verluste bei Sitzungsfortsetzung, gruppiert pro Modell.

        Ein Befund entsteht nur, wenn eine Anfrage mit significantem Input ohne
        Cache-Tokens auf eine frühere Anfrage desselben Modells mit aktiven
        Cache-Tokens folgt (Fortsetzung derselben Sitzung). Der erste Request
        einer Sitzung hat legitimerweise keinen Cache und wird nicht gemeldet.
        """
        # chronologisch prüfen, damit "frühere Anfrage mit Cache" stimmt
        ordered = sorted(requests, key=lambda r: r.get('timestamp') or '')

        cache_active_models = set()  # Modelle mit zuletzt aktiven Cache-Tokens
        losses: Dict[Any, List[Dict]] = defaultdict(list)
        for req in ordered:
            model = req.get('model')
            cache_tokens = req.get('cache_tokens') or 0
            input_tokens = req.get('input_tokens') or 0

            if cache_tokens > 0:
                cache_active_models.add(model)
                continue
            if (input_tokens < self.cache_loss_min_input_tokens
                    or model not in cache_active_models):
                # kleiner Request oder kein Nachweis einer aktiven Sitzung
                continue
            losses[model].append(req)

        findings: List[Dict[str, Any]] = []
        for model, reqs in losses.items():
            summary = _group_summary(reqs)
            findings.append({
                'type': 'cache_loss',
                'severity': 'medium',
                'message': (f'Möglicher Cache-Verlust bei Sitzungsfortsetzung '
                            f'für Modell {model}: {summary["count"]}× '
                            f'(zuletzt: {summary["last_seen"] or "?"})'),
                'details': {
                    'model': model,
                    **summary,
                },
                'recommendation': ACTION_HINTS['cache_loss'],
            })
            self._mark_status(findings[-1], summary['last_seen'])
        return findings

    def _check_model_status(self, models: List[Dict],
                            requests: List[Dict]) -> List[Dict]:
        """Prüfe Modelle auf Fehler- oder unerwartete Statuswerte.

        'unloaded' ist bei llama-swap das normale Idle-Verhalten (Entladen
        nach Inaktivität) und wird bewusst NICHT bewertet — auch nicht bei
        Nachfrage im Zeitfenster. Nur Fehlerstatus ('error') und unerwartete
        Zustände lösen Befunde aus. Der Status ist der aktuelle Zustand ->
        Befunde gelten als 'current'.
        """
        findings: List[Dict[str, Any]] = []

        requested_models = {req.get('model') for req in requests if req.get('model')}
        normal_states = {'loaded', 'unloaded'}

        for model in models:
            name = model.get('model_name')
            status = (model.get('status_value') or '').lower()

            if status == 'error':
                finding = {
                    'type': 'model_status',
                    'severity': 'high',
                    'message': f'Modell {name} meldet Statusfehler',
                    'details': {'model': name, 'status': status},
                    'recommendation': ACTION_HINTS['model_status_error'],
                    'status': 'current',
                }
                findings.append(finding)
            elif status and status not in normal_states and name in requested_models:
                findings.append({
                    'type': 'model_status',
                    'severity': 'medium',
                    'message': (f'Modell {name} meldet unerwarteten Status '
                                f'({status}) und hat letzte Requests erhalten'),
                    'details': {'model': name, 'status': status},
                    'recommendation': ACTION_HINTS['model_status_unexpected'],
                    'status': 'current',
                })
        return findings

    def _check_memory_usage(self, metrics: List[Dict],
                            now: Optional[datetime] = None) -> List[Dict]:
        """Prüfe RAM- und VRAM-Auslastung der letzten Messung.

        Frische der Messung entscheidet current vs. historical: eine lange
        herkömmliche Messung darf nicht als aktuelles Problem gelten.
        """
        findings: List[Dict[str, Any]] = []
        if not metrics:
            return findings  # keine Messung vorhanden -> keine Aussage möglich

        latest = metrics[0]
        now = now or datetime.now(timezone.utc)

        def percent(used: Optional[float], total: Optional[float]) -> Optional[float]:
            if used is None or total in (None, 0):
                return None
            return used / total * 100.0

        checks = (
            ('RAM', percent(latest.get('memory_used_bytes'),
                            latest.get('memory_total_bytes'))),
            ('VRAM', percent(latest.get('gpu_memory_used_bytes'),
                             latest.get('gpu_memory_total_bytes'))),
        )
        for label, used_percent in checks:
            if used_percent is None:
                continue
            if used_percent >= self.memory_critical_percent:
                severity = 'high'
            elif used_percent >= self.memory_warn_percent:
                severity = 'medium'
            else:
                continue
            finding = {
                'type': 'memory_usage',
                'severity': severity,
                'message': (f'{label}-Auslastung bei {used_percent:.1f}% '
                            f'(Schwelle {self.memory_warn_percent:.0f}%)'),
                'details': {
                    'timestamp': latest.get('timestamp'),
                    'used_percent': round(used_percent, 2),
                },
                'recommendation': ACTION_HINTS['memory_usage'],
            }
            self._mark_status(finding, latest.get('timestamp'))
            findings.append(finding)
        return findings

    def _check_model_mismatch(self, requests: List[Dict],
                              models: List[Dict]) -> List[Dict]:
        """MODEL_MISMATCH: ERFOLGREICHE Requests an Modelle außerhalb der
        Modellliste.

        Fehlgeschlagene Requests (Status >= 400, z. B. 404 auf Tippfehler in
        Client-Konfigurationen) zählen bewusst NICHT als Mismatch-Evidenz:
        sie werden bereits über http_error gemeldet und waren sonst die
        Hauptquelle für MODEL_MISMATCH-Fehlalarme.
        """
        known_models = {m.get('model_name') for m in models if m.get('model_name')}
        if not known_models:
            return []  # ohne Modellliste keine Vergleichsbasis

        unknown: Dict[str, List[Dict]] = defaultdict(list)
        for req in requests:
            model = req.get('model')
            status = req.get('resp_status_code')
            if not model or model in known_models:
                continue
            if status is not None and status >= 400:
                continue  # fehlgeschlagen -> http_error deckt das ab
            unknown[model].append(req)

        findings: List[Dict[str, Any]] = []
        for model, reqs in unknown.items():
            summary = _group_summary(reqs)
            findings.append({
                'type': 'model_mismatch',
                'severity': 'high',
                'message': (f'Modell {model} hat {summary["count"]} erfolgreiche '
                            f'Requests, ist aber nicht in der Modellliste'),
                'details': {
                    'model': model,
                    **summary,
                },
                'recommendation': ACTION_HINTS['model_mismatch'],
            })
            self._mark_status(findings[-1], summary['last_seen'])
        return findings

    def _analyze_request_patterns(self, requests: List[Dict]) -> List[Dict]:
        """Analysiere Request-Muster (hohe Request-Zahl pro Modell)."""
        patterns = []
        model_requests: Dict[str, List[Dict]] = defaultdict(list)
        for req in requests:
            model_requests[req.get('model', 'unknown')].append(req)

        for model, model_reqs in model_requests.items():
            if len(model_reqs) > REQUEST_PATTERN_MIN:
                summary = _group_summary(model_reqs)
                pattern = {
                    'type': 'request_pattern',
                    'severity': 'low',
                    'message': f'Hohe Request-Anzahl für Modell {model} '
                               f'({summary["count"]} Requests im Fenster)',
                    'details': {
                        'model': model,
                        'request_count': summary['count'],
                    },
                    'recommendation': ACTION_HINTS['request_pattern'],
                }
                self._mark_status(pattern, summary['last_seen'])
                patterns.append(pattern)
        return patterns