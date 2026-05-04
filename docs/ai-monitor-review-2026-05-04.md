# AI-Monitor Review 2026-05-04

## Kurzfazit
Konkrete Analyse des AI-Monitor Projekts mit Fokus auf strukturierte Verbesserungspotenzial. Projekt zeigt klare Modularität aber benötigt gezielte Verbesserungen in Typ-Definitionen, Fehlerbehandlung und Code-Qualität.

## Geladene Dateien
- `monitor.py`
- `util/thermal_policy.py`
- `util/ollama_control.py`
- `util/ollama_stats.py`
- `util/gpu_stats.py`
- `util/system_stats.py`
- `util/docker_stats.py`

## Datei-für-Datei-Bewertung
- `monitor.py`: Hauptloop mit Datenfluss, aber fehlende Typ-Definitionen in Funktionen wie `collect_ollama_models()`
- `util/thermal_policy.py`: Temperatur-Logik mit Datenklassen, aber keine Type-Hints in Funktionen wie `_safe_float()` und `_is_valid_temp()`
- `util/ollama_control.py`: Ollama-API-Steuerung, fehlende Typ-Prüfungen in Funktionen wie `get_loaded_ollama_models()`
- `util/ollama_stats.py`: Modell-Statistiken, fehlende Fehlerbehandlung in `get_loaded_models()` mit allgemeiner `except Exception`
- `util/gpu_stats.py`: GPU-Statistiken, fehlende Typ-Prüfungen in Funktionen wie `_to_float()` und `_to_int()`
- `util/system_stats.py`: System-Statistiken, fehlende Typ-Prüfungen in Funktionen wie `cpu_percent()` und `mem_percent()`
- `util/docker_stats.py`: Docker-Statistiken, fehlende Typ-Prüfungen in Funktionen wie `parse_percent()` und `parse_size_to_bytes()`

## Konkrekte Risiken mit betroffener Datei
1. **`util/thermal_policy.py`**: Funktion `_safe_float()` hat keine Type-Hints, keine Typ-Prüfungen
2. **`util/ollama_stats.py`**: Funktion `get_loaded_models()` hat allgemeine `except Exception` statt spezifischer Fehlerbehandlung
3. **`util/gpu_stats.py`**: Funktionen `_to_float()` und `_to_int()` haben keine Typ-Prüfungen
4. **`monitor.py`**: Funktion `collect_ollama_models()` hat keine Typ-Definitionen
5. **`util/system_stats.py`**: Funktionen `cpu_percent()` und `mem_percent()` haben keine Typ-Prüfungen

## Mini-Verbesserungen, priorisiert nach Risiko/Nutzen
1. **`util/thermal_policy.py`**: Hinzufügen von Type-Hints zu Funktionen `_safe_float()` und `_is_valid_temp()`
2. **`util/ollama_stats.py`**: Spezifische Fehlerbehandlung statt `except Exception` in `get_loaded_models()`
3. **`util/gpu_stats.py`**: Typ-Prüfungen bei `_to_float()` und `_to_int()`
4. **`util/system_stats.py`**: Typ-Prüfungen bei `cpu_percent()` und `mem_percent()`
5. **`monitor.py`**: Typ-Prüfungen bei `collect_ollama_models()`

## Empfohlene erste Änderung
Hinzufügen von Type-Hints zu Funktionen `_safe_float()` und `_is_valid_temp()` in `util/thermal_policy.py` als risikolose Verbesserung zur Verbesserung der Code-Qualität.

## Warum nicht "Type-Hints überall" als erster Schritt
Type-Hints überall hinzuzufügen wäre zu umfangreich und könnte die Wartbarkeit beeinträchtigen. Der Fokus auf `util/thermal_policy.py` ist sinnvoll, da:
- Die Datei Datenklassen mit `__slots__` enthält
- Sie eine klare Struktur hat
- Sie keine externen Dependencies benötigt
- Sie eine geringe Anzahl an Funktionen hat

## Vorhandene Analysewerkzeuge für letzte Stunden
Es gibt bereits zwei funktionierende Skripte zur Analyse der letzten Stunden:
- `analyze_history.py`: Zeigt Gesamtbewertung, Maximalwerte, Dauerbereiche und letzte Messpunkte.
- `analyze_power_segments.py`: Zeigt zusammenhängende Lastphasen mit Power, Hotspot, Spikes und Profilbewertung.

Die History-Rohdaten enthalten zusätzlich CPU-Prozent, RAM-Prozent, CPU-Temperatur, Docker-Statistiken für den Ollama-Container und State-Bewertung. Hinweis: Die aktuellen Analyse-Ausgaben nutzen diese Felder noch nicht vollständig; sie fokussieren bisher vor allem GPU, VRAM, Power, Hotspot, Modellstatus und Lastphasen.

Aktueller Befund: 4 Lastphasen, 0 kritisch, 0 warnend, Max Hotspot 94°C, Max Power 330W.

## Aider-Lernnotiz
Erstens, Shell-Befehle gehören in die Shell oder werden in Aider mit `/run` oder `/test` ausgeführt. Zweitens, bei "Create new file?" oder "Allow edits to file that has not been added?" standardmäßig `N` wählen, wenn die Aktion nicht bewusst gewollt ist. Drittens, vor jeder Code-Änderung `/ls` prüfen. Erstelle keine neuen Dateien und ändere keinen Python-Code.

## Konkreter nächster Aider-Befehl
`/drop`, `/read-only`, `/add`, `/ls`, `/code`

## Konkrete Shell-Prüfbefehle
`

