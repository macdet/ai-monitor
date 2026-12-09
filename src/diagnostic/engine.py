#!/usr/bin/env python3
"""
Diagnose-Engine für AI Observatory

Regeln (each returns a list of findings):
- http_error:     HTTP-Antworten >= 400
- slow_request:   Anfragedauer > Schwellwert UND nicht durch Token-Volumen
                  (Kontextgroesse/Ladezeit) erklaert
- cache_loss:     Cache-Verlust bei vergleichbaren Anfragen derselben Sitzung
- model_status:   Modelle mit Fehlerstatus; 'unloaded' ist normales
                  Idle-Verhalten von llama-swap und wird nicht bewertet
- memory_usage:   RAM-/VRAM-Auslastung über Schwellwert
- model_mismatch: Requests an Modelle, die nicht in der Modellliste stehen
- request_pattern: Ungewöhnlich hohe Request-Zahl pro Modell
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


def _utc_z(dt: datetime) -> str:
    """ISO-Zeitstempel im 'Z'-Format, passend zu llama-swap-Angaben."""
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def since_iso(hours_back: int) -> str:
    """ISO-Zeitstempel (Z-Format) für 'vor hours_back Stunden'."""
    return _utc_z(datetime.now(timezone.utc) - timedelta(hours=hours_back))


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
    ):
        self.slow_threshold_ms = slow_threshold_ms
        self.very_slow_threshold_ms = very_slow_threshold_ms
        self.memory_warn_percent = memory_warn_percent
        self.memory_critical_percent = memory_critical_percent
        self.slow_compute_tolerance = slow_compute_tolerance
        self.slow_overhead_tolerance_ms = slow_overhead_tolerance_ms
        self.cache_loss_min_input_tokens = cache_loss_min_input_tokens

    def run_diagnostics(self, db_path: str, hours_back: int = 24) -> List[Dict[str, Any]]:
        """Führe alle Diagnose-Regeln über das Zeitfenster [now - hours_back, now] aus.

        Returns:
            Liste von Diagnoseergebnissen (Dicts mit type/severity/message/details).
        """
        try:
            requests = get_requests_since(db_path, since_iso(hours_back), limit=5000)
            models = get_model_status(db_path)
            metrics = get_latest_system_metrics(db_path, limit=1)

            diagnostics: List[Dict[str, Any]] = []
            diagnostics.extend(self._check_http_errors(requests))
            diagnostics.extend(self._check_slow_requests(requests))
            diagnostics.extend(self._check_cache_losses(requests))
            diagnostics.extend(self._check_model_status(models, requests))
            diagnostics.extend(self._check_memory_usage(metrics))
            diagnostics.extend(self._check_model_mismatch(requests, models))
            diagnostics.extend(self._analyze_request_patterns(requests))
            return diagnostics

        except Exception as e:
            logger.error("Fehler bei der Diagnose: %s", e)
            return []

    # ------------------------------------------------------------------ Regeln

    def _check_http_errors(self, requests: List[Dict]) -> List[Dict]:
        """Prüfe auf HTTP-Fehler (Status >= 400)."""
        errors = []
        for req in requests:
            status_code = req.get('resp_status_code')
            if status_code and status_code >= 400:
                errors.append({
                    'type': 'http_error',
                    'severity': 'high' if status_code >= 500 else 'medium',
                    'message': f'HTTP-Fehler {status_code} für Request {req.get("request_id")}',
                    'details': {
                        'request_id': req.get('request_id'),
                        'model': req.get('model'),
                        'timestamp': req.get('timestamp'),
                        'status_code': status_code,
                    },
                })
        return errors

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
        """Prüfe auf lange Antwortzeiten, unter Berücksichtigung der
        Kontextgröße (Token-Volumen) und möglicher Ladezeit-Overheads.

        Eine lange Dauer gilt nur dann als Befund, wenn sie die aus den
        Token-Raten erwartete Rechenzeit deutlich übersteigt. Große Anfragen,
        die allein durch ihr Volumen erklärt sind, werden nicht gemeldet.
        """
        slow_requests = []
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

            severity = 'high' if duration > self.very_slow_threshold_ms else 'medium'
            details: Dict[str, Any] = {
                'request_id': req.get('request_id'),
                'model': req.get('model'),
                'timestamp': req.get('timestamp'),
                'duration_ms': duration,
            }
            if expected_ms is not None:
                details['expected_compute_ms'] = round(expected_ms)
                details['overhead_ms'] = round(duration - expected_ms)
                message = (f'Langsame Anfrage ({duration}ms, '
                           f'+{round(duration - expected_ms)}ms über erwarteten '
                           f'{round(expected_ms)}ms) für Request {req.get("request_id")}')
            else:
                message = (f'Langsame Anfrage ({duration}ms) '
                           f'für Request {req.get("request_id")}')
            slow_requests.append({
                'type': 'slow_request',
                'severity': severity,
                'message': message,
                'details': details,
            })
        return slow_requests

    def _check_cache_losses(self, requests: List[Dict]) -> List[Dict]:
        """Prüfe auf Cache-Verluste bei vergleichbaren Anfragen derselben Sitzung.

        Ein Befund entsteht nur, wenn eine Anfrage mit significantem Input ohne
        Cache-Tokens auf eine frühere Anfrage desselben Modells mit aktiven
        Cache-Tokens folgt (Fortsetzung derselben Sitzung). Der erste Request
        einer Sitzung hat legitimerweise keinen Cache und wird nicht gemeldet.
        """
        # chronologisch prüfen, damit "frühere Anfrage mit Cache" stimmt
        ordered = sorted(requests, key=lambda r: r.get('timestamp') or '')

        cache_active_models = set()  # Modelle mit zuletzt aktiven Cache-Tokens
        cache_losses = []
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
            cache_losses.append({
                'type': 'cache_loss',
                'severity': 'medium',
                'message': (f'Möglicher Cache-Verlust bei Sitzungsfortsetzung '
                            f'für Request {req.get("request_id")} '
                            f'({input_tokens} Input-Tokens ohne Cache)'),
                'details': {
                    'request_id': req.get('request_id'),
                    'model': model,
                    'timestamp': req.get('timestamp'),
                    'input_tokens': input_tokens,
                    'cache_tokens': cache_tokens,
                },
            })
        return cache_losses

    def _check_model_status(self, models: List[Dict],
                            requests: List[Dict]) -> List[Dict]:
        """Prüfe Modelle auf Fehler- oder unerwartete Statuswerte.

        'unloaded' ist bei llama-swap das normale Idle-Verhalten (Entladen
        nach Inaktivität) und wird bewusst NICHT bewertet — auch nicht bei
        Nachfrage im Zeitfenster. Nur Fehlerstatus ('error') und unerwartete
        Zustände lösen Befunde aus.
        """
        findings: List[Dict[str, Any]] = []

        requested_models = {req.get('model') for req in requests if req.get('model')}
        normal_states = {'loaded', 'unloaded'}

        for model in models:
            name = model.get('model_name')
            status = (model.get('status_value') or '').lower()

            if status == 'error':
                findings.append({
                    'type': 'model_status',
                    'severity': 'high',
                    'message': f'Modell {name} meldet Statusfehler',
                    'details': {'model': name, 'status': status},
                })
            elif status and status not in normal_states and name in requested_models:
                findings.append({
                    'type': 'model_status',
                    'severity': 'medium',
                    'message': (f'Modell {name} meldet unerwarteten Status '
                                f'({status}) und hat letzte Requests erhalten'),
                    'details': {'model': name, 'status': status},
                })
        return findings

    def _check_memory_usage(self, metrics: List[Dict]) -> List[Dict]:
        """Prüfe RAM- und VRAM-Auslastung der letzten Messung."""
        findings: List[Dict[str, Any]] = []
        if not metrics:
            return findings  # keine Messung vorhanden -> keine Aussage möglich

        latest = metrics[0]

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
            findings.append({
                'type': 'memory_usage',
                'severity': severity,
                'message': (f'{label}-Auslastung bei {used_percent:.1f}% '
                            f'(Schwelle {self.memory_warn_percent:.0f}%)'),
                'details': {
                    'timestamp': latest.get('timestamp'),
                    'used_percent': round(used_percent, 2),
                },
            })
        return findings

    def _check_model_mismatch(self, requests: List[Dict],
                              models: List[Dict]) -> List[Dict]:
        """MODEL_MISMATCH: Requests an Modelle außerhalb der bekannten Modellliste."""
        known_models = {m.get('model_name') for m in models if m.get('model_name')}
        if not known_models:
            return []  # ohne Modellliste keine Vergleichsbasis

        unknown: Dict[str, List[Any]] = defaultdict(list)
        for req in requests:
            model = req.get('model')
            if model and model not in known_models:
                unknown[model].append(req.get('request_id'))

        findings: List[Dict[str, Any]] = []
        for model, request_ids in unknown.items():
            findings.append({
                'type': 'model_mismatch',
                'severity': 'high',
                'message': (f'Modell {model} hat {len(request_ids)} Requests, '
                            'ist aber nicht in der Modellliste'),
                'details': {
                    'model': model,
                    'request_count': len(request_ids),
                    'example_request_ids': request_ids[:5],
                },
            })
        return findings

    def _analyze_request_patterns(self, requests: List[Dict]) -> List[Dict]:
        """Analysiere Request-Muster (hohe Request-Zahl pro Modell)."""
        patterns = []
        model_requests: Dict[str, List[Dict]] = defaultdict(list)
        for req in requests:
            model_requests[req.get('model', 'unknown')].append(req)

        for model, model_reqs in model_requests.items():
            if len(model_reqs) > 100:
                patterns.append({
                    'type': 'request_pattern',
                    'severity': 'low',
                    'message': f'Hohe Request-Anzahl für Modell {model}',
                    'details': {
                        'model': model,
                        'request_count': len(model_reqs),
                    },
                })
        return patterns