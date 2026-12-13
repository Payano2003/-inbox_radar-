from abc import ABC, abstractmethod
from typing import Dict, Any, Optional

from config.settings import VIP_PLATFORMS


class BasePlatform(ABC):
    """Clase base abstracta para verificadores de plataformas."""

    # None: Confirmado/Disponible son definitivos y no se vuelven a comprobar.
    # N: se vuelven a comprobar cuando el resultado tiene más de N días.
    revalidar_dias: Optional[int] = None

    def __init__(self, nombre: str):
        self.nombre = nombre

    @property
    def vip(self) -> bool:
        """VIP si su nombre está en VIP_PLATFORMS (config/settings.py)."""
        return self.nombre in VIP_PLATFORMS

    def motivo_no_disponible(self) -> Optional[str]:
        """
        None si la plataforma puede usarse. Si falta algo (p. ej. una API key),
        devuelve el motivo y la plataforma se omite en esta ejecución.
        """
        return None

    @abstractmethod
    async def check(self, email: str, http_engine) -> Dict[str, Any]:
        """Verifica si el email está registrado en la plataforma."""
        pass

    def resultado(self, email: str, estado: str, detalle: str = "") -> Dict[str, Any]:
        """Construye un diccionario de resultado estandarizado."""
        return {
            "email": email,
            "plataforma": self.nombre,
            "estado": estado,
            "detalle": detalle,
            "vip": self.vip
        }
