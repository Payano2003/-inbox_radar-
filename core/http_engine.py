import asyncio
import random
from typing import Optional, Dict, Any
from curl_cffi.requests import AsyncSession
from config.settings import (
    PROXIES_FILE, MIN_DELAY, MAX_DELAY, REQUEST_TIMEOUT,
    BACKOFF_BASE, BACKOFF_MAX, MAX_RETRIES, IMPERSONATE
)


class HttpEngine:
    """Motor HTTP asíncrono con rotación de proxies, jitter y exponential backoff."""

    def __init__(self, proxies_file=PROXIES_FILE):
        self.proxies = self._cargar_proxies(proxies_file)
        self.proxy_index = 0
        self._lock = asyncio.Lock()

    def _cargar_proxies(self, path):
        """Carga proxies desde un archivo de texto."""
        proxies = []
        try:
            with open(path, 'r', encoding='utf-8') as f:
                for linea in f:
                    linea = linea.strip()
                    if not linea or linea.startswith('#'):
                        continue
                    partes = linea.split(':')
                    if len(partes) >= 2:
                        host, puerto = partes[0], partes[1]
                        if len(partes) == 4:
                            user, pwd = partes[2], partes[3]
                            proxy_url = f"http://{user}:{pwd}@{host}:{puerto}"
                        else:
                            proxy_url = f"http://{host}:{puerto}"
                        proxies.append({"http": proxy_url, "https": proxy_url})
        except FileNotFoundError:
            pass
        return proxies

    def _siguiente_proxy(self) -> Optional[Dict[str, str]]:
        """Retorna el siguiente proxy en rotación round-robin."""
        if not self.proxies:
            return None
        proxy = self.proxies[self.proxy_index % len(self.proxies)]
        self.proxy_index += 1
        return proxy

    async def _jitter(self):
        """Pausa aleatoria para evitar detección (jitter)."""
        await asyncio.sleep(random.uniform(MIN_DELAY, MAX_DELAY))

    async def request(self, method: str, url: str, **kwargs) -> Any:
        """
        Realiza una petición HTTP con reintentos, exponential backoff ante
        429/403 y rotación de proxies.
        """
        retries = 0
        backoff = BACKOFF_BASE
        kwargs.setdefault('timeout', REQUEST_TIMEOUT)

        async with AsyncSession(impersonate=IMPERSONATE) as session:
            while retries <= MAX_RETRIES:
                proxy = self._siguiente_proxy()
                if proxy:
                    kwargs['proxies'] = proxy

                try:
                    resp = await session.request(method, url, **kwargs)

                    if resp.status_code in (429, 403):
                        retries += 1
                        if retries > MAX_RETRIES:
                            return resp
                        await asyncio.sleep(backoff)
                        backoff = min(backoff * 2, BACKOFF_MAX)
                        await self._jitter()
                        continue

                    await self._jitter()
                    return resp

                except Exception:
                    retries += 1
                    if retries > MAX_RETRIES:
                        raise
                    await asyncio.sleep(backoff)
                    backoff = min(backoff * 2, BACKOFF_MAX)
                    await self._jitter()

        return None