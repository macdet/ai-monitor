<!-- universal-handoff:v1 -->
## Arbeitsübergabe

### Ziel
AI Observatory: VRAM-Messwerte gegen rocm-smi verifiziert und korrigiert, Diagnose trennt aktuelle/historische Befunde, MODEL_MISMATCH-Fehlalarme beseitigt, wiederkehrende Befunde gruppiert, Doctor kompakt mit Handlungsempfehlungen (--verbose fuer Details).

### Abnahmekriterium
Testsuite gruen (72/72 aiobs-Tests), VRAM-Werte live gegen rocm-smi bestaetigt, Doctor-Kompaktmodus + --verbose live verifiziert, gpt-6.2-sol-Fehlalarm entfaellt, Commit im Feature-Branch, Handoff aktualisiert. Kein Merge nach master.

### Status
done

### Arbeitsstand
Alle fünf Aufgaben erfuellt: VRAM-Parser-Fix (Label-Werte mit Leerzeichen -> Parser _parse_prom_line), Befund-Gruppierung, current/historical-Trennung, MODEL_MISMATCH nur bei erfolgreichen Requests, Doctor-Kompaktmodus mit Empfehlungen. 72 Tests gruen, Live-Test bestanden, Commit 05dc638.

### Vorgaben
- AGENTS.md gilt: deutsche Antworten, kleine defensive Schritte, keine unrelated Files aendern.
- Kein Merge nach master, kein Dienstneustart, handoff.py-Skill-Script nicht geaendert.
- Keine neuen Dependencies; data/ (Nutzer-DB) nicht committen.
- tests/test_monitor_integration.py bleibt unveraendert (vorbestehender Bug monitor.py:52).

### Dateien und Änderungen
- src/collectors/llamaswap_collector.py | _parse_prom_line: Regex + quote-/escape-bewusstes Schliessen des Label-Blocks; get_system_metrics nutzt ihn (Fix: GPU-Metriken waren konstant 31).
- src/diagnostic/engine.py | Gruppierung wiederkehrender Befunde, status current/historical (_mark_status, current_window_hours), model_mismatch nur bei Status < 400, ACTION_HINTS je Befundtyp, 4xx-Hinweis von 404 getrennt.
- src/cli/main.py | Doctor: Abschnitte 'Aktuelle Probleme'/'Historische Befunde', Empfehlung je Befund, --verbose fuer volle Details, --current-hours; Report-JSON-Zusammenfassung um aktuell/historisch erweitert.
- tests/test_aiobs_diagnostic.py | Neue Tests: Gruppierung pro Modell, current/historical, Mismatch-Regression (404 zaehlt nicht), Empfehlungen, Frischefenster konfigurierbar.
- tests/test_aiobs_cli.py | Doctor-Formattests (Abschnitte, Empfehlung, --verbose-Details), Report-JSON mit aktuell/historisch.

### Entscheidungen mit Grund
- VRAM-Bug-Ursache: Prometheus-Label-Werte mit Leerzeichen; naive split() in get_system_metrics lieferte '31' -> alle GPU-Metriken in DB falsch (31) und VRAM-100%-Fehlalarme.
- MODEL_MISMATCH-Fehlalarm-Ursache: gpt-6.2-sol hatte 6x404 (Client-Tippfehler), die bereits http_error abdecken; Mismatch zaehlt jetzt nur erfolgreiche Requests.
- Nicht parsebare/fehlende Zeitstempel gelten als 'historical', damit unbekannte Daten fälschlich als aktuell gelten.
- Model-Status-Befunde sind immer 'current' (aktueller Zustand); memory_usage folgt dem Frische-Stempel der Messung.
- example_request_ids in DB-Reihenfolge (neuester zuerst), max. 5 IDs.

### Prüfungen mit Ergebnis
- pass | pytest tests/test_aiobs_diagnostic.py tests/test_aiobs_cli.py tests/test_aiobs_collector.py | 72 passed.
- pass | pytest tests/ | 98 passed, 4 failed nur in test_monitor_integration.py (vorbestehender Bug monitor.py:52, bewusst nicht geaendert).
- pass | collect live | GPU-Werte jetzt echt: 22785556480/25753026560 Bytes (88.5%), deckt sich mit rocm-smi (25753026560 gesamt).
- pass | doctor live | Aktuelle/Historisch getrennt (7 aktuell, 2 historisch), Empfehlungen sichtbar, VRAM-Befund 88.5% (medium), kein MODEL_MISMATCH fuer gpt-6.2-sol, Exit 1 wegen 3 HIGH.
- pass | doctor --verbose live | Detailzeilen (count/example_request_ids/Status) appended.
- pass | report --json live | zusammenfassung: high=3 medium=5 low=1, aktuell=7 historisch=2.

### Quellen und Belege
- git:05dc638 | Commit auf Branch ai-observatory-mvp (5 Dateien, +587/-102).
- data/ai_observatory.db | system_metrics-Zeile 2026-12-09T19:43:39Z: gpu_used=22785556480, gpu_total=25753026560 (vorher 31).
- tests/test_aiobs_diagnostic.py | TestModelMismatch::test_failed_requests_do_not_count_as_mismatch (gpt-6.2-sol-Regression).
- tests/test_aiobs_cli.py | TestDoctor::test_compact_output_separates_current_and_historical + test_verbose_shows_finding_details.

### Blocker

### Nächste Schritte
- Branch ai-observatory-mvp nach Review nach master mergen (nicht automatisch; Auftraggeber hat explizit 'kein Merge' verlangt).
- Optional: alte fehlerhafte GPU-Metrik-Zeilen (Wert 31) in data/ai_observatory.db bereinigen oder per collect neu anreichern lassen.
- Optional: systemd-Timer fuer regelmaessigen 'aiobs collect' einrichten.
- Optional: vorbestehenden Bug in monitor.py:52 (urllib.error.Timeout) separat fixen.

### Wiederverwendbare Abläufe
- Muster: externe Rohwerte immer gegen eine zweite Quelle verifizieren (rocm-smi vs. DB) - hat den konstanten '31'-Parser-Fehler aufgedeckt.
- Muster: Prometheus-Textformat nie per split() parsen, sondern quote-bewusst (Labels duerfen Leerzeichen enthalten).
- Muster: Fehlalarm-Analyse vor Regel-Aenderung: pruefen, ob ein andere Regel denselben Fall bereits abdeckt (404 -> http_error).
- Muster: JSON-Entwurf (draft -> modify -> stdin an write) fuer deterministische Handoff-Updates.

### Git-Arbeitsstand
- HEAD 05dc638906bb4fa65407057557147f63b33ea89b · ai-observatory-mvp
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
