"""
Base de datos local (con respaldo online bajo demanda) de todos los Objetos Únicos (Naranjas)
de Path of Exile 2: base exacta, origen/jefe de drop, ubicación, si se puede sacar con Orb of Chance
y sus modificadores principales.

Fuente de datos pública: https://poe2db.tw/us/Unique_item y páginas oficiales de Jefes Pinnacle.
"""
from __future__ import annotations

import gzip
import html as html_lib
import json
import re
import threading
import unicodedata
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from .storage import DATA_DIR, ensure_data_dir

UNIQUES_DB_FILE = DATA_DIR / "uniques_db.json"
SEED_UNIQUES_DB_FILE = Path(__file__).resolve().parent.parent / "build_seed_data" / "uniques_db.json"

HEADERS_GZIP = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0",
    "Accept-Encoding": "gzip",
}

NON_CHANCEABLE_CLASSES = {
    "jewels", "relics", "life flasks", "mana flasks", "charms", "tablet", "waystones",
}
NON_CHANCEABLE_BASES = {
    "ring", "garment", "diamond", "time-lost diamond", "timeless jewel",
}
SPECIAL_UNIQUE_OVERRIDES: dict[str, dict[str, Any]] = {
    "original sin": {
        "drop_source": "Jefe: Zarokh, the Temporal",
        "drop_location": "Trial of the Sekhemas — Reliquia única de desafío (4.º Piso)",
        "boss_exclusive": True,
        "chanceable": False,
    },
}


def _norm_unique_key(s: str) -> str:
    txt = unicodedata.normalize("NFKD", s or "")
    txt = "".join(ch for ch in txt if not unicodedata.combining(ch))
    txt = txt.replace("\u2019", "'").replace("\u2018", "'").replace("`", "'")
    txt = re.sub(r"\([^)]*\)", "", txt)
    txt = re.sub(r"^(?:unique|único|unico):\s*", "", txt.strip(), flags=re.I)
    return re.sub(r"\s+", " ", txt).strip().lower()

PINNACLE_BOSS_SOURCES: list[tuple[str, str, str]] = [
    ("The_King_in_the_Mists", "Jefe: The King in the Mists", "Ritual — Audience with the King (Atlas)"),
    ("Xesht%2C_We_That_Are_One", "Jefe: Xesht, We That Are One", "Breach — Breachstone (Realmgate)"),
    ("The_Arbiter_of_Ash", "Jefe: The Arbiter of Ash", "The Burning Monolith — 3 Crisis Fragments"),
    ("Olroth%2C_Origin_of_the_Fall", "Jefe: Olroth, Origin of the Fall", "Expedition — Expedition Logbook Nv.79+"),
    ("Zarokh%2C_the_Temporal", "Jefe: Zarokh, the Temporal", "Trial of the Sekhemas — 4to Piso (Barya)"),
    ("The_Trialmaster", "Jefe: The Trialmaster", "Trial of Chaos — 10 pruebas + 3 Fates"),
    ("Kosis%2C_The_Revelation", "Jefe: Kosis / Omniphobia", "Delirium — Simulacrum (300 Splinters)"),
]

# Únicos de PoE 2 1.0 (Conquerors of Wraeclast) garantizados aunque el caché local sea antiguo.
BUILTIN_POE2_1_0_UNIQUES: dict[str, dict[str, Any]] = {
    "winter's bite": {
        "name": "Winter's Bite",
        "base_type": "Glass Shank",
        "item_class": "Daggers",
        "req_level": 1,
        "slug": "/us/Winters_Bite",
        "drop_source": "Drop Global (Campaña y Mapas)",
        "drop_location": "Cualquier zona o mapa (Nv. ≥ 1)",
        "boss_exclusive": False,
        "chanceable": True,
        "summary_mods": [
            "No Physical Damage",
            "Adds (8 — 10) to (15 — 18) Cold Damage",
            "Hits with this Weapon Impale Frozen Enemies 5 times",
        ],
    },
    "viper's pledge": {
        "name": "Viper's Pledge",
        "base_type": "Bloodletting Dagger",
        "item_class": "Daggers",
        "req_level": 39,
        "slug": "/us/Vipers_Pledge",
        "drop_source": "Drop Global (Campaña y Mapas)",
        "drop_location": "Cualquier zona o mapa (Nv. ≥ 39)",
        "boss_exclusive": False,
        "chanceable": True,
        "summary_mods": [
            "(120 — 140) % increased Physical Damage",
            "+(3 — 6) % to Critical Hit Chance",
        ],
    },
    "belmund's bane": {
        "name": "Belmund's Bane",
        "base_type": "Winged Dagger",
        "item_class": "Daggers",
        "req_level": 61,
        "slug": "/us/Belmunds_Bane",
        "drop_source": "Drop Global (Campaña y Mapas)",
        "drop_location": "Cualquier zona o mapa (Nv. ≥ 61)",
        "boss_exclusive": False,
        "chanceable": True,
        "summary_mods": [
            "(200 — 300) % increased Physical Damage",
            "+(5 — 7.5) % to Critical Hit Chance",
            "Hits with this Weapon Impale 5 times",
        ],
    },
    "seske's spoon": {
        "name": "Seske's Spoon",
        "base_type": "Crone Knife",
        "item_class": "Daggers",
        "req_level": 5,
        "slug": "/us/Seskes_Spoon",
        "drop_source": "Drop Global (Campaña y Mapas)",
        "drop_location": "Cualquier zona o mapa (Nv. ≥ 5)",
        "boss_exclusive": False,
        "chanceable": True,
        "summary_mods": [
            "Adds (6 — 9) to (11 — 16) Physical Damage",
            "+8 % to Critical Hit Chance",
            "100 % increased Critical Hit chance with Ambushing Skills",
        ],
    },
}


def _fetch_text(url: str, timeout: int = 22) -> str:
    from .app_security import read_bounded_http_response

    req = urllib.request.Request(url, headers=HEADERS_GZIP)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = read_bounded_http_response(resp, max_bytes=15 * 1024 * 1024)
        return raw.decode("utf-8", errors="ignore")


def _strip_tags(s: str) -> str:
    txt = re.sub(r"<[^>]+>", " ", s or "")
    txt = html_lib.unescape(txt)
    return re.sub(r"\s+", " ", txt).strip()


@dataclass
class UniqueItemInfo:
    name: str
    base_type: str = ""
    item_class: str = ""
    req_level: int = 0
    slug: str = ""
    drop_source: str = "Drop Global (Campaña y Mapas)"
    drop_location: str = "Cualquier zona o mapa"
    boss_exclusive: bool = False
    chanceable: bool = True
    summary_mods: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "base_type": self.base_type,
            "item_class": self.item_class,
            "req_level": int(self.req_level),
            "slug": self.slug,
            "drop_source": self.drop_source,
            "drop_location": self.drop_location,
            "boss_exclusive": bool(self.boss_exclusive),
            "chanceable": bool(self.chanceable),
            "summary_mods": list(self.summary_mods[:4]),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> UniqueItemInfo:
        return cls(
            name=str(data.get("name") or "").strip(),
            base_type=str(data.get("base_type") or "").strip(),
            item_class=str(data.get("item_class") or "").strip(),
            req_level=int(data.get("req_level") or 0),
            slug=str(data.get("slug") or "").strip(),
            drop_source=str(data.get("drop_source") or "Drop Global (Campaña y Mapas)").strip(),
            drop_location=str(data.get("drop_location") or "Cualquier zona o mapa").strip(),
            boss_exclusive=bool(data.get("boss_exclusive", False)),
            chanceable=bool(data.get("chanceable", True)),
            summary_mods=[str(m).strip() for m in (data.get("summary_mods") or []) if str(m).strip()][:4],
        )


def format_drop_short(info: Optional[UniqueItemInfo]) -> str:
    if info is None:
        return ""
    if info.boss_exclusive:
        return f"👑 {info.drop_source} · ❌ No chanceable"
    lvl_part = f" (Nv.≥{info.req_level})" if info.req_level > 0 else ""
    if info.chanceable and info.base_type:
        return f"🌍 Drop Global{lvl_part} · 🎲 Chance en {info.base_type}"
    return f"🌍 Drop Global{lvl_part}"


def format_drop_tooltip(info: Optional[UniqueItemInfo]) -> str:
    if info is None:
        return ""
    lines = [f"🧡 {info.name}" + (f" — {info.base_type}" if info.base_type else "")]
    if info.item_class:
        lvl = f" · Req. Nv.{info.req_level}" if info.req_level > 0 else ""
        lines.append(f"Clase: {info.item_class}{lvl}")
    lines.append(f"Origen: {info.drop_source}")
    lines.append(f"Ubicación: {info.drop_location}")
    if info.boss_exclusive:
        lines.append("Orb of Chance: ❌ No (exclusivo de jefe/mecánica)")
    elif info.chanceable and info.base_type:
        lines.append(f"Orb of Chance: ✅ Sí (sobre base blanca '{info.base_type}')")
    else:
        lines.append("Orb of Chance: ❌ No")
    if info.summary_mods:
        lines.append("")
        lines.append("Stats clave:")
        for m in info.summary_mods[:3]:
            lines.append(f"• {m}")
    return "\n".join(lines)


class UniqueDatabase:
    """Índice rápido en memoria + caché JSON de todos los Únicos de PoE 2."""

    def __init__(self) -> None:
        self._items: dict[str, UniqueItemInfo] = {}
        self._lock = threading.Lock()
        self._load()

    def _load(self) -> None:
        loaded: dict[str, UniqueItemInfo] = {}
        for path in (UNIQUES_DB_FILE, SEED_UNIQUES_DB_FILE):
            if path.is_file():
                try:
                    raw = json.loads(path.read_text(encoding="utf-8"))
                    if isinstance(raw, dict):
                        items_map = raw.get("items") if isinstance(raw.get("items"), dict) else raw
                        for k, v in items_map.items():
                            if isinstance(v, dict) and v.get("name"):
                                info = UniqueItemInfo.from_dict(v)
                                loaded[info.name.lower()] = info
                        if loaded:
                            break
                except Exception:
                    pass
        for key, data in BUILTIN_POE2_1_0_UNIQUES.items():
            if key not in loaded:
                loaded[key] = UniqueItemInfo.from_dict(data)
        for nm_key, info in loaded.items():
            if info.base_type.strip().lower() in NON_CHANCEABLE_BASES:
                info.chanceable = False
            ov = SPECIAL_UNIQUE_OVERRIDES.get(nm_key)
            if ov:
                info.drop_source = ov["drop_source"]
                info.drop_location = ov["drop_location"]
                info.boss_exclusive = bool(ov["boss_exclusive"])
                info.chanceable = bool(ov["chanceable"])
        self._items = loaded

    def _save(self) -> None:
        ensure_data_dir()
        payload = {
            "source": "poe2db.tw",
            "count": len(self._items),
            "items": {k: v.to_dict() for k, v in sorted(self._items.items())},
        }
        UNIQUES_DB_FILE.write_text(
            json.dumps(payload, ensure_ascii=False, indent=1),
            encoding="utf-8",
        )

    def count(self) -> int:
        return len(self._items)

    def all_uniques(self) -> list[UniqueItemInfo]:
        with self._lock:
            return list(self._items.values())

    def lookup(self, name: str) -> Optional[UniqueItemInfo]:
        raw = (name or "").strip()
        if not raw:
            return None
        cache = getattr(self, "_lookup_cache", None)
        if cache is None:
            cache = {}
            self._lookup_cache = cache
        raw_low = raw.lower()
        if raw_low in cache:
            return cache[raw_low]

        cleaned = _norm_unique_key(raw)
        cleaned_no_apos = cleaned.replace("'", "")
        result: Optional[UniqueItemInfo] = None
        with self._lock:
            if cleaned in self._items:
                result = self._items[cleaned]
            elif raw_low in self._items:
                result = self._items[raw_low]
            else:
                # Normalización de acentos, apóstrofes curvos/omitidos y singular/plural (ej. Lavianga's Spirit vs Spirits)
                for k, v in self._items.items():
                    kn = _norm_unique_key(k)
                    kn_no_apos = kn.replace("'", "")
                    if (
                        kn == cleaned
                        or kn_no_apos == cleaned_no_apos
                        or (len(cleaned) >= 6 and (kn == cleaned + "s" or cleaned == kn + "s"))
                        or (len(cleaned_no_apos) >= 6 and (kn_no_apos == cleaned_no_apos + "s" or cleaned_no_apos == kn_no_apos + "s"))
                    ):
                        result = v
                        break
            if result is None and len(cleaned) >= 4:
                c_tokens = set(re.findall(r"[a-z0-9]+", cleaned))
                best_match: Optional[tuple[int, UniqueItemInfo]] = None
                for k, v in self._items.items():
                    kn = _norm_unique_key(k)
                    if cleaned == kn:
                        result = v
                        break
                    k_tokens = set(re.findall(r"[a-z0-9]+", kn))
                    matched = False
                    if len(cleaned) >= 5 and cleaned in kn and (
                        c_tokens <= k_tokens or re.search(rf"(?<![a-z0-9]){re.escape(cleaned)}(?![a-z0-9])", kn)
                    ):
                        matched = True
                    elif len(kn) >= 5 and kn in cleaned and (
                        k_tokens <= c_tokens or re.search(rf"(?<![a-z0-9]){re.escape(kn)}(?![a-z0-9])", cleaned)
                    ):
                        matched = True
                    if matched:
                        score = -1 if (c_tokens and c_tokens == k_tokens) else abs(len(kn) - len(cleaned))
                        if best_match is None or score < best_match[0]:
                            best_match = (score, v)
                if result is None and best_match is not None:
                    result = best_match[1]
        if len(cache) < 1024:
            cache[raw_low] = result
        return result

    def get_base_type(self, name: str) -> str:
        info = self.lookup(name)
        return info.base_type if info else ""

    def sync_from_poe2db(self) -> int:
        """Descarga el catálogo completo de Únicos y los 7 Jefes Pinnacle desde poe2db.tw."""
        master_html = _fetch_text("https://poe2db.tw/us/Unique_item", timeout=30)
        re_entry = re.compile(
            r'href=["\'](/us/[^"\']+)["\'][^>]*>\s*'
            r'<span\s+class=["\']uniqueName["\']>([^<]+)</span>\s*'
            r'<span\s+class=["\']uniqueTypeLine["\']>([^<]+)</span>',
            re.I,
        )
        parsed: dict[str, UniqueItemInfo] = {}
        matches = list(re_entry.finditer(master_html))
        for i, m in enumerate(matches):
            slug = m.group(1).strip()
            uname = html_lib.unescape(m.group(2)).strip()
            base_type = html_lib.unescape(m.group(3)).strip()
            if not uname:
                continue
            end_slice = matches[i + 1].start() if i + 1 < len(matches) else min(len(master_html), m.end() + 1800)
            block = master_html[m.end() : min(end_slice, m.end() + 1800)]

            m_cls = re.search(r"</a></div><div>([^<]{2,40})</div>", block, re.I)
            item_class = html_lib.unescape(m_cls.group(1)).strip() if m_cls else ""
            m_lvl = re.search(r"Requires:\s*<span[^>]*>\s*Level\s*(\d+)", block, re.I)
            req_lvl = int(m_lvl.group(1)) if m_lvl else 0
            raw_mods = re.findall(r'<div\s+class=["\']explicitMod["\']>(.*?)</div>', block, re.S | re.I)
            mods = []
            for rm in raw_mods[:3]:
                cm = _strip_tags(rm)
                if cm:
                    mods.append(cm[:95])

            loc = f"Cualquier zona o mapa (Nv. ≥ {req_lvl})" if req_lvl > 0 else "Cualquier zona o mapa"
            chanceable = (
                item_class.strip().lower() not in NON_CHANCEABLE_CLASSES
                and base_type.strip().lower() not in NON_CHANCEABLE_BASES
                and bool(base_type)
            )
            parsed[uname.lower()] = UniqueItemInfo(
                name=uname,
                base_type=base_type,
                item_class=item_class,
                req_level=req_lvl,
                slug=slug,
                drop_source="Drop Global (Campaña y Mapas)",
                drop_location=loc,
                boss_exclusive=False,
                chanceable=chanceable,
                summary_mods=mods,
            )

        # Etiquetar drops exclusivos de los 7 Jefes Pinnacle
        re_uitem = re.compile(r'class=["\'][^"\']*UniqueItem[^"\']*["\'][^>]*>(?:<span[^>]*>)?([^<]{2,60})', re.I)
        re_uhover = re.compile(r'data-hover=["\'][^"\']*UniqueItems[^"\']*["\'][^>]*>(?:<[^>]+>)*([^<]{2,60})', re.I)
        for boss_slug, boss_label, boss_loc in PINNACLE_BOSS_SOURCES:
            try:
                bh = _fetch_text(f"https://poe2db.tw/us/{boss_slug}", timeout=20)
                found_names = {
                    html_lib.unescape(x).strip().lower()
                    for x in (re_uitem.findall(bh) + re_uhover.findall(bh))
                    if x.strip()
                }
                for nm_low in found_names:
                    info = parsed.get(nm_low)
                    if info is not None:
                        info.drop_source = boss_label
                        info.drop_location = boss_loc
                        info.boss_exclusive = True
                        info.chanceable = False
            except Exception:
                pass

        if len(parsed) >= 100:
            for bk, bv in BUILTIN_POE2_1_0_UNIQUES.items():
                if bk not in parsed:
                    parsed[bk] = UniqueItemInfo.from_dict(bv)
            for nm_key, info in parsed.items():
                if info.base_type.strip().lower() in NON_CHANCEABLE_BASES:
                    info.chanceable = False
                ov = SPECIAL_UNIQUE_OVERRIDES.get(nm_key)
                if ov:
                    info.drop_source = ov["drop_source"]
                    info.drop_location = ov["drop_location"]
                    info.boss_exclusive = bool(ov["boss_exclusive"])
                    info.chanceable = bool(ov["chanceable"])
            with self._lock:
                self._items = parsed
                if hasattr(self, "_lookup_cache"):
                    self._lookup_cache.clear()
                self._save()
        return len(parsed)

    def fetch_single_unique(self, name: str) -> Optional[UniqueItemInfo]:
        """Consulta bajo demanda en poe2db.tw si aparece un Único nuevo aún no cacheado."""
        clean = re.sub(r"\([^)]*\)", "", (name or "")).strip()
        if not clean:
            return None
        slug_no_apos = urllib.parse.quote(
            clean.replace("'", "").replace("’", "").replace(" ", "_"), safe="_"
        )
        slug_raw = urllib.parse.quote(clean.replace(" ", "_"), safe="_'")
        h = ""
        matched_slug = slug_no_apos
        for cand_slug in (slug_no_apos, slug_raw):
            try:
                h = _fetch_text(f"https://poe2db.tw/us/{cand_slug}", timeout=14)
                if h:
                    matched_slug = cand_slug
                    break
            except Exception:
                continue
        if not h:
            return None
        m_bt = re.search(r'<div[^>]*class=["\']itemName typeLine["\'][^>]*>.*?<span[^>]*>([^<]+)</span>', h, re.S | re.I)
        base_type = html_lib.unescape(m_bt.group(1)).strip() if m_bt else ""
        if not base_type:
            return None
        m_cls = re.search(r'<div[^>]*class=["\'][^"\']*itemHeader[^"\']*["\'][^>]*>.*?<div>([^<]{2,40})</div>', h, re.S | re.I)
        item_class = html_lib.unescape(m_cls.group(1)).strip() if m_cls else ""
        boss_src = "Drop Global (Campaña y Mapas)"
        boss_loc = "Cualquier zona o mapa"
        is_boss = False
        low_h = h.lower()
        for _bs, b_lbl, b_loc in PINNACLE_BOSS_SOURCES:
            short_boss = b_lbl.replace("Jefe: ", "").split(",")[0].split("/")[0].strip().lower()
            if short_boss and short_boss in low_h and "dropped by" in low_h:
                boss_src = b_lbl
                boss_loc = b_loc
                is_boss = True
                break
        is_chanceable = (
            (not is_boss)
            and (item_class.strip().lower() not in NON_CHANCEABLE_CLASSES)
            and (base_type.strip().lower() not in NON_CHANCEABLE_BASES)
        )
        info = UniqueItemInfo(
            name=clean,
            base_type=base_type,
            item_class=item_class,
            slug=f"/us/{matched_slug}",
            drop_source=boss_src,
            drop_location=boss_loc,
            boss_exclusive=is_boss,
            chanceable=is_chanceable,
        )
        with self._lock:
            self._items[clean.lower()] = info
            if hasattr(self, "_lookup_cache"):
                self._lookup_cache.clear()
            try:
                self._save()
            except Exception:
                pass
        return info


# Guías prácticas en español sobre cómo llegar e invocar cada Jefe Pinnacle de PoE 2
BOSS_HOWTO_GUIDES: dict[str, dict[str, Any]] = {
    "Jefe: The Arbiter of Ash": {
        "title": "The Arbiter of Ash (El Árbitro de la Ceniza)",
        "entry": "The Burning Monolith — 3 Crisis Fragments distintos",
        "steps": [
            "Explora el Atlas buscando las 3 Ciudadelas (Iron, Copper y Stone Citadel).",
            "Derrota al jefe de cada Ciudadela para obtener los 3 Crisis Fragments diferentes.",
            "Coloca los 3 fragmentos en The Burning Monolith para abrir el encuentro contra The Arbiter of Ash.",
            "Consejo: aumenta el Waystone/Atlas antes de la Ciudadela si buscas más drops y ten resistencias capeadas (75%+).",
        ],
    },
    "Jefe: Xesht, We That Are One": {
        "title": "Xesht, We That Are One (Jefe de Breach)",
        "entry": "Breachstone en el Realmgate (300 Breach Splinters)",
        "steps": [
            "Farmea mapas con encuentros de Breach hasta reunir 300 Breach Splinters.",
            "Combínalos automáticamente en una Breachstone (o cómprala en Currency Exchange).",
            "Inserta la Breachstone en el Realmgate del Atlas y vence a Xesht al final del corredor.",
            "A mayor dificultad del Atlas de Breach (+puntos), mejores drops exclusivos.",
        ],
    },
    "Jefe: The King in the Mists": {
        "title": "The King in the Mists (Jefe de Ritual)",
        "entry": "Audience with the King en el Realmgate",
        "steps": [
            "Farmea altares de Ritual en mapas T11+ (especialmente con nodos de Ritual en el Atlas).",
            "Revisa siempre la tienda de Tribute buscando la invitación 'Audience with the King' (usa Defer si no te alcanza).",
            "Inserta 'Audience with the King' en el Realmgate para entrar al dominio del jefe.",
        ],
    },
    "Jefe: Olroth, Origin of the Fall": {
        "title": "Olroth, Origin of the Fall (Jefe de Expedition)",
        "entry": "Expedition Logbook nivel 79+ (área con icono de jefe)",
        "steps": [
            "Consigue o compra Expedition Logbooks de nivel 79 o superior.",
            "Al hablar con Dannig para abrir el Logbook, busca un mapa cuyo marcador incluya el icono de Jefe (calavera/estrella).",
            "Limpia explosivos buscando la entrada subterránea/arena de Olroth y derrótalo.",
        ],
    },
    "Jefe: Zarokh, the Temporal": {
        "title": "Zarokh, the Temporal (Jefe de Trial of the Sekhemas)",
        "entry": "4.º Piso de Trial of the Sekhemas (Djinn Barya Nv. 75+)",
        "steps": [
            "Usa una Djinn Barya de 4 pisos (área nivel 75+) en Trial of the Sekhemas.",
            "Prioriza Reliquias con '+Honour Resistance' (objetivo 75%) y '+Maximum Honour' para sobrevivir los 4 pisos.",
            "Derrota a Zarokh en el piso 4; algunas reliquias únicas de desafío cambian su tabla de drop.",
        ],
    },
    "Jefe: The Trialmaster": {
        "title": "The Trialmaster (Jefe de Trial of Chaos)",
        "entry": "10 pruebas en Trial of Chaos + 3 Fates",
        "steps": [
            "Completa un Inscribed Ultimatum de 10 pruebas en el Temple of Chaos (Nv. 75+).",
            "Al superar las pruebas obtendrás 1 de los 3 Fates (Cowardly, Deadly o Victorious Fate).",
            "Reúne los 3 Fates diferentes y colócalos en la puerta del Trialmaster para pelear contra él.",
        ],
    },
    "Jefe: Kosis / Omniphobia": {
        "title": "Kosis y Omniphobia (Simulacrum / Delirium)",
        "entry": "Simulacrum en el Realmgate (300 Simulacrum Splinters)",
        "steps": [
            "Farmea mapas con espejo de Delirium o Destilled Emotions para juntar 300 Simulacrum Splinters.",
            "Usa el Simulacrum en el Realmgate; son 15 oleadas con dificultad creciente.",
            "Kosis y Omniphobia aparecen en las oleadas altas y sueltan los únicos exclusivos de Delirium.",
        ],
    },
}

# Tiers aproximados de rareza global conocidos en PoE 2 (para estimar probabilidades realistas)
UNIQUE_RARITY_HINTS: dict[str, str] = {
    # T0 — Ultra Raros / Chase
    "mageblood": "T0",
    "headhunter": "T0",
    "astramentis": "T0",
    "kalandra's touch": "T0",
    "original sin": "T0",
    "dream fragments": "T0",
    "temporalis": "T0",
    # T1 — Muy Raros
    "ingenuity": "T1",
    "hand of wisdom and action": "T1",
    "morior invictus": "T1",
    "melting maelstrom": "T1",
    "controlled metamorphosis": "T1",
    "against the darkness": "T1",
    "defiance of destiny": "T1",
    "the adorned": "T1",
}


def build_unique_hunting_guide(
    name: str,
    db: Optional[UniqueDatabase] = None,
    market_price_ex: Optional[float] = None,
) -> dict[str, Any]:
    """
    Construye una guía práctica completa sobre cómo conseguir un Único en PoE 2:
    rareza estimada, si sirve Orb of Chance (y qué otros únicos comparten base),
    ubicación/invocación de jefe y estrategia recomendada.
    """
    udb = db or get_unique_db()
    info = udb.lookup(name)
    if info is None:
        clean_name = re.sub(r"\([^)]*\)", "", (name or "")).strip() or "Desconocido"
        return {
            "found": False,
            "name": clean_name,
            "base_type": "",
            "item_class": "",
            "req_level": 0,
            "summary_mods": [],
            "market_price_ex": market_price_ex,
            "rarity_tier": "Desconocido",
            "rarity_color": "#94a3b8",
            "drop_source": "No encontrado en la base local",
            "drop_location": "Pulsa 'Consultar poe2db online' o búscalo en el Mercado.",
            "boss_exclusive": False,
            "boss_howto": None,
            "chanceable": False,
            "chance_status": "warn",
            "chance_title": "Sin datos locales",
            "chance_odds_text": "Consulta poe2db online para confirmar su base blanca.",
            "chance_notes": [
                "No tenemos este único en el caché local todavía (puede ser nuevo o tener otro nombre en inglés).",
            ],
            "shared_base_uniques": [],
            "best_strategy_title": "Consultar online o en Trade",
            "best_strategy_summary": "Usa el botón 'Consultar poe2db online' para obtener su base exacta y verificar si cae de un jefe o global.",
            "methods": [
                {
                    "title": "🛒 Buscar en el Mercado",
                    "verdict": "Recomendado",
                    "detail": "Verifica si hay copias en venta y su precio actual en Exalted/Divine.",
                },
            ],
        }

    low = info.name.lower()
    base_low = info.base_type.strip().lower()
    cls_low = info.item_class.strip().lower()

    # Otros únicos que comparten exactamente la misma base blanca
    shared_all: list[UniqueItemInfo] = []
    if base_low:
        for other in udb.all_uniques():
            if other.base_type.strip().lower() == base_low and other.name.lower() != low:
                shared_all.append(other)
    shared_global = [o.name for o in shared_all if not o.boss_exclusive]
    shared_boss = [o.name for o in shared_all if o.boss_exclusive]
    shared_base_names = sorted(o.name for o in shared_all)

    hint = UNIQUE_RARITY_HINTS.get(low, "")
    if info.boss_exclusive:
        rarity_tier = "Boss-Only (Exclusivo de Jefe)"
        rarity_color = "#f59e0b"
    elif hint == "T0" or (market_price_ex is not None and market_price_ex >= 2500):
        rarity_tier = "T0 — Chase / Ultra Raro"
        rarity_color = "#f43f5e"
    elif hint == "T1" or (market_price_ex is not None and market_price_ex >= 600):
        rarity_tier = "T1 — Muy Raro"
        rarity_color = "#fb923c"
    elif info.req_level >= 58 or (market_price_ex is not None and market_price_ex >= 120):
        rarity_tier = "T2 — Raro"
        rarity_color = "#facc15"
    else:
        rarity_tier = "T3-T4 — Común / Accesible"
        rarity_color = "#4ade80"

    boss_howto = BOSS_HOWTO_GUIDES.get(info.drop_source) if info.boss_exclusive else None

    # Análisis de Orb of Chance (regla real de PoE 2)
    chance_notes: list[str] = []
    if info.boss_exclusive:
        chance_status = "no"
        chance_title = "❌ NO sirve Orb of Chance (exclusivo de jefe)"
        chance_odds_text = "0% — nunca sale tirando Orb of Chance sobre una base blanca."
        chance_notes.append(f"Solo cae derrotando a: {info.drop_source}.")
        chance_notes.append("No gastes Orbs of Chance en bases blancas de este ítem.")
    elif cls_low in NON_CHANCEABLE_CLASSES or base_low in NON_CHANCEABLE_BASES or not info.chanceable:
        chance_status = "no"
        chance_title = f"❌ NO sirve Orb of Chance ({info.item_class or 'tipo no chanceable'})"
        chance_odds_text = "0% — en PoE 2 los Frascos, Joyas, Charms y Reliquias no aceptan Orb of Chance."
        chance_notes.append("Solo puede caer como drop natural (campaña/mapas/jefe) o comprarse en el Mercado.")
        if "flask" in cls_low:
            chance_notes.append("Tip: añade su clase o nombre en tu filtro de loot y revisa cofres/mapas con alta rareza.")
    else:
        chance_notes.append(f"Recoge toda base NORMAL (blanca) llamada '{info.base_type}' y usa Orb of Chance.")
        chance_notes.append("⚠️ En PoE 2, si el Orb of Chance falla, la base blanca SE DESTRUYE (ten muchas guardadas).")
        if shared_global:
            chance_notes.append(
                f"Compite en la misma base con: {', '.join(shared_global)} (reduce las chances de acertar justo este)."
            )
        if shared_boss:
            chance_notes.append(
                f"También existen en esta base pero NO salen por Chance (boss-only): {', '.join(shared_boss)}."
            )
        if hint == "T0" or rarity_tier.startswith("T0"):
            chance_status = "warn"
            chance_title = f"⚠️ Posible pero EXTREMO (~1 en cientos/miles)"
            chance_odds_text = (
                f"Probabilidad muy baja (tier T0 en '{info.base_type}')"
                + (f", compitiendo además con {', '.join(shared_global)}." if shared_global else ".")
            )
        elif hint == "T1" or rarity_tier.startswith("T1"):
            chance_status = "warn"
            chance_title = f"⚠️ Posible pero caro (tier T1 en '{info.base_type}')"
            chance_odds_text = "Requiere decenas o cientos de bases blancas + Orbs of Chance; suele salir más barato comprar."
        elif not shared_global:
            chance_status = "ok"
            chance_title = f"✅ SÍ sirve — ÚNICO exclusivo de '{info.base_type}'"
            chance_odds_text = "No compite con ningún otro único global en esta base blanca (es tu mejor apuesta con Chance)."
        else:
            chance_status = "ok"
            chance_title = f"✅ SÍ sirve sobre '{info.base_type}'"
            chance_odds_text = (
                f"Probabilidad moderada-baja; comparte base global con {', '.join(shared_global)}."
            )

    # Mejor estrategia + métodos ordenados
    methods: list[dict[str, str]] = []
    if info.boss_exclusive:
        best_title = f"Farmear {info.drop_source.replace('Jefe: ', '')} o comprarlo en Trade"
        best_summary = (
            f"Es exclusivo de jefe ({info.drop_location}). Si tu build ya puede hacer el encuentro, "
            "farmear el acceso es viable; si aún no llegas, junta Exalted/Divine y cómpralo directo."
        )
        methods.append({
            "title": f"👑 Farmear {info.drop_source}",
            "verdict": "SSF / Directo",
            "detail": info.drop_location,
        })
        methods.append({
            "title": "🛒 Comprar en el Mercado",
            "verdict": "Más rápido",
            "detail": "Ahorra RNG del boss; ideal si quieres el ítem garantizado hoy.",
        })
        methods.append({
            "title": "🎲 Orb of Chance",
            "verdict": "Imposible (0%)",
            "detail": "No funciona en drops exclusivos de jefes Pinnacle.",
        })
    elif not info.chanceable:
        best_title = "Comprarlo en el Mercado mientras farmeas mapas"
        best_summary = (
            f"Al ser {info.item_class or 'no chanceable'} de drop global, no puedes forzarlo con Orb of Chance. "
            "Farmea mapas con +Item Rarity/Quantity y revisa su precio en Trade."
        )
        methods.append({
            "title": "🛒 Comprar en el Mercado",
            "verdict": "Mejor opción",
            "detail": "Con precios estables suele ser mucho más rápido que esperar el drop natural.",
        })
        methods.append({
            "title": "🌍 Drop Global en mapas",
            "verdict": "Pasivo",
            "detail": f"{info.drop_location}. Sube tu 'Increased Rarity of Items found' en equipo/mapas.",
        })
        methods.append({
            "title": "🎲 Orb of Chance",
            "verdict": "Imposible (0%)",
            "detail": "PoE 2 no permite usar Orb of Chance en este tipo de objeto.",
        })
    elif hint == "T0" or rarity_tier.startswith("T0") or rarity_tier.startswith("T1"):
        best_title = "Farmear Currency en T15+ y comprarlo en Trade (+ Chance de extra)"
        best_summary = (
            f"Es un único {rarity_tier}. La vía más confiable es farmear mapas jugosos/jefes para "
            f"ahorrar currency y comprarlo; guarda bases blancas '{info.base_type}' solo como lotería extra."
        )
        methods.append({
            "title": "💰 Farmear Currency y comprar en Trade",
            "verdict": "Recomendado",
            "detail": "Evita quedarte sin nada por el RNG extremo de los T0/T1.",
        })
        methods.append({
            "title": f"🎲 Orb of Chance en '{info.base_type}'",
            "verdict": "Lotería extra",
            "detail": "Tira solo con bases y Orbs que te sobren; recuerda que destruye la base si falla.",
        })
        methods.append({
            "title": "🌍 Drop Global natural",
            "verdict": "Muy raro",
            "detail": f"{info.drop_location}. Prioriza mapas T15/T16 con densidad y rareza.",
        })
    else:
        best_title = (
            f"Orb of Chance en '{info.base_type}' o compra directa barata"
            if not shared_global
            else "Comparar precio en Trade vs intentos de Orb of Chance"
        )
        best_summary = (
            f"Drop global desde Nv. {info.req_level or 1}. "
            + (
                f"Como '{info.base_type}' no comparte pool global con otros únicos, probar Orbs of Chance en bases blancas es muy limpio."
                if not shared_global
                else f"Comparte base con {', '.join(shared_global)}, así que compara si sale más a cuenta comprarlo directo."
            )
        )
        methods.append({
            "title": f"🎲 Orb of Chance en '{info.base_type}'",
            "verdict": "Muy viable" if not shared_global else "Viable",
            "detail": "Resalta la base blanca en tu filtro de loot y guarda todas las que caigan.",
        })
        methods.append({
            "title": "🛒 Comprar en el Mercado",
            "verdict": "Rápido / Seguro",
            "detail": "Si el único está barato en Trade, cómpralo con buenos rolls en lugar de gastar Orbs of Chance.",
        })
        methods.append({
            "title": "🌍 Drop Global",
            "verdict": "Pasivo",
            "detail": f"{info.drop_location}.",
        })

    return {
        "found": True,
        "name": info.name,
        "base_type": info.base_type,
        "item_class": info.item_class,
        "req_level": info.req_level,
        "summary_mods": list(info.summary_mods),
        "market_price_ex": market_price_ex,
        "rarity_tier": rarity_tier,
        "rarity_color": rarity_color,
        "drop_source": info.drop_source,
        "drop_location": info.drop_location,
        "boss_exclusive": info.boss_exclusive,
        "boss_howto": boss_howto,
        "chanceable": info.chanceable,
        "chance_status": chance_status,
        "chance_title": chance_title,
        "chance_odds_text": chance_odds_text,
        "chance_notes": chance_notes,
        "shared_base_uniques": shared_base_names,
        "best_strategy_title": best_title,
        "best_strategy_summary": best_summary,
        "methods": methods,
    }


_GLOBAL_UNIQUE_DB: Optional[UniqueDatabase] = None


def get_unique_db() -> UniqueDatabase:
    global _GLOBAL_UNIQUE_DB
    if _GLOBAL_UNIQUE_DB is None:
        _GLOBAL_UNIQUE_DB = UniqueDatabase()
    return _GLOBAL_UNIQUE_DB
