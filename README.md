# AI Observatory MVP 0.1

Ein performantes, ressourcenschonendes Werkzeug zur Überwachung, Diagnose und Analyse der lokalen KI-Infrastruktur.

## Funktionen

- Telemetry-Erfassung von llama-swap
- Persistente Datenspeicherung
- CLI für Status, Live-Ansicht, Diagnose und Berichte
- Fehlerdiagnose und Performance-Überwachung

## Konfiguration

Zentrale Werte in `src/config.py` (per Umgebungsvariable überschreibbar):

| Variable | Default | Bedeutung |
| --- | --- | --- |
| `LLAMASWAP_URL` | `http://100.119.150.51:8081` | Basis-URL von llama-swap |
| `DATABASE_PATH` | `data/ai_observatory.db` | SQLite-Datenbankpfad |
| `MAX_REQUESTS` | 10000 | Maximum gespeicherter Requests (älteste werden verworfen) |
| `SYSTEM_METRICS_RETENTION_DAYS` | 30 | Aufbewahrungsdauer für System-Metriken in Tagen |
| `DB_BUSY_TIMEOUT_MS` | 10000 | SQLite-Busy-Timeout in ms (puffert kurze Schreibkonflikte ab) |
| `ACTIVITY_LIMIT` | 500 | Max. Requests pro Erhebungszyklus |
| `LLAMASWAP_TIMEOUT` | 10 | HTTP-Timeout pro Anfrage in Sekunden |
| `COLLECTOR_MAX_RETRIES` | 3 | Retries bei Verbindungs-/Timeout-Fehlern |
| `RETRY_BACKOFF_SECONDS` | 1.0 | Backoff-Basis in Sekunden (exponentiell) |

## Deduplizierung

Requests werden über den UNIQUE-Index `(request_id, timestamp)` dedupliziert
(`INSERT OR IGNORE`). Erneutes Polling desselben Requests wird verworfen; ein
nach Serverneustart von llama-swap erneut vergebener `request_id` mit
anderswertigem Zeitstempel bleibt als eigener Datensatz erhalten. Das alte
Schema (`UNIQUE(request_id)`) wird beim Start automatisch und verlustfrei
migriert.

## Retention

- `requests`: älteste Zeilen werden auf `MAX_REQUESTS` begrenzt.
- `system_metrics`: Zeilen älter als `SYSTEM_METRICS_RETENTION_DAYS` Tage
  werden am Ende jedes Erhebungszyklus entfernt.

Beide Bereinigungen laufen automatisch innerhalb von `collect`.

## Automatisierte Erhebung per systemd-Timer

Vorbereitete Units liegen in `deploy/systemd/`:

- `aiobs-collect.service`: ein Erhebungszyklus (`collect`), `Type=oneshot`,
  abgesichert gegen überlappende Läufe mit `flock -n` (Lock unter
  `/run/lock/aiobs-collect.lock`; bei belegtem Lock wird der Lauf übersprungen
  und im Journal mit Exit 1 sichtbar).
- `aiobs-collect.timer`: startet den Service 60 s nach Boot und danach
  minütlich (`OnUnitActiveSec=1min`, `AccuracySec=10s`).

Die Units sind auf den dauerhaften Produktivpfad ausgerichtet:

- `WorkingDirectory=/mnt/ai-bulk/projects/ai-monitor/ai-observatory-mvp`
  (Haupt-Checkout des `ai-monitor`-Repos; aktuell ein Feature-Worktree, der
  Pfad bleibt nach Merge + Entfernen des Worktrees bestehen).
- `Environment=DATABASE_PATH=/mnt/ai-bulk/projects/ai-observatory/ai_observatory.db`
  — expliziter, dauerhafter Datenbankpfad unabhängig vom Checkout
  (`/mnt/ai-bulk/projects` ist benutzereigene, persistente Massenablage).
- `User/Group=macdet`; der flock-Lock unter `/run/lock` ist für `macdet`
  beschreibbar (world-writable, per tmpfiles dauerhaft angelegt), daher ist
  kein `RuntimeDirectory` nötig.

Einrichtung (manuell, der Timer ist bewusst **nicht** vorinstalliert/aktiviert):

```bash
cd /mnt/ai-bulk/projects/ai-monitor/ai-observatory-mvp
sudo cp deploy/systemd/aiobs-collect.service deploy/systemd/aiobs-collect.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now aiobs-collect.timer
```

Kontrolle:

```bash
systemctl list-timers aiobs-collect.timer
journalctl -u aiobs-collect.service -n 20
```

Nach einem Merge des Feature-Worktrees in `master` und Entfernen des
Worktrees ist der Produktivpfad unverändert gültig. Das venv im Produktivpfad
einmalig neu anlegen (alle Laufzeit-Dependencies sind in `pyproject.toml` +
`uv.lock` deklariert):

```bash
cd /mnt/ai-bulk/projects/ai-monitor/ai-observatory-mvp
uv sync
```

Hinweis: Bei anderer Installation Pfade (`WorkingDirectory`, `ExecStart`,
`Environment=DATABASE_PATH`) und Benutzer in der Service-Unit anpassen.

## CLI

```bash
.venv/bin/python -m src.cli.main --db data/ai_observatory.db <command>
```

Im produktiven Betrieb entfällt `--db` zugunsten des expliziten, dauerhaften
Pfads (via `Environment=DATABASE_PATH` in der Service-Unit bzw. manuell):

```bash
.venv/bin/python -m src.cli.main --db /mnt/ai-bulk/projects/ai-observatory/ai_observatory.db <command>
```

Kommandos: `status`, `live`, `collect`, `doctor`, `report`, `export`.

## Tests

```bash
uv run pytest
```

Bekannter Vorbestands-Fehler: `tests/test_monitor_integration.py`
(`monitor.py:52`, `urllib.error.Timeout`) ist ein separates Altproblem aus dem
Mutterprojekt und wird bewusst nicht von den aiobs-Tests abgedeckt.