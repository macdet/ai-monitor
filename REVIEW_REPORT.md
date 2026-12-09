# Code-Review: Branch `ai-observatory-mvp` vs. `master`

**Datum:** 2026-12-09 · **Reviewer:** OpenCode (unabhängiges Review) · **HEAD:** `d314df9`
**Auftrag:** Korrektheit, Fehlalarme, Datenverlust/Dedup, Ressourcen, Sicherheit, Tests, Dauerbetrieb — ohne Änderungen, ohne Merge.

---

## 1. Umfang und Methode

- **Diff:** `git diff master...ai-observatory-mvp` → 6 Commits, 22 Dateien, +3133/−47.
- **Vollständig gelesen:** `src/config.py` (28 Z.), `src/collectors/llamaswap_collector.py` (217), `src/collectors/collector.py` (94), `src/database/schema.py` (392), `src/diagnostic/engine.py` (509), `src/cli/main.py` (381), `src/main.py`, `setup.py`, `requirements.txt`, `.gitignore`-Diff.
- **Tests:** `uv run pytest` → **98 passed, 4 failed**. Die 4 Fehler betreffen ausschließlich `tests/test_monitor_integration.py` (Vorbestands-Bug `monitor.py:52`, `urllib.error.Timeout`); Diff gegen master in diesem Bereich = 0 Zeilen → **nicht branch-verursacht**, außerhalb des Review-Umfangs.
- **DB-Inspektion (live, read-only):** `data/ai_observatory.db` → 587 Requests (request_id 1884–2470, alle distinct, keine NULL-Timestamps), 8 Modelle, 4 System-Messungen. Alt-Zeilen id 1–2 mit Wert `31` (VRAM-Parser-Bug Vor-Fix) bestätigt vorhanden, harmlos solang sie nicht die letzte Messung sind (Regel bewertet nur die letzte Zeile).
- **Secret-Scan:** `grep -rniE "token|password|secret|api[_-]?key|bearer"` über `src/` + `tests/` → keine Treffer (nur Metrik-Namen wie `input_tokens`).

## 2. Merge-Empfehlung

> **Mergebar — mit zweiFollow-ups direkt nach dem Merge.**

Keine P0-Befunde. Der Code ist qualitativ hoch: die zwei großen Fehlalarm-Klassen (VRAM-Parser, MODEL_MISMATCH) sind belegt behoben, 88 neue Tests sind grün, alle Schwellwerte sind live verifiziert. Die beiden P1-Punkte sind **keine Merge-Blocker**, müssen aber vor bzw. unmittelbar nach dem Dauerbetrieb abgearbeitet werden:

1. **P1-1** (Dedup-Annahme `request_id`-Monotonie) verifizieren oder absichern.
2. **P1-2** (keine Scheduling-Einheit) einrichten, sobald Dauerbetrieb statt manueller/cron-Ausführung gewollt ist.

## 3. Bewertung der sieben Review-Bereiche

| Bereich | Urteil | Anmerkung |
|---|---|---|
| Messwerte/Diagnose-Korrektheit | ✅ gut | VRAM-Fix korrekt und dokumentiert; live verifiziert 22,79/25,75 GB (88,5 %) deckt sich mit `rocm-smi`; `slow_request`-Erwartungsformel live 48/48 verifiziert; `_parse_ts` parst beide Zeitstempel-Formate robust, nicht parsebar → `historical` |
| Fehlalarme/Schweregrade | ✅ gut | `model_mismatch` zählt nur erfolgreiche Requests (404-Tippfehler laufen nur noch über `http_error`); `unloaded` wird nicht bewertet; `cache_loss` sitzungsgebunden + mindestens 500 Input-Tokens, Formulierung „Möglicher Cache-Verlust"; Severity-Mapping plausibel (5xx=high, >30 s=high, 80/90 %-Schwellen) |
| Datenverlust/Dedup | ⚠️ bedingt | Dedup via `UNIQUE(request_id)` + `INSERT OR REPLACE` korrekt, **sofern** IDs monoton steigen — Annahme ungeprüft (P1-1); `prune_requests` begrenzt Requests auf 10 000; `system_metrics` ohne Retention (P2-1) |
| Ressourcen | ✅ überwiegend | `ACTIVITY_LIMIT=500` (server-seitiges Limit verifiziert), Retries nur bei Netzwerkfehlern mit Backoff 1/2/4 s; `get_stats()` pro Zyklus ungenutzt (P2-2); Worst-Case-Zyklus bei Serverausfall ~3 min (siehe P1-2); RAM/DB-Wachstum beherrschbar |
| Sicherheit/Datenschutz | ✅ gut | Keine Secrets im Code; SQL durchgehend parametrisiert (einzige f-Strings in `get_db_stats` sind hartkodierte Tabellennamen); `data/` in `.gitignore`; DB speichert **nur Metadaten** (kein Prompt-/Response-Inhalt, `has_capture` ist nur ein Flag); `LLAMASWAP_URL` im Tailscale-CGNAT-Bereich (intern), HTTP im Tailnet vertretbar; DB-Rechte 644 (lokaler Einzelnutzer, ok) |
| Testabdeckung | ✅ gut | 88 neue Tests: schema 16, collector 17, diagnostic 36, CLI 19 — alle grün. Lücken: kein Test für ID-Reset-Szenario (P1-1), kein Dauerbetrieb-Test (existiert nicht) |
| Dauerbetrieb | ⚠️ offen | `collect` ist One-Shot; kein systemd-Timer für `aiobs` in `deploy/systemd/` (dort nur `ai-thermal-guard.service`); `POLLING_INTERVAL` (config.py:11) wird nirgends verwendet (Tott-Config, siehe P1-2/P2-7) |

## 4. Befunde (priorisiert)

### P0 — keine

### P1-1 · Datenverlust-Risiko: Dedup-Annahme `request_id`-Monotonie (ungeprüft)

`src/database/schema.py:40-58` (`request_id INTEGER UNIQUE`) und `:117-137` (`INSERT OR REPLACE`), aufgerufen aus `src/collectors/collector.py:52`.

`INSERT OR REPLACE` ersetzt bei gleichem `request_id` die vorhandene Zeile. Das ist korrekte Deduplizierung **nur, wenn** llama-swap-Request-IDs monoton steigen und bei einem Service-Neustart **nicht** auf klein zurücksetzen. Fällt der Counter z. B. bei einem llama-swap-Restart auf 1 zurück, würden neue Requests alte Zeilen derselben ID **still überschreiben** (Datenverlust alter Historie, Zeile zeigt dann neuen Zeitstempel).

- **Evidenz aktuell:** DB sauber — 587/587 distinct, IDs 1884–2470 steigen monoton mit den Zeitstempeln, kein ID < 1000 im Fenster.
- **Evidenz fehlend:** Verhalten über einen llama-swap-Restart wurde nicht getestet (bewusst nicht durchgeführt — kein Merge/Änderung im Review).
- **Empfehlung:** (a) ID-Semantik über einen Restart verifizieren; (b) falls Reset möglich: ID-Regression erkennen (neue Zeile mit `request_id < MAX(request_id)` und neuerem Zeitstempel → als neu einfügen statt ersetzen) oder IDs nach Uptime/Start-Ära namenspaced; (c) minima: Annahme im Code dokumentieren + Regressionstest.

### P1-2 · Dauerbetrieb: keine Scheduling-Einheit, `POLLING_INTERVAL` tot

- `src/config.py:11` definiert `POLLING_INTERVAL=30`, es referenziert aber **nirgends** Code (grep bestätigt).
- Kein systemd-Timer/Service für `aiobs collect` im Repo (`deploy/systemd/` enthält nur `ai-thermal-guard.service`); `src/main.py` ruft nur die einmalige CLI.
- Worst-Case-Dauer bei ausgefallener llama-swap-Verbindung: ~3 min pro Zyklus (4 Endpoints × 4 Versuche × (10 s Timeout + Backoff 1+2+4 s)). Ein externer 30-s-Takt muss das aushalten (Überlappung vermeiden).

**Empfehlung:** vor Dauerbetrieb `deploy/systemd/aiobs-collect.service` + `aiobs-collect.timer` (Typ=oneshot, `OnCalendar`/`Persistent=true`) ergänzen — stand schon im Handoff-Backlog. Solange `collect` manuell/per externem Cron läuft, ist das kein Merge-Blocker; die tote `POLLING_INTERVAL`-Config dann entfernen oder verdrahten (P2-7).

### P2 — Verbesserungen (unkritisch)

1. **P2-1 · `system_metrics` ohne Retention** (`schema.py:74-90`, `insert_system_metrics:179`): unbegrenztes Wachstum, ~2880 Zeilen/Tag bei 30-s-Polling ≈ 126 MB/Jahr. Analog `prune_requests` eine `prune_system_metrics` ergänzen (z. B. 30 Tage).
2. **P2-2 · `get_stats()` pro Zyklus ungenutzt** (`llamaswap_collector.py:197-200`, `collect_all:202-210`): wird bei jedem `collect_and_store` abgefragt, aber nie persistiert/verwendet — unnötiger HTTP-Aufruf (+ potenzielle Retry-Verzögerung). Entfernen oder speichern.
3. **P2-3 · Zwei Zeitstempel-Formate**: `requests.timestamp` = `…Z` (API-Format), `system_metrics.timestamp` = `…+00:00` (`_utc_now_iso`, `schema.py:20-22`). SQL-Vergleiche (`timestamp >= ?`, `ORDER BY timestamp`) sind nur innerhalb einer konsistenten Formatfamilie sicher — aktuell pro Tabelle gegeben und verifiziert; engine-`_parse_ts` ist robust beides. Formate normalizeen oder explizit dokumentieren, damit spätere Cross-Table-Vergleiche nicht brechen.
4. **P2-4 · Stille Trunkierung in der Engine** (`engine.py:166`, `limit=5000`): bei > 5000 Requests im Fenster (max. 10 000 via `MAX_REQUESTS`) werden die ältesten übersehen → Befunde könnten unter-reportet laufen. Limit an `MAX_REQUESTS` angleichen oder konfigurierbar machen.
5. **P2-5 · Substring-Matching in `insert_system_metrics`** (`schema.py:197-217`): `'llamaswap_…' in key` statt exakter Key-Zuordnung; der Collector mittelt bereits pro Metrikname — für Multi-GPU falsch (aktuell eine RX 7900 XTX, ok) und potenziell fragil, sobald ein Metrikname Präfix eines anderen ist. Auf exakte Keys umstellen.
6. **P2-6 · `INSERT OR REPLACE`-Nebenwirkungen**: `id` ändert sich und `created_at` wird bei jedem Update zurückgesetzt → `get_model_status` (`ORDER BY created_at DESC`) spiegelt letzten Update statt Schaffung; veralteter Kommentar „Entferne eventuelle None-Werte" (`schema.py:116`) wird nicht umgesetzt; fehlt ein API-`id`-Wert, ist `request_id NULL` möglich und SQLite behandelt NULL bei UNIQUE als distinct → Duplikate. Kosmetisch/robustheitsmäßig nachschärfen.
7. **P2-7 · Tote Config** `POLLING_INTERVAL` (siehe P1-2).
8. **P2-8 · Kosmetika:** `memory_usage`-Message nennt immer die-Warn-Schwelle (80 %), auch bei CRITICAL (`engine.py:434-435`); `requirements.txt` ohne trailing newline; SQLite im Default-Journal-Modus (kein WAL) — bei Single-Writer + gelegentlichen Readern risikoarm, `busy_timeout`/WAL als Option.

## 5. Stärkepunkte (belegbar)

- **VRAM-Parser-Fix** (`_parse_prom_line`, quote-bewusst inkl. Escapes) korrekt, gut dokumentiert, live gegen `rocm-smi` verifiziert; Alt-Zeilen-Wert `31` als Vor-Fix-Artefakt identifiziert.
- **Fehlalarm-Behebungen sound**: Mismatch nur bei erfolgreichen Requests; `slow_request` nur bei nicht durch Token-Volumen erklärbarer Dauer; `cache_loss` erst ab 500 Tokens + Nachweis aktiver Sitzung; `unloaded` bewusst ausgenommen.
- **Gruppierung** mit `count`/`first_seen`/`last_seen`/`example_request_ids` (max. 5) statt Einzelbefund-Schwemme; `current`/`historical`-Trennung mit Frischefenster (`--current-hours`).
- **Doctor**: Kompaktmodus + `--verbose`, alle Befunde und Zusammenfassung nach stdout (übersteht Pipes), Exit-Code 1 bei HIGH, separate Konnektivitäts- und DB-Prüfung.
- **Robustheit Collector**: Timeout 10 s, Retries nur bei Verbindungs-/Timeout-Fehlern (4xx/5xx bewusst nicht), exponentieller Backoff, `last_errors`-Sammeln.
- **Sicherheit**: parametrisierte SQL, keine Secrets, `data/` ignoriert, nur Metadaten in der DB.
- **Tests**: 88 neue, alle grün; Abdeckung über Schema/Collector/Diagnostic/CLI verteilt.

## 6. Abgrenzungen / Hinweise

- Die 4 fehlgeschlagenen Tests (`test_monitor_integration.py`) sind **Vorbestand auf master** (0-Zeilen-Diff im Branch) und wurden bewusst nicht angefasst; separater Fix nach Projekt-Backlog (`monitor.py:52`).
- Optionale Alt-Daten-Bereinigung der GPU-Zeilen id 1–2 (Wert 31) bleibt offenes Handoff-Backlog; im aktuellen Zustand wirkungslos.
- Review erfolgte **ohne Änderungen und ohne Merge**; Working tree bleibt sauber (dieser Bericht ist die einzige, ungetrackte neue Datei).

---

*Erstellt im Rahmen des unabhängigen Reviews; keine Code- oder Merge-Aktion durchgeführt.*