#!/usr/bin/env python3
"""Tests für die CLI (aiobs): status, live, collect, doctor, report, export."""

import csv
import json
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from src.cli.main import main
from src.database.schema import (
    init_database,
    insert_models,
    insert_requests,
)


def _now_z() -> str:
    """Aktueller UTC-Zeitstempel im 'Z'-Format (innerhalb des Diagnose-Fensters)."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture
def runner():
    return CliRunner()


@pytest.fixture
def db_path(tmp_path):
    path = str(tmp_path / "cli.db")
    init_database(path)
    return path


def seed(db_path):
    insert_requests(db_path, [{
        "id": 1,
        "timestamp": _now_z(),
        "model": "m1",
        "req_path": "/v1/chat/completions",
        "resp_status_code": 200,
        "tokens": {"input_tokens": 10, "output_tokens": 20, "cache_tokens": 5},
        "duration_ms": 100,
        "has_capture": True,
        "metadata": {"fifo_priority": "0"},
    }])
    insert_models(db_path, [{
        "id": "m1",
        "created": 1796838520,
        "owned_by": "llama-swap",
        "status": {"value": "loaded"},
    }])


class TestStatus:
    def test_empty_db(self, runner, db_path):
        result = runner.invoke(main, ["--db", db_path, "status"])
        assert result.exit_code == 0
        assert "Keine Modelle gefunden" in result.output

    def test_with_models(self, runner, db_path):
        seed(db_path)
        result = runner.invoke(main, ["--db", db_path, "status"])
        assert result.exit_code == 0
        assert "m1" in result.output
        assert "loaded" in result.output


class TestLive:
    def test_empty_db(self, runner, db_path):
        result = runner.invoke(main, ["--db", db_path, "live"])
        assert result.exit_code == 0
        assert "Keine Requests gefunden" in result.output

    def test_with_requests(self, runner, db_path):
        seed(db_path)
        result = runner.invoke(main, ["--db", db_path, "live"])
        assert result.exit_code == 0
        assert "m1" in result.output


class TestCollect:
    def test_collect_stores_data(self, runner, db_path):
        fake_stats = {"requests": 1, "models": 1, "system_metrics": 1,
                      "pruned": 0}
        with patch("src.collectors.collector.AIObservatoryCollector") as mock_cls:
            mock_cls.return_value.collect_and_store.return_value = fake_stats
            result = runner.invoke(main, ["--db", db_path, "collect"])
        assert result.exit_code == 0
        assert "Gespeichert" in result.output
        mock_cls.return_value.collect_and_store.assert_called_once()

    def test_collect_failure_exits_2(self, runner, db_path):
        with patch("src.collectors.collector.AIObservatoryCollector") as mock_cls:
            mock_cls.return_value.collect_and_store.side_effect = \
                RuntimeError("down")
            result = runner.invoke(main, ["--db", db_path, "collect"])
        assert result.exit_code == 2


class TestDoctor:
    def _mock_collector(self, models):
        mock = MagicMock()
        mock.get_models.return_value = models
        mock.base_url = "http://test:8081"
        return mock

    def test_healthy(self, runner, db_path):
        seed(db_path)
        mock_collector = self._mock_collector(
            [{"id": "m1", "status": {"value": "loaded"}}])
        with patch("src.collectors.llamaswap_collector.LlamaSwapCollector",
                   return_value=mock_collector):
            result = runner.invoke(main, ["--db", db_path, "doctor"])
        assert result.exit_code == 0
        assert "erreichbar" in result.output
        assert "Keine Diagnosebefunde" in result.output

    def test_unreachable_llamaswap(self, runner, db_path):
        mock_collector = self._mock_collector([])
        with patch("src.collectors.llamaswap_collector.LlamaSwapCollector",
                   return_value=mock_collector):
            result = runner.invoke(main, ["--db", db_path, "doctor"])
        # keine high-Befunde -> Exit 0, aber Fehlermeldung sichtbar
        assert "NICHT erreichbar" in result.output

    def test_high_severity_finds_exit_1(self, runner, db_path):
        insert_requests(db_path, [{
            "id": 99,
            "timestamp": _now_z(),
            "model": "m1",
            "req_path": "/v1/chat/completions",
            "resp_status_code": 500,
            "tokens": {},
            "duration_ms": 10,
            "has_capture": False,
            "metadata": {},
        }])
        mock_collector = self._mock_collector([])
        with patch("src.collectors.llamaswap_collector.LlamaSwapCollector",
                   return_value=mock_collector):
            result = runner.invoke(main, ["--db", db_path, "doctor"])
        assert result.exit_code == 1

    def test_high_findings_listed_individually_with_summary(self, runner, db_path):
        """Regression: HIGH-Befunde werden einzeln aufgelistet und die
        Anzahl pro Schweregrad im stdout zusammengefasst (nicht nur auf
        stderr), damit Details nicht verloren gehen."""
        insert_requests(db_path, [
            {
                "id": 99,
                "timestamp": _now_z(),
                "model": "m1",
                "req_path": "/v1/chat/completions",
                "resp_status_code": 500,
                "tokens": {},
                "duration_ms": 10,
                "has_capture": False,
                "metadata": {},
            },
            {
                "id": 98,
                "timestamp": _now_z(),
                "model": "m1",
                "req_path": "/v1/chat/completions",
                "resp_status_code": 404,
                "tokens": {},
                "duration_ms": 10,
                "has_capture": False,
                "metadata": {},
            },
        ])
        mock_collector = self._mock_collector(
            [{"id": "m1", "status": {"value": "loaded"}}])
        with patch("src.collectors.llamaswap_collector.LlamaSwapCollector",
                   return_value=mock_collector):
            result = runner.invoke(main, ["--db", db_path, "doctor"])
        assert result.exit_code == 1
        # beide Befunde einzeln sichtbar (Request-IDs in den Meldungen)
        assert "Request 99" in result.output
        assert "Request 98" in result.output
        # Zusammenfassung mit Anzahl pro Schweregrad im stdout
        assert "Zusammenfassung: 1 HIGH, 1 MEDIUM, 0 LOW" in result.output
        # HIGH steht vor MEDIUM (Sortierung)
        assert result.output.index("HIGH") < result.output.index("MEDIUM")

    def test_compact_output_separates_current_and_historical(self, runner,
                                                              db_path):
        """Doctor trennt aktuelle von historischen Befund-Abschnitten und
        zeigt Handlungsempfehlungen kompakt an."""
        insert_requests(db_path, [
            {
                "id": 1,
                "timestamp": "2020-01-01T10:00:00Z",  # historisch
                "model": "m1",
                "req_path": "/v1/chat/completions",
                "resp_status_code": 500,
                "tokens": {},
                "duration_ms": 10,
                "has_capture": False,
                "metadata": {},
            },
            {
                "id": 2,
                "timestamp": datetime.now(timezone.utc)
                .strftime("%Y-%m-%dT%H:%M:%SZ"),  # aktuell
                "model": "m1",
                "req_path": "/v1/chat/completions",
                "resp_status_code": 500,
                "tokens": {},
                "duration_ms": 10,
                "has_capture": False,
                "metadata": {},
            },
        ])
        mock_collector = self._mock_collector(
            [{"id": "m1", "status": {"value": "loaded"}}])
        with patch("src.collectors.llamaswap_collector.LlamaSwapCollector",
                   return_value=mock_collector):
            result = runner.invoke(main, ["--db", db_path, "doctor",
                                          "--hours", "2400000"])
        assert result.exit_code == 1
        assert "Aktuelle Probleme" in result.output
        assert "Historische Befunde" in result.output
        # Empfehlung sichtbar
        assert "Empfehlung" in result.output
        # kompakt: keine Detailzeilen mit Einzel-Details im Default
        assert "example_request_ids" not in result.output

    def test_verbose_shows_finding_details(self, runner, db_path):
        """--verbose haengt die vollstaendigen Befund-Details an."""
        insert_requests(db_path, [{
            "id": 77,
            "timestamp": datetime.now(timezone.utc)
            .strftime("%Y-%m-%dT%H:%M:%SZ"),
            "model": "m1",
            "req_path": "/v1/chat/completions",
            "resp_status_code": 500,
            "tokens": {},
            "duration_ms": 10,
            "has_capture": False,
            "metadata": {},
        }])
        mock_collector = self._mock_collector(
            [{"id": "m1", "status": {"value": "loaded"}}])
        with patch("src.collectors.llamaswap_collector.LlamaSwapCollector",
                   return_value=mock_collector):
            result = runner.invoke(main, ["--db", db_path, "doctor",
                                          "--verbose"])
        assert result.exit_code == 1
        assert "example_request_ids" in result.output
        assert "Status: current" in result.output


class TestReport:
    def test_text_report(self, runner, db_path):
        seed(db_path)
        result = runner.invoke(main, ["--db", db_path, "report"])
        assert result.exit_code == 0
        assert "Performance Report" in result.output

    def test_json_report(self, runner, db_path):
        seed(db_path)
        result = runner.invoke(main, ["--db", db_path, "report", "--json"])
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["requests_im_zeitfenster"] == 1
        assert data["input_tokens"] == 10

    def test_json_report_contains_diagnostics(self, runner, db_path):
        """Diagnosen sind im JSON-Report enthalten (HIGH zuerst sortiert)."""
        insert_requests(db_path, [{
            "id": 99,
            "timestamp": _now_z(),
            "model": "m1",
            "req_path": "/v1/chat/completions",
            "resp_status_code": 500,
            "tokens": {},
            "duration_ms": 10,
            "has_capture": False,
            "metadata": {},
        }])
        result = runner.invoke(main, ["--db", db_path, "report", "--json"])
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "diagnostik" in data
        assert data["diagnostik"]["zusammenfassung"]["high"] == 1
        befunde = data["diagnostik"]["befunde"]
        assert len(befunde) >= 1
        assert befunde[0]["type"] == "http_error"
        assert befunde[0]["details"]["example_request_ids"] == [99]
        # neue Zusammenfassungszahlen: aktuell/historisch
        assert "aktuell" in data["diagnostik"]["zusammenfassung"]
        assert "historisch" in data["diagnostik"]["zusammenfassung"]

    def test_text_report_mentions_diagnose(self, runner, db_path):
        seed(db_path)
        result = runner.invoke(main, ["--db", db_path, "report"])
        assert result.exit_code == 0
        assert "Diagnose:" in result.output


class TestExport:
    def test_json_to_stdout(self, runner, db_path):
        seed(db_path)
        result = runner.invoke(main, ["--db", db_path, "export",
                                      "--format", "json", "--entity", "models"])
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert isinstance(data, list)
        assert data[0]["model_name"] == "m1"

    def test_csv_to_file(self, runner, db_path, tmp_path):
        seed(db_path)
        out = tmp_path / "export.csv"
        result = runner.invoke(main, ["--db", db_path, "export",
                                      "--format", "csv", "--entity", "models",
                                      "--output", str(out)])
        assert result.exit_code == 0
        rows = list(csv.DictReader(out.open(encoding="utf-8")))
        assert len(rows) == 1
        assert rows[0]["model_name"] == "m1"

    def test_export_requests_with_hours(self, runner, db_path):
        from datetime import datetime, timedelta, timezone
        now = datetime.now(timezone.utc)
        insert_requests(db_path, [{
            "id": 7,
            "timestamp": (now - timedelta(minutes=5))
                         .strftime("%Y-%m-%dT%H:%M:%SZ"),
            "model": "m1",
            "req_path": "/v1/chat/completions",
            "resp_status_code": 200,
            "tokens": {},
            "duration_ms": 10,
            "has_capture": False,
            "metadata": {},
        }])
        result = runner.invoke(main, ["--db", db_path, "export",
                                      "--entity", "requests", "--hours", "1"])
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1
        assert data[0]["request_id"] == 7