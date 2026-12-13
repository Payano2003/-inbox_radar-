"""
Genera assets/inbox_radar.ico (radar verde sobre fondo oscuro) sin dependencias.

Uso: python tools/generar_icono.py
"""
import math
import struct
import zlib
from pathlib import Path

TAMANOS = [16, 24, 32, 48, 64, 128, 256]
SUPER = 4  # supermuestreo para suavizar bordes

FONDO = (15, 23, 42)       # azul muy oscuro
VERDE = (34, 197, 94)
VERDE_CLARO = (134, 239, 172)


def mezclar(base, color, alfa):
    return tuple(round(b + (c - b) * alfa) for b, c in zip(base, color))


def pixel(x, y):
    """Color RGBA en coordenadas normalizadas [-1, 1] (y hacia abajo)."""
    # Cuadrado redondeado
    r_esq, lim = 0.38, 1.0
    ax, ay = abs(x), abs(y)
    if ax > lim or ay > lim:
        return (0, 0, 0, 0)
    if ax > lim - r_esq and ay > lim - r_esq:
        if math.hypot(ax - (lim - r_esq), ay - (lim - r_esq)) > r_esq:
            return (0, 0, 0, 0)

    color = FONDO
    d = math.hypot(x, y)
    ang = math.atan2(-y, x)  # 0 = derecha, sentido antihorario

    # Barrido: cuña con degradado detrás de la línea a 45°
    if d < 0.78:
        linea = math.radians(45)
        detras = (linea - ang) % (2 * math.pi)
        if detras < math.radians(80):
            color = mezclar(color, VERDE, 0.55 * (1 - detras / math.radians(80)))

    # Anillos
    for r in (0.28, 0.53, 0.78):
        if abs(d - r) < 0.035:
            color = mezclar(color, VERDE, 0.9)
    # Cruz
    if d < 0.78 and (abs(x) < 0.02 or abs(y) < 0.02):
        color = mezclar(color, VERDE, 0.35)
    # Línea del barrido
    if d < 0.78:
        px, py = math.cos(math.radians(45)), -math.sin(math.radians(45))
        proy = x * px + y * py
        if 0 < proy and abs(x * py - y * px) < 0.03:
            color = mezclar(color, VERDE_CLARO, 0.95)
    # "Eco" detectado (un correo encontrado)
    if math.hypot(x - 0.30, y + 0.12) < 0.09:
        color = VERDE_CLARO
    if math.hypot(x + 0.38, y - 0.30) < 0.06:
        color = mezclar(color, VERDE, 0.8)
    return (*color, 255)


def imagen(tam):
    filas = []
    n = tam * SUPER
    for py in range(tam):
        fila = bytearray([0])  # filtro PNG "None"
        for px in range(tam):
            acc = [0, 0, 0, 0]
            for sy in range(SUPER):
                for sx in range(SUPER):
                    x = ((px * SUPER + sx + 0.5) / n) * 2 - 1
                    y = ((py * SUPER + sy + 0.5) / n) * 2 - 1
                    r, g, b, a = pixel(x, y)
                    acc[0] += r * a; acc[1] += g * a; acc[2] += b * a; acc[3] += a
            a = acc[3]
            muestras = SUPER * SUPER
            fila += bytes((round(acc[0] / a), round(acc[1] / a), round(acc[2] / a), round(a / muestras))
                          if a else (0, 0, 0, 0))
        filas.append(bytes(fila))
    return png(tam, b"".join(filas))


def png(tam, crudo):
    def trozo(tipo, datos):
        return struct.pack(">I", len(datos)) + tipo + datos + struct.pack(">I", zlib.crc32(tipo + datos))
    cab = struct.pack(">IIBBBBB", tam, tam, 8, 6, 0, 0, 0)  # 8 bits, RGBA
    return (b"\x89PNG\r\n\x1a\n" + trozo(b"IHDR", cab)
            + trozo(b"IDAT", zlib.compress(crudo, 9)) + trozo(b"IEND", b""))


def ico(imagenes):
    cab = struct.pack("<HHH", 0, 1, len(imagenes))
    dirs, datos = b"", b""
    desp = 6 + 16 * len(imagenes)
    for tam, img in imagenes:
        lado = 0 if tam >= 256 else tam
        dirs += struct.pack("<BBBBHHII", lado, lado, 0, 0, 1, 32, len(img), desp + len(datos))
        datos += img
    return cab + dirs + datos


if __name__ == "__main__":
    raiz = Path(__file__).resolve().parent.parent
    destino = raiz / "assets" / "inbox_radar.ico"
    destino.parent.mkdir(exist_ok=True)
    imgs = [(t, imagen(t)) for t in TAMANOS]
    destino.write_bytes(ico(imgs))
    (raiz / "assets" / "inbox_radar.png").write_bytes(dict(imgs)[256])
    print(f"Icono generado: {destino}")
