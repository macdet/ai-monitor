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

## Automatisierte Erhebung per systemd-Timer (User-Units)

Die Units liegen in `deploy/systemd/` und werden als **User-Units** nach
`~/.config/systemd/user/` installiert — **kein sudo nötig**. Der dauerhafte
Betrieb ohne aktiven Login ist durch `Linger=yes` für `macdet` abgesichert
(Prüfung: `loginctl show-user macdet -p Linger`).

- `aiobs-collect.service`: ein Erhebungszyklus (`collect`), `Type=oneshot`,
  abgesichert gegen überlappende Läufe mit `flock -n`. Der Lock liegt im
  User-Runtime-Verzeichnis (`%t` = `/run/user/<uid>/aiobs-collect.lock`,
  benutzereigen, bei Reboot sauber); bei belegtem Lock wird der Lauf
  übersprungen und im Journal mit Exit 1 sichtbar.
- `aiobs-collect.timer`: startet den Service 60 s nach Boot und danach
  minütlich (`OnUnitActiveSec=1min`, `AccuracySec=10s`).

Die Units sind auf den dauerhaften Produktivpfad ausgerichtet:

- `WorkingDirectory=/mnt/ai-bulk/projects/ai-monitor` (Haupt-Checkout des
  `ai-monitor`-Repos auf `master`).
- `Environment=DATABASE_PATH=/mnt/ai-bulk/projects/ai-observatory/ai_observatory.db`
  — expliziter, dauerhafter Datenbankpfad unabhängig vom Checkout
  (`/mnt/ai-bulk/projects` ist benutzereigene, persistente Massenablage).
- Interpreter: isoliertes Venv `/mnt/ai-bulk/projects/ai-observatory/.venv`.
  Der Root-`.venv` des Haupt-Checkouts gehört zum separaten
  `ai-monitor.service` und bleibt unberührt.

Einrichtung (einmalig; Installation + Venv-Anlage):

```bash
cd /mnt/ai-bulk/projects/ai-monitor
install -D -m 644 deploy/systemd/aiobs-collect.service ~/.config/systemd/user/aiobs-collect.service
install -D -m 644 deploy/systemd/aiobs-collect.timer ~/.config/systemd/user/aiobs-collect.timer
UV_PROJECT_ENVIRONMENT=/mnt/ai-bulk/projects/ai-observatory/.venv uv sync --frozen --no-dev
systemctl --user daemon-reload
systemctl --user enable --now aiobs-collect.timer
```

Kontrolle:

```bash
systemctl --user list-timers aiobs-collect.timer
journalctl --user -u aiobs-collect.service -n 20
```

Updates, Rollback und Fehlerdiagnose: siehe `deploy/DEPLOYMENT.md`.

Hinweis: Bei anderer Installation Pfade (`WorkingDirectory`, `ExecStart`,
`Environment=DATABASE_PATH`) und Benutzer in der Service-Unit anpassen.

## CLI

```bash
.venv/bin/python -m src.cli.main --db data/ai_observatory.db <command>
```

Im produktiven Betrieb entfällt `--db` zugunsten des expliziten, dauerhaften
Pfads (via `Environment=DATABASE_PATH` in der Service-Unit bzw. manuell mit
dem isolierten Produktiv-Venv):

```bash
/mnt/ai-bulk/projects/ai-observatory/.venv/bin/python -m src.cli.main --db /mnt/ai-bulk/projects/ai-observatory/ai_observatory.db <command>
```

Kommandos: `status`, `live`, `collect`, `doctor`, `report`, `export`.

## Tests

```bash
uv run pytest
```

Bekannter Vorbestands-Fehler: `tests/test_monitor_integration.py`
(`monitor.py:52`, `urllib.error.Timeout`) ist ein separates Altproblem aus dem
Mutterprojekt und wird bewusst nicht von den aiobs-Tests abgedeckt.