# AI Observatory — Deployment, Update und Rollback

Stand: 2026-12-09. Produktivbetrieb als **systemd-User-Units** (kein sudo),
isolierter Produktiv-Venv, dauerhafte Datenbank außerhalb des Checkouts.

## Komponenten und Pfade

| Komponente | Pfad |
| --- | --- |
| Code (Produktion) | `/mnt/ai-bulk/projects/ai-monitor` (Branch `master`) |
| Units (installiert) | `~/.config/systemd/user/aiobs-collect.{service,timer}` |
| Units (Quelle) | `deploy/systemd/` im Repo |
| Venv (Produktion) | `/mnt/ai-bulk/projects/ai-observatory/.venv` |
| Datenbank (Produktion) | `/mnt/ai-bulk/projects/ai-observatory/ai_observatory.db` |
| Sicherungsablage | `/mnt/ai-bulk/projects/ai-observatory/backups/` (chmod 700) |
| flock-Lock | `/run/user/1000/aiobs-collect.lock` (User-Runtime, tmpfs) |
| User-Journal | `journalctl --user -u aiobs-collect.service` |

Abgrenzung: Der Root-`.venv` des Haupt-Checkouts und der System-Service
`ai-monitor.service` gehören zum Altprojekt und werden von diesem Deployment
**nicht** berührt. Der AI-Observatory-Erhebungsdienst ist davon unabhängig.

Voraussetzung für dauerhaften Betrieb ohne Login:
`loginctl show-user macdet -p Linger` → `Linger=yes` (auf aibox gesetzt).

## Installation (einmalig, 2026-12-09 durchgeführt)

```bash
cd /mnt/ai-bulk/projects/ai-monitor
# 1. Units installieren
install -D -m 644 deploy/systemd/aiobs-collect.service ~/.config/systemd/user/aiobs-collect.service
install -D -m 644 deploy/systemd/aiobs-collect.timer ~/.config/systemd/user/aiobs-collect.timer
# 2. Isoliertes Venv mit exakten Lock-Versionen (ohne Dev-Groups)
UV_PROJECT_ENVIRONMENT=/mnt/ai-bulk/projects/ai-observatory/.venv uv sync --frozen --no-dev
# 3. Aktivieren
systemctl --user daemon-reload
systemctl --user enable --now aiobs-collect.timer
```

Der Timer startet den Dienst minütlich (`OnBootSec=60`,
`OnUnitActiveSec=1min`); der Dienst ist ein `oneshot` mit `flock -n`-Overlap-
Schutz und `TimeoutStartSec=120`.

## Verifikation / Beobachtung

```bash
# Timer und nächste Ausführung
systemctl --user list-timers aiobs-collect.timer
# Letzte Zyklen im User-Journal
journalctl --user -u aiobs-collect.service -n 20
# DB-Wachstum und Integrität
sqlite3 /mnt/ai-bulk/projects/ai-observatory/ai_observatory.db \
  "SELECT COUNT(*) FROM requests; PRAGMA integrity_check;"
# Diagnose-Kommando der Anwendung
/mnt/ai-bulk/projects/ai-observatory/.venv/bin/python -m src.cli.main \
  --db /mnt/ai-bulk/projects/ai-observatory/ai_observatory.db doctor
```

Erwartung pro Zyklus: Journalzeile `Gespeichert: {"requests": …, "models": …}`
und `Finished aiobs-collect.service` mit Exit 0. Deduplikation läuft über den
Unique-Index `idx_requests_dedup (request_id, timestamp)` — Mehrfach-
übernahme derselben llama-swap-Datensätze erzeugt keine Duplikate.

## Update (Code oder Units ändern)

1. **Sicherung vorab** (datiert, in die dauerhafte Ablage):

   ```bash
   TS=$(date +%Y%m%d-%H%M%S)
   BK=/mnt/ai-bulk/projects/ai-observatory/backups
   sqlite3 /mnt/ai-bulk/projects/ai-observatory/ai_observatory.db \
     ".backup '$BK/ai_observatory.db.bak-$TS'"
   mkdir -p "$BK/aiobs-units-$TS"
   cp -a deploy/systemd/aiobs-collect.service deploy/systemd/aiobs-collect.timer \
     "$BK/aiobs-units-$TS/"
   ```

2. **Code aktualisieren** (im Haupt-Checkout, z. B. Merge/Fast-forward auf
   `master`), dann Tests:

   ```bash
   cd /mnt/ai-bulk/projects/ai-monitor
   uv run --with pytest pytest tests/test_aiobs_cli.py tests/test_aiobs_collector.py \
     tests/test_aiobs_deploy.py tests/test_aiobs_diagnostic.py tests/test_aiobs_schema.py
   ```

3. **Venv aktualisieren**, wenn sich `uv.lock` geändert hat:

   ```bash
   UV_PROJECT_ENVIRONMENT=/mnt/ai-bulk/projects/ai-observatory/.venv uv sync --frozen --no-dev
   ```

4. **Units aktualisieren**, wenn sich `deploy/systemd/` geändert hat:

   ```bash
   install -D -m 644 deploy/systemd/aiobs-collect.service ~/.config/systemd/user/
   install -D -m 644 deploy/systemd/aiobs-collect.timer ~/.config/systemd/user/
   systemctl --user daemon-reload
   systemctl --user restart aiobs-collect.timer   # oder: systemctl --user start aiobs-collect.service
   ```

5. **Funktion prüfen**: ein manueller Lauf (`systemctl --user start
   aiobs-collect.service`), Journal und DB-Zähler kontrollieren.

## Rollback

### Rollback des Codes

```bash
cd /mnt/ai-bulk/projects/ai-monitor
git log --oneline -5                      # Zielstand heraussuchen
git revert <commit>                       # oder: git checkout <commit> -- . (notfall)
```

Anschließen Venv-Update (Schritt 3 oben) und ein manueller Testlauf.
Der Branch `ai-observatory-mvp` (Merge-Quelle) zeigt auf `d79fed8` und ist
somit identisch mit `master`. Bei Verlust des Arbeitsstands hilft das Git-
Bundle aller Refs aus der Sicherungsablage
(`ai-monitor-all-refs-*.bundle`): `git clone <bundle> <pfad>`.

### Rollback der Units

Die installierten Units sind 1:1 Kopien von `deploy/systemd/`; ein
`git checkout <alterer-stand> -- deploy/systemd` plus erneutes `install`
(Schritt 4 oben) und `systemctl --user daemon-reload` stellt den Previous
State wieder her. Datiate Kopien vorheriger Unit-Stände liegen in
`/mnt/ai-bulk/projects/ai-observatory/backups/aiobs-collect.*.bak-*`.

### Rollback der Datenbank

```bash
systemctl --user stop aiobs-collect.timer
BK=/mnt/ai-bulk/projects/ai-observatory/backups
ls -la "$BK"/ai_observatory.db.bak-*      # gewählten Stand prüfen
sha256sum -c "$BK"/SHA256SUMS-*.txt 2>/dev/null || true   # Integrität der Backups
cp "$BK/ai_observatory.db.bak-<ZEITSTEMPEL>" /mnt/ai-bulk/projects/ai-observatory/ai_observatory.db
systemctl --user start aiobs-collect.timer
```

### Totale Deaktivierung

```bash
systemctl --user disable --now aiobs-collect.timer
rm ~/.config/systemd/user/aiobs-collect.{service,timer}
systemctl --user daemon-reload
```

Datenbank und Sicherungsablage bleiben unangetastet.

## Sicherungen

Dauerhafte Ablage: `/mnt/ai-bulk/projects/ai-observatory/backups/` (chmod
700). Enthalten u. a. (Stand 2026-12-09, Timestamp `20261209-203926`):

- `ai_observatory.db.bak-*` — DB-Snapshots via `sqlite3 .backup`
- `ai_observatory.db.worktree-original-*` — Original-DB aus dem
  Feature-Worktree (vor dessen Entfernung)
- `ai-monitor-all-refs-*.bundle` — komplette Git-Historie aller Refs
- `aiobs-collect.{service,timer}.bak-*` — Unit-Stände
- `SHA256SUMS-*.txt` — Prüfsummen-Manifest (Verifikation: `sha256sum -c`)

Empfehlung: vor jedem Update und Unit-Wechsel einen datierten DB-Snapshot anlegen.