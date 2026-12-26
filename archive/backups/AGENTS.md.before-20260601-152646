# AI-Monitor Projektregeln für OpenCode


Monitor für GPU, Ollama, Docker auf ai-debian.

## Test
python -c "from util import system_stats; print(system_stats.get_system_stats())"

## Entry point
python monitor.py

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

- Python 3.12, uv, systemd-Service; kein Docker-Service für den Monitor selbst.
- Zielsystem: ai-debian / AI-VM mit RX 7900 XTX und ROCm.
- Projektpfad: `/mnt/ai-bulk/projects/ai-monitor`.
- ntfy wird über `.env` und `util.alerts.py` genutzt; Auth über `NTFY_TOKEN`.
- Bei `rocm-smi`/`amd-smi`-Ausgaben auf stabile, maschinenlesbare Ausgabe achten; falls nötig `LC_ALL=C LANG=C` setzen.

## Zusätzliche Constraints

- Keine neuen Dependencies ohne explizite Freigabe.
- Tests bevorzugt über `uv run pytest`.
- Monitoring-, Guard- und Analyse-Rollen getrennt halten:
  - `monitor.py` sammelt und schreibt History.
  - `ai_thermal_guard.py` warnt/schützt als separater Guard.
  - `util.alerts.py` ist der zentrale ntfy-Transport.
  - Analyse bleibt in separaten Tools wie `util/analyze_power_segments.py`.
