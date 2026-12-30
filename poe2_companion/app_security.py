"""
Utilidades de seguridad, instancia única y mantenimiento ligero de PoE 2 Companion.
- SingleInstanceGuard: evita abrir dos copias simultáneas (Win32 Mutex + IPC QLocalServer).
- Validación de URLs seguras (open_safe_url / is_safe_http_url).
- Redacción de credenciales POESESSID en logs (sanitize_sensitive_text).
- Lectura HTTP acotada con soporte gzip y descompresión zlib segura.
- Rotación/purga automática de logs en data/.
"""
from __future__ import annotations

import ctypes
import re
import sys
import time
import urllib.parse
import webbrowser
import zlib
from pathlib import Path
from typing import Callable, Optional

ALLOWED_CAPTURE_HOSTS: tuple[str, ...] = (
    "mobalytics.gg",
    "maxroll.gg",
    "poe.ninja",
    "pobb.in",
    "pathofexile.com",
)

_SENSITIVE_COOKIE_RE = re.compile(r"(POESESSID\s*[=:]\s*)([^\s;&\"'<>]+)", re.IGNORECASE)
_SENSITIVE_JSON_RE = re.compile(r'("poesessid(?:_protected)?"\s*:\s*")([^"]*)(")', re.IGNORECASE)
_ERROR_ALREADY_EXISTS = 183


def is_safe_http_url(
    url: str,
    *,
    https_only: bool = False,
    allowed_hosts: Optional[tuple[str, ...]] = None,
) -> bool:
    """Valida que una URL sea HTTP/HTTPS (o solo HTTPS) y opcionalmente de un dominio permitido."""
    raw = str(url or "").strip()
    if not raw or any(ch in raw for ch in ("\r", "\n", "\x00")):
        return False
    try:
        parsed = urllib.parse.urlparse(raw)
    except Exception:
        return False
    allowed_schemes = {"https"} if https_only else {"http", "https"}
    if (parsed.scheme or "").lower() not in allowed_schemes:
        return False
    host = (parsed.hostname or "").strip().lower()
    if not parsed.netloc or not host:
        return False
    if allowed_hosts:
        ok_host = any(host == h.lower() or host.endswith("." + h.lower()) for h in allowed_hosts)
        if not ok_host:
            return False
    return True


def open_safe_url(url: str) -> bool:
    """Abre solo URLs HTTP/HTTPS válidas en el navegador del sistema."""
    raw = str(url or "").strip()
    if not is_safe_http_url(raw):
        return False
    try:
        webbrowser.open(raw)
        return True
    except Exception:
        return False


def sanitize_sensitive_text(text: str) -> str:
    """Oculta valores de POESESSID en logs, tracebacks o mensajes de error."""
    if not text:
        return ""
    out = _SENSITIVE_COOKIE_RE.sub(r"\1[REDACTED]", str(text))
    out = _SENSITIVE_JSON_RE.sub(r"\1[REDACTED]\3", out)
    return out


def safe_zlib_decompress(data: bytes, max_bytes: int = 5 * 1024 * 1024) -> bytes:
    """Descomprime datos zlib imponiendo un tope estricto de bytes descomprimidos."""
    if max_bytes <= 0:
        raise ValueError("max_bytes debe ser positivo.")
    dec = zlib.decompressobj()
    out = dec.decompress(data, max_bytes + 1)
    if len(out) > max_bytes or dec.unconsumed_tail:
        raise ValueError("Payload comprimido demasiado grande.")
    if not dec.eof:
        tail = dec.flush(max_bytes + 1 - len(out))
        if len(out) + len(tail) > max_bytes:
            raise ValueError("Payload comprimido demasiado grande.")
        out += tail
    return out


def safe_gzip_decompress(data: bytes, max_bytes: int = 15 * 1024 * 1024) -> bytes:
    """Descomprime bytes gzip imponiendo un tope estricto de salida."""
    if max_bytes <= 0:
        raise ValueError("max_bytes debe ser positivo.")
    dec = zlib.decompressobj(16 + zlib.MAX_WBITS)
    out = dec.decompress(data, max_bytes + 1)
    if len(out) > max_bytes or dec.unconsumed_tail:
        raise ValueError("Respuesta gzip demasiado grande.")
    if not dec.eof:
        tail = dec.flush(max_bytes + 1 - len(out))
        if len(out) + len(tail) > max_bytes:
            raise ValueError("Respuesta gzip demasiado grande.")
        out += tail
    return out


def read_bounded_http_response(
    resp,
    max_bytes: int = 15 * 1024 * 1024,
    chunk_size: int = 65536,
) -> bytes:
    """Lee una respuesta HTTP con tope de memoria y soporte transparente de Content-Encoding: gzip."""
    if max_bytes <= 0:
        raise ValueError("max_bytes debe ser positivo.")
    buf = bytearray()
    try:
        while True:
            chunk = resp.read(chunk_size)
            if not chunk:
                break
            if len(buf) + len(chunk) > max_bytes:
                raise ValueError("Respuesta HTTP excede el límite de tamaño permitido.")
            buf.extend(chunk)
    except TypeError:
        # Compatibilidad con mocks de tests cuya función read() no acepta tamaño posicional.
        chunk = resp.read()
        if chunk:
            if len(chunk) > max_bytes:
                raise ValueError("Respuesta HTTP excede el límite de tamaño permitido.")
            buf.extend(chunk)

    raw = bytes(buf)
    headers = getattr(resp, "headers", None)
    enc = ""
    if headers is not None:
        try:
            enc = str(headers.get("Content-Encoding") or headers.get("content-encoding") or "").lower()
        except Exception:
            enc = ""
    if "gzip" in enc or (len(raw) >= 2 and raw[0] == 0x1F and raw[1] == 0x8B):
        try:
            raw = safe_gzip_decompress(raw, max_bytes=max_bytes)
        except zlib.error:
            # Si no era realmente gzip válido pero el servidor marcó header erróneo, devolver bytes acotados.
            if raw[0:2] == b"\x1f\x8b":
                raise
    return raw


def rotate_and_prune_logs(
    data_dir: Path,
    *,
    max_update_lines: int = 500,
    max_capture_age_days: int = 14,
) -> int:
    """Recorta update.log y purga logs viejos de captura en data/."""
    d = Path(data_dir)
    if not d.is_dir():
        return 0
    touched = 0

    upd_log = d / "update.log"
    if upd_log.is_file():
        try:
            lines = upd_log.read_text(encoding="utf-8", errors="ignore").splitlines()
            if len(lines) > max_update_lines:
                upd_log.write_text("\n".join(lines[-max_update_lines:]) + "\n", encoding="utf-8")
                touched += 1
        except OSError:
            pass

    cutoff = time.time() - (max(1, int(max_capture_age_days)) * 86400.0)
    scan_dirs = [d]
    logs_sub = d / "logs"
    if logs_sub.is_dir():
        scan_dirs.append(logs_sub)
    for base in scan_dirs:
        for pattern in ("mobalytics_import_*.log", "mobalytics_import_*_error_*.json"):
            for fp in base.glob(pattern):
                try:
                    if fp.is_file() and fp.stat().st_mtime < cutoff:
                        fp.unlink(missing_ok=True)
                        touched += 1
                except OSError:
                    pass
    return touched


class SingleInstanceGuard:
    """Garantiza una única instancia activa y permite restaurar la ventana existente vía IPC local."""

    def __init__(self, app_key: str = "PoE2Companion_SingleInstance_v1") -> None:
        self.app_key = re.sub(r"[^A-Za-z0-9_.-]", "_", str(app_key or "PoE2Companion_SingleInstance_v1"))
        self._mutex_handle: Optional[int] = None
        self._server = None
        self._client_sock = None
        self._activate_cb: Optional[Callable[[], None]] = None

    def set_activate_callback(self, cb: Optional[Callable[[], None]]) -> None:
        self._activate_cb = cb

    def _notify_existing_instance(self, timeout_ms: int = 400) -> bool:
        try:
            from PySide6.QtCore import QCoreApplication
            from PySide6.QtNetwork import QLocalSocket

            sock = QLocalSocket()
            sock.connectToServer(self.app_key)
            if not sock.waitForConnected(timeout_ms):
                return False
            sock.write(b"SHOW\n")
            sock.flush()
            sock.waitForBytesWritten(timeout_ms)
            # Mantener vivo el socket para que Qt no aborte el pipe antes de entregar los bytes
            self._client_sock = sock
            inst = QCoreApplication.instance()
            if inst is not None:
                inst.processEvents()
            return True
        except Exception:
            return False

    def _on_new_ipc_connection(self) -> None:
        srv = self._server
        if srv is None:
            return
        while srv.hasPendingConnections():
            conn = srv.nextPendingConnection()
            if conn is None:
                continue
            state = {"done": False}
            buf = bytearray()

            def _finish(sock_obj=None) -> None:
                if state["done"]:
                    return
                target = sock_obj if sock_obj is not None else conn
                try:
                    data = bytes(target.readAll())
                    if data:
                        buf.extend(data)
                except Exception:
                    pass
                txt = bytes(buf).decode("utf-8", errors="ignore").strip().upper()
                if "SHOW" in txt:
                    state["done"] = True
                    if self._activate_cb is not None:
                        self._activate_cb()
                    try:
                        target.disconnectFromServer()
                        target.deleteLater()
                    except Exception:
                        pass

            def _on_ready() -> None:
                _finish(conn)

            def _on_disconn() -> None:
                _finish(conn)
                state["done"] = True
                try:
                    conn.deleteLater()
                except Exception:
                    pass

            conn.readyRead.connect(_on_ready)
            conn.disconnected.connect(_on_disconn)
            if conn.bytesAvailable() > 0:
                _on_ready()

    def try_acquire(self, on_activate: Optional[Callable[[], None]] = None) -> bool:
        """Devuelve True si somos la instancia principal; False si ya hay otra abierta (envía señal SHOW)."""
        if on_activate is not None:
            self._activate_cb = on_activate

        if sys.platform == "win32":
            kernel32 = ctypes.windll.kernel32
            mutex_name = f"Local\\{self.app_key}"
            handle = kernel32.CreateMutexW(None, False, mutex_name)
            err = kernel32.GetLastError()
            if handle and err == _ERROR_ALREADY_EXISTS:
                kernel32.CloseHandle(handle)
                self._notify_existing_instance()
                return False
            if handle:
                self._mutex_handle = int(handle)
        else:
            if self._notify_existing_instance(timeout_ms=250):
                return False

        try:
            from PySide6.QtNetwork import QLocalServer

            srv = QLocalServer()
            QLocalServer.removeServer(self.app_key)
            srv.newConnection.connect(self._on_new_ipc_connection)
            if srv.listen(self.app_key):
                self._server = srv
        except Exception:
            self._server = None
        return True

    def release(self) -> None:
        """Libera el socket cliente, el servidor IPC local y el mutex Win32."""
        csock = self._client_sock
        self._client_sock = None
        if csock is not None:
            try:
                csock.disconnectFromServer()
                csock.deleteLater()
            except Exception:
                pass
        srv = self._server
        self._server = None
        if srv is not None:
            try:
                srv.close()
                srv.deleteLater()
            except Exception:
                pass
            try:
                from PySide6.QtNetwork import QLocalServer

                QLocalServer.removeServer(self.app_key)
            except Exception:
                pass

        if self._mutex_handle is not None and sys.platform == "win32":
            try:
                ctypes.windll.kernel32.CloseHandle(self._mutex_handle)
            except Exception:
                pass
            self._mutex_handle = None
