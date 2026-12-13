"""
Script para compilar Inbox Radar a un ejecutable portable (.exe) con PyInstaller.
Uso: python build_installer.py
"""
import os
import subprocess
import sys
from pathlib import Path


def ensure_pyinstaller():
    """Instala PyInstaller si no está presente."""
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("Instalando PyInstaller...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "pyinstaller"])


def build():
    base_dir = Path(__file__).resolve().parent
    main_py = base_dir / "main.py"
    version_json = base_dir / "version.json"

    if not main_py.exists():
        print(f"ERROR: No se encontró {main_py}")
        return False

    ensure_pyinstaller()

    # version.json y el icono van empaquetados. Los modulos de config/ se incluyen solos
    # al importarse, y correos.txt / proxies.txt los crea el programa junto
    # al .exe en el primer arranque para que el usuario pueda editarlos.
    icono = base_dir / "assets" / "inbox_radar.ico"
    add_data_args = [
        f"--add-data={version_json}{os.pathsep}.",
        f"--add-data={icono}{os.pathsep}assets",
        f"--add-data={base_dir / 'assets' / 'inbox_radar.png'}{os.pathsep}assets",
    ]

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--onefile",                 # Un solo ejecutable
        "--windowed",                # Aplicación con ventana (sin consola negra)
        f"--icon={icono}",
        "--collect-data", "customtkinter",   # temas y recursos de CustomTkinter
        "--clean",
        "--noconfirm",
        "--name", "inbox_radar",
        *add_data_args,
        str(main_py),
    ]

    print("Compilando instalador portable...")
    print(" ".join(cmd))
    subprocess.check_call(cmd)

    exe_path = base_dir / "dist" / "inbox_radar.exe"
    if exe_path.exists():
        print(f"\n¡Éxito! Instalador creado en: {exe_path}")
        print("Puedes copiar este .exe a cualquier dispositivo con Windows.")
        return True
    else:
        print("\nERROR: No se generó el ejecutable.")
        return False


if __name__ == "__main__":
    success = build()
    sys.exit(0 if success else 1)