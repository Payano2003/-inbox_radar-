"""
Autoactualización desde GitHub Releases.

Flujo:
1. Consulta la última Release del repositorio (API pública de GitHub).
2. Si su versión es MAYOR que la local (comparación semver, no "distinta"),
   descarga el .exe y su suma SHA-256.
3. Verifica la suma; si no coincide o no la hay, no actualiza.
4. Verifica la firma Authenticode: tiene que estar hecha con uno de los
   certificados fijados en SIGNING_CERT_THUMBPRINTS (ver core/firma.py).
5. Lanza un .bat que espera a que el .exe actual se libere, lo sustituye
   y arranca la versión nueva.

Solo actúa cuando el programa corre como .exe compilado.
"""
import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Optional, Tuple

from curl_cffi.requests import AsyncSession

from config.settings import IS_FROZEN, VERSION_FILE_PATH
from config.update_settings import (
    LATEST_RELEASE_API, EXE_NAME, CHECKSUM_NAME, AUTO_UPDATE,
    SIGNING_CERT_THUMBPRINTS,
)
from core.firma import firma_valida

logger = logging.getLogger(__name__)

GITHUB_HEADERS = {
    "Accept": "application/vnd.github+json",
    "User-Agent": "inbox-radar-updater",
}


def get_local_version() -> str:
    """Lee la versión local desde version.json (empaquetado dentro del .exe)."""
    try:
        with open(VERSION_FILE_PATH, "r", encoding="utf-8") as f:
            return json.load(f).get("version", "0.0.0")
    except Exception:
        return "0.0.0"


def parse_version(texto: str) -> Optional[Tuple[int, int, int]]:
    """'v1.2.3' / '1.2' -> (1, 2, 3) / (1, 2, 0). None si no es una versión."""
    m = re.fullmatch(r"v?(\d+)(?:\.(\d+))?(?:\.(\d+))?", (texto or "").strip())
    if not m:
        return None
    return tuple(int(p or 0) for p in m.groups())


def es_mas_nueva(remota: str, local: str) -> bool:
    r, l = parse_version(remota), parse_version(local)
    return r is not None and l is not None and r > l


def _buscar_asset(release: dict, nombre: str) -> Optional[dict]:
    for asset in release.get("assets", []):
        if asset.get("name") == nombre:
            return asset
    return None


async def check_for_updates() -> Optional[dict]:
    """
    Devuelve la info de la Release si hay una versión más nueva que la local,
    o None si no hay actualización, si falla la consulta o si no es un .exe.
    """
    if not AUTO_UPDATE:
        return None
    if not IS_FROZEN:
        logger.debug("Ejecutando desde código fuente: autoactualización desactivada.")
        return None

    try:
        async with AsyncSession() as session:
            resp = await session.get(LATEST_RELEASE_API, headers=GITHUB_HEADERS, timeout=10)
        if resp.status_code != 200:
            logger.warning("No se pudo consultar actualizaciones (HTTP %d).", resp.status_code)
            return None
        release = resp.json()
    except Exception as e:
        logger.warning("No se pudo consultar actualizaciones: %s", e)
        return None

    remota = release.get("tag_name", "")
    local = get_local_version()
    if not es_mas_nueva(remota, local):
        return None

    exe_asset = _buscar_asset(release, EXE_NAME)
    if not exe_asset:
        logger.warning("La Release %s no contiene %s.", remota, EXE_NAME)
        return None

    return {
        "version": remota.lstrip("v"),
        "download_url": exe_asset["browser_download_url"],
        # GitHub calcula el SHA-256 de cada asset ("sha256:<hex>")
        "digest": exe_asset.get("digest"),
        "checksum_asset": _buscar_asset(release, CHECKSUM_NAME),
    }


async def _obtener_sha256_esperado(session: AsyncSession, remote_info: dict) -> Optional[str]:
    """SHA-256 esperado: el publicado por el workflow o, si falta, el de GitHub."""
    asset = remote_info.get("checksum_asset")
    if asset:
        try:
            resp = await session.get(asset["browser_download_url"], timeout=30)
            if resp.status_code == 200:
                m = re.search(r"\b[0-9a-fA-F]{64}\b", resp.text)
                if m:
                    return m.group(0).lower()
        except Exception as e:
            logger.warning("No se pudo descargar %s: %s", CHECKSUM_NAME, e)

    digest = remote_info.get("digest") or ""
    if digest.startswith("sha256:"):
        return digest.split(":", 1)[1].lower()
    return None


async def download_update(remote_info: dict) -> Optional[bytes]:
    """Descarga el nuevo .exe y lo devuelve solo si su SHA-256 es correcto."""
    try:
        async with AsyncSession() as session:
            esperado = await _obtener_sha256_esperado(session, remote_info)
            if not esperado:
                logger.error("La Release no publica suma SHA-256: actualización cancelada.")
                return None

            resp = await session.get(remote_info["download_url"], timeout=300)
            if resp.status_code != 200:
                logger.error("Descarga fallida (HTTP %d).", resp.status_code)
                return None
            contenido = resp.content
    except Exception as e:
        logger.error("Error descargando la actualización: %s", e)
        return None

    obtenido = hashlib.sha256(contenido).hexdigest()
    if obtenido != esperado:
        logger.error("SHA-256 no coincide (esperado %s, obtenido %s): actualización cancelada.",
                     esperado, obtenido)
        return None
    if not contenido.startswith(b"MZ"):
        logger.error("El archivo descargado no es un ejecutable de Windows.")
        return None
    return contenido


def create_update_script(new_exe_path: str, current_exe_path: str) -> str:
    """
    Crea un .bat en %TEMP% que reintenta sustituir el .exe hasta que el
    proceso actual lo libere (máx. ~60 s), arranca la versión nueva y se borra.
    No borra el .exe viejo antes de tener el nuevo en su sitio.
    """
    script_content = f"""@echo off
set /a intentos=0
:reintentar
move /y "{new_exe_path}" "{current_exe_path}" >nul 2>&1
if not errorlevel 1 goto lanzar
set /a intentos+=1
if %intentos% geq 60 goto fallo
rem Espera ~1 s. Ruta completa: en algunos PATH "timeout" es el de GNU (Git Bash)
"%SystemRoot%\\System32\\ping.exe" -n 2 127.0.0.1 >nul
goto reintentar
:lanzar
start "" "{current_exe_path}"
goto fin
:fallo
rem Sin ventana: se deja la version nueva junto al .exe para instalarla a mano
del "{new_exe_path}.error" >nul 2>&1
echo No se pudo reemplazar el ejecutable; la version nueva es este archivo.> "{new_exe_path}.error"
:fin
(goto) 2>nul & del "%~f0"
"""
    script_path = Path(tempfile.gettempdir()) / f"inbox_radar_update_{os.getpid()}.bat"
    with open(script_path, "w", encoding="utf-8") as f:
        f.write(script_content)
    return str(script_path)


async def perform_update(remote_info: dict) -> bool:
    """
    Descarga y verifica la nueva versión y lanza el reemplazo.
    True si el reemplazo quedó en marcha (el programa debe cerrarse ya).
    """
    current_exe = Path(sys.executable).resolve()
    if not IS_FROZEN or current_exe.suffix.lower() != ".exe":
        return False

    contenido = await download_update(remote_info)
    if not contenido:
        return False

    # Junto al .exe actual: así el move es un simple renombrado en el mismo disco
    new_exe_path = current_exe.with_name(f"{current_exe.stem}_nuevo.exe")
    try:
        with open(new_exe_path, "wb") as f:
            f.write(contenido)
    except OSError as e:
        logger.error("No se pudo guardar la actualización en %s: %s", new_exe_path, e)
        return False

    if not firma_valida(str(new_exe_path), SIGNING_CERT_THUMBPRINTS):
        logger.error("La actualización no está firmada con el certificado de Inbox Radar: cancelada.")
        new_exe_path.unlink(missing_ok=True)
        return False

    script_path = create_update_script(str(new_exe_path), str(current_exe))
    subprocess.Popen(
        ["cmd", "/c", script_path],
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        close_fds=True,
    )
    return True
