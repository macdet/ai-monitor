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

### Aktueller Status (Live-Prüfung 2026-06-01)

- **Kein systemd-Service installiert** (`ai-thermal-guard.service` existiert als Datei, ist aber nicht in `/etc/systemd/system/` verlinkt)
- **Kein Monitor-Prozess läuft dauerhaft**
- Skripte werden manuell oder per Cron/screen/tmux gestartet
- Letzter bekannter Lauf: `ai_thermal_guard.py` am 01.06.2026 13:37 Uhr

---

## 2. Komponenten und Architektur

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
│   ├── status.py              # Status-Helfer
│   └── build.py               # Build-Helfer
├── scripts/
│   └── render_status.py       # Erzeugt AI-Worker-Status.md aus letztem Snapshot
├── history/
│   ├── monitor_history.jsonl  # 145 MB – alle Snapshots (monitor.py)
│   └── thermal_guard.jsonl    # 3.2 MB – alle Thermal-Guard-Ereignisse
├── state/
│   ├── thermal_guard_state.json    # Aktueller Thermal-Guard-Zustand
│   └── AI-Worker-Status.md         # Generierter Status-Report
├── tests/
│   ├── test_alert_policy.py
│   ├── test_action_policy.py
│   └── test_monitor_integration.py
├── quick.sh                  # Diagnose-Schnellcheck
├── WATCH.sh                  # Live-GPU/Ollama/Docker-View
├── watch_aistack.sh          # Live-Tail der monitor_history.jsonl
├── run-monitor.sh            # Starter für monitor.py
├── ntfy_test.sh              # ntfy-Funktionstest
└── gpu_watch_amd_smi.sh      # Rohdaten-Logger für amd-smi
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

### 3.3 systemd-Service installieren

Der Service ist **nicht installiert**. Zur Aktivierung:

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

### Schnellcheck (alles in einem)

```bash
./quick.sh
```

Zeigt: Service-Status, letzte Logs, Docker-Container, GPU-Metriken, letzte History-Einträge.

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

```bash
# GPU/Docker/Host-Live-Tabelle
./WATCH.sh

# Monitor-History live verfolgen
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
  2. `./WATCH.sh` für Live-Werte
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

| Datei | Größe | Bemerkung |
|---|---|---|
| `history/monitor_history.jsonl` | **145 MB** | Wächst unbegrenzt – keine Rotation |
| `history/thermal_guard.jsonl` | **3.2 MB** | ~4900 Einträge seit 2026-04 |

Die `monitor_history.jsonl` sollte regelmäßig rotiert oder archiviert werden. Es gibt aktuell keine eingebaute Rotation.

---

## 9. Legacy-Dateien (nicht produktiv)

Diese Dateien sind veraltet oder wurden durch neuere Komponenten ersetzt:

- `collectors.py` – ersetzt durch `monitor.py` + `util/*`
- `legacy/*` – alte Monitor-Loops
- `amd_smi_*.py` – Einzel-Skripte, ersetzt durch `util/gpu_stats.py`
- `*.bak*` – Backup-Dateien
- `*.bak.2026-*` – Zeitstempel-Backups
- `log_amd_smi.py`, `quick_inspect.py` – Ad-hoc-Analyse-Skripte
- `ai-monitor-spec.md` – Spezifikation (nicht ausführbar)
- `PROJEKT_STATUS.md` – teilweise veraltet
- `test_*.py` im Root – wurden nach `tests/` migriert
