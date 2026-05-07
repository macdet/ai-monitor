#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import signal
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    import psutil
    PSUTIL_AVAILABLE = True
except ImportError:
    PSUTIL_AVAILABLE = False

from util.gpu_stats import collect_gpu_stats
from util.docker_stats import collect_docker_stats
from util.state_classifier import classify_snapshot
from util.ollama_control import (
    get_loaded_ollama_models,
    unload_ollama_model,
    unload_current_ollama_model,
)
from util.power_control import adjust_gpu_power
from util.policy_engine import check_policies
from util.action_dispatcher import execute_actions
from util.state_manager import update_system_state
from util.proxmox_control import query_proxmox_vms, manage_proxmox_vms


PROJECT_DIR = Path(__file__).resolve().parent
HISTORY_FILE = PROJECT_DIR / "history" / "monitor_history.jsonl"
OLLAMA_PS_URL = "http://127.0.0.1:11434/api/ps"

RUNNING = True


def handle_stop_signal(signum: int, frame: object) -> None:
    global RUNNING
    RUNNING = False


def collect_ollama_models() -> List[Dict[str, Any]]:
    try:
        import urllib.request
        import urllib.error
        
        timeout = 10
        
        with urllib.request.urlopen(OLLAMA_PS_URL, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))

        models = payload.get("models", [])
        if isinstance(models, list):
            return models

        return []

    except urllib.error.Timeout:
        print("Ollama API timeout - skipping model collection", file=sys.stderr)
        return []
    except Exception as e:
        print(f"Ollama models collection failed: {e}", file=sys.stderr)
        return []


def collect_system_stats() -> Dict[str, Any]:
    """Collect CPU load, RAM usage, and CPU temperature via /proc."""
    try:
        from util.system_stats import get_system_stats
        s = get_system_stats()
        return {
            "cpu_percent": s.cpu_percent,
            "ram_total": None,
            "ram_available": None,
            "ram_used": None,
            "ram_percent": s.memory_percent,
            "cpu_temp": s.temp_celsius,
            "error": None,
        }
    except Exception as exc:
        return {
            "cpu_percent": None,
            "ram_total": None,
            "ram_available": None,
            "ram_used": None,
            "ram_percent": None,
            "cpu_temp": None,
            "error": f"system_stats_failed: {exc!r}",
        }


def collect_proxmox_vms() -> List[Dict[str, Any]]:
    """Query Proxmox VMs via API and return CPU usage information."""
    try:
        vms = query_proxmox_vms()
        return vms
    except Exception as e:
        print(f"Proxmox VM collection failed: {e}", file=sys.stderr)
        return []


def build_snapshot() -> Dict[str, Any]:
    gpu = collect_gpu_stats()
    system_stats = collect_system_stats()

    snapshot: Dict[str, Any] = {
        "timestamp": int(time.time()),
        **gpu,
        **system_stats,
        "ollama_models": collect_ollama_models(),
        "docker": collect_docker_stats(["ollama"]),
        "proxmox_vms": collect_proxmox_vms(),
    }

    snapshot["state"] = classify_snapshot(snapshot)

    return snapshot


def append_snapshot(snapshot: Dict[str, Any]) -> None:
    HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)

    with HISTORY_FILE.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(snapshot, ensure_ascii=False) + "\n")


def print_snapshot(snapshot: Dict[str, Any]) -> None:
    models = snapshot.get("ollama_models") or []
    model_names = [
        model.get("name") or model.get("model") or "?"
        for model in models
        if isinstance(model, dict)
    ]

    print(
        " | ".join(
            [
                time.strftime("%Y-%m-%d %H:%M:%S"),
                f"edge={snapshot.get('gpu_temp')}°C",
                f"hotspot={snapshot.get('gpu_temp_junction')}°C",
                f"mem={snapshot.get('gpu_temp_memory')}°C",
                f"gpu={snapshot.get('gpu_use')}%",
                f"vram={snapshot.get('vram_percent')}%",
                f"power={snapshot.get('power_w')}W",
                f"cpu={snapshot.get('cpu_percent')}%",
                f"ram={snapshot.get('ram_percent')}%",
                f"cpu_temp={snapshot.get('cpu_temp')}°C",
                f"models={','.join(model_names) if model_names else '-'}",
                f"error={snapshot.get('gpu_error')}",
                f"docker_error={snapshot.get('docker_error')}",
            ]
        ),
        flush=True,
    )


def run_monitor(interval: float, once: bool, quiet: bool = False) -> None:
    while RUNNING:
        snapshot = build_snapshot()
        append_snapshot(snapshot)

        if not quiet:
            print_snapshot(snapshot)
        
        # Execute policy-based actions
        if snapshot.get("state") == "critical":
            execute_actions(snapshot)
        
        # Check Proxmox VM CPU usage
        vms = snapshot.get("proxmox_vms", [])
        manage_proxmox_vms(vms)

        if once:
            break

        time.sleep(interval)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="AI Monitor JSONL writer")
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Snapshots schreiben, aber keine Live-Ausgabe im Terminal anzeigen",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=5.0,
        help="Messintervall in Sekunden",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Nur einen Snapshot schreiben und beenden",
    )
    return parser.parse_args()


def main() -> int:
    signal.signal(signal.SIGINT, handle_stop_signal)
    signal.signal(signal.SIGTERM, handle_stop_signal)

    args = parse_args()
    run_monitor(interval=args.interval, once=args.once, quiet=args.quiet)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
