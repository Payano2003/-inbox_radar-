import asyncio
import logging
import random
import time
from typing import Optional, Dict, Any, Tuple
from urllib.parse import urlsplit

from curl_cffi.requests import AsyncSession
from config.settings import (
    PROXIES_FILE, MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT,
    BACKOFF_BASE, BACKOFF_MAX, MAX_RETRIES, IMPERSONATE,
    MAX_CONCURRENT_REQUESTS,
)

logger = logging.getLogger(__name__)


class HttpEngine:
    """
    Motor HTTP asíncrono con sesión persistente y rotación de proxies.

    - Como mucho MAX_CONCURRENT_REQUESTS peticiones en vuelo a la vez.
    - Entre dos peticiones al mismo dominio pasan al menos MIN_DELAY-MAX_DELAY s.
    - 429: espera Retry-After (o backoff exponencial) y reintenta.
    - 403: se devuelve sin reintentar (suele ser un bloqueo, no algo temporal).
    - Errores de red: backoff exponencial y reintento.
    """

    def __init__(self, proxies_file=PROXIES_FILE):
        self.proxies = self._cargar_proxies(proxies_file)
        self.proxy_index = 0
        self._session: Optional[AsyncSession] = None
        self._semaforo = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)
        self._locks_dominio: Dict[str, asyncio.Lock] = {}
        self._proxima_peticion: Dict[str, float] = {}

    def _cargar_proxies(self, path):
        """Carga proxies desde un archivo de texto (ip:puerto[:usuario:contraseña])."""
        proxies = []
        try:
            with open(path, 'r', encoding='utf-8') as f:
                for linea in f:
                    linea = linea.strip()
                    if not linea or linea.startswith('#'):
                        continue
                    # maxsplit=3: la contraseña puede contener ':'
                    partes = linea.split(':', 3)
                    if len(partes) == 4:
                        host, puerto, user, pwd = partes
                        proxy_url = f"http://{user}:{pwd}@{host}:{puerto}"
                    elif len(partes) == 2:
                        host, puerto = partes
                        proxy_url = f"http://{host}:{puerto}"
                    else:
                        logger.warning("Proxy con formato no válido, ignorado: %s", linea)
                        continue
                    proxies.append({"http": proxy_url, "https": proxy_url})
        except FileNotFoundError:
            logger.debug("Archivo de proxies no encontrado: %s", path)
        return proxies

    def _siguiente_proxy(self) -> Optional[Dict[str, str]]:
        """Retorna el siguiente proxy en rotación round-robin."""
        if not self.proxies:
            return None
        proxy = self.proxies[self.proxy_index % len(self.proxies)]
        self.proxy_index += 1
        return proxy

    async def _esperar_turno(self, url: str, pausa: Optional[Tuple[float, float]] = None):
        """Respeta la pausa mínima entre peticiones al mismo dominio."""
        minimo, maximo = pausa or (MIN_DELAY, MAX_DELAY)
        dominio = urlsplit(url).hostname or ""
        lock = self._locks_dominio.setdefault(dominio, asyncio.Lock())
        async with lock:
            espera = self._proxima_peticion.get(dominio, 0.0) - time.monotonic()
            if espera > 0:
                await asyncio.sleep(espera)
            self._proxima_peticion[dominio] = (
                time.monotonic() + random.uniform(minimo, maximo)
            )

    @staticmethod
    def _retry_after(resp, por_defecto: float) -> float:
        """Segundos indicados en la cabecera Retry-After, o el valor por defecto."""
        try:
            valor = float(resp.headers.get("Retry-After", ""))
            return min(max(valor, 0.0), BACKOFF_MAX)
        except (TypeError, ValueError):
            return por_defecto

    async def __aenter__(self):
        await self._ensure_session()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self._session is not None:
            try:
                await self._session.close()
            except Exception:
                logger.exception("Error cerrando sesión HTTP")
            self._session = None

    async def _ensure_session(self):
        """Garantiza que exista una sesión activa."""
        if self._session is None:
            self._session = AsyncSession(impersonate=IMPERSONATE)

    async def request(self, method: str, url: str, *,
                      pausa: Optional[Tuple[float, float]] = None,
                      usar_proxy: bool = True, **kwargs) -> Any:
        """
        Petición HTTP con límite de concurrencia, espaciado por dominio y reintentos.

        pausa: (mín, máx) segundos entre peticiones a este dominio; por defecto
               MIN_DELAY-MAX_DELAY. Útil para respetar el límite de una API.
        usar_proxy: False para no enviar la petición por los proxies de
               proxies.txt (p. ej. si lleva una API key).
        """
        await self._ensure_session()
        kwargs.setdefault('timeout', REQUEST_TIMEOUT)
        backoff = BACKOFF_BASE

        for intento in range(1, MAX_RETRIES + 2):
            proxy = self._siguiente_proxy() if usar_proxy else None
            if proxy:
                kwargs['proxies'] = proxy

            await self._esperar_turno(url, pausa)
            try:
                async with self._semaforo:
                    logger.debug("%s %s (proxy=%s, intento=%d)", method, url,
                                 proxy is not None, intento)
                    resp = await self._session.request(method, url, **kwargs)
            except Exception as e:
                if intento > MAX_RETRIES:
                    logger.error("Error tras %d intentos en %s %s: %s",
                                 intento, method, url, e)
                    raise
                logger.debug("Error de red en %s (%s); reintento en %.1f s", url, e, backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, BACKOFF_MAX)
                continue

            if resp.status_code == 429 and intento <= MAX_RETRIES:
                espera = self._retry_after(resp, backoff)
                logger.debug("429 en %s; reintento en %.1f s", url, espera)
                await asyncio.sleep(espera)
                backoff = min(backoff * 2, BACKOFF_MAX)
                continue

            if resp.status_code in (403, 429):
                logger.warning("%s respondió HTTP %d", url, resp.status_code)
            return resp

        return None
