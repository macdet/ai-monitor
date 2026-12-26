# AI-Monitor Projektregeln für OpenCode


Zwei Produkte in einem Repo (Stand 2026-12-26, vom Nutzer bestätigte Host-Prüfung):

- **AI Observatory (Produkt A):** `src/` + `deploy/systemd/aiobs-collect.{service,timer}` (User-Unit, Timer aktiv).
- **Klassischer Monitor / Thermal-Guard (Produkt B):** `monitor.py`, `ai_thermal_guard.py` + `util/`; auf dem Host als System-Unit `ai-monitor.service` aktiv (Unit-Datei liegt nicht im Repo).

## Test
python -c "from util import system_stats; print(system_stats.get_system_stats())"
uv run pytest  # aiobs-Tests host-unabhängig; test_monitor_integration.py braucht den Live-Host

## Entry points
python monitor.py
python ai_thermal_guard.py --once --dry-run
python -m src.cli.main collect  # im Betrieb nur über aiobs-collect.timer

## Sprache

- Antworte dem Nutzer immer auf Deutsch.
- Auch Zusammenfassungen, Pläne, Rückfragen und Abschlussberichte müssen auf Deutsch sein.
- Code, Dateinamen, Befehle, Fehlermeldungen und API-Namen bleiben im Original.
- Interne Toolnamen dürfen Englisch bleiben.

## Arbeitsweise

- Arbeite defensiv und in kleinen Schritten.
- Lies zuerst relevante Dateien, bevor du Änderungen vorschlägst.
- Ändere Dateien nur, wenn die Aufgabe ausdrücklich eine Umsetzung verlangt.
- Vor Änderungen: kurz erklären, welche Dateien geändert werden sollen und warum.
- Keine großen Refactorings ohne ausdrückliche Aufforderung.
- Keine unrelated files ändern.
- Keine Prompt-Dateien ändern, außer die Aufgabe verlangt es ausdrücklich.

## Python

- Python-Code soll lesbar, typisiert und gut testbar sein.
- Bestehenden Stil respektieren.
- Bei Monitoring-/Policy-Code besonders auf robuste Eingaben, klare Zustände und einfache Tests achten.

## Sicherheit

- Bash-Befehle nur vorschlagen oder ausführen, wenn sie zur Aufgabe passen.
- Riskante Änderungen klar benennen.


## Technischer Kontext

- Python 3.12, uv; Produkt A als User-Units, Produkt B als System-Unit; kein Docker-Service für den Monitor selbst.
- Zielsystem: ai-debian / AI-VM mit RX 7900 XTX und ROCm.
- Projektpfad in den Units: `/mnt/ai-bulk/projects/ai-monitor` (Checkout hier auch als `/home/user/projects/ai-monitor` erreichbar).
- **Nur Phase 1 (in-place):** `src/`, `monitor.py`, `util/`, `run-monitor.sh` und `deploy/` nicht verschieben. Altlasten gehören nach `archive/` (Backups, Dashboards, Legacy, `util/*_policy` mit Tests, Root-Ad-hoc-Tests).
- ntfy wird über `.env` und `util.alerts.py` genutzt; Auth über `NTFY_TOKEN`.
- Bei `rocm-smi`/`amd-smi`-Ausgaben auf stabile, maschinenlesbare Ausgabe achten; falls nötig `LC_ALL=C LANG=C` setzen.

## Zusätzliche Constraints

- Keine neuen Dependencies ohne explizite Freigabe.
- Tests bevorzugt über `uv run pytest`.
- Monitoring-, Guard- und Analyse-Rollen getrennt halten:
  - `monitor.py` sammelt (GPU/Docker/System) und schreibt History; Policy nur `util/state_classifier.py`.
  - `ai_thermal_guard.py` warnt/schützt als separater Guard mit eigener GPU-/Ollama-/Entscheidungslogik (keine `util/*_policy`-Module).
  - `util.alerts.py` ist der zentrale ntfy-Transport (Guard nutzt ihn lazy).
  - Die ehemaligen `util/{thermal,alert,action}_policy.py` liegen archiviert in `archive/legacy/policy/` – nicht ohne Entscheidung reaktivieren.
  - Analyse bleibt in separaten Tools wie `util/analyze_power_segments.py`; History-Rotation: `scripts/prune_history.py` (noch nicht in `monitor.py` verdrahtet).
