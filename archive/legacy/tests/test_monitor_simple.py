#!/usr/bin/env python3
import json
import time
from pathlib import Path

# Import der Funktionen wie in monitor.py
from util.gpu_stats import collect_gpu_stats
from util.system_stats import get_system_stats
from util.docker_stats import collect_docker_stats
from util.state_classifier import classify_snapshot

def build_snapshot():
    gpu = collect_gpu_stats()
    system_stats = {
        "cpu_percent": get_system_stats().cpu_percent,
        "ram_total": None,
        "ram_available": None,
        "ram_used": None,
        "ram_percent": get_system_stats().memory_percent,
        "cpu_temp": get_system_stats().temp_celsius,
        "error": None,
    }

    snapshot = {
        "timestamp": int(time.time()),
        **gpu,
        **system_stats,
        "ollama_models": [],
        "docker": collect_docker_stats(["ollama"]),
        "proxmox_vms": [],
    }

    # Für Testzwecke wird der State nicht klassifiziert
    # snapshot["state"] = classify_snapshot(snapshot)
    
    return snapshot

def main():
    print("Teste Monitor-Funktionalität...")
    snapshot = build_snapshot()
    
    print("Ergebnis:")
    print(json.dumps(snapshot, indent=2, ensure_ascii=False))
    
    # Speichern in Datei
    PROJECT_DIR = Path(__file__).resolve().parent
    HISTORY_FILE = PROJECT_DIR / "history" / "test_monitor_output.jsonl"
    
    HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    
    with HISTORY_FILE.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(snapshot, ensure_ascii=False) + "\n")
    
    print(f"\nDaten gespeichert in {HISTORY_FILE}")

if __name__ == "__main__":
    main()