#!/usr/bin/env python3
"""Kürzt history/monitor_history.jsonl auf die letzten N Tage.

Verwendung:
    python3 scripts/prune_history.py --dry-run          # nur anzeigen
    python3 scripts/prune_history.py                     # tatsächlich kürzen
    python3 scripts/prune_history.py --retention-days 1  # anderes Fenster

Aufbewahrung standardmäßig aus $HISTORY_RETENTION_DAYS (Fallback: 7 Tage).
Ältere Zeilen werden endgültig verworfen. Race-sicher gegenüber dem laufenden
Monitor (siehe util/history_rotation.py).
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from util.history_rotation import prune_history_file  # noqa: E402

PROJECT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_HISTORY = PROJECT_DIR / "history" / "monitor_history.jsonl"


def _default_retention() -> float:
    try:
        return float(os.getenv("HISTORY_RETENTION_DAYS", "7"))
    except ValueError:
        return 7.0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--path", type=Path, default=DEFAULT_HISTORY,
        help="Pfad zur JSONL-History (Standard: history/monitor_history.jsonl)",
    )
    parser.add_argument(
        "--retention-days", type=float, default=_default_retention(),
        help="Aufbewahrungsfenster in Tagen (Standard: $HISTORY_RETENTION_DAYS oder 7)",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Nur anzeigen, was gekürzt würde – Datei nicht verändern",
    )
    args = parser.parse_args()

    stats = prune_history_file(
        args.path, args.retention_days, dry_run=args.dry_run
    )

    mode = "DRY-RUN" if args.dry_run else ("gekürzt" if stats["pruned"] else "unverändert")
    print(f"[{mode}] {args.path}")
    print(f"  Aufbewahrung: {args.retention_days:g} Tage")
    print(f"  Zeilen behalten: {stats['kept']}  entfernt: {stats['removed']}")
    if stats["unparseable_kept"]:
        print(f"  (nicht parsebar, behalten: {stats['unparseable_kept']})")
    print(
        f"  Größe: {stats['bytes_before'] / 1e6:.1f} MB"
        f" -> {stats['bytes_after'] / 1e6:.1f} MB"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
