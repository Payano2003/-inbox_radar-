"""
Lógica del análisis, independiente de la interfaz.

La usan la ventana (ui/) y el modo consola (main.py --consola). Las funciones
de progreso se llaman desde el hilo del bucle asyncio: la ventana las pasa a
su propio hilo con una cola.
"""
import asyncio
import csv
import logging
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from config.settings import (
    INPUT_FILE, OUTPUT_DIR, PROXIES_FILE, HIBP_API_KEY_FILE, SEMAPHORE_LIMIT,
)
from core.cleaner import limpiar_lista, filtrar_por_mx
from core.database import DatabaseManager
from core.http_engine import HttpEngine
from core.preferencias import Preferencias, PLANTILLA_HIBP, PLANTILLA_PROXIES
from platforms.base_platform import BasePlatform
from platforms.gravatar_check import GravatarCheck
from platforms.hibp_check import HibpCheck

logger = logging.getLogger(__name__)

CAMPOS_CSV = ["email", "plataforma", "estado", "detalle", "fecha_analisis", "vip"]

PLANTILLA_CORREOS = (
    "# Escribe un correo por linea. Las lineas que empiezan por # se ignoran.\n"
    "# usuario@example.com\n"
)


# ---------------------------------------------------------------- plataformas
def crear_plataformas(prefs: Optional[Preferencias] = None) -> List[BasePlatform]:
    """
    Todas las plataformas disponibles en el programa.

    Desactivadas en el código: amazon_check, facebook_check, tiktok_check,
    shein_check, temu_check y alibaba_check. Hacen un GET a la página de login
    y buscan frases en el HTML, pero esas páginas se generan con JavaScript y
    no dicen si una cuenta existe: daban resultados falsos (p. ej. Alibaba
    marcaba "Confirmado" cualquier correo). No las vuelvas a añadir sin
    comprobar antes que distinguen una cuenta que existe de una que no.
    """
    prefs = prefs or Preferencias.cargar()
    return [
        GravatarCheck(),
        HibpCheck(rpm=prefs.hibp_rpm),
    ]


def separar_activas(plataformas: Sequence[BasePlatform], prefs: Preferencias
                    ) -> Tuple[List[BasePlatform], List[Tuple[str, str]]]:
    """(activas, [(nombre, motivo), ...] de las omitidas)."""
    activas, omitidas = [], []
    for p in plataformas:
        if p.nombre in prefs.plataformas_desactivadas:
            omitidas.append((p.nombre, "desactivada en Ajustes"))
        elif (motivo := p.motivo_no_disponible()):
            omitidas.append((p.nombre, motivo))
        else:
            activas.append(p)
    return activas, omitidas


# ---------------------------------------------------------------- archivos
def preparar_carpetas() -> bool:
    """
    Crea config/, input/ y output/ junto al programa y las plantillas que
    falten. Devuelve True si se acaba de crear correos.txt (primer arranque).
    """
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    PROXIES_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not PROXIES_FILE.exists():
        PROXIES_FILE.write_text(PLANTILLA_PROXIES, encoding="utf-8")
    if not HIBP_API_KEY_FILE.exists():
        HIBP_API_KEY_FILE.write_text(PLANTILLA_HIBP, encoding="utf-8")
    INPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not INPUT_FILE.exists():
        INPUT_FILE.write_text(PLANTILLA_CORREOS, encoding="utf-8")
        return True
    return False


def leer_lineas(texto: str) -> List[str]:
    """Líneas útiles de un texto: sin vacías ni comentarios (#)."""
    return [l.strip() for l in texto.splitlines() if l.strip() and not l.lstrip().startswith("#")]


def leer_correos_guardados() -> str:
    """Correos de input/correos.txt, sin comentarios, para mostrarlos en la ventana."""
    try:
        return "\n".join(leer_lineas(INPUT_FILE.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return ""


def guardar_correos(texto: str):
    INPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    INPUT_FILE.write_text(PLANTILLA_CORREOS + "".join(l + "\n" for l in leer_lineas(texto)),
                          encoding="utf-8")


# ---------------------------------------------------------------- análisis
@dataclass
class Preparacion:
    correos: List[str]
    descartados_formato: int = 0          # duplicados o sintaxis no válida
    sin_mx: List[str] = field(default_factory=list)


async def preparar_correos(lineas: Sequence[str], validar_mx: bool) -> Preparacion:
    correos = limpiar_lista(lineas)
    prep = Preparacion(correos=correos, descartados_formato=len(lineas) - len(correos))
    if correos and validar_mx:
        prep.correos, prep.sin_mx = await filtrar_por_mx(correos)
    return prep


AlResultado = Callable[[dict], None]
AlProgreso = Callable[[int, int], None]


async def _verificar_email(email, plataformas, db, http_engine, semaforo,
                           al_resultado: Optional[AlResultado]):
    """Verifica un email en las plataformas que aún no tienen resultado final vigente."""
    async with semaforo:
        pendientes = [p for p in plataformas
                      if not db.email_ya_analizado(email, p.nombre, p.revalidar_dias)]
        if not pendientes:
            logger.debug("Saltando %s (ya analizado en todas las plataformas)", email)
            return

        resultados = await asyncio.gather(
            *(p.check(email, http_engine) for p in pendientes), return_exceptions=True
        )
        for plataforma, resultado in zip(pendientes, resultados):
            if isinstance(resultado, asyncio.CancelledError):
                raise resultado
            if isinstance(resultado, BaseException):
                logger.error("Excepción verificando %s en %s", email, plataforma.nombre,
                             exc_info=resultado)
                resultado = plataforma.resultado(email, "Pendiente", f"Excepción: {resultado}")
            db.guardar_resultado(
                email, resultado["plataforma"], resultado["estado"], resultado["detalle"],
                revalidable=plataforma.revalidar_dias is not None,
            )
            logger.info("%s | %s | %s | %s", email, resultado["plataforma"],
                        resultado["estado"], resultado["detalle"])
            if al_resultado:
                al_resultado(resultado)


async def analizar(correos: Sequence[str], plataformas: Sequence[BasePlatform],
                   db: DatabaseManager,
                   al_resultado: Optional[AlResultado] = None,
                   al_progreso: Optional[AlProgreso] = None):
    """Analiza los correos. Cancelable con task.cancel(): lo ya analizado queda guardado."""
    total, hechos = len(correos), 0
    if al_progreso:
        al_progreso(0, total)

    async def uno(email):
        nonlocal hechos
        await _verificar_email(email, plataformas, db, http_engine, semaforo, al_resultado)
        hechos += 1
        if al_progreso:
            al_progreso(hechos, total)

    async with HttpEngine() as http_engine:
        semaforo = asyncio.Semaphore(SEMAPHORE_LIMIT)
        await asyncio.gather(*(uno(e) for e in correos))


# ---------------------------------------------------------------- resultados
def _a_filas(registros, plataformas: Sequence[BasePlatform]) -> List[Dict]:
    vip = {p.nombre: p.vip for p in plataformas}
    return [dict(zip(CAMPOS_CSV, r), vip=vip.get(r[1], False)) for r in registros]


def filas_de_correos(db: DatabaseManager, correos: Sequence[str],
                     plataformas: Sequence[BasePlatform]) -> List[Dict]:
    """Último resultado de cada correo en cada plataforma (incluye ejecuciones anteriores)."""
    nombres = [p.nombre for p in plataformas]
    return _a_filas(db.obtener_resultados(correos, nombres), plataformas)


def historial(db: DatabaseManager, plataformas: Sequence[BasePlatform]) -> List[Dict]:
    """Todo el historial de las plataformas actuales, lo más reciente primero."""
    nombres = {p.nombre for p in plataformas}
    return _a_filas([r for r in db.obtener_historial() if r[1] in nombres], plataformas)


def exportar_csv(ruta, filas: Sequence[Dict]):
    with open(ruta, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=CAMPOS_CSV)
        writer.writeheader()
        writer.writerows(filas)


def solo_vip(filas: Sequence[Dict]) -> List[Dict]:
    return [f for f in filas if f["vip"] and f["estado"] == "Confirmado"]
