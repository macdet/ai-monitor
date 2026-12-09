#!/usr/bin/env python3
"""Tests für die SQLite-Persistenz: Schema, Deduplizierung, Abfragen, Pruning."""

from datetime import datetime, timedelta, timezone

import pytest

from src.database.schema import (
    export_requests,
    get_db_stats,
    get_latest_requests,
    get_latest_system_metrics,
    get_model_status,
    get_requests_since,
    init_database,
    insert_models,
    insert_requests,
    insert_system_metrics,
    prune_requests,
    prune_system_metrics,
)


@pytest.fixture
def db_path(tmp_path):
    path = str(tmp_path / "test.db")
    init_database(path)
    return path


def make_request(request_id=1, timestamp="2026-12-09T10:00:00Z", model="m1",
                 status=200, duration_ms=100, input_tokens=10,
                 output_tokens=20, cache_tokens=5):
    return {
        "id": request_id,
        "timestamp": timestamp,
        "model": model,
        "req_path": "/v1/chat/completions",
        "resp_status_code": status,
        "tokens": {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cache_tokens": cache_tokens,
            "prompt_per_second": 100.0,
            "tokens_per_second": 50.0,
        },
        "duration_ms": duration_ms,
        "has_capture": True,
        "metadata": {"fifo_priority": "0"},
    }


def make_model(model_id="m1", status="loaded"):
    return {
        "id": model_id,
        "created": 1796838520,
        "owned_by": "llama-swap",
        "status": {"value": status},
    }


class TestInitDatabase:
    def test_creates_tables_and_indexes(self, db_path):
        import sqlite3
        conn = sqlite3.connect(db_path)
        names = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"requests", "models", "system_metrics"} <= names
        conn.close()

    def test_idempotent(self, db_path):
        init_database(db_path)  # zweiter Aufruf darf nicht scheitern
        init_database(db_path)

    def test_creates_parent_directory(self, tmp_path):
        nested = str(tmp_path / "sub" / "dir" / "test.db")
        init_database(nested)
        assert get_db_stats(nested)["requests"] == 0


class TestInsertRequests:
    def test_insert_and_read_back(self, db_path):
        insert_requests(db_path, [make_request()])
        rows = get_latest_requests(db_path)
        assert len(rows) == 1
        assert rows[0]["request_id"] == 1
        assert rows[0]["model"] == "m1"
        assert rows[0]["input_tokens"] == 10
        assert rows[0]["output_tokens"] == 20
        assert rows[0]["cache_tokens"] == 5

    def test_same_request_polled_again_is_ignored(self, db_path):
        """Gleicher Request (request_id UND timestamp) erneut eingefügt wird
        verworfen (INSERT OR IGNORE); der erste Datensatz bleibt stehen."""
        insert_requests(db_path, [make_request(status=200)])
        insert_requests(db_path, [make_request(status=500)])
        rows = get_latest_requests(db_path)
        assert len(rows) == 1
        assert rows[0]["resp_status_code"] == 200

    def test_reused_request_id_after_restart_kept_separately(self, db_path):
        """Regression P1-1: llama-swap vergibt Request-IDs ab dem Serverstart
        aufsteigend. Nach einem Neustart wird eine ID wiederverwendet; der
        neue Request (anderer Zeitstempel) darf die historische Zeile nicht
        überschreiben oder ersetzen."""
        insert_requests(db_path, [make_request(request_id=5,
                                               timestamp="2026-12-08T10:00:00Z",
                                               status=200)])
        # Nach Serverneustart: ID 5 erneut vergeben, anderer Request
        insert_requests(db_path, [make_request(request_id=5,
                                               timestamp="2026-12-09T10:00:00Z",
                                               status=500)])
        rows = get_latest_requests(db_path, limit=100)
        assert len(rows) == 2
        assert {r["resp_status_code"] for r in rows} == {200, 500}
        assert {r["timestamp"] for r in rows} == {"2026-12-08T10:00:00Z",
                                                  "2026-12-09T10:00:00Z"}

    def test_missing_request_id_not_deduplicated(self, db_path):
        """Fehlende request_id (None) wird nicht dedupliziert, da SQLite
        NULL-Werte im UNIQUE-Index als distinct behandelt."""
        insert_requests(db_path, [make_request(request_id=None),
                                  make_request(request_id=None)])
        assert get_db_stats(db_path)["requests"] == 2

    def test_deduplication_across_calls(self, db_path):
        """Mehrfaches Polling mit überlappenden Requests erzeugt keine Duplikate."""
        batch1 = [make_request(request_id=i) for i in (1, 2, 3)]
        batch2 = [make_request(request_id=i) for i in (3, 4, 5)]
        insert_requests(db_path, batch1)
        insert_requests(db_path, batch2)
        assert get_db_stats(db_path)["requests"] == 5

    def test_returns_count(self, db_path):
        assert insert_requests(db_path, [make_request(), make_request(2)]) == 2


class TestInsertModels:
    def test_insert_and_read_back(self, db_path):
        insert_models(db_path, [make_model("m1", "loaded")])
        rows = get_model_status(db_path)
        assert len(rows) == 1
        assert rows[0]["model_name"] == "m1"
        assert rows[0]["status_value"] == "loaded"

    def test_status_update_replaces(self, db_path):
        insert_models(db_path, [make_model("m1", "loaded")])
        insert_models(db_path, [make_model("m1", "unloaded")])
        rows = get_model_status(db_path)
        assert len(rows) == 1
        assert rows[0]["status_value"] == "unloaded"


class TestSystemMetrics:
    def test_insert_and_read_back(self, db_path):
        metrics = {
            "llamaswap_memory_total_bytes": 1000,
            "llamaswap_memory_used_bytes": 500,
            "llamaswap_gpu_temperature_celsius": 60.0,
        }
        insert_system_metrics(db_path, metrics)
        rows = get_latest_system_metrics(db_path, limit=1)
        assert len(rows) == 1
        assert rows[0]["memory_total_bytes"] == 1000
        assert rows[0]["memory_used_bytes"] == 500
        assert rows[0]["gpu_temperature_celsius"] == 60.0
        assert rows[0]["timestamp"]  # Zeitstempel gesetzt

    def test_empty_metrics_still_row(self, db_path):
        insert_system_metrics(db_path, {})
        rows = get_latest_system_metrics(db_path)
        assert len(rows) == 1
        assert rows[0]["memory_total_bytes"] is None


class TestQueries:
    def test_get_requests_since_filters(self, db_path):
        now = datetime.now(timezone.utc)
        old = (now - timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
        new = (now - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
        insert_requests(db_path, [
            make_request(request_id=1, timestamp=old),
            make_request(request_id=2, timestamp=new),
        ])
        cutoff = (now - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        rows = get_requests_since(db_path, cutoff)
        assert [r["request_id"] for r in rows] == [2]

    def test_export_requests(self, db_path):
        insert_requests(db_path, [make_request(i) for i in range(1, 6)])
        assert len(export_requests(db_path, limit=3)) == 3
        assert len(export_requests(db_path)) == 5


class TestPruneRequests:
    def test_prunes_oldest_beyond_limit(self, db_path):
        base = datetime(2026, 12, 9, 12, 0, 0, tzinfo=timezone.utc)
        rows = [make_request(request_id=i,
                             timestamp=(base + timedelta(minutes=i))
                             .strftime("%Y-%m-%dT%H:%M:%SZ"))
                for i in range(1, 11)]
        insert_requests(db_path, rows)
        deleted = prune_requests(db_path, max_requests=5)
        assert deleted == 5
        remaining = get_latest_requests(db_path, limit=100)
        assert len(remaining) == 5
        # die neueste (id=10) muss erhalten bleiben
        assert {r["request_id"] for r in remaining} == {6, 7, 8, 9, 10}

    def test_no_prune_below_limit(self, db_path):
        insert_requests(db_path, [make_request(1), make_request(2)])
        assert prune_requests(db_path, max_requests=10) == 0


class TestPruneSystemMetrics:
    """Regression P2: system_metrics wächst ohne Retention unbegrenzt."""

    @staticmethod
    def _insert_metric(db_path, days_ago):
        """Zeile mit UTC-Zeitstempel im Format von _utc_now_iso anlegen."""
        import sqlite3
        ts = (datetime.now(timezone.utc) - timedelta(days=days_ago)
              ).replace(microsecond=0).isoformat()  # ...+00:00-Format
        conn = sqlite3.connect(db_path)
        conn.execute("INSERT INTO system_metrics (timestamp) VALUES (?)", (ts,))
        conn.commit()
        conn.close()

    def test_removes_rows_older_than_retention(self, db_path):
        self._insert_metric(db_path, days_ago=45)  # älter als 30 Tage
        self._insert_metric(db_path, days_ago=10)  # innerhalb Retention
        deleted = prune_system_metrics(db_path, retention_days=30)
        assert deleted == 1
        assert get_db_stats(db_path)["system_metrics"] == 1

    def test_keeps_rows_within_retention(self, db_path):
        self._insert_metric(db_path, days_ago=5)
        assert prune_system_metrics(db_path, retention_days=30) == 0
        assert get_db_stats(db_path)["system_metrics"] == 1


class TestLegacySchemaMigration:
    """Regression P1-1: Altes Schema (UNIQUE auf request_id allein) muss
    verlustfrei auf den Composite-Dedup-Schlüssel migrieren."""

    @staticmethod
    def _create_legacy_db(path):
        """DB mit Alt-Schema (request_id INTEGER UNIQUE) und Daten anlegen."""
        import sqlite3
        conn = sqlite3.connect(path)
        conn.execute('''
            CREATE TABLE requests (
                id INTEGER PRIMARY KEY,
                request_id INTEGER UNIQUE,
                timestamp TEXT,
                model TEXT,
                req_path TEXT,
                resp_status_code INTEGER,
                input_tokens INTEGER,
                output_tokens INTEGER,
                cache_tokens INTEGER,
                prompt_per_second REAL,
                tokens_per_second REAL,
                duration_ms INTEGER,
                has_capture BOOLEAN,
                fifo_priority TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        conn.execute('''
            INSERT INTO requests
                (request_id, timestamp, model, req_path, resp_status_code,
                 input_tokens, output_tokens, cache_tokens, prompt_per_second,
                 tokens_per_second, duration_ms, has_capture, fifo_priority)
            VALUES
                (1, '2026-12-08T10:00:00Z', 'm1', '/v1/chat/completions',
                 200, 10, 20, 5, 100.0, 50.0, 100, 1, '0')
        ''')
        conn.commit()
        conn.close()

    def test_migration_preserves_data_and_allows_reused_ids(self, tmp_path):
        db_path = str(tmp_path / "legacy.db")
        self._create_legacy_db(db_path)

        init_database(db_path)  # Migration muss laufen

        # Historische Zeile ist unbeschädigt erhalten
        rows = get_latest_requests(db_path, limit=100)
        assert len(rows) == 1
        assert rows[0]["request_id"] == 1
        assert rows[0]["resp_status_code"] == 200
        assert rows[0]["timestamp"] == "2026-12-08T10:00:00Z"

        # Wiederverwendete request_id mit anderem Zeitstempel wird jetzt
        # als eigener Datensatz gespeichert (kein Überschreiben mehr)
        insert_requests(db_path, [make_request(request_id=1,
                                               timestamp="2026-12-09T10:00:00Z",
                                               status=500)])
        rows = get_latest_requests(db_path, limit=100)
        assert len(rows) == 2

    def test_migration_is_idempotent(self, tmp_path):
        db_path = str(tmp_path / "legacy2.db")
        self._create_legacy_db(db_path)
        init_database(db_path)
        init_database(db_path)  # zweiter Aufruf: kein Rebuild, keine Datenverluste
        assert get_db_stats(db_path)["requests"] == 1

    def test_fresh_db_stays_on_new_schema(self, db_path):
        """Frische DBs durchlaufen die Migration nicht und haben den
        Composite-Index ab dem ersten Aufruf."""
        import sqlite3
        conn = sqlite3.connect(db_path)
        indexes = {row[1] for row in conn.execute("PRAGMA index_list(requests)")}
        conn.close()
        assert "idx_requests_dedup" in indexes


class TestGetDbStats:
    def test_counts(self, db_path):
        insert_requests(db_path, [make_request(1), make_request(2)])
        insert_models(db_path, [make_model("m1")])
        insert_system_metrics(db_path, {"llamaswap_memory_total_bytes": 1})
        stats = get_db_stats(db_path)
        assert stats["requests"] == 2
        assert stats["models"] == 1
        assert stats["system_metrics"] == 1
        assert stats["latest_request_timestamp"] is not None