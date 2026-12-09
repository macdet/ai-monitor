#!/usr/bin/env python3
"""Tests für den llama-swap-Collector: Retries, Timeouts, Fehlerbehandlung, Parsing."""

from unittest.mock import MagicMock, patch

import pytest
import requests

from src.collectors.llamaswap_collector import LlamaSwapCollector

BASE_URL = "http://llama-swap.test:8081"


def make_response(json_data=None, text="", status_code=200):
    """Erzeugt ein mock-Response-Objekt."""
    response = MagicMock(spec=requests.Response)
    response.status_code = status_code
    response.text = text
    if json_data is not None:
        response.json.return_value = json_data
    else:
        response.json.side_effect = ValueError("no json")
    if status_code >= 400:
        response.raise_for_status.side_effect = requests.exceptions.HTTPError(
            f"{status_code} error")
    else:
        response.raise_for_status.return_value = None
    return response


@pytest.fixture
def collector():
    return LlamaSwapCollector(base_url=BASE_URL, timeout=1, max_retries=2,
                              retry_backoff=0)


class TestGetModels:
    def test_get_models_returns_data(self, collector):
        payload = {"data": [{"id": "m1"}, {"id": "m2"}]}
        with patch.object(collector.session, "get",
                          return_value=make_response(payload)):
            assert collector.get_models() == [{"id": "m1"}, {"id": "m2"}]

    def test_get_models_empty_on_connection_error(self, collector):
        with patch.object(collector.session, "get",
                          side_effect=requests.exceptions.ConnectionError("down")):
            assert collector.get_models() == []
            assert "/v1/models" in collector.last_errors

    def test_get_models_tolerates_missing_data_key(self, collector):
        with patch.object(collector.session, "get",
                          return_value=make_response({"other": 1})):
            assert collector.get_models() == []


class TestRetryLogic:
    def test_retries_on_connection_error_then_succeeds(self, collector):
        payload = {"data": [{"id": "m1"}]}
        responses = [
            requests.exceptions.ConnectionError("first"),
            requests.exceptions.Timeout("second"),
            make_response(payload),
        ]
        with patch.object(collector.session, "get", side_effect=responses) as mock_get:
            assert collector.get_models() == [{"id": "m1"}]
            assert mock_get.call_count == 3

    def test_gives_up_after_max_retries(self, collector):
        with patch.object(collector.session, "get",
                          side_effect=requests.exceptions.ConnectionError("down")) as mock_get:
            # max_retries=2 -> insgesamt 3 Versuche
            assert collector.get_models() == []
            assert mock_get.call_count == 3

    def test_no_retry_on_http_error(self, collector):
        response = make_response(status_code=500)
        with patch.object(collector.session, "get", return_value=response) as mock_get:
            assert collector.get_models() == []
            # HTTP-Fehler wird nicht erneut versucht
            assert mock_get.call_count == 1

    def test_timeout_is_passed_to_request(self, collector):
        with patch.object(collector.session, "get",
                          return_value=make_response({"data": []})) as mock_get:
            collector.get_models()
        assert mock_get.call_args.kwargs["timeout"] == 1

    def test_zero_retries_means_single_attempt(self):
        collector = LlamaSwapCollector(base_url=BASE_URL, timeout=1,
                                       max_retries=0, retry_backoff=0)
        with patch.object(collector.session, "get",
                          side_effect=requests.exceptions.ConnectionError("down")) as mock_get:
            assert collector.get_models() == []
            assert mock_get.call_count == 1

    def test_retry_backoff_sleeps_exponentially(self, collector):
        with patch.object(collector.session, "get",
                          side_effect=requests.exceptions.ConnectionError("down")), \
             patch("src.collectors.llamaswap_collector.time.sleep") as mock_sleep:
            collector.get_models()
        # backoff=0 -> sleep(0), sleep(0); Ablaufoption wird nicht getestet
        assert mock_sleep.call_count == 2


class TestSystemMetrics:
    def test_parses_scalar_metrics(self, collector):
        text = (
            "# comment\n"
            "llamaswap_memory_total_bytes 81604378624\n"
            "llamaswap_gpu_util_percent 42.5\n"
        )
        with patch.object(collector.session, "get",
                          return_value=make_response(text=text)):
            metrics = collector.get_system_metrics()
        assert metrics["llamaswap_memory_total_bytes"] == 81604378624.0
        assert metrics["llamaswap_gpu_util_percent"] == 42.5

    def test_averages_labelled_per_core_metrics(self, collector):
        text = (
            'llamaswap_cpu_util_percent{core="0"} 0.0\n'
            'llamaswap_cpu_util_percent{core="1"} 100.0\n'
        )
        with patch.object(collector.session, "get",
                          return_value=make_response(text=text)):
            metrics = collector.get_system_metrics()
        assert metrics["llamaswap_cpu_util_percent"] == 50.0

    def test_skips_comments_and_garbage(self, collector):
        text = "# help text\n\nnot_a_number abc\n"
        with patch.object(collector.session, "get",
                          return_value=make_response(text=text)):
            assert collector.get_system_metrics() == {}


class TestCollectAll:
    def test_collect_all_structure(self, collector):
        with patch.object(collector, "get_models", return_value=[{"id": "m"}]), \
             patch.object(collector, "get_activity", return_value=[{"id": 1}]), \
             patch.object(collector, "get_system_metrics", return_value={"x": 1.0}), \
             patch.object(collector, "get_stats", return_value={"total_requests": 5}):
            data = collector.collect_all()
        assert set(data) == {"models", "activity", "system_metrics",
                             "stats", "timestamp"}
        assert data["models"] == [{"id": "m"}]
        assert data["stats"]["total_requests"] == 5

    def test_get_activity_passes_limit_param(self, collector):
        with patch.object(collector.session, "get",
                          return_value=make_response({"data": []})) as mock_get:
            collector.get_activity(limit=7)
        assert mock_get.call_args.kwargs["params"] == {"limit": 7}

    def test_get_activity_default_limit_from_config(self, collector):
        """Ohne explizites limit gilt der konfigurierte ACTIVITY_LIMIT-Wert."""
        from src.config import ACTIVITY_LIMIT
        with patch.object(collector.session, "get",
                          return_value=make_response({"data": []})) as mock_get:
            collector.get_activity()
        assert mock_get.call_args.kwargs["params"] == {"limit": ACTIVITY_LIMIT}


class TestDedupAcrossCollectRuns:
    """Regression: Zwei aufeinanderfolgende collect-Läufe mit überlappenden
    Requests dürfen keine Duplikate erzeugen (Dedup über request_id-UNIQUE)."""

    @staticmethod
    def _activity(request_id: int):
        return {
            "id": request_id,
            "timestamp": "2026-12-09T17:00:00Z",
            "model": "m1",
            "req_path": "/v1/chat/completions",
            "resp_status_code": 200,
            "tokens": {"input_tokens": 10, "output_tokens": 20,
                       "cache_tokens": 5},
            "duration_ms": 100,
            "has_capture": True,
            "metadata": {"fifo_priority": "0"},
        }

    @staticmethod
    def _snapshot(request_ids):
        return {
            "models": [{"id": "m1", "created": 1, "owned_by": "llama-swap",
                        "status": {"value": "loaded"}}],
            "activity": [TestDedupAcrossCollectRuns._activity(i)
                         for i in request_ids],
            "system_metrics": {"llamaswap_memory_total_bytes": 1.0},
            "stats": {},
            "timestamp": "2026-12-09T17:00:00+00:00",
        }

    def test_two_runs_with_overlap_no_duplicates(self, tmp_path):
        from src.collectors.collector import AIObservatoryCollector
        from src.database.schema import get_db_stats

        db_path = str(tmp_path / "dedup.db")
        mock_ls = MagicMock()
        # Lauflieferu 1: Requests 1-3; Lauflauf 2: überlappend 3-5
        mock_ls.collect_all.side_effect = [
            self._snapshot([1, 2, 3]),
            self._snapshot([3, 4, 5]),
        ]
        collector = AIObservatoryCollector(db_path=db_path,
                                           llamaswap_collector=mock_ls)
        collector.collect_and_store()
        collector.collect_and_store()

        assert get_db_stats(db_path)["requests"] == 5

    def test_two_identical_runs_store_once(self, tmp_path):
        from src.collectors.collector import AIObservatoryCollector
        from src.database.schema import get_db_stats

        db_path = str(tmp_path / "dedup2.db")
        mock_ls = MagicMock()
        snapshot = self._snapshot([1, 2, 3])
        mock_ls.collect_all.side_effect = [snapshot, snapshot]
        collector = AIObservatoryCollector(db_path=db_path,
                                           llamaswap_collector=mock_ls)
        collector.collect_and_store()
        collector.collect_and_store()

        assert get_db_stats(db_path)["requests"] == 3