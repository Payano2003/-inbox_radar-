"""
Preferencias que el usuario cambia desde la ventana de Ajustes.

Se guardan en config/preferencias.json junto al programa. Los valores por
defecto salen de config/settings.py. La API key de HIBP y los proxies se
guardan aparte, en sus propios archivos (ver config/settings.py).
"""
import json
import logging
from dataclasses import asdict, dataclass, field, fields
from typing import List

from config.settings import (
    BASE_DIR, HIBP_API_KEY_FILE, HIBP_RPM, PROXIES_FILE, VALIDATE_MX,
)

logger = logging.getLogger(__name__)

PREFERENCIAS_FILE = BASE_DIR / "config" / "preferencias.json"


@dataclass
class Preferencias:
    validar_mx: bool = VALIDATE_MX
    hibp_rpm: int = HIBP_RPM
    tema: str = "dark"                      # dark | light | system
    plataformas_desactivadas: List[str] = field(default_factory=list)

    @classmethod
    def cargar(cls) -> "Preferencias":
        try:
            datos = json.loads(PREFERENCIAS_FILE.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return cls()
        except (OSError, ValueError) as e:
            logger.warning("No se pudieron leer las preferencias (%s); se usan las de serie.", e)
            return cls()
        validos = {f.name for f in fields(cls)}
        prefs = cls(**{k: v for k, v in datos.items() if k in validos})
        prefs.hibp_rpm = max(1, int(prefs.hibp_rpm))
        if prefs.tema not in ("dark", "light", "system"):
            prefs.tema = "dark"
        return prefs

    def guardar(self):
        PREFERENCIAS_FILE.parent.mkdir(parents=True, exist_ok=True)
        PREFERENCIAS_FILE.write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8"
        )


# ---------------------------------------------------------------- API key de HIBP
PLANTILLA_HIBP = (
    "# Pega aqui tu API key de Have I Been Pwned (https://haveibeenpwned.com/API/Key)\n"
    "# en una linea sin #. Este archivo no se sube a git.\n"
)


def guardar_api_key_hibp(clave: str):
    """Guarda la API key (vacía = borrarla) conservando la cabecera explicativa."""
    HIBP_API_KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    clave = clave.strip()
    HIBP_API_KEY_FILE.write_text(PLANTILLA_HIBP + (clave + "\n" if clave else ""), encoding="utf-8")


# ---------------------------------------------------------------- proxies
PLANTILLA_PROXIES = (
    "# Formato: ip:puerto:usuario:contrasena  o  ip:puerto\n"
    "# 123.45.67.89:8080:usuario:contrasena\n"
    "# 98.76.54.32:3128\n"
)


def leer_proxies() -> str:
    """Líneas de proxies del archivo, sin los comentarios."""
    try:
        lineas = PROXIES_FILE.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return ""
    return "\n".join(l for l in lineas if l.strip() and not l.lstrip().startswith("#"))


def guardar_proxies(texto: str):
    PROXIES_FILE.parent.mkdir(parents=True, exist_ok=True)
    lineas = [l.strip() for l in texto.splitlines() if l.strip()]
    PROXIES_FILE.write_text(PLANTILLA_PROXIES + "".join(l + "\n" for l in lineas), encoding="utf-8")
