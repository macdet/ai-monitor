#!/usr/bin/env python3
"""
Tests für die 60-Sekunden-Regel in util/thermal_policy.py.

Verwendet eine simulierte monoton wachsende Uhr (FakeClock) und
unregelmäßige Messabstände. Alle Prüfungen laufen mit assert und
ohne echte Wartezeit – das Skript ist in < 1 s abgeschlossen.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from util.thermal_policy import GpuTemps, ThermalPolicy


class FakeClock:
    """Simulierte monotone Uhr (ersetzt time.monotonic in der Policy)."""

    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _policy(clock: FakeClock) -> ThermalPolicy:
    return ThermalPolicy(
        warn_temp_c=85.0,
        critical_temp_c=95.0,
        recover_temp_c=75.0,
        critical_hits_needed=3,
        history_size=3,
        warn_delay_s=60.0,
        clock=clock,
    )


def _hotspot(temp: float | None) -> GpuTemps:
    return GpuTemps(edge=None, hotspot=temp, mem=None)


def test_86c_no_warn_at_59s_warn_at_60s() -> None:
    """86 °C mit unregelmäßigen Abständen: 59 s keine Warnung, 60 s Warnung."""
    clock = FakeClock()
    policy = _policy(clock)

    d = policy.evaluate(temps_raw=_hotspot(86.0))          # t=0.0: Timer startet
    assert d.state == "ok" and not d.should_warn
    assert policy._warn_timer_start == 0.0

    # Unregelmäßige Messabstände (exakt darstellbar, landen auf t=59.0):
    for delta in (7.25, 15.5, 9.75, 20.5, 6.0):
        clock.advance(delta)
        d = policy.evaluate(temps_raw=_hotspot(86.0))
        assert d.state == "ok", f"t={clock.now:.1f}s: unerwartet {d.state}"
        assert not d.should_warn, f"t={clock.now:.1f}s: zu frühe Warnung"

    assert abs(clock.now - 59.0) < 1e-9, f"Uhr endet bei {clock.now!r}, nicht 59.0"
    d = policy.evaluate(temps_raw=_hotspot(86.0))          # t≈59.0: noch 1 s zu früh
    assert d.state == "ok"
    assert not d.should_warn, "t=59.0s: Warnung vor 60 s nicht erlaubt"

    clock.advance(1.0)                                     # t=60.0
    d = policy.evaluate(temps_raw=_hotspot(86.0))
    assert d.state == "warn", f"t=60.0s: erwartet 'warn', bekommen '{d.state}'"
    assert d.should_warn, "t=60.0s: should_warn muss True sein"


def test_reset_below_85c() -> None:
    """Rücksetzen des Timers durch einen Wert unter 85 °C."""
    clock = FakeClock()
    policy = _policy(clock)

    policy.evaluate(temps_raw=_hotspot(86.0))              # t=0.0: Timer läuft
    clock.advance(59.0)
    d = policy.evaluate(temps_raw=_hotspot(86.0))
    assert not d.should_warn

    clock.advance(0.5)                                     # t=59.5
    d = policy.evaluate(temps_raw=_hotspot(84.9))          # unter 85 °C
    assert d.state == "ok"
    assert policy._warn_timer_start is None, "Timer wurde bei <85°C nicht zurückgesetzt"

    clock.advance(0.5)                                     # t=60.0
    d = policy.evaluate(temps_raw=_hotspot(86.0))          # Neustart, erst 0.5 s alt
    assert d.state == "ok"
    assert not d.should_warn, "Timer lief weiter statt neu zu starten"

    clock.advance(59.0)                                    # t=119.0 (59 s nach Neustart)
    d = policy.evaluate(temps_raw=_hotspot(86.0))
    assert not d.should_warn, "t=119.0s: Warnung vor 60 s nach Neustart"

    clock.advance(1.0)                                     # t=120.0 (60 s nach Neustart)
    d = policy.evaluate(temps_raw=_hotspot(86.0))
    assert d.state == "warn" and d.should_warn


def test_reset_on_missing_measurement() -> None:
    """Rücksetzen des Timers bei Messausfall (alle Werte None)."""
    clock = FakeClock()
    policy = _policy(clock)

    policy.evaluate(temps_raw=_hotspot(86.0))              # t=0.0: Timer läuft
    clock.advance(59.0)
    d = policy.evaluate(temps_raw=GpuTemps(edge=None, hotspot=None, mem=None))
    assert d.state == "unknown"
    assert policy._warn_timer_start is None, "Timer wurde bei Messausfall nicht zurückgesetzt"

    clock.advance(1.0)                                     # t=60.0
    d = policy.evaluate(temps_raw=_hotspot(86.0))          # Neustart, 1 s alt
    assert d.state == "ok"
    assert not d.should_warn, "Timer lief weiter statt neu zu starten"

    clock.advance(60.0)                                    # t=120.0 (60 s nach Neustart)
    d = policy.evaluate(temps_raw=_hotspot(86.0))
    assert d.state == "warn" and d.should_warn


def test_instant_critical_at_exactly_95c() -> None:
    """Sofortalarm: bereits der erste Messwert bei exakt 95 °C."""
    clock = FakeClock()
    policy = _policy(clock)
    d = policy.evaluate(temps_raw=_hotspot(95.0))
    assert d.state == "critical", f"95.0 °C: erwartet 'critical', bekommen '{d.state}'"
    assert d.should_warn, "95.0 °C: should_warn muss sofort True sein"
    assert d.reason, "95.0 °C: reason muss gesetzt sein"
    assert policy._warn_timer_start is None


def test_instant_critical_at_96c() -> None:
    """Sofortalarm: bereits der erste Messwert bei 96 °C."""
    clock = FakeClock()
    policy = _policy(clock)
    d = policy.evaluate(temps_raw=_hotspot(96.0))
    assert d.state == "critical", f"96.0 °C: erwartet 'critical', bekommen '{d.state}'"
    assert d.should_warn, "96.0 °C: should_warn muss sofort True sein"
    assert d.reason, "96.0 °C: reason muss gesetzt sein"
    assert policy._warn_timer_start is None


def test_sequence_96_94_84_75_recovery_hysteresis() -> None:
    """Folge 96 → 94 → 84 → 75 °C: nach 'critical' bleibt 'warn' bis <75 °C."""
    clock = FakeClock()
    policy = _policy(clock)

    d96 = policy.evaluate(temps_raw=_hotspot(96.0))
    assert d96.state == "critical" and d96.should_warn

    d94 = policy.evaluate(temps_raw=_hotspot(94.0))
    assert d94.state == "warn", f"94°C nach kritisch: erwartet 'warn', bekommen '{d94.state}'"
    assert d94.should_warn

    d84 = policy.evaluate(temps_raw=_hotspot(84.0))
    assert d84.state == "warn", f"84°C nach kritisch: erwartet 'warn', bekommen '{d84.state}'"
    assert d84.should_warn

    d75 = policy.evaluate(temps_raw=_hotspot(75.0))
    assert d75.state == "warn", "75°C (nicht unter der Erholungsschwelle) muss noch warnen"

    d74 = policy.evaluate(temps_raw=_hotspot(74.9))
    assert d74.state == "ok" and not d74.should_warn
    assert not policy._latched_hot, "Latch muss erst unterhalb der Erholungsschwelle fallen"


def test_unload_needs_3_consecutive_criticals() -> None:
    """critical_hits_needed=3 bleibt wirksam (kein 60-Hit-Hack)."""
    clock = FakeClock()
    policy = _policy(clock)
    d1 = policy.evaluate(temps_raw=_hotspot(96.0))
    d2 = policy.evaluate(temps_raw=_hotspot(96.0))
    d3 = policy.evaluate(temps_raw=_hotspot(96.0))
    assert all(d.state == "critical" for d in (d1, d2, d3))
    assert not d2.should_unload, "nach 2 Hits darf noch nicht entladen werden"
    assert d3.should_unload, "nach 3 aufeinanderfolgenden kritischen Hits entladen"


TESTS = [
    test_86c_no_warn_at_59s_warn_at_60s,
    test_reset_below_85c,
    test_reset_on_missing_measurement,
    test_instant_critical_at_exactly_95c,
    test_instant_critical_at_96c,
    test_sequence_96_94_84_75_recovery_hysteresis,
    test_unload_needs_3_consecutive_criticals,
]


if __name__ == "__main__":
    wall_start = time.monotonic()
    failures = 0
    for test in TESTS:
        try:
            test()
        except AssertionError as exc:
            failures += 1
            print(f"FEHLGESCHLAGEN  {test.__name__}: {exc}")
        else:
            print(f"bestanden        {test.__name__}")
    wall = time.monotonic() - wall_start
    print(f"\n{len(TESTS) - failures}/{len(TESTS)} Tests bestanden, "
          f"Laufzeit (echte Zeit): {wall:.3f} s")
    sys.exit(1 if failures else 0)
