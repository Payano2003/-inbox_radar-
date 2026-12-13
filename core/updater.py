import asyncio
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from curl_cffi.requests import AsyncSession
from config.update_settings import (
    UPDATE_SERVER_URL, VERSION_FILE, EXE_NAME, AUTO_UPDATE
)

LOCAL_VERSION_FILE = Path(__file__).resolve().parent.parent / VERSION_FILE


def get_local_version():
    """Lee la versión local desde version.json."""
    try:
        with open(LOCAL_VERSION_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
            return data.get("version", "0.0.0")
    except Exception:
        return "0.0.0"


async def check_for_updates():
    """
    Consulta el servidor de actualizaciones y devuelve la información remota
    si hay una versión disponible, o None si no hay actualización/error.
    """
    if not AUTO_UPDATE:
        return None

    try:
        async with AsyncSession(impersonate="chrome120") as session:
            resp = await session.get(
                UPDATE_SERVER_URL + VERSION_FILE,
                timeout=15
            )
            if resp.status_code == 200:
                remote_info = resp.json()
                remote_version = remote_info.get("version", "0.0.0")
                local_version = get_local_version()

                if remote_version != local_version:
                    return remote_info
    except Exception:
        pass
    return None


async def download_update(download_url):
    """Descarga el contenido del nuevo ejecutable desde la URL dada."""
    try:
        async with AsyncSession(impersonate="chrome120") as session:
            resp = await session.get(download_url, timeout=60)
            if resp.status_code == 200:
                return resp.content
    except Exception:
        pass
    return None


def create_update_script(new_exe_path, current_exe_path):
    """
    Crea un script .bat en %TEMP% que:
    1. Espera unos segundos a que el proceso actual cierre
    2. Borra el .exe actual
    3. Mueve el nuevo .exe al lugar del antiguo
    4. Lanza el nuevo .exe
    5. Se borra a sí mismo
    """
    script_content = f"""@echo off
timeout /t 3 /nobreak >nul
del /f /q "{current_exe_path}"
move /y "{new_exe_path}" "{current_exe_path}"
start "" "{current_exe_path}"
del "%~f0"
"""
    script_path = Path(tempfile.gettempdir()) / "inbox_radar_update.bat"
    with open(script_path, 'w', encoding='utf-8') as f:
        f.write(script_content)
    return str(script_path)


async def perform_update(remote_info):
    """
    Descarga la nueva versión y prepara el reemplazo automático.
    Retorna True si la actualización se inició correctamente.
    """
    download_url = remote_info.get("download_url")
    if not download_url:
        return False

    current_exe = Path(sys.executable).resolve()

    # Solo se puede autoactualizar si estamos ejecutando un .exe
    if not current_exe.exists() or current_exe.suffix.lower() != ".exe":
        return False

    content = await download_update(download_url)
    if not content:
        return False

    # Guardar el nuevo ejecutable en carpeta temporal
    new_exe_path = Path(tempfile.gettempdir()) / f"inbox_radar_new_{os.getpid()}.exe"
    with open(new_exe_path, 'wb') as f:
        f.write(content)

    # Crear script de reemplazo y ejecutarlo
    script_path = create_update_script(str(new_exe_path), str(current_exe))
    subprocess.Popen(
        ["cmd", "/c", script_path],
        creationflags=subprocess.CREATE_NEW_CONSOLE,
        close_fds=True
    )
    return True