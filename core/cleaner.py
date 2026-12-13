import asyncio
import logging
import re
from functools import lru_cache
from typing import List, Optional, Tuple

import dns.exception
import dns.resolver

logger = logging.getLogger(__name__)

EMAIL_REGEX = re.compile(r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$')


def limpiar_email(email):
    """Limpia espacios y normaliza el email a minúsculas. None si no es válido."""
    if not email:
        return None
    email = email.strip().lower()
    return email if EMAIL_REGEX.match(email) else None


def limpiar_lista(emails):
    """Normaliza, valida la sintaxis y elimina duplicados manteniendo el orden."""
    visto = set()
    resultado = []
    for email in emails:
        limpio = limpiar_email(email)
        if limpio and limpio not in visto:
            visto.add(limpio)
            resultado.append(limpio)
    return resultado


@lru_cache(maxsize=1024)
def dominio_acepta_correo(domain: str) -> Optional[bool]:
    """
    True  -> el dominio tiene MX (o, sin MX, un registro A/AAAA: RFC 5321).
    False -> el dominio no existe, publica "null MX" o no tiene dónde entregar.
    None  -> no se pudo saber (sin red, timeout, servidores DNS caídos).
    """
    try:
        respuesta = dns.resolver.resolve(domain, "MX", lifetime=5)
        # "Null MX" (RFC 7505): MX 0 "." significa que el dominio no acepta correo
        destinos = [str(r.exchange).rstrip(".") for r in respuesta]
        return any(destinos)
    except dns.resolver.NXDOMAIN:
        return False
    except dns.resolver.NoAnswer:
        pass  # sin MX: probar registro A/AAAA
    except (dns.exception.Timeout, dns.resolver.NoNameservers, dns.resolver.NoResolverConfiguration):
        return None
    except dns.exception.DNSException:
        return None

    for tipo in ("A", "AAAA"):
        try:
            dns.resolver.resolve(domain, tipo, lifetime=5)
            return True
        except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN):
            continue
        except dns.exception.DNSException:
            return None
    return False


async def filtrar_por_mx(emails: List[str]) -> Tuple[List[str], List[str]]:
    """
    Separa los correos cuyo dominio no puede recibir correo.
    Devuelve (validos, descartados). Si el DNS no responde, el correo se conserva.
    """
    dominios = sorted({e.split("@", 1)[1] for e in emails})
    estados = await asyncio.gather(
        *(asyncio.to_thread(dominio_acepta_correo, d) for d in dominios)
    )
    por_dominio = dict(zip(dominios, estados))

    sin_respuesta = [d for d, ok in por_dominio.items() if ok is None]
    if sin_respuesta:
        logger.warning("DNS sin respuesta para %d dominio(s); se conservan sus correos: %s",
                       len(sin_respuesta), ", ".join(sin_respuesta[:5]))

    validos, descartados = [], []
    for e in emails:
        (descartados if por_dominio[e.split("@", 1)[1]] is False else validos).append(e)
    return validos, descartados
