from __future__ import annotations

import base64
import json
import re
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zlib
from collections import Counter
from functools import lru_cache
from html.parser import HTMLParser
from typing import Any, Optional

from .models import BuildGuide, BuildStage, SkillGroup
from .storage import DATA_DIR

# Clases y Ascendencias conocidas en Path of Exile 2
POE2_ASCENDANCIES: dict[str, str] = {
    # Warrior
    "titan": "Warrior",
    "warbringer": "Warrior",
    "smith of kitava": "Warrior",
    # Witch
    "infernalist": "Witch",
    "blood mage": "Witch",
    "lich": "Witch",
    # Sorceress
    "stormweaver": "Sorceress",
    "chronomancer": "Sorceress",
    # Ranger
    "deadeye": "Ranger",
    "pathfinder": "Ranger",
    # Mercenary
    "witchhunter": "Mercenary",
    "gemling legionnaire": "Mercenary",
    "tactician": "Mercenary",
    # Monk
    "invoker": "Monk",
    "acolyte of chayula": "Monk",
    # Druid
    "shaman": "Druid",
    "oracle": "Druid",
    # Huntress
    "amazon": "Huntress",
    "ritualist": "Huntress",
    # Shadow
    "assassin": "Shadow",
    "asesino": "Shadow",
    "infiltrator": "Shadow",
    "infiltrador": "Shadow",
    "trickster": "Shadow",
    "saboteur": "Shadow",
    # Sorceress (1.0)
    "disciple of varashta": "Sorceress",
    # Huntress (1.0)
    "spirit walker": "Huntress",
    # Monk (1.0)
    "martial artist": "Monk",
    # Duelist
    "master at arms": "Duelist",
    "knight": "Duelist",
    "gladiator": "Duelist",
    "slayer": "Duelist",
    "champion": "Duelist",
    # Marauder / Templar
    "chieftain": "Marauder",
    "berserker": "Marauder",
    "juggernaut": "Marauder",
    "inquisitor": "Templar",
    "hierophant": "Templar",
    "guardian": "Templar",
}

# Nombres tal como aparecen en el árbol oficial (tree.lua / classes_visual).
POE2_ASCENDANCY_OFFICIAL: dict[str, str] = {
    "assassin": "Assassin",
    "infiltrator": "Infiltrator",
    "infernalist": "Infernalist",
    "blood mage": "Blood Mage",
    "lich": "Lich",
    "stormweaver": "Stormweaver",
    "chronomancer": "Chronomancer",
    "disciple of varashta": "Disciple of Varashta",
    "titan": "Titan",
    "warbringer": "Warbringer",
    "smith of kitava": "Smith of Kitava",
    "deadeye": "Deadeye",
    "pathfinder": "Pathfinder",
    "amazon": "Amazon",
    "ritualist": "Ritualist",
    "spirit walker": "Spirit Walker",
    "tactician": "Tactician",
    "witchhunter": "Witchhunter",
    "gemling legionnaire": "Gemling Legionnaire",
    "invoker": "Invoker",
    "acolyte of chayula": "Acolyte of Chayula",
    "martial artist": "Martial Artist",
    "shaman": "Shaman",
    "oracle": "Oracle",
    "master at arms": "Master at Arms",
    "knight": "Knight",
}

_ASCENDANCY_ALIASES: dict[str, str] = {
    "infiltrador": "infiltrator",
    "asesino": "assassin",
    "discipula de varashta": "disciple of varashta",
    "caminante espiritual": "spirit walker",
    "artista marcial": "martial artist",
}


def canonical_ascendancy_name(value: str) -> str:
    """Normaliza 'Infiltrador'/'infiltrator' al nombre oficial del árbol ('Infiltrator')."""
    raw = (value or "").strip()
    if not raw:
        return ""
    key = unicodedata.normalize("NFKD", raw.lower()).encode("ascii", "ignore").decode("ascii")
    key = re.sub(r"[^a-z0-9]+", " ", key).strip()
    key = re.sub(r"\s+", " ", key)
    key = _ASCENDANCY_ALIASES.get(key, key)
    return POE2_ASCENDANCY_OFFICIAL.get(key, raw)

POE2_CLASSES = [
    "Warrior",
    "Witch",
    "Sorceress",
    "Ranger",
    "Mercenary",
    "Monk",
    "Druid",
    "Huntress",
    "Duelist",
    "Shadow",
    "Templar",
    "Marauder",
]


def detect_class_and_ascendancy(text: str) -> tuple[str, str]:
    low = (text or "").lower()
    mentions: list[tuple[int, str, str]] = []
    for asc_low, cls_name in POE2_ASCENDANCIES.items():
        m = re.search(rf"\b{re.escape(asc_low)}\b", low)
        if m:
            mentions.append((m.start(), asc_low, cls_name))
    if mentions:
        # Si el texto menciona varias (ej. título antiguo "Assassin" + tags "Infiltrator"),
        # gana la que aparece primero; el árbol real puede corregirla después.
        _, asc_low, cls_name = min(mentions, key=lambda item: item[0])
        return cls_name, canonical_ascendancy_name(asc_low)
    for cls_name in POE2_CLASSES:
        if re.search(rf"\b{re.escape(cls_name.lower())}\b", low):
            return cls_name, ""
    return "", ""


_TREE_ASC_BY_ID_CACHE: Optional[dict[int, str]] = None


def _tree_ascendancy_by_id() -> dict[int, str]:
    """Mapa ID numérico -> Ascendencia oficial desde el árbol 1.0 local."""
    global _TREE_ASC_BY_ID_CACHE
    if _TREE_ASC_BY_ID_CACHE:
        return _TREE_ASC_BY_ID_CACHE
    path = DATA_DIR / "poe2_tree_1_0_v3.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    out: dict[int, str] = {}
    for sid, nd in (data.get("nodes") or {}).items():
        if not isinstance(nd, dict):
            continue
        asc = str(nd.get("asc") or "").strip()
        if not asc:
            continue
        try:
            out[int(sid)] = canonical_ascendancy_name(asc)
        except (TypeError, ValueError):
            continue
    if out:
        _TREE_ASC_BY_ID_CACHE = out
    return out


def infer_ascendancy_from_passive_lines(passives_lines: list[str]) -> str:
    """Deduce la Ascendencia real de una captura a partir de los IDs de sus nodos.

    Los ``selectedSlugs`` de Mobalytics incluyen los nodos de Ascendencia activa.
    Cruzarlos con el árbol oficial evita quedarse con el título antiguo de la build
    (por ejemplo "Assassin" cuando el árbol ya es "Infiltrator").
    """
    id_to_asc = _tree_ascendancy_by_id()
    if not id_to_asc:
        return ""
    votes: Counter[str] = Counter()
    for raw in passives_lines:
        line = str(raw or "")
        if "Nodos Árbol IDs" not in line:
            continue
        for token in re.findall(r"\b\d{1,6}\b", line):
            asc = id_to_asc.get(int(token))
            if asc:
                votes[asc] += 1
    if not votes:
        return ""
    return votes.most_common(1)[0][0]


def infer_ascendancy_from_stages(stages: list[Any]) -> str:
    lines: list[str] = []
    for st in stages:
        if isinstance(st, dict):
            lines.extend(str(x) for x in (st.get("passives") or []))
    return infer_ascendancy_from_passive_lines(lines)


def infer_level_range_from_label(label: str, index: int = 0, total: int = 1) -> tuple[int, int, list[str]]:
    """Infiere rango de niveles y palabras clave de acto/zona a partir del nombre de una variante o sección."""
    low = (label or "").lower()
    zones: list[str] = []

    # Rango explícito tipo "Lvl 1-20", "Level 15 - 35", "1-25" (evita confundir "PoE 2 Endgame" o "T15 Maps")
    if "act 1" not in low and "acto 1" not in low and "act 2" not in low and "acto 2" not in low and "act 3" not in low and "acto 3" not in low and "act 4" not in low and "acto 4" not in low:
        m = re.search(
            r"(?<!\.)\b(?:lvl?|level|nivel(?:es)?)?\s*(\d{1,2})\s*(?:[-–]|\b(?:to|a)\b)\s*(\d{1,3})\b(?!\.)",
            low,
        )
        if m:
            lo, hi = int(m.group(1)), int(m.group(2))
            if 1 <= lo <= hi <= 100:
                return lo, hi, zones

    m_to_maps = re.search(
        r"(?:lvl?|level|nivel)?\s*(\d{1,2})\s*(?:[-–]|\b(?:to|a)\b)\s*(?:maps?|mapping|endgame)",
        low,
    )
    if m_to_maps:
        lo = int(m_to_maps.group(1))
        if 1 <= lo <= 65:
            return lo, 65, zones

    m_plus = re.search(r"(?:lvl?|level|nivel)\s*(\d{1,2})\s*\+", low)
    if m_plus:
        lo = int(m_plus.group(1))
        if 1 <= lo <= 100:
            return lo, 100, zones

    act_ranges = {
        1: (1, 16, "Act 1"),
        2: (16, 32, "Act 2"),
        3: (32, 45, "Act 3"),
        4: (45, 58, "Act 4"),
    }
    found_acts = [n for n in (1, 2, 3, 4) if (f"act {n}" in low or f"acto {n}" in low)]
    if found_acts:
        lo_act, hi_act = min(found_acts), max(found_acts)
        for n in range(lo_act, hi_act + 1):
            zones.append(act_ranges[n][2])
        lo_lvl = act_ranges[lo_act][0]
        hi_lvl = act_ranges[hi_act][1]
        if "interlude" in low or "cruel" in low:
            zones.append("Interlude")
            hi_lvl = max(hi_lvl, 65)
        return lo_lvl, hi_lvl, zones

    if "interlude" in low or "cruel" in low:
        zones.append("Interlude")
        return 55, 65, zones

    if any(k in low for k in ("early", "starter", "leveling", "levelling", "campaign", "inicio")):
        if total >= 2 and index == 0:
            return 1, 45, zones
        return 1, 55, zones

    if any(k in low for k in ("mid", "transition", "early endgame", "early mapping")):
        return 45, 72, zones

    if any(k in low for k in ("endgame", "end game", "late", "bis", "uber", "pinnacle", "mapping", "maps")):
        return 65, 100, zones

    # Si hay varias etapas sin pistas claras, repartirlas proporcionalmente
    if total > 1:
        step = max(15, 90 // total)
        lo = 1 + index * step
        hi = 100 if index == total - 1 else min(99, (index + 1) * step)
        return lo, hi, zones

    return 1, 100, zones


def detect_uniques_in_text(text: str, known_uniques: Optional[set[str]] = None) -> list[str]:
    """Cruza un texto con el catálogo de 844 únicos en inglés de PoE 2."""
    if not text or not known_uniques:
        return []
    found: list[str] = []
    seen: set[str] = set()
    low_text = text.lower()
    # Ordenar de más largo a más corto para evitar falsos positivos con nombres cortos comunes
    for u in sorted(known_uniques, key=len, reverse=True):
        if len(u) < 5:
            continue
        ul = u.lower()
        if ul in low_text and ul not in seen:
            if re.search(rf"(?<![a-z0-9]){re.escape(ul)}(?![a-z0-9])", low_text):
                seen.add(ul)
                found.append(u)
    return found[:25]


# ==============================================================================
# 1. IMPORTADOR DE CÓDIGOS DE PATH OF BUILDING 2 (PoB 2)
# ==============================================================================
def looks_like_pob_code(text: str) -> bool:
    s = (text or "").strip()
    if not s or " " in s or "\n" in s or len(s) < 40:
        return False
    return s.startswith("eN") or bool(re.match(r"^[A-Za-z0-9_\-+/=]+$", s))


_POBBIN_URL_RE = re.compile(
    r"^(?:https?://)?(?:www\.)?(?:pobb\.in/(?:u/[^/\s]+/)?[A-Za-z0-9_-]{4,}|poe\.ninja/(?:poe2/)?pob/[A-Za-z0-9_-]{4,}|pastebin\.com/(?:raw/)?[A-Za-z0-9_-]{4,})(?:[/?#].*)?$",
    re.IGNORECASE,
)
_MAXROLL_URL_RE = re.compile(
    r"^(?:https?://)?(?:www\.)?maxroll\.gg/poe2/(?:build-guides|planner|pob)/[^\s]+$",
    re.IGNORECASE,
)
_POENINJA_BUILD_URL_RE = re.compile(
    r"^(?:https?://)?(?:www\.)?poe\.ninja/(?:poe2/)?builds/[^\s]+$",
    re.IGNORECASE,
)


def looks_like_pobbin_url(text: str) -> bool:
    s = (text or "").strip()
    if not s or " " in s or "\n" in s:
        return False
    return bool(_POBBIN_URL_RE.match(s))


def looks_like_maxroll_url(text: str) -> bool:
    s = (text or "").strip()
    if not s or " " in s or "\n" in s:
        return False
    return bool(_MAXROLL_URL_RE.match(s))


def looks_like_poeninja_build_url(text: str) -> bool:
    s = (text or "").strip()
    if not s or " " in s or "\n" in s:
        return False
    return bool(_POENINJA_BUILD_URL_RE.match(s))


def looks_like_external_build_url(text: str) -> bool:
    return looks_like_pobbin_url(text) or looks_like_maxroll_url(text) or looks_like_poeninja_build_url(text)


def parse_maxroll_or_poeninja_html(html: str, source_url: str = "") -> BuildGuide:
    """Parsea HTML de Maxroll o poe.ninja en un BuildGuide (sin requerir red)."""
    raw_html = str(html or "")
    is_ninja = "poe.ninja" in (source_url or "").lower()
    src_name = "poe.ninja" if is_ninja else "Maxroll"
    src_tag = "poeninja" if is_ninja else "maxroll"

    # Si el HTML embebe un código PoB 2, usarlo directamente (máxima fidelidad)
    m_pob = re.search(r"\b(eN[A-Za-z0-9_\-+/=]{60,})\b", raw_html)
    if m_pob:
        try:
            g = parse_pob2_code(m_pob.group(1), source_url=source_url)
            g.author = g.author or src_name
            g.import_source = src_tag
            return g
        except Exception:
            pass

    title = ""
    m_title = re.search(r"<title[^>]*>(.*?)</title>", raw_html, re.IGNORECASE | re.DOTALL)
    if m_title:
        title = re.sub(r"\s+", " ", m_title.group(1)).strip()
        title = re.sub(r"\s*[-|–]\s*(?:Maxroll\.gg|Maxroll|poe\.ninja).*$", "", title, flags=re.IGNORECASE).strip()

    extra_lines: list[str] = []
    m_next = re.search(r'<script[^>]+id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>', raw_html, re.IGNORECASE | re.DOTALL)
    if m_next:
        try:
            nd = json.loads(m_next.group(1))
            if isinstance(nd, dict):
                def _walk_strings(obj: Any, depth: int = 0) -> None:
                    if depth > 6 or len(extra_lines) >= 160:
                        return
                    if isinstance(obj, str):
                        s = obj.strip()
                        if 3 <= len(s) <= 120 and not s.startswith(("http", "{", "[")):
                            extra_lines.append(s)
                    elif isinstance(obj, dict):
                        for k, v in obj.items():
                            if str(k).lower() in ("name", "title", "class", "ascendancy", "skills", "activeskills", "items", "uniques", "summary", "notes"):
                                _walk_strings(v, depth + 1)
                            elif depth < 3 and isinstance(v, (dict, list)):
                                _walk_strings(v, depth + 1)
                    elif isinstance(obj, list):
                        for el in obj[:40]:
                            _walk_strings(el, depth + 1)
                _walk_strings(nd)
        except Exception:
            pass

    cleaned_html = re.sub(r"<(?:script|style|noscript|svg)[^>]*>.*?</(?:script|style|noscript|svg)>", "\n", raw_html, flags=re.IGNORECASE | re.DOTALL)
    cleaned_html = re.sub(r"<(?:br|p|div|li|h[1-6]|tr)[^>]*>", "\n", cleaned_html, flags=re.IGNORECASE)
    text_only = re.sub(r"<[^>]+>", " ", cleaned_html)
    import html as _html_mod
    text_only = _html_mod.unescape(text_only)
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text_only.splitlines() if ln.strip()]
    if extra_lines:
        lines = extra_lines + lines

    guide = _parse_structured_text_lines(lines, title=title, source_url=source_url)
    guide.author = src_name
    guide.import_source = src_tag
    if not guide.title or guide.title == "Build Importada de Mobalytics":
        guide.title = title or f"Build Importada de {src_name}"
    return guide


def fetch_maxroll_or_poeninja_build(url: str, timeout: float = 12.0) -> BuildGuide:
    norm_url = (url or "").strip()
    if not norm_url.lower().startswith(("http://", "https://")):
        norm_url = "https://" + norm_url
    req = urllib.request.Request(
        norm_url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Encoding": "gzip",
        },
    )
    try:
        from .app_security import read_bounded_http_response

        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = read_bounded_http_response(resp, max_bytes=15 * 1024 * 1024).decode("utf-8", errors="ignore")
    except Exception as exc:
        raise ValueError(
            f"No se pudo descargar la página ({exc}).\n"
            "Consejo: abre la guía en tu navegador, copia el texto (Ctrl+A, Ctrl+C) y usa '📋 Pegar PoB 2 / Texto Web'."
        ) from exc

    low = body[:4000].lower()
    if "just a moment..." in low or "cf-challenge" in low or "enable javascript and cookies" in low:
        raise ValueError(
            "La web está protegida por verificación anti-bot.\n"
            "Consejo: ábrela en tu navegador, copia el texto (Ctrl+A, Ctrl+C) y usa '📋 Pegar PoB 2 / Texto Web'."
        )
    return parse_maxroll_or_poeninja_html(body, source_url=norm_url)


def fetch_pobbin_code(url: str, timeout: float = 10.0) -> str:
    """Descarga el código PoB 2 raw desde pobb.in, poe.ninja/pob o pastebin.com."""
    s = (url or "").strip()
    if not s:
        raise ValueError("URL de pobb.in / PoB 2 vacía.")
    if not s.lower().startswith(("http://", "https://")):
        s = "https://" + s
    parsed = urllib.parse.urlparse(s)
    host = (parsed.netloc or "").lower().removeprefix("www.")
    path = (parsed.path or "").strip("/")
    seg = path.split("/")

    if host == "pobb.in":
        if len(seg) >= 3 and seg[0].lower() == "u":
            raw_url = f"https://pobb.in/u/{urllib.parse.quote(seg[1])}/{urllib.parse.quote(seg[2])}/raw"
        else:
            paste_id = seg[0] if seg else ""
            if not paste_id:
                raise ValueError("Link de pobb.in inválido.")
            raw_url = f"https://pobb.in/{urllib.parse.quote(paste_id)}/raw"
    elif host == "pastebin.com":
        paste_id = seg[1] if len(seg) >= 2 and seg[0].lower() == "raw" else (seg[0] if seg else "")
        if not paste_id:
            raise ValueError("Link de pastebin inválido.")
        raw_url = f"https://pastebin.com/raw/{urllib.parse.quote(paste_id)}"
    elif host == "poe.ninja":
        clean_path = path.removesuffix("/raw")
        raw_url = f"https://poe.ninja/{clean_path}/raw"
    else:
        raise ValueError(f"Host no soportado para PoB 2: {host}")

    req = urllib.request.Request(
        raw_url,
        headers={"User-Agent": "PoE2Companion/1.0", "Accept": "text/plain, text/html, */*", "Accept-Encoding": "gzip"},
    )
    from .app_security import read_bounded_http_response

    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = read_bounded_http_response(resp, max_bytes=10 * 1024 * 1024).decode("utf-8", errors="ignore").strip()

    if body.startswith("<PathOfBuilding") or looks_like_pob_code(body):
        return body

    # Fallback para respuestas HTML (ej. textarea con el código base64)
    m_ta = re.search(r"<textarea[^>]*>\s*(eN[A-Za-z0-9_\-+/=\s]+?)\s*</textarea>", body, re.IGNORECASE)
    if m_ta:
        cand = re.sub(r"\s+", "", m_ta.group(1))
        if looks_like_pob_code(cand):
            return cand
    m_code = re.search(r"\b(eN[A-Za-z0-9_\-+/=]{40,})\b", body)
    if m_code:
        return m_code.group(1)
    raise ValueError("No se encontró un código PoB 2 válido en ese enlace.")


def import_pob2_from_input(text_or_url: str) -> BuildGuide:
    s = (text_or_url or "").strip()
    if looks_like_maxroll_url(s) or looks_like_poeninja_build_url(s):
        return fetch_maxroll_or_poeninja_build(s)
    if looks_like_pobbin_url(s):
        norm_url = s if s.lower().startswith(("http://", "https://")) else ("https://" + s)
        code = fetch_pobbin_code(norm_url)
        return parse_pob2_code(code, source_url=norm_url)
    return parse_pob2_code(s)


_POB_SLOT_TO_APP_SLOT: dict[str, str] = {
    "weapon 1": "weapon",
    "weapon 1 swap": "weapon",
    "weapon 2": "offhand",
    "helmet": "helmet",
    "body armour": "chest",
    "gloves": "gloves",
    "boots": "boots",
    "amulet": "amulet",
    "ring 1": "ring1",
    "ring 2": "ring2",
    "belt": "belt",
}


def _parse_pob_item_to_recommended_entry(raw_text: str) -> Optional[dict[str, Any]]:
    lines = [ln.strip() for ln in (raw_text or "").splitlines() if ln.strip()]
    if not lines:
        return None
    rarity = "Rare"
    idx = 0
    if lines[0].upper().startswith("RARITY:"):
        r_raw = lines[0].split(":", 1)[1].strip().title()
        rarity = r_raw if r_raw in ("Unique", "Rare", "Magic", "Normal") else "Rare"
        idx = 1
    if idx >= len(lines):
        return None
    name = lines[idx]
    base_type = ""
    mods_start = idx + 1
    if idx + 1 < len(lines) and ":" not in lines[idx + 1] and not re.match(r"^(?:Unique ID|Item Level|LevelReq|Implicits|Variant|Selected Variant|Sockets|Quality|Radius|Prefix|Suffix)", lines[idx + 1], re.IGNORECASE):
        base_type = lines[idx + 1]
        mods_start = idx + 2
    mods: list[str] = []
    for ln in lines[mods_start:]:
        low = ln.lower()
        if low.startswith((
            "unique id:", "item level:", "levelreq:", "implicits:", "variant:",
            "selected variant:", "sockets:", "quality:", "radius:", "shaper", "elder",
            "crusader", "hunter", "redeemer", "warlord", "crafted:", "prefix:", "suffix:",
            "corrupted", "armour:", "evasion:", "energy shield:", "armourbasepercentile:",
        )):
            continue
        cleaned = re.sub(r"^\{[^}]+\}\s*", "", ln).strip()
        if len(cleaned) >= 4 and not cleaned.startswith("----"):
            mods.append(cleaned)
        if len(mods) >= 8:
            break
    return {
        "name": name,
        "base_type": base_type or name,
        "rarity": rarity,
        "mods": mods,
    }


def parse_pob2_code(code: str, source_url: str = "") -> BuildGuide:
    raw = (code or "").strip().lstrip("\ufeff")
    if raw.startswith("<"):
        root = ET.fromstring(raw)
    else:
        raw = raw.replace("-", "+").replace("_", "/")
        pad = (-len(raw)) % 4
        if pad:
            raw += "=" * pad
        xml_bytes = zlib.decompress(base64.b64decode(raw))
        root = ET.fromstring(xml_bytes.decode("utf-8", errors="ignore"))

    build_el = root.find("Build")
    cls_name = build_el.attrib.get("className", "") if build_el is not None else ""
    asc_name = canonical_ascendancy_name(
        build_el.attrib.get("ascendClassName", "") if build_el is not None else ""
    )
    lvl_str = build_el.attrib.get("level", "1") if build_el is not None else "1"

    notes_el = root.find("Notes")
    global_notes = (notes_el.text or "").strip() if notes_el is not None else ""

    # Extraer ítems únicos y equipo equipado (<Items> -> <Item>, <ItemSet> -> <Slot>)
    uniques: list[str] = []
    seen_u: set[str] = set()
    items_by_id: dict[str, dict[str, Any]] = {}
    recommended_gear: dict[str, dict[str, Any]] = {}
    items_el = root.find("Items")
    if items_el is not None:
        for item_el in items_el.findall("Item"):
            it_txt = (item_el.text or "").strip()
            it_id = str(item_el.attrib.get("id") or "").strip()
            parsed_rec = _parse_pob_item_to_recommended_entry(it_txt)
            if it_id and parsed_rec is not None:
                items_by_id[it_id] = parsed_rec
            lines = [ln.strip() for ln in it_txt.splitlines() if ln.strip()]
            if any(ln.upper().startswith("RARITY: UNIQUE") for ln in lines[:3]):
                # En PoB el nombre del único suele ir justo después de Rarity: UNIQUE
                for i, ln in enumerate(lines):
                    if ln.upper().startswith("RARITY: UNIQUE") and i + 1 < len(lines):
                        uname = lines[i + 1]
                        if uname.lower() not in seen_u:
                            seen_u.add(uname.lower())
                            uniques.append(uname)
                        break

        active_set_id = str(items_el.attrib.get("activeItemSet") or "").strip()
        item_sets = items_el.findall("ItemSet")
        chosen_set = None
        for iset in item_sets:
            if active_set_id and str(iset.attrib.get("id") or "").strip() == active_set_id:
                chosen_set = iset
                break
        if chosen_set is None and item_sets:
            chosen_set = item_sets[0]
        slot_elements = list(chosen_set.findall("Slot")) if chosen_set is not None else list(items_el.findall("Slot"))
        for slot_el in slot_elements:
            raw_slot = str(slot_el.attrib.get("name") or "").strip().lower()
            app_slot = _POB_SLOT_TO_APP_SLOT.get(raw_slot, "")
            iid = str(slot_el.attrib.get("itemId") or "").strip()
            if app_slot and iid and iid in items_by_id and app_slot not in recommended_gear:
                recommended_gear[app_slot] = dict(items_by_id[iid])

    # Extraer grupos de habilidades (<Skills> -> <SkillSet> o <Skill>)
    skill_sets: list[tuple[str, list[SkillGroup]]] = []
    skills_root = root.find("Skills")
    if skills_root is not None:
        ssets = skills_root.findall("SkillSet")
        if ssets:
            for ss in ssets:
                ss_title = ss.attrib.get("title", "General")
                groups = _extract_pob_skill_groups(ss.findall("Skill"))
                if groups:
                    skill_sets.append((ss_title, groups))
        else:
            groups = _extract_pob_skill_groups(skills_root.findall("Skill"))
            if groups:
                skill_sets.append(("General", groups))

    # Extraer árboles pasivos (<Tree> -> <Spec>) + <WeaponSet1>/<WeaponSet2> (PoB2)
    tree_specs: list[tuple[str, list[str], list[int], list[int]]] = []
    tree_root = root.find("Tree")
    if tree_root is not None:
        for idx, spec in enumerate(tree_root.findall("Spec")):
            title = spec.attrib.get("title") or f"Árbol {idx + 1}"
            nodes_attr = spec.attrib.get("nodes", "")
            node_ids = [n.strip() for n in nodes_attr.split(",") if n.strip() and n.strip().lstrip("-").isdigit()]

            def _parse_ws_attr(raw_s: str) -> list[int]:
                out_w: list[int] = []
                seen_w: set[int] = set()
                for tok in re.findall(r"\b\d{1,6}\b", raw_s or ""):
                    iv = int(tok)
                    if iv > 0 and iv not in seen_w:
                        seen_w.add(iv)
                        out_w.append(iv)
                return out_w

            ws1_ids: list[int] = _parse_ws_attr(spec.attrib.get("weaponSet1", ""))
            ws2_ids: list[int] = _parse_ws_attr(spec.attrib.get("weaponSet2", ""))
            for child in spec:
                tag_low = str(child.tag or "").lower()
                if tag_low == "weaponset1":
                    for iv in _parse_ws_attr(child.attrib.get("nodes", "")):
                        if iv not in ws1_ids:
                            ws1_ids.append(iv)
                elif tag_low == "weaponset2":
                    for iv in _parse_ws_attr(child.attrib.get("nodes", "")):
                        if iv not in ws2_ids and iv not in ws1_ids:
                            ws2_ids.append(iv)
            # Asegurar que node_ids incluya todos los de arma 1 y arma 2
            seen_n = set(node_ids)
            for iv in ws1_ids + ws2_ids:
                s_iv = str(iv)
                if s_iv not in seen_n:
                    seen_n.add(s_iv)
                    node_ids.append(s_iv)

            summary: list[str] = []
            if node_ids:
                # Línea resoluble por tree_data.extract_target_nodes_from_stage()
                summary.append("Nodos Árbol IDs: " + ", ".join(node_ids[:600]))
            if ws1_ids:
                summary.append("Nodos Arma 1 IDs: " + ", ".join(str(x) for x in ws1_ids[:120]))
            if ws2_ids:
                summary.append("Nodos Arma 2 IDs: " + ", ".join(str(x) for x in ws2_ids[:120]))
            summary.append(f"Árbol '{title}': {len(node_ids)} nodos pasivos planificados en PoB 2.")
            if node_ids:
                summary.append(f"Primeros nodos ID: {', '.join(node_ids[:12])}")
            tree_specs.append((title, summary, ws1_ids, ws2_ids))

    # Construir etapas combinando Tree Specs y SkillSets
    stages: list[BuildStage] = []
    num_specs = max(len(tree_specs), len(skill_sets), 1)
    for i in range(num_specs):
        label = (
            tree_specs[i][0]
            if i < len(tree_specs)
            else (skill_sets[i][0] if i < len(skill_sets) else "Build Principal")
        )
        lo, hi, zones = infer_level_range_from_label(label, i, num_specs)
        passives = tree_specs[i][1] if i < len(tree_specs) else (tree_specs[-1][1] if tree_specs else [])
        ws1 = list(tree_specs[i][2]) if i < len(tree_specs) else (list(tree_specs[-1][2]) if tree_specs else [])
        ws2 = list(tree_specs[i][3]) if i < len(tree_specs) else (list(tree_specs[-1][3]) if tree_specs else [])
        skills = skill_sets[i][1] if i < len(skill_sets) else (skill_sets[-1][1] if skill_sets else [])
        stages.append(
            BuildStage(
                name=label,
                min_level=lo,
                max_level=hi,
                act_or_zones=zones,
                passives=passives,
                skills=skills,
                unique_items=list(uniques),
                gameplay_notes=global_notes[:2200] if i == 0 else "",
                recommended_gear=dict(recommended_gear) if recommended_gear else {},
                weapon_set1_nodes=ws1,
                weapon_set2_nodes=ws2,
            )
        )

    title_parts = [p for p in (asc_name or cls_name, f"Lv.{lvl_str}", "PoB 2 Build") if p]
    guide = BuildGuide(
        title=" - ".join(title_parts) or "Build Importada (PoB 2)",
        source_url=source_url,
        author="Path of Building 2",
        class_name=cls_name,
        ascendancy=asc_name,
        stages=stages,
    )
    guide.import_source = "pob"
    return guide


def export_pob2_code(build: BuildGuide, notes: str = "") -> str:
    """Exporta una BuildGuide a código PoB2 (base64+zlib XML) para roundtrip.

    No calcula DPS/EHP; preserva clase/ascendencia, etapas como Specs/SkillSets,
    IDs de nodos reales y notas.
    """
    root = ET.Element("PathOfBuilding")
    ET.SubElement(
        root,
        "Build",
        {
            "className": str(build.class_name or ""),
            "ascendClassName": str(canonical_ascendancy_name(build.ascendancy) or ""),
            "level": "100",
            "targetVersion": "poe2",
        },
    )

    notes_text = (notes or "").strip()
    if not notes_text:
        parts: list[str] = []
        if build.source_url:
            parts.append(f"Fuente: {build.source_url}")
        for st in build.stages:
            if st.gameplay_notes:
                parts.append(st.gameplay_notes.strip())
                break
        notes_text = "\n\n".join(parts).strip()
    if notes_text:
        notes_el = ET.SubElement(root, "Notes")
        notes_el.text = notes_text[:8000]

    skills_root = ET.SubElement(root, "Skills")
    for idx, stage in enumerate(build.stages or [BuildStage()]):
        ss = ET.SubElement(skills_root, "SkillSet", {"id": str(idx + 1), "title": stage.name or f"Etapa {idx + 1}"})
        for group in stage.skills:
            skill = ET.SubElement(ss, "Skill", {"enabled": "true", "label": group.main_skill or ""})
            gems = [group.main_skill] + list(group.supports or [])
            for gi, gem_name in enumerate(gems):
                if not str(gem_name).strip():
                    continue
                ET.SubElement(
                    skill,
                    "Gem",
                    {
                        "nameSpec": str(gem_name).strip(),
                        "enabled": "true",
                        "skillId": str(gem_name).strip(),
                        "quality": "0",
                        "level": "20",
                        "gemId": "",
                        "support": "false" if gi == 0 else "true",
                    },
                )

    tree_root = ET.SubElement(root, "Tree", {"activeSpec": "1"})
    for idx, stage in enumerate(build.stages or [BuildStage()]):
        node_ids: list[str] = []
        ws1_ids, ws2_ids = _extract_weapon_set_ids_from_lines(stage.passives)
        for iv in getattr(stage, "weapon_set1_nodes", []) or []:
            if int(iv) > 0 and int(iv) not in ws1_ids:
                ws1_ids.append(int(iv))
        for iv in getattr(stage, "weapon_set2_nodes", []) or []:
            if int(iv) > 0 and int(iv) not in ws2_ids and int(iv) not in ws1_ids:
                ws2_ids.append(int(iv))
        for line in stage.passives:
            if "Nodos Árbol IDs" in str(line):
                node_ids.extend(re.findall(r"\b\d{1,6}\b", str(line)))
        for iv in ws1_ids + ws2_ids:
            node_ids.append(str(iv))
        # dedupe preserving order
        seen: set[str] = set()
        deduped: list[str] = []
        for nid in node_ids:
            if nid not in seen:
                seen.add(nid)
                deduped.append(nid)
        spec_el = ET.SubElement(
            tree_root,
            "Spec",
            {
                "title": stage.name or f"Árbol {idx + 1}",
                "nodes": ",".join(deduped),
                "classId": "0",
                "ascendClassId": "0",
            },
        )
        if ws1_ids:
            ET.SubElement(spec_el, "WeaponSet1", {"nodes": ",".join(str(x) for x in ws1_ids)})
        if ws2_ids:
            ET.SubElement(spec_el, "WeaponSet2", {"nodes": ",".join(str(x) for x in ws2_ids)})

    items_root = ET.SubElement(root, "Items")
    seen_items: set[str] = set()
    item_id = 1
    for stage in build.stages:
        for unique in stage.unique_items:
            key = str(unique).strip().lower()
            if not key or key in seen_items:
                continue
            seen_items.add(key)
            item_el = ET.SubElement(items_root, "Item", {"id": str(item_id)})
            item_el.text = f"Rarity: UNIQUE\n{str(unique).strip()}\n"
            item_id += 1

    xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    compressed = zlib.compress(xml_bytes, level=9)
    return base64.urlsafe_b64encode(compressed).decode("ascii")


def _extract_pob_skill_groups(skill_elements: list[ET.Element]) -> list[SkillGroup]:
    groups: list[SkillGroup] = []
    for sk in skill_elements:
        if sk.attrib.get("enabled", "true").lower() == "false":
            continue
        gems = []
        for g in sk.findall("Gem"):
            if g.attrib.get("enabled", "true").lower() == "false":
                continue
            gname = g.attrib.get("nameSpec") or g.attrib.get("skillId") or ""
            if gname:
                gems.append(gname.strip())
        if gems:
            groups.append(SkillGroup(main_skill=gems[0], supports=gems[1:]))
    return groups


# ==============================================================================
# 2. PARSER DE JSON CAPTURADO DESDE MOBALYTICS WEBVIEW2
# ==============================================================================
def summarize_capture_quality(payload: dict[str, Any]) -> dict[str, Any]:
    """Resumen honesto de una captura: separa datos estructurados de evidencia cruda."""
    stages = [st for st in (payload.get("captured_stages") or []) if isinstance(st, dict)]
    counts = {
        "stages": len(stages),
        "skills": 0,
        "passives": 0,
        "gear": 0,
        "evidence": 0,
        "tree_summary": 0,
    }
    empty_skills = 0
    empty_gear = 0
    for st in stages:
        skills = len(st.get("skills") or [])
        gear = len(st.get("gear_notes") or [])
        counts["skills"] += skills
        counts["passives"] += len(st.get("passives") or [])
        counts["gear"] += gear
        counts["evidence"] += len(st.get("evidence") or st.get("raw_items") or [])
        counts["tree_summary"] += len(st.get("tree_summary") or [])
        if skills == 0:
            empty_skills += 1
        if gear == 0:
            empty_gear += 1

    # Los avisos de cada etapa son locales: propagarlos sin contexto daba lugar a
    # contradicciones como "52 notas de equipo" junto a "sin notas de equipo".
    warnings: list[str] = []
    if counts["skills"] == 0:
        warnings.append("sin grupos de gemas")
    elif empty_skills:
        warnings.append(f"{empty_skills} etapa(s) sin grupos de gemas")
    if counts["gear"] == 0:
        warnings.append("sin notas de equipo")
    elif empty_gear:
        warnings.append(f"{empty_gear} etapa(s) sin notas de equipo")

    info = ""
    if counts["passives"] == 0 and counts["tree_summary"] > 0:
        info = "no se pudieron extraer nodos del árbol; se conservó solo el resumen"

    return {
        **counts,
        "warnings": warnings,
        "info": info,
        "complete": counts["skills"] > 0 and counts["gear"] > 0,
    }


def build_from_webview_capture(
    payload: dict[str, Any], known_uniques: Optional[set[str]] = None
) -> BuildGuide:
    """Convierte el payload JSON capturado desde la ventana WebView2 de Mobalytics en una BuildGuide."""
    url = str(payload.get("url", "")).strip()
    raw_title = str(payload.get("title", "")).strip()
    title = _clean_mobalytics_title(raw_title, url)
    author = str(payload.get("author", "")).strip()

    full_blob = json.dumps(payload, ensure_ascii=False)
    raw_stages = payload.get("captured_stages") or []
    cls_name = str(payload.get("class_name", "")).strip()
    asc_name = canonical_ascendancy_name(str(payload.get("ascendancy", "")).strip())
    if not asc_name:
        # El título puede ser antiguo; los IDs del árbol son la fuente fiable.
        asc_name = infer_ascendancy_from_stages(raw_stages)
    if not cls_name and not asc_name:
        cls_name, asc_name = detect_class_and_ascendancy(f"{title} {full_blob[:4000]}")
        asc_name = canonical_ascendancy_name(asc_name)
    if asc_name:
        inferred_cls = POE2_ASCENDANCIES.get(asc_name.lower(), "")
        if inferred_cls and (not cls_name or cls_name.lower() != inferred_cls.lower()):
            cls_name = inferred_cls

    stages: list[BuildStage] = []
    all_combos: list[str] = []
    all_quests: list[str] = []
    all_asc_order: list[str] = []
    all_mechanics: list[str] = []

    for idx, st in enumerate(raw_stages):
        all_combos.extend(str(x) for x in (st.get("combo_rotation") or []) if str(x).strip())
        all_quests.extend(str(x) for x in (st.get("quest_choices") or []) if str(x).strip())
        all_asc_order.extend(str(x) for x in (st.get("ascendancy_order") or []) if str(x).strip())
        all_mechanics.extend(str(x) for x in (st.get("key_mechanics") or []) if str(x).strip())
        st_name = str(st.get("variant_name") or f"Etapa {idx + 1}").strip()
        min_lvl = st.get("min_level")
        max_lvl = st.get("max_level")
        if min_lvl is not None and max_lvl is not None:
            lo, hi = int(min_lvl), int(max_lvl)
            inf_lo, inf_hi, zones = infer_level_range_from_label(st_name, idx, len(raw_stages))
            # Si el JS antiguo envió un 65-100 genérico pero el nombre dice "41-Maps", respetar el rango real.
            if (lo, hi) == (65, 100) and inf_hi == 65 and inf_lo < 65:
                lo, hi = inf_lo, inf_hi
        else:
            lo, hi, zones = infer_level_range_from_label(st_name, idx, len(raw_stages))

        skills: list[SkillGroup] = []
        for sg in st.get("skills", []):
            if isinstance(sg, dict) and sg.get("main_skill"):
                skills.append(
                    SkillGroup(
                        main_skill=str(sg["main_skill"]).strip(),
                        supports=[str(x).strip() for x in sg.get("supports", []) if str(x).strip()],
                        notes=str(sg.get("notes", "")).strip(),
                    )
                )

        raw_passives_in = list(st.get("passives", []) or [])
        id_lines = [
            p for p in raw_passives_in
            if any(tok in str(p).lower() for tok in ("nodos árbol ids", "nodos arma 1 ids", "nodos arma 2 ids", "weapon set 1 ids", "weapon set 2 ids"))
        ]
        other_passives = [p for p in raw_passives_in if p not in id_lines]
        passives = _dedupe_clean_lines(id_lines + other_passives, max_items=max(25, len(id_lines) + 20))
        ws1_parsed, ws2_parsed = _extract_weapon_set_ids_from_lines(raw_passives_in)
        ws1_stage: list[int] = list(ws1_parsed)
        ws2_stage: list[int] = list(ws2_parsed)
        for x in (st.get("weapon_set1_nodes") or []):
            try:
                iv = int(x)
                if iv > 0 and iv not in ws1_stage:
                    ws1_stage.append(iv)
            except (TypeError, ValueError):
                pass
        for x in (st.get("weapon_set2_nodes") or []):
            try:
                iv = int(x)
                if iv > 0 and iv not in ws2_stage and iv not in ws1_stage:
                    ws2_stage.append(iv)
            except (TypeError, ValueError):
                pass
        gear_notes = _dedupe_clean_lines(st.get("gear_notes", []), max_items=20)
        notes_text = str(st.get("gameplay_notes", "")).strip()
        tree_summary = _dedupe_clean_lines(st.get("tree_summary", []), max_items=6)
        if tree_summary:
            notes_text = "Resumen del árbol: " + " | ".join(tree_summary) + "\n\n" + notes_text

        evidence = st.get("evidence") or st.get("raw_items") or []
        evidence_labels = [
            str(e.get("label", "")).strip()
            if isinstance(e, dict)
            else str(e).strip()
            for e in evidence
        ]
        stage_blob = " ".join(
            [
                " ".join(gear_notes),
                notes_text,
                " ".join(evidence_labels),
            ]
        )
        uniques = _dedupe_clean_lines(
            list(st.get("unique_items", [])) + detect_uniques_in_text(stage_blob, known_uniques),
            max_items=20,
        )

        raw_rec_gear = st.get("recommended_gear")
        rec_gear = (
            {str(k): dict(v) for k, v in raw_rec_gear.items() if isinstance(v, dict)}
            if isinstance(raw_rec_gear, dict)
            else {}
        )
        if rec_gear and not gear_notes:
            for sk, g_entry in rec_gear.items():
                g_name = str(g_entry.get("name") or "").strip()
                g_base = str(g_entry.get("base_type") or "").strip()
                if g_name:
                    desc = f"{g_name} ({g_base})" if (g_base and g_base.lower() != g_name.lower()) else g_name
                    gear_notes.append(f"{sk.title()}: {desc}")

        # Si el usuario capturó una página entera que incluye sub-secciones claras por Actos y solo hay 1 variante,
        # podemos enriquecer o subdividir si había capítulos de leveling explícitos.
        act_chapters = st.get("act_chapters") or []
        if len(raw_stages) == 1 and len(act_chapters) >= 2:
            for c_idx, chap in enumerate(act_chapters):
                c_title = str(chap.get("title", f"Paso {c_idx + 1}")).strip()
                c_lo, c_hi, c_zones = infer_level_range_from_label(c_title, c_idx, len(act_chapters))
                c_text = str(chap.get("content", "")).strip()
                stages.append(
                    BuildStage(
                        name=c_title,
                        min_level=c_lo,
                        max_level=c_hi,
                        act_or_zones=c_zones,
                        passives=list(passives),
                        skills=list(skills),
                        gear_notes=list(gear_notes),
                        unique_items=detect_uniques_in_text(c_text, known_uniques) or list(uniques),
                        gameplay_notes=c_text[:2000],
                        recommended_gear=dict(rec_gear),
                        weapon_set1_nodes=list(ws1_stage),
                        weapon_set2_nodes=list(ws2_stage),
                    )
                )
        else:
            stages.append(
                BuildStage(
                    name=st_name,
                    min_level=lo,
                    max_level=hi,
                    act_or_zones=zones,
                    passives=passives,
                    skills=skills,
                    gear_notes=gear_notes,
                    unique_items=uniques,
                    gameplay_notes=notes_text[:2500],
                    recommended_gear=dict(rec_gear),
                    weapon_set1_nodes=list(ws1_stage),
                    weapon_set2_nodes=list(ws2_stage),
                )
            )

    if not stages:
        stages.append(
            BuildStage(
                name="Build General (1 - 100)",
                min_level=1,
                max_level=100,
                unique_items=detect_uniques_in_text(full_blob, known_uniques),
                gameplay_notes="Build importada. Puedes editar o añadir etapas detalladas en el editor.",
            )
        )

    combos_clean = _dedupe_clean_lines(all_combos, 10)
    quests_clean = _dedupe_clean_lines(all_quests, 10)
    asc_clean = _dedupe_clean_lines(all_asc_order, 8)
    mechs_clean = _dedupe_clean_lines(all_mechanics, 10)
    if not quests_clean:
        quests_clean = _default_poe2_quest_choices_for_class(cls_name, asc_name)

    return BuildGuide(
        title=title or "Build de Mobalytics",
        source_url=url,
        author=author or "Mobalytics",
        class_name=cls_name,
        ascendancy=asc_name,
        stages=stages,
        combo_rotation=combos_clean,
        quest_choices=quests_clean,
        ascendancy_order=asc_clean,
        key_mechanics=mechs_clean,
    )


# ==============================================================================
# 3. PARSER DE HTML (Ctrl+U) O TEXTO COPIADO (Ctrl+A, Ctrl+C) DESDE NAVEGADOR
# ==============================================================================
class _SimpleHTMLTextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self.lines: list[str] = []
        self._buf: list[str] = []
        self.title: str = ""
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        if t in ("script", "style", "svg", "noscript"):
            self._skip_depth += 1
        elif t == "title":
            self._in_title = True
        elif t in ("h1", "h2", "h3", "h4", "li", "p", "div", "br", "tr", "section", "article"):
            self._flush()

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style", "svg", "noscript") and self._skip_depth > 0:
            self._skip_depth -= 1
        elif t == "title":
            self._in_title = False
        elif t in ("h1", "h2", "h3", "h4", "li", "p", "div", "tr", "section", "article"):
            self._flush()

    def handle_data(self, data: str) -> None:
        if self._in_title and not self.title:
            self.title = data.strip()
        if self._skip_depth == 0:
            s = data.strip()
            if s:
                self._buf.append(s)

    def _flush(self) -> None:
        if self._buf:
            joined = " ".join(self._buf).strip()
            if joined:
                self.lines.append(joined)
            self._buf.clear()


def parse_clipboard_build(
    raw_content: str,
    source_url: str = "",
    known_uniques: Optional[set[str]] = None,
) -> BuildGuide:
    """
    Importa automáticamente una build pegada desde el portapapeles:
    - Código de Path of Building 2 (eNrt...)
    - Código fuente HTML de Mobalytics (Ctrl+U -> Ctrl+A -> Ctrl+C)
    - Texto visible copiado de la página de Mobalytics (Ctrl+A -> Ctrl+C)
    """
    content = (raw_content or "").strip()
    if not content:
        raise ValueError("El portapapeles está vacío.")

    # 1. ¿Es un código de Path of Building 2?
    if looks_like_pob_code(content):
        return parse_pob2_code(content, source_url=source_url)

    title = ""
    author = "Mobalytics"

    # 2. ¿Es HTML completo de Mobalytics?
    if "<html" in content.lower() or "<!doctype html" in content.lower() or "__NEXT_DATA__" in content:
        # Intentar extraer URL canónica si no se pasó (soporta /poe-2/builds/... y /poe-2/profile/<autor>/builds/...)
        if not source_url:
            m_url = re.search(
                r'https://mobalytics\.gg/poe-2/(?:profile/[a-zA-Z0-9\-_]+/)?builds/[a-zA-Z0-9\-_]+',
                content,
            )
            if m_url:
                source_url = m_url.group(0)

        # Intentar __NEXT_DATA__ si existe
        m_next = re.search(
            r'<script[^>]+id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>',
            content,
            re.DOTALL | re.IGNORECASE,
        )
        next_json_notes: list[str] = []
        next_skills: list[SkillGroup] = []
        next_passives: list[str] = []
        ws_collected: dict[str, list[str]] = {"set1": [], "set2": []}
        if m_next:
            try:
                nd = json.loads(m_next.group(1))
                _walk_mobalytics_json(nd, next_skills, next_passives, next_json_notes, weapon_sets_out=ws_collected)
            except Exception:
                pass

        extractor = _SimpleHTMLTextExtractor()
        extractor.feed(content)
        title = _clean_mobalytics_title(extractor.title, source_url)
        lines = extractor.lines
        guide = _parse_structured_text_lines(
            lines, title=title, source_url=source_url, known_uniques=known_uniques
        )
        if next_skills and not any(st.skills for st in guide.stages):
            for st in guide.stages:
                st.skills = list(next_skills[:10])
        pre_passives = _extract_preloaded_state_passives(content, weapon_sets_out=ws_collected)
        ws1_html = [int(x) for x in ws_collected.get("set1", []) if str(x).isdigit()]
        ws2_html = [int(x) for x in ws_collected.get("set2", []) if str(x).isdigit() and int(x) not in ws1_html]
        all_next_passives = _dedupe_clean_lines(next_passives + pre_passives, 25)
        if ws1_html:
            all_next_passives.append("Nodos Arma 1 IDs: " + ", ".join(str(x) for x in ws1_html[:120]))
        if ws2_html:
            all_next_passives.append("Nodos Arma 2 IDs: " + ", ".join(str(x) for x in ws2_html[:120]))
        if all_next_passives and not any(st.passives for st in guide.stages):
            for st in guide.stages:
                st.passives = list(all_next_passives)
        if ws1_html or ws2_html:
            for st in guide.stages:
                if not st.weapon_set1_nodes and ws1_html:
                    st.weapon_set1_nodes = list(ws1_html[:120])
                if not st.weapon_set2_nodes and ws2_html:
                    st.weapon_set2_nodes = list(ws2_html[:120])
        real_asc = infer_ascendancy_from_passive_lines(all_next_passives)
        if real_asc:
            guide.ascendancy = real_asc
            real_cls = POE2_ASCENDANCIES.get(real_asc.lower(), "")
            if real_cls:
                guide.class_name = real_cls
        return guide

    # 3. Texto visible copiado directamente de la web (Ctrl+A -> Ctrl+C)
    lines = [ln.strip() for ln in content.splitlines() if ln.strip()]
    return _parse_structured_text_lines(
        lines, title=title, source_url=source_url, known_uniques=known_uniques
    )


def _extract_weapon_set_ids_from_lines(lines: list[str]) -> tuple[list[int], list[int]]:
    """Extrae listas (set1_ids, set2_ids) desde líneas 'Nodos Arma 1/2 IDs:' o 'Weapon Set 1/2 IDs:'."""
    s1: list[int] = []
    s2: list[int] = []
    seen1: set[int] = set()
    seen2: set[int] = set()
    for raw in lines or []:
        s = str(raw or "").strip()
        if not s:
            continue
        low = s.lower()
        is_s1 = "nodos arma 1 ids" in low or "weapon set 1 ids" in low
        is_s2 = "nodos arma 2 ids" in low or "weapon set 2 ids" in low
        if not (is_s1 or is_s2):
            continue
        part = s.split(":", 1)[1] if ":" in s else s
        for tok in re.findall(r"\b(\d{1,6})\b", part):
            iv = int(tok)
            if iv <= 0:
                continue
            if is_s1:
                if iv not in seen1:
                    seen1.add(iv)
                    s1.append(iv)
            elif is_s2:
                if iv not in seen1 and iv not in seen2:
                    seen2.add(iv)
                    s2.append(iv)
    return s1, s2


def _collect_passive_tree(
    pt: dict[str, Any],
    passives_out: list[str],
    weapon_sets_out: Optional[dict[str, list[str]]] = None,
) -> None:
    """Convierte el passiveTree de Mobalytics en líneas resolubles por tree_data.

    Mobalytics guarda cada variante como ``passiveTree`` con ``selectedSlugs``
    (``node-50084``) y un ``priorityList`` con los nombres de los notables.
    Los IDs son los mismos del árbol oficial 1.0 de PoB2, así que se pueden
    mapear directamente sin inventar ningún nodo.
    """
    buckets: list[tuple[str, dict[str, Any]]] = []
    for key in ("mainTree", "ascendancyTree"):
        tree = pt.get(key)
        if isinstance(tree, dict):
            buckets.append((key.lower(), tree))
    for key, tree in pt.items():
        if re.fullmatch(r"set\d+Tree", str(key), re.IGNORECASE) and isinstance(tree, dict):
            buckets.append((str(key).lower(), tree))

    ids: list[str] = []
    base_ids: set[str] = set()
    set1_ids: list[str] = []
    set2_ids: list[str] = []
    names: list[str] = []
    for b_key, tree in buckets:
        slugs = tree.get("selectedSlugs")
        if isinstance(slugs, list):
            for slug in slugs:
                m = re.fullmatch(r"node-(\d{1,6})", str(slug or "").strip(), re.IGNORECASE)
                if m:
                    id_str = m.group(1)
                    if id_str not in ids:
                        ids.append(id_str)
                    if b_key in ("maintree", "ascendancytree"):
                        base_ids.add(id_str)
                    elif b_key == "set1tree":
                        set1_ids.append(id_str)
                    elif b_key == "set2tree":
                        set2_ids.append(id_str)
        prio = tree.get("priorityList")
        if isinstance(prio, list):
            for entry in prio:
                nm = entry.get("name") if isinstance(entry, dict) else None
                if isinstance(nm, str) and nm.strip() and nm.strip() not in names:
                    names.append(nm.strip())

    if ids:
        passives_out.append("Nodos Árbol IDs: " + ", ".join(ids[:220]))
    if names:
        passives_out.append("Notables Mobalytics: " + ", ".join(names[:40]))
    if weapon_sets_out is not None:
        s1_dest = weapon_sets_out.setdefault("set1", [])
        s2_dest = weapon_sets_out.setdefault("set2", [])
        for x in set1_ids:
            if x not in base_ids and x not in s1_dest:
                s1_dest.append(x)
        for x in set2_ids:
            if x not in base_ids and x not in s1_dest and x not in s2_dest:
                s2_dest.append(x)


def _extract_preloaded_state_passives(
    content: str,
    weapon_sets_out: Optional[dict[str, list[str]]] = None,
) -> list[str]:
    """Extrae los árboles de window.__PRELOADED_STATE__ (estado Apollo de Mobalytics)."""
    m = re.search(
        r"window\.__PRELOADED_STATE__\s*=\s*(\{.*?\})\s*;\s*</script>",
        content,
        re.DOTALL,
    )
    if not m:
        return []
    try:
        state = json.loads(m.group(1))
    except Exception:
        return []
    passives: list[str] = []
    _walk_mobalytics_json(state, [], passives, [], weapon_sets_out=weapon_sets_out)
    return passives


def _walk_mobalytics_json(
    node: Any,
    skills_out: list[SkillGroup],
    passives_out: list[str],
    notes_out: list[str],
    weapon_sets_out: Optional[dict[str, list[str]]] = None,
) -> None:
    if isinstance(node, dict):
        # Mobalytics expone el árbol completo como passiveTree con selectedSlugs
        # ("node-50084"). Añadimos los IDs reales y los nombres del priorityList.
        pt = node.get("passiveTree")
        if isinstance(pt, dict):
            _collect_passive_tree(pt, passives_out, weapon_sets_out=weapon_sets_out)

        # Detectar posibles objetos de habilidad con gemas de soporte
        name = node.get("name") or node.get("title") or node.get("skillName")
        supports = node.get("supports") or node.get("supportGems") or node.get("gems")
        if isinstance(name, str) and isinstance(supports, list) and supports:
            sup_names: list[str] = []
            for s in supports:
                if isinstance(s, str):
                    sup_names.append(s)
                elif isinstance(s, dict):
                    sn = s.get("name") or s.get("title") or s.get("gemName")
                    if isinstance(sn, str):
                        sup_names.append(sn)
            if sup_names:
                skills_out.append(SkillGroup(main_skill=name, supports=sup_names[:6]))

        # Detectar nodos notables / keystones
        if node.get("__typename") in ("Poe2PassiveNode", "PassiveNode", "Keystone", "Notable"):
            pname = node.get("name") or node.get("title")
            if isinstance(pname, str) and pname:
                passives_out.append(pname)

        for v in node.values():
            _walk_mobalytics_json(v, skills_out, passives_out, notes_out, weapon_sets_out=weapon_sets_out)
    elif isinstance(node, list):
        for item in node:
            _walk_mobalytics_json(item, skills_out, passives_out, notes_out, weapon_sets_out=weapon_sets_out)


def _parse_structured_text_lines(
    lines: list[str],
    title: str = "",
    source_url: str = "",
    known_uniques: Optional[set[str]] = None,
) -> BuildGuide:
    # Filtrar ruido típico de navegación web
    noise = {
        "sign in",
        "log in",
        "subscribe",
        "mobalytics",
        "cookie policy",
        "privacy policy",
        "terms of service",
        "all builds",
        "tier lists",
        "build planner",
        "guides",
    }
    cleaned = [ln for ln in lines if ln.lower() not in noise and len(ln) > 1]

    if not title:
        for ln in cleaned[:15]:
            if 8 <= len(ln) <= 110 and not ln.lower().startswith("http"):
                title = _clean_mobalytics_title(ln, source_url)
                if title:
                    break

    joined_all = "\n".join(cleaned)
    cls_name, asc_name = detect_class_and_ascendancy(f"{title}\n{joined_all[:5000]}")
    uniques_all = detect_uniques_in_text(joined_all, known_uniques)

    # Clasificar líneas por secciones semánticas
    section = "notes"
    skills_lines: list[str] = []
    passive_lines: list[str] = []
    gear_lines: list[str] = []
    combo_lines: list[str] = []
    quest_lines: list[str] = []
    asc_order_lines: list[str] = []
    act_buckets: dict[str, list[str]] = {}
    current_act_bucket: Optional[str] = None
    general_notes: list[str] = []

    for ln in cleaned:
        low = ln.lower()
        # Detectar encabezados por Acto o Etapa
        if len(ln) <= 65 and re.search(
            r"\b(act\s*[1-6]|acto\s*[1-6]|early\s+game|mid\s*game|end\s*game|leveling|levelling|lvl?\s*\d+\s*[-–]\s*\d+)\b",
            low,
        ):
            current_act_bucket = ln.strip()
            act_buckets.setdefault(current_act_bucket, [])
            continue

        if len(ln) <= 55:
            if any(k in low for k in ("rotation", "combo", "how to play", "playstyle", "how it plays", "rotación")):
                section = "combo"
                continue
            if any(k in low for k in ("quest reward", "campaign choice", "venom crypt", "valley of the titan", "bandit", "misiones")):
                section = "quests"
                continue
            if "ascendan" in low:
                section = "ascendancy"
                continue
            if any(k in low for k in ("skill gem", "gem setup", "skills &", "active skill", "habilidades")):
                section = "skills"
                continue
            if any(k in low for k in ("passive tree", "passives", "keystones", "notables", "pasivas")):
                section = "passives"
                continue
            if any(k in low for k in ("equipment", "gear", "itemization", "stat priorit", "uniques", "equipo")):
                section = "gear"
                continue

        if any(k in low for k in ("venom crypt", "valley of the titan", "charm charges", "ailment threshold", "stun threshold")) and len(quest_lines) < 10:
            quest_lines.append(ln)

        if current_act_bucket is not None and len(act_buckets[current_act_bucket]) < 25:
            act_buckets[current_act_bucket].append(ln)

        if section == "combo":
            combo_lines.append(ln)
        elif section == "quests":
            quest_lines.append(ln)
        elif section == "ascendancy":
            asc_order_lines.append(ln)
            passive_lines.append(ln)
        elif section == "skills":
            skills_lines.append(ln)
        elif section == "passives":
            passive_lines.append(ln)
        elif section == "gear":
            gear_lines.append(ln)
        else:
            if len(general_notes) < 40:
                general_notes.append(ln)

    # Construir grupos de skills a partir de líneas cortas o con flechas/guiones
    parsed_skills: list[SkillGroup] = []
    for sl in skills_lines[:30]:
        if "->" in sl or "—" in sl or ":" in sl:
            parts = re.split(r"->|—|:", sl, maxsplit=1)
            main_sk = parts[0].strip(" •-*")
            sups = [x.strip(" •-*") for x in re.split(r"[,+/|]", parts[1]) if x.strip(" •-*")]
            if main_sk and len(main_sk) <= 45:
                parsed_skills.append(SkillGroup(main_skill=main_sk, supports=sups[:5]))
        elif 3 <= len(sl) <= 38 and len(parsed_skills) < 8:
            parsed_skills.append(SkillGroup(main_skill=sl.strip(" •-*")))

    passives_clean = _dedupe_clean_lines(passive_lines, 20)
    gear_clean = _dedupe_clean_lines(gear_lines, 20)

    stages: list[BuildStage] = []
    non_empty_buckets = [(k, v) for k, v in act_buckets.items() if v]
    if non_empty_buckets:
        for idx, (b_title, b_lines) in enumerate(non_empty_buckets[:8]):
            lo, hi, zones = infer_level_range_from_label(b_title, idx, len(non_empty_buckets))
            b_text = "\n".join(b_lines[:18])
            stages.append(
                BuildStage(
                    name=b_title,
                    min_level=lo,
                    max_level=hi,
                    act_or_zones=zones,
                    passives=list(passives_clean),
                    skills=list(parsed_skills),
                    gear_notes=list(gear_clean),
                    unique_items=detect_uniques_in_text(b_text, known_uniques) or list(uniques_all),
                    gameplay_notes=b_text[:2000],
                )
            )
    else:
        stages.append(
            BuildStage(
                name="Guía Completa (1 - 100)",
                min_level=1,
                max_level=100,
                passives=passives_clean,
                skills=parsed_skills,
                gear_notes=gear_clean,
                unique_items=uniques_all,
                gameplay_notes="\n".join(general_notes[:20])[:2200],
            )
        )

    quests_out = _dedupe_clean_lines(quest_lines, 10) or _default_poe2_quest_choices_for_class(cls_name, asc_name)
    return BuildGuide(
        title=title or "Build Importada de Mobalytics",
        source_url=source_url,
        author="Mobalytics",
        class_name=cls_name,
        ascendancy=asc_name,
        stages=stages,
        combo_rotation=_dedupe_clean_lines(combo_lines, 10),
        quest_choices=quests_out,
        ascendancy_order=_dedupe_clean_lines(asc_order_lines, 8),
        key_mechanics=_dedupe_clean_lines(general_notes[:10], 8),
    )


def _default_poe2_quest_choices_for_class(cls_name: str, asc_name: str) -> list[str]:
    blob = f"{cls_name} {asc_name}".lower()
    is_caster = any(k in blob for k in ("witch", "sorceress", "stormweaver", "chronomancer", "lich", "infernalist", "blood mage"))
    venom = (
        "🧪 Acto 3 — The Venom Crypts (Poción Permanente de Servi): '+25% Mana Regeneration Rate' si usas mucho maná/Archmage, o '+25% Stun Threshold' para evitar interrupciones."
        if is_caster
        else "🧪 Acto 3 — The Venom Crypts (Poción Permanente de Servi): '+30% Elemental Ailment Threshold' (o '+25% Stun Threshold' si tienes poca vida base)."
    )
    relic = (
        "🏺 Acto 2 — Valley of the Titans (Reliquia): '+15% Mana Recovery from Flasks' en inicio o '+30% Charm Charges gained' en endgame (intercambiable en el altar)."
        if is_caster
        else "🏺 Acto 2 — Valley of the Titans (Reliquia): '+30% increased Charm Charges gained' para defensas automáticas (intercambiable en el altar)."
    )
    return [
        relic,
        venom,
        "⚖️ Acto 4 — Abandoned Prison: '+30% Life Recovery from Flasks' (o Mana Recovery si juegas Mind Over Matter).",
        "🗿 Acto 4 — Halls of the Dead (Tatuajes): Cubre las Resistencias Elementales que te falten hasta el 75% o Atributos para tus gemas.",
    ]


def _clean_mobalytics_title(raw_title: str, url: str = "") -> str:
    t = (raw_title or "").replace("\xa0", " ").replace("\r", " ").replace("\n", " ")
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"^(?:PoE\s*2|Path of Exile\s*2)\s*[-:|–]?\s*", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\s*[-|–]\s*PoE\s*2.*$", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\s*[-|–]\s*Path of Exile\s*2.*$", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\s*[-|–]\s*Mobalytics.*$", "", t, flags=re.IGNORECASE)
    t = t.strip()
    if not t and url:
        slug = url.rstrip("/").split("/")[-1]
        t = slug.replace("-", " ").title()
    return t


def _dedupe_clean_lines(items: list[Any], max_items: int = 25) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for raw in items:
        s = str(raw or "").strip(" \t\r\n•-*")
        if not s or len(s) < 2:
            continue
        k = s.lower()
        if k not in seen:
            seen.add(k)
            out.append(s)
            if len(out) >= max_items:
                break
    return out
