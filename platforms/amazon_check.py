"""
Verificador para Amazon (DESACTIVADO en core/analizador.py).

Consulta la página de inicio de sesión y busca frases en el HTML. No funciona
de forma fiable: Amazon genera esa página con JavaScript y protege el flujo
con antibots, así que el HTML no dice si la cuenta existe. Se conserva con
depuración para poder inspeccionar qué responde el servidor y confirmar por
qué no sirve. No está pensado para saltarse esas protecciones.

Depuración: pon la variable de entorno INBOX_RADAR_DEBUG=1 (o pasa debug=True
al crearlo). Registra la petición y la respuesta en el log y guarda el cuerpo
de cada respuesta en la carpeta debug/ junto al programa, para revisarlo.
"""
import hashlib
import logging
import os
from datetime import datetime

from config.settings import BASE_DIR
from platforms.base_platform import BasePlatform
from core.http_engine import HttpEngine

logger = logging.getLogger(__name__)

DEBUG_DIR = BASE_DIR / "debug"

# Frases que, de aparecer en el HTML, se interpretan como señal de cada estado.
MARCAS_NO_REGISTRADO = (
    "no matches found",
    "no se encontró ninguna cuenta",
    "there is no account",
)
MARCAS_REGISTRADO = (
    "password assistance",
    "ayuda con la contraseña",
    "account exists",
)


class AmazonCheck(BasePlatform):
    def __init__(self, debug: bool = None):
        super().__init__(nombre="Amazon")
        self.debug = os.environ.get("INBOX_RADAR_DEBUG") == "1" if debug is None else debug

    def _volcar_html(self, email: str, resp) -> str:
        """Guarda el cuerpo de la respuesta en debug/ y devuelve la ruta (o '')."""
        try:
            DEBUG_DIR.mkdir(parents=True, exist_ok=True)
            # No usar el correo en el nombre del archivo: es un dato personal
            sello = datetime.now().strftime("%Y%m%d_%H%M%S")
            ident = hashlib.sha1(email.encode("utf-8")).hexdigest()[:8]
            ruta = DEBUG_DIR / f"amazon_{sello}_{ident}.html"
            ruta.write_text(resp.text or "", encoding="utf-8")
            return str(ruta)
        except OSError as e:
            logger.warning("[Amazon][debug] no se pudo guardar el HTML: %s", e)
            return ""

    def _registrar(self, email: str, resp, html: str):
        """Traza de depuración: estado, tamaño, redirecciones y marcas encontradas."""
        url_final = getattr(resp, "url", "¿?")
        tipo = ""
        try:
            tipo = resp.headers.get("Content-Type", "")
        except Exception:
            pass
        logger.info("[Amazon][debug] %s -> HTTP %s, %d bytes, Content-Type=%s, url_final=%s",
                    email, resp.status_code, len(html), tipo, url_final)
        encontradas_no = [m for m in MARCAS_NO_REGISTRADO if m in html]
        encontradas_si = [m for m in MARCAS_REGISTRADO if m in html]
        logger.info("[Amazon][debug] marcas 'no registrado': %s | marcas 'registrado': %s",
                    encontradas_no or "ninguna", encontradas_si or "ninguna")
        # Señales de que la página es un muro antibots / contenido dinámico
        for senal in ("captcha", "robot", "automated access", "enable javascript",
                      "habilita javascript", "api-services-support@amazon"):
            if senal in html:
                logger.info("[Amazon][debug] posible bloqueo/JS: aparece '%s'", senal)
        ruta = self._volcar_html(email, resp)
        if ruta:
            logger.info("[Amazon][debug] HTML guardado en %s", ruta)

    async def check(self, email: str, http_engine: HttpEngine) -> dict:
        url = "https://www.amazon.es/ap/signin"
        try:
            resp = await http_engine.request(
                "GET", url,
                params={"openid.identity": email},
                headers={"Accept": "text/html,application/xhtml+xml"},
            )
            if resp is None:
                if self.debug:
                    logger.info("[Amazon][debug] %s -> sin respuesta del servidor", email)
                return self.resultado(email, "Pendiente", "Sin respuesta del servidor")

            html = (resp.text or "").lower()
            if self.debug:
                self._registrar(email, resp, html)

            if any(m in html for m in MARCAS_NO_REGISTRADO):
                return self.resultado(email, "Disponible",
                                      "Email no asociado a una cuenta de Amazon")

            if any(m in html for m in MARCAS_REGISTRADO):
                return self.resultado(email, "Confirmado",
                                      "Posible cuenta de Amazon asociada")

            return self.resultado(email, "Pendiente",
                                  f"Respuesta HTTP {resp.status_code} sin señales claras")

        except Exception as e:
            logger.exception("Error verificando Amazon para %s", email)
            return self.resultado(email, "Pendiente", f"Error: {str(e)}")
