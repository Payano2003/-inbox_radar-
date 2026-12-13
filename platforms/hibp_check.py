"""
Have I Been Pwned: ¿aparece el correo en filtraciones de datos conocidas?

Usa la API oficial v3 (https://haveibeenpwned.com/API/v3), que requiere una
API key de pago (https://haveibeenpwned.com/API/Key).

Estados:
- Confirmado: el correo aparece en una o más filtraciones (el detalle las lista).
- Disponible: el correo no aparece en ninguna filtración.
- Pendiente:  error, límite de consultas o API key no válida.

Como se publican filtraciones nuevas, el resultado se vuelve a consultar
pasados HIBP_REVALIDAR_DIAS días.

Al mostrar estos datos públicamente, HIBP pide atribución
("datos de Have I Been Pwned").
"""
import logging
import os
from typing import Optional
from urllib.parse import quote

from config.settings import HIBP_API_KEY_FILE, HIBP_RPM, HIBP_REVALIDAR_DIAS
from platforms.base_platform import BasePlatform

logger = logging.getLogger(__name__)

API_URL = "https://haveibeenpwned.com/api/v3/breachedaccount/{email}"
USER_AGENT = "Inbox-Radar"
MAX_NOMBRES_EN_DETALLE = 15


def leer_api_key() -> Optional[str]:
    """API key desde HIBP_API_KEY o desde config/hibp_api_key.txt (primera línea útil)."""
    clave = os.environ.get("HIBP_API_KEY", "").strip()
    if clave:
        return clave
    try:
        with open(HIBP_API_KEY_FILE, "r", encoding="utf-8") as f:
            for linea in f:
                linea = linea.strip()
                if linea and not linea.startswith("#"):
                    return linea
    except FileNotFoundError:
        pass
    return None


class HibpCheck(BasePlatform):
    revalidar_dias = HIBP_REVALIDAR_DIAS

    def __init__(self, api_key: Optional[str] = None, rpm: Optional[int] = None):
        super().__init__(nombre="Have I Been Pwned")
        self.api_key = api_key if api_key is not None else leer_api_key()
        # Espaciado entre consultas según el plan contratado (+ un margen del 10 %)
        intervalo = 60.0 / max(rpm or HIBP_RPM, 1) * 1.1
        self.pausa = (intervalo, intervalo)

    def motivo_no_disponible(self) -> Optional[str]:
        if not self.api_key:
            return (f"sin API key (pégala en {HIBP_API_KEY_FILE} o en la variable "
                    "de entorno HIBP_API_KEY; se consigue en haveibeenpwned.com/API/Key)")
        return None

    async def check(self, email: str, http_engine) -> dict:
        url = API_URL.format(email=quote(email, safe=""))
        try:
            resp = await http_engine.request(
                "GET", url,
                params={"truncateResponse": "false"},
                headers={"hibp-api-key": self.api_key, "user-agent": USER_AGENT},
                pausa=self.pausa,
                usar_proxy=False,   # la API key no debe pasar por proxies de terceros
            )
        except Exception as e:
            logger.error("Error consultando HIBP para %s: %s", email, e)
            return self.resultado(email, "Pendiente", f"Error de conexión: {e}")

        if resp is None:
            return self.resultado(email, "Pendiente", "Sin respuesta de HIBP")

        if resp.status_code == 404:
            return self.resultado(email, "Disponible", "No aparece en filtraciones conocidas")

        if resp.status_code == 200:
            try:
                filtraciones = resp.json()
            except ValueError:
                return self.resultado(email, "Pendiente", "Respuesta de HIBP no válida")
            return self.resultado(email, "Confirmado", self._describir(filtraciones))

        mensajes = {
            400: "Correo con formato no aceptado por HIBP",
            401: "API key de HIBP no válida",
            403: "HIBP rechazó la petición (falta user-agent)",
            429: "Límite de consultas de HIBP superado; vuelve a ejecutar más tarde",
            503: "HIBP no está disponible ahora mismo",
        }
        return self.resultado(
            email, "Pendiente", mensajes.get(resp.status_code, f"HIBP respondió HTTP {resp.status_code}")
        )

    @staticmethod
    def _describir(filtraciones) -> str:
        """'3 filtraciones: Adobe (2013), LinkedIn (2012), ...'"""
        nombres = []
        for f in sorted(filtraciones, key=lambda x: x.get("BreachDate", ""), reverse=True):
            nombre = f.get("Title") or f.get("Name") or "?"
            anio = (f.get("BreachDate") or "")[:4]
            nombres.append(f"{nombre} ({anio})" if anio else nombre)
        resto = len(nombres) - MAX_NOMBRES_EN_DETALLE
        texto = ", ".join(nombres[:MAX_NOMBRES_EN_DETALLE]) + (f" y {resto} más" if resto > 0 else "")
        n = len(filtraciones)
        return f"{n} {'filtración' if n == 1 else 'filtraciones'}: {texto}"
