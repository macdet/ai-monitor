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

# HTTP-Timeout pro Anfrage in Sekunden
LLAMASWAP_TIMEOUT = float(os.getenv("LLAMASWAP_TIMEOUT", "10"))

# Retries bei Verbindungs-/Timeout-Fehlern (0 = keine Retries)
COLLECTOR_MAX_RETRIES = int(os.getenv("COLLECTOR_MAX_RETRIES", "3"))

# Backoff-Basis in Sekunden (exponentiell: 1s, 2s, 4s, ...)
RETRY_BACKOFF_SECONDS = float(os.getenv("RETRY_BACKOFF_SECONDS", "1.0"))