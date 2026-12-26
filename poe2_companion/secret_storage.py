"""Almacenamiento cifrado del POESESSID usando DPAPI de Windows.

El token se cifra para el usuario actual de Windows, de modo que un
`settings.json` copiado a otro equipo o usuario no pueda revelarlo. Si DPAPI
no está disponible, las funciones devuelven una cadena vacía y la app guarda
el token solo en memoria durante la sesión.
"""
from __future__ import annotations

import base64
import ctypes
import os
from ctypes import POINTER, c_void_p, wintypes
from typing import Optional

_PREFIX = "dpapi-v1:"
_ENTROPY = b"PoE2Companion:POESESSID:v1"
_DESCRIPTION = "PoE 2 Companion - POESESSID"


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", POINTER(wintypes.BYTE)),
    ]


def _load_crypt32():
    if os.name != "nt":
        return None
    try:
        crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    except OSError:
        return None

    crypt32.CryptProtectData.argtypes = [
        POINTER(_DATA_BLOB),          # pDataIn
        wintypes.LPCWSTR,             # szDataDescr
        POINTER(_DATA_BLOB),          # pOptionalEntropy
        wintypes.HANDLE,              # pvReserved
        c_void_p,                     # pPromptStruct
        wintypes.DWORD,               # dwFlags
        POINTER(_DATA_BLOB),          # pDataOut
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    crypt32.CryptUnprotectData.argtypes = [
        POINTER(_DATA_BLOB),          # pDataIn
        c_void_p,                     # ppszDataDescr
        POINTER(_DATA_BLOB),          # pOptionalEntropy
        wintypes.HANDLE,              # pvReserved
        c_void_p,                     # pPromptStruct
        wintypes.DWORD,               # dwFlags
        POINTER(_DATA_BLOB),          # pDataOut
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.LocalFree.argtypes = [c_void_p]
    kernel32.LocalFree.restype = c_void_p
    crypt32.LocalFree = kernel32.LocalFree
    return crypt32


def _to_blob(data: bytes) -> _DATA_BLOB:
    buffer = ctypes.create_string_buffer(data)
    blob = _DATA_BLOB(len(data), ctypes.cast(buffer, POINTER(wintypes.BYTE)))
    blob._buffer = buffer  # Mantiene viva la memoria mientras dure la llamada a DPAPI.
    return blob


def _read_and_free(crypt32, blob: _DATA_BLOB) -> bytes:
    try:
        if not blob.pbData or blob.cbData == 0:
            return b""
        return ctypes.string_at(blob.pbData, blob.cbData)
    finally:
        if blob.pbData:
            crypt32.LocalFree(c_void_p(ctypes.cast(blob.pbData, c_void_p).value))


def protect_secret(value: str) -> str:
    """Devuelve un blob DPAPI cifrado en base64, o '' si no se puede cifrar."""
    if not value:
        return ""
    crypt32 = _load_crypt32()
    if crypt32 is None:
        return ""

    raw = value.encode("utf-8")
    blob_in = _to_blob(raw)
    entropy = _to_blob(_ENTROPY)
    blob_out = _DATA_BLOB()
    ok = crypt32.CryptProtectData(
        ctypes.byref(blob_in),
        _DESCRIPTION,
        ctypes.byref(entropy),
        None,
        None,
        0x1,
        ctypes.byref(blob_out),
    )
    if not ok:
        return ""
    try:
        encrypted = _read_and_free(crypt32, blob_out)
    except Exception:
        return ""
    return _PREFIX + base64.b64encode(encrypted).decode("ascii")


def unprotect_secret(blob: str) -> str:
    """Descifra un blob generado por :func:`protect_secret`.

    Devuelve '' si el valor no es un blob DPAPI válido o no puede descifrarse.
    """
    if not blob or not blob.startswith(_PREFIX):
        return ""
    crypt32 = _load_crypt32()
    if crypt32 is None:
        return ""

    try:
        encrypted = base64.b64decode(blob[len(_PREFIX):], validate=True)
    except Exception:
        return ""
    if not encrypted:
        return ""

    blob_in = _to_blob(encrypted)
    entropy = _to_blob(_ENTROPY)
    blob_out = _DATA_BLOB()
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(blob_in),
        None,
        ctypes.byref(entropy),
        None,
        None,
        0x1,
        ctypes.byref(blob_out),
    )
    if not ok:
        return ""
    try:
        decrypted = _read_and_free(crypt32, blob_out)
    except Exception:
        return ""
    return decrypted.decode("utf-8", errors="ignore")


def is_protected_blob(value: Optional[str]) -> bool:
    return bool(value and value.startswith(_PREFIX))
