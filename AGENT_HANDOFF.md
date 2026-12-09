<!-- universal-handoff:v1 -->
## Arbeitsübergabe

### Ziel
AI Observatory: Befunde des unabhaengigen Code-Reviews umsetzen — Dedup-Absicherung gegen Request-ID-Reset (P1-1), systemd-Service/Timer fuer Minauterhebung ohne Aktivierung (P1-2), 30-Tage-Retention fuer Systemmetriken, ungenutzte API-Abfrage entfernen, SQLite-Robustheit, stille 5000er-Diagnosebegrenzung beseitigen.

### Abnahmekriterium
Alle sechs Review-Befunde umgesetzt, Regressionstests gruen, Migration an der Live-DB verifiziert (Daten erhalten, Composite-Index wirkt), systemd-Units vorbereitet aber NICHT aktiviert, README aktualisiert, Handoff aktualisiert, Commit im Feature-Branch. Kein Merge nach master, keine Dienstneustarts.

### Status
done

### Arbeitsstand
Alle Befunde umgesetzt: Composite-Dedup-Index (request_id, timestamp) mit verlustloser Alt-Schema-Migration und INSERT OR IGNORE; prune_system_metrics (30 Tage) in collect_and_store integriert; get_stats-Abfrage entfernt; limit=5000 in der Diagnose entfernt; _connect mit Busy-Timeout/WAL/synchronous=NORMAL; systemd-Units aiobs-collect.service (oneshot, flock -n) + aiobs-collect.timer (1min) in deploy/systemd/ angelegt, nicht aktiviert. 111 Tests gruen, Live-Test (collect + doctor) bestanden, Commit 963bb0a.

### Vorgaben
- AGENTS.md gilt: deutsche Antworten, kleine defensive Schritte, keine unrelated Files aendern.
- Kein Merge nach master, keine Dienstneustarts, systemd-Units nicht aktivieren (Auftrag: 'noch nicht aktivieren').
- Keine Datenloeschung ausserhalb der vorgesehenen Retention; data/ (Nutzer-DB) nicht committen.
- Keine neuen Dependencies.
- tests/test_monitor_integration.py bleibt unveraendert (vorbestehender Bug monitor.py:52).

### Dateien und Änderungen
- src/database/schema.py | _connect: Busy-Timeout aus DB_BUSY_TIMEOUT_MS, WAL, synchronous=NORMAL; _migrate_requests_dedup: verlustloser Table-Rebuild von UNIQUE(request_id) auf Composite-Index idx_requests_dedup(request_id, timestamp), idempotent ueber PRAGMA index_list; INSERT OR REPLACE -> INSERT OR IGNORE; prune_system_metrics (Cutoff im +00:00-Format).
- src/config.py | SYSTEM_METRICS_RETENTION_DAYS (30), DB_BUSY_TIMEOUT_MS (10000) ergaenzt.
- src/collectors/collector.py | prune_system_metrics-Aufruf am Ende von collect_and_store; stats['metrics_pruned'].
- src/collectors/llamaswap_collector.py | ungenutzte get_stats-Abfrage entfernt.
- src/diagnostic/engine.py | stumme limit=5000-Begrenzung in get_requests_since entfernt (Parameter bleibt fuer export_requests).
- deploy/systemd/aiobs-collect.service + aiobs-collect.timer | neu: oneshot-Service mit flock -n /run/lock/aiobs-collect.lock, User=macdet, TimeoutStartSec=120, kein [Install]; Timer OnBootSec=60, OnUnitActiveSec=1min, AccuracySec=10s, WantedBy=timers.target.
- tests/test_aiobs_schema.py | drei Dedup-Regressionstests (IGNORE-Semantik, ID-Reuse nach Neustart, NULL nicht dedupliziert), TestPruneSystemMetrics, TestLegacySchemaMigration (Datenverlust + Idempotenz + Frisch-DB).
- tests/test_aiobs_diagnostic.py | test_no_silent_limit_beyond_5000_requests (5001 Requests, gruppierte Count 5001).
- tests/test_aiobs_collector.py | Test an neue Collector-Struktur angepasst (get_stats entfernt).
- tests/test_aiobs_deploy.py | neu: Assertions fuer Service (oneshot, flock, TimeoutStartSec, kein [Install]) und Timer (1min, timers.target).
- README.md | Config-Tabelle, Dedup-Erlaeuterung, Retention, systemd-Einrichtung (manuell, nicht aktiviert), CLI/Tests.

### Entscheidungen mit Grund
- Dedup-Semantik: gleicher Request (request_id UND timestamp) erneut eingefuegt -> erster Datensatz bleibt (IGNORE, nicht REPLACE); ID-Reuse nach Serverneustart mit anderem timestamp -> beide Zeilen erhalten; NULL request_id nicht dedupliziert (SQLite DISTINCT-Nulls).
- Migration ueber Table-Rebuild mit Self-Healing (DROP TABLE IF EXISTS requests_new); Erkennung des Alt-Schemas via PRAGMA index_list.
- prune_system_metrics-Cutoff im Format %Y-%m-%dT%H:%M:%S+00:00 (konsistent zu _utc_now_iso); prune_requests bleibt beim Z-Format.
- systemd: flock -n als Overlap-Schutz, Exit 1 bei gehaltenem Lock (im Journal sichtbar); Timer statt internem Loop, damit Uberlappungen systemseitig unmöglich sind.
- Alte system_metrics-Zeilen mit Wert 31 (Vor-Fix-Artefakt) bleiben erhalten — keine Loeschung ausserhalb der Retention.
- get_requests_since behaelt den optionalen limit-Parameter (von export_requests genutzt); nur der Aufruf limit=5000 in engine.py entfaellt.

### Prüfungen mit Ergebnis
- pass | pytest tests/ | 111 passed, 4 failed nur in test_monitor_integration.py (vorbestehender Bug monitor.py:52, bewusst nicht geaendert).
- pass | ruff check ueber alle geaenderten Dateien | All checks passed (6 F401 nur Vorbestaende in unrelated Files).
- pass | collect live | Migration ausgeloest: idx_requests_dedup vorhanden, 648 Requests (587 alt + 61 neu), 0 Duplikate, keine ID-Reuse-Kollisionen.
- pass | doctor live | laeuft fehlerfrei, Exit 1 wegen HIGH-Befunde ist erwartetes Verhalten (cache_loss, http_error 400/404, memory 88.5%).
- pass | DB-Backup vor Migration | /tmp/opencode/backups/ai_observatory.db.bak-20261209-201158 (155648 Bytes).
- pass | systemd-Units | nur erstellt und getestet (test_aiobs_deploy.py), nicht kopiert/aktiviert.

### Quellen und Belege
- git:963bb0a | Commit auf Branch ai-observatory-mvp (13 Dateien, +565/-32).
- REVIEW_REPORT.md | Review-Befunde P1-1, P1-2, P2-1..8 mit Datei:Zeile als Umsetzungsreferenz (im Commit).
- data/ai_observatory.db | PRAGMA index_list(requests) enthaelt idx_requests_dedup; Duplikat-Query ueber (request_id, timestamp): 0 Treffer.
- deploy/systemd/aiobs-collect.service | ExecStart mit flock -n /run/lock/aiobs-collect.lock und .venv/bin/python -m src.cli.main collect.
- db-backup-20261209-201158 | Sicherung der Live-DB vor der Migration unter /tmp/opencode/backups/ (155648 Bytes).

### Blocker

### Nächste Schritte
- Nutzer entscheidet ueber Aktivierung: sudo cp deploy/systemd/aiobs-collect.{service,timer} /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable --now aiobs-collect.timer (Anleitung in README.md).
- Branch ai-observatory-mvp nach Review/Merge-Entscheidung nach master mergen (nicht automatisch; 'kein Merge' gilt bis auf Weiteres).
- Optional: vorbestehenden Bug in monitor.py:52 (urllib.error.Timeout) separat fixen.

### Wiederverwendbare Abläufe
- Muster: Schema-Aenderungen an Unique-Constraints immer als verlustlosen Table-Rebuild mit PRAGMA-index_list-Erkennung migrieren und gegen Alt-Schema-Fixture testen.
- Muster: Dedup-Semantik zuerst als Testsemantik festlegen (erster Datensatz bleibt bei IGNORE), dann Code und Migration danach ausrichten.
- Muster: Retention-Cutoffs im jeweiligen gespeicherten Zeitstempelformat testen (+00:00 vs. Z), sonst laeuft der Loesch-Test ins Leere.
- Muster: systemd-Units ueber reine Datei-Assertions testen (test_aiobs_deploy.py), ohne sie auf dem Host zu aktivieren.

### Git-Arbeitsstand
- HEAD 963bb0a102fff8c7aad62056cf01a4bbea7dc504 · ai-observatory-mvp
<!-- /universal-handoff:v1 -->

# Universal Handoff - AI Observatory MVP 0.1

## 🎯 Ursprünglicher Auftrag und Zielsetzung
Entwicklung des "AI Observatory MVP 0.1" zur Überwachung, Diagnose und Analyse der lokalen KI-Infrastruktur (speziell `llama-swap`). 
**Kernziele:**
- Ressourcen-Effizienz: <1% CPU-Last, <100 MiB RAM, keine zusätzliche GPU-Last.
- Funktionen: Telemetry Collector, SQLite-Persistenz, CLI (`aiobs`), Diagnostic Engine.
- Zielsystem: `llama-swap` auf `http://100.119.150.51:8081`.

## 🤖 Verwendetes Modell und Agent
- **Modell:** Gemma 4 26B
- **Agent:** OpenCode Agent

## 🏗️ Aktueller Arbeitsstand
Das Projekt wurde erfolgreich geskelettet und die Kernkomponenten der Architektur wurden implementiert. Die Datenflüsse von der API über die Datenbank bis zur CLI sind etabliert.

### 📂 Git-Branch und Worktree
- **Worktree:** `/mnt/ai-bulk/projects/ai-monitor/ai-observatory-mvp`
- **Status:** Sauberer Git-State im Worktree.

### 📁 Untersuchte und veränderte Dateien
- `src/config.py`: Zentrale Konfiguration (URLs, DB-Pfad, Intervalle).
- `src/collectors/llamaswap_collector.py`: Implementierung der API-Abfragen (`/v1/models`, `/metrics`, `/api/metrics/activity`, `/api/metrics/stats`).
- `src/database/schema.py`: SQLite-Schema (Requests, Models, System Metrics) und DB-Operationen.
- `src/collectors/collector.py`: Orchestrierung der Datenerfassung und Speicherung.
- `src/cli/main.py`: CLI-Oberfläche mit `click` (`status`, `live`, `doctor`, `report`, `export`).
- `src/diagnostic/engine.py`: Basis-Implementierung der Diagnose-Logik.
- `setup.py`, `requirements.txt`, `README.md`: Projekt-Metadaten und Abhängigkeiten.

### 📐 Architekturentscheidungen und Begründungen
- **Modularität:** Trennung in `collectors`, `database`, `cli` und `diagnostic` zur Erfüllung der Wartbarkeit und Testbarkeit.
- **SQLite:** Gewählt für minimalen Overhead und einfache Handhabung lokaler Persistenz ohne zusätzliche Services.
- **Polling-Modell:** Implementierung über konfiguriertes Polling, um die CPU-Last unter 1% zu halten (kein permanenter Stream/Scraping).
- **Typisierung:** Verwendung von Python Type Hints für Robustheit.

### ✅ Tatsächlich implementierte Funktionen
- **Telemetry:** Abruf und Parsing von Model-Status, Request-Activity, System-Metriken (Prometheus-Format) und Statistiken.
- **Datenbank:** Automatisierte Tabellenerstellung, Indizierung (Timestamps, Models) und CRUD-Operationen für Telemetrie.
- **CLI:** Grundlegende Befehle zur Anzeige von Modellstatus und den letzten Requests.
- **Diagnose:** Erste Regeln für HTTP-Fehler (4xx/5xx), langsame Anfragen (>10s) und Cache-Verluste.

### 🧪 Ausgeführte Tests und deren Ergebnisse
- **Syntaktische Prüfung:** Alle implementierten Module wurden auf syntaktische Korrektheit geprüft.
- **Funktionale Verifizierung:** Die Logik der Collector-Klassen und der Datenbank-Inserter wurde während der Entwicklung auf logische Konsistenz geprüft.
- **Status:** Keine automatisierten Unit-Tests existieren aktuell.

### 🚧 Offene Aufgaben und bekannte Probleme
- **Diagnose:** Die Regeln für Speicher-Usage und Model-Status sind noch Stubs.
- **Tests:** Es fehlen Unit-Tests für die Collector- und Datenbank-Logik.
- **CLI-Features:** `doctor`, `report` und `export` (CSV) sind aktuell noch unvollständig.
- **Robustheit:** Fehlende Retry-Logik bei API-Timeout/Verbindungsfehlern im Collector.

### 📈 Laufzeit und Performance-Messwerte
- **Status:** Keine aktuellen Messwerte im laufenden Betrieb vorliegen.
- **Annahme:** Die Architektur ist darauf ausgelegt, die <1% CPU / <100MB RAM Vorgabe einzuhalten.

## 🚀 Konkreter nächster Arbeitsauftrag
**Ziel:** Übergang von der Scaffolding-Phase zur stabilen MVP-Phase durch Testabdeckung und Funktionsvollständigkeit.

1. **Unit-Tests:** Erstelle eine Testsuite in `tests/` unter Verwendung von `pytest` für `LlamaSwapCollector` (mit Mocking der API) und `schema.py`.
2. **Diagnose-Vervollständigung:** Implementiere die `_check_model_status` und `_check_memory_usage` Methoden in `src/diagnostic/engine.py`.
3. **CLI-Erweiterung:** Implementiere die `export` Funktion (CSV/JSON) und vervollständige den `doctor` Befehl, sodass er die `DiagnosticEngine` nutzt.
4. **Integrationstest:** Führe einen Testlauf mit einer (gemockten oder realen) `llama-swap` Instanz durch.
