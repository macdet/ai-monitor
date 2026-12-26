# Änderungslog (docs/changes/)

Zentrales Log für inhaltlich relevante Änderungen an ai-monitor.

## Zweck

- Nachvollziehbarkeit: Wer/was hat wann was geändert und warum?
- Schutz gegen unkontrollierte Änderungen (siehe AGENTS.md, Grundregel "erst lesen, dann erklären, dann minimal ändern, dann kontrollieren").
- Ersatz für verstreute Commit-Messages mit schlechten Subjekts (z. B. Commit `a46c5ac`).

## Pflichten

- **Vor** einer inhaltlichen Änderung: neuen Eintrag mit Status `geplant` anlegen (kurz, 2–4 Zeilen).
- **Nach** der Änderung: Status auf `umgesetzt` setzen, "Geänderte Dateien" und "Verifikation" ergänzen.
- Keine Secrets, keine `.env`-Werte, keine Token in Einträgen.
- Ein Eintrag pro logischem Änderungsvorhaben, auch wenn es mehrere Dateien betrifft.
- Alte Einträge werden nicht gelöscht; fehlerhafte Einträge werden mit `Status: verworfen` markiert.

## Dateinamen

`JJJJ-MM-TT-kurzname.md` — Datum = Tag der Umsetzung (bei geplantem Eintrag: Tag der Anlegung).

## Vorlage

```markdown
# TT.MM.JJJJ – <Titel>

Status: geplant | umgesetzt | verworfen
Autor: <agent/user>

## Motivation

Warum ist die Änderung nötig?

## Geplante / umgesetzte Änderungen

- Datei/Modul: was wurde geändert (1–2 Sätze pro Datei)

## Verifikation

- Wie wurde die Änderung geprüft (Syntaxcheck, Testlauf, Diff)?
- Ergebnis.

## Offene Punkte / Risiken

- Was bleibt bewusst offen? Welche Risiken bestehen?
```

## Index (neueste zuerst)

| Datum | Titel | Status | Datei |
|---|---|---|---|
| 2026-10-08 | Thermal- & Alert-Policy in monitor.py | umgesetzt | [2026-10-08-monitor-thermal-alerts.md](2026-10-08-monitor-thermal-alerts.md) |
