"""
Comprobador e instalador automático de actualizaciones para PoE 2 Companion.
Admite un repositorio GitHub ("usuario/repo" o URL de GitHub) o cualquier endpoint JSON simple
con claves {"version", "url", "download_url", "notes"}.

El instalador en 1 clic:
- Verifica SHA-256 si el release incluye SHA256SUMS.txt.
- Valida todas las rutas del ZIP contra ZipSlip.
- Preserva intacta la carpeta data/ del usuario usando robocopy /E /XD data.
- Relanza PoE2Companion.exe automáticamente tras reemplazar los archivos.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from . import __version__
from .app_security import is_safe_http_url

DEFAULT_UPDATE_REPO = "Llomla/poe2-companion"
MAX_UPDATE_ZIP_BYTES = 400 * 1024 * 1024
MAX_UPDATE_ZIP_ENTRIES = 2000
MAX_UPDATE_UNCOMPRESSED_BYTES = 600 * 1024 * 1024


@dataclass
class UpdateCheckResult:
    ok: bool
    current_version: str
    latest_version: str = ""
    has_update: bool = False
    release_url: str = ""
    download_url: str = ""
    checksum_url: str = ""
    release_notes: str = ""
    error: str = ""


def parse_semver(version_str: str) -> tuple[int, int, int]:
    m = re.match(r"^\s*v?(\d+)(?:\.(\d+))?(?:\.(\d+))?", str(version_str or ""), re.IGNORECASE)
    if not m:
        return (0, 0, 0)
    return (int(m.group(1)), int(m.group(2) or 0), int(m.group(3) or 0))


def is_newer_version(remote_version: str, current_version: str) -> bool:
    if not (remote_version or "").strip():
        return False
    return parse_semver(remote_version) > parse_semver(current_version)


def normalize_update_feed_url(raw: str) -> str:
    s = (raw or "").strip()
    if not s:
        return ""
    if re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", s):
        return f"https://api.github.com/repos/{s}/releases/latest"
    m_gh = re.match(
        r"^https?://(?:www\.)?github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)(?:/.*)?$",
        s,
        re.IGNORECASE,
    )
    if m_gh:
        owner, repo = m_gh.group(1), m_gh.group(2).removesuffix(".git")
        return f"https://api.github.com/repos/{owner}/{repo}/releases/latest"
    if not s.lower().startswith(("http://", "https://")):
        return "https://" + s
    return s


def _extract_github_owner_repo(raw: str) -> str:
    s = (raw or "").strip()
    if re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", s):
        return s
    m_gh = re.match(
        r"^https?://(?:www\.)?github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)(?:/.*)?$",
        s,
        re.IGNORECASE,
    )
    if m_gh:
        return f"{m_gh.group(1)}/{m_gh.group(2).removesuffix('.git')}"
    m_api = re.match(
        r"^https?://api\.github\.com/repos/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/releases/latest/?$",
        s,
        re.IGNORECASE,
    )
    if m_api:
        return f"{m_api.group(1)}/{m_api.group(2)}"
    return ""


def _check_github_web_latest_fallback(
    owner_repo: str,
    current_version: str,
    timeout: float = 8.0,
) -> Optional[UpdateCheckResult]:
    """Fallback sin API (evita HTTP 403 rate limit): lee el tag desde la redirección de /releases/latest."""
    if not owner_repo:
        return None
    latest_web = f"https://github.com/{owner_repo}/releases/latest"
    try:
        req = urllib.request.Request(
            latest_web,
            headers={"User-Agent": f"PoE2Companion/{current_version}"},
            method="HEAD",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            final_url = str(resp.geturl() or "")
    except Exception:
        try:
            req = urllib.request.Request(
                latest_web,
                headers={"User-Agent": f"PoE2Companion/{current_version}"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                final_url = str(resp.geturl() or "")
        except Exception:
            return None
    m_tag = re.search(r"/releases/tag/([^/?#]+)", final_url)
    if not m_tag:
        return None
    tag = urllib.parse.unquote(m_tag.group(1)).strip()
    if not tag:
        return None
    rel_url = f"https://github.com/{owner_repo}/releases/tag/{tag}"
    dl_url = f"https://github.com/{owner_repo}/releases/download/{tag}/PoE2Companion-Windows.zip"
    chk_url = f"https://github.com/{owner_repo}/releases/download/{tag}/SHA256SUMS.txt"
    return UpdateCheckResult(
        ok=True,
        current_version=current_version,
        latest_version=tag.lstrip("vV") or current_version,
        has_update=is_newer_version(tag, current_version),
        release_url=rel_url,
        download_url=dl_url,
        checksum_url=chk_url,
        release_notes="",
    )


def check_for_updates(
    feed_url: str,
    current_version: str = __version__,
    timeout: float = 8.0,
) -> UpdateCheckResult:
    norm_url = normalize_update_feed_url(feed_url)
    if not norm_url:
        return UpdateCheckResult(
            ok=False,
            current_version=current_version,
            error="Configura primero la URL de releases (GitHub 'usuario/repo' o feed JSON).",
        )
    try:
        req = urllib.request.Request(
            norm_url,
            headers={
                "User-Agent": f"PoE2Companion/{current_version}",
                "Accept": "application/json",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        if not isinstance(data, dict):
            return UpdateCheckResult(
                ok=False,
                current_version=current_version,
                error="La respuesta del servidor de actualizaciones no es un JSON válido.",
            )

        latest = str(data.get("tag_name") or data.get("version") or "").strip()
        release_url = str(data.get("html_url") or data.get("url") or "").strip()
        download_url = str(data.get("download_url") or "").strip()
        checksum_url = str(data.get("checksum_url") or "").strip()
        notes = str(data.get("body") or data.get("notes") or "").strip()[:1500]
        fallback_exe_url = ""
        for asset in data.get("assets") or []:
            if not isinstance(asset, dict):
                continue
            aname = str(asset.get("name") or "").lower()
            aurl = str(asset.get("browser_download_url") or "").strip()
            if not aurl:
                continue
            if not checksum_url and aname == "sha256sums.txt":
                checksum_url = aurl
            if not download_url and aname.endswith(".zip"):
                download_url = aurl
            elif not fallback_exe_url and aname.endswith(".exe"):
                fallback_exe_url = aurl
        if not download_url:
            download_url = fallback_exe_url or release_url

        has_upd = is_newer_version(latest, current_version)
        return UpdateCheckResult(
            ok=True,
            current_version=current_version,
            latest_version=latest.lstrip("vV") or current_version,
            has_update=has_upd,
            release_url=release_url or download_url,
            download_url=download_url,
            checksum_url=checksum_url,
            release_notes=notes,
        )
    except Exception as exc:
        owner_repo = _extract_github_owner_repo(feed_url) or _extract_github_owner_repo(norm_url)
        if owner_repo:
            fb = _check_github_web_latest_fallback(owner_repo, current_version, timeout=timeout)
            if fb is not None:
                return fb
        return UpdateCheckResult(
            ok=False,
            current_version=current_version,
            error=f"No se pudo comprobar actualizaciones: {str(exc)[:140]}",
        )


def parse_sha256sums(text: str, filename: str) -> str:
    target = (filename or "").strip().lower()
    if not target:
        return ""
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        m = re.match(r"^([0-9a-fA-F]{64})\s+\*?(.+)$", line)
        if not m:
            continue
        h, name = m.group(1).lower(), m.group(2).strip().replace("\\", "/").rsplit("/", 1)[-1].lower()
        if name == target:
            return h
    return ""


def _append_update_log(install_dir: Path, message: str) -> None:
    try:
        from datetime import datetime
        log_path = Path(install_dir) / "data" / "update.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(f"[{stamp}] {message}\n")
    except OSError:
        pass


def _pick_staging_dir(install_dir: Path, safe_ver: str) -> Path:
    inst = Path(install_dir)
    if inst.is_dir():
        cand = inst / "_update_staging" / f"v{safe_ver}_{os.getpid()}"
        try:
            cand.mkdir(parents=True, exist_ok=True)
            probe = cand / ".write_probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return cand
        except OSError:
            pass
    fallback = Path(tempfile.gettempdir()) / f"poe2companion_update_{safe_ver}_{os.getpid()}"
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


def _build_apply_update_script() -> str:
    return (
        "param(\n"
        "    [Parameter(Mandatory=$true)][int]$TargetPid,\n"
        "    [Parameter(Mandatory=$true)][string]$SourceDir,\n"
        "    [Parameter(Mandatory=$true)][string]$InstallDir,\n"
        "    [Parameter(Mandatory=$true)][string]$TempRoot\n"
        ")\n"
        "$ErrorActionPreference = 'SilentlyContinue'\n"
        "$logDir = Join-Path $InstallDir 'data'\n"
        "$logFile = Join-Path $logDir 'update.log'\n"
        "function Write-UpdLog([string]$msg) {\n"
        "    try {\n"
        "        New-Item -ItemType Directory -Force -Path $logDir | Out-Null\n"
        "        $ts = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'\n"
        "        Add-Content -Path $logFile -Value \"[$ts] $msg\" -Encoding UTF8\n"
        "    } catch {}\n"
        "}\n"
        "Write-UpdLog \"apply_update.ps1 iniciado (TargetPid=$TargetPid, SourceDir=$SourceDir)\"\n"
        "$pidExited = $false\n"
        "for ($i = 0; $i -lt 40; $i++) {\n"
        "    if (-not (Get-Process -Id $TargetPid -ErrorAction SilentlyContinue)) { $pidExited = $true; break }\n"
        "    Start-Sleep -Milliseconds 500\n"
        "}\n"
        "if (-not $pidExited) {\n"
        "    Write-UpdLog 'ERROR: el proceso anterior no termino en 20s; se conserva _update_staging'\n"
        "    exit 2\n"
        "}\n"
        "Write-UpdLog 'Proceso anterior finalizado; iniciando robocopy...'\n"
        "Start-Sleep -Milliseconds 400\n"
        "# Copiar archivos nuevos preservando intacta la carpeta data/ y excluyendo _update_staging\n"
        "& robocopy $SourceDir $InstallDir /E /XD data _update_staging /R:3 /W:1 /NFL /NDL /NJH /NJS /NC /NS | Out-Null\n"
        "$rc = $LASTEXITCODE\n"
        "Write-UpdLog \"robocopy finalizado (exit=$rc)\"\n"
        "if ($rc -ge 8) {\n"
        "    Write-UpdLog 'ERROR: robocopy fallo; se conserva _update_staging para reintento'\n"
        "    exit $rc\n"
        "}\n"
        "$exePath = Join-Path $InstallDir 'PoE2Companion.exe'\n"
        "if (Test-Path $exePath) {\n"
        "    Write-UpdLog 'Relanzando PoE2Companion.exe'\n"
        "    Start-Process -FilePath $exePath -WorkingDirectory $InstallDir\n"
        "} else {\n"
        "    Write-UpdLog 'ERROR: no se encontro PoE2Companion.exe tras robocopy'\n"
        "}\n"
        "Start-Sleep -Seconds 2\n"
        "if ($TempRoot -and (Test-Path $TempRoot)) {\n"
        "    Remove-Item -Path $TempRoot -Recurse -Force -ErrorAction SilentlyContinue\n"
        "}\n"
        "$stagingParent = Join-Path $InstallDir '_update_staging'\n"
        "if (Test-Path $stagingParent) {\n"
        "    $left = Get-ChildItem -Path $stagingParent -Force -ErrorAction SilentlyContinue\n"
        "    if (-not $left) { Remove-Item -Path $stagingParent -Recurse -Force -ErrorAction SilentlyContinue }\n"
        "}\n"
        "Write-UpdLog 'Limpieza finalizada.'\n"
    )


def _safe_extract_zip(
    zip_path: Path,
    dest_dir: Path,
    progress_cb: Optional[Callable[[int, str], None]] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> None:
    dest_resolved = dest_dir.resolve()
    dest_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        infos = zf.infolist()
        if len(infos) > MAX_UPDATE_ZIP_ENTRIES:
            raise RuntimeError(f"El paquete de actualización tiene demasiados archivos ({len(infos)}).")
        total_uncompressed = 0
        for info in infos:
            member_path = (dest_dir / info.filename).resolve()
            if dest_resolved != member_path and dest_resolved not in member_path.parents:
                raise RuntimeError(f"Ruta insegura detectada en el ZIP de actualización: {info.filename}")
            total_uncompressed += max(0, int(info.file_size or 0))
            if total_uncompressed > MAX_UPDATE_UNCOMPRESSED_BYTES:
                raise RuntimeError("El paquete de actualización excede el tamaño descomprimido máximo permitido.")

        total = max(1, len(infos))
        last_pct = -1
        for idx, info in enumerate(infos, 1):
            base_name = info.filename.replace("\\", "/").rsplit("/", 1)[-1].lower()
            is_exe = base_name == "poe2companion.exe"
            if is_exe and log_cb is not None:
                log_cb(f"Extrayendo {info.filename} ({info.file_size} bytes)...")
            zf.extract(info, dest_dir)
            if is_exe and log_cb is not None:
                log_cb(f"Extraído OK: {info.filename}")
            pct = 85 + int((idx * 13) / total)
            pct = min(98, pct)
            if progress_cb is not None and (pct != last_pct or is_exe or idx == total):
                last_pct = pct
                progress_cb(pct, f"Extrayendo archivos ({idx}/{total})...")


def download_and_prepare_update(
    res: UpdateCheckResult,
    install_dir: Path,
    progress_cb: Optional[Callable[[int, str], None]] = None,
    temp_root: Optional[Path] = None,
    timeout: float = 30.0,
) -> tuple[Path, Path]:
    """
    Descarga el ZIP del release, verifica SHA-256 (si existe checksum_url), extrae archivo por archivo
    con progreso real (85%->98%) y genera apply_update.ps1. Devuelve (script_path, source_dir).
    """
    inst_dir = Path(install_dir)

    def _log(msg: str) -> None:
        _append_update_log(inst_dir, msg)

    def _emit(pct: int, msg: str) -> None:
        if progress_cb is not None:
            progress_cb(pct, msg)

    dl_url = (res.download_url or "").strip()
    if not is_safe_http_url(dl_url, https_only=True):
        raise ValueError("URL de descarga de actualización inválida (solo se permite HTTPS).")

    chk_url = (res.checksum_url or "").strip()
    if chk_url and not is_safe_http_url(chk_url, https_only=True):
        raise ValueError("URL de checksum de actualización inválida (solo se permite HTTPS).")

    dl_host = (urllib.parse.urlparse(dl_url).hostname or "").lower()
    is_github_dl = (
        dl_host == "github.com"
        or dl_host.endswith(".github.com")
        or dl_host.endswith(".githubusercontent.com")
    )
    if is_github_dl and not chk_url:
        _log("ERROR: falta SHA256SUMS.txt obligatorio para actualización desde GitHub; abortando.")
        raise RuntimeError(
            "Falta SHA256SUMS.txt obligatorio para verificar la actualización desde GitHub. "
            "Se canceló la descarga por seguridad."
        )

    safe_ver = re.sub(r"[^0-9A-Za-z._-]", "_", res.latest_version or "latest")
    if temp_root is not None:
        stage_root = Path(temp_root)
        stage_root.mkdir(parents=True, exist_ok=True)
    else:
        stage_root = _pick_staging_dir(inst_dir, safe_ver)
    parsed_name = urllib.parse.urlparse(dl_url).path.rsplit("/", 1)[-1] or "PoE2Companion-Windows.zip"
    zip_filename = parsed_name if parsed_name.lower().endswith(".zip") else "PoE2Companion-Windows.zip"
    zip_path = stage_root / zip_filename

    _log(f"Iniciando actualización a v{res.latest_version or 'nueva'} (staging={stage_root})")
    _emit(5, f"Descargando v{res.latest_version or 'nueva'}...")
    req = urllib.request.Request(dl_url, headers={"User-Agent": f"PoE2Companion/{__version__}"})
    sha = hashlib.sha256()
    last_dl_pct = 5
    done = 0
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        with zip_path.open("wb") as out_f:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                out_f.write(chunk)
                sha.update(chunk)
                done += len(chunk)
                if done > MAX_UPDATE_ZIP_BYTES:
                    _log("ERROR: el archivo descargado excede el tamaño máximo permitido; abortando.")
                    raise RuntimeError("El paquete de actualización excede el límite de tamaño permitido.")
                if total > 0:
                    pct = min(70, 5 + int((done * 65) / total))
                    if pct != last_dl_pct:
                        last_dl_pct = pct
                        _emit(pct, f"Descargando... {done // (1024 * 1024)}/{max(1, total // (1024 * 1024))} MB")
    _log(f"Descarga completada: {done} bytes (sha256={sha.hexdigest()[:16]}...)")

    if res.checksum_url:
        _emit(75, "Verificando integridad SHA-256...")
        creq = urllib.request.Request(res.checksum_url, headers={"User-Agent": f"PoE2Companion/{__version__}"})
        with urllib.request.urlopen(creq, timeout=15.0) as cresp:
            sums_txt = cresp.read().decode("utf-8", errors="ignore")
        expected = parse_sha256sums(sums_txt, zip_filename)
        if not expected:
            expected = parse_sha256sums(sums_txt, "PoE2Companion-Windows.zip")
        if not expected:
            _log("ERROR: SHA256SUMS.txt no contiene hash para el archivo descargado; abortando actualización.")
            raise RuntimeError(
                "SHA256SUMS.txt no incluye un hash válido para el paquete descargado. "
                "Se canceló la actualización por seguridad."
            )
        if sha.hexdigest().lower() != expected.lower():
            _log("ERROR: SHA-256 no coincide; abortando actualización.")
            raise RuntimeError(
                "El hash SHA-256 del archivo descargado no coincide con SHA256SUMS.txt. "
                "Actualización abortada por seguridad."
            )
        _log("Integridad SHA-256 verificada OK.")

    _emit(85, "Extrayendo archivos de la nueva versión...")
    _log("Iniciando extracción archivo por archivo...")
    extract_dir = stage_root / "extracted"
    _safe_extract_zip(zip_path, extract_dir, progress_cb=_emit, log_cb=_log)
    _log("Extracción completada OK.")

    if (extract_dir / "PoE2Companion.exe").is_file():
        source_dir = extract_dir
    elif (extract_dir / "PoE2Companion" / "PoE2Companion.exe").is_file():
        source_dir = extract_dir / "PoE2Companion"
    else:
        found = next(extract_dir.rglob("PoE2Companion.exe"), None)
        if found is None:
            _log("ERROR: el ZIP extraído no contiene PoE2Companion.exe.")
            raise RuntimeError("El paquete de actualización no contiene PoE2Companion.exe.")
        source_dir = found.parent

    script_path = stage_root / "apply_update.ps1"
    script_path.write_text(_build_apply_update_script(), encoding="utf-8")
    _log(f"Script apply_update.ps1 listo en {script_path}")
    _emit(100, "Lista para instalar y reiniciar.")
    return script_path, source_dir


def launch_update_installer(
    script_path: Path,
    source_dir: Path,
    install_dir: Path,
    current_pid: int,
) -> bool:
    if sys.platform != "win32":
        return False
    creationflags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-WindowStyle",
            "Hidden",
            "-File",
            str(script_path),
            "-TargetPid",
            str(int(current_pid)),
            "-SourceDir",
            str(source_dir),
            "-InstallDir",
            str(install_dir),
            "-TempRoot",
            str(script_path.parent),
        ],
        close_fds=True,
        creationflags=creationflags,
    )
    return True
