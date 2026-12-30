"""Funciones puras de texto y utilidades ligeras usadas por la UI principal."""
from __future__ import annotations

import html as _html_lib
import re
from typing import Optional

from .models import BuildGuide, SkillGroup

# Delimitador explícito para conservar SkillGroup.notes al editar gemas en la UI.
SKILL_NOTES_SEPARATOR = " // NOTAS: "


def encode_skill_group(sg: SkillGroup) -> str:
    """Serializa un grupo de gemas conservando sus notas."""
    line = (sg.main_skill or "").strip()
    if sg.supports:
        line += ": " + ", ".join(s.strip() for s in sg.supports if s.strip())
    if sg.notes:
        line += SKILL_NOTES_SEPARATOR + sg.notes.strip()
    return line


def decode_skill_line(line: str) -> Optional[SkillGroup]:
    """Reconstruye un SkillGroup desde una línea del editor de etapas."""
    raw = (line or "").strip()
    if not raw:
        return None

    body, sep, notes = raw.partition(SKILL_NOTES_SEPARATOR)
    notes = notes.strip() if sep else ""

    if ":" in body:
        main_s, rest = body.split(":", 1)
        supports = [x.strip() for x in rest.split(",") if x.strip()]
        main_s = main_s.strip()
    else:
        main_s = body.strip()
        supports = []

    if not main_s:
        return None
    return SkillGroup(main_skill=main_s, supports=supports, notes=notes)


def _split_title_and_subtitle(raw: str) -> tuple[str, str]:
    """Separa 'Maul (Generador de Rage)' en ('Maul', 'Generador de Rage') para tarjetas limpias."""
    m = re.match(r"^([^(]+?)\s*\(([^)]+)\)\s*$", (raw or "").strip())
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return (raw or "").strip(), ""


_POE2_LAST_PID: int = 0


def _is_poe2_process_running() -> bool:
    """Comprueba de forma ligera si Path of Exile 2 está corriendo (Win32 O(1) + caché de PID)."""
    global _POE2_LAST_PID
    import sys

    if sys.platform == "win32":
        try:
            import ctypes

            if ctypes.windll.user32.FindWindowW("POEWindowClass", None):
                return True
        except Exception:
            pass
    try:
        import psutil

        if _POE2_LAST_PID > 0:
            try:
                p = psutil.Process(_POE2_LAST_PID)
                if p.is_running() and "pathofexile" in (p.name() or "").lower():
                    return True
            except Exception:
                _POE2_LAST_PID = 0

        for proc in psutil.process_iter(["pid", "name"]):
            pname = (proc.info.get("name") or "").lower()
            if "pathofexile" in pname:
                _POE2_LAST_PID = int(proc.info.get("pid") or 0)
                return True
    except Exception:
        pass
    return False


def _clear_layout(layout) -> None:
    while layout.count():
        child = layout.takeAt(0)
        w = child.widget()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        elif child.layout():
            _clear_layout(child.layout())


def _find_matching_quest_choice_for_zone(zone_name: str, build: Optional[BuildGuide]) -> str:
    if not zone_name or not build or not build.quest_choices:
        return ""
    z_low = zone_name.strip().lower()
    keywords_by_zone = {
        "valley of the titans": ("valley of the titan", "reliquia", "charm", "altar"),
        "the venom crypts": ("venom crypt", "servi", "poción", "ailment", "stun"),
        "venom crypts": ("venom crypt", "servi", "poción", "ailment", "stun"),
        "abandoned prison": ("abandoned prison", "goddess", "flask", "frasco"),
        "halls of the dead": ("halls of the dead", "tatuaje", "tattoo"),
    }
    for zk, kws in keywords_by_zone.items():
        if zk in z_low:
            for qc in build.quest_choices:
                ql = qc.lower()
                if any(k in ql for k in kws):
                    return qc
    return ""


def _html(s: str) -> str:
    return _html_lib.escape(str(s or ""))
