<!-- universal-handoff:v1 -->
## Arbeitsübergabe

### Ziel
AI Observatory Diagnosequalität verbessert: Doctor zeigt alle Befunde einzeln auf stdout, slow_request/cache_loss/model_status bewertet kontextbewusst und ohne Fehlalarme bei normalen llama-swap-Modellentladungen; Diagnosen im JSON-Report.

### Abnahmekriterium
Testsuite gruen (75/75), Doctor-Einzelaufstellung verifiziert (HIGH zuerst, Anzahl pro Stufe auf stdout), Dedup ueber zwei collect-Laeufe live bestaetigt, report --json enthaelt Diagnostik, Commit im Feature-Branch, Handoff aktualisiert.

### Status
done

### Arbeitsstand
Alle vier Aufgaben erfuellt: (1) Doctor-Ausgabe repariert - Einzelaufstellung und HIGH-Zusammenfassung beide auf stdout, nach Schweregrad sortiert; (2) slow_request nur bei echtem Overhead ueber erwarteter Rechenzeit (input/pps + output/tps, live 48/48 verifiziert); (3) cache_loss nur bei Sitzungsfortsetzung desselben Modells >=500 Input-Tokens; model_status wertet 'unloaded' nicht mehr; (4) ACTIVITY_LIMIT=500 (limit=1000 liefert serverseitig 0). Commit e995560.

### Vorgaben
- AGENTS.md gilt: deutsche Antworten, kleine defensive Schritte, keine unrelated Files aendern.
- Kein Merge nach master, kein Dienstneustart, handoff.py-Skill-Script nicht geaendert.
- Normale llama-swap-Modellentladungen sind kein Fehler; Cache-Verluste nur bei vergleichbaren Anfragen derselben Sitzung.
- Keine neuen Dependencies; data/ (Nutzer-DB) nicht committen, jetzt via .gitignore ausgeschlossen.

### Dateien und Änderungen
- src/diagnostic/engine.py | slow_request: _expected_compute_ms aus Token-Raten, Befund nur bei Dauer > erwartet*1.25+5000ms; cache_loss sitzungsbasiert; model_status: 'unloaded' kein Befund.
- src/cli/main.py | _print_diagnostics mit stdout-Zusammenfassung pro Schweregrad; doctor-High-Hinweis auf stdout; report --json mit diagnostik.befunde + zusammenfassung, Textreport mit Diagnose-Zeile.
- src/config.py + src/collectors/llamaswap_collector.py | ACTIVITY_LIMIT=500 als Default fuer get_activity (API liefert ohne Parameter nur 25, limit=1000 -> 0).
- tests/test_aiobs_diagnostic.py | neue Semantik: kontextbewusste slow_request-Tests, sitzungsbasierter cache_loss, unloaded-Test ersetzt.
- tests/test_aiobs_cli.py | Regressionstests: Doctor-Einzelaufstellung mit Anzahl pro Stufe, report --json Diagnostik, Textreport-Diagnose.
- tests/test_aiobs_collector.py | Activity-Limit-Defaults + Dedup ueber zwei collect-Laeufe (Ueberlappung und identische Laeufe).
- .gitignore | data/ ergaenzt (Nutzer-DB nicht versionieren).

### Entscheidungen mit Grund
- Token-Semantik live verifiziert: input/pps*1000 + output/tps*1000 ~= duration_ms (48/48); input_tokens sind die nicht-gecachten Tokens.
- slow_request-Befund nur bei echtem Overhead: reine Token-Volumen-Erklaerung unterdrueckt den Befund (Fehlalarme 2290/2265 entfielen).
- Sitzungs-Naeherung fuer cache_loss, da keine Sitzungs-ID in den Rohdaten existiert: 'zuletzt aktive Cache-Tokens pro Modell'.
- 'unloaded' ist normales Idle-Verhalten von llama-swap: nur 'error' (high) und unerwartete Statuswerte (medium) werden bewertet.
- ACTIVITY_LIMIT=500 defensiv gewaehlt: limit=1000 liefert serverseitig 0 Requests.

### Prüfungen mit Ergebnis
- pass | pytest tests/test_aiobs_*.py | 75 passed in 0.16s.
- pass | doctor gegen Nutzer-DB (Reproduktionsfall) | Einzelaufstellung auf stdout, HIGH zuerst, 'Zusammenfassung: 4 HIGH, 8 MEDIUM, 0 LOW', Exit-Code 1.
- pass | report --json | diagnostik.zusammenfassung high=4 medium=8, befunde sortiert (http_error/slow_request zuerst).
- pass | collect mit ACTIVITY_LIMIT=500 live | 500 Requests, 8 Modelle gespeichert, 0.08s Wandzeit.
- pass | Dedup live | zweiter collect-Lauf: weiter 500 Requests, nur 1 echte neue Anfrage (501 gesamt).
- fail | pytest tests/test_monitor_integration.py | 4 Fehler wegen vorbestehendem Bug monitor.py:52 (urllib.error.Timeout); nicht MVP-relevant, unveraendert gelassen.

### Quellen und Belege
- git:e995560 | Diagnosequalitaets-Commit auf Branch ai-observatory-mvp (8 Dateien, +465/-59).
- tests/test_aiobs_cli.py | Doctor-Regression: test_high_findings_listed_individually_with_summary.
- tests/test_aiobs_collector.py | Dedup-Regression: TestDedupAcrossCollectRuns.
- tests/test_aiobs_diagnostic.py | Nachweis kontextbewusste slow_request- und sitzungsbasierter cache_loss-Logik.

### Blocker

### Nächste Schritte
- Branch ai-observatory-mvp nach Review nach master mergen (nicht automatisch, master ist 40 Commits vor origin/master).
- Optional: systemd-Timer fuer regelmaessigen 'aiobs collect' einrichten.
- Optional: vorbestehenden Bug in monitor.py (urllib.error.Timeout) separat fixen.
- Optional: Diagnose-Schwellwerte bei Bedarf anhand der Live-Daten (8 HIGH bei 500 Requests) nachkalibrieren.

### Wiederverwendbare Abläufe
- Muster: erwartete Rechenzeit aus beobachteten Token-Raten ableiten und nur echten Overhead melden (engine.py _expected_compute_ms).
- Muster: JSON-Entwurf (draft -> modify -> stdin an write) fuer deterministische Handoff-Updates ohne Skill-Aenderung.
- API-Limit-Verifikation vor Default-Wahl: limit-Parameter stufenweise gegen Live-Instanz testen (25/500/1000-Verhalten).

### Git-Arbeitsstand
- HEAD e995560fdd88d1fd503c2dfd20f5c21aefc2b82f · ai-observatory-mvp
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
