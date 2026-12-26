"""
Sincroniza el código fuente OPEN SOURCE limpio de PoE 2 Companion a GitHub usando la
Git Data API a través de `gh api` (no requiere git.exe instalado).

Garantías de seguridad:
- Whitelist estricta: jamás sube data/, dist/, build/, build_seed_data/, .zip, .exe, .log, .bak.
- Escaneo de secretos: aborta si detecta tokens tipo ghp_, gho_, github_pat_.
- Deduplicación por blob SHA-1 de Git para subir solo archivos modificados.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

ROOT_ALLOW_FILES: tuple[str, ...] = (
    ".gitignore",
    "LICENSE",
    "README.md",
    "LEEME-Windows.txt",
    "PoE2Companion.spec",
    "requirements.txt",
    "requirements-dev.txt",
    "run.py",
    "version_info.txt",
)

SEED_ALLOW_FILES: tuple[str, ...] = (
    "build_seed_data/poe2_tree_1_0_v3.json",
    "build_seed_data/icon_index.json",
    "build_seed_data/uniques_db.json",
    "build_seed_data/trade_catalog_cache.json",
    "build_seed_data/assets/tree/background-druid.webp",
    "build_seed_data/assets/tree/background-duelist.webp",
    "build_seed_data/assets/tree/background-huntress.webp",
    "build_seed_data/assets/tree/background-mercenary.webp",
    "build_seed_data/assets/tree/background-monk.webp",
    "build_seed_data/assets/tree/background-ranger.webp",
    "build_seed_data/assets/tree/background-shadow.webp",
    "build_seed_data/assets/tree/background-sorceress.webp",
    "build_seed_data/assets/tree/background-warrior.webp",
    "build_seed_data/assets/tree/background-witch.webp",
    "build_seed_data/assets/tree/frame.webp",
    "build_seed_data/assets/tree/group-background.webp",
    "build_seed_data/assets/tree/mastery-effect-active.webp",
    "build_seed_data/assets/tree/skills.webp",
)
SEED_ALLOW_SET = set(SEED_ALLOW_FILES)

FORBIDDEN_PARTS = {"data", "dist", "build", "__pycache__", ".venv", "venv"}
FORBIDDEN_NAMES = {"builds.json", "characters.json", "settings.json", "economy_cache.json", "session_history.json", "filter_config.json"}
FORBIDDEN_EXTS = {".zip", ".exe", ".log", ".bak", ".pyc", ".pyo", ".tmp"}
SECRET_PATTERNS = (
    re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgho_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
)


def git_blob_sha1(data: bytes) -> str:
    header = f"blob {len(data)}\0".encode("ascii")
    return hashlib.sha1(header + data).hexdigest()


def collect_open_source_files(root: Path = ROOT) -> list[tuple[str, Path]]:
    items: dict[str, Path] = {}

    for fname in ROOT_ALLOW_FILES + SEED_ALLOW_FILES:
        fp = root / fname
        if fp.is_file():
            items[fname] = fp

    pkg_dir = root / "poe2_companion"
    if pkg_dir.is_dir():
        for fp in sorted(pkg_dir.rglob("*")):
            if not fp.is_file():
                continue
            rel = fp.relative_to(root).as_posix()
            if any(part in FORBIDDEN_PARTS for part in fp.relative_to(root).parts):
                continue
            if fp.suffix.lower() == ".py" or fp.name == "app_icon.ico":
                items[rel] = fp

    for subdir, exts in (
        ("tests", {".py"}),
        ("scripts", {".ps1", ".py"}),
        (".github/workflows", {".yml", ".yaml"}),
    ):
        dpath = root / subdir
        if not dpath.is_dir():
            continue
        for fp in sorted(dpath.rglob("*")):
            if not fp.is_file():
                continue
            if any(part in FORBIDDEN_PARTS for part in fp.relative_to(root).parts):
                continue
            if fp.suffix.lower() in exts:
                items[fp.relative_to(root).as_posix()] = fp

    # Barrera dura de seguridad
    verified: list[tuple[str, Path]] = []
    for rel, fp in sorted(items.items()):
        parts = rel.split("/")
        if any(p in FORBIDDEN_PARTS for p in parts):
            raise RuntimeError(f"SEGURIDAD: ruta prohibida detectada: {rel}")
        if rel.startswith("build_seed_data/") and rel not in SEED_ALLOW_SET:
            raise RuntimeError(f"SEGURIDAD: archivo seed no permitido detectado: {rel}")
        if fp.name.lower() in FORBIDDEN_NAMES or fp.suffix.lower() in FORBIDDEN_EXTS:
            raise RuntimeError(f"SEGURIDAD: archivo prohibido detectado: {rel}")
        if fp.suffix.lower() in {".py", ".ps1", ".md", ".txt", ".yml", ".yaml", ".spec"}:
            txt = fp.read_text(encoding="utf-8", errors="ignore")
            for pat in SECRET_PATTERNS:
                if pat.search(txt):
                    raise RuntimeError(f"SEGURIDAD: posible token/secreto detectado en {rel}")
        verified.append((rel, fp))
    return verified


def _run_gh_api(gh_exe: str, args: list[str], json_body: dict | None = None) -> dict | list:
    cmd = [gh_exe, "api"] + args
    tmp_path: Path | None = None
    try:
        if json_body is not None:
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json", delete=False) as tf:
                json.dump(json_body, tf)
                tmp_path = Path(tf.name)
            cmd += ["--input", str(tmp_path)]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if proc.returncode != 0:
            raise RuntimeError(f"gh api fallo ({proc.returncode}): {proc.stderr.strip() or proc.stdout.strip()}")
        out = (proc.stdout or "").strip()
        return json.loads(out) if out else {}
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def _find_gh() -> str:
    plugin_gh = Path(r"C:\Users\itach\.gemini\config\plugins\github\skills\github\scripts\gh.cmd")
    if plugin_gh.is_file():
        return str(plugin_gh)
    return "gh"


def sync_to_github(repo: str, branch: str = "main", message: str = "Sync open-source release", gh_exe: str = "") -> None:
    gh = gh_exe or _find_gh()
    files = collect_open_source_files(ROOT)
    print(f"OPEN_SOURCE_FILES={len(files)}")

    # Verificar si ya existe la rama; si el repo está vacío, inicializar con README.md
    parent_commit = ""
    remote_blobs: dict[str, str] = {}
    base_tree_sha = ""
    try:
        ref = _run_gh_api(gh, [f"repos/{repo}/git/ref/heads/{branch}"])
        if isinstance(ref, dict) and ref.get("object", {}).get("sha"):
            parent_commit = str(ref["object"]["sha"])
            commit_obj = _run_gh_api(gh, [f"repos/{repo}/git/commits/{parent_commit}"])
            if isinstance(commit_obj, dict):
                base_tree_sha = str(commit_obj.get("tree", {}).get("sha") or "")
            if base_tree_sha:
                tree_obj = _run_gh_api(gh, [f"repos/{repo}/git/trees/{base_tree_sha}?recursive=1"])
                if isinstance(tree_obj, dict):
                    for entry in tree_obj.get("tree") or []:
                        if entry.get("type") == "blob":
                            remote_blobs[str(entry["path"])] = str(entry["sha"])
    except RuntimeError:
        readme_bytes = (ROOT / "README.md").read_bytes()
        init_res = _run_gh_api(
            gh,
            ["-X", "PUT", f"repos/{repo}/contents/README.md"],
            json_body={
                "message": "Initial commit",
                "content": base64.b64encode(readme_bytes).decode("ascii"),
                "branch": branch,
            },
        )
        if isinstance(init_res, dict) and init_res.get("commit", {}).get("sha"):
            parent_commit = str(init_res["commit"]["sha"])
        ref = _run_gh_api(gh, [f"repos/{repo}/git/ref/heads/{branch}"])
        if isinstance(ref, dict) and ref.get("object", {}).get("sha"):
            parent_commit = str(ref["object"]["sha"])
        remote_blobs["README.md"] = git_blob_sha1(readme_bytes)

    tree_entries: list[dict[str, str]] = []
    uploaded = 0
    for rel, fp in files:
        data = fp.read_bytes()
        local_sha = git_blob_sha1(data)
        if remote_blobs.get(rel) == local_sha:
            tree_entries.append({"path": rel, "mode": "100644", "type": "blob", "sha": local_sha})
            continue
        blob_res = _run_gh_api(
            gh,
            ["-X", "POST", f"repos/{repo}/git/blobs"],
            json_body={"content": base64.b64encode(data).decode("ascii"), "encoding": "base64"},
        )
        blob_sha = str(blob_res["sha"]) if isinstance(blob_res, dict) else ""
        if not blob_sha:
            raise RuntimeError(f"No se pudo crear blob para {rel}")
        tree_entries.append({"path": rel, "mode": "100644", "type": "blob", "sha": blob_sha})
        uploaded += 1
        print(f"  + {rel}")

    if uploaded == 0 and len(remote_blobs) == len(files):
        print("SYNC_NO_CHANGES")
        return

    new_tree = _run_gh_api(gh, ["-X", "POST", f"repos/{repo}/git/trees"], json_body={"tree": tree_entries})
    tree_sha = str(new_tree["sha"])
    commit_payload: dict = {"message": message, "tree": tree_sha}
    if parent_commit:
        commit_payload["parents"] = [parent_commit]
    new_commit = _run_gh_api(gh, ["-X", "POST", f"repos/{repo}/git/commits"], json_body=commit_payload)
    commit_sha = str(new_commit["sha"])
    _run_gh_api(
        gh,
        ["-X", "PATCH", f"repos/{repo}/git/refs/heads/{branch}"],
        json_body={"sha": commit_sha, "force": False},
    )
    print(f"SYNC_OK repo={repo} branch={branch} commit={commit_sha[:10]} uploaded={uploaded}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", default="Llomla/poe2-companion")
    parser.add_argument("--branch", default="main")
    parser.add_argument("--message", default="Sync open-source code")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.dry_run:
        files = collect_open_source_files(ROOT)
        for rel, _ in files:
            print(rel)
        print(f"DRY_RUN_TOTAL={len(files)}")
        return 0
    sync_to_github(args.repo, branch=args.branch, message=args.message)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
