"""
Detector visual pasivo de mejoras de equipo en pantalla (100% legal y seguro para GGG ToS):
- NO lee memoria de Path of Exile 2 (sin ReadProcessMemory) ni intercepta paquetes.
- NO envía pulsaciones automáticas al juego mientras mueves el ratón.
- Únicamente cuando Path of Exile 2 está en primer plano y dejas el cursor quieto ~550ms sobre
  un objeto de tu inventario/botín, toma una captura pasiva del recuadro del tooltip en pantalla
  y la lee en ~45ms usando el motor OCR nativo de Windows 10/11 (Windows.Media.Ocr).
"""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import tempfile
import threading
from ctypes import wintypes
from typing import Callable, Optional

from PySide6.QtCore import QObject, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QGuiApplication

from .hotkeys import is_poe2_foreground
from .runtime_checks import get_powershell_exe, is_windows, probe_windows_ocr

CREATE_NO_WINDOW = 0x08000000

_PS_WINRT_OCR_SERVER = r"""
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    if (-not $netTask.Wait(5000)) { throw "WinRT OCR timeout" }
    $netTask.Result
}
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType = WindowsRuntime]

$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) {
    $langs = [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages
    if ($langs.Count -gt 0) {
        $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($langs[0])
    }
}

while ($true) {
    $imgPath = [Console]::In.ReadLine()
    if ([string]::IsNullOrWhiteSpace($imgPath)) { break }
    if ($imgPath -eq "EXIT") { break }
    $stream = $null
    $bitmap = $null
    try {
        if ($null -ne $engine -and (Test-Path -LiteralPath $imgPath)) {
            $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($imgPath)) ([Windows.Storage.StorageFile])
            $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
            $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
            $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
            $res = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
            $lines = @()
            foreach ($ln in $res.Lines) { $lines += $ln.Text }
            $json = @{ ok = $true; lines = $lines } | ConvertTo-Json -Compress
            [Console]::Out.WriteLine($json)
            [Console]::Out.Flush()
        } else {
            [Console]::Out.WriteLine('{"ok":false,"lines":[]}')
            [Console]::Out.Flush()
        }
    } catch {
        [Console]::Out.WriteLine('{"ok":false,"lines":[]}')
        [Console]::Out.Flush()
    } finally {
        if ($null -ne $bitmap) { try { $bitmap.Dispose() } catch {} }
        if ($null -ne $stream) { try { $stream.Dispose() } catch {} }
    }
}
"""


class PassiveTooltipOcrWatcher(QObject):
    """Observa pasivamente tooltips de objetos en pantalla cuando el ratón descansa en PoE 2."""

    tooltip_lines_ready = Signal(list)
    availability_changed = Signal(bool, str)

    def __init__(
        self,
        parent: Optional[QObject] = None,
        should_pause: Optional[Callable[[], bool]] = None,
    ) -> None:
        super().__init__(parent)
        self.enabled: bool = True
        self._should_pause = should_pause
        self._shutting_down: bool = False
        self._busy: bool = False

        self._last_pos: tuple[int, int] = (0, 0)
        self._last_scanned_pos: tuple[int, int] = (-999, -999)
        self._still_ticks: int = 0
        self._available: Optional[bool] = None
        self._unavailable_reason: str = ""
        self._probe_done: bool = False

        self._proc: Optional[subprocess.Popen] = None
        self._proc_lock = threading.Lock()
        self._temp_png = os.path.join(tempfile.gettempdir(), f"poe2_comp_ocr_{os.getpid()}.png")

        self._timer = QTimer(self)
        self._timer.setInterval(350)
        self._timer.timeout.connect(self._on_tick)
        # Asegura que el estado interno se actualice en el hilo GUI.
        self.availability_changed.connect(self.apply_availability_result)

    @property
    def is_available(self) -> Optional[bool]:
        return self._available

    @property
    def unavailable_reason(self) -> str:
        return self._unavailable_reason

    def start(self) -> None:
        if self.enabled and not self._probe_done:
            self._probe_availability_async()
        if not self._timer.isActive():
            self._timer.start()

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        if not enabled:
            self._still_ticks = 0
            return
        if self._available is False:
            self.enabled = False
            return
        if not self._probe_done:
            self._probe_availability_async()

    def _mark_unavailable(self, reason: str) -> None:
        if self._available is False and self._unavailable_reason == reason:
            return
        self.availability_changed.emit(False, reason)

    def _probe_availability_async(self) -> None:
        if self._probe_done or self._shutting_down:
            return
        self._probe_done = True  # evita probes paralelos; el resultado lo confirmará

        def worker() -> None:
            result = probe_windows_ocr(timeout_sec=6.0)
            if self._shutting_down:
                return
            ok = bool(result.ok)
            reason = "" if ok else (result.detail or result.summary or "OCR no disponible")
            # señal thread-safe; el estado se actualiza en el slot GUI
            self.availability_changed.emit(ok, reason)

        threading.Thread(target=worker, daemon=True).start()

    def apply_availability_result(self, ok: bool, reason: str = "") -> None:
        """Actualiza estado interno (llamar desde hilo GUI / slot)."""
        if self._shutting_down:
            return
        self._available = bool(ok)
        self._unavailable_reason = "" if ok else (reason or "OCR no disponible")
        self._probe_done = True
        if not ok:
            self.enabled = False
            self._still_ticks = 0

    def shutdown(self) -> None:
        self._shutting_down = True
        self._timer.stop()
        # No bloquear el hilo GUI en _proc_lock si el worker está esperando readline().
        proc = self._proc
        self._proc = None
        if proc is not None:
            try:
                if proc.stdin:
                    proc.stdin.write("EXIT\n")
                    proc.stdin.flush()
            except Exception:
                pass
            try:
                proc.terminate()
                proc.wait(timeout=0.8)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
            for pipe in (proc.stdin, proc.stdout):
                try:
                    if pipe:
                        pipe.close()
                except Exception:
                    pass
        try:
            if os.path.isfile(self._temp_png):
                os.remove(self._temp_png)
        except OSError:
            pass

    def _ensure_worker_proc(self) -> Optional[subprocess.Popen]:
        if self._shutting_down or self._available is False:
            return None
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        ps = get_powershell_exe()
        if not ps or not is_windows():
            self._mark_unavailable("PowerShell/Windows OCR no disponible en este equipo.")
            return None
        try:
            proc = subprocess.Popen(
                [
                    ps,
                    "-NoLogo",
                    "-NoProfile",
                    "-NonInteractive",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-Command",
                    _PS_WINRT_OCR_SERVER,
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="ignore",
                creationflags=CREATE_NO_WINDOW,
            )
            if self._shutting_down:
                try:
                    proc.terminate()
                except Exception:
                    pass
                self._proc = None
                return None
            self._proc = proc
            return self._proc
        except Exception as exc:
            self._proc = None
            self._mark_unavailable(f"No se pudo iniciar OCR de Windows: {exc}")
            return None

    def _on_tick(self) -> None:
        if not self.enabled or self._shutting_down or self._busy or self._available is False:
            return
        if (self._should_pause is not None and self._should_pause()) or (not is_poe2_foreground()):
            self._still_ticks = 0
            if self._timer.interval() != 1200:
                self._timer.setInterval(1200)
            return
        if self._timer.interval() != 350:
            self._timer.setInterval(350)

        pos = QCursor.pos()
        mx, my = int(pos.x()), int(pos.y())
        dx = abs(mx - self._last_pos[0])
        dy = abs(my - self._last_pos[1])
        self._last_pos = (mx, my)

        if dx <= 6 and dy <= 6:
            self._still_ticks += 1
        else:
            self._still_ticks = 0
            return

        # Esperar ~700ms de cursor quieto en una posición nueva (>30px respecto al último escaneo)
        if self._still_ticks != 2:
            return
        if abs(mx - self._last_scanned_pos[0]) < 30 and abs(my - self._last_scanned_pos[1]) < 30:
            return

        self._last_scanned_pos = (mx, my)
        screen = QGuiApplication.screenAt(QPoint(mx, my)) or QGuiApplication.primaryScreen()
        if screen is None:
            return

        s_geo = screen.geometry()
        # En PoE 2 el tooltip aparece centrado sobre el cursor; pasar coords locales a grabWindow para 2.º monitor
        cap_w, cap_h = 560, 600
        rx = max(s_geo.left(), min(mx - 280, s_geo.left() + s_geo.width() - cap_w))
        ry = max(s_geo.top(), min(my - 430, s_geo.top() + s_geo.height() - cap_h))

        pm = screen.grabWindow(0, rx - s_geo.left(), ry - s_geo.top(), cap_w, cap_h)
        if pm.isNull():
            return

        # Pre-filtro rápido (<1ms): comprobar que haya fondo oscuro típico de tooltip de PoE 2
        img = pm.toImage()
        dark_samples = 0
        total_samples = 0
        for sy in range(40, img.height() - 40, 45):
            for sx in range(40, img.width() - 40, 45):
                c = img.pixelColor(sx, sy)
                lum = (c.red() + c.green() + c.blue()) // 3
                total_samples += 1
                if lum < 42:
                    dark_samples += 1
        if total_samples > 0 and (dark_samples / total_samples) < 0.25:
            return

        try:
            pm_ocr = pm.scaled(cap_w * 2, cap_h * 2, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            pm_ocr.save(self._temp_png, "PNG")
        except Exception:
            return

        self._busy = True
        threading.Thread(target=self._ocr_worker_call, args=(self._temp_png,), daemon=True).start()

    def _ocr_worker_call(self, png_path: str) -> None:
        try:
            with self._proc_lock:
                proc = self._ensure_worker_proc()
                if proc is None or proc.stdin is None or proc.stdout is None:
                    return
                proc.stdin.write(png_path + "\n")
                proc.stdin.flush()
                raw_line = proc.stdout.readline().strip()

            if raw_line and not self._shutting_down:
                self._empty_ocr_exits = 0
                data = json.loads(raw_line)
                lines = data.get("lines") or []
                if isinstance(lines, list) and len(lines) >= 2:
                    self.tooltip_lines_ready.emit([str(x) for x in lines])
            elif not raw_line and not self._shutting_down:
                cnt = int(getattr(self, "_empty_ocr_exits", 0)) + 1
                self._empty_ocr_exits = cnt
                if cnt >= 3:
                    self._mark_unavailable("El motor OCR de Windows terminó sin respuesta repetidamente.")
        except Exception as exc:
            if not self._shutting_down and self._available is not False:
                # Fallo puntual: no deshabilitamos permanentemente para no perder OCR por un timeout aislado.
                self._last_scanned_pos = (-9999, -9999)
        finally:
            self._busy = False
