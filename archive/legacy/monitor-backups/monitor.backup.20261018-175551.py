#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import signal
import sys
import time
from pathlib import Path
from typing import Any

try:
    import psutil
    PSUTIL_AVAILABLE = True
except ImportError:
    PSUTIL_AVAILABLE = False

from util.gpu_stats import collect_gpu_stats
from util.docker_stats import collect_docker_stats
from util.state_classifier import classify_snapshot
from util.thermal_policy import ThermalPolicy, GpuTemps
from util.alert_policy import AlertPolicy, SystemState, AlertEvent
from util.action_policy import ActionPolicy

PROJECT_DIR = Path(__file__).resolve().parent
HISTORY_FILE = PROJECT_DIR / "history" / "monitor_history.jsonl"
OLLAMA_PS_URL = "http://127.0.0.1:11434/api/ps"

RUNNING = True
STARTUP_ALERT_SENT = False
from util.alerts import send_ntfy_alerts


def handle_stop_signal(signum: int, frame: object) -> None:
    global RUNNING
    RUNNING = False


def collect_ollama_models() -> list[dict[str, Any]]:
    try:
        import urllib.request
        import urllib.error
        
        # Use longer timeout to handle network delays
        timeout = 10
        
        with urllib.request.urlopen(OLLAMA_PS_URL, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))

        models = payload.get("models", [])
        if isinstance(models, list):
            return models

        return []

    except urllib.error.Timeout:
        # Log and return empty list on timeout
        print("Ollama API timeout - skipping model collection", file=sys.stderr)
        return []
    except Exception as e:
        print(f"Ollama models collection failed: {e}", file=sys.stderr)
        return []


def collect_system_stats() -> dict[str, Any]:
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

def collect_proxmox_vms() -> list[dict[str, Any]]:
    """Query Proxmox VMs via API and return CPU usage information."""
    try:
        # This is a placeholder implementation - in a real implementation,
        # you would need to:
        # 1. Authenticate with Proxmox API
        # 2. Query the VM list
        # 3. Get CPU usage for each VM
        # 4. Return VM data with CPU usage
        
        # For now, we'll return an empty list as a placeholder
        return []
    except Exception as e:
        print(f"Proxmox VM collection failed: {e}", file=sys.stderr)
        return []

def check_proxmox_cpu_usage(vms: list[dict[str, Any]]) -> None:
    """Check if any VM has CPU usage over 80% and issue warning."""
    for vm in vms:
        cpu_percent = vm.get("cpu", 0)
        if cpu_percent > 80:
            print(f"⚠️  Warnung: VM {vm.get('name', 'unknown')} CPU usage is {cpu_percent}% (threshold: 80%)", flush=True)

def build_snapshot() -> dict[str, Any]:
    gpu = collect_gpu_stats()
    system_stats = collect_system_stats()

    snapshot: dict[str, Any] = {
        "timestamp": int(time.time()),
        **gpu,
        **system_stats,
        "ollama_models": collect_ollama_models(),
        "docker": collect_docker_stats(["ollama"]),
        "proxmox_vms": collect_proxmox_vms(),
    }

    snapshot["state"] = classify_snapshot(snapshot)

    return snapshot


def evaluate_thermal_and_alerts(
    snapshot: dict[str, Any],
    thermal_policy: ThermalPolicy,
    alert_policy: AlertPolicy,
    action_policy: ActionPolicy,
    recent_restart_count: int = 0,
    startup_alert_sent: bool = False,
) -> tuple[list[str], bool]:
    """
    Evaluates thermal state and generates alerts.
    
    Returns:
        tuple: (list of alert messages, updated startup_alert_sent flag)
    """
    alerts: list[str] = []
    
    # 1. Thermal evaluation
    gpu_temps = GpuTemps(
        edge=snapshot.get("gpu_temp"),
        hotspot=snapshot.get("gpu_temp_junction"),
        mem=snapshot.get("gpu_temp_memory"),
    )
    
    thermal_decision = thermal_policy.evaluate(
        temps_raw=gpu_temps
    )
    
    # Store thermal decision in snapshot for history
    snapshot["thermal"] = {
        "state": thermal_decision.state,
        "temperature_c": thermal_decision.temperature_c,
        "should_warn": thermal_decision.should_warn,
        "should_unload": thermal_decision.should_unload,
        "reason": thermal_decision.reason,
    }
    
    # 2. Alert evaluation
    ollama_error = snapshot.get("ollama_error")
    ollama_hanging = ollama_error is not None and len(snapshot.get("ollama_models", [])) == 0
    
    system_state = SystemState(
        gpu=snapshot,
        ollama_models=snapshot.get("ollama_models", []),
        ollama_hanging=ollama_hanging,
        docker_containers=[
            {"name": name, "status": "running" if not data.get("docker_error") else "error"}
            for name, data in snapshot.get("docker", {}).items()
        ],
    )
    
    alert_events = alert_policy.evaluate(system_state)
    
    # 3. Action evaluation
    actions = action_policy.evaluate(
        state=system_state,
        thermal=thermal_decision,
        alerts=alert_events,
        recent_restart_count=recent_restart_count,
    )
    
    # 4. Process actions and generate alerts
    for action in actions:
        if hasattr(action, "reason"):
            if type(action).__name__ == "SendAlert":
                alerts.append(action.reason)
            elif type(action).__name__ == "UnloadModel":
                alerts.append(f"⚠️ {action.reason}")
            elif type(action).__name__ == "RestartContainer":
                alerts.append(f"🔄 {action.reason}")
    
    # 5. Send startup alert only once
    global STARTUP_ALERT_SENT
    if not startup_alert_sent and not STARTUP_ALERT_SENT:
        alerts.append("🚀 AI-Monitor erfolgreich gestartet - System ist bereit.")
        STARTUP_ALERT_SENT = True
    
    return alerts, STARTUP_ALERT_SENT

def append_snapshot(snapshot: dict[str, Any]) -> None:
    HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)

    with HISTORY_FILE.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(snapshot, ensure_ascii=False) + "\n")


def print_snapshot(snapshot: dict[str, Any]) -> None:
    models = snapshot.get("ollama_models") or []
    model_names = [
        model.get("name") or model.get("model") or "?"
        for model in models
        if isinstance(model, dict)
    ]

    thermal = snapshot.get("thermal", {})
    thermal_state = thermal.get("state", "-")
    thermal_temp = thermal.get("temperature_c")
    thermal_temp_str = f"{thermal_temp:.1f}°C" if thermal_temp is not None else "N/A"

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
                f"thermal={thermal_state}({thermal_temp_str})",
                f"error={snapshot.get('gpu_error')}",
                f"docker_error={snapshot.get('docker_error')}",
            ]
        ),
        flush=True,
    )


def get_next_interval(snapshot: dict[str, Any], default_interval: float) -> float:
    """
    Gibt basierend auf dem Zustand des Snapshots ein adaptives Intervall zurück.
    """
    state_label = snapshot.get("state", {}).get("label")
    if not state_label:
        return default_interval

    # Mapping der Zustände auf Intervalle
    interval_map = {
        "thermal_warning": 2.0,
        "active_inference_warm": 3.0,
        "active_inference": 5.0,
        "model_loaded_idle_cooling": 10.0,
    }

    return interval_map.get(state_label, default_interval)


def run_monitor(interval: float, once: bool, quiet: bool = False) -> None:
    # Initialize policies
    thermal_policy = ThermalPolicy(
        warn_temp_c=85.0,
        critical_temp_c=95.0,
        recover_temp_c=75.0,
        critical_hits_needed=3,
        history_size=3,
    )
    alert_policy = AlertPolicy()
    action_policy = ActionPolicy()
    
    recent_restart_count = 0
    
    while RUNNING:
        snapshot = build_snapshot()
        
        # Evaluate thermal and alerts
        alert_messages, _ = evaluate_thermal_and_alerts(
            snapshot=snapshot,
            thermal_policy=thermal_policy,
            alert_policy=alert_policy,
            action_policy=action_policy,
            recent_restart_count=recent_restart_count,
        )
        
        # Send alerts if any
        if alert_messages:
            send_ntfy_alerts(alert_messages)
        
        append_snapshot(snapshot)

        if not quiet:
            print_snapshot(snapshot)
        
        # Check Proxmox VM CPU usage
        vms = snapshot.get("proxmox_vms", [])
        check_proxmox_cpu_usage(vms)

        if once:
            break

        # Adaptive Sleep-Zeit basierend auf dem Zustand
        adaptive_interval = get_next_interval(snapshot, interval)
        time.sleep(adaptive_interval)

        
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
