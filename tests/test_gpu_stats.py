from pathlib import Path

import pytest

from util.gpu_stats import collect_gpu_stats


def _write(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8")


def _make_fake_drm(tmp_path: Path, *, with_labels: bool = True) -> Path:
    """Fake /sys/class/drm-Baum mit AMD-Karte (Vendor 0x1002) und hwmon7."""
    drm = tmp_path / "drm"
    device = drm / "card0" / "device"
    _write(device / "vendor", "0x1002")
    _write(device / "gpu_busy_percent", "42")
    _write(device / "mem_info_vram_used", str(21475 * 1024 * 1024))
    _write(device / "mem_info_vram_total", str(24560 * 1024 * 1024))

    hwmon = device / "hwmon" / "hwmon7"  # bewusst nicht hwmon5
    _write(hwmon / "name", "amdgpu")
    _write(hwmon / "temp1_input", "59000")
    _write(hwmon / "temp2_input", "65000")
    _write(hwmon / "temp3_input", "75000")
    if with_labels:
        _write(hwmon / "temp1_label", "edge")
        _write(hwmon / "temp2_label", "junction")
        _write(hwmon / "temp3_label", "memory")
    _write(hwmon / "power1_average", "276000000")  # µW -> 276 W
    _write(hwmon / "power1_cap", "280000000")  # µW -> 280 W
    _write(hwmon / "fan1_input", "1561")
    _write(hwmon / "pwm1", "96")
    return drm


def test_power_is_microwatts_not_nanowatts(tmp_path):
    result = collect_gpu_stats(_make_fake_drm(tmp_path))
    assert result["gpu_error"] is None
    assert result["power_w"] == pytest.approx(276.0)
    assert result["power_ratio"] == pytest.approx(276.0 / 280.0)


def test_temperatures_mapped_by_label(tmp_path):
    result = collect_gpu_stats(_make_fake_drm(tmp_path, with_labels=True))
    assert result["gpu_temp"] == pytest.approx(59.0)
    assert result["gpu_temp_junction"] == pytest.approx(65.0)
    assert result["gpu_temp_memory"] == pytest.approx(75.0)


def test_temperatures_fall_back_to_index_without_labels(tmp_path):
    result = collect_gpu_stats(_make_fake_drm(tmp_path, with_labels=False))
    assert result["gpu_temp"] == pytest.approx(59.0)
    assert result["gpu_temp_junction"] == pytest.approx(65.0)
    assert result["gpu_temp_memory"] == pytest.approx(75.0)


def test_usage_and_vram(tmp_path):
    result = collect_gpu_stats(_make_fake_drm(tmp_path))
    assert result["gpu_use"] == pytest.approx(42.0)
    assert result["vram_percent"] == pytest.approx(21475 / 24560 * 100)


def test_non_amd_card_is_reported_as_error(tmp_path):
    drm = tmp_path / "drm"
    _write(drm / "card0" / "device" / "vendor", "0x10de")  # NVIDIA
    result = collect_gpu_stats(drm)
    assert result["gpu_error"] is not None
    assert result["gpu_temp"] is None
    assert result["power_w"] is None
