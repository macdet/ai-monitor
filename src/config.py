# Konfiguration für AI Observatory
import os

# llamaswap Server URL
LLAMASWAP_URL = os.getenv("LLAMASWAP_URL", "http://100.119.150.51:8081")

# Datenbankkonfiguration
DATABASE_PATH = os.getenv("DATABASE_PATH", "data/ai_observatory.db")

# Polling-Intervall in Sekunden
POLLING_INTERVAL = int(os.getenv("POLLING_INTERVAL", "30"))

# Maximal zu speichernde Requests
MAX_REQUESTS = int(os.getenv("MAX_REQUESTS", "10000"))

# Anzahl Requests pro Erhebungszyklus von /api/metrics/activity.
# API-Default ohne Parameter ist 25; limit=500 wurde live verifiziert,
# limit=1000 liefert serverseitig eine leere Liste (defensiv bleiben).
ACTIVITY_LIMIT = int(os.getenv("ACTIVITY_LIMIT", "500"))

# HTTP-Timeout pro Anfrage in Sekunden
LLAMASWAP_TIMEOUT = float(os.getenv("LLAMASWAP_TIMEOUT", "10"))

# Retries bei Verbindungs-/Timeout-Fehlern (0 = keine Retries)
COLLECTOR_MAX_RETRIES = int(os.getenv("COLLECTOR_MAX_RETRIES", "3"))

# Backoff-Basis in Sekunden (exponentiell: 1s, 2s, 4s, ...)
RETRY_BACKOFF_SECONDS = float(os.getenv("RETRY_BACKOFF_SECONDS", "1.0"))

# Retention für System-Metriken in Tagen; ältere Zeilen werden am Ende
# eines Erhebungszyklus entfernt (requests werden über MAX_REQUESTS
# begrenzt).
SYSTEM_METRICS_RETENTION_DAYS = int(os.getenv("SYSTEM_METRICS_RETENTION_DAYS", "30"))

# SQLite-Busy-Timeout in Millisekunden: puffert kurze Schreibkonflikte ab,
# z. B. wenn ein collect-Zyklus und ein CLI-Aufruf gleichzeitig schreiben.
DB_BUSY_TIMEOUT_MS = int(os.getenv("DB_BUSY_TIMEOUT_MS", "10000"))