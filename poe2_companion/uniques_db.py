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
    req = urllib.request.Request(url, headers=HEADERS_GZIP)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        if resp.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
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

        # Quitar notas entre paréntesis como "Astramentis (BiS)" o prefijos
        cleaned = re.sub(r"\([^)]*\)", "", raw).strip().lower()
        cleaned = re.sub(r"^(?:unique|único|unico):\s*", "", cleaned).strip()
        result: Optional[UniqueItemInfo] = None
        with self._lock:
            if cleaned in self._items:
                result = self._items[cleaned]
            elif raw_low in self._items:
                result = self._items[raw_low]
            elif len(cleaned) >= 4:
                c_tokens = set(re.findall(r"[a-z0-9]+", cleaned))
                best_match: Optional[tuple[int, UniqueItemInfo]] = None
                for k, v in self._items.items():
                    if cleaned == k:
                        result = v
                        break
                    k_tokens = set(re.findall(r"[a-z0-9]+", k))
                    matched = False
                    if len(cleaned) >= 5 and cleaned in k and (
                        c_tokens <= k_tokens or re.search(rf"(?<![a-z0-9]){re.escape(cleaned)}(?![a-z0-9])", k)
                    ):
                        matched = True
                    elif len(k) >= 5 and k in cleaned and (
                        k_tokens <= c_tokens or re.search(rf"(?<![a-z0-9]){re.escape(k)}(?![a-z0-9])", cleaned)
                    ):
                        matched = True
                    if matched:
                        score = -1 if (c_tokens and c_tokens == k_tokens) else abs(len(k) - len(cleaned))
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
            chanceable = item_class.strip().lower() not in NON_CHANCEABLE_CLASSES and bool(base_type)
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
                    parsed[bk] = bv
            with self._lock:
                self._items = parsed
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
        info = UniqueItemInfo(
            name=clean,
            base_type=base_type,
            slug=f"/us/{matched_slug}",
            drop_source=boss_src,
            drop_location=boss_loc,
            boss_exclusive=is_boss,
            chanceable=(not is_boss),
        )
        with self._lock:
            self._items[clean.lower()] = info
            try:
                self._save()
            except Exception:
                pass
        return info


_GLOBAL_UNIQUE_DB: Optional[UniqueDatabase] = None


def get_unique_db() -> UniqueDatabase:
    global _GLOBAL_UNIQUE_DB
    if _GLOBAL_UNIQUE_DB is None:
        _GLOBAL_UNIQUE_DB = UniqueDatabase()
    return _GLOBAL_UNIQUE_DB
