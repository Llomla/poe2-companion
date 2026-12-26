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

DEFAULT_UPDATE_REPO = "Llomla/poe2-companion"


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
    nums = [int(x) for x in re.findall(r"\d+", str(version_str or ""))[:3]]
    while len(nums) < 3:
        nums.append(0)
    return (nums[0], nums[1], nums[2])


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
        for asset in data.get("assets") or []:
            if not isinstance(asset, dict):
                continue
            aname = str(asset.get("name") or "").lower()
            aurl = str(asset.get("browser_download_url") or "").strip()
            if not aurl:
                continue
            if not checksum_url and aname == "sha256sums.txt":
                checksum_url = aurl
            if not download_url and (aname.endswith(".zip") or aname.endswith(".exe")):
                download_url = aurl
        if not download_url:
            download_url = release_url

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


def _build_apply_update_script() -> str:
    return (
        "param(\n"
        "    [Parameter(Mandatory=$true)][int]$TargetPid,\n"
        "    [Parameter(Mandatory=$true)][string]$SourceDir,\n"
        "    [Parameter(Mandatory=$true)][string]$InstallDir,\n"
        "    [Parameter(Mandatory=$true)][string]$TempRoot\n"
        ")\n"
        "$ErrorActionPreference = 'SilentlyContinue'\n"
        "for ($i = 0; $i -lt 40; $i++) {\n"
        "    if (-not (Get-Process -Id $TargetPid -ErrorAction SilentlyContinue)) { break }\n"
        "    Start-Sleep -Milliseconds 500\n"
        "}\n"
        "Start-Sleep -Milliseconds 400\n"
        "# Copiar archivos nuevos preservando intacta la carpeta data/ del usuario\n"
        "& robocopy $SourceDir $InstallDir /E /XD data /R:3 /W:1 /NFL /NDL /NJH /NJS /NC /NS | Out-Null\n"
        "$exePath = Join-Path $InstallDir 'PoE2Companion.exe'\n"
        "if (Test-Path $exePath) {\n"
        "    Start-Process -FilePath $exePath -WorkingDirectory $InstallDir\n"
        "}\n"
        "Start-Sleep -Seconds 2\n"
        "if ($TempRoot -and (Test-Path $TempRoot)) {\n"
        "    Remove-Item -Path $TempRoot -Recurse -Force -ErrorAction SilentlyContinue\n"
        "}\n"
    )


def _safe_extract_zip(zip_path: Path, dest_dir: Path) -> None:
    dest_resolved = dest_dir.resolve()
    dest_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            member_path = (dest_dir / info.filename).resolve()
            if dest_resolved != member_path and dest_resolved not in member_path.parents:
                raise RuntimeError(f"Ruta insegura detectada en el ZIP de actualización: {info.filename}")
        zf.extractall(dest_dir)


def download_and_prepare_update(
    res: UpdateCheckResult,
    install_dir: Path,
    progress_cb: Optional[Callable[[int, str], None]] = None,
    temp_root: Optional[Path] = None,
    timeout: float = 30.0,
) -> tuple[Path, Path]:
    """
    Descarga el ZIP del release, verifica SHA-256 (si existe checksum_url), extrae de forma segura
    y genera apply_update.ps1. Devuelve (script_path, source_dir).
    """
    def _emit(pct: int, msg: str) -> None:
        if progress_cb is not None:
            progress_cb(pct, msg)

    dl_url = (res.download_url or "").strip()
    if not dl_url.lower().startswith(("https://", "http://")):
        raise ValueError("URL de descarga de actualización inválida.")

    safe_ver = re.sub(r"[^0-9A-Za-z._-]", "_", res.latest_version or "latest")
    stage_root = Path(temp_root) if temp_root is not None else (
        Path(tempfile.gettempdir()) / f"poe2companion_update_{safe_ver}_{os.getpid()}"
    )
    stage_root.mkdir(parents=True, exist_ok=True)
    parsed_name = urllib.parse.urlparse(dl_url).path.rsplit("/", 1)[-1] or "PoE2Companion-Windows.zip"
    zip_filename = parsed_name if parsed_name.lower().endswith(".zip") else "PoE2Companion-Windows.zip"
    zip_path = stage_root / zip_filename

    _emit(5, f"Descargando v{res.latest_version or 'nueva'}...")
    req = urllib.request.Request(dl_url, headers={"User-Agent": f"PoE2Companion/{__version__}"})
    sha = hashlib.sha256()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        with zip_path.open("wb") as out_f:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                out_f.write(chunk)
                sha.update(chunk)
                done += len(chunk)
                if total > 0:
                    pct = 5 + int((done * 65) / total)
                    _emit(min(70, pct), f"Descargando... {done // (1024 * 1024)}/{max(1, total // (1024 * 1024))} MB")

    if res.checksum_url:
        _emit(75, "Verificando integridad SHA-256...")
        creq = urllib.request.Request(res.checksum_url, headers={"User-Agent": f"PoE2Companion/{__version__}"})
        with urllib.request.urlopen(creq, timeout=15.0) as cresp:
            sums_txt = cresp.read().decode("utf-8", errors="ignore")
        expected = parse_sha256sums(sums_txt, zip_filename)
        if not expected:
            expected = parse_sha256sums(sums_txt, "PoE2Companion-Windows.zip")
        if expected and sha.hexdigest().lower() != expected.lower():
            raise RuntimeError(
                "El hash SHA-256 del archivo descargado no coincide con SHA256SUMS.txt. "
                "Actualización abortada por seguridad."
            )

    _emit(85, "Extrayendo archivos de la nueva versión...")
    extract_dir = stage_root / "extracted"
    _safe_extract_zip(zip_path, extract_dir)

    if (extract_dir / "PoE2Companion.exe").is_file():
        source_dir = extract_dir
    elif (extract_dir / "PoE2Companion" / "PoE2Companion.exe").is_file():
        source_dir = extract_dir / "PoE2Companion"
    else:
        found = next(extract_dir.rglob("PoE2Companion.exe"), None)
        if found is None:
            raise RuntimeError("El paquete de actualización no contiene PoE2Companion.exe.")
        source_dir = found.parent

    script_path = stage_root / "apply_update.ps1"
    script_path.write_text(_build_apply_update_script(), encoding="utf-8")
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
