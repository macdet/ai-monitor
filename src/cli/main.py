#!/usr/bin/env python3
"""
CLI für AI Observatory (aiobs)

Befehle:
- status:  Modellzustände aus der Datenbank
- live:    Neueste gespeicherte Requests
- collect: Einen Erhebungszyklus gegen llama-swap ausführen und speichern
- doctor:  Automatische Diagnose (Diagnose-Engine + Konnektivität + DB-Status)
- report:  Performance-Zusammenfassung (Text oder --json)
- export:  Daten als JSON oder CSV exportieren
"""

import csv
import json
import logging
import sys
from typing import Any, Dict, List

import click

from src.config import DATABASE_PATH, LLAMASWAP_URL
from src.database.schema import (
    export_requests,
    get_db_stats,
    get_latest_requests,
    get_model_status,
    init_database,
)
from src.diagnostic.engine import DiagnosticEngine, since_iso

logger = logging.getLogger(__name__)

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


@click.group()
@click.option('--db', default=DATABASE_PATH, show_default=True,
              help='Pfad zur SQLite-Datenbank')
@click.option('--verbose', is_flag=True, help='Ausführliche Logging-Ausgabe')
@click.pass_context
def main(ctx: click.Context, db: str, verbose: bool) -> None:
    """AI Observatory - Überwachung und Diagnose der KI-Infrastruktur."""
    logging.basicConfig(
        level=logging.INFO if verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    ctx.ensure_object(dict)
    ctx.obj["db"] = db


@main.command()
@click.pass_context
def status(ctx: click.Context) -> None:
    """Modellzustände aus der Datenbank anzeigen."""
    db_path: str = ctx.obj["db"]
    init_database(db_path)
    models = get_model_status(db_path)

    click.echo("=== Modellstatus ===")
    if not models:
        click.echo("Keine Modelle gefunden. Zuerst 'aiobs collect' ausführen.")
        return
    for model in models:
        click.echo(f"Modell: {model['model_name']}")
        click.echo(f"  Status: {model['status_value']}")
        click.echo(f"  Erstellt: {model['created_at']}")
        click.echo("")


@main.command()
@click.option('--limit', default=10, show_default=True,
              help='Anzahl der anzuzeigenden Requests')
@click.pass_context
def live(ctx: click.Context, limit: int) -> None:
    """Neueste gespeicherte Requests anzeigen."""
    db_path: str = ctx.obj["db"]
    init_database(db_path)
    requests = get_latest_requests(db_path, limit)

    click.echo("=== Aktuelle Requests ===")
    if not requests:
        click.echo("Keine Requests gefunden. Zuerst 'aiobs collect' ausführen.")
        return
    for req in requests:
        click.echo(f"ID: {req['request_id']}")
        click.echo(f"  Zeitstempel: {req['timestamp']}")
        click.echo(f"  Modell: {req['model']}")
        click.echo(f"  Status: {req['resp_status_code']}")
        click.echo(f"  Dauer: {req['duration_ms']}ms")
        if req['input_tokens']:
            click.echo(f"  Tokens: {req['input_tokens']} input, "
                       f"{req['output_tokens']} output, "
                       f"{req['cache_tokens']} cache")
        click.echo("")


@main.command()
@click.pass_context
def collect(ctx: click.Context) -> None:
    """Einen Erhebungszyklus gegen llama-swap ausführen und speichern."""
    from src.collectors.collector import AIObservatoryCollector

    db_path: str = ctx.obj["db"]
    collector = AIObservatoryCollector(db_path=db_path)
    try:
        stats = collector.collect_and_store()
    except Exception as e:
        logger.error("Datenerfassung fehlgeschlagen: %s", e)
        click.echo(f"Fehler: {e}", err=True)
        sys.exit(2)
    click.echo(f"Gespeichert: {json.dumps(stats)}")


def _severity_counts(diagnostics: List[Dict[str, Any]]) -> Dict[str, int]:
    """Anzahl der Befunde pro Schweregrad."""
    counts = {"high": 0, "medium": 0, "low": 0}
    for finding in diagnostics:
        severity = finding.get('severity', 'low')
        counts[severity] = counts.get(severity, 0) + 1
    return counts


def _status_counts(diagnostics: List[Dict[str, Any]]) -> Dict[str, int]:
    """Anzahl der Befunde nach Frische (current/historical)."""
    counts = {"current": 0, "historical": 0}
    for finding in diagnostics:
        status = finding.get('status', 'historical')
        counts[status] = counts.get(status, 0) + 1
    return counts


def _format_finding(finding: Dict[str, Any]) -> List[str]:
    """Kompakte Darstellung eines Befunds (eine Kopfzeile + Empfehlung)."""
    lines = [f"[{finding['severity'].upper():6s}] {finding['type']}: "
             f"{finding['message']}"]
    recommendation = finding.get('recommendation')
    if recommendation:
        lines.append(f"{'':13s}→ Empfehlung: {recommendation}")
    return lines


def _format_finding_verbose(finding: Dict[str, Any]) -> List[str]:
    """Vollständige Detaildarstellung eines Befunds (--verbose)."""
    lines = _format_finding(finding)
    lines.append(f"{'':13s}Status: {finding.get('status', '?')}")
    for key, value in sorted((finding.get('details') or {}).items()):
        lines.append(f"{'':13s}{key}: {value}")
    return lines


def _print_diagnostics(diagnostics: List[Dict[str, Any]],
                       verbose: bool = False) -> None:
    """Diagnosen kompakt ausgeben: aktuelle und historische Probleme getrennt.

    - Sortierung nach Schweregrad (HIGH zuerst), jeweils innerhalb der Abschnitte.
    - Wiederkehrende Befunde sind bereits in der Engine gruppiert (count/last_seen).
    - Jeder Befund enthält eine konkrete Handlungsempfehlung.
    - --verbose haengt die vollstaendigen Details jedes Befunds an.

    Alle Befunde und die Zusammenfassung gehen nach stdout, damit die
    Einzelaufstellung auch bei getrennten Streams (Pipe/Umleitung) nicht
    verloren geht — nur die Anzahl zu sehen ist nicht hilfreich.
    """
    if not diagnostics:
        click.echo("Keine Diagnosebefunde.")
        return

    formatter = _format_finding_verbose if verbose else _format_finding
    sort_key = lambda d: (  # noqa: E731
        SEVERITY_ORDER.get(d.get('severity', 'low'), 3),
        d.get('type', ''),
    )

    current = sorted((d for d in diagnostics
                      if d.get('status') == 'current'), key=sort_key)
    historical = sorted((d for d in diagnostics
                         if d.get('status') != 'current'), key=sort_key)

    click.echo("-- Aktuelle Probleme " + "-" * 40)
    if current:
        for finding in current:
            for line in formatter(finding):
                click.echo(line)
    else:
        click.echo("Keine aktuellen Probleme im Frischefenster.")

    click.echo("")
    click.echo("-- Historische Befunde " + "-" * 39)
    if historical:
        for finding in historical:
            for line in formatter(finding):
                click.echo(line)
    else:
        click.echo("Keine historische Befunde.")

    counts = _severity_counts(diagnostics)
    status = _status_counts(diagnostics)
    click.echo("")
    click.echo(f"Zusammenfassung: {counts['high']} HIGH, "
               f"{counts['medium']} MEDIUM, {counts['low']} LOW "
               f"· aktuell: {status['current']}, historisch: {status['historical']}")


@main.command()
@click.option('--hours', default=24, show_default=True,
              help='Betrachtungszeitfenster in Stunden')
@click.option('--current-hours', default=1, show_default=True,
              help='Frischefenster (Stunden) für "aktuelle" Befunde')
@click.option('--verbose', is_flag=True,
              help='Vollständige Details je Befund ausgeben')
@click.pass_context
def doctor(ctx: click.Context, hours: int, current_hours: float,
           verbose: bool) -> None:
    """Automatische Fehlerdiagnose (Engine + Konnektivität + Datenbank)."""
    db_path: str = ctx.obj["db"]

    # 1) Konnektivität zu llama-swap (nur lesend)
    click.echo("=== Konnektivität ===")
    from src.collectors.llamaswap_collector import LlamaSwapCollector

    collector = LlamaSwapCollector()
    models = collector.get_models()
    if models:
        loaded = [m.get('id') for m in models
                  if (m.get('status') or {}).get('value') == 'loaded']
        click.echo(f"llama-swap ({collector.base_url}): erreichbar, "
                   f"{len(models)} Modelle, geladen: {loaded or 'keine'}")
    else:
        click.echo(f"llama-swap ({collector.base_url}): NICHT erreichbar "
                   f"oder ohne Modelle", err=True)

    # 2) Datenbank-Status
    init_database(db_path)
    stats = get_db_stats(db_path)
    click.echo("")
    click.echo("=== Datenbank ===")
    click.echo(f"Pfad: {db_path}")
    click.echo(f"Requests: {stats['requests']} "
               f"(neuester: {stats['latest_request_timestamp'] or '–'})")
    click.echo(f"Modelle: {stats['models']}")
    click.echo(f"System-Metriken: {stats['system_metrics']} "
               f"(neueste: {stats['latest_metrics_timestamp'] or '–'})")

    # 3) Diagnose-Engine
    click.echo("")
    click.echo(f"=== Diagnoseergebnisse (letzte {hours}h) ===")
    engine = DiagnosticEngine(current_window_hours=current_hours)
    diagnostics = engine.run_diagnostics(db_path, hours_back=hours)
    _print_diagnostics(diagnostics, verbose=verbose)

    high = [d for d in diagnostics if d.get('severity') == 'high']
    if high:
        # Hinweis nach stdout (nicht stderr), damit Anzahl und Einzelaufstellung
        # zusammen sichtbar bleiben; Exit-Code signalisiert die HIGH-Befunde.
        click.echo(f"{len(high)} Befund(e) mit Schweregrad HIGH "
                   f"(siehe Liste oben, Exit-Code 1).")
        sys.exit(1)


@main.command()
@click.option('--hours', default=24, show_default=True,
              help='Betrachtungszeitfenster in Stunden')
@click.option('--json', 'as_json', is_flag=True, help='JSON-Ausgabe')
@click.pass_context
def report(ctx: click.Context, hours: int, as_json: bool) -> None:
    """Performance-Zusammenfassung."""
    from src.database.schema import get_requests_since

    db_path: str = ctx.obj["db"]
    init_database(db_path)

    requests = get_requests_since(db_path, since_iso(hours), limit=10000)
    stats = get_db_stats(db_path)

    durations = [r['duration_ms'] for r in requests if r.get('duration_ms')]
    tps = [r['tokens_per_second'] for r in requests if r.get('tokens_per_second')]
    errors = [r for r in requests
              if r.get('resp_status_code') and r['resp_status_code'] >= 400]
    input_tokens = sum(r['input_tokens'] or 0 for r in requests)
    output_tokens = sum(r['output_tokens'] or 0 for r in requests)
    cache_tokens = sum(r['cache_tokens'] or 0 for r in requests)

    # Diagnosen mit aufnehmen (HIGH zuerst sortiert)
    diagnostics = DiagnosticEngine().run_diagnostics(db_path, hours_back=hours)
    ordered_diagnostics = sorted(
        diagnostics,
        key=lambda d: SEVERITY_ORDER.get(d.get('severity', 'low'), 3),
    )
    counts = _severity_counts(diagnostics)
    status_counts = _status_counts(diagnostics)

    result: Dict[str, Any] = {
        "zeitfenster_stunden": hours,
        "requests_gesamt_in_db": stats['requests'],
        "requests_im_zeitfenster": len(requests),
        "fehlerhafte_requests": len(errors),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cache_tokens": cache_tokens,
        "durchschnitt_dauer_ms": round(sum(durations) / len(durations), 1) if durations else None,
        "durchschnitt_tokens_pro_sekunde": round(sum(tps) / len(tps), 1) if tps else None,
        "datenbank": stats,
        "diagnostik": {
            "zusammenfassung": {
                "high": counts['high'],
                "medium": counts['medium'],
                "low": counts['low'],
                "aktuell": status_counts['current'],
                "historisch": status_counts['historical'],
            },
            "befunde": ordered_diagnostics,
        },
    }

    if as_json:
        click.echo(json.dumps(result, indent=2, default=str))
        return

    click.echo("=== Performance Report ===")
    click.echo(f"Zeitfenster:        letzte {hours}h")
    click.echo(f"Requests im Fenster: {result['requests_im_zeitfenster']} "
               f"(davon fehlerhaft: {result['fehlerhafte_requests']})")
    click.echo(f"Tokens:             {input_tokens} input / {output_tokens} output "
               f"/ {cache_tokens} cache")
    click.echo(f"Ø Dauer:            {result['durchschnitt_dauer_ms'] or '–'} ms")
    click.echo(f"Ø Tokens/s:         {result['durchschnitt_tokens_pro_sekunde'] or '–'}")
    click.echo(f"Diagnose:           {counts['high']} HIGH, {counts['medium']} MEDIUM, "
                f"{counts['low']} LOW (Details: --json)")
    click.echo(f"Datenbank:          {stats['requests']} Requests, "
               f"{stats['models']} Modelle, {stats['system_metrics']} Messungen")


@main.command('export')
@click.option('--format', 'fmt', type=click.Choice(['json', 'csv']),
              default='json', show_default=True, help='Ausgabeformat')
@click.option('--entity', type=click.Choice(['requests', 'models']),
              default='requests', show_default=True, help='Zu exportierende Daten')
@click.option('--hours', default=None, type=int,
              help='Nur Daten der letzten N Stunden (requests)')
@click.option('--limit', default=1000, show_default=True,
              help='Maximale Anzahl Datensätze')
@click.option('--output', '-o', default=None,
              help='Zieldatei (Standard: stdout)')
@click.pass_context
def export(ctx: click.Context, fmt: str, entity: str, hours: int | None,
           limit: int, output: str | None) -> None:
    """Daten als JSON oder CSV exportieren."""
    db_path: str = ctx.obj["db"]
    init_database(db_path)

    if entity == 'models':
        rows: List[Dict[str, Any]] = get_model_status(db_path)[:limit]
    elif hours is not None:
        rows = export_requests(db_path, since_iso(hours), limit)
    else:
        rows = export_requests(db_path, None, limit)

    if output:
        fh = open(output, 'w', newline='', encoding='utf-8')
    else:
        fh = sys.stdout  # type: ignore[assignment]

    try:
        if fmt == 'json':
            json.dump(rows, fh, indent=2, default=str)
            fh.write('\n')
        else:
            if not rows:
                click.echo("Keine Daten zum Exportieren.", err=True)
                return
            writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
    finally:
        if output:
            fh.close()
            click.echo(f"{len(rows)} Datensätze exportiert nach {output} ({fmt})")


if __name__ == "__main__":
    main()