import asyncio
import csv
import logging
import sys

from config.settings import (
    INPUT_FILE, DB_PATH, OUTPUT_DIR, REPORT_CSV, VIP_CSV,
    SEMAPHORE_LIMIT, PROXIES_FILE, LOG_FILE, IS_FROZEN, VALIDATE_MX
)
from config.update_settings import AUTO_UPDATE
from core.database import DatabaseManager
from core.cleaner import limpiar_lista, filtrar_por_mx
from core.http_engine import HttpEngine
from core.updater import check_for_updates, perform_update, get_local_version
from platforms.gravatar_check import GravatarCheck

# Configuración de logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
    ],
)
logger = logging.getLogger("inbox_radar")

# Lista de plataformas a verificar.
#
# Desactivadas: amazon_check, facebook_check, tiktok_check, shein_check,
# temu_check y alibaba_check. Hacen un GET a la página de login y buscan
# frases en el HTML, pero esas páginas se generan con JavaScript y no dicen
# si una cuenta existe: daban resultados falsos (p. ej. Alibaba marcaba
# "Confirmado" cualquier correo, también usuario1@example.com) que además
# quedaban guardados para siempre como estado final en historial.db.
# No las vuelvas a añadir sin comprobar antes que distinguen una cuenta que
# existe de una que no.
PLATAFORMAS = [
    GravatarCheck(),
]


PLANTILLA_CORREOS = """# Escribe un correo por linea. Las lineas que empiezan por # se ignoran.
# usuario@example.com
"""

PLANTILLA_PROXIES = """# Formato: ip:puerto:usuario:contrasena  o  ip:puerto
# 123.45.67.89:8080:usuario:contrasena
# 98.76.54.32:3128
"""


def preparar_carpetas() -> bool:
    """
    Crea config/, input/ y output/ junto al programa y las plantillas que
    falten. Devuelve True si se acaba de crear correos.txt (primer arranque).
    """
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    PROXIES_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not PROXIES_FILE.exists():
        PROXIES_FILE.write_text(PLANTILLA_PROXIES, encoding="utf-8")

    INPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not INPUT_FILE.exists():
        INPUT_FILE.write_text(PLANTILLA_CORREOS, encoding="utf-8")
        return True
    return False


async def check_updates_at_startup():
    """Verifica si hay una nueva versión disponible al iniciar el programa."""
    if not AUTO_UPDATE:
        return False

    logger.info("Versión actual: %s", get_local_version())
    logger.info("Buscando actualizaciones...")

    remote_info = await check_for_updates()
    if remote_info:
        remote_version = remote_info.get("version", "desconocida")
        logger.info("Nueva versión disponible: %s", remote_version)
        logger.info("Descargando actualización...")

        success = await perform_update(remote_info)
        if success:
            logger.info(
                "Actualización verificada. El programa se cerrará y se reiniciará automáticamente."
            )
            return True  # Señal para salir y dejar que el script .bat relance el programa
        else:
            logger.warning(
                "No se pudo descargar la actualización. Continuando con la versión actual..."
            )
    else:
        logger.info("No hay actualizaciones disponibles.")

    return False


async def verificar_email(email, db, http_engine, semaphore):
    """Verifica un email en las plataformas que aún no tienen resultado final."""
    async with semaphore:
        pendientes = [p for p in PLATAFORMAS if not db.email_ya_analizado(email, p.nombre)]
        if not pendientes:
            logger.debug("Saltando %s (ya analizado en todas las plataformas)", email)
            return

        resultados = await asyncio.gather(
            *(p.check(email, http_engine) for p in pendientes), return_exceptions=True
        )
        for plataforma, resultado in zip(pendientes, resultados):
            if isinstance(resultado, BaseException):
                logger.error("Excepción verificando %s en %s", email, plataforma.nombre,
                             exc_info=resultado)
                resultado = plataforma.resultado(email, "Pendiente", f"Excepción: {resultado}")
            db.guardar_resultado(
                email, resultado["plataforma"], resultado["estado"], resultado["detalle"]
            )
            logger.info("%s | %s | %s | %s", email, resultado["plataforma"],
                        resultado["estado"], resultado["detalle"])


CAMPOS_CSV = ["email", "plataforma", "estado", "detalle", "fecha_analisis", "vip"]


def exportar_csv(ruta, filas):
    with open(ruta, 'w', newline='', encoding='utf-8-sig') as f:
        writer = csv.DictWriter(f, fieldnames=CAMPOS_CSV)
        writer.writeheader()
        writer.writerows(filas)


async def main():
    # 1. Verificar actualizaciones automáticas al iniciar
    if await check_updates_at_startup():
        return "actualizando"

    # 2. Crear carpetas y plantillas junto al programa
    if preparar_carpetas():
        logger.info("Primer arranque: se ha creado %s", INPUT_FILE)
        logger.info("Escribe en él los correos a analizar (uno por línea) y vuelve a ejecutar.")
        return None

    # 3. Leer, limpiar y validar correos de entrada
    with open(INPUT_FILE, 'r', encoding='utf-8') as f:
        lineas = [l.strip() for l in f if l.strip() and not l.lstrip().startswith("#")]

    correos = limpiar_lista(lineas)
    if len(correos) < len(lineas):
        logger.info("Descartadas %d línea(s) duplicadas o con formato no válido.",
                    len(lineas) - len(correos))

    if correos and VALIDATE_MX:
        correos, sin_mx = await filtrar_por_mx(correos)
        if sin_mx:
            logger.info("Descartados %d correo(s) cuyo dominio no recibe correo: %s",
                        len(sin_mx), ", ".join(sin_mx[:5]) + (" ..." if len(sin_mx) > 5 else ""))

    if not correos:
        logger.warning("No hay correos válidos para procesar.")
        return None

    logger.info("Procesando %d correo(s) en %d plataforma(s)...", len(correos), len(PLATAFORMAS))

    # 4. Verificar
    db = DatabaseManager(DB_PATH)
    async with HttpEngine() as http_engine:
        semaphore = asyncio.Semaphore(SEMAPHORE_LIMIT)
        await asyncio.gather(*(verificar_email(e, db, http_engine, semaphore) for e in correos))

    # 5. Exportar desde la BD: incluye lo analizado en ejecuciones anteriores
    #    para los correos de esta lista, no solo lo nuevo.
    vip_por_nombre = {p.nombre: p.vip for p in PLATAFORMAS}
    filas = [
        dict(zip(CAMPOS_CSV, fila), vip=vip_por_nombre[fila[1]])
        for fila in db.obtener_resultados(correos, vip_por_nombre)
    ]
    vip = [f for f in filas if f["vip"] and f["estado"] == "Confirmado"]

    exportar_csv(REPORT_CSV, filas)
    exportar_csv(VIP_CSV, vip)

    logger.info("Reporte general exportado: %s", REPORT_CSV)
    logger.info("Filtrados VIP exportados: %s", VIP_CSV)
    logger.info("Total resultados: %d | VIP confirmados: %d", len(filas), len(vip))
    return None


if __name__ == "__main__":
    estado = None
    try:
        estado = asyncio.run(main())
    except KeyboardInterrupt:
        logger.warning("Programa interrumpido por el usuario.")
    except Exception as e:
        logger.exception("Error crítico: %s", e)
        print(f"\nERROR CRÍTICO: {e}")
    finally:
        # Mantener la consola abierta al hacer doble clic en el .exe, salvo si
        # se está actualizando: el .bat necesita que el proceso termine ya.
        if estado != "actualizando" and IS_FROZEN:
            try:
                input("\nPresiona Enter para salir...")
            except (EOFError, RuntimeError):
                pass