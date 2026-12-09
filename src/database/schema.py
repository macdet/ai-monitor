#!/usr/bin/env python3
"""
Datenbankschema für AI Observatory

Deduplizierung:
- requests: request_id ist UNIQUE; INSERT OR REPLACE ersetzt vorhandene
  Einträge bei erneutem Polling desselben Requests.
- models: model_id ist UNIQUE; INSERT OR REPLACE aktualisiert den Status.
"""

import logging
import os
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


def _utc_now_iso() -> str:
    """Aktueller Zeitstempel in UTC (ISO 8601)."""
    return datetime.now(timezone.utc).isoformat()


def _connect(db_path: str) -> sqlite3.Connection:
    """Verbindung öffnen; Zielverzeichnis bei Bedarf anlegen."""
    directory = os.path.dirname(os.path.abspath(db_path))
    os.makedirs(directory, exist_ok=True)
    return sqlite3.connect(db_path)

def init_database(db_path: str) -> None:
    """Initialisieren der Datenbank und Erstellen der Tabellen/Indizes."""
    try:
        conn = _connect(db_path)
        cursor = conn.cursor()
        
        # Tabelle für Requests
        # request_id ist UNIQUE: erneutes Polling desselben Requests ersetzt
        # den Eintrag per INSERT OR REPLACE (Deduplizierung).
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS requests (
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
        
        # Tabelle für Modelle
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS models (
                id INTEGER PRIMARY KEY,
                model_id TEXT UNIQUE,
                model_name TEXT,
                created INTEGER,
                owned_by TEXT,
                status_value TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Tabelle für System-Metriken
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS system_metrics (
                id INTEGER PRIMARY KEY,
                timestamp TEXT,
                cpu_util_percent REAL,
                memory_total_bytes INTEGER,
                memory_used_bytes INTEGER,
                memory_free_bytes INTEGER,
                gpu_temperature_celsius REAL,
                gpu_vram_temperature_celsius REAL,
                gpu_util_percent REAL,
                gpu_memory_util_percent REAL,
                gpu_memory_used_bytes INTEGER,
                gpu_memory_total_bytes INTEGER,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Indizes für schnellere Abfragen
        # (request_id braucht keinen eigenen Index: UNIQUE erzeugt ihn selbst)
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_requests_timestamp ON requests(timestamp)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_requests_model ON requests(model)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_models_model_name ON models(model_name)')
        
        conn.commit()
        conn.close()
        logger.info("Datenbank initialisiert")
        
    except Exception as e:
        logger.error(f"Fehler bei Initialisierung der Datenbank: {e}")
        raise

def insert_requests(db_path: str, requests_data: List[Dict]) -> int:
    """Requests einfügen/aktualisieren (Dedup über UNIQUE request_id).

    Gibt die Anzahl übergebener Datensätze zurück.
    """
    try:
        conn = _connect(db_path)
        cursor = conn.cursor()
        
        for request_data in requests_data:
            # Entferne eventuelle None-Werte, um Probleme mit UNIQUE-Constraints zu vermeiden
            cursor.execute('''
                INSERT OR REPLACE INTO requests 
                (request_id, timestamp, model, req_path, resp_status_code,
                 input_tokens, output_tokens, cache_tokens, prompt_per_second, 
                 tokens_per_second, duration_ms, has_capture, fifo_priority)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                request_data.get('id'),
                request_data.get('timestamp'),
                request_data.get('model'),
                request_data.get('req_path'),
                request_data.get('resp_status_code'),
                request_data.get('tokens', {}).get('input_tokens'),
                request_data.get('tokens', {}).get('output_tokens'),
                request_data.get('tokens', {}).get('cache_tokens'),
                request_data.get('tokens', {}).get('prompt_per_second'),
                request_data.get('tokens', {}).get('tokens_per_second'),
                request_data.get('duration_ms'),
                request_data.get('has_capture'),
                request_data.get('metadata', {}).get('fifo_priority')
            ))
        
        conn.commit()
        conn.close()
        logger.info(f"{len(requests_data)} Requests in Datenbank gespeichert")
        return len(requests_data)
        
    except Exception as e:
        logger.error(f"Fehler beim Einfügen von Requests: {e}")
        raise

def insert_models(db_path: str, models_data: List[Dict]) -> int:
    """Modelle einfügen/aktualisieren (Dedup über UNIQUE model_id).

    Gibt die Anzahl übergebener Datensätze zurück.
    """
    try:
        conn = _connect(db_path)
        cursor = conn.cursor()
        
        for model_data in models_data:
            cursor.execute('''
                INSERT OR REPLACE INTO models 
                (model_id, model_name, created, owned_by, status_value)
                VALUES (?, ?, ?, ?, ?)
            ''', (
                model_data.get('id'),
                model_data.get('id'),  # Modellname ist gleich der ID
                model_data.get('created'),
                model_data.get('owned_by'),
                model_data.get('status', {}).get('value')
            ))
        
        conn.commit()
        conn.close()
        logger.info(f"{len(models_data)} Modelle in Datenbank gespeichert")
        return len(models_data)
        
    except Exception as e:
        logger.error(f"Fehler beim Einfügen von Modellen: {e}")
        raise

def insert_system_metrics(db_path: str, metrics_data: Dict) -> None:
    """System-Metriken (Prometheus-Textformat als Dict) speichern."""
    try:
        conn = _connect(db_path)
        cursor = conn.cursor()
        
        # Extrahiere relevante Werte aus Prometheus-Format
        cpu_util_percent = None
        memory_total_bytes = None
        memory_used_bytes = None
        memory_free_bytes = None
        gpu_temperature_celsius = None
        gpu_vram_temperature_celsius = None
        gpu_util_percent = None
        gpu_memory_util_percent = None
        gpu_memory_used_bytes = None
        gpu_memory_total_bytes = None
        
        for key, value in metrics_data.items():
            if 'llamaswap_cpu_util_percent' in key:
                cpu_util_percent = float(value)
            elif 'llamaswap_memory_total_bytes' in key:
                memory_total_bytes = int(value)
            elif 'llamaswap_memory_used_bytes' in key:
                memory_used_bytes = int(value)
            elif 'llamaswap_memory_free_bytes' in key:
                memory_free_bytes = int(value)
            elif 'llamaswap_gpu_temperature_celsius' in key:
                gpu_temperature_celsius = float(value)
            elif 'llamaswap_gpu_vram_temperature_celsius' in key:
                gpu_vram_temperature_celsius = float(value)
            elif 'llamaswap_gpu_util_percent' in key:
                gpu_util_percent = float(value)
            elif 'llamaswap_gpu_memory_util_percent' in key:
                gpu_memory_util_percent = float(value)
            elif 'llamaswap_gpu_memory_used_bytes' in key:
                gpu_memory_used_bytes = int(value)
            elif 'llamaswap_gpu_memory_total_bytes' in key:
                gpu_memory_total_bytes = int(value)
        
        cursor.execute('''
            INSERT INTO system_metrics 
            (timestamp, cpu_util_percent, memory_total_bytes, memory_used_bytes,
             memory_free_bytes, gpu_temperature_celsius, gpu_vram_temperature_celsius,
             gpu_util_percent, gpu_memory_util_percent, gpu_memory_used_bytes,
             gpu_memory_total_bytes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            _utc_now_iso(),
            cpu_util_percent,
            memory_total_bytes,
            memory_used_bytes,
            memory_free_bytes,
            gpu_temperature_celsius,
            gpu_vram_temperature_celsius,
            gpu_util_percent,
            gpu_memory_util_percent,
            gpu_memory_used_bytes,
            gpu_memory_total_bytes
        ))
        
        conn.commit()
        conn.close()
        logger.info("System-Metriken in Datenbank gespeichert")
        
    except Exception as e:
        logger.error(f"Fehler beim Einfügen von System-Metriken: {e}")
        raise

def get_latest_requests(db_path: str, limit: int = 10) -> List[Dict]:
    """Abrufen der neuesten Requests"""
    try:
        conn = _connect(db_path)
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT * FROM requests 
            ORDER BY timestamp DESC 
            LIMIT ?
        ''', (limit,))
        
        columns = [description[0] for description in cursor.description]
        results = cursor.fetchall()
        
        conn.close()
        
        # Konvertiere zu Liste von Dictionaries
        return [dict(zip(columns, row)) for row in results]
        
    except Exception as e:
        logger.error(f"Fehler beim Abrufen der neuesten Requests: {e}")
        return []

def get_model_status(db_path: str) -> List[Dict]:
    """Abrufen des Modellstatus"""
    try:
        conn = _connect(db_path)
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT model_name, status_value, created_at FROM models 
            ORDER BY created_at DESC
        ''')
        
        columns = [description[0] for description in cursor.description]
        results = cursor.fetchall()
        
        conn.close()
        
        # Konvertiere zu Liste von Dictionaries
        return [dict(zip(columns, row)) for row in results]
        
    except Exception as e:
        logger.error(f"Fehler beim Abrufen des Modellstatus: {e}")
        return []


def get_requests_since(db_path: str, since_iso: str, limit: Optional[int] = None) -> List[Dict]:
    """Requests seit einem ISO-Zeitstempel (z. B. für Diagnose-Zeitfenster)."""
    try:
        conn = _connect(db_path)
        cursor = conn.cursor()
        query = 'SELECT * FROM requests WHERE timestamp >= ? ORDER BY timestamp DESC'
        params: List[Any] = [since_iso]
        if limit is not None:
            query += ' LIMIT ?'
            params.append(limit)
        cursor.execute(query, params)
        columns = [description[0] for description in cursor.description]
        results = cursor.fetchall()
        conn.close()
        return [dict(zip(columns, row)) for row in results]
    except Exception as e:
        logger.error(f"Fehler beim Abrufen der Requests seit {since_iso}: {e}")
        return []


def get_latest_system_metrics(db_path: str, limit: int = 1) -> List[Dict]:
    """Neueste System-Metriken (Standard: letzte Messung)."""
    try:
        conn = _connect(db_path)
        cursor = conn.cursor()
        cursor.execute(
            'SELECT * FROM system_metrics ORDER BY timestamp DESC LIMIT ?',
            (limit,),
        )
        columns = [description[0] for description in cursor.description]
        results = cursor.fetchall()
        conn.close()
        return [dict(zip(columns, row)) for row in results]
    except Exception as e:
        logger.error(f"Fehler beim Abrufen der System-Metriken: {e}")
        return []


def get_db_stats(db_path: str) -> Dict[str, Any]:
    """Zusammenfassung des Datenbank-Inhalts für Report/Doctor/Export."""
    stats: Dict[str, Any] = {
        "requests": 0,
        "models": 0,
        "system_metrics": 0,
        "latest_request_timestamp": None,
        "latest_metrics_timestamp": None,
    }
    try:
        conn = _connect(db_path)
        cursor = conn.cursor()
        for table, key in (("requests", "requests"), ("models", "models"),
                           ("system_metrics", "system_metrics")):
            cursor.execute(f'SELECT COUNT(*) FROM {table}')
            stats[key] = cursor.fetchone()[0]
        cursor.execute('SELECT MAX(timestamp) FROM requests')
        stats["latest_request_timestamp"] = cursor.fetchone()[0]
        cursor.execute('SELECT MAX(timestamp) FROM system_metrics')
        stats["latest_metrics_timestamp"] = cursor.fetchone()[0]
        conn.close()
    except Exception as e:
        logger.error(f"Fehler beim Ermitteln der Datenbank-Statistik: {e}")
    return stats


def prune_requests(db_path: str, max_requests: int) -> int:
    """Entfernt älteste Requests, wenn max_requests überschritten ist.

    Gibt die Anzahl gelöschter Zeilen zurück.
    """
    try:
        conn = _connect(db_path)
        cursor = conn.cursor()
        cursor.execute('SELECT COUNT(*) FROM requests')
        count = cursor.fetchone()[0]
        deleted = 0
        if count > max_requests:
            cursor.execute(
                'DELETE FROM requests WHERE id NOT IN '
                '(SELECT id FROM requests ORDER BY timestamp DESC LIMIT ?)',
                (max_requests,),
            )
            deleted = cursor.rowcount
        conn.commit()
        conn.close()
        if deleted:
            logger.info("%d alte Requests bereinigt (Limit %d)", deleted, max_requests)
        return deleted
    except Exception as e:
        logger.error(f"Fehler bei der Request-Bereinigung: {e}")
        return 0


def export_requests(db_path: str, since_iso: Optional[str] = None,
                    limit: Optional[int] = None) -> List[Dict]:
    """Requests für Export abrufen (optional seit Zeitstempel, optional begrenzt)."""
    if since_iso:
        return get_requests_since(db_path, since_iso, limit)
    return get_latest_requests(db_path, limit if limit is not None else 1000)