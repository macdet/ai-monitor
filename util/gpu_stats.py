#!/usr/bin/env python3
from __future__ import annotations

import glob
import json
from pathlib import Path
from typing import Any, Optional

# Fallback-Pfad (Kompatibilität). Die Erkennung sucht die AMD-Karte jetzt
# dynamisch über die Vendor-ID 0x1002 unter /sys/class/drm/card*/device.
SYSFS_GPU_PATH = "/sys/class/drm/card0/device"
DEFAULT_DRM_ROOT = "/sys/class/drm"

# hwmon power*_average / power*_cap sind in Mikrowatt (µW) angegeben.
_MICROWATT_TO_WATT = 1_000_000.0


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


def _read_sysfs_file(path: str | Path) -> Optional[str]:
    """Liest einen Wert aus der Sysfs-Datei."""
    try:
        path = Path(path)
        if path.exists():
            return path.read_text(encoding="utf-8").strip()
    except Exception:
        pass
    return None


def _read_sysfs_float(path: str | Path) -> Optional[float]:
    """Liest einen Float-Wert aus der Sysfs-Datei."""
    value = _read_sysfs_file(path)
    return _to_float(value) if value is not None else None


def _read_sysfs_int(path: str | Path) -> Optional[int]:
    """Liest einen Integer-Wert aus der Sysfs-Datei."""
    value = _read_sysfs_file(path)
    return _to_int(value) if value is not None else None


def _find_amd_device(drm_root: str | Path = DEFAULT_DRM_ROOT) -> Optional[Path]:
    """Sucht das erste AMD-GPU-Gerät (Vendor 0x1002) unter <drm_root>/card*/device."""
    for card in sorted(glob.glob(str(Path(drm_root) / "card[0-9]*"))):
        device = Path(card) / "device"
        vendor = _read_sysfs_file(device / "vendor")
        if vendor and vendor.lower() == "0x1002":
            return device
    return None


def _pick_hwmon(device: Path) -> Optional[Path]:
    """Wählt das hwmon-Verzeichnis mit den meisten GPU-Sensoren (temp/power/fan/pwm)."""
    hwmons = sorted((device / "hwmon").glob("hwmon*"))
    if not hwmons:
        return None

    def score(hwmon: Path) -> int:
        keys = ["temp1_input", "power1_average", "fan1_input", "pwm1"]
        return sum(1 for key in keys if (hwmon / key).exists())

    best = max(hwmons, key=score)
    return best if score(best) > 0 else None


def _map_temperatures(hwmon: Path) -> dict[str, Optional[float]]:
    """Temperaturen per Label zuordnen, Fallback auf Index 1=edge, 2=hotspot, 3=memory."""
    temps: dict[str, Optional[float]] = {
        "gpu_temp": None,
        "gpu_temp_junction": None,
        "gpu_temp_memory": None,
    }
    fallback_by_index: dict[int, float] = {}

    for path in sorted(hwmon.glob("temp*_input")):
        stem = path.name.replace("_input", "").replace("temp", "")
        if not stem.isdigit():
            continue
        idx = int(stem)
        temp_c = _read_sysfs_float(path)
        if temp_c is None:
            continue
        temp_c = temp_c / 1000.0  # millidegrees -> °C
        fallback_by_index[idx] = temp_c
        label = (_read_sysfs_file(hwmon / f"temp{idx}_label") or "").lower()
        if "edge" in label:
            temps["gpu_temp"] = temp_c
        elif "junction" in label or "hotspot" in label or "hot spot" in label:
            temps["gpu_temp_junction"] = temp_c
        elif "mem" in label or "vram" in label:
            temps["gpu_temp_memory"] = temp_c

    temps["gpu_temp"] = temps["gpu_temp"] if temps["gpu_temp"] is not None else fallback_by_index.get(1)
    temps["gpu_temp_junction"] = (
        temps["gpu_temp_junction"]
        if temps["gpu_temp_junction"] is not None
        else fallback_by_index.get(2)
    )
    temps["gpu_temp_memory"] = (
        temps["gpu_temp_memory"]
        if temps["gpu_temp_memory"] is not None
        else fallback_by_index.get(3)
    )
    return temps


def collect_gpu_stats(drm_root: str | Path = DEFAULT_DRM_ROOT) -> dict[str, Any]:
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

    device = _find_amd_device(drm_root)
    if device is None:
        result["gpu_error"] = "Keine AMD-GPU unter /sys/class/drm/card*/device gefunden"
        return result

    hwmon = _pick_hwmon(device)
    if hwmon is None:
        result["gpu_error"] = "Kein hwmon-Verzeichnis mit GPU-Sensoren gefunden"
        return result

    try:
        result.update(_map_temperatures(hwmon))

        gpu_use = _read_sysfs_float(device / "gpu_busy_percent")
        if gpu_use is not None:
            result["gpu_use"] = gpu_use

        vram_used = _read_sysfs_int(device / "mem_info_vram_used")
        vram_total = _read_sysfs_int(device / "mem_info_vram_total")
        if vram_used is not None:
            result["vram_used"] = vram_used
        if vram_total is not None:
            result["vram_total"] = vram_total
            if vram_used is not None and vram_total > 0:
                result["vram_percent"] = (vram_used / vram_total) * 100

        # Leistungsdaten in Mikrowatt -> Watt (vorher fälschlich /1e9, Faktor 1000).
        power_avg = _read_sysfs_int(hwmon / "power1_average")
        power_cap = _read_sysfs_int(hwmon / "power1_cap")
        if power_avg is not None:
            result["power_w"] = power_avg / _MICROWATT_TO_WATT
        if power_cap is not None and power_avg is not None and power_cap > 0:
            result["power_ratio"] = power_avg / power_cap
    except Exception as exc:
        result["gpu_error"] = f"basic_metrics_failed: {exc!r}"

    return result


def get_gpu_stats() -> dict[str, Any]:
    return collect_gpu_stats()


def read_gpu_stats() -> dict[str, Any]:
    return collect_gpu_stats()


def collect() -> dict[str, Any]:
    return collect_gpu_stats()


if __name__ == "__main__":
    print(json.dumps(collect_gpu_stats(), indent=2, ensure_ascii=False))
