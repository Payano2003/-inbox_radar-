import logging
from platforms.base_platform import BasePlatform
from core.http_engine import HttpEngine

logger = logging.getLogger(__name__)


class TikTokCheck(BasePlatform):
    """
    Verificador para TikTok.

    Estrategia: consultar el endpoint de registro/recuperación para detectar
    si el email ya está asociado a una cuenta.
    """

    def __init__(self):
        super().__init__(nombre="TikTok")

    async def check(self, email: str, http_engine: HttpEngine) -> dict:
        url = "https://www.tiktok.com/login/phone-or-email/email"
        try:
            resp = await http_engine.request(
                "GET", url,
                headers={"Accept": "application/json, text/plain, */*"},
            )
            if resp is None:
                return self.resultado(email, "Pendiente", "Sin respuesta del servidor")

            body = (resp.text or "").lower()

            # Señales heurísticas comunes en respuestas de TikTok
            if "this email is already registered" in body or \
               "correo electrónico ya registrado" in body or \
               "email already exists" in body:
                return self.resultado(email, "Confirmado",
                                      "Email registrado en TikTok")

            if "account not found" in body or \
               "no se encontró la cuenta" in body or \
               "invalid email" in body:
                return self.resultado(email, "Disponible",
                                      "Email no registrado en TikTok")

            return self.resultado(email, "Pendiente",
                                  f"Respuesta HTTP {resp.status_code} sin señales claras")

        except Exception as e:
            logger.exception("Error verificando TikTok para %s", email)
            return self.resultado(email, "Pendiente", f"Error: {str(e)}")