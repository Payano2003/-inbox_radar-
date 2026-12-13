"""
Script para compilar Inbox Radar a un ejecutable portable (.exe) con PyInstaller.
Uso: python build_installer.py
"""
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

    # En Windows el separador para --add-data es punto y coma (;)
    add_data_args = [
        f"--add-data={version_json};.",
        f"--add-data={base_dir / 'config' / 'update_settings.py'};config",
        f"--add-data={base_dir / 'config' / 'proxies.txt'};config",
        f"--add-data={base_dir / 'input' / 'correos.txt'};input",
    ]

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--onefile",                 # Un solo ejecutable
        "--windowed",                # Sin consola (quita si quieres ver logs)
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