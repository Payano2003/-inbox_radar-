"""
Instalación para el usuario actual (sin permisos de administrador).

- Copia el .exe a %LOCALAPPDATA%\\Programs\\Inbox Radar.
- Lleva allí los datos de la versión portable (historial, config, correos,
  resultados) si la carpeta de instalación aún no los tiene.
- Crea accesos directos en el escritorio y en el menú Inicio.
- Registra el programa en "Aplicaciones instaladas" de Windows (HKCU), con
  su desinstalador.

Para pruebas, las rutas se pueden cambiar con variables de entorno:
INBOX_RADAR_INSTALL_DIR, INBOX_RADAR_ACCESOS_DIR e INBOX_RADAR_REG_KEY.
"""
import logging
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import List, Optional, Tuple

logger = logging.getLogger(__name__)

NOMBRE = "Inbox Radar"
EXE = "inbox_radar.exe"
DATOS_PORTABLES = ["historial.db", "config", "input", "output"]
MARCA_PORTABLE = "portable.txt"

INSTALL_DIR = Path(
    os.environ.get("INBOX_RADAR_INSTALL_DIR")
    or Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Programs" / NOMBRE
)
INSTALLED_EXE = INSTALL_DIR / EXE
REG_KEY = (r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
           "\\" + os.environ.get("INBOX_RADAR_REG_KEY", "InboxRadar"))
_ACCESOS_DIR = os.environ.get("INBOX_RADAR_ACCESOS_DIR")

_SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ---------------------------------------------------------------- estado
def exe_actual() -> Path:
    return Path(sys.executable).resolve()


def esta_instalado_aqui() -> bool:
    """True si el programa que se está ejecutando es la copia instalada."""
    try:
        return exe_actual().parent == INSTALL_DIR.resolve()
    except OSError:
        return False


def eligio_portable() -> bool:
    """True si el usuario decidió usar el .exe sin instalar (no volver a preguntar)."""
    return (exe_actual().parent / MARCA_PORTABLE).exists()


def recordar_portable():
    (exe_actual().parent / MARCA_PORTABLE).write_text(
        "Inbox Radar se usa sin instalar desde esta carpeta. Borra este archivo para que\n"
        "vuelva a ofrecer la instalacion.\n", encoding="utf-8")


# ---------------------------------------------------------------- accesos directos
def _carpeta_especial(nombre: str) -> Path:
    """Escritorio o menú Inicio > Programas del usuario (respeta OneDrive)."""
    if _ACCESOS_DIR:
        return Path(_ACCESOS_DIR)
    salida = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command",
         f"[Environment]::GetFolderPath('{nombre}')"],
        capture_output=True, text=True, timeout=30, creationflags=_SIN_VENTANA,
    )
    ruta = salida.stdout.strip()
    if not ruta:
        raise OSError(f"No se encontró la carpeta especial {nombre}")
    return Path(ruta)


def _carpetas_accesos() -> Tuple[Path, Path]:
    """(escritorio, menú Inicio > Programas)."""
    if _ACCESOS_DIR:
        base = Path(_ACCESOS_DIR)
        return base / "Escritorio", base / "Inicio"
    return _carpeta_especial("Desktop"), _carpeta_especial("Programs")


def accesos() -> List[Tuple[Path, str, str]]:
    """
    Accesos directos del programa: [(ruta .lnk, argumentos, descripción)].
    Escritorio: el programa. Menú Inicio: carpeta "Inbox Radar" con el
    programa y su desinstalador.
    """
    escritorio, programas = _carpetas_accesos()
    carpeta = programas / NOMBRE
    desc = "Comprueba correos en Gravatar y Have I Been Pwned"
    return [
        (escritorio / f"{NOMBRE}.lnk", "", desc),
        (carpeta / f"{NOMBRE}.lnk", "", desc),
        (carpeta / f"Desinstalar {NOMBRE}.lnk", "--desinstalar", f"Desinstala {NOMBRE} de este equipo"),
    ]


def _acceso_antiguo() -> Path:
    """Acceso suelto en el menú Inicio que creaba la versión 1.1.0."""
    return _carpetas_accesos()[1] / f"{NOMBRE}.lnk"


def rutas_accesos() -> List[Path]:
    return [lnk for lnk, _, _ in accesos()]


def crear_acceso(lnk: Path, destino: Path, argumentos: str = "", descripcion: str = ""):
    lnk.parent.mkdir(parents=True, exist_ok=True)
    script = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:IR_LNK); "
              "$s.TargetPath = $env:IR_EXE; $s.Arguments = $env:IR_ARGS; "
              "$s.WorkingDirectory = $env:IR_DIR; $s.IconLocation = \"$env:IR_EXE,0\"; "
              "$s.Description = $env:IR_DESC; $s.Save()")
    subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        env={**os.environ, "IR_LNK": str(lnk), "IR_EXE": str(destino), "IR_DIR": str(destino.parent),
             "IR_ARGS": argumentos, "IR_DESC": descripcion},
        check=True, capture_output=True, timeout=60, creationflags=_SIN_VENTANA,
    )


def crear_accesos(destino: Path):
    for lnk, argumentos, descripcion in accesos():
        crear_acceso(lnk, destino, argumentos, descripcion)


def migrar_accesos():
    """
    Instalaciones de la 1.1.0: el acceso suelto del menú Inicio pasa a la
    carpeta "Inbox Radar" junto al de desinstalar. No recrea accesos que el
    usuario haya borrado a propósito.
    """
    antiguo = _acceso_antiguo()
    if not antiguo.exists():
        return
    antiguo.unlink()
    for lnk, argumentos, descripcion in accesos()[1:]:
        crear_acceso(lnk, INSTALLED_EXE, argumentos, descripcion)
    logger.info("Accesos del menú Inicio reorganizados en la carpeta %s", NOMBRE)


# ---------------------------------------------------------------- registro de Windows
def registrar(version: str):
    """Entrada en "Aplicaciones instaladas" (se actualiza en cada arranque)."""
    import winreg
    tam_kb = INSTALLED_EXE.stat().st_size // 1024 if INSTALLED_EXE.exists() else 0
    valores = {
        "DisplayName": NOMBRE,
        "DisplayVersion": version,
        "Publisher": NOMBRE,
        "DisplayIcon": f"{INSTALLED_EXE},0",
        "InstallLocation": str(INSTALL_DIR),
        "UninstallString": f'"{INSTALLED_EXE}" --desinstalar',
    }
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_KEY) as k:
        for nombre, valor in valores.items():
            winreg.SetValueEx(k, nombre, 0, winreg.REG_SZ, valor)
        for nombre, valor in (("NoModify", 1), ("NoRepair", 1), ("EstimatedSize", tam_kb)):
            winreg.SetValueEx(k, nombre, 0, winreg.REG_DWORD, valor)


def desregistrar():
    import winreg
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, REG_KEY)
    except FileNotFoundError:
        pass


# ---------------------------------------------------------------- instalar
def instalar(version: str, origen: Optional[Path] = None) -> Path:
    """
    Instala el .exe en INSTALL_DIR, migra los datos, crea los accesos y lo
    registra. Devuelve la ruta del .exe instalado.
    """
    origen = origen or exe_actual()
    INSTALL_DIR.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copy2(origen, INSTALLED_EXE)
    except PermissionError:
        raise RuntimeError("Inbox Radar ya está abierto desde la carpeta de instalación. "
                           "Ciérralo e inténtalo de nuevo.")

    for nombre in DATOS_PORTABLES:
        src, dst = origen.parent / nombre, INSTALL_DIR / nombre
        if src.exists() and not dst.exists():
            if src.is_dir():
                shutil.copytree(src, dst)
            else:
                shutil.copy2(src, dst)
            logger.info("Datos trasladados a la instalación: %s", nombre)

    crear_accesos(INSTALLED_EXE)
    registrar(version)
    logger.info("Instalado en %s", INSTALL_DIR)
    return INSTALLED_EXE


def lanzar(exe: Path):
    subprocess.Popen([str(exe)], cwd=str(exe.parent), close_fds=True)


# ---------------------------------------------------------------- desinstalar
def desinstalar(borrar_datos: bool):
    """
    Quita accesos y registro y programa el borrado de la carpeta de
    instalación (o solo del .exe si se conservan los datos) cuando el
    programa se cierre.
    """
    for lnk in rutas_accesos() + [_acceso_antiguo()]:
        lnk.unlink(missing_ok=True)
    try:
        (_carpetas_accesos()[1] / NOMBRE).rmdir()  # solo si ha quedado vacía
    except OSError:
        pass
    desregistrar()

    if borrar_datos:
        borrar = f'rmdir /s /q "{INSTALL_DIR}"'
    else:
        borrar = f'del /f /q "{INSTALLED_EXE}"'
    script = f"""@echo off
set /a intentos=0
:reintentar
{borrar} >nul 2>&1
if not exist "{INSTALLED_EXE}" goto fin
set /a intentos+=1
if %intentos% geq 30 goto fin
"%SystemRoot%\\System32\\ping.exe" -n 2 127.0.0.1 >nul
goto reintentar
:fin
(goto) 2>nul & del "%~f0"
"""
    ruta = Path(tempfile.gettempdir()) / f"inbox_radar_desinstalar_{os.getpid()}.bat"
    ruta.write_text(script, encoding="utf-8")
    subprocess.Popen(["cmd", "/c", str(ruta)], cwd=tempfile.gettempdir(),
                     creationflags=_SIN_VENTANA, close_fds=True)
    logger.info("Desinstalación programada (borrar datos: %s)", borrar_datos)
