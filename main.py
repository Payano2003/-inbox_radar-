import asyncio
import csv
from pathlib import Path

from config.settings import (
    INPUT_FILE, DB_PATH, OUTPUT_DIR, REPORT_CSV, VIP_CSV,
    SEMAPHORE_LIMIT, VIP_PLATFORMS
)
from config.update_settings import AUTO_UPDATE
from core.database import DatabaseManager
from core.cleaner import limpiar_lista
from core.http_engine import HttpEngine
from core.updater import check_for_updates, perform_update, get_local_version
from platforms.gravatar_check import GravatarCheck

# Lista de plataformas a verificar (ampliar con Amazon, Temu, Shein, etc.)
PLATAFORMAS = [
    GravatarCheck(),
]


async def check_updates_at_startup():
    """Verifica si hay una nueva versión disponible al iniciar el programa."""
    if not AUTO_UPDATE:
        return False

    print(f"Versión actual: {get_local_version()}")
    print("Buscando actualizaciones...")

    remote_info = await check_for_updates()
    if remote_info:
        remote_version = remote_info.get("version", "desconocida")
        print(f"Nueva versión disponible: {remote_version}")
        print("Descargando actualización...")

        success = await perform_update(remote_info)
        if success:
            print("Actualización descargada. El programa se cerrará y se reiniciará automáticamente.")
            return True  # Señal para salir y dejar que el script .bat relance el programa
        else:
            print("No se pudo descargar la actualización. Continuando con la versión actual...")
    else:
        print("No hay actualizaciones disponibles.")

    return False


async def verificar_email(email, db, http_engine, semaphore):
    """Verifica un email en todas las plataformas usando un semáforo de concurrencia."""
    resultados = []
    async with semaphore:
        for plataforma in PLATAFORMAS:
            if db.email_ya_analizado(email, plataforma.nombre):
                continue
            resultado = await plataforma.check(email, http_engine)
            db.guardar_resultado(
                email,
                resultado["plataforma"],
                resultado["estado"],
                resultado["detalle"]
            )
            resultados.append(resultado)
    return resultados


async def main():
    # 1. Verificar actualizaciones automáticas al iniciar
    should_exit = await check_updates_at_startup()
    if should_exit:
        return

    # 2. Asegurar directorios de salida
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    Path(INPUT_FILE).parent.mkdir(parents=True, exist_ok=True)

    # 3. Leer y limpiar correos de entrada
    with open(INPUT_FILE, 'r', encoding='utf-8') as f:
        correos_raw = [line.strip() for line in f if line.strip()]

    correos = limpiar_lista(correos_raw)

    if not correos:
        print("No hay correos válidos para procesar.")
        return

    db = DatabaseManager(DB_PATH)
    http_engine = HttpEngine()
    semaphore = asyncio.Semaphore(SEMAPHORE_LIMIT)

    print(f"Procesando {len(correos)} correo(s) en {len(PLATAFORMAS)} plataforma(s)...")

    tareas = [verificar_email(email, db, http_engine, semaphore) for email in correos]
    resultados_por_email = await asyncio.gather(*tareas)

    # Aplanar lista de resultados
    todos_resultados = []
    for res in resultados_por_email:
        todos_resultados.extend(res)

    # Exportar reporte general CSV
    with open(REPORT_CSV, 'w', newline='', encoding='utf-8-sig') as f:
        writer = csv.DictWriter(f, fieldnames=["email", "plataforma", "estado", "detalle", "vip"])
        writer.writeheader()
        for r in todos_resultados:
            writer.writerow(r)

    # Exportar filtrados VIP (solo estado Confirmado de plataformas VIP)
    vip_resultados = [
        r for r in todos_resultados
        if r["vip"] and r["estado"] == "Confirmado"
    ]
    with open(VIP_CSV, 'w', newline='', encoding='utf-8-sig') as f:
        writer = csv.DictWriter(f, fieldnames=["email", "plataforma", "estado", "detalle", "vip"])
        writer.writeheader()
        for r in vip_resultados:
            writer.writerow(r)

    print(f"Reporte general exportado: {REPORT_CSV}")
    print(f"Filtrados VIP exportados: {VIP_CSV}")
    print(f"Total resultados: {len(todos_resultados)}")
    print(f"VIP confirmados: {len(vip_resultados)}")

    db.cerrar()


if __name__ == "__main__":
    asyncio.run(main())