from abc import ABC, abstractmethod
from typing import Dict, Any

from config.settings import VIP_PLATFORMS


class BasePlatform(ABC):
    """Clase base abstracta para verificadores de plataformas."""

    def __init__(self, nombre: str):
        self.nombre = nombre

    @property
    def vip(self) -> bool:
        """VIP si su nombre está en VIP_PLATFORMS (config/settings.py)."""
        return self.nombre in VIP_PLATFORMS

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
