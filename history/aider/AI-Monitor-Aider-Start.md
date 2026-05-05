# AI-Monitor – Aider-Arbeitsaufnahme

Projektpfad:

    /mnt/ai-bulk/projects/ai-monitor

Grundregel:

    Aider schreibt.
    Die Shell prüft.
    Git entscheidet.

## Ziel dieser Session

Nur diese Datei bearbeiten:

    util/analyze_power_segments.py

Ziel ist eine minimal-invasive Erweiterung der CLI-Auswertung für AI-Monitor-Lastphasen.

Gewünschte Optionen:

    --compact
    --latest
    --since
    --only warning
    --only critical
    --profile-summary

Wichtig:

- bestehende Standardausgabe ohne Optionen muss weiter funktionieren
- keine Änderung an Thermal-Policy
- keine Änderung an Ollama-Steuerung
- keine Änderung an GPU-Erfassung
- keine neuen Dateien ohne ausdrückliche Freigabe
- keine Refactorings außerhalb dieser Datei

## Arbeitsstart Shell

Vor Aider:

    cd /mnt/ai-bulk/projects/ai-monitor
    pwd
    git status --short
    git log --oneline -3

Wenn Git unerwartete Änderungen zeigt: stoppen.

## Aider-Start

In Aider:

    /load history/aider/monitor-readonly.aider
    /ls
    /add util/analyze_power_segments.py
    /ls

Nur `util/analyze_power_segments.py` soll editierbar sein.

## Erster Auftrag an Aider

Zuerst nur analysieren:

    /ask Prüfe util/analyze_power_segments.py im Kontext des AI-Monitor-Projekts. Ziel ist eine robuste, kleine Erweiterung um --compact, --latest, --since, --only warning, --only critical und --profile-summary. Analysiere zuerst die bestehende Struktur und gib einen konkreten kleinen Umsetzungsplan. Noch keinen Code schreiben.

## Zweiter Auftrag an Aider

Erst nach Prüfung:

    /code Setze den besprochenen kleinen Plan nur in util/analyze_power_segments.py um. Bestehende Standardausgabe muss kompatibel bleiben. Keine anderen Dateien ändern.

## Prüfung danach

In der Shell:

    git status --short
    git diff -- util/analyze_power_segments.py
    python3 util/analyze_power_segments.py
    python3 util/analyze_power_segments.py --compact
    python3 util/analyze_power_segments.py --latest
    python3 util/analyze_power_segments.py --only warning
    python3 util/analyze_power_segments.py --only critical
    python3 util/analyze_power_segments.py --profile-summary

Falls Tests vorhanden sind:

    pytest
