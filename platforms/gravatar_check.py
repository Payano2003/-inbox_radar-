import hashlib
from platforms.base_platform import BasePlatform
from core.http_engine import HttpEngine


class GravatarCheck(BasePlatform):
    """
    Verificador funcional de prueba usando hash MD5 contra Gravatar.
    Gravatar con ?default=404 devuelve HTTP 200 si el email tiene avatar
    asociado y HTTP 404 si no existe registro.
    """

    def __init__(self):
        super().__init__(nombre="Gravatar", vip=False)

    async def check(self, email: str, http_engine: HttpEngine) -> dict:
        email_hash = hashlib.md5(email.strip().lower().encode('utf-8')).hexdigest()
        url = f"https://www.gravatar.com/avatar/{email_hash}?default=404"

        try:
            resp = await http_engine.request("GET", url)
            if resp is None:
                return self.resultado(email, "Pendiente", "Sin respuesta del servidor")

            if resp.status_code == 200:
                return self.resultado(email, "Confirmado", "Email registrado en Gravatar")
            elif resp.status_code == 404:
                return self.resultado(email, "Disponible", "Email no registrado en Gravatar")
            else:
                return self.resultado(email, "Pendiente", f"Respuesta HTTP {resp.status_code}")

        except Exception as e:
            return self.resultado(email, "Pendiente", f"Error: {str(e)}")