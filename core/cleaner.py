import re
from functools import lru_cache
import dns.resolver

EMAIL_REGEX = re.compile(r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$')

# Caché en memoria para registros MX (dominio -> bool)
_mx_cache = {}


def limpiar_email(email):
    """Limpia espacios y normaliza el email a minúsculas."""
    if not email:
        return None
    email = email.strip().lower()
    return email if EMAIL_REGEX.match(email) else None


def eliminar_duplicados(emails):
    """Elimina duplicados manteniendo el orden de aparición."""
    visto = set()
    resultado = []
    for email in emails:
        limpio = limpiar_email(email)
        if limpio and limpio not in visto:
            visto.add(limpio)
            resultado.append(limpio)
    return resultado


def validar_sintaxis(email):
    """Valida la sintaxis básica del email con expresión regular."""
    return bool(EMAIL_REGEX.match(email or ""))


@lru_cache(maxsize=1024)
def validar_dns_mx_cached(domain):
    """
    Valida registros MX de un dominio usando dnspython con caché en memoria.
    Retorna True si existen registros MX.
    """
    try:
        answers = dns.resolver.resolve(domain, 'MX')
        return len(answers) > 0
    except Exception:
        return False


def validar_dominio_mx(email):
    """Valida que el dominio del email tenga registros MX."""
    try:
        domain = email.split('@')[1]
        return validar_dns_mx_cached(domain)
    except Exception:
        return False


def limpiar_lista(emails):
    """
    Limpia, elimina duplicados y valida sintaxis de una lista de emails.
    Retorna solo los emails válidos y únicos.
    """
    unicos = eliminar_duplicados(emails)
    validos = [e for e in unicos if validar_sintaxis(e)]
    return validos