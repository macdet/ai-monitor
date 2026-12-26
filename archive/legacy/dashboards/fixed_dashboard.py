#!/usr/bin/env python3
"""
Fixed terminal dashboard for ai-monitor system status
Handles incomplete data gracefully and displays all available information.
"""

import json
import os
import time
import sys
import argparse
from datetime import datetime
import subprocess

def load_jsonl_file(filepath):
    """Load the last entry from a JSONL file"""
    try:
        if not os.path.exists(filepath):
            return None
            
        with open(filepath, 'r', encoding='utf-8') as f:
            lines = f.readlines()
            if not lines:
                return None
            
            # Get the last line (most recent entry)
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

def get_thermal_status(snapshot_data):
    """Extract and format thermal information"""
    if not snapshot_data:
        return "No data available"
    
    # Direct CPU temp read
    cpu_temp = snapshot_data.get('cpu_temp', 'N/A')
    
    # Get overall system state
    system_state = snapshot_data.get('state', {})
    state_label = system_state.get('label', 'normal')
    state_summary = system_state.get('summary', 'No summary')
    
    temp_str = f"CPU: {cpu_temp}°C"
    
    # Color coding based on temperature
    if isinstance(cpu_temp, (int, float)) and cpu_temp > 80:
        temp_str = f"\033[91m{temp_str}\033[0m"  # Red for high temp
    elif isinstance(cpu_temp, (int, float)) and cpu_temp > 70:
        temp_str = f"\033[93m{temp_str}\033[0m"  # Yellow for warning
    elif isinstance(cpu_temp, (int, float)) and cpu_temp > 60:
        temp_str = f"\033[92m{temp_str}\033[0m"  # Green for normal
    else:
        temp_str = f"\033[96m{temp_str}\033[0m"  # Cyan for cool
    
    # Add state information
    if state_label != 'normal':
        temp_str += f" [STATE: {state_label}]"
    
    return temp_str

def get_docker_status(snapshot_data):
    """Extract and format docker stats"""
    if not snapshot_data:
        return "No data available"
    
    docker_info = snapshot_data.get('docker', {})
    
    if not docker_info:
        return "Docker: No data"
    
    ollama_info = docker_info.get('ollama', {})
    docker_error = ollama_info.get('docker_error', None)
    
    if docker_error:
        return f"Docker: ERROR - {docker_error}"
    
    # Try to extract container stats if available
    container_name = ollama_info.get('name', 'ollama')
    return f"Docker: {container_name} - Stats available"

def get_system_status(snapshot_data):
    """Extract and format system stats"""
    if not snapshot_data:
        return "No data available"
    
    cpu = snapshot_data.get('cpu_percent', 'N/A')
    ram_percent = snapshot_data.get('ram_percent', 'N/A')
    
    return f"CPU: {cpu}%, Memory: {ram_percent}%"

def get_gpu_status(snapshot_data):
    """Extract and format GPU information"""
    if not snapshot_data:
        return "No data available"
    
    # Check for GPU-specific metrics
    gpu_temp = snapshot_data.get('gpu_temp', 'N/A')
    gpu_use = snapshot_data.get('gpu_use', 'N/A')
    vram_percent = snapshot_data.get('vram_percent', 'N/A')
    
    # Check for errors with GPU data
    gpu_error = snapshot_data.get('gpu_error', None)
    
    if gpu_error:
        return f"GPU: ERROR - {gpu_error}"
    
    # If we have some GPU data, display it
    gpu_info_parts = []
    if gpu_temp != 'N/A':
        gpu_info_parts.append(f"Temp: {gpu_temp}°C")
    if gpu_use != 'N/A':
        gpu_info_parts.append(f"Usage: {gpu_use}%")
    if vram_percent != 'N/A':
        gpu_info_parts.append(f"VRAM: {vram_percent}%")
    
    if gpu_info_parts:
        return "GPU: " + ', '.join(gpu_info_parts)
    else:
        return "GPU: No GPU data available (collector errors)"

def display_dashboard(background_mode=False):
    """Display the monitoring dashboard"""
    if not background_mode:
        os.system('clear')
    
    print("=" * 80)
    print("AI MONITOR SYSTEM DASHBOARD")
    print("=" * 80)
    print(f"Updated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print()
    
    # Load all data from the history file (most recent entry)
    latest_snapshot = load_jsonl_file('history/monitor_history.jsonl')
    
    # Show Ollama status (should be available)
    print("Ollama Status:")
    if latest_snapshot:
        ollama_models = latest_snapshot.get('ollama_models', [])
        if ollama_models:
            model_names = [model.get('name', 'Unknown') for model in ollama_models]
            print(f"  Models loaded: {', '.join(model_names)}")
        else:
            print("  No models loaded")
    else:
        print("  No data available")
    print()
    
    # Show System stats
    print("System Stats:")
    print(f"  {get_system_status(latest_snapshot)}")
    print()
    
    # Show GPU status  
    print("GPU Status:")
    print(f"  {get_gpu_status(latest_snapshot)}")
    print()
    
    # Show Thermal status
    print("Temperature Status:")
    print(f"  {get_thermal_status(latest_snapshot)}")
    print()
    
    print("Docker Status:")
    print(f"  {get_docker_status(latest_snapshot)}")
    print()
    
    # Show system errors
    if latest_snapshot:
        error = latest_snapshot.get('error')
        if error:
            print("System Error:")
            print(f"  {error}")
        print()
    
    print("=" * 80)
    if background_mode:
        print("Running in background mode - Press Ctrl+C to stop")
    else:
        print("Instructions:")
        print("- Press Ctrl+C to exit")
        print("- Dashboard auto-refreshes every 5 seconds")
    print("=" * 80)

def main():
    parser = argparse.ArgumentParser(description='AI Monitor Dashboard')
    parser.add_argument('--background', action='store_true', help='Run in background mode')
    parser.add_argument('--interval', type=int, default=5, help='Update interval in seconds (default: 5)')
    
    args = parser.parse_args()
    
    if args.background:
        print("Starting dashboard in background mode...")
        print("To stop: pkill -f fixed_dashboard.py")
        try:
            while True:
                display_dashboard(background_mode=True)
                time.sleep(args.interval)
        except KeyboardInterrupt:
            print("\nDashboard stopped by user")
            sys.exit(0)
    else:
        try:
            while True:
                display_dashboard()
                time.sleep(5)
        except KeyboardInterrupt:
            print("\nDashboard stopped by user")
            sys.exit(0)

if __name__ == "__main__":
    main()