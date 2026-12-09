<!-- universal-handoff:v1 -->
## Arbeitsübergabe

### Ziel
AI Observatory MVP 0.1 fertigstellen: ressourcenschonende (<1% CPU, <100 MiB RAM) Ueberwachung/Diagnose/Analyse von llama-swap (http://100.119.150.51:8081) mit Telemetry-Collector, SQLite-Persistenz, CLI 'aiobs' und Diagnostic Engine.

### Abnahmekriterium
pytest-Testsuite fuer Collector/Schema gruen; Diagnose-Stubs implementiert; CLI doctor/report/export (CSV/JSON) mit DiagnosticEngine; Retry-Logik im Collector; Integrationstest gegen llama-swap (mock oder real) laeuft.

### Status
in-progress

### Arbeitsstand
Scaffolding abgeschlossen: src/-Paket (8 Dateien, 764 Zeilen) kompiliert fehlerfrei, CLI-Import funktioniert; keine Unit-Tests, Diagnose-Teile Stubs, alles uncommitted. Stand verifiziert 2026-12-09 (vorheriger Handoff: Gemma 4 26B/OpenCode).

### Vorgaben
- AGENTS.md gilt: deutsche Antworten, kleine defensive Schritte, keine grossen Refactorings, keine unrelated Files aendern.
- Keine neuen Dependencies ohne explizite Freigabe.
- Ressourcen-Vorgabe <1% CPU / <100 MiB RAM; Polling-Modell (30s) statt Stream.
- Tests bevorzugt pytest; Python 3.12, uv im Hauptprojekt.

### Dateien und Änderungen
- src/config.py | neu: LLAMASWAP_URL, DATABASE_PATH, POLLING_INTERVAL=30, MAX_REQUESTS=10000, per Env ueberschreibbar.
- src/collectors/llamaswap_collector.py | neu: API-Abfragen /v1/models, /metrics, /api/metrics/activity, /api/metrics/stats (91 Zeilen).
- src/collectors/collector.py | neu: Orchestrierung Datenerfassung + Speicherung (102 Zeilen).
- src/database/schema.py | neu: SQLite-Schema (Requests, Models, System Metrics), CRUD, Indizes (263 Zeilen).
- src/cli/main.py | neu: click-CLI status/live/doctor/report/export (113 Zeilen).
- src/diagnostic/engine.py | neu: Regeln HTTP 4xx/5xx, Requests >10s, Cache-Verluste; Memory/Model-Status Stubs (173 Zeilen).
- src/main.py | neu: Einstiegspunkt (9 Zeilen).
- setup.py + requirements.txt | neu: Paket 'ai-observatory' 0.1.0, Entry point aiobs=src.cli.main:main.
- README.md | geaendert (uncommitted): auf AI-Observatory-MVP ueberschrieben.
- AGENT_HANDOFF.md | neu: diese Uebergabe (ersetzt Vor-Fassung von 2026-12-09).

### Entscheidungen mit Grund
- Entwicklung im Worktree ai-observatory-mvp (Branch ai-observatory-mvp, Base 1269593), nicht auf master; kein Merge.
- SQLite fuer Persistenz: minimaler Overhead, keine zusaetzlichen Services.
- Polling statt Streaming, um CPU-Last <1% zu halten.
- Trennung collectors/database/cli/diagnostic fuer Testbarkeit; Type Hints gemäss Projektregel.

### Prüfungen mit Ergebnis
- pass | git status im Worktree | Branch ai-observatory-mvp; M README.md, untracked AGENT_HANDOFF.md, requirements.txt, setup.py, src/ — kein Commit der MVP-Arbeit.
- pass | python3 -m py_compile src/*.py src/*/*.py | COMPILE_OK fuer alle 8 Dateien.
- pass | python3 -c 'from src.cli.main import main' | Import ok; click und requests im System-Python verfuegbar.
- fail | ls tests/ | keine Unit-Tests fuer src/; nur Alttests des Hauptprojekts (test_action_policy, test_alert_policy, test_monitor_integration).
- fail | setup.py install_requires | enthaelt 'sqlite3' (stdlib, nicht auf PyPI); Subpakete ohne __init__.py (nur Namespace-Import).
- pass | git -C Hauptrepo log | master bei 1269593, 40 Commits vor origin/master; untracked Dateien unrelated, nicht angefasst.

### Quellen und Belege
- AGENTS.md | Projektregeln (Sprache, Arbeitsweise, Constraints).
- src/diagnostic/engine.py | beobachtete Stubs _check_model_status/_check_memory_usage.
- git:1269593 | Base-Commit des Branches ai-observatory-mvp

### Blocker
- llama-swap-Target http://100.119.150.51:8081 ungeprueft | vor Integrationstest Erreichbarkeit mit 'curl -s -m 5 .../v1/models' feststellen, sonst Mock verwenden.

### Nächste Schritte
- Unit-Tests anlegen: tests/test_llamaswap_collector.py (gemockte requests-Antworten) und tests/test_schema.py (temporaere SQLite-DB) in ai-observatory-mvp; Ergebnis: 'python3 -m pytest tests -q' gruen.
- Paketierung reparieren: 'sqlite3' aus setup.py entfernen, __init__.py in src/cli, src/collectors, src/database, src/diagnostic; Ergebnis: 'pip install -e .' laeuft ohne Fehler.
- Diagnose-Stubs implementieren in src/diagnostic/engine.py; Ergebnis: _check_model_status/_check_memory_usage mit Tests gruen.
- CLI vervollstaendigen in src/cli/main.py: export (CSV/JSON), doctor nutzt DiagnosticEngine; Ergebnis: 'aiobs doctor' liefert Diagnosen.
- Retry-Logik fuer API-Timeout/Verbindungsfehler in src/collectors/llamaswap_collector.py; Ergebnis: Test mit Timeout-Mock bestanden.
- Integrationstest gegen (mockte/reale) llama-swap-Instanz; danach MVP-Arbeit im Worktree committen; Ergebnis: Commit auf Branch ai-observatory-mvp.

### Wiederverwendbare Abläufe

### Git-Arbeitsstand
- HEAD 12695934656c8f0d0985f2e1a1f79abdcf921c4e · ai-observatory-mvp
- M | README.md (unstaged Modification)
- ?? | requirements.txt
- ?? | setup.py
- ?? | src/__init__.py
- ?? | src/cli/main.py
- ?? | src/collectors/collector.py
- ?? | src/collectors/llamaswap_collector.py
- ?? | src/config.py
- ?? | src/database/schema.py
- ?? | src/diagnostic/engine.py
- ?? | src/main.py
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
