#!/usr/bin/env python3
"""
Interactive terminal dashboard for ai-monitor system status
Can run in foreground or background mode.
"""

import json
import os
import time
import sys
import argparse
from datetime import datetime

def load_json_file(filepath):
    """Safely load a JSON file"""
    try:
        if os.path.exists(filepath):
            with open(filepath, 'r') as f:
                return json.load(f)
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

def display_dashboard(background_mode=False):
    """Display the monitoring dashboard"""
    if not background_mode:
        os.system('clear')
    
    print("=" * 80)
    print("AI MONITOR SYSTEM DASHBOARD")
    print("=" * 80)
    print(f"Updated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print()
    
    # Load all status files
    last_ollama = load_json_file('last_ollama_check.json')
    last_docker = load_json_file('last_docker_stats.json')
    last_system = load_json_file('last_system_stats.json')
    last_thermal = load_json_file('last_thermal_check.json')
    
    # Show Ollama status
    print("Ollama Status:")
    if last_ollama:
        health = last_ollama.get('health', 'N/A')
        model = last_ollama.get('model', 'N/A')
        print(f"  Status: {health}")
        print(f"  Model:  {model}")
    else:
        print("  No data available")
    print()
    
    # Show Docker stats
    print("Docker Stats:")
    print(f"  {get_docker_status(last_docker)}")
    print()
    
    # Show System stats
    print("System Stats:")
    print(f"  {get_system_status(last_system)}")
    print()
    
    # Show Thermal status
    print("Temperature Status:")
    print(f"  {get_thermal_status(last_thermal)}")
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
        print("To stop: pkill -f interactive_dashboard.py")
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