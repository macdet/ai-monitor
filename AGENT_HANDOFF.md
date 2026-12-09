<!-- universal-handoff:v1 -->
## Arbeitsübergabe

### Ziel
AI Observatory MVP fertiggestellt und live verifiziert: ressourcenschonende Ueberwachung/Diagnose/Analyse von llama-swap (http://100.119.150.51:8081) mit Telemetry-Collector, SQLite-Persistenz, CLI 'aiobs' und Diagnostic Engine.

### Abnahmekriterium
Testsuite gruen (61/61), alle Diagnoseregeln implementiert inkl. MODEL_MISMATCH, CLI doctor/report/export getestet, echter Live-Test gegen llama-swap erfolgreich, RAM/CPU gemessen (<100 MiB / <1% CPU), Commit im Feature-Branch, Handoff aktualisiert.

### Status
done

### Arbeitsstand
MVP komplett: 61 Tests gruen, Live-Test gegen llama-swap erfolgreich (100 Requests, 8 Modelle), doctor meldet echte Befunde (Exit 1 bei HIGH), Messung: 30 MiB Peak-RSS, 0.075 s CPU pro Collect-Zyklus. Commit 698ae8e auf Branch ai-observatory-mvp.

### Vorgaben
- AGENTS.md gilt: deutsche Antworten, kleine defensive Schritte, keine unrelated Files aendern.
- Keine neue Production-Dependency (nur requests + click; sqlite3 ist Stdlib).
- Ressourcen-Vorgabe <1% CPU / <100 MiB RAM erfuellt (gemessen 30 MiB / 0.075 s CPU).
- Kein Merge nach master, kein Dienstneustart; master bleibt unangetastet.

### Dateien und Änderungen
- src/collectors/llamaswap_collector.py | Retry-Logik (Backoff), Timeouts, Prometheus-Parsing mit Label-Stripping und Mittelung.
- src/database/schema.py | Dedup via request_id/model_id UNIQUE + INSERT OR REPLACE, get_requests_since, prune_requests, export_requests, datetime-Bug behoben.
- src/diagnostic/engine.py | alle Regeln implementiert: http_error, slow_request, cache_loss, model_status, memory_usage (RAM/VRAM), model_mismatch.
- src/cli/main.py | status, live, collect, doctor (Exit 1 bei HIGH), report (--json), export (json/csv, --entity, --hours, --output).
- src/collectors/collector.py | injizierbarer Collector, Pruning via MAX_REQUESTS.
- tests/test_aiobs_collector.py | neu: Retry/Timeout/Dedup-Parsing-Tests.
- tests/test_aiobs_schema.py | neu: Schema, Dedup, Pruning, Export, Stats (17 Tests).
- tests/test_aiobs_diagnostic.py | neu: alle Diagnoseregeln inkl. MODEL_MISMATCH und Zeitfenster.
- tests/test_aiobs_cli.py | neu: alle CLI-Kommandos mit gemocktem Collector.
- setup.py + requirements.txt | sqlite3/pydantic entfernt, kompiliert fehlerfrei.
- docs/bugreport-handoff-skill-2026-12-09.md | neu: Fehlerbericht zum handoff.py-write-Bug mit Workaround.
- README.md | auf AI-Observatory-MVP aktualisiert.

### Entscheidungen mit Grund
- Deduplizierung in der DB-Schicht (UNIQUE + INSERT OR REPLACE) statt Im-Memory-Tracking: robust bei Neustarts.
- Retries nur bei ConnectionError/Timeout, nicht bei HTTP 4xx/5xx; exponentieller Backoff 1s*2^(n-1).
- Prometheus-Labels werden gemappt (cpu pro Core gemittelt), damit Metriken skalar in SQLite passen.
- Diagnose liest Zeitfenster via get_requests_since statt festem Limit; Schwellwerte im Konstruktor konfigurierbar.
- Skill-Bug-Workaround: handoff.py unverändert gelassen, Block ggf. per render() manuell erzeugt; Fehlerbericht separat.

### Prüfungen mit Ergebnis
- pass | pytest tests/test_aiobs_*.py | 61 passed in 0.13s (Collector, Schema, Diagnose, CLI).
- pass | aiobs collect gegen Live-Instanz | 100 Requests, 8 Modelle, 1 System-Messung gespeichert.
- pass | aiobs status/live/report/export | korrekte Ausgaben, CSV+JSON-Export verifiziert.
- pass | aiobs doctor | echte Befunde erkannt (5 HIGH inkl. VRAM 100%), Exit-Code 1 korrekt.
- pass | RAM/CPU-Messung Collect-Zyklus | 30.0 MiB Peak-RSS, 0.075 s CPU, Wandzeit 0.08 s.
- pass | handoff.py validate + resume | v1-Block valide und lesbar.
- fail | pytest tests/test_monitor_integration.py | 4 Fehler wegen vorbestehendem Bug monitor.py (urllib.error.Timeout existiert nicht); nicht MVP-relevant, unveraendert gelassen.

### Quellen und Belege
- git:698ae8e | MVP-Commit auf Branch ai-observatory-mvp (21 Dateien, 2255 Einfuegungen).
- docs/bugreport-handoff-skill-2026-12-09.md | Fehlerbericht handoff.py write bei unstaged Changes.
- tests/test_aiobs_schema.py | Nachweis Dedup-/Pruning-/Export-Logik der SQLite-Schicht.
- tests/test_aiobs_diagnostic.py | Nachweis MODEL_MISMATCH-, Speicher- und Zeitfenster-Logik.

### Blocker

### Nächste Schritte
- Branch ai-observatory-mvp nach Review nach master mergen (nicht automatisch, master ist 40 Commits vor origin/master).
- Optional: systemd-Timer oder Cron fuer regularmaessigen 'aiobs collect' einrichten.
- Optional: vorbestehenden Bug in monitor.py (urllib.error.Timeout) separat fixen.

### Wiederverwendbare Abläufe
- Prometheus-Textmeter -> dict mit Label-Stripping und Mittelung (llamaswap_collector.py).
- Muster: injizierbarer Collector + CliRunner-Tests mit gepatchten Klassen fuer HTTP-CLI-Tests.
- Messskript fuer Peak-RSS/CPU eines Subprozesses via resource.getrusage(RUSAGE_CHILDREN).

### Git-Arbeitsstand
- HEAD 698ae8e784f5b97a170408c8353f8741c27a0292 · ai-observatory-mvp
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
