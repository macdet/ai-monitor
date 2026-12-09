<!-- universal-handoff:v1 -->
## Arbeitsübergabe

### Ziel
Produktiven Merge vorbereiten: systemd-Units auf dauerhaften Installationspfad (Haupt-Checkout nach Merge) ausrichten, flock-Berechtigung pruefen (/run/lock beschreibbar -> kein RuntimeDirectory noetig), expliziten dauerhaften DB-Pfad festlegen, DB verlustlos an den dauerhaften Pfad ueberfuehren, systemd-analyze verify + Regressionstests, Duplikatfreiheit bei wiederholten Collects sicherstellen, Handoff aktualisieren und committen.

### Abnahmekriterium
Units zeigen auf dauerhafte Pfade und bestehen systemd-analyze verify (Exit 0); dauerhafte DB /mnt/ai-bulk/projects/ai-observatory/ai_observatory.db existiert und ist verlustlos verifiziert (Zeilenanzahl, integrity_check, Dedup-Index); wiederholte Collects erzeugen 0 Duplikate; pytest 111 passed (nur Vorbestands-Fehler); Handoff aktualisiert und committet auf Branch ai-observatory-mvp. Kein Merge, keine Dienstaktivierung.

### Status
done

### Arbeitsstand
Units auf dauerhafte Pfade ausgerichtet (Environment=DATABASE_PATH=/mnt/ai-bulk/projects/ai-observatory/ai_observatory.db, flock bleibt unter /run/lock, Schreibrecht verifiziert). Dauerhafte DB per sqlite3 .backup verlustlos erstellt und verifiziert; click>=8.1 in pyproject.toml/uv.lock deklariert. systemd-analyze verify Exit 0; pytest 111 passed (nur Vorbestands-Fails); Live-Test: collect 672->694->694, 0 Duplikate, exakter Service-Kommandoaufruf Exit 0, doctor sauber.

### Vorgaben
- Kein Merge nach master, keine Dienstaktivierung oder -neustarts (Auftrag: nur Merge-Vorbereitung).
- Keine Datenloeschung ausserhalb der Retention; Quell-DB data/ai_observatory.db bleibt unveraendert.
- click ist bestehende CLI-Laufzeit-Abhaengigkeit und wird in pyproject.toml/uv.lock deklariert (nicht neu erfunden); Regel 'keine neuen Dependencies' bleibt fuer tatsaechlich neue Bibliotheken gueltig.
- tests/test_monitor_integration.py bleibt unveraendert (vorbestehender Bug monitor.py:52).

### Dateien und Änderungen
- deploy/systemd/aiobs-collect.service | Environment=DATABASE_PATH=/mnt/ai-bulk/projects/ai-observatory/ai_observatory.db (expliziter dauerhafter DB-Pfad); Kommentare: dauerhafter Pfad = Haupt-Checkout, /run/lock beschreibbar (kein RuntimeDirectory noetig), uv-sync-Hinweis nach Merge.
- pyproject.toml | click>=8.1 in dependencies ergaenzt.
- uv.lock | per uv lock aktualisiert (Added click v8.5.1).
- README.md | Produktionseinrichtung ergaenzt: dauerhafter DB-Pfad, Unit-Ausrichtung, venv-Neuanlage nach Merge (uv sync), produktiver CLI-Aufruf mit --db.

### Entscheidungen mit Grund
- Dauerhafter DB-Pfad /mnt/ai-bulk/projects/ai-observatory/ai_observatory.db: /mnt/ai-bulk root ist nicht beschreibbar, /mnt/ai-bulk/projects ist benutzereigene persistente Massenablage; DB liegt ausserhalb des Checkouts (Worktree-Entfernung nach Merge wirkt sich nicht aus).
- flock bleibt unter /run/lock/aiobs-collect.lock: /run/lock ist world-writable (drwxrwxrwt, per tmpfiles dauerhaft angelegt), Schreibrecht fuer macdet per Schreibtest verifiziert; RuntimeDirectory daher nicht noetig.
- DB-Uebernahme per sqlite3 .backup (online, Konsistent, Quelle unveraendert), danach Verifikation ueber Zeilenanzahlen + PRAGMA integrity_check + foreign_key_check + Index-Vorhandensein; keine Schema-Migration noetig (Dedup-Index liegt Quelle wie Ziel schon vor).
- click in pyproject.toml deklariert: war nur Ad-hoc-Installation im venv; das Produktions-venv muss per uv sync reproduzierbar sein.

### Prüfungen mit Ergebnis
- pass | systemd-analyze verify deploy/systemd/aiobs-collect.service deploy/systemd/aiobs-collect.timer | Exit 0, keine Warnungen.
- pass | uv run pytest | 111 passed, 4 failed nur in test_monitor_integration.py (vorbestehender Bug monitor.py:52).
- pass | /run/lock-Schreibtest als macdet | touch + rm erfolgreich (/run/lock ist drwxrwxrwt).
- pass | dauerhafte DB-Verifikation | requests=672, models=8, metrics=6 identisch zu Quelle; integrity_check ok; foreign_key_check sauber; idx_requests_dedup vorhanden.
- pass | wiederholte Collects auf dauerhafter DB | 672->694 (+22 neue Requests)->694 (zweiter Lauf unveraendert); exakter Service-Kommandoaufruf (flock + Environment + WorkingDirectory) Exit 0, 696 Zeilen, 0 Duplikate ueber (request_id, timestamp).
- pass | doctor auf dauerhafter DB | laeuft fehlerfrei; HIGH-/MEDIUM-Befunde sind Vorbestaende.
- pass | Backups vor Aenderung | /tmp/opencode/backups/ai_observatory.db.bak-20261209-202422 sowie Unit-Backups aiobs-collect.{service,timer}.bak-20261209-202422.

### Quellen und Belege
- deploy/systemd/aiobs-collect.service | Environment=DATABASE_PATH=/mnt/ai-bulk/projects/ai-observatory/ai_observatory.db; ExecStart mit flock -n /run/lock/aiobs-collect.lock.
- pyproject.toml | dependencies enthaelt click>=8.1; uv.lock: Added click v8.5.1.
- README.md | Abschnitt 'Automatisierte Erhebung per systemd-Timer' mit dauerhaften Pfaden und Produktionseinrichtung.
- db-production-20261209 | /mnt/ai-bulk/projects/ai-observatory/ai_observatory.db: 696 Zeilen nach Live-Test, 0 Duplikate ueber (request_id, timestamp), integrity ok.
- git:28da7e1 | Commit Merge-Vorbereitung auf Branch ai-observatory-mvp (4 Dateien: Service-Unit, pyproject.toml, uv.lock, README).
- git:a804542 | Vorheriger Handoff-Checkpoint auf Branch ai-observatory-mvp.

### Blocker

### Nächste Schritte
- Nutzer entscheidet ueber Merge: Branch ai-observatory-mvp nach master mergen, Worktree entfernen, danach .venv im Produktivpfad per uv sync neu anlegen (DB-Pfad bleibt unberuehrt).
- Nutzer entscheidet ueber Aktivierung: sudo cp deploy/systemd/aiobs-collect.{service,timer} /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable --now aiobs-collect.timer (Anleitung in README.md).
- Optional: vorbestehenden Bug in monitor.py:52 (urllib.error.Timeout) separat fixen.

### Wiederverwendbare Abläufe
- Muster: Produktions-DB-Pfad ausserhalb des Checkouts waehlen (benutzereigene persistente Ablage) und per Environment=DATABASE_PATH in der Unit referenzieren; Quelle per sqlite3 .backup unveraendert lassen.
- Muster: systemd-Units vor der Installation mit systemd-analyze verify <datei> pruefen (Exit 0 als Abnahmekriterium).
- Muster: Service-ExecStart vor Aktivierung manuell simulieren (flock + Environment + WorkingDirectory), um den exakten Produktionsaufruf zu validieren.
- Muster: Laufzeit-Abhaengigkeiten, die nur im venv installiert sind, vor Produktionssetzung in pyproject.toml deklarieren (uv lock), sonst ist das Produktions-venv nicht reproduzierbar.

### Git-Arbeitsstand
- HEAD 28da7e1d91c96a4b5ad16c5ab928bcf283309a08 · ai-observatory-mvp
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
