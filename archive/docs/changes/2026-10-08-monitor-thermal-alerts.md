# 08.10.2026 – Thermal- & Alert-Policy in monitor.py

Status: umgesetzt (noch uncommitted)
Autor: agent (Hermes)

## Motivation

monitor.py sammelte nur Snapshots; Warnungen/Entscheidungen (zu heiß, Ollama-Hang,
CPU-Fallback) fehlten. README beschrieb bereits Thermal- und Alert-System, das
Code aber nicht.

## Umgesetzte Änderungen

- `monitor.py`:
  - Importe `ThermalPolicy/GpuTemps` (util.thermal_policy), `AlertPolicy/SystemState/AlertEvent`
    (util.alert_policy), `ActionPolicy` (util.action_policy)
  - Neue Funktion `evaluate_thermal_and_alerts()`: bewertet GPU-Temperaturen
    (edge/junction/mem) gegen Thresholds (warn 85 °C, critical 95 °C, recover 75 °C,
    3 kritische Treffer nötig), prüft Ollama-Hang + Docker-Container-Zustand,
    leitet Aktionen (SendAlert/UnloadModel/RestartContainer) zu ntfy-Alerts um
  - Snapshot erhält Feld `thermal` (state, temperature_c, should_warn,
    should_unload, reason) → landet in `history/monitor_history.jsonl`
  - `print_snapshot()` zeigt `thermal=STATE(TEMP°C)` zusätzlich an
  - `run_monitor()`: Policies werden initialisiert, Alerts werden pro Zyklus gesendet
  - Startup-Alert "🚀 AI-Monitor erfolgreich gestartet" läuft jetzt über die
    Policy (einmalig, `STARTUP_ALERT_SENT`), statt hart in `main()`

## Verifikation

- `git diff` geprüft; Importe existieren in `util/` (thermal_policy.py,
  alert_policy.py, action_policy.py)
- **Noch offen:** Syntaxcheck/Testlauf (`python monitor.py --once`) nicht ausgeführt —
  erst nach Freigabe durchführen

## Offene Punkte / Risiken

- `UnloadModel`/`RestartContainer` werden nur als Alerts gemeldet, nicht
  ausgeführt (bewusst defensiv; Ausführung wäre gesondert zu freigegeben)
- `recent_restart_count` ist konstant 0 (kein Persistieren von Restarts)
- Änderungen liegen noch im Working Tree (staged: alte Version ohne Policies,
  unstaged: neue Version) — Commit ist erst nach Freigabe
