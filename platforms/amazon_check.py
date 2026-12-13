import logging
from platforms.base_platform import BasePlatform
from core.http_engine import HttpEngine

logger = logging.getLogger(__name__)


class AmazonCheck(BasePlatform):
    """
    Verificador para Amazon.

    Estrategia: consultar la página de inicio de sesión / recuperación de
    contraseña para detectar si el email está asociado a una cuenta.
    """

    def __init__(self):
        super().__init__(nombre="Amazon")

    async def check(self, email: str, http_engine: HttpEngine) -> dict:
        url = "https://www.amazon.es/ap/signin"
        try:
            resp = await http_engine.request(
                "GET", url,
                params={"openid.identity": email},
                headers={"Accept": "text/html,application/xhtml+xml"},
            )
            if resp is None:
                return self.resultado(email, "Pendiente", "Sin respuesta del servidor")

            html = (resp.text or "").lower()

            if "no matches found" in html or \
               "no se encontró ninguna cuenta" in html or \
               "there is no account" in html:
                return self.resultado(email, "Disponible",
                                      "Email no asociado a una cuenta de Amazon")

            if "password assistance" in html or \
               "ayuda con la contraseña" in html or \
               "account exists" in html:
                return self.resultado(email, "Confirmado",
                                      "Posible cuenta de Amazon asociada")

            return self.resultado(email, "Pendiente",
                                  f"Respuesta HTTP {resp.status_code} sin señales claras")

        except Exception as e:
            logger.exception("Error verificando Amazon para %s", email)
            return self.resultado(email, "Pendiente", f"Error: {str(e)}")