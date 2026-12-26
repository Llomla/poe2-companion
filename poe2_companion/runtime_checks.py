from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

CREATE_NO_WINDOW = 0x08000000
WEBVIEW2_CLIENT_ID = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
WEBVIEW2_DOWNLOAD_URL = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"

_PS_OCR_PROBE = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
try {
    $null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
    if ($null -eq $engine) {
        $langs = [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages
        if ($langs.Count -gt 0) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($langs[0]) }
    }
    if ($null -eq $engine) { Write-Output 'NO_ENGINE'; exit 2 }
    Write-Output 'OK'
    exit 0
} catch {
    Write-Output ('ERR:' + $_.Exception.Message)
    exit 1
}
"""


@dataclass
class CheckResult:
    id: str
    ok: bool
    summary: str
    detail: str = ""
    fix_url: str = ""
    fix_label: str = ""


def is_windows() -> bool:
    return sys.platform.startswith("win")


def get_powershell_exe() -> Optional[str]:
    if not is_windows():
        return shutil.which("powershell") or shutil.which("pwsh")
    root = os.environ.get("SystemRoot", r"C:\Windows")
    candidates = [
        os.path.join(root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe"),
        os.path.join(root, "Sysnative", "WindowsPowerShell", "v1.0", "powershell.exe"),
    ]
    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate
    return shutil.which("powershell") or shutil.which("pwsh")


def has_webview2_runtime() -> bool:
    if not is_windows():
        return False
    try:
        import winreg  # type: ignore
    except Exception:
        return False

    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for subkey in (
            rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{WEBVIEW2_CLIENT_ID}",
            rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{WEBVIEW2_CLIENT_ID}",
        ):
            try:
                with winreg.OpenKey(root, subkey) as key:
                    value, _ = winreg.QueryValueEx(key, "pv")
                    if str(value or "").strip() and str(value).strip() != "0.0.0.0":
                        return True
            except OSError:
                continue
    return False


def check_webview2_runtime() -> CheckResult:
    if not is_windows():
        return CheckResult(
            "webview2",
            False,
            "Captura Mobalytics no disponible",
            "La captura integrada usa Microsoft Edge WebView2 y solo está soportada en Windows.",
        )
    if has_webview2_runtime():
        return CheckResult("webview2", True, "WebView2 Runtime detectado")
    return CheckResult(
        "webview2",
        False,
        "Falta Microsoft Edge WebView2 Runtime",
        "La importación de Mobalytics no puede abrirse sin WebView2. Instala el Runtime Evergreen y vuelve a intentarlo.",
        fix_url=WEBVIEW2_DOWNLOAD_URL,
        fix_label="Descargar WebView2 Runtime",
    )


def probe_windows_ocr(timeout_sec: float = 8.0) -> CheckResult:
    if not is_windows():
        return CheckResult("ocr", False, "OCR pasivo no disponible", "El OCR pasivo usa Windows.Media.Ocr y solo funciona en Windows 10/11.")
    ps = get_powershell_exe()
    if not ps:
        return CheckResult(
            "ocr",
            False,
            "PowerShell no disponible",
            "No se encontró PowerShell; el OCR pasivo queda desactivado. F9/F10 por portapapeles siguen funcionando.",
        )
    try:
        proc = subprocess.run(
            [ps, "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", _PS_OCR_PROBE],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=timeout_sec,
            creationflags=CREATE_NO_WINDOW,
        )
    except Exception as exc:
        return CheckResult("ocr", False, "OCR pasivo no disponible", f"No se pudo iniciar el motor OCR de Windows: {exc}")
    out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
    if proc.returncode == 0 and "OK" in out:
        return CheckResult("ocr", True, "OCR pasivo de Windows disponible")
    reason = out.splitlines()[-1] if out else f"código {proc.returncode}"
    return CheckResult(
        "ocr",
        False,
        "OCR pasivo no disponible",
        f"Windows.Media.Ocr no respondió ({reason}). F9/F10 por portapapeles siguen funcionando.",
    )


def check_client_txt(path: str) -> CheckResult:
    p = (path or "").strip()
    if p and os.path.isfile(p):
        return CheckResult("client_txt", True, "Client.txt detectado", p)
    if p:
        return CheckResult(
            "client_txt",
            False,
            "Client.txt no encontrado",
            f"La ruta configurada no existe: {p}. Selecciona el archivo manualmente.",
        )
    return CheckResult(
        "client_txt",
        False,
        "Client.txt no configurado",
        "No se detectó Client.txt automáticamente. Puedes seleccionarlo en Ajustes para detectar personaje/zona/pasivas.",
    )


def check_data_dir(path: str) -> CheckResult:
    p = (path or "").strip()
    if not p:
        return CheckResult("data_dir", False, "Carpeta de datos no definida", "No se pudo determinar la carpeta de datos.")
    try:
        os.makedirs(p, exist_ok=True)
        test_path = os.path.join(p, ".write_test_tmp")
        with open(test_path, "w", encoding="utf-8") as fh:
            fh.write("ok")
        os.remove(test_path)
        return CheckResult("data_dir", True, "Carpeta de datos con escritura", p)
    except Exception as exc:
        return CheckResult("data_dir", False, "Carpeta de datos sin escritura", f"{p} ({exc})")


def format_runtime_checks_report(checks: list[CheckResult]) -> str:
    lines: list[str] = ["PoE 2 Companion - Diagnóstico", ""]
    for chk in checks:
        icon = "OK" if chk.ok else "WARN"
        lines.append(f"[{icon}] {chk.id}: {chk.summary}")
        if chk.detail:
            lines.append(f"  detalle: {chk.detail}")
        if chk.fix_url:
            lines.append(f"  solucion: {chk.fix_url}")
    return "\n".join(lines)


def run_runtime_checks(settings: Optional[dict] = None, hotkey_filter: object = None, ocr_watcher: object = None) -> list[CheckResult]:
    settings = settings or {}
    results: list[CheckResult] = [check_webview2_runtime()]

    # OCR (no bloqueante: usa estado conocido; si no hay estado, no hace probe síncrono)
    ocr_enabled = bool(settings.get("auto_hover_ocr", True))
    if ocr_watcher is not None and getattr(ocr_watcher, "is_available", None) is True:
        results.append(CheckResult("ocr", True, "OCR pasivo de Windows disponible"))
    elif ocr_watcher is not None and getattr(ocr_watcher, "is_available", None) is False:
        reason = str(getattr(ocr_watcher, "unavailable_reason", "") or "OCR no disponible")
        results.append(CheckResult("ocr", False, "OCR pasivo no disponible", reason))
    elif ocr_enabled:
        results.append(CheckResult("ocr", True, "OCR pasivo: comprobación en curso", "El estado se confirmará en unos segundos al iniciar. Si falla, se desactivará con aviso."))
    else:
        results.append(CheckResult("ocr", True, "OCR pasivo desactivado por el usuario", "Puedes activarlo en Ajustes si tu Windows soporta Windows.Media.Ocr."))

    # Hotkeys
    if hotkey_filter is not None:
        labels = list(getattr(hotkey_filter, "registered_labels", []))
        issues = list(getattr(hotkey_filter, "registration_issues", []))
        if issues:
            results.append(CheckResult(
                "hotkeys",
                False,
                "Algunos atajos no se pudieron registrar",
                "No disponibles: " + ", ".join(issues) + ". Cambia la tecla o usa botones manuales.",
            ))
        else:
            results.append(CheckResult("hotkeys", True, "Atajos globales activos", ", ".join(labels) or "Sin atajos"))
    else:
        results.append(CheckResult("hotkeys", False, "Estado de atajos desconocido", "No se pudo consultar el registro de atajos."))

    # Client.txt
    results.append(check_client_txt(str(settings.get("client_txt_path", "") or "")))

    # Datos
    data_dir = str(settings.get("_data_dir", "") or "")
    results.append(check_data_dir(data_dir))
    return results


def create_desktop_shortcut(
    target_path: Path,
    icon_path: Optional[Path] = None,
    shortcut_name: str = "PoE 2 Companion",
    desktop_dir: Optional[Path] = None,
) -> Path:
    """Crea un acceso directo .lnk en el Escritorio de Windows sin dependencias externas."""
    if not is_windows():
        raise RuntimeError("Los accesos directos .lnk solo están soportados en Windows.")
    ps = get_powershell_exe()
    if not ps:
        raise RuntimeError("No se encontró PowerShell para crear el acceso directo.")
    tgt = Path(target_path).resolve()
    if not tgt.exists():
        raise RuntimeError(f"No se encontró el archivo destino: {tgt}")
    safe_name = "".join(c for c in (shortcut_name or "PoE 2 Companion") if c not in r'\/:*?"<>|').strip() or "PoE 2 Companion"

    def _ps_quote(s: str) -> str:
        return "'" + s.replace("'", "''") + "'"

    if desktop_dir is not None:
        desk_expr = _ps_quote(str(Path(desktop_dir).resolve()))
    else:
        desk_expr = "[Environment]::GetFolderPath('Desktop')"

    ico_line = ""
    if icon_path is not None and Path(icon_path).is_file():
        ico_line = f"$sc.IconLocation = {_ps_quote(str(Path(icon_path).resolve()))};"

    script = (
        f"$desk = {desk_expr}; "
        f"New-Item -ItemType Directory -Force -Path $desk | Out-Null; "
        f"$lnk = Join-Path $desk {_ps_quote(safe_name + '.lnk')}; "
        f"$ws = New-Object -ComObject WScript.Shell; "
        f"$sc = $ws.CreateShortcut($lnk); "
        f"$sc.TargetPath = {_ps_quote(str(tgt))}; "
        f"$sc.WorkingDirectory = {_ps_quote(str(tgt.parent))}; "
        f"$sc.Description = 'PoE 2 Companion — Guía, Árbol, Tasador F9 y Crafteo'; "
        f"{ico_line} "
        f"$sc.Save(); "
        f"Write-Output $lnk"
    )
    proc = subprocess.run(
        [ps, "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
        timeout=12.0,
        creationflags=CREATE_NO_WINDOW,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or f"código {proc.returncode}").strip()
        raise RuntimeError(f"No se pudo crear el acceso directo: {err}")
    out_line = next((ln.strip() for ln in reversed((proc.stdout or "").splitlines()) if ln.strip()), "")
    if not out_line:
        raise RuntimeError("PowerShell no devolvió la ruta del acceso directo creado.")
    return Path(out_line)
