import os
from pathlib import Path

# Directorio base del proyecto
BASE_DIR = Path(__file__).resolve().parent.parent

# Rutas de archivos y directorios
INPUT_FILE = BASE_DIR / "input" / "correos.txt"
DB_PATH = BASE_DIR / "historial.db"
OUTPUT_DIR = BASE_DIR / "output"
REPORT_CSV = OUTPUT_DIR / "reporte_general.csv"
VIP_CSV = OUTPUT_DIR / "filtrados_vip.csv"
PROXIES_FILE = BASE_DIR / "config" / "proxies.txt"

# Concurrencia
MAX_CONCURRENT = 10
SEMAPHORE_LIMIT = 10

# Tiempos de espera aleatorios (jitter) en segundos
MIN_DELAY = 1.0
MAX_DELAY = 3.0

# Timeouts de peticiones HTTP
REQUEST_TIMEOUT = 30
CONNECT_TIMEOUT = 10

# Exponential Backoff
BACKOFF_BASE = 1.0
BACKOFF_MAX = 60.0
MAX_RETRIES = 5

# Plataformas consideradas VIP para el reporte exclusivo
VIP_PLATFORMS = ["Amazon", "Temu", "Shein", "Alibaba", "TikTok", "Facebook", "Gravatar"]

# User-Agent impersonation para curl_cffi
IMPERSONATE = "chrome120"