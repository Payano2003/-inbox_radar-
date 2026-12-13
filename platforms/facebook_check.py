import logging
from platforms.base_platform import BasePlatform
from core.http_engine import HttpEngine

logger = logging.getLogger(__name__)


class FacebookCheck(BasePlatform):
    """
    Verificador para Facebook.

    Estrategia: consultar la página de recuperación de cuenta o el endpoint
    de registro para inferir si el email está asociado a una cuenta existente.
    Facebook suele responder de forma diferente si el email ya existe.
    """

    def __init__(self):
        super().__init__(nombre="Facebook")

    async def check(self, email: str, http_engine: HttpEngine) -> dict:
        url = "https://www.facebook.com/login/identify?ctx=recover"
        try:
            resp = await http_engine.request(
                "GET", url,
                params={"email": email},
                headers={"Accept": "text/html,application/xhtml+xml"},
            )
            if resp is None:
                return self.resultado(email, "Pendiente", "Sin respuesta del servidor")

            html = resp.text or ""

            # Señales heurísticas de que el email no está registrado
            if "no se encontró ninguna cuenta" in html.lower() or \
               "no account found" in html.lower() or \
               "couldn't find an account" in html.lower():
                return self.resultado(email, "Disponible",
                                      "Email no asociado a una cuenta de Facebook")

            # Señales de que sí podría existir
            if "buscando resultados" in html.lower() or \
               "searching for results" in html.lower() or \
               email.lower() in html.lower():
                return self.resultado(email, "Confirmado",
                                      "Posible cuenta de Facebook asociada")

            return self.resultado(email, "Pendiente",
                                  f"Respuesta HTTP {resp.status_code} sin señales claras")

        except Exception as e:
            logger.exception("Error verificando Facebook para %s", email)
            return self.resultado(email, "Pendiente", f"Error: {str(e)}")