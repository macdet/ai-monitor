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
                 input_tokens=10, cache_tokens=5, timestamp=None):
    return {
        "id": request_id,
        "timestamp": timestamp or recent_timestamp(),
        "model": model,
        "req_path": "/v1/chat/completions",
        "resp_status_code": status,
        "tokens": {
            "input_tokens": input_tokens,
            "output_tokens": 20,
            "cache_tokens": cache_tokens,
        },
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
        insert_requests(db_path, [
            make_request(1, duration_ms=5_000),    # unter Schwelle
            make_request(2, duration_ms=15_000),   # medium
            make_request(3, duration_ms=45_000),   # high
        ])
        slow = [f for f in DiagnosticEngine().run_diagnostics(db_path)
                if f["type"] == "slow_request"]
        assert len(slow) == 2
        by_id = {f["details"]["request_id"]: f["severity"] for f in slow}
        assert by_id[2] == "medium"
        assert by_id[3] == "high"


class TestCacheLoss:
    def test_detects_missing_cache_tokens(self, db_path):
        insert_requests(db_path, [
            make_request(1, input_tokens=100, cache_tokens=0),
            make_request(2, input_tokens=100, cache_tokens=50),
        ])
        findings = DiagnosticEngine().run_diagnostics(db_path)
        cache = [f for f in findings if f["type"] == "cache_loss"]
        assert len(cache) == 1
        assert cache[0]["details"]["request_id"] == 1


class TestModelStatus:
    def test_error_status_is_high(self, db_path):
        insert_models(db_path, [make_model("m1", "error")])
        findings = DiagnosticEngine().run_diagnostics(db_path)
        status_findings = [f for f in findings if f["type"] == "model_status"]
        assert any(f["severity"] == "high" and f["details"]["model"] == "m1"
                   for f in status_findings)

    def test_unloaded_with_recent_requests_is_medium(self, db_path):
        insert_models(db_path, [make_model("m1", "unloaded")])
        insert_requests(db_path, [make_request(1, model="m1")])
        findings = DiagnosticEngine().run_diagnostics(db_path)
        status_findings = [f for f in findings if f["type"] == "model_status"]
        assert any(f["severity"] == "medium" and f["details"]["model"] == "m1"
                   for f in status_findings)

    def test_unloaded_without_requests_is_quiet(self, db_path):
        insert_models(db_path, [make_model("m1", "unloaded")])
        findings = DiagnosticEngine().run_diagnostics(db_path)
        status_findings = [f for f in findings if f["type"] == "model_status"]
        assert status_findings == []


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
        assert mismatch[0]["details"]["request_count"] == 2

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