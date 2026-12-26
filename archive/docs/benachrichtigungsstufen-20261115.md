# Benachrichtigungsstufen – Erweiterung 2026-11-15

## Ziel
Benachrichtigungen sollen den aktuellen Zustand besser lesbar machen mit mehr Kontextinformationen.

## Geänderte Dateien

### 1. `util/thermal_policy.py`

**Kritischer Zustand (>= 95°C):**
```
🔥 KRITISCH: GPU=96.0°C (Grenze: 95.0°C)
[Edge: 70.0°C | Hotspot: 96.0°C ⚠️ | Memory: 80.0°C]
```

**Warnzustand (>= 85°C, nach 60s):**
```
🌡️ WARNUNG: GPU=86.0°C (Grenze: 85.0°C)
[Edge: 70.0°C | Hotspot: 86.0°C | Memory: 75.0°C]
⏱️ Alarm aktiv (65s andauernd)
```

**Während Timer läuft (noch keine Warnung):**
- Keine Benachrichtigung (state bleibt "ok")
- Debug-Log zeigt Timer-Status

### 2. `util/alerts.py`

**Dynamische Priorität:**
| Zustand | Priority | Tags | Titel |
|---------|----------|------|-------|
| 🔥 KRITISCH | urgent | skull,fire | 🔥 AI-Monitor KRITISCH |
| 🌡️ WARNUNG | high | warning,rotating_light | 🌡️ AI-Monitor WARNUNG |
| 🚀 Info | low | white_check_mark | ✅ AI-Monitor Info |
| Sonstiges | medium | information_source | ℹ️ AI-Monitor Alert |

**Formatierung:**
- Zeitstempel am Anfang jeder Nachricht
- Kritische/Warn-Nachrichten werden fett hervorgehoben
- Dashboard-Link als Click-Action

## Beispiel-Nachrichten

### Kritischer Alarm
```
*2026-11-15 08:11:33*

**🔥 KRITISCH: GPU=96.0°C (Grenze: 95.0°C)
[Edge: 70.0°C | Hotspot: 96.0°C ⚠️ | Memory: 80.0°C]**
```

### Warnung mit Timer-Status
```
*2026-11-15 08:12:45*

**🌡️ WARNUNG: GPU=86.0°C (Grenze: 85.0°C)
[Edge: 70.0°C | Hotspot: 86.0°C | Memory: 75.0°C]
⏱️ Noch 15s bis Alarm (aktuell 45s)**
```

### Start-Benachrichtigung
```
*2026-11-15 08:00:00*

• 🚀 AI-Monitor erfolgreich gestartet - System ist bereit.
```

## Neue Informationen im Vergleich zur alten Ausgabe

| Alte Ausgabe | Neue Ausgabe |
|--------------|--------------|
| "GPU kritisch heiß: thermal=96.0 °C" | "🔥 KRITISCH: GPU=96.0°C (Grenze: 95.0°C)" |
| "edge=70.0 °C hotspot=96.0 °C mem=80.0 °C" | "[Edge: 70.0°C \| Hotspot: 96.0°C ⚠️ \| Memory: 80.0°C]" |
| Keine Timer-Info | "⏱️ Noch 15s bis Alarm (aktuell 45s)" |
| Statische Priorität "high" | Dynamisch: urgent/high/medium/low |
| Kein Zeitstempel | Zeitstempel pro Nachricht |
| Einheitlicher Titel | Zustandsspezifischer Titel |

## Test

```bash
cd /mnt/ai-bulk/projects/ai-monitor
python3 -c "
from util.thermal_policy import ThermalPolicy, GpuTemps
# ... Tests wie oben
"
```

## Nächste Schritte (optional)

- [ ] Dauer des Zustands in Minuten anzeigen (wenn > 5 min)
- [ ] Empfehlung hinzufügen (z.B. "Modell entladen empfohlen")
- [ ] Sound pro Priorität (ntfy-Support vorhanden)
