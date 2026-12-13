# Configuración de la autoactualización.
# Las versiones se publican como GitHub Releases (ver .github/workflows/release.yml).
# El repositorio tiene que ser público para que el .exe pueda consultar las Releases.

GITHUB_USER = "Payano2003"
GITHUB_REPO = "-inbox_radar-"

LATEST_RELEASE_API = f"https://api.github.com/repos/{GITHUB_USER}/{GITHUB_REPO}/releases/latest"

EXE_NAME = "inbox_radar.exe"
CHECKSUM_NAME = EXE_NAME + ".sha256"

# Huellas SHA-1 de los certificados con los que se firman las versiones.
# El actualizador rechaza cualquier .exe que no esté firmado por uno de ellos.
# Para cambiar de certificado: publica una versión firmada con el VIEJO que
# ya incluya la huella del NUEVO, y quita la vieja en una versión posterior.
SIGNING_CERT_THUMBPRINTS = [
    "FB86DCDAD8238F3A0D0C717B9D22B5174065BAFE",  # CN=Inbox Radar (autofirmado, válido hasta 2031-12)
]

AUTO_UPDATE = True  # Pon False para desactivar la actualización automática
