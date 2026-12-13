import sys
from pathlib import Path

# ¿Se está ejecutando como .exe compilado con PyInstaller?
IS_FROZEN = getattr(sys, "frozen", False)

if IS_FROZEN:
    # Datos del usuario (entrada, salida, BD, logs) junto al .exe.
    # No usar __file__: en modo --onefile apunta a una carpeta temporal
    # que se borra al cerrar el programa.
    BASE_DIR = Path(sys.executable).resolve().parent
    # Recursos empaquetados dentro del .exe (version.json)
    RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", BASE_DIR))
else:
    BASE_DIR = Path(__file__).resolve().parent.parent
    RESOURCE_DIR = BASE_DIR

# Rutas de archivos y directorios
INPUT_FILE = BASE_DIR / "input" / "correos.txt"
DB_PATH = BASE_DIR / "historial.db"
OUTPUT_DIR = BASE_DIR / "output"
REPORT_CSV = OUTPUT_DIR / "reporte_general.csv"
VIP_CSV = OUTPUT_DIR / "filtrados_vip.csv"
PROXIES_FILE = BASE_DIR / "config" / "proxies.txt"
LOG_FILE = BASE_DIR / "inbox_radar.log"
VERSION_FILE_PATH = RESOURCE_DIR / "version.json"

# Concurrencia
SEMAPHORE_LIMIT = 10          # correos procesados a la vez
MAX_CONCURRENT_REQUESTS = 10  # peticiones HTTP en vuelo a la vez (todas las plataformas)

# Pausa mínima aleatoria entre dos peticiones al MISMO dominio, en segundos
MIN_DELAY = 1.0
MAX_DELAY = 3.0

# Timeouts de peticiones HTTP
REQUEST_TIMEOUT = 30
CONNECT_TIMEOUT = 10

# Exponential Backoff
BACKOFF_BASE = 1.0
BACKOFF_MAX = 60.0
MAX_RETRIES = 3  # solo para 429 y errores de red; un 403 no se reintenta

# Plataformas consideradas VIP para filtrados_vip.csv (por nombre de plataforma).
# Es la única fuente: las clases de platforms/ no deciden si son VIP.
VIP_PLATFORMS = ["Amazon", "Temu", "Shein", "Alibaba", "TikTok", "Facebook"]

# Descartar correos cuyo dominio no existe o no tiene registros MX.
# Si el DNS no responde (sin internet, timeout) el correo se conserva.
VALIDATE_MX = True

# Have I Been Pwned (https://haveibeenpwned.com/API/Key)
# La API key se lee de la variable de entorno HIBP_API_KEY o, si no existe,
# de este archivo (junto al programa; nunca se sube a git).
HIBP_API_KEY_FILE = BASE_DIR / "config" / "hibp_api_key.txt"
HIBP_RPM = 10              # consultas por minuto que permite tu plan de HIBP
HIBP_REVALIDAR_DIAS = 30   # volver a consultar un correo pasado este tiempo (salen filtraciones nuevas)

# User-Agent impersonation para curl_cffi
IMPERSONATE = "chrome120"