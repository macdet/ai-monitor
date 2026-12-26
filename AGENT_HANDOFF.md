<!-- universal-handoff:v1 -->
## Arbeitsübergabe

### Ziel
Produktiven Merge und Deployment des AI-Observatory-MVP: Feature-Branch ai-observatory-mvp nach master mergen (kein Push), Produktivumgebung einrichten (isoliertes Venv, dauerhafte DB ausserhalb des Checkouts), systemd-User-Units mit Linger installieren, zwei automatische Zyklen verifizieren, Dedup/DB-Wachstum kontrollieren, Worktree nach Abnahme entfernen, Deploy-/Rollback-Doku und Handoff aktualisieren.

### Abnahmekriterium
master enthaelt AI Observatory (Fast-Forward, nicht gepusht); Erhebung laeuft als User-Units (Timer enabled+active, Linger=yes) mit zwei verifizierten Zyklen; dauerhafte DB mit 0 Duplikaten und integrity_check ok; isoliertes Venv funktionsfaehig, Root-.venv unangetastet; Worktree entfernt (Branch bleibt); Deploy-Doku und Handoff committet.

### Status
done

### Arbeitsstand
Deployment abgeschlossen: Merge d79fed8 auf master (kein Push); User-Units installiert (Timer active, Linger=yes); isoliertes Venv angelegt, Root-.venv unveraendert; zwei Zyklen verifiziert (Exit 0); DB 696->763 requests, 0 Duplikate, integrity ok; Worktree entfernt; Deploy-Doku 95aafd9 committet; Backups mit SHA256SUMS.

**Phase 1 (2026-12-26, nur in-place, keine Pfad-Aenderungen):** Vom Nutzer bestaetigte Host-Pruefung: `aiobs-collect.timer` (User-Unit) UND `ai-monitor.service` (System-Unit) laufen aktiv. Commits: `2b347a8` gute ungetrackte Dateien sichern (RUNBOOK, CLAUDE, History-Rotation), `a76add8` `monitor.py` `parse_args`-Einrueckung fixen + `util/gpu_stats.py` sysfs-Version uebernehmen (Timeout-Fix bleibt), `60e8159` Altlasten/Dashboards/Legacy/Nebenprojekte/Root-Tests/veraltete Doku und `util/{thermal,alert,action}_policy.py` + Policy-Tests nach `archive/` verschoben (kein `git clean`, `evaluate_thermal_and_alerts` bewusst nicht integriert). Doku-Commit folgt; `uv run pytest`-Ergebnis im Abschlussbericht.

### Vorgaben
- Keine Aenderungen an llama-swap oder anderen laufenden Diensten; ai-monitor.service/thermal guard und alter Root-.venv bleiben unangetastet.
- Kein sudo (Passwort noetig) — deshalb User-Units mit Linger; keine sudo-Berechtigung erweitert.
- Kein Push; data/ nicht committen; tests/test_monitor_integration.py unveraendert.
- Sicherungen dauerhaft in ai-observatory/backups (chmod 700) mit SHA256SUMS; keine Datenloeschung ausserhalb der Retention.
- Keine neuen Dependencies ohne Freigabe (click>=8.1 war bestehende Laufzeit-Abhaengigkeit).

### Dateien und Änderungen
- git:master | Fast-Forward-Merge ai-observatory-mvp -> master (1269593..d79fed8, 28 Dateien, +3708 Zeilen); nicht gepusht.
- deploy/systemd/aiobs-collect.service | User-Unit-Modell (d79fed8): kein User=/Group=, flock -n %t/aiobs-collect.lock, kein network-online.target, WorkingDirectory=Repo-Root, isoliertes Venv, Environment=DATABASE_PATH, LC_ALL=C.
- deploy/systemd/aiobs-collect.timer | OnBootSec=60, OnUnitActiveSec=1min, AccuracySec=10s, WantedBy=timers.target.
- ai-observatory/.venv | isoliertes Produktions-Venv unter /mnt/ai-bulk/projects/ai-observatory/.venv (uv sync --frozen --no-dev); Root-.venv unangetastet.
- ai-observatory/backups | dauerhafte Sicherungsablage (chmod 700): DB-Snapshots, Git-Bundle aller Refs, Unit-Kopien, SHA256SUMS-20261209-203926.txt.
- deploy/DEPLOYMENT.md | neu: Installation, Verifikation, Update, Rollback, Sicherungen (Commit 95aafd9).
- README.md | Einrichtung/Verifikation auf User-Units umgestellt, Verweis auf DEPLOYMENT.md (95aafd9).
- git worktree | ai-observatory-mvp nach Abnahme entfernt; Branch bleibt als Referenz.

### Entscheidungen mit Grund
- User-Units nach ~/.config/systemd/user/ mit Linger=yes, kein sudo; User=/Group= entfallen.
- Lock %t/aiobs-collect.lock (User-Runtime /run/user/1000, benutzereigen) statt /run/lock; kein RuntimeDirectory= noetig.
- network-online.target entfernt (im User-Manager nicht existent); OnBootSec=60 des Timers genuegt.
- Dauerhafter DB-Pfad /mnt/ai-bulk/projects/ai-observatory/ai_observatory.db ausserhalb des Checkouts.
- Isoliertes Venv via UV_PROJECT_ENVIRONMENT-Override; Merge als Fast-Forward ohne Push; Worktree erst nach erfuellten Abnahmekriterien entfernen.
- Handoff-Reihenfolge: Code committen, dann handoff.py write (erfasst Git-Status als Metadaten; getrackter Tree sauber).

### Prüfungen mit Ergebnis
- pass | systemd-analyze verify (installierte Units) | Exit 0, keine Warnungen.
- pass | Testsuite Haupt-Checkout | aiobs 101 passed; gesamt 118 passed / 7 failed — alle Vorbestaende, out of scope.
- pass | CLI-Smoke | collect gegen Temp-DB /tmp/opencode/aiobs-smoke/smoke.db: 500 requests, 8 models, Exit 0.
- pass | zwei automatische Zyklen | 20:50:29/20:51:33 UTC (exakt +64 s), Exit 0, Journal 'Gespeichert'.
- pass | DB-Wachstum/Dedup | 696->761->763 requests; 0 Duplikate; idx_requests_dedup; integrity_check ok.
- pass | Root-.venv unveraendert | pyvenv.cfg-Sha vorher=nachher; ai-monitor.service-Verhalten unveraendert.
- pass | Worktree-Vorcheck | HEAD d79fed8 == master, getrackter Tree clean; data/ gesichert.
- pass | Sicherungen | sha256-verifiziert; Git-Bundle verify ok; DB-Backup integrity ok.

### Quellen und Belege
- git:d79fed8 | Merge + User-Unit-Umstellung; Doku-Commit 95aafd9; Branch ai-observatory-mvp zeigt auf d79fed8.
- journal:aiobs-collect.service | Zyklen 20:50:29/20:51:33 UTC, Exit 0, 'Gespeichert'-Zeilen (journalctl --user).
- systemd:aiobs-collect.timer | enabled + active; Linger=yes fuer macdet.
- ai-observatory/ai_observatory.db | 763 requests, 8 models, 11 system_metrics; 0 Duplikate; integrity ok.
- ai-observatory/backups | DB-Snapshots, Bundle ai-monitor-all-refs-20261209-203926, Unit-Kopien, SHA256SUMS-Manifest.
- deploy/DEPLOYMENT.md | Installations-, Update- und Rollback-Anleitung.
- tests/test_aiobs_deploy.py | 5/5 Deploy-Tests gruen nach Merge.

### Blocker

### Nächste Schritte
- Kein Folgeauftrag offen. Der fruehere Bug `monitor.py:52` (`except urllib.error.Timeout`) ist mit Phase 1 (`a76add8`) behoben (URLError/socket.timeout) und die eingerueckte `parse_args()` korrigiert.
- Offen (Phase 2, nur auf Freigabe): History-Rotation in `monitor.py` verdrahten/planen; `ai-monitor.service`-Unit-Datei ins Repo holen oder als User-Unit nachfuehren; `POLLING_INTERVAL` entfernen/verwenden.

### Wiederverwendbare Abläufe
- Muster: Dauerhafter Betrieb ohne Root via User-Units + Linger=yes; Lock im benutzereigenen %t.
- Muster: Isoliertes Produktions-Venv per UV_PROJECT_ENVIRONMENT uv sync --frozen --no-dev, ohne Root-.venv zu beruehren.
- Muster: DB ausserhalb des Checkouts (Environment=DATABASE_PATH); Sicherungen datiert mit SHA256SUMS vor Changes.
- Muster: pytest mit fremdem Venv nur ueber direktes Binary oder UV_PROJECT_ENVIRONMENT-Override.

### Git-Arbeitsstand (Stand vor Phase 1; danach `git log` pruefen)
- HEAD 95aafd976d6b5f00690f6285d76787d3124b2910 · master (Phase-1-Commits: 2b347a8, a76add8, 60e8159 + Doku-Commit)
- ?? | AGENTS.md.before-20260601-152646
- ?? | AGENTS.md.before-20260601-152710
- ?? | AGENTS.md.before-20260601-152751
- ?? | AGENTS.md.before-root-sudo-rule-20260620-133756
- ?? | CLAUDE.md
- ?? | RUNBOOK.md
- ?? | dashboard.py
- ?? | docs/benachrichtigungsstufen-20261115.md
- ?? | docs/changes/2026-10-08-monitor-thermal-alerts.md
- ?? | docs/changes/README.md
- ?? | doit
- ?? | fixed_dashboard.py
- ?? | hud/collector.py
- ?? | integration/README.md
- ?? | integration/ollama_integration.py
- ?? | interactive_dashboard.py
- ?? | monitor.backup.20261018-175551.py
- ?? | monitor.backup.20261018-180656.py
- ?? | ollama-monitor/README.md
- ?? | ollama-monitor/ollama_monitor.py
- ?? | ollama-monitor/requirements.txt
- ?? | ollama-monitor/service.py
- ?? | realtime_dashboard.py
- ?? | reports/ai-model-radar-20260620-143758.md
- ?? | reports/ai-monitor-agents-final-check-20260620-133821.txt
- ?? | reports/ai-monitor-agents-gap-check-20260620-133609.txt
- ?? | reports/ai-monitor-agents-root-sudo-patch-20260620-133756.txt
- ?? | reports/ai-monitor-agents-rules-check-20260620-133505.txt
- ?? | reports/ai-monitor-safety-digest-20260620-133113.txt
- ?? | reports/ai-monitor-safety-review-20260620-133039.txt
- ?? | reports/opencode-preflight-20260620-132924.txt
- ?? | scripts/prune_history.py
- ?? | test_thermal_policy.py
- ?? | tests/test_policy_integration.py
- ?? | util/history_rotation.py
- ?? | util/thermal_policy.py.backup
<!-- /universal-handoff:v1 -->

# Universal Handoff - AI Observatory MVP 0.1

> **Veraltet / überholt (Stand vor Merge, 2026-12-09):** Tests, `doctor`/`report`/`export` und Diagnose-Checks (`_check_model_status`, `_check_memory_usage`) sind inzwischen implementiert – siehe `README.md`, `deploy/DEPLOYMENT.md` und `tests/test_aiobs_*.py`. Die unten stehenden "Offenen Aufgaben" gelten nicht mehr.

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
