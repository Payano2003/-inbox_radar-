"""
Verificación de la firma Authenticode de un .exe descargado.

Se acepta un archivo solo si:
1. Windows (WinVerifyTrust) confirma que la firma es criptográficamente
   válida y que el archivo no se ha modificado. Con un certificado
   autofirmado el resultado esperado es CERT_E_UNTRUSTEDROOT ("raíz no
   confiable"): significa que la firma y el contenido son correctos y que
   solo falla la confianza en la raíz, que suplimos con el punto 2. Cualquier
   otro error (contenido alterado, firma corrupta, sin firma) se rechaza.
2. La huella SHA-1 del certificado firmante está en la lista fijada en
   config/update_settings.py (SIGNING_CERT_THUMBPRINTS).
"""
import ctypes
import logging
import os
import subprocess
import sys
from ctypes import wintypes
from typing import Iterable, Optional

logger = logging.getLogger(__name__)

ERROR_SUCCESS = 0
CERT_E_UNTRUSTEDROOT = 0x800B0109
RESULTADOS_ACEPTADOS = {ERROR_SUCCESS, CERT_E_UNTRUSTEDROOT}

WTD_UI_NONE = 2
WTD_REVOKE_NONE = 0
WTD_CHOICE_FILE = 1
WTD_STATEACTION_VERIFY = 1
WTD_STATEACTION_CLOSE = 2
WTD_CACHE_ONLY_URL_RETRIEVAL = 0x1000  # sin consultas de red durante la verificación


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]


# WINTRUST_ACTION_GENERIC_VERIFY_V2 {00AAC56B-CD44-11d0-8CC2-00C04FC295EE}
WINTRUST_ACTION_GENERIC_VERIFY_V2 = GUID(
    0x00AAC56B, 0xCD44, 0x11D0,
    (ctypes.c_ubyte * 8)(0x8C, 0xC2, 0x00, 0xC0, 0x4F, 0xC2, 0x95, 0xEE),
)


class WINTRUST_FILE_INFO(ctypes.Structure):
    _fields_ = [("cbStruct", wintypes.DWORD),
                ("pcwszFilePath", wintypes.LPCWSTR),
                ("hFile", wintypes.HANDLE),
                ("pgKnownSubject", ctypes.POINTER(GUID))]


class WINTRUST_DATA(ctypes.Structure):
    _fields_ = [("cbStruct", wintypes.DWORD),
                ("pPolicyCallbackData", ctypes.c_void_p),
                ("pSIPClientData", ctypes.c_void_p),
                ("dwUIChoice", wintypes.DWORD),
                ("fdwRevocationChecks", wintypes.DWORD),
                ("dwUnionChoice", wintypes.DWORD),
                ("pFile", ctypes.POINTER(WINTRUST_FILE_INFO)),
                ("dwStateAction", wintypes.DWORD),
                ("hWVTStateData", wintypes.HANDLE),
                ("pwszURLReference", wintypes.LPWSTR),
                ("dwProvFlags", wintypes.DWORD),
                ("dwUIContext", wintypes.DWORD),
                ("pSignatureSettings", ctypes.c_void_p)]


def resultado_winverifytrust(ruta: str) -> int:
    """Código devuelto por WinVerifyTrust para el archivo (como entero sin signo)."""
    wintrust = ctypes.WinDLL("wintrust")
    wintrust.WinVerifyTrust.argtypes = [wintypes.HWND, ctypes.POINTER(GUID),
                                        ctypes.POINTER(WINTRUST_DATA)]
    wintrust.WinVerifyTrust.restype = wintypes.LONG

    info = WINTRUST_FILE_INFO(ctypes.sizeof(WINTRUST_FILE_INFO), ruta, None, None)
    datos = WINTRUST_DATA()
    datos.cbStruct = ctypes.sizeof(WINTRUST_DATA)
    datos.dwUIChoice = WTD_UI_NONE
    datos.fdwRevocationChecks = WTD_REVOKE_NONE
    datos.dwUnionChoice = WTD_CHOICE_FILE
    datos.pFile = ctypes.pointer(info)
    datos.dwStateAction = WTD_STATEACTION_VERIFY
    datos.dwProvFlags = WTD_CACHE_ONLY_URL_RETRIEVAL

    accion = GUID.from_buffer_copy(WINTRUST_ACTION_GENERIC_VERIFY_V2)
    try:
        res = wintrust.WinVerifyTrust(None, ctypes.byref(accion), ctypes.byref(datos))
    finally:
        datos.dwStateAction = WTD_STATEACTION_CLOSE
        wintrust.WinVerifyTrust(None, ctypes.byref(accion), ctypes.byref(datos))
    return res & 0xFFFFFFFF


def huella_firmante(ruta: str) -> Optional[str]:
    """Huella SHA-1 (hex, mayúsculas) del certificado que firmó el archivo."""
    comando = ("$s = Get-AuthenticodeSignature -LiteralPath $env:IR_ARCHIVO; "
               "if ($s.SignerCertificate) { $s.SignerCertificate.Thumbprint }")
    try:
        salida = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", comando],
            env={**os.environ, "IR_ARCHIVO": ruta},  # ruta por entorno: sin problemas de comillas
            capture_output=True, text=True, timeout=60,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        logger.error("No se pudo leer el certificado firmante: %s", e)
        return None
    huella = salida.stdout.strip().upper()
    return huella or None


def firma_valida(ruta: str, huellas_permitidas: Iterable[str]) -> bool:
    """True si el archivo está firmado, sin modificar, por un certificado permitido."""
    if sys.platform != "win32":
        return False
    permitidas = {h.replace(" ", "").upper() for h in huellas_permitidas if h}
    if not permitidas:
        logger.error("No hay huellas de certificado configuradas: no se acepta ninguna firma.")
        return False

    codigo = resultado_winverifytrust(ruta)
    if codigo not in RESULTADOS_ACEPTADOS:
        logger.error("Firma no válida (WinVerifyTrust 0x%08X).", codigo)
        return False

    huella = huella_firmante(ruta)
    if huella not in permitidas:
        logger.error("Firmado por un certificado no autorizado (%s).", huella or "desconocido")
        return False
    return True
