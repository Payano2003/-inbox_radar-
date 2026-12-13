import logging
from platforms.base_platform import BasePlatform
from core.http_engine import HttpEngine

logger = logging.getLogger(__name__)


class AlibabaCheck(BasePlatform):
    """
    Verificador para Alibaba.

    Estrategia: consultar el endpoint de inicio de sesión / registro para
    detectar si el email ya está asociado a una cuenta.
    """

    def __init__(self):
        super().__init__(nombre="Alibaba")

    async def check(self, email: str, http_engine: HttpEngine) -> dict:
        url = "https://login.alibaba.com/"
        try:
            resp = await http_engine.request(
                "GET", url,
                params={"email": email},
                headers={"Accept": "text/html,application/xhtml+xml"},
            )
            if resp is None:
                return self.resultado(email, "Pendiente", "Sin respuesta del servidor")

            html = (resp.text or "").lower()

            if "this email is already registered" in html or \
               "este correo ya está registrado" in html or \
               "email already exists" in html:
                return self.resultado(email, "Confirmado",
                                      "Email registrado en Alibaba")

            if "account not found" in html or \
               "cuenta no encontrada" in html or \
               "invalid email" in html:
                return self.resultado(email, "Disponible",
                                      "Email no registrado en Alibaba")

            return self.resultado(email, "Pendiente",
                                  f"Respuesta HTTP {resp.status_code} sin señales claras")

        except Exception as e:
            logger.exception("Error verificando Alibaba para %s", email)
            return self.resultado(email, "Pendiente", f"Error: {str(e)}")