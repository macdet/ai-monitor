#!/usr/bin/env python3
"""Tests for the thermal/alert/action policy integration in monitor.py"""

import pytest
from unittest.mock import MagicMock, patch
from util.thermal_policy import ThermalPolicy, GpuTemps
from util.alert_policy import AlertPolicy, SystemState
from util.action_policy import ActionPolicy


@pytest.fixture
def thermal_policy():
    return ThermalPolicy(
        warn_temp_c=85.0,
        critical_temp_c=95.0,
        recover_temp_c=75.0,
        critical_hits_needed=3,
        history_size=3,
    )


@pytest.fixture
def alert_policy():
    return AlertPolicy()


@pytest.fixture
def action_policy():
    return ActionPolicy()


def test_thermal_ok_state(thermal_policy):
    """Test thermal policy with normal temperatures"""
    temps = GpuTemps(edge=31.0, hotspot=37.0, mem=42.0)
    decision = thermal_policy.evaluate(temps_raw=temps)
    
    assert decision.state == "ok"
    assert decision.temperature_c == 42.0  # max of edge, hotspot, mem
    assert decision.should_warn is False
    assert decision.should_unload is False


def test_thermal_warn_state():
    """Warn state only after 60 s of sustained >= 85 °C (simulated clock)."""
    now = {"t": 0.0}

    def fake_clock():
        return now["t"]

    policy = ThermalPolicy(
        warn_temp_c=85.0,
        critical_temp_c=95.0,
        recover_temp_c=75.0,
        critical_hits_needed=3,
        history_size=3,
        warn_delay_s=60.0,
        clock=fake_clock,
    )
    temps = GpuTemps(edge=80.0, hotspot=86.0, mem=82.0)

    decision = policy.evaluate(temps_raw=temps)  # t=0: Timer startet
    assert decision.state == "ok"
    assert decision.should_warn is False

    now["t"] = 59.0
    decision = policy.evaluate(temps_raw=temps)  # t=59: noch keine Warnung
    assert decision.state == "ok"
    assert decision.should_warn is False

    now["t"] = 60.0
    decision = policy.evaluate(temps_raw=temps)  # t=60: Warnung
    assert decision.state == "warn"
    assert decision.temperature_c == 86.0
    assert decision.should_warn is True
    assert decision.should_unload is False


def test_thermal_critical_state(thermal_policy):
    """Test thermal policy with critical temperatures"""
    # Need 3 consecutive critical readings to trigger unload
    decision = None
    for _ in range(3):
        temps = GpuTemps(edge=90.0, hotspot=96.0, mem=94.0)
        decision = thermal_policy.evaluate(temps_raw=temps)
    
    assert decision is not None
    assert decision.state == "critical"
    assert decision.temperature_c == 96.0
    assert decision.should_warn is True
    assert decision.should_unload is True


def test_thermal_hysteresis(thermal_policy):
    """Test thermal policy hysteresis (recover only below recover_temp)"""
    decision = None
    # Go to critical
    for _ in range(3):
        temps = GpuTemps(edge=90.0, hotspot=96.0, mem=94.0)
        decision = thermal_policy.evaluate(temps_raw=temps)
    
    assert decision is not None
    assert decision.state == "critical"
    
    # Drop to 80°C - should still be warn due to hysteresis
    temps = GpuTemps(edge=78.0, hotspot=80.0, mem=79.0)
    decision = thermal_policy.evaluate(temps_raw=temps)
    
    assert decision.state == "warn"  # Still warn because > recover_temp (75°C)
    
    # Drop below recover temp
    temps = GpuTemps(edge=60.0, hotspot=70.0, mem=65.0)
    decision = thermal_policy.evaluate(temps_raw=temps)
    
    assert decision.state == "ok"  # Now ok because < recover_temp


def test_action_policy_unload_on_critical(thermal_policy, action_policy):
    """Test that UnloadModel action is triggered on critical thermal state"""
    decision = None
    # Go to critical
    for _ in range(3):
        temps = GpuTemps(edge=90.0, hotspot=96.0, mem=94.0)
        decision = thermal_policy.evaluate(temps_raw=temps)
    
    assert decision is not None
    
    system_state = SystemState(
        gpu={},
        ollama_models=[],
        ollama_hanging=False,
        docker_containers=[],
    )
    
    actions = action_policy.evaluate(system_state, decision, [])
    
    unload_actions = [a for a in actions if type(a).__name__ == "UnloadModel"]
    assert len(unload_actions) > 0


def test_action_policy_no_unload_on_ok(thermal_policy, action_policy):
    """Test that no UnloadModel action is triggered on ok thermal state"""
    temps = GpuTemps(edge=31.0, hotspot=37.0, mem=42.0)
    decision = thermal_policy.evaluate(temps_raw=temps)
    
    system_state = SystemState(
        gpu={},
        ollama_models=[],
        ollama_hanging=False,
        docker_containers=[],
    )
    
    actions = action_policy.evaluate(system_state, decision, [])
    
    unload_actions = [a for a in actions if type(a).__name__ == "UnloadModel"]
    assert len(unload_actions) == 0


def test_alert_policy_cpu_fallback(alert_policy):
    """Test CPU fallback alert"""
    # Create a mock object with cpu_pct attribute (not a dict)
    class MockModel:
        def __init__(self, cpu_pct):
            self.cpu_pct = cpu_pct
    
    system_state = SystemState(
        gpu={},
        ollama_models=[MockModel(cpu_pct=25.0)],  # Above threshold
        ollama_hanging=False,
        docker_containers=[{"name": "ollama", "status": "running"}],
    )
    
    alerts = alert_policy.evaluate(system_state)
    
    cpu_fallback_alerts = [
        a for a in alerts 
        if "CPU-Fallback" in a.message
    ]
    assert len(cpu_fallback_alerts) > 0


def test_alert_policy_ollama_hang(alert_policy):
    """Test Ollama hang alert"""
    system_state = SystemState(
        gpu={},
        ollama_models=[],
        ollama_hanging=True,
        docker_containers=[{"name": "ollama", "status": "running"}],
    )
    
    alerts = alert_policy.evaluate(system_state)
    
    hang_alerts = [
        a for a in alerts 
        if "hängt" in a.message
    ]
    assert len(hang_alerts) > 0


def _mock_collectors(gpu: dict):
    """Patchet die real in monitor.py verwendeten Collector-Funktionen."""
    import monitor

    return (
        patch.object(monitor, "collect_gpu_stats", return_value=gpu),
        patch.object(
            monitor,
            "collect_system_stats",
            return_value={
                "cpu_percent": 5.0,
                "ram_percent": 20.0,
                "cpu_temp": 45.0,
                "error": None,
            },
        ),
        patch.object(monitor, "collect_llama_swap_models", return_value=[]),
        patch.object(
            monitor, "collect_docker_stats", return_value={"ollama": {"docker_error": None}}
        ),
        patch.object(monitor, "collect_proxmox_vms", return_value=[]),
    )


def test_snapshot_thermal_integration():
    """Thermal data is integrated into the snapshot (real collector interface)."""
    import monitor
    from monitor import build_snapshot, evaluate_thermal_and_alerts

    monitor.LAST_THERMAL_ALARM_STATE = None

    thermal_policy = ThermalPolicy()
    alert_policy = AlertPolicy()
    action_policy = ActionPolicy()

    gpu = {
        "gpu_temp": 31.0,
        "gpu_temp_junction": 37.0,
        "gpu_temp_memory": 42.0,
        "gpu_use": 0.0,
        "power_w": 7.0,
        "vram_percent": 0.0,
        "vram_used": None,
        "vram_total": None,
        "gpu_error": None,
    }

    mocks = _mock_collectors(gpu)
    with mocks[0], mocks[1], mocks[2], mocks[3], mocks[4]:
        snapshot = build_snapshot()
        alerts, _ = evaluate_thermal_and_alerts(
            snapshot, thermal_policy, alert_policy, action_policy
        )

    assert "thermal" in snapshot
    assert snapshot["thermal"]["state"] == "ok"
    assert snapshot["thermal"]["temperature_c"] == 42.0
    assert snapshot["thermal"]["should_warn"] is False
    assert snapshot["thermal"]["should_unload"] is False
    assert not [a for a in alerts if "kritisch" in a or "Temperatur" in a]


def test_snapshot_critical_first_reading_emits_alert():
    """Beim ersten kritischen Messwert muss monitor.py die Meldung ausgeben."""
    import monitor
    from monitor import build_snapshot, evaluate_thermal_and_alerts

    monitor.LAST_THERMAL_ALARM_STATE = None  # frischer Start

    thermal_policy = ThermalPolicy()
    alert_policy = AlertPolicy()
    action_policy = ActionPolicy()

    gpu = {
        "gpu_temp": 88.0,
        "gpu_temp_junction": 96.0,
        "gpu_temp_memory": 92.0,
        "gpu_use": 100.0,
        "power_w": 300.0,
        "vram_percent": 40.0,
        "vram_used": None,
        "vram_total": None,
        "gpu_error": None,
    }

    mocks = _mock_collectors(gpu)
    with mocks[0], mocks[1], mocks[2], mocks[3], mocks[4]:
        snapshot = build_snapshot()

        # 1. kritischer Messwert: genau eine Thermal-Meldung
        alerts, _ = evaluate_thermal_and_alerts(
            snapshot, thermal_policy, alert_policy, action_policy
        )
        thermal_alerts = [a for a in alerts if "kritisch" in a]
        assert len(thermal_alerts) == 1, f"erwartet genau 1 kritische Meldung, erhalten: {alerts}"
        assert "96.0" in thermal_alerts[0]

        # 2. Messung im selben Zustand: keine Duplikat-Meldung
        alerts2, _ = evaluate_thermal_and_alerts(
            snapshot, thermal_policy, alert_policy, action_policy
        )
        assert not [a for a in alerts2 if "kritisch" in a], f"Duplikat: {alerts2}"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
