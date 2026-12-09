#!/usr/bin/env python3
"""Tests für die Diagnose-Engine inkl. MODEL_MISMATCH-Erkennung."""

from datetime import datetime, timedelta, timezone

import pytest

from src.database.schema import (
    insert_models,
    insert_requests,
    insert_system_metrics,
    init_database,
)
from src.diagnostic.engine import DiagnosticEngine, since_iso


@pytest.fixture
def db_path(tmp_path):
    path = str(tmp_path / "diag.db")
    init_database(path)
    return path


def recent_timestamp(minutes_ago=5):
    dt = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def make_request(request_id=1, model="m1", status=200, duration_ms=100,
                 input_tokens=10, cache_tokens=5, timestamp=None,
                 output_tokens=20, prompt_per_second=None,
                 tokens_per_second=None):
    tokens = {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cache_tokens": cache_tokens,
    }
    if prompt_per_second is not None:
        tokens["prompt_per_second"] = prompt_per_second
    if tokens_per_second is not None:
        tokens["tokens_per_second"] = tokens_per_second
    return {
        "id": request_id,
        "timestamp": timestamp or recent_timestamp(),
        "model": model,
        "req_path": "/v1/chat/completions",
        "resp_status_code": status,
        "tokens": tokens,
        "duration_ms": duration_ms,
        "has_capture": True,
        "metadata": {"fifo_priority": "0"},
    }


def make_model(model_id="m1", status="loaded"):
    """Rohformat wie es die llama-swap-API liefert."""
    return {
        "id": model_id,
        "created": 1796838520,
        "owned_by": "llama-swap",
        "status": {"value": status},
    }


def types_of(diagnostics):
    return [d["type"] for d in diagnostics]


class TestHttpErrors:
    def test_detects_client_and_server_errors(self, db_path):
        insert_requests(db_path, [
            make_request(1, status=404),
            make_request(2, status=500),
            make_request(3, status=200),
        ])
        findings = DiagnosticEngine().run_diagnostics(db_path)
        http = [f for f in findings if f["type"] == "http_error"]
        assert len(http) == 2
        severities = {f["details"]["status_code"]: f["severity"] for f in http}
        assert severities[404] == "medium"
        assert severities[500] == "high"


class TestSlowRequests:
    def test_thresholds(self, db_path):
        """Langsame Requests werden pro Modell gruppiert; der schlechteste
        Request bestimmt den Schweregrad."""
        insert_requests(db_path, [
            make_request(1, duration_ms=5_000),    # unter Schwelle
            make_request(2, duration_ms=15_000),   # über Schwelle
            make_request(3, duration_ms=45_000),   # über Very-Slow-Schwelle
        ])
        slow = [f for f in DiagnosticEngine().run_diagnostics(db_path)
                if f["type"] == "slow_request"]
        assert len(slow) == 1  # beide über Schwelle -> ein gruppiert Befund
        assert slow[0]["severity"] == "high"       # 45000 > 30000
        assert slow[0]["details"]["count"] == 2
        assert sorted(slow[0]["details"]["example_request_ids"]) == [2, 3]

    def test_severity_by_worst_request_per_model(self, db_path):
        insert_requests(db_path, [
            make_request(2, duration_ms=15_000),   # nur medium, ein Modell
        ])
        slow = [f for f in DiagnosticEngine().run_diagnostics(db_path)
                if f["type"] == "slow_request"]
        assert len(slow) == 1
        assert slow[0]["severity"] == "medium"
        assert slow[0]["details"]["max_duration_ms"] == 15_000

    def test_grouping_is_per_model(self, db_path):
        """Gleiche Dauer auf zwei Modellen -> zwei gruppierte Befunde."""
        insert_requests(db_path, [
            make_request(2, model="m1", duration_ms=15_000),
            make_request(3, model="m2", duration_ms=15_000),
        ])
        slow = [f for f in DiagnosticEngine().run_diagnostics(db_path)
                if f["type"] == "slow_request"]
        assert len(slow) == 2
        models = {f["details"]["model"] for f in slow}
        assert models == {"m1", "m2"}

    def test_large_request_explained_by_token_volume_is_quiet(self, db_path):
        """Große Anfrage, deren Dauer das Token-Volumen erklärt -> kein Befund.

        Erwartete Rechenzeit: input/pps*1000 + output/tps*1000
        = 10000/1000*1000 + 2000/100*1000 = 10000 + 20000 = 30000 ms.
        34000 ms liegt innerhalb der Toleranz (30000 * 1.25 + 5000 = 42500 ms).
        """
        insert_requests(db_path, [
            make_request(1, duration_ms=34_000, input_tokens=10_000,
                         output_tokens=2_000, prompt_per_second=1000.0,
                         tokens_per_second=100.0),
        ])
        slow = [f for f in DiagnosticEngine().run_diagnostics(db_path)
                if f["type"] == "slow_request"]
        assert slow == []

    def test_unexplained_overhead_is_flagged_with_details(self, db_path):
        """Dauer deutlich über erwarteter Rechenzeit -> Befund mit Overhead.

        Erwartete Rechenzeit 30000 ms; tatsächliche Dauer 70000 ms liegt
        über der Toleranzgrenze von 42500 ms.
        """
        insert_requests(db_path, [
            make_request(1, duration_ms=70_000, input_tokens=10_000,
                         output_tokens=2_000, prompt_per_second=1000.0,
                         tokens_per_second=100.0),
        ])
        slow = [f for f in DiagnosticEngine().run_diagnostics(db_path)
                if f["type"] == "slow_request"]
        assert len(slow) == 1
        assert slow[0]["severity"] == "high"
        assert slow[0]["details"]["expected_compute_ms"] == 30_000
        assert slow[0]["details"]["overhead_ms"] == 40_000

    def test_load_time_overhead_is_flagged(self, db_path):
        """Overhead durch (Modell-)Ladezeit: normale Raten, lange Dauer.

        Erwartete Rechenzeit: 100/100*1000 + 500/100*1000 = 1000 + 5000
        = 6000 ms; 45000 ms tatsächlich -> 39000 ms Overhead (z. B.
        Kaltstart/Modell-Ladezeit) -> Befund.
        """
        insert_requests(db_path, [
            make_request(1, duration_ms=45_000, input_tokens=100,
                         output_tokens=500, prompt_per_second=100.0,
                         tokens_per_second=100.0),
        ])
        slow = [f for f in DiagnosticEngine().run_diagnostics(db_path)
                if f["type"] == "slow_request"]
        assert len(slow) == 1
        assert slow[0]["details"]["overhead_ms"] == 39_000

    def test_no_silent_limit_beyond_5000_requests(self, db_path):
        """Regression P2-6: Die Diagnose darf Requests im Zeitfenster nicht
        stumm auf 5000 begrenzen; der gruppierte Count muss alle erfassen."""
        insert_requests(db_path, [
            make_request(i, duration_ms=15_000) for i in range(1, 5002)
        ])
        slow = [f for f in DiagnosticEngine().run_diagnostics(db_path)
                if f["type"] == "slow_request"]
        assert len(slow) == 1
        assert slow[0]["details"]["count"] == 5001


class TestCacheLoss:
    def test_session_continuation_without_cache_is_flagged(self, db_path):
        """Fortsetzung derselben Sitzung ohne Cache -> Befund."""
        insert_requests(db_path, [
            make_request(1, input_tokens=2_000, cache_tokens=1_500,
                         timestamp=recent_timestamp(minutes_ago=10)),
            make_request(2, input_tokens=2_000, cache_tokens=0,
                         timestamp=recent_timestamp(minutes_ago=5)),
        ])
        cache = [f for f in DiagnosticEngine().run_diagnostics(db_path)
                 if f["type"] == "cache_loss"]
        assert len(cache) == 1
        assert cache[0]["details"]["count"] == 1
        assert cache[0]["details"]["example_request_ids"] == [2]

    def test_first_request_without_cache_is_quiet(self, db_path):
        """Erster Request einer Sitzung hat legitimerweise keinen Cache."""
        insert_requests(db_path, [
            make_request(1, input_tokens=2_000, cache_tokens=0),
        ])
        cache = [f for f in DiagnosticEngine().run_diagnostics(db_path)
                 if f["type"] == "cache_loss"]
        assert cache == []

    def test_small_request_without_cache_is_quiet(self, db_path):
        """Kleine Anfragen erzeugen keinen wiederverwendbaren Prefix-Cache."""
        insert_requests(db_path, [
            make_request(1, input_tokens=2_000, cache_tokens=1_500,
                         timestamp=recent_timestamp(minutes_ago=10)),
            make_request(2, input_tokens=100, cache_tokens=0,
                         timestamp=recent_timestamp(minutes_ago=5)),
        ])
        cache = [f for f in DiagnosticEngine().run_diagnostics(db_path)
                 if f["type"] == "cache_loss"]
        assert cache == []

    def test_other_model_does_not_count_as_session(self, db_path):
        """Cache-Aktivität eines anderen Modells ist keine Sitzungsbasis."""
        insert_requests(db_path, [
            make_request(1, model="m1", input_tokens=2_000, cache_tokens=1_500,
                         timestamp=recent_timestamp(minutes_ago=10)),
            make_request(2, model="m2", input_tokens=2_000, cache_tokens=0,
                         timestamp=recent_timestamp(minutes_ago=5)),
        ])
        cache = [f for f in DiagnosticEngine().run_diagnostics(db_path)
                 if f["type"] == "cache_loss"]
        assert cache == []

    def test_cache_still_active_is_quiet(self, db_path):
        insert_requests(db_path, [
            make_request(1, input_tokens=2_000, cache_tokens=1_500,
                         timestamp=recent_timestamp(minutes_ago=10)),
            make_request(2, input_tokens=2_000, cache_tokens=1_800,
                         timestamp=recent_timestamp(minutes_ago=5)),
        ])
        cache = [f for f in DiagnosticEngine().run_diagnostics(db_path)
                 if f["type"] == "cache_loss"]
        assert cache == []


class TestModelStatus:
    def test_error_status_is_high(self, db_path):
        insert_models(db_path, [make_model("m1", "error")])
        findings = DiagnosticEngine().run_diagnostics(db_path)
        status_findings = [f for f in findings if f["type"] == "model_status"]
        assert any(f["severity"] == "high" and f["details"]["model"] == "m1"
                   for f in status_findings)

    def test_unloaded_is_normal_idle_behavior(self, db_path):
        """'unloaded' ist das normale Idle-Verhalten von llama-swap.

        Auch bei Nachfrage im Zeitfenster wird ein entladenes Modell nicht
        als Fehler gewertet (normale Modellentladung nach Inaktivität).
        """
        insert_models(db_path, [make_model("m1", "unloaded")])
        insert_requests(db_path, [make_request(1, model="m1")])
        findings = DiagnosticEngine().run_diagnostics(db_path)
        status_findings = [f for f in findings if f["type"] == "model_status"]
        assert status_findings == []

    def test_unloaded_without_requests_is_quiet(self, db_path):
        insert_models(db_path, [make_model("m1", "unloaded")])
        findings = DiagnosticEngine().run_diagnostics(db_path)
        status_findings = [f for f in findings if f["type"] == "model_status"]
        assert status_findings == []

    def test_unexpected_status_with_requests_is_medium(self, db_path):
        insert_models(db_path, [make_model("m1", "crashed")])
        insert_requests(db_path, [make_request(1, model="m1")])
        findings = DiagnosticEngine().run_diagnostics(db_path)
        status_findings = [f for f in findings if f["type"] == "model_status"]
        assert any(f["severity"] == "medium" and f["details"]["model"] == "m1"
                   for f in status_findings)


class TestMemoryUsage:
    def test_ram_critical(self, db_path):
        insert_system_metrics(db_path, {
            "llamaswap_memory_total_bytes": 1000,
            "llamaswap_memory_used_bytes": 950,  # 95% -> high
        })
        findings = DiagnosticEngine().run_diagnostics(db_path)
        mem = [f for f in findings if f["type"] == "memory_usage"]
        assert len(mem) == 1
        assert mem[0]["severity"] == "high"

    def test_ram_warning(self, db_path):
        insert_system_metrics(db_path, {
            "llamaswap_memory_total_bytes": 1000,
            "llamaswap_memory_used_bytes": 850,  # 85% -> medium
        })
        findings = DiagnosticEngine().run_diagnostics(db_path)
        mem = [f for f in findings if f["type"] == "memory_usage"]
        assert len(mem) == 1
        assert mem[0]["severity"] == "medium"

    def test_vram_check(self, db_path):
        insert_system_metrics(db_path, {
            "llamaswap_gpu_memory_total_bytes": 1000,
            "llamaswap_gpu_memory_used_bytes": 910,  # 91% -> high
        })
        findings = DiagnosticEngine().run_diagnostics(db_path)
        mem = [f for f in findings if f["type"] == "memory_usage"]
        assert any(f["severity"] == "high" and "VRAM" in f["message"]
                   for f in mem)

    def test_healthy_system_is_quiet(self, db_path):
        insert_system_metrics(db_path, {
            "llamaswap_memory_total_bytes": 1000,
            "llamaswap_memory_used_bytes": 100,  # 10%
        })
        findings = DiagnosticEngine().run_diagnostics(db_path)
        assert [f for f in findings if f["type"] == "memory_usage"] == []

    def test_missing_metrics_is_quiet(self, db_path):
        findings = DiagnosticEngine().run_diagnostics(db_path)
        assert [f for f in findings if f["type"] == "memory_usage"] == []


class TestModelMismatch:
    def test_unknown_model_in_requests(self, db_path):
        insert_models(db_path, [make_model("m1", "loaded")])
        insert_requests(db_path, [
            make_request(1, model="m1"),
            make_request(2, model="geheim-model"),
            make_request(3, model="geheim-model"),
        ])
        findings = DiagnosticEngine().run_diagnostics(db_path)
        mismatch = [f for f in findings if f["type"] == "model_mismatch"]
        assert len(mismatch) == 1
        assert mismatch[0]["severity"] == "high"
        assert mismatch[0]["details"]["model"] == "geheim-model"
        assert mismatch[0]["details"]["count"] == 2

    def test_no_mismatch_when_all_known(self, db_path):
        insert_models(db_path, [make_model("m1", "loaded")])
        insert_requests(db_path, [make_request(1, model="m1")])
        findings = DiagnosticEngine().run_diagnostics(db_path)
        assert [f for f in findings if f["type"] == "model_mismatch"] == []

    def test_no_mismatch_without_model_list(self, db_path):
        """Ohne Modellliste gibt es keine Vergleichsbasis -> kein Befund."""
        insert_requests(db_path, [make_request(1, model="beliebig")])
        findings = DiagnosticEngine().run_diagnostics(db_path)
        assert [f for f in findings if f["type"] == "model_mismatch"] == []

    def test_failed_requests_do_not_count_as_mismatch(self, db_path):
        """404-Requests auf unbekanntes Modell sind http_error, kein Mismatch.

        Regression: Client-Konfigurations-Tippfehler (z. B. gpt-6.2-sol mit
        6× 404) lösen sonst MODEL_MISMATCH-Fehlalarme aus, obwohl der Fehler
        bereits über http_error erfasst ist.
        """
        insert_models(db_path, [make_model("m1", "loaded")])
        insert_requests(db_path, [
            make_request(1, model="gpt-6.2-sol", status=404),
            make_request(2, model="gpt-6.2-sol", status=404),
        ])
        findings = DiagnosticEngine().run_diagnostics(db_path)
        assert [f for f in findings if f["type"] == "model_mismatch"] == []
        http = [f for f in findings if f["type"] == "http_error"]
        assert len(http) == 1
        assert http[0]["details"]["count"] == 2

    def test_mixed_failed_and_success_counts_only_success(self, db_path):
        """Nur die erfolgreichen Requests zählen als Mismatch-Evidenz."""
        insert_models(db_path, [make_model("m1", "loaded")])
        insert_requests(db_path, [
            make_request(1, model="geheim-model", status=404),
            make_request(2, model="geheim-model", status=200),
            make_request(3, model="geheim-model", status=200),
        ])
        mismatch = [f for f in DiagnosticEngine().run_diagnostics(db_path)
                    if f["type"] == "model_mismatch"]
        assert len(mismatch) == 1
        assert mismatch[0]["details"]["count"] == 2


class TestCurrentVsHistorical:
    def test_fresh_finding_is_current(self, db_path):
        insert_requests(db_path, [
            make_request(1, status=500, timestamp=recent_timestamp(minutes_ago=5)),
        ])
        http = [f for f in DiagnosticEngine().run_diagnostics(db_path)
                if f["type"] == "http_error"]
        assert http[0]["status"] == "current"

    def test_old_finding_in_window_is_historical(self, db_path):
        insert_requests(db_path, [
            make_request(1, status=500,
                         timestamp=recent_timestamp(minutes_ago=60 * 5)),
        ])
        http = [f for f in DiagnosticEngine().run_diagnostics(db_path,
                                                              hours_back=24)]
        assert len(http) == 1
        assert http[0]["status"] == "historical"

    def test_freshness_window_is_configurable(self, db_path):
        insert_requests(db_path, [
            make_request(1, status=500,
                         timestamp=recent_timestamp(minutes_ago=50)),
        ])
        # 50 min alt: mit 1h-Fenster aktuell, mit 0.5h-Fenster historisch
        engine = DiagnosticEngine(current_window_hours=1)
        http = [f for f in engine.run_diagnostics(db_path)
                if f["type"] == "http_error"]
        assert http[0]["status"] == "current"
        engine = DiagnosticEngine(current_window_hours=0.5)
        http = [f for f in engine.run_diagnostics(db_path)
                if f["type"] == "http_error"]
        assert http[0]["status"] == "historical"

    def test_unparseable_timestamp_is_historical(self, db_path):
        """Nicht parsebare/fehlende Zeitstempel gelten als 'historical',
        damit unbekannte Daten nicht fälschlich als aktuell gelten."""
        from src.diagnostic.engine import DiagnosticEngine as E
        engine = E()
        assert engine._mark_status({"type": "x"}, None)["status"] == "historical"
        assert engine._mark_status({"type": "x"}, "kein-zeitstempel")["status"] == "historical"
        assert engine._mark_status({"type": "x"}, recent_timestamp())["status"] == "current"

    def test_model_status_findings_are_current(self, db_path):
        """Modellstatus ist ein aktueller Zustand, unabhängig von Requests."""
        insert_models(db_path, [make_model("m1", "error")])
        status_findings = [f for f in DiagnosticEngine().run_diagnostics(db_path)
                           if f["type"] == "model_status"]
        assert status_findings and all(f["status"] == "current"
                                       for f in status_findings)


class TestRecommendations:
    def test_every_finding_has_a_recommendation(self, db_path):
        """Jeder Befundtyp trägt eine konkrete Handlungsempfehlung."""
        insert_models(db_path, [make_model("m1", "loaded")])
        insert_requests(db_path, [
            make_request(1, status=500),
            make_request(2, duration_ms=45_000),
            make_request(3, input_tokens=2_000, cache_tokens=1_500,
                         timestamp=recent_timestamp(minutes_ago=10)),
            make_request(4, input_tokens=2_000, cache_tokens=0,
                         timestamp=recent_timestamp(minutes_ago=5)),
        ])
        insert_system_metrics(db_path, {
            "llamaswap_memory_total_bytes": 1000,
            "llamaswap_memory_used_bytes": 950,
        })
        findings = DiagnosticEngine().run_diagnostics(db_path)
        assert len(findings) > 0
        for finding in findings:
            rec = finding.get("recommendation")
            assert rec, f"Befund {finding['type']} ohne Empfehlung"
            assert len(rec) > 20

    def test_grouped_http_error_has_count_and_timestamps(self, db_path):
        insert_requests(db_path, [
            make_request(1, status=500,
                         timestamp=recent_timestamp(minutes_ago=30)),
            make_request(2, status=500,
                         timestamp=recent_timestamp(minutes_ago=10)),
        ])
        http = [f for f in DiagnosticEngine().run_diagnostics(db_path)
                if f["type"] == "http_error"]
        assert len(http) == 1
        details = http[0]["details"]
        assert details["count"] == 2
        assert details["first_seen"] < details["last_seen"]
        # IDs in DB-Reihenfolge (neuester zuerst)
        assert sorted(details["example_request_ids"]) == [1, 2]


class TestTimeWindow:
    def test_old_requests_are_ignored(self, db_path):
        insert_models(db_path, [make_model("m1", "loaded")])
        insert_requests(db_path, [
            make_request(1, status=500,
                         timestamp=recent_timestamp(minutes_ago=60 * 48)),
        ])
        findings = DiagnosticEngine().run_diagnostics(db_path, hours_back=24)
        assert [f for f in findings if f["type"] == "http_error"] == []

    def test_since_iso_format_matches_llamaswap(self):
        value = since_iso(1)
        assert value.endswith("Z")
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")  # muss parsebar sein


class TestEmptyDatabase:
    def test_no_findings_on_empty_db(self, db_path):
        assert DiagnosticEngine().run_diagnostics(db_path) == []