# RUNBOOK: ai-monitor

Betriebshandbuch für den lokalen AI-Stack-Monitor auf `ai-debian`.

---

## 1. Übersicht

### Zweck

Überwachung des lokalen AI-Stacks auf einem ASRock/Proxmox-Host mit:

- **GPU**: AMD RX 7900 XTX (24 GB VRAM), ROCm 6.x
- **Ollama**: Lokale LLM-Inference
- **Docker-Container**: `ollama`, `open-webui`, `anythingllm`, `qdrant`, `searxng`, `homepage`
- **Benachrichtigung**: ntfy (192.168.178.183:7777)

### Zwei Monitor-Komponenten

| Komponente | Aufgabe |
|---|---|
| `ai_thermal_guard.py` | Temperatur-Überwachung mit automatischen Gegenmaßnahmen (Modell entladen, Container stoppen) |
| `monitor.py` | System-Monitor: sammelt GPU/Docker/Ollama/System-Daten und schreibt JSONL-History |

### Aktueller Status (vom Nutzer bestätigte Host-Prüfung 2026-12-26)

- **Produkt A aktiv:** `aiobs-collect.timer` als User-Unit (AI Observatory, `src/`).
- **Produkt B aktiv:** `ai-monitor.service` als System-Unit auf dem Host. Die Unit-Datei liegt nicht im Repo; im Repo existiert nur das Template `deploy/systemd/ai-thermal-guard.service`.
- `deploy/systemd/ai-thermal-guard.service` ist eine Vorlage, kein Nachweis für die Host-Unit.
- `quick.sh` und `WATCH.sh` existieren nicht (trotz früherer Erwähnungen); Live-Ansicht über `watch_aistack.sh` / `run-monitor.sh`.
- History-Rotation existiert als Werkzeug (`scripts/prune_history.py`, `util/history_rotation.py`), ist aber weder in `monitor.py` verdrahtet noch geplant.

---

## 2. Komponenten und Architektur

> **Produkt A (AI Observatory)** wird in diesem RUNBOOK nicht beschrieben: Einstieg `python -m src.cli.main`, Betrieb über `aiobs-collect.timer`, Details in `README.md` und `deploy/DEPLOYMENT.md`. Der Rest dieses RUNBOOKs beschreibt Produkt B.
>
> `ai_thermal_guard.py` nutzt **keine** `util/*_policy`-Module (eigene sysfs-/Ollama-/Entscheidungslogik, nur `util.alerts` für ntfy). Die Policy-Module liegen archiviert in `archive/legacy/policy/`. `monitor.py` nutzt nur `util/{gpu_stats,docker_stats,system_stats,state_classifier}`.

```
ai_thermal_guard.py              monitor.py
       │                              │
       │  ┌──────────────────────┐    │
       ├──│ util/gpu_stats.py    │◄───┤    GPU via rocm-smi / sysfs
       │  │ util/docker_stats.py │◄───┤    Docker stats
       │  │ util/ollama_stats.py │◄───┤    Ollama API (localhost:11434)
       │  │ util/system_stats.py │◄───┤    CPU / RAM / Disk
       │  └──────────────────────┘    │
       │                              │
       │  ┌──────────────────────┐    │
       ├──│ util/thermal_policy │    │    Hysterese-basierte Temperatur-Bewertung
       │  │ util/alert_policy   │    │    Alert-Logik (CPU-Fallback, VRAM-Leak, Hang)
       │  │ util/action_policy  │◄───┤    Aktion-Logik (Unload/Restart/Notify)
       │  └──────────────────────┘    │
       │                              │
       │  ┌──────────────────────┐    │
       ├──│ util/alerts.py       │◄───┤    ntfy-Benachrichtigung
       │  │ util/state_classifier│◄───┤    Zustandsklassifikation
       │  └──────────────────────┘    │
       │                              │
       │  history/thermal_guard.jsonl │    History-Datei (Thermal Guard)
       │  state/thermal_guard_state   │    Persistenter Zustand (Thermal Guard)
       │  history/monitor_history.jsonl│   History-Datei (monitor.py)
```

### Dateipfade (alle relativ zum Projektroot)

```
/mnt/ai-bulk/projects/ai-monitor/
├── ai_thermal_guard.py        # Thermal-Guard-Daemon (Hauptkomponente)
├── monitor.py                 # System-Monitor (JSONL-Logger)
├── .env                       # Konfiguration (KEINE Secrets im Git-Index)
├── deploy/systemd/
│   └── ai-thermal-guard.service    # systemd-Unit (nicht installiert)
├── util/
│   ├── gpu_stats.py           # GPU-Statistiken via rocm-smi/sysfs
│   ├── docker_stats.py        # Docker-Container-Stats
│   ├── ollama_stats.py        # Ollama-Modell-Liste
│   ├── system_stats.py        # CPU/RAM/Disk-Temperatur
│   ├── thermal_policy.py      # Thermal-Policy (Hysterese)
│   ├── alert_policy.py        # Zentrale Alert-Logik
│   ├── action_policy.py       # Aktions-Logik
│   ├── state_classifier.py    # Zustandsklassifikation
│   ├── alerts.py              # ntfy-Versand
│   ├── ollama_control.py      # Modell entladen
│   └── status.py              # Status-Helfer
│       (build.py + thermal/alert/action_policy.py archiviert – siehe archive/legacy/)
├── scripts/
│   └── prune_history.py       # Kürzt history/monitor_history.jsonl (manuell, --dry-run möglich)
├── history/
│   ├── monitor_history.jsonl  # 145 MB – alle Snapshots (monitor.py)
│   └── thermal_guard.jsonl    # 3.2 MB – alle Thermal-Guard-Ereignisse
├── state/
│   ├── thermal_guard_state.json    # Aktueller Thermal-Guard-Zustand
│   └── AI-Worker-Status.md         # Generierter Status-Report
├── tests/
│   ├── test_aiobs_*.py        # Produkt A (host-unabhängig)
│   └── test_monitor_integration.py  # Produkt B, braucht Live-Host
│       (Policy-Tests archiviert in archive/legacy/tests/)
├── watch_aistack.sh          # Live-Tail der monitor_history.jsonl
├── run-monitor.sh            # Starter für monitor.py
└── ntfy_test.sh              # ntfy-Funktionstest
    (quick.sh / WATCH.sh / gpu_watch_amd_smi.sh existieren nicht mehr – archiviert in archive/legacy/)
```

---

## 3. Betrieb

### 3.1 Thermal-Guard manuell starten

```bash
cd /mnt/ai-bulk/projects/ai-monitor

# Einmaliger Test (Dry-Run – keine Aktionen)
.venv/bin/python ai_thermal_guard.py --once --dry-run

# Dauerbetrieb (alle 10 Sekunden)
.venv/bin/python ai_thermal_guard.py --interval 10
```

Der Thermal-Guard überwacht GPU-Temperatur und führt bei Überschreitung automatisch Aktionen aus (Modell entladen, bei Emergency Container stoppen). `--dry-run` verhindert alle destruktiven Aktionen.

Wichtige CLI-Parameter:

| Parameter | Default | Beschreibung |
|---|---|---|
| `--interval` | 10 | Messintervall in Sekunden |
| `--once` | – | Nur einmal messen und beenden |
| `--dry-run` | – | Keine Aktionen ausführen |
| `--allow-stop-container` | – | Bei EMERGENCY Docker-Container stoppen (deaktiviert!) |
| `--warn-hotspot` | 88°C | Warnschwelle Hotspot |
| `--hard-hotspot` | 95°C | Harte Grenze → Modell entladen |
| `--emergency-hotspot` | 100°C | Notfall → Container stoppen |
| `--cooldown` | 300s | Cooldown-Dauer nach Aktion |

### 3.2 System-Monitor starten

```bash
cd /mnt/ai-bulk/projects/ai-monitor

# Dauerbetrieb mit Live-Ausgabe (alle 5 Sekunden)
.venv/bin/python monitor.py

# Einmaliger Snapshot
.venv/bin/python monitor.py --once

# Intervall 20s, ohne Terminal-Ausgabe
.venv/bin/python monitor.py --interval 20 --quiet

# Oder via Wrapper
./run-monitor.sh
```

### 3.3 systemd-Service (Vorlage)

Die Host-Unit heißt `ai-monitor.service` und ist auf dem Host aktiv (vom Nutzer bestätigt 2026-12-26); ihre Datei liegt nicht im Repo. Die folgende Vorlage `deploy/systemd/ai-thermal-guard.service` ist nur ein Installationsbeispiel – vor jedem Einsatz die tatsächlich installierte Unit prüfen:

```bash
sudo cp deploy/systemd/ai-thermal-guard.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable ai-thermal-guard.service
sudo systemctl start ai-thermal-guard.service
```

---

## 4. Konfiguration (.env)

Die `.env`-Datei im Projektroot wird von den Skripten automatisch geladen.

**`.env` ist in `.gitignore` und nicht im Git-Index – sicher.**

| Variable | Default | Bedeutung |
|---|---|---|
| `AMD_SMI_PATH` | `/usr/bin/amd-smi` | Pfad zu amd-smi |
| `NTFY_URL` | `http://192.168.178.183:7777` | ntfy-Server |
| `NTFY_TOKEN` | – | ntfy-Auth-Token |
| `NTFY_TOPIC` | `ai-monitor` | ntfy-Topic |
| `OLLAMA_URL` | `http://127.0.0.1:11434` | Ollama-API-Base |
| `AI_MONITOR_POLL_INTERVAL` | 15 | Poll-Intervall (s) |
| `THERMAL_WARN_C` | 85 | Warnschwelle GPU (°C) |
| `THERMAL_CRITICAL_C` | 95 | Kritische Schwelle GPU (°C) |
| `THERMAL_RECOVER_C` | 75 | Erholungs-Schwelle GPU (°C) |
| `ALERT_CPU_FALLBACK_THRESHOLD_PCT` | 20 | CPU-Fallback-Alarm |
| `ALERT_VRAM_LEAK_THRESHOLD_GIB` | 2.0 | VRAM-Leak-Alarm |
| `ALERT_OLLAMA_TIMEOUT_S` | 3 | Ollama-Timeout |
| `API_PORT` | 8765 | REST-API-Port |
| `API_HOST` | 0.0.0.0 | REST-API-Host |
| `STORE_PATH` | `/home/macdet/.ai-monitor/store.db` | Storage-Pfad |
| `METRICS_RETENTION_DAYS` | 7 | Aufbewahrungsdauer |
| `GPU_INDEX` | 0 | GPU-Index |

---

## 5. Diagnose-Befehle

### Schnellcheck

`quick.sh` existiert nicht mehr (archiviert). Stattdessen manuell prüfen:

```bash
systemctl status ai-monitor.service --no-pager
journalctl -u ai-monitor.service -n 80 --no-pager
tail -n 5 history/monitor_history.jsonl | python3 -m json.tool
```

### Einzel-Checks

```bash
# GPU-Temperatur und Auslastung
amd-smi metric -g 0 -t -u -p --json

# GPU via rocm-smi
/opt/rocm/bin/rocm-smi --showtemp --showuse --showmemuse

# Docker-Container-Status
docker ps --filter name=ollama --filter name=open-webui --filter name=anythingllm

# Docker-Ressourcen
docker stats --no-stream --format "table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}"

# Ollama-API
curl -s http://127.0.0.1:11434/api/ps | jq .

# Letzte Monitor-History
tail -n 5 history/monitor_history.jsonl | python3 -m json.tool

# ntfy-Test
./ntfy_test.sh
```

### Live-View

`WATCH.sh` existiert nicht mehr (archiviert). Monitor-History live verfolgen:

```bash
./watch_aistack.sh
```

---

## 6. Temperatur-Alarm-Stufen (ai_thermal_guard.py)

Der Thermal-Guard arbeitet mit fünf Stufen:

| Stufe | Schwelle | Aktion | Dauer |
|---|---|---|---|
| **WARM** | hotspot >= 80°C / mem >= 80°C | Keine (nur Info) | – |
| **WARN** | hotspot >= 88°C / mem >= 88°C | ntfy-Benachrichtigung | 60s |
| **SOFT** | hotspot >= 92°C / mem >= 92°C | ntfy + Block new jobs | 60s |
| **HARD** | hotspot >= 95°C / mem >= 96°C | Modell entladen + ntfy | 30s |
| **EMERGENCY** | hotspot >= 100°C / mem >= 100°C | Container stoppen + ntfy + Cooldown 5min | sofort |

Hysterese: Nach Abkühlen unter 80°C für 120s wird der Normalzustand wiederhergestellt.

---

## 7. Fehlerbilder

### GPU-Überhitzung

- **Symptom**: Hotspot nähert sich 95°C, Lüfter hörbar
- **Maßnahmen**:
  1. `systemctl status ai-thermal-guard.service` (falls installiert)
  2. `./watch_aistack.sh` für Live-Werte
  3. Bei Bedarf: laufende Inference pausieren / ollama-Modell entladen
- **Prävention**: Thermal-Guard dauerhaft laufen lassen (siehe 3.3)

### Ollama antwortet nicht

- **Symptom**: GPU-Error oder `ollama_models` leer
- **Prüfen**: `curl -s http://127.0.0.1:11434/api/ps`
- **Lösung**: Oft reicht Container-Neustart: `docker restart ollama` (nach manueller Prüfung)

### Docker nicht erreichbar

- **Symptom**: `docker_error` ist gesetzt
- **Prüfen**: `docker ps`
- **Ursache**: Docker-Daemon läuft nicht oder Berechtigungsproblem (User `macdet` muss in `docker`-Gruppe sein)

### VRAM-Leak

- **Symptom**: Hohe VRAM-Auslastung ohne geladenes Modell
- **Prüfen**: `docker stats ollama` und `amd-smi metric -g 0 -u --json`
- **Lösung**: Oft hilft `ollama`-Neustart

---

## 8. Datei-Größen-Warnung

Größen in diesem Checkout (2026-12-26): `history/monitor_history.jsonl` 341 KB, `history/thermal_guard.jsonl` nicht vorhanden – auf dem Host können sie deutlich größer sein. Rotation ist als Werkzeug vorhanden (`python3 scripts/prune_history.py --dry-run`), aber weder in `monitor.py` verdrahtet noch geplant.

---

## 9. Legacy-Dateien (archiviert, Phase 1, 2026-12-26)

Altlasten liegen jetzt unter `archive/` (Backups, Dashboards, `legacy/`, Nebenprojekte, Root-Ad-hoc-Tests, Policy-Module + Tests, veraltete Doku/Reports) – nichts wurde gelöscht, Pfade von `src/`, `monitor.py`, `util/`, `run-monitor.sh` und `deploy/` blieben unverändert. Veraltetes `install.sh` (base64-eingebettete Guard-Version) ist ebenfalls archiviert. `quick.sh`/`WATCH.sh` existieren nicht mehr.
