#!/usr/bin/env python3
"""
Haupt-Collector für AI Observatory

Kombiniert LlamaSwapCollector (HTTP) mit der SQLite-Persistenz.
Deduplizierung erfolgt in der Datenbank-Schicht (UNIQUE-Constraints).
"""

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List

from src.collectors.llamaswap_collector import LlamaSwapCollector
from src.config import DATABASE_PATH, MAX_REQUESTS, SYSTEM_METRICS_RETENTION_DAYS
from src.database.schema import (
    get_latest_requests,
    get_model_status,
    init_database,
    insert_models,
    insert_requests,
    insert_system_metrics,
    prune_requests,
    prune_system_metrics,
)

logger = logging.getLogger(__name__)


class AIObservatoryCollector:
    """Haupt-Collector für AI Observatory."""

    def __init__(self, db_path: str = DATABASE_PATH,
                 llamaswap_collector: LlamaSwapCollector | None = None):
        self.db_path = db_path
        self.llamaswap_collector = llamaswap_collector or LlamaSwapCollector()
        # Initialisiere Datenbank
        init_database(db_path)

    def collect_and_store(self) -> Dict[str, int]:
        """Sammeln und Speichern aller Daten.

        Returns:
            Dict mit Anzahl der gespeicherten Einträge.
        """
        logger.info("Starte Datenerfassung...")

        collected_data: Dict[str, Any] = self.llamaswap_collector.collect_all()
        stats: Dict[str, int] = {}

        # Speichere Requests
        activity: List[Dict] = collected_data.get("activity") or []
        if activity:
            insert_requests(self.db_path, activity)
            stats["requests"] = len(activity)
            logger.info("Speichere %d Requests", len(activity))

        # Speichere Modelle
        models: List[Dict] = collected_data.get("models") or []
        if models:
            insert_models(self.db_path, models)
            stats["models"] = len(models)
            logger.info("Speichere %d Modelle", len(models))

        # Speichere System-Metriken
        system_metrics: Dict = collected_data.get("system_metrics") or {}
        if system_metrics:
            insert_system_metrics(self.db_path, system_metrics)
            stats["system_metrics"] = 1
            logger.info("Speichere System-Metriken")

        # Alt-Daten bereinigen (MAX_REQUESTS bzw. Retention-Fenster),
        # damit die Tabellen nicht unbegrenzt wachsen
        stats["pruned"] = prune_requests(self.db_path, MAX_REQUESTS)
        stats["metrics_pruned"] = prune_system_metrics(
            self.db_path, SYSTEM_METRICS_RETENTION_DAYS)

        logger.info("Daten gesammelt und gespeichert: %s", stats)
        return stats

    def get_latest_data(self, limit: int = 10) -> Dict[str, Any]:
        """Abrufen der neuesten gespeicherten Daten."""
        return {
            "requests": get_latest_requests(self.db_path, limit),
            "models": get_model_status(self.db_path),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }


# Beispielhafte Nutzung
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    collector = AIObservatoryCollector()
    stats = collector.collect_and_store()
    print(f"Gespeicherte Einträge: {stats}")

    latest_data = collector.get_latest_data()
    print(f"Neueste Daten: {latest_data}")