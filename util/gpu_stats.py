#!/usr/bin/env python3
from __future__ import annotations

import os
import subprocess
from typing import Any, Optional

# Verwende direkt die Systemdateien, da keine externen SMI-Tools verfügbar sind
SYSFS_GPU_PATH = "/sys/class/drm/card0/device"


def _to_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    text = str(value).strip()
    if text in {"", "N/A", "None", "null"}:
        return None
    try:
        return float(text)
    except Exception:
        return None


def _to_int(value: Any) -> Optional[int]:
    number = _to_float(value)
    return None if number is None else int(number)


def _read_sysfs_file(path: str) -> Optional[str]:
    """Liest einen Wert aus der Sysfs-Datei."""
    try:
        if os.path.exists(path):
            with open(path, 'r') as f:
                return f.read().strip()
    except Exception:
        pass
    return None


def _read_sysfs_float(path: str) -> Optional[float]:
    """Liest einen Float-Wert aus der Sysfs-Datei."""
    value = _read_sysfs_file(path)
    return _to_float(value) if value is not None else None


def _read_sysfs_int(path: str) -> Optional[int]:
    """Liest einen Integer-Wert aus der Sysfs-Datei."""
    value = _read_sysfs_file(path)
    return _to_int(value) if value is not None else None


def collect_gpu_stats() -> dict[str, Any]:
    result: dict[str, Any] = {
        "gpu_temp": None,
        "gpu_temp_junction": None,
        "gpu_temp_memory": None,
        "gpu_use": None,
        "power_w": None,
        "vram_percent": None,
        "vram_used": None,
        "vram_total": None,
        "gpu_error": None,
    }

    try:
        # Temperaturdaten aus hwmon-Verzeichnis (wird vom amdgpu-Treiber bereitgestellt)
        hwmon_path = f"{SYSFS_GPU_PATH}/hwmon/hwmon5"
        
        # GPU-Temperaturen
        temp_edge = _read_sysfs_float(f"{hwmon_path}/temp1_input")
        temp_junction = _read_sysfs_float(f"{hwmon_path}/temp2_input") 
        temp_memory = _read_sysfs_float(f"{hwmon_path}/temp3_input")
        
        # Temperatur in °C (werte sind in millidegrees)
        if temp_edge is not None:
            result["gpu_temp"] = temp_edge / 1000.0
        if temp_junction is not None:
            result["gpu_temp_junction"] = temp_junction / 1000.0
        if temp_memory is not None:
            result["gpu_temp_memory"] = temp_memory / 1000.0
            
        # GPU-Auslastung
        gpu_use = _read_sysfs_float(f"{SYSFS_GPU_PATH}/gpu_busy_percent")
        if gpu_use is not None:
            result["gpu_use"] = gpu_use
            
        # VRAM-Nutzung
        vram_used = _read_sysfs_int(f"{SYSFS_GPU_PATH}/mem_info_vram_used")
        vram_total = _read_sysfs_int(f"{SYSFS_GPU_PATH}/mem_info_vram_total")
        
        if vram_used is not None:
            result["vram_used"] = vram_used
        if vram_total is not None:
            result["vram_total"] = vram_total
            if vram_used is not None and vram_total > 0:
                result["vram_percent"] = (vram_used / vram_total) * 100
                
        # Leistungsdaten
        power_avg = _read_sysfs_int(f"{hwmon_path}/power1_average")
        power_cap = _read_sysfs_int(f"{hwmon_path}/power1_cap")
        
        if power_avg is not None:
            # Umrechnung von nW (Nanowatt) zu W (Watt)
            result["power_w"] = power_avg / 1_000_000_000.0
            
        if power_cap is not None:
            # Power cap in Watt
            power_cap_w = power_cap / 1_000_000_000.0
            if power_avg is not None:
                # Verhältnis aktuelle Leistung / Leistungskapazität
                result["power_ratio"] = power_avg / power_cap
                
    except Exception as exc:
        result["gpu_error"] = f"basic_metrics_failed: {exc!r}"
        return result

    return result


def get_gpu_stats() -> dict[str, Any]:
    return collect_gpu_stats()


def read_gpu_stats() -> dict[str, Any]:
    return collect_gpu_stats()


def collect() -> dict[str, Any]:
    return collect_gpu_stats()


if __name__ == "__main__":
    print(json.dumps(collect_gpu_stats(), indent=2, ensure_ascii=False))