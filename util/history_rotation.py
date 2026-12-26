"""Rotation/Kürzung der Monitor-History (JSONL).

Hält nur die letzten ``retention_days`` Tage in der Live-Datei; ältere Zeilen
werden verworfen. Der Monitor schreibt die Datei fortlaufend im Append-Modus,
darum arbeitet ``prune_history_file`` race-sicher:

1. Es wird zeilenweise gefiltert in eine temporäre Datei geschrieben.
2. Zeilen, die *während* des Prunes neu angehängt wurden, werden am Ende
   wieder übernommen (Tail-Nachlese ab dem gelesenen Byte-Offset).
3. Erst dann ersetzt ein atomarer ``os.replace`` die Originaldatei.

Nicht parsebare Zeilen und Zeilen ohne ``timestamp`` werden **behalten**, damit
nie Daten verloren gehen, die wir nur nicht interpretieren können.
"""

from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

SECONDS_PER_DAY = 86_400


def prune_history_file(
    path: Path,
    retention_days: float,
    now_ts: float | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Kürzt ``path`` auf die letzten ``retention_days`` Tage.

    Gibt eine Statistik zurück. Bei ``dry_run`` wird die Datei nicht verändert,
    nur gezählt. ``retention_days <= 0`` deaktiviert das Kürzen (No-op).
    """
    now_ts = time.time() if now_ts is None else now_ts
    stats: dict[str, Any] = {
        "kept": 0,
        "removed": 0,
        "unparseable_kept": 0,
        "bytes_before": 0,
        "bytes_after": 0,
        "pruned": False,
    }

    if retention_days <= 0 or not path.exists():
        if path.exists():
            stats["bytes_before"] = stats["bytes_after"] = path.stat().st_size
        return stats

    stats["bytes_before"] = path.stat().st_size
    cutoff = now_ts - retention_days * SECONDS_PER_DAY
    tmp = path.with_name(path.name + ".prune.tmp")

    bytes_read = 0
    kept = removed = unparseable = 0

    with path.open("rb") as src, tmp.open("wb") as dst:
        for raw in src:
            if not raw.endswith(b"\n"):
                # Angebrochene letzte Zeile (Writer mitten im Append):
                # nicht anfassen, die Tail-Nachlese holt sie vollständig.
                break
            bytes_read += len(raw)
            stripped = raw.strip()
            if not stripped:
                continue
            try:
                ts = json.loads(stripped).get("timestamp")
            except (ValueError, AttributeError):
                dst.write(raw)
                kept += 1
                unparseable += 1
                continue
            if ts is None or ts >= cutoff:
                dst.write(raw)
                kept += 1
            else:
                removed += 1

        # Tail-Nachlese: alles, was seit Beginn neu angehängt wurde.
        with path.open("rb") as fresh:
            fresh.seek(bytes_read)
            extra = fresh.read()
        if extra:
            dst.write(extra)

    stats["kept"] = kept
    stats["removed"] = removed
    stats["unparseable_kept"] = unparseable
    stats["bytes_after"] = tmp.stat().st_size

    if dry_run or removed == 0:
        tmp.unlink(missing_ok=True)
        if removed == 0:
            stats["bytes_after"] = stats["bytes_before"]
        return stats

    os.replace(tmp, path)
    stats["pruned"] = True
    stats["bytes_after"] = path.stat().st_size
    return stats


def _read_last_prune_ts(state_path: Path) -> float:
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
        return float(data.get("last_prune_ts", 0.0))
    except (FileNotFoundError, ValueError, TypeError):
        return 0.0


def _write_last_prune_ts(state_path: Path, ts: float) -> None:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(
        json.dumps({"last_prune_ts": ts}), encoding="utf-8"
    )


def maybe_prune_history(
    path: Path,
    retention_days: float,
    state_path: Path,
    now_ts: float | None = None,
    min_interval_s: float = SECONDS_PER_DAY,
) -> dict[str, Any] | None:
    """Kürzt höchstens einmal pro ``min_interval_s`` (Standard: täglich).

    Fehler werden geloggt, aber nie geworfen — der Aufrufer (Monitor-Loop)
    darf dadurch nicht abstürzen. Gibt die Statistik zurück, oder ``None``,
    wenn (noch) nicht fällig bzw. bei einem gefangenen Fehler.
    """
    now_ts = time.time() if now_ts is None else now_ts
    try:
        last = _read_last_prune_ts(state_path)
        if now_ts - last < min_interval_s:
            return None
        stats = prune_history_file(path, retention_days, now_ts=now_ts)
        _write_last_prune_ts(state_path, now_ts)
        if stats.get("pruned"):
            logger.info(
                "History gekürzt: %d Zeilen entfernt, %d behalten (%.1f -> %.1f MB)",
                stats["removed"],
                stats["kept"],
                stats["bytes_before"] / 1e6,
                stats["bytes_after"] / 1e6,
            )
        return stats
    except OSError as exc:
        logger.error("History-Rotation fehlgeschlagen: %s", exc)
        return None
