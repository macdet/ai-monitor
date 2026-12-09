# Fehlerbericht: universal-handoff `write` schlägt bei unstaged Git-Änderungen fehl

- **Datum:** 2026-12-09
- **Komponente:** Skill `universal-handoff`, Script
  `/home/macdet/.agents/skills/universal-handoff/scripts/handoff.py`
- **Betroffener Befehl:** `handoff.py write`
- **Schwere:** mittel (Blocker für den dokumentierten Haupt-Workflow `draft` → `write`,
  sobald das Projekt unstaged Änderungen hat — also der Normalfall)

## Verhalten

`handoff.py write` bricht mit folgender Meldung ab (Exit-Code 1):

```
handoff: git: eine aussagekräftige, kurze Zeile erwartet.
```

Der Handoff-Block wird dabei **nicht** geschrieben; die Zieldatei bleibt unverändert.

## Reproduktion

1. In einem Git-Repository eine Datei ändern, aber nicht stagen:
   `git status --porcelain` zeigt ` M README.md` (Statuscode mit führendem Leerzeichen).
2. `handoff.py draft --root <repo>` ausführen → OK.
3. Entwurf modifizieren und per `handoff.py write --root <repo>` zurückspielen →
   Abbruch mit der obigen Meldung.

Ohne unstaged Changes (sauberer Working Tree) funktioniert `write` erwartungsgemäß.
Die Teilbefehle `snapshot`, `validate` und `resume` sind nie betroffen.

## Ursache

In `git_lines()` (Zeile 212 des Scripts) wird der Porcelain-Status-Eintrag so
verarbeitet:

```python
result.append(f"{entry[:2].decode()} | {path}")
```

Bei unstaged modifications liefert `git status --porcelain=v1 -z` Einträge im
Format ` M <pfad>` — das Statusfeld besteht aus **zwei Zeichen, davon das erste
ist ein Leerzeichen** (X = Index-Status, Y = Worktree-Status). Der so erzeugte
String ` M | README.md` beginnt damit mit einem Leerzeichen.

`safe_line()` (Zeile 74–76) exige jedoch:

```python
require(isinstance(value, str) and 0 < len(value) <= maximum and value == value.strip(), ...)
```

`" M | README.md" != " M | README.md".strip()` → `ValueError`, der von `main()`
als `handoff: git: eine aussagekräftige, kurze Zeile erwartet.` ausgegeben wird.

Betroffen sind alle Statuscodes mit führendem Leerzeichen, u. a. ` M`, ` D`,
` T` (sowie Merge-Konflikte in der zweiten Spalte).

## Auswirkung

- `write` ist unbenutzbar, sobald im Projekt unstaged Änderungen existieren.
- Der dokumentierte Ablauf `draft` → editieren → `write` ist damit blockiert.
- Stille Fehlannahme möglich: Aufrufer könnte meinen, der Checkpoint sei
  geschrieben, obwohl das Script mit Exit-1 abbruch.

## Workaround (angewendet in diesem Projekt)

Das Skill-Script wurde **nicht** geändert. Stattdessen wurde der
Handoff-Block manuell im identischen v1-Format erzeugt, indem das Skill-Script
als Modul importiert und `render()` direkt auf den vollständigen Record
(inkl. sauber konstruierter `git`-Zeilen ohne führendes Leerzeichen) aufgerufen
wird; `validate` und `resume` wurden anschließend zur Prüfung genutzt.

```python
import importlib.util, json, sys
spec = importlib.util.spec_from_file_location(
    "ho", "/home/macdet/.agents/skills/universal-handoff/scripts/handoff.py")
ho = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ho)
record = json.load(open("record.json"))   # vollständiger v1-Record inkl. git
block = ho.render(record)                 # validiert und rendert v1-Block
# Block in die Zieldatei zwischen/outside den Marker einsetzen
```

## Vorgeschlagener Fix (nichtimplemented, Skill-Script bleibt unverändert)

In `git_lines()` das führende Leerzeichen im Statusfeld entfernen, z. B.:

```python
result.append(f"{entry[:2].decode().strip()} | {path}")
```

Alternativ die beiden Spalten explizit trennen (`entry[0]`/`entry[1]`) und nur
nicht-leere Codes ausgeben. Der Fix sollte mit einem Test abgedeckt werden, der
einen Repository-Zustand mit ` M`-Eintrag simuliert.