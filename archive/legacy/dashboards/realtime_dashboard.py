#!/usr/bin/env python3
"""
Real-time terminal dashboard for ai-monitor system status
Reads from the actual history file to display current system status.
"""

import json
import os
import time
import sys
import argparse
from datetime import datetime
from pathlib import Path

def load_latest_jsonl(filepath):
    """Load the latest entry from a JSONL file"""
    try:
        if not os.path.exists(filepath):
            return None
            
        # Read all lines and get the last one
        with open(filepath, 'r', encoding='utf-8') as f:
            lines = f.readlines()
            if not lines:
                return None
            # Return the last line (latest entry)
            last_line = lines[-1].strip()
            if last_line:
                return json.loads(last_line)
        return None
    except Exception as e:
        print(f"Error loading {filepath}: {e}")
        return None

def format_memory(bytes_value):
    """Convert bytes to human readable format"""
    if bytes_value is None:
        return "N/A"
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if bytes_value < 1024.0:
            return f"{bytes_value:.1f} {unit}"
        bytes_value /= 1024.0
    return f"{bytes_value:.1f} PB"

def get_thermal_status(thermal_data):
    """Extract and format thermal information"""
    if not thermal_data:
        return "No thermal data available"
    
    # Check for temperature thresholds
    temps = thermal_data.get('temperatures', [])
    if not temps:
        return "No temperature readings"
    
    # Get the highest temperature
    max_temp = max(temps) if isinstance(temps, list) else temps
    temp_str = f"{max_temp}°C"
    
    # Color coding based on temperature
    if max_temp > 80:
        temp_str = f"\033[91m{temp_str}\033[0m"  # Red for high temp
    elif max_temp > 70:
        temp_str = f"\033[93m{temp_str}\033[0m"  # Yellow for warning
    elif max_temp > 60:
        temp_str = f"\033[92m{temp_str}\033[0m"  # Green for normal
    else:
        temp_str = f"\033[96m{temp_str}\033[0m"  # Cyan for cool
    
    return temp_str

def get_docker_status(docker_data):
    """Extract and format docker stats"""
    if not docker_data:
        return "No Docker data available"
    
    cpu = docker_data.get('cpu_percent', 'N/A')
    mem = docker_data.get('memory_usage', 'N/A')
    
    if isinstance(mem, int):
        mem = format_memory(mem)
    
    return f"CPU: {cpu}%, Memory: {mem}"

def get_system_status(system_data):
    """Extract and format system stats"""
    if not system_data:
        return "No system data available"
    
    cpu = system_data.get('cpu_percent', 'N/A')
    memory = system_data.get('memory_percent', 'N/A')
    load = system_data.get('load_average', 'N/A')
    
    return f"CPU: {cpu}%, Memory: {memory}%, Load: {load}"

def get_ollama_status(ollama_data):
    """Extract and format ollama status"""
    if not ollama_data:
        return "No Ollama data available"
    
    models = ollama_data.get('ollama_models', [])
    if not models:
        return "No models loaded"
    
    model_names = [m.get('name', 'unknown') for m in models]
    return f"Loaded models: {', '.join(model_names)}"

def load_current_status():
    """Load the current system status from history files"""
    project_dir = Path(__file__).resolve().parent
    history_dir = project_dir / "history"
    
    # Load latest data from history
    latest_snapshot = load_latest_jsonl(history_dir / "monitor_history.jsonl") 
    
    # Load thermal state
    thermal_state = load_latest_jsonl(project_dir / "state" / "thermal_guard_state.json")
    
    return {
        'snapshot': latest_snapshot,
        'thermal': thermal_state
    }

def display_dashboard():
    """Display the monitoring dashboard"""
    os.system('clear')
    
    print("=" * 80)
    print("AI MONITOR SYSTEM DASHBOARD")
    print("=" * 80)
    print(f"Updated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print()
    
    # Load current status
    current_status = load_current_status()
    snapshot = current_status['snapshot']
    thermal = current_status['thermal']
    
    # Show Ollama status (from snapshot)
    print("Ollama Status:")
    if snapshot:
        ollama_models = snapshot.get('ollama_models', [])
        if ollama_models:
            model_names = [m.get('name', 'unknown') for m in ollama_models]
            print(f"  Models loaded: {', '.join(model_names)}")
        else:
            print("  No models loaded")
        print(f"  GPU Utilization: {snapshot.get('gpu_utilization', 'N/A')}%")
    else:
        print("  No data available")
    print()
    
    # Show Docker stats (from snapshot)
    print("Docker Stats:")
    if snapshot:
        print(f"  GPU: {snapshot.get('gpu_utilization', 'N/A')}%")
        print(f"  Memory: {format_memory(snapshot.get('memory_usage', 0))}")
        print(f"  CPU: {snapshot.get('cpu_percent', 'N/A')}%")
    else:
        print("  No Docker data available")
    print()
    
    # Show System stats (from snapshot)
    print("System Stats:")
    if snapshot:
        print(f"  CPU: {snapshot.get('cpu_percent', 'N/A')}%")
        print(f"  Memory: {snapshot.get('memory_percent', 'N/A')}%")
        print(f"  Load Avg: {snapshot.get('load_average', 'N/A')}")
    else:
        print("  No system data available")
    print()
    
    # Show Thermal status from separate thermal state file
    print("Temperature Status:")
    if thermal:
        # Print thermal data from thermal state
        temps = thermal.get('temperatures', [])
        if temps and isinstance(temps, list):
            max_temp = max(temps)
            print(f"  Max Temp: {get_thermal_status({'temperatures': [max_temp]})}")
        else:
            print(f"  Thermal data: {thermal}")
    else:
        print("  No thermal data available")
    print()
    
    print("=" * 80)
    print("Instructions:")
    print("- Press Ctrl+C to exit")
    print("- Dashboard auto-refreshes every 5 seconds")
    print("- Data is read from history files")
    print("=" * 80)

def main():
    """Main dashboard loop"""
    try:
        while True:
            display_dashboard()
            time.sleep(5)
    except KeyboardInterrupt:
        print("\nDashboard stopped by user")
        sys.exit(0)

if __name__ == "__main__":
    main()