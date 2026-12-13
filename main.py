"""
Inbox Radar: punto de entrada.

    inbox_radar.exe                abre la ventana (y la primera vez ofrece instalar)
    inbox_radar.exe --consola      analiza input/correos.txt sin ventana y exporta a output/
    inbox_radar.exe --desinstalar  desinstala (lo usa "Aplicaciones instaladas" de Windows)
"""
import argparse
import asyncio
import ctypes
import logging
import subprocess
import sys

from config.settings import IS_FROZEN, LOG_FILE, INPUT_FILE, REPORT_CSV, VIP_CSV, DB_PATH


def configurar_logging(consola: bool):
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    manejadores = [logging.FileHandler(LOG_FILE, encoding="utf-8")]
    if consola and sys.stdout:  # en la versión con ventana no hay stdout
        manejadores.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(level=logging.INFO, handlers=manejadores,
                        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")


# ---------------------------------------------------------------- modo consola
async def ejecutar_consola() -> int:
    from core import analizador
    from core.database import DatabaseManager
    from core.preferencias import Preferencias

    log = logging.getLogger("inbox_radar")
    if analizador.preparar_carpetas():
        log.info("Primer arranque: escribe los correos en %s y vuelve a ejecutar.", INPUT_FILE)
        return 0

    prefs = Preferencias.cargar()
    lineas = analizador.leer_lineas(INPUT_FILE.read_text(encoding="utf-8"))
    prep = await analizador.preparar_correos(lineas, prefs.validar_mx)
    if prep.descartados_formato:
        log.info("Descartadas %d línea(s) duplicadas o no válidas.", prep.descartados_formato)
    if prep.sin_mx:
        log.info("Descartados %d correo(s) cuyo dominio no recibe correo.", len(prep.sin_mx))
    if not prep.correos:
        log.warning("No hay correos válidos para procesar.")
        return 1

    plataformas = analizador.crear_plataformas(prefs)
    activas, omitidas = analizador.separar_activas(plataformas, prefs)
    for nombre, motivo in omitidas:
        log.warning("%s omitida: %s", nombre, motivo)
    if not activas:
        log.warning("No hay ninguna plataforma disponible.")
        return 1

    log.info("Procesando %d correo(s) en %d plataforma(s)...", len(prep.correos), len(activas))
    db = DatabaseManager(DB_PATH)
    await analizador.analizar(prep.correos, activas, db)

    filas = analizador.filas_de_correos(db, prep.correos, plataformas)
    vip = analizador.solo_vip(filas)
    analizador.exportar_csv(REPORT_CSV, filas)
    analizador.exportar_csv(VIP_CSV, vip)
    log.info("Exportado %s (%d filas) y %s (%d filas)", REPORT_CSV, len(filas), VIP_CSV, len(vip))
    return 0


# ---------------------------------------------------------------- modo ventana
def ofrecer_instalacion(version: str) -> bool:
    """
    Primer arranque del .exe fuera de la carpeta de instalación.
    Devuelve True si el programa debe cerrarse (se instaló y se lanzó la copia
    instalada, o el usuario canceló).
    """
    from tkinter import messagebox
    import tkinter as tk
    from core import instalador

    raiz = tk.Tk()
    raiz.withdraw()
    try:
        respuesta = messagebox.askyesnocancel(
            "Instalar Inbox Radar",
            "¿Quieres instalar Inbox Radar en este equipo?\n\n"
            f"• Se copiará a {instalador.INSTALL_DIR}\n"
            "• Se crearán accesos directos en el escritorio y en el menú Inicio\n"
            "• Aparecerá en \"Aplicaciones instaladas\" para poder desinstalarlo\n"
            "• No necesita permisos de administrador\n\n"
            "Sí: instalar    No: usarlo sin instalar    Cancelar: salir",
            parent=raiz)
        if respuesta is None:
            return True
        if respuesta is False:
            instalador.recordar_portable()
            return False
        try:
            exe = instalador.instalar(version)
        except Exception as e:
            logging.getLogger("inbox_radar").exception("Fallo al instalar")
            messagebox.showerror("Inbox Radar", f"No se pudo instalar:\n{e}", parent=raiz)
            return True
        messagebox.showinfo("Inbox Radar",
                            "Inbox Radar se ha instalado. Lo encontrarás en el escritorio y en el menú "
                            "Inicio.\n\nYa puedes borrar el archivo que descargaste.", parent=raiz)
        instalador.lanzar(exe)
        return True
    finally:
        raiz.destroy()


def ejecutar_ventana(version: str):
    from core import analizador, instalador

    if IS_FROZEN:
        if instalador.esta_instalado_aqui():
            try:
                instalador.registrar(version)  # mantiene la versión al día en "Aplicaciones instaladas"
                instalador.migrar_accesos()
            except (OSError, subprocess.SubprocessError):
                logging.getLogger("inbox_radar").warning("No se pudo actualizar el registro o los accesos")
        elif not instalador.eligio_portable():
            if ofrecer_instalacion(version):
                return

    analizador.preparar_carpetas()
    try:
        # Icono propio en la barra de tareas (en lugar del de Python)
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("InboxRadar.App")
    except (AttributeError, OSError):
        pass
    from ui.app import App
    App(version).mainloop()


def ejecutar_desinstalacion():
    import tkinter as tk
    from ui.app import confirmar_desinstalacion
    raiz = tk.Tk()
    raiz.withdraw()
    try:
        confirmar_desinstalacion(raiz)
    finally:
        raiz.destroy()


def main() -> int:
    parser = argparse.ArgumentParser(prog="inbox_radar", description="Inbox Radar")
    parser.add_argument("--consola", action="store_true", help="analizar input/correos.txt sin ventana")
    parser.add_argument("--desinstalar", action="store_true", help="desinstalar Inbox Radar")
    args = parser.parse_args()

    configurar_logging(consola=args.consola)
    from core.updater import get_local_version
    version = get_local_version()
    log = logging.getLogger("inbox_radar")
    log.info("Inbox Radar %s", version)

    try:
        if args.desinstalar:
            ejecutar_desinstalacion()
        elif args.consola:
            return asyncio.run(ejecutar_consola())
        else:
            ejecutar_ventana(version)
    except KeyboardInterrupt:
        log.warning("Interrumpido por el usuario.")
    except Exception as e:
        log.exception("Error crítico")
        if not args.consola:
            try:
                from tkinter import messagebox
                messagebox.showerror("Inbox Radar", f"Error inesperado:\n{e}\n\nDetalles en {LOG_FILE}")
            except Exception:
                pass
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
