from __future__ import annotations

import json
import re
import statistics
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

from .economy_cache import Poe2EconomyCache
from .es_en_translator import translate_spanish_item_name, translate_spanish_mod_line_to_english
from .item_evaluator import DetailedItem
from .storage import load_catalog_cache, save_catalog_cache

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

CURRENCY_NAMES: dict[str, str] = {
    "exalted": "Exalted",
    "divine": "Divine",
    "chaos": "Chaos",
    "regal": "Regal",
    "alch": "Alchemy",
    "alchemy": "Alchemy",
    "vaal": "Vaal",
    "chance": "Chance",
    "annul": "Annulment",
    "aug": "Augmentation",
    "transmute": "Transmutation",
    "artificer": "Artificer's",
    "mirror": "Mirror",
    "gold": "Gold",
}

DEFAULT_TRADE_STATUS_OPTION = "securable"
TRADE_STATUS_OPTIONS: list[tuple[str, str]] = [
    ("Compra Instantánea", "securable"),
    ("Instantánea + Online", "available"),
    ("Solo susurro (Online)", "online"),
    ("Todos", "any"),
]

# Equivalencias base de respaldo en Exalted Orbs (se actualizan en vivo desde poe.ninja / /api/trade2/exchange)
DEFAULT_EXALTED_RATES: dict[str, float] = {
    "exalted": 1.0,
    "divine": 120.0,
    "chaos": 2.0,
    "annul": 18.0,
    "vaal": 0.5,
    "alchemy": 0.35,
    "alch": 0.35,
    "regal": 0.25,
    "chance": 0.35,
    "aug": 0.05,
    "transmute": 0.03,
    "mirror": 35000.0,
}

# Plantillas exactas en inglés de /api/trade2/data/stats que usamos para tasar ítems raros
STAT_TEMPLATES_TO_INDEX: dict[str, tuple[str, str]] = {
    "total_ele_res": ("pseudo", "+#% total Elemental Resistance"),
    "total_life": ("pseudo", "+# total maximum Life"),
    "total_es": ("pseudo", "+# total maximum Energy Shield"),
    "move_speed": ("explicit", "#% increased Movement Speed"),
    "spirit": ("explicit", "# to Spirit"),
    "attack_speed": ("explicit", "#% increased Attack Speed"),
    "cast_speed": ("explicit", "#% increased Cast Speed"),
    "melee_gems": ("explicit", "# to Level of all Melee Skills"),
    "spell_gems": ("explicit", "# to Level of all Spell Skills"),
    "proj_gems": ("explicit", "# to Level of all Projectile Skills"),
    "minion_gems": ("explicit", "# to Level of all Minion Skills"),
    "chaos_res": ("explicit", "#% to Chaos Resistance"),
    "crit_bonus": ("explicit", "#% to Critical Damage Bonus"),
    "crit_chance": ("explicit", "#% increased Critical Hit Chance"),
    "phys_pct": ("explicit", "#% increased Physical Damage"),
    "flat_phys_attacks": ("explicit", "Adds # to # Physical Damage to Attacks"),
    "all_attr": ("explicit", "# to all Attributes"),
    "strength": ("explicit", "# to Strength"),
    "dexterity": ("explicit", "# to Dexterity"),
    "intelligence": ("explicit", "# to Intelligence"),
    "mana": ("explicit", "# to maximum Mana"),
}

STAT_TEMPLATE_FALLBACKS: dict[str, list[tuple[str, str]]] = {
    "crit_bonus": [
        ("explicit", "#% increased Critical Damage Bonus"),
        ("explicit", "+#% to Critical Damage Bonus"),
    ],
    "crit_chance": [
        ("explicit", "#% to Critical Hit Chance"),
    ],
}

# Atajos en español/inglés para búsquedas manuales por atributos (sin nombre/base del objeto).
ATTRIBUTE_QUERY_ALIASES: dict[str, tuple[str, float]] = {
    "spell_gems": ("spell_gems", 1.0), "spell": ("spell_gems", 1.0), "spell_skills": ("spell_gems", 1.0),
    "hechizos": ("spell_gems", 1.0), "spells": ("spell_gems", 1.0),
    "melee_gems": ("melee_gems", 1.0), "melee": ("melee_gems", 1.0), "cuerpo": ("melee_gems", 1.0),
    "proj_gems": ("proj_gems", 1.0), "projectile": ("proj_gems", 1.0), "proyectil": ("proj_gems", 1.0),
    "minion_gems": ("minion_gems", 1.0), "minion": ("minion_gems", 1.0), "esbirro": ("minion_gems", 1.0),
    "spirit": ("spirit", 1.0), "espiritu": ("spirit", 1.0), "espíritu": ("spirit", 1.0),
    "all_attr": ("all_attr", 1.0), "all_attributes": ("all_attr", 1.0), "atributos": ("all_attr", 1.0),
    "str": ("strength", 1.0), "strength": ("strength", 1.0), "fuerza": ("strength", 1.0),
    "dex": ("dexterity", 1.0), "dexterity": ("dexterity", 1.0), "destreza": ("dexterity", 1.0),
    "int": ("intelligence", 1.0), "intelligence": ("intelligence", 1.0), "inteligencia": ("intelligence", 1.0),
    "life": ("total_life", 1.0), "vida": ("total_life", 1.0),
    "mana": ("mana", 1.0), "maná": ("mana", 1.0),
    "cast_speed": ("cast_speed", 1.0), "cast": ("cast_speed", 1.0),
    "attack_speed": ("attack_speed", 1.0), "attackspeed": ("attack_speed", 1.0),
    "move_speed": ("move_speed", 1.0), "ms": ("move_speed", 1.0),
    "crit": ("crit_bonus", 1.0), "crit_bonus": ("crit_bonus", 1.0),
    "ele_res": ("total_ele_res", 1.0), "res": ("total_ele_res", 1.0),
    "chaos_res": ("chaos_res", 1.0), "chaos": ("chaos_res", 1.0),
}

# Orden de atributos más buscados por el mercado/builds (de mayor a menor impacto en precio).
MARKET_ATTRIBUTE_PRIORITY: list[str] = [
    "spell_gems", "melee_gems", "proj_gems", "minion_gems",
    "spirit", "all_attr", "intelligence", "strength", "dexterity",
    "cast_speed", "attack_speed", "move_speed", "crit_bonus",
    "mana", "total_life", "total_ele_res", "chaos_res",
]

# Familia de ranura -> categoría real de Trade2 (para comparar anillo con anillos, no con cascos).
SLOT_FAMILY_TO_TRADE_CATEGORY: dict[str, str] = {
    "weapon": "weapon",
    "ring": "accessory.ring",
    "amulet": "accessory.amulet",
    "belt": "accessory.belt",
    "jewel": "jewel",
    "helmet": "armour.helmet",
    "chest": "armour.chest",
    "gloves": "armour.gloves",
    "boots": "armour.boots",
    "offhand": "armour.focus",
}


_JEWEL_PRIORITY_KEYWORDS = (
    "damage", "critical", "speed", "energy shield", "life", "spirit", "minion",
    "block", "area of effect", "presence", "reservation", "rage", "ailment",
    "bleed", "poison", "ignite", "shock", "chill", "freeze", "projectile",
    "spell", "melee", "attack", "armour", "evasion", "resistance", "mana",
)


def match_explicit_mod_line(
    mod_line: str,
    explicit_stat_map: dict[str, str],
) -> Optional[tuple[str, float, str]]:
    """Empareja una línea de modificador explícito (ej. de una Joya o Raro) contra /data/stats."""
    if not mod_line or not explicit_stat_map:
        return None
    raw = str(mod_line).strip()
    low_raw = raw.lower()
    if any(tag in low_raw for tag in ("(implicit)", "(enchant)", "(rune)")):
        return None
    clean = re.sub(r"\s*\((?:fractured|desecrated|crafted)\)\s*$", "", raw, flags=re.IGNORECASE).strip()
    if not clean:
        return None

    def _try_match(txt: str) -> Optional[tuple[str, float, str]]:
        nums = [float(x) for x in re.findall(r"[+-]?\d+(?:\.\d+)?", txt)]
        avg_val = (sum(abs(v) for v in nums) / len(nums)) if nums else 0.0
        cands: list[str] = []
        c1 = re.sub(r"[+-]?\d+(?:\.\d+)?", "#", txt).strip().lower()
        c2 = re.sub(r"\d+(?:\.\d+)?", "#", txt).strip().lower()
        for c in (c1, c2, c1.lstrip("+"), c2.lstrip("+")):
            if c and c not in cands:
                cands.append(c)
        for tpl in cands:
            sid = explicit_stat_map.get(tpl)
            if sid:
                short = txt if len(txt) <= 44 else (txt[:41] + "...")
                return (sid, avg_val, short)
        if "reduced" in c1:
            alt = c1.replace("reduced", "increased")
            sid = explicit_stat_map.get(alt) or explicit_stat_map.get(alt.lstrip("+"))
            if sid:
                short = txt if len(txt) <= 44 else (txt[:41] + "...")
                return (sid, 0.0, short)
        return None

    hit = _try_match(clean)
    if hit is not None:
        return hit
    en_clean = translate_spanish_mod_line_to_english(clean)
    if en_clean and en_clean != clean:
        return _try_match(en_clean)
    return None


ATTRIBUTE_LABELS: dict[str, str] = {
    "spell_gems": "+ Spell Skills", "melee_gems": "+ Melee Skills", "proj_gems": "+ Projectile Skills",
    "minion_gems": "+ Minion Skills", "spirit": "+ Spirit", "all_attr": "+ All Attributes",
    "strength": "+ Strength", "dexterity": "+ Dexterity", "intelligence": "+ Intelligence",
    "cast_speed": "% Cast Speed", "attack_speed": "% Attack Speed", "move_speed": "% Move Speed",
    "crit_bonus": "% Crit Damage Bonus", "mana": "+ Mana", "total_life": "+ Life",
    "total_ele_res": "% Total Ele Res", "chaos_res": "% Chaos Res",
}


@dataclass
class UniqueCatalogItem:
    name: str
    base_type: str
    category: str

    @property
    def display(self) -> str:
        return f"{self.name} — {self.base_type}" if self.base_type else self.name


@dataclass
class TradeListing:
    name: str
    type_line: str
    price_amount: float
    price_currency: str
    price_type: str
    ilvl: int
    corrupted: bool
    unidentified: bool
    seller_account: str
    indexed_ago: str
    icon_url: str = ""
    equiv_exalted: float = 0.0
    is_price_fix_suspect: bool = False
    implicit_mods: list[str] = field(default_factory=list)
    explicit_mods: list[str] = field(default_factory=list)

    @property
    def price_label(self) -> str:
        amt = int(self.price_amount) if float(self.price_amount).is_integer() else round(self.price_amount, 2)
        curr = CURRENCY_NAMES.get(self.price_currency.lower(), self.price_currency)
        return f"{amt} {curr}"


@dataclass
class TradeSearchResult:
    item_query: str
    league: str
    query_id: str
    total_found: int
    trade_url: str
    min_price_label: str
    median_price_label: str
    price_fixer_warning: str = ""
    exchange_rate_note: str = ""
    applied_filters_summary: str = ""
    listings: list[TradeListing] = field(default_factory=list)
    sparkline_points: list[float] = field(default_factory=list)
    estimated_exalted: float = 0.0
    stack_size: int = 1


@dataclass
class ClipboardParsedItem:
    rarity: str
    name: str
    base_type: str
    ilvl: int = 0
    corrupted: bool = False
    unidentified: bool = False
    raw_text: str = ""


@dataclass
class SpecialMarketItem:
    """Ítem no-raro o misceláneo tasable por nombre/tipo + filtros específicos de Trade2."""
    kind: str  # "area_level_key", "uncut_gem", "skill_gem", "waystone", "unique", "currency_or_misc"
    name: str
    base_type: str
    item_class: str = ""
    rarity: str = ""
    area_level: int = 0
    num_trials: int = 0
    gem_level: int = 0
    quality: int = 0
    waystone_tier: int = 0
    ilvl: int = 0
    unidentified: bool = False
    corrupted: bool = False
    raw_text: str = ""
    stack_size: int = 1

    @property
    def display_label(self) -> str:
        base = self.name or self.base_type
        if self.kind == "area_level_key" and self.area_level > 0:
            return f"{base} (Nv.Área {self.area_level})"
        if self.kind == "uncut_gem" and self.gem_level > 0:
            clean = re.sub(r"\s*\(Level\s+\d+\)\s*$", "", base, flags=re.IGNORECASE)
            return f"{clean} (Nv.{self.gem_level})"
        if self.kind == "waystone" and self.waystone_tier > 0:
            return f"Waystone (Tier {self.waystone_tier})"
        if self.kind == "skill_gem" and self.gem_level > 0:
            return f"{base} (Nv.{self.gem_level}" + (f" +{self.quality}%Q)" if self.quality else ")")
        return base


_EQUIP_CLASS_NAMES_LOW = {
    "daggers", "claws", "one hand swords", "two hand swords", "one hand axes",
    "two hand axes", "one hand maces", "two hand maces", "quarterstaves",
    "staves", "wands", "sceptres", "bows", "crossbows", "spears", "flails",
    "talismans", "body armours", "helmets", "gloves", "boots", "shields",
    "tower shields", "crest shields", "targes",
    "bucklers", "foci", "quivers", "amulets", "rings", "belts", "jewels",
    "life flasks", "mana flasks", "charms",
    "dagas", "garras", "espadas a una mano", "espadas a dos manos",
    "hachas a una mano", "hachas a dos manos", "mazas a una mano",
    "mazas a dos manos", "bastones de combate", "bastones de guerra",
    "bastones", "varitas", "cetros", "arcos", "ballestas", "lanzas",
    "flagelos", "talismanes", "armaduras corporales", "cascos", "guantes",
    "botas", "escudos", "escudos de torre", "escudos de blasón", "escudos de blason", "adargas",
    "rodelas", "focos", "carcajes", "amuletos",
    "anillos", "cinturones", "joyas", "frascos de vida", "frascos de maná",
}

_TRADE_BRACKET_RE = re.compile(r"\[(?:[^|\]]*\|)?([^\]]+)\]")


def _clean_trade_mod_entry(entry: Any) -> str:
    if isinstance(entry, dict):
        raw = str(entry.get("description") or entry.get("text") or "")
    else:
        raw = str(entry or "")
    return _TRADE_BRACKET_RE.sub(r"\1", raw).strip()


def _extract_first_int(pattern: str, text: str) -> int:
    m = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
    if not m:
        return 0
    for grp in m.groups():
        if grp is not None:
            try:
                return int(grp)
            except ValueError:
                pass
    return 0


def parse_special_or_misc_clipboard_item(
    clipboard_text: str, known_uniques: Optional[dict[str, UniqueCatalogItem]] = None
) -> Optional[SpecialMarketItem]:
    """
    Detecta objetos de PoE 2 que deben buscarse por tipo/nombre + filtros misceláneos en Trade2:
    - Djinn Barya / Inscribed Ultimatum / Expedition Logbook (con Area Level y Number of Trials)
    - Uncut Skill / Spirit / Support Gems (con Gem Level)
    - Skill / Spirit / Support Gems (con Level / Quality)
    - Waystones (con Tier)
    - Únicos (naranjas)
    - Currency, Omens, Runes, Soul Cores, Essences, Catalysts, Distilled Emotions, Tablets, Relics, Boss Keys
    No captura equipo raro/mágico/normal (sigue el flujo de evaluación por atributos).
    """
    txt = (clipboard_text or "").strip()
    if not txt:
        return None

    # Caso de línea única con nombre de único conocido
    if "\n" not in txt and len(txt) <= 70:
        if known_uniques and txt.lower() in known_uniques:
            u = known_uniques[txt.lower()]
            return SpecialMarketItem(
                kind="unique", name=u.name, base_type=u.base_type, rarity="Unique", raw_text=txt
            )
        return None

    if "--------" not in txt and "Rarity:" not in txt and "Rareza:" not in txt:
        return None

    blocks = [b.strip() for b in txt.split("--------") if b.strip()]
    if not blocks:
        return None

    hdr_lines = [ln.strip() for ln in blocks[0].splitlines() if ln.strip()]
    item_class = ""
    rarity = ""
    title_lines: list[str] = []
    for ln in hdr_lines:
        low = ln.lower()
        if low.startswith("item class:") or low.startswith("clase de objeto:"):
            item_class = ln.split(":", 1)[1].strip()
        elif low.startswith("rarity:") or low.startswith("rareza:"):
            rarity = ln.split(":", 1)[1].strip()
        else:
            title_lines.append(ln)

    cls_low = item_class.lower()
    rar_low = rarity.lower()
    name = title_lines[0] if len(title_lines) >= 2 else ""
    raw_base_type = title_lines[1] if len(title_lines) >= 2 else (title_lines[0] if title_lines else "")
    if not raw_base_type:
        return None
    base_type = translate_spanish_item_name(raw_base_type)

    base_low = base_type.lower()
    area_lvl = _extract_first_int(r"^(?:Area Level|Nivel de [aá]rea):\s*(\d+)", txt)
    num_trials = _extract_first_int(r"^(?:Number of Trials|N[úu]mero de pruebas):\s*(\d+)", txt)
    ilvl = _extract_first_int(r"^(?:Item Level|Nivel de objeto):\s*(\d+)", txt)
    quality = _extract_first_int(r"^(?:Quality|Item Quality|Calidad):\s*\+?(\d+)%", txt)
    stack_size = max(1, _extract_first_int(r"^(?:Stack Size|Tama[ñn]o de pila):\s*(\d+)", txt) or 1)
    unidentified = bool(re.search(r"^(?:Unidentified|Sin identificar)$", txt, re.IGNORECASE | re.MULTILINE))
    corrupted = bool(re.search(r"^(?:Corrupted|Corrupto)$", txt, re.IGNORECASE | re.MULTILINE))

    # 1. Únicos (siempre antes que moneda/misc, para no perder únicos de Relics/Jewels/Tablets/etc.)
    if rar_low in ("unique", "único", "unico"):
        u_name = name or (base_type if not unidentified else "")
        u_base = base_type
        if not name and known_uniques and base_low in known_uniques:
            u_name = known_uniques[base_low].name
            u_base = known_uniques[base_low].base_type
        return SpecialMarketItem(
            kind="unique",
            name=u_name,
            base_type=u_base,
            item_class=item_class,
            rarity="Unique",
            ilvl=ilvl,
            unidentified=unidentified,
            corrupted=corrupted,
            raw_text=txt,
        )

    # 2. Llaves con Nivel de Área: Djinn Barya, Inscribed Ultimatum, Expedition Logbook
    if (
        "djinn barya" in base_low
        or "inscribed ultimatum" in base_low
        or "expedition logbook" in base_low
        or cls_low in ("trial coins", "inscribed ultimatum", "expedition logbooks", "monedas de prueba")
        or (area_lvl > 0 and cls_low in ("miscellaneous map items", "objetos de mapa varios"))
    ):
        clean_base = base_type
        if "djinn barya" in base_low:
            clean_base = "Djinn Barya"
        elif "inscribed ultimatum" in base_low:
            clean_base = "Inscribed Ultimatum"
        elif "expedition logbook" in base_low:
            clean_base = "Expedition Logbook"
        return SpecialMarketItem(
            kind="area_level_key",
            name="",
            base_type=clean_base,
            item_class=item_class,
            rarity=rarity,
            area_level=area_lvl,
            num_trials=num_trials,
            ilvl=ilvl,
            corrupted=corrupted,
            raw_text=txt,
        )

    # 3. Gemas sin cortar (Uncut Skill / Spirit / Support Gem)
    if base_low.startswith("uncut ") or "uncut" in cls_low:
        gem_lvl = _extract_first_int(r"\(Level\s+(\d+)\)", base_type)
        if not gem_lvl:
            gem_lvl = _extract_first_int(r"^(?:Level|Nivel):\s*(\d+)", txt)
        if not gem_lvl and ilvl > 0:
            gem_lvl = ilvl
        clean_base = re.sub(r"\s*\(Level\s+\d+\)\s*$", "", base_type, flags=re.IGNORECASE).strip()
        return SpecialMarketItem(
            kind="uncut_gem",
            name="",
            base_type=clean_base,
            item_class=item_class,
            rarity=rarity,
            gem_level=gem_lvl,
            ilvl=ilvl,
            raw_text=txt,
        )

    # 4. Waystones
    if cls_low in ("waystones", "piedras de camino") or base_low.startswith("waystone"):
        ws_tier = _extract_first_int(r"\(Tier\s+(\d+)\)", base_type)
        if not ws_tier:
            ws_tier = _extract_first_int(r"^(?:Waystone Tier|Nivel de piedra del? camino):\s*(\d+)", txt)
        if not ws_tier:
            mon_lvl = _extract_first_int(r"^(?:Monster Level|Nivel de monstruo):\s*(\d+)", txt)
            if mon_lvl >= 65:
                ws_tier = max(1, mon_lvl - 64)
        return SpecialMarketItem(
            kind="waystone",
            name=name,
            base_type=f"Waystone (Tier {ws_tier})" if ws_tier > 0 else "Waystone",
            item_class=item_class,
            rarity=rarity,
            waystone_tier=ws_tier,
            ilvl=ilvl,
            corrupted=corrupted,
            raw_text=txt,
        )

    # 5. Gemas activas / de soporte / espíritu
    if cls_low in ("skill gems", "support gems", "spirit gems", "active skill gems", "gemas de habilidad", "gemas de soporte"):
        gem_lvl = _extract_first_int(r"^(?:Level|Nivel):\s*(\d+)", txt)
        return SpecialMarketItem(
            kind="skill_gem",
            name="",
            base_type=base_type,
            item_class=item_class,
            rarity=rarity,
            gem_level=gem_lvl,
            quality=quality,
            corrupted=corrupted,
            raw_text=txt,
        )

    # 6. Currency, Omens, Runes, Soul Cores, Essences, Catalysts, Distilled Emotions, Tablets, Relics, Pinnacle Keys
    misc_classes = (
        "stackable currency", "currency", "moneda", "omen", "omens", "presagios",
        "socketable", "runes", "soul cores", "map fragments", "pinnacle keys",
        "tablets", "tablet", "relics", "relic", "expedition", "breach", "delirium",
        "ritual", "catalysts", "distilled emotions", "essences", "misc map items",
        "miscellaneous map items",
    )
    misc_base_hints = (
        "omen of ", "breachstone", "simulacrum", "audience with the king",
        "crisis fragment", "cowardly fate", "deadly fate", "victorious fragment",
        "distilled ", "catalyst", "soul core", "tablet", "divine orb",
        "exalted orb", "chaos orb", "mirror of kalandra", "orb of annulment",
        "essence of ", "greater essence", "perfect jeweller", "greater jeweller",
        "lesser jeweller", "vaal orb", "regal orb", "orb of alchemy", "orb of chance",
    )
    is_equip_cls = cls_low in _EQUIP_CLASS_NAMES_LOW
    if not is_equip_cls and (
        rar_low in ("currency", "moneda")
        or cls_low in misc_classes
        or any(h in base_low for h in misc_base_hints)
    ):
        return SpecialMarketItem(
            kind="currency_or_misc",
            name="",
            base_type=base_type,
            item_class=item_class,
            rarity=rarity,
            area_level=area_lvl,
            ilvl=ilvl,
            corrupted=corrupted,
            raw_text=txt,
            stack_size=stack_size,
        )

    return None


def format_relative_time(iso_utc: str) -> str:
    if not iso_utc:
        return "-"
    try:
        dt = datetime.fromisoformat(iso_utc.replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        secs = max(0, int((now - dt).total_seconds()))
        if secs < 60:
            return f"hace {secs}s"
        mins = secs // 60
        if mins < 60:
            return f"hace {mins}m"
        hrs = mins // 60
        if hrs < 24:
            return f"hace {hrs}h"
        days = hrs // 24
        return f"hace {days}d"
    except Exception:
        return iso_utc[:10]


def parse_poe2_clipboard_item(
    clipboard_text: str, known_uniques: Optional[dict[str, UniqueCatalogItem]] = None
) -> Optional[ClipboardParsedItem]:
    txt = (clipboard_text or "").strip()
    if not txt:
        return None

    if "\n" not in txt and len(txt) <= 70:
        if known_uniques:
            low = txt.lower()
            if low in known_uniques:
                item = known_uniques[low]
                return ClipboardParsedItem(
                    rarity="Unique",
                    name=item.name,
                    base_type=item.base_type,
                    raw_text=txt,
                )
        return None

    if "--------" not in txt and "Rarity:" not in txt and "Rareza:" not in txt:
        return None

    blocks = [b.strip() for b in txt.split("--------") if b.strip()]
    if not blocks:
        return None

    header_lines = [ln.strip() for ln in blocks[0].splitlines() if ln.strip()]
    rarity = ""
    non_meta_lines: list[str] = []
    for ln in header_lines:
        if ln.lower().startswith("item class:") or ln.lower().startswith("clase de objeto:"):
            continue
        if ln.lower().startswith("rarity:") or ln.lower().startswith("rareza:"):
            rarity = ln.split(":", 1)[1].strip()
            continue
        non_meta_lines.append(ln)

    unidentified = any(
        ln.strip().lower() in ("unidentified", "sin identificar")
        for b in blocks
        for ln in b.splitlines()
    )
    corrupted = any(
        ln.strip().lower() in ("corrupted", "corrupto")
        for b in blocks
        for ln in b.splitlines()
    )
    ilvl = 0
    m_ilvl = re.search(r"(?:Item Level|Nivel de objeto):\s*(\d+)", txt, re.IGNORECASE)
    if m_ilvl:
        ilvl = int(m_ilvl.group(1))

    name = ""
    base_type = ""
    if len(non_meta_lines) >= 2:
        name = non_meta_lines[0]
        base_type = translate_spanish_item_name(non_meta_lines[1])
    elif len(non_meta_lines) == 1:
        base_type = translate_spanish_item_name(non_meta_lines[0])
        if known_uniques and base_type.lower() in known_uniques:
            name = known_uniques[base_type.lower()].name
            base_type = known_uniques[base_type.lower()].base_type

    return ClipboardParsedItem(
        rarity=rarity or "Unknown",
        name=name,
        base_type=base_type,
        ilvl=ilvl,
        corrupted=corrupted,
        unidentified=unidentified,
        raw_text=txt,
    )


class Poe2TradeClient:
    """Cliente oficial de Trade de PoE 2 con cambio de divisas en vivo, detector de Price-Fixers y tasador de Raros."""

    BASE_API = "https://www.pathofexile.com/api/trade2"
    BASE_WEB = "https://www.pathofexile.com/trade2/search/poe2"

    def __init__(self, poesessid: str = "") -> None:
        self.poesessid = poesessid.strip()
        self._last_request_ts: float = 0.0
        self._min_interval: float = 1.25
        self.leagues: list[str] = [
            "Conquerors of Wraeclast",
            "HC Conquerors of Wraeclast",
            "Standard",
            "Hardcore",
        ]
        self.uniques: list[UniqueCatalogItem] = []
        self.uniques_by_lower: dict[str, UniqueCatalogItem] = {}
        self.stat_ids: dict[str, str] = {}
        self.explicit_stat_map: dict[str, str] = {}
        self._rates_cache: dict[str, tuple[float, dict[str, float]]] = {}
        self._throttle_lock = threading.Lock()
        self.economy_cache = Poe2EconomyCache()

    def get_cached_rates(self, league: str) -> Optional[dict[str, float]]:
        """Devuelve tasas cacheadas de la liga sin acceder a atributos privados."""
        lg = (league or "").strip()
        cached = self._rates_cache.get(lg)
        if cached and cached[1]:
            return dict(cached[1])
        return self.economy_cache.get_exchange_rates(lg)

    def set_poesessid(self, poesessid: str) -> None:
        self.poesessid = (poesessid or "").strip()

    def _headers(self) -> dict[str, str]:
        h = {
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
            "Content-Type": "application/json",
        }
        if self.poesessid:
            h["Cookie"] = f"POESESSID={self.poesessid}"
        return h

    def _throttle(self) -> None:
        with self._throttle_lock:
            elapsed = time.monotonic() - self._last_request_ts
            if elapsed < self._min_interval:
                time.sleep(self._min_interval - elapsed)
            self._last_request_ts = time.monotonic()

    def _request_json(
        self, url: str, payload: Optional[dict[str, Any]] = None, timeout: int = 15
    ) -> dict[str, Any]:
        self._throttle()
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        method = "POST" if payload is not None else "GET"
        req = urllib.request.Request(url, data=data, headers=self._headers(), method=method)
        try:
            from .app_security import read_bounded_http_response

            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = read_bounded_http_response(resp, max_bytes=15 * 1024 * 1024).decode("utf-8")
                parsed = json.loads(raw)
                if not isinstance(parsed, dict):
                    raise RuntimeError("Respuesta inesperada de PoE 2 Trade API (JSON no es objeto).")
                return parsed
        except urllib.error.HTTPError as e:
            if e.code == 429:
                retry_after = e.headers.get("Retry-After", "10")
                raise RuntimeError(
                    f"Límite de consultas de GGG alcanzado (HTTP 429). Espera {retry_after}s antes de buscar de nuevo."
                ) from e
            body = ""
            try:
                body = e.read().decode("utf-8", errors="ignore")[:250]
            except Exception:
                pass
            raise RuntimeError(f"Error HTTP {e.code} en PoE 2 Trade API: {body or e.reason}") from e
        except urllib.error.URLError as e:
            raise RuntimeError(f"No se pudo conectar a pathofexile.com: {e.reason}") from e
        except (TimeoutError, OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
            raise RuntimeError(f"Respuesta inválida o tiempo agotado en PoE 2 Trade API: {e}") from e

    # --------------------------------------------------------------------------
    # CATÁLOGO DE LIGAS, 844+ ÚNICOS E IDS DE STATS PARA ÍTEMS RAROS
    # --------------------------------------------------------------------------
    def load_or_fetch_catalog(self, force_refresh: bool = False) -> tuple[list[str], list[UniqueCatalogItem]]:
        cached = None if force_refresh else load_catalog_cache()
        now_ts = time.time()

        if cached and (now_ts - float(cached.get("timestamp", 0)) < 86400):
            leagues = cached.get("leagues") or self.leagues
            raw_uniques = cached.get("uniques") or []
            cached_stats = cached.get("stat_ids") or {}
            cached_explicit = cached.get("explicit_stat_map") or {}
            # Forzar recarga si la caché vieja no traía crit_bonus / phys_pct / explicit_stat_map (necesario para Joyas)
            if raw_uniques and cached_stats and cached_explicit and "crit_bonus" in cached_stats and "phys_pct" in cached_stats:
                self.leagues = [str(x) for x in leagues]
                self.stat_ids = {str(k): str(v) for k, v in cached_stats.items()}
                self.explicit_stat_map = {str(k): str(v) for k, v in cached_explicit.items()}
                self._set_uniques([
                    UniqueCatalogItem(
                        name=str(u.get("name", "")),
                        base_type=str(u.get("base_type", "")),
                        category=str(u.get("category", "")),
                    )
                    for u in raw_uniques
                    if u.get("name")
                ])
                return self.leagues, self.uniques

        # 1. Ligas activas
        try:
            ldata = self._request_json(f"{self.BASE_API}/data/leagues")
            fetched_leagues: list[str] = []
            for entry in ldata.get("result", []):
                lid = str(entry.get("id", "")).strip()
                if lid and lid not in fetched_leagues:
                    fetched_leagues.append(lid)
            if fetched_leagues:
                self.leagues = fetched_leagues
        except Exception:
            pass

        # 2. Catálogo de ítems únicos en inglés (con fallback a caché local si estamos offline o en 429)
        try:
            idata = self._request_json(f"{self.BASE_API}/data/items")
        except Exception:
            if cached and cached.get("uniques"):
                self.leagues = [str(x) for x in (cached.get("leagues") or self.leagues)]
                self.stat_ids = {str(k): str(v) for k, v in (cached.get("stat_ids") or {}).items()}
                if cached.get("explicit_stat_map"):
                    self.explicit_stat_map = {str(k): str(v) for k, v in (cached.get("explicit_stat_map") or {}).items()}
                self._set_uniques([
                    UniqueCatalogItem(
                        name=str(u.get("name", "")),
                        base_type=str(u.get("base_type", "")),
                        category=str(u.get("category", "")),
                    )
                    for u in (cached.get("uniques") or [])
                    if u.get("name")
                ])
                return self.leagues, self.uniques
            raise
        parsed_uniques: list[UniqueCatalogItem] = []
        seen: set[str] = set()
        for cat in idata.get("result", []):
            cat_id = str(cat.get("id", ""))
            for entry in cat.get("entries", []):
                flags = entry.get("flags") or {}
                if flags.get("unique"):
                    uname = str(entry.get("name", "")).strip()
                    utype = str(entry.get("type", "")).strip()
                    if uname and uname.lower() not in seen:
                        seen.add(uname.lower())
                        parsed_uniques.append(
                            UniqueCatalogItem(name=uname, base_type=utype, category=cat_id)
                        )
        parsed_uniques.sort(key=lambda x: x.name.lower())

        # 3. IDs oficiales de stats para búsqueda de Raros (con fallbacks para PoE 2 1.0)
        try:
            sdata = self._request_json(f"{self.BASE_API}/data/stats")
            indexed_stats: dict[str, str] = {}
            entries_by_grp: dict[str, dict[str, str]] = {"pseudo": {}, "explicit": {}}
            for grp in sdata.get("result", []):
                gid = str(grp.get("id", ""))
                if gid not in entries_by_grp:
                    continue
                for entry in grp.get("entries", []):
                    txt = str(entry.get("text", "")).strip().lower()
                    eid = str(entry.get("id", "")).strip()
                    if txt and eid and txt not in entries_by_grp[gid]:
                        entries_by_grp[gid][txt] = eid

            for key_alias, (want_grp, want_txt) in STAT_TEMPLATES_TO_INDEX.items():
                eid = entries_by_grp.get(want_grp, {}).get(want_txt.lower(), "")
                if not eid:
                    for fb_grp, fb_txt in STAT_TEMPLATE_FALLBACKS.get(key_alias, []):
                        eid = entries_by_grp.get(fb_grp, {}).get(fb_txt.lower(), "")
                        if eid:
                            break
                if eid:
                    indexed_stats[key_alias] = eid
            if entries_by_grp.get("explicit"):
                self.explicit_stat_map = dict(entries_by_grp["explicit"])
            if indexed_stats:
                self.stat_ids = indexed_stats
        except Exception:
            pass

        if parsed_uniques:
            self._set_uniques(parsed_uniques)
            save_catalog_cache(
                {
                    "timestamp": now_ts,
                    "leagues": self.leagues,
                    "stat_ids": self.stat_ids,
                    "explicit_stat_map": self.explicit_stat_map,
                    "uniques": [
                        {"name": u.name, "base_type": u.base_type, "category": u.category}
                        for u in parsed_uniques
                    ],
                }
            )
        return self.leagues, self.uniques

    def _set_uniques(self, items: list[UniqueCatalogItem]) -> None:
        self.uniques = items
        self.uniques_by_lower = {u.name.lower(): u for u in items}

    # --------------------------------------------------------------------------
    # TASAS DE CAMBIO EN VIVO (DIVINE / CHAOS -> EXALTED)
    # --------------------------------------------------------------------------
    def get_exchange_rates(self, league: str) -> dict[str, float]:
        """Obtiene el valor en Exalted Orbs de Divine, Chaos y otras divisas (poe.ninja en vivo + fallback Trade2)."""
        now = time.time()
        cached = self._rates_cache.get(league)
        if cached and (now - cached[0] < 1800):
            return cached[1]

        rates = dict(DEFAULT_EXALTED_RATES)
        live_keys: set[str] = set()

        # 1. Priorizar tasas reales de poe.ninja (economy_cache) — reflejan precios de Compra Instantánea
        eco_rates = self.economy_cache.get_exchange_rates(league)
        if not eco_rates or not self.economy_cache.is_fresh(league):
            try:
                self.economy_cache.refresh_league(league, timeout=4.0)
            except Exception:
                pass
            eco_rates = self.economy_cache.get_exchange_rates(league)

        if isinstance(eco_rates, dict):
            for k in ("divine", "chaos"):
                try:
                    v = float(eco_rates.get(k) or 0.0)
                except (TypeError, ValueError):
                    v = 0.0
                if v > 0:
                    rates[k] = round(v, 2)
                    live_keys.add(k)

        for r_key, item_name in (
            ("annul", "Orb of Annulment"),
            ("vaal", "Vaal Orb"),
            ("alchemy", "Orb of Alchemy"),
            ("alch", "Orb of Alchemy"),
            ("regal", "Regal Orb"),
            ("chance", "Orb of Chance"),
            ("mirror", "Mirror of Kalandra"),
        ):
            try:
                q = self.economy_cache.lookup_instant_price(item_name, league, allow_fetch=False)
                if q is not None and float(q.exalted_value or 0.0) > 0:
                    rates[r_key] = round(float(q.exalted_value), 2)
            except Exception:
                pass

        # 2. Solo consultar Trade2 /exchange para Divine o Chaos si economy_cache no los trajo
        quoted_league = urllib.parse.quote(league.strip())
        ex_url = f"{self.BASE_API}/exchange/poe2/{quoted_league}"

        for target_curr in ("divine", "chaos"):
            if target_curr in live_keys:
                continue
            try:
                payload = {
                    "query": {
                        "status": {"option": "online"},
                        "have": ["exalted"],
                        "want": [target_curr],
                    },
                    "sort": {"have": "asc"},
                    "engine": "new",
                }
                edata = self._request_json(ex_url, payload=payload, timeout=10)
                ratios: list[float] = []
                for item in (edata.get("result") or {}).values():
                    offers = (item.get("listing") or {}).get("offers") or []
                    for off in offers:
                        ex_amt = float((off.get("exchange") or {}).get("amount", 0) or 0)
                        it_amt = float((off.get("item") or {}).get("amount", 0) or 0)
                        if ex_amt > 0 and it_amt > 0:
                            ratios.append(ex_amt / it_amt)
                # Ignorar la oferta #1 si hay suficientes ofertas (evita price-fixers en el currency exchange)
                if len(ratios) >= 4:
                    rates[target_curr] = round(statistics.median(ratios[1:7]), 2)
                elif ratios:
                    rates[target_curr] = round(statistics.median(ratios), 2)
            except Exception:
                pass

        self._rates_cache[league] = (now, rates)
        return rates

    def format_exchange_note(self, rates: dict[str, float]) -> str:
        div_ex = rates.get("divine", 120.0)
        ch_ex = rates.get("chaos", 2.0)
        div_fmt = int(div_ex) if float(div_ex).is_integer() else round(div_ex, 1)
        ch_fmt = int(ch_ex) if float(ch_ex).is_integer() else round(ch_ex, 2)
        return f"💱 Cambio en vivo: 1 Divine ≈ {div_fmt} Exalted  |  1 Chaos ≈ {ch_fmt} Exalted"

    # --------------------------------------------------------------------------
    # BÚSQUEDA DE ÍTEMS ÚNICOS EN INGLÉS
    # --------------------------------------------------------------------------
    def resolve_query_text(self, user_input: str) -> tuple[str, str]:
        q = (user_input or "").strip()
        if "—" in q:
            q = q.split("—", 1)[0].strip()
        elif " - " in q and q.split(" - ", 1)[0].strip().lower() in self.uniques_by_lower:
            q = q.split(" - ", 1)[0].strip()

        low = q.lower()
        if low in self.uniques_by_lower:
            return self.uniques_by_lower[low].name, ""

        matches = [u for u in self.uniques if low in u.name.lower()]
        if len(matches) == 1:
            return matches[0].name, ""
        return q, ""

    def search_unique_market(
        self,
        item_name: str,
        league: str = "Conquerors of Wraeclast",
        online_option: str = DEFAULT_TRADE_STATUS_OPTION,
        corrupted_filter: str = "any",
        base_type_only: str = "",
        max_fetch: int = 10,
        fallback_base_type: str = "",
        allow_instant_cache: bool = True,
    ) -> TradeSearchResult:
        clean_name, _ = self.resolve_query_text(item_name) if item_name else ("", "")
        if not clean_name and not base_type_only:
            raise ValueError("Escribe el nombre en inglés del objeto que deseas buscar.")

        if clean_name and not base_type_only and self.uniques:
            low_clean = clean_name.lower()
            if low_clean not in self.uniques_by_lower and any(
                u.base_type.lower() == low_clean for u in self.uniques if u.base_type
            ):
                base_type_only = clean_name
                clean_name = ""

        # Caché instantánea poe.ninja para Únicos (evita rate-limit HTTP 429 en Trade2)
        if allow_instant_cache and clean_name and not base_type_only and corrupted_filter == "any":
            quote = self.economy_cache.lookup_instant_unique_price(clean_name, league, allow_fetch=False)
            if quote is None and not self.economy_cache.is_fresh(league):
                quote = self.economy_cache.lookup_instant_unique_price(clean_name, league, allow_fetch=True)
            if quote is not None:
                quoted_league = urllib.parse.quote(league.strip())
                t_url = f"{self.BASE_WEB}/{quoted_league}"
                lbl = quote.price_label
                vol_txt = f"{int(round(quote.volume))} listados" if quote.volume > 0 else "Estimado"
                note = f"⚡ poe.ninja ({quote.category}) • 7d: {quote.trend_label} • {vol_txt}"
                return TradeSearchResult(
                    item_query=quote.name,
                    league=league,
                    query_id="poe-ninja-unique",
                    total_found=max(1, int(round(quote.volume or 1))),
                    trade_url=t_url,
                    min_price_label=lbl,
                    median_price_label=lbl,
                    exchange_rate_note=note,
                    applied_filters_summary=f"Instantáneo poe.ninja (Único): {quote.name}",
                    listings=[],
                    sparkline_points=list(quote.sparkline_points or []),
                    estimated_exalted=round(float(quote.exalted_value or 0.0), 2),
                    stack_size=1,
                )

        query_obj: dict[str, Any] = {
            "status": {"option": online_option},
            "stats": [{"type": "and", "filters": []}],
            "filters": {
                "type_filters": {
                    "filters": {
                        "rarity": {"option": "unique"},
                    }
                }
            },
        }
        if clean_name:
            query_obj["name"] = clean_name
        elif base_type_only:
            query_obj["type"] = base_type_only

        if corrupted_filter in ("true", "false"):
            query_obj["filters"]["misc_filters"] = {
                "filters": {"corrupted": {"option": corrupted_filter}}
            }

        filters_summary = "Rareza: Único"
        if base_type_only:
            filters_summary += f" | Base: {base_type_only}"
            if self.uniques:
                base_low = base_type_only.lower()
                matches = [u.name for u in self.uniques if u.base_type.lower() == base_low][:3]
                if matches:
                    filters_summary += f" (posible: {', '.join(matches)})"

        payload = {"query": query_obj, "sort": {"price": "asc"}}
        return self._run_search_and_fetch(
            label=clean_name or f"Base Única: {base_type_only}",
            league=league,
            payload=payload,
            allow_term_fallback=bool(clean_name and not base_type_only),
            online_option=online_option,
            filters_summary=filters_summary,
            max_fetch=max_fetch,
            fallback_base_type=fallback_base_type or base_type_only,
        )

    def search_special_item_market(
        self,
        special: SpecialMarketItem,
        league: str = "Conquerors of Wraeclast",
        online_option: str = DEFAULT_TRADE_STATUS_OPTION,
        corrupted_filter: str = "any",
        max_fetch: int = 10,
        allow_instant_cache: bool = True,
    ) -> TradeSearchResult:
        """Busca en Trade2 ítems únicos y misceláneos (Djinn Barya, Ultimatum, Uncut Gems, Waystones, Currency)."""
        if special.kind == "unique":
            is_unid_base_only = bool(
                special.unidentified
                and (not special.name or special.name.strip().lower() == (special.base_type or "").strip().lower())
            )
            res_u = self.search_unique_market(
                item_name="" if is_unid_base_only else special.name,
                league=league,
                online_option=online_option,
                corrupted_filter=corrupted_filter,
                base_type_only=special.base_type if is_unid_base_only else "",
                fallback_base_type=special.base_type,
                max_fetch=max_fetch,
                allow_instant_cache=allow_instant_cache,
            )
            if not allow_instant_cache and not res_u.sparkline_points and not is_unid_base_only and special.name:
                cached_u = self.economy_cache.lookup_instant_unique_price(special.name, league, allow_fetch=False)
                if cached_u is not None and cached_u.sparkline_points:
                    res_u.sparkline_points = list(cached_u.sparkline_points)
            return res_u

        if special.kind == "area_level_key":
            attempts: list[int] = []
            if special.area_level > 0:
                attempts.append(special.area_level)
                if special.area_level > 1:
                    attempts.append(special.area_level - 1)
            attempts.append(0)
            last: Optional[TradeSearchResult] = None
            last_err: Optional[Exception] = None
            for alvl in attempts:
                filters: dict[str, Any] = {}
                if alvl > 0:
                    filters["misc_filters"] = {"filters": {"area_level": {"min": alvl}}}
                if corrupted_filter in ("true", "false"):
                    filters.setdefault("misc_filters", {"filters": {}})["filters"]["corrupted"] = {
                        "option": corrupted_filter
                    }
                query_obj: dict[str, Any] = {
                    "status": {"option": online_option},
                    "type": special.base_type,
                    "stats": [{"type": "and", "filters": []}],
                }
                if filters:
                    query_obj["filters"] = filters
                summary = f"Misc: {special.base_type}"
                if alvl > 0:
                    summary += f" | Nivel de Área ≥ {alvl}"
                if special.num_trials > 0:
                    summary += f" | Pruebas: {special.num_trials}"
                try:
                    last = self._run_search_and_fetch(
                        label=special.display_label,
                        league=league,
                        payload={"query": query_obj, "sort": {"price": "asc"}},
                        allow_term_fallback=False,
                        online_option=online_option,
                        filters_summary=summary,
                        max_fetch=max_fetch,
                    )
                    if last.total_found > 0:
                        return last
                except RuntimeError as exc:
                    if "429" in str(exc):
                        raise
                    last_err = exc
                    continue
            if last is not None:
                return last
            if last_err is not None:
                raise last_err
            raise RuntimeError(f"Sin resultados para {special.display_label}")

        if special.kind == "uncut_gem":
            clean_base = re.sub(r"\s*\(Level\s+\d+\)\s*$", "", special.base_type, flags=re.IGNORECASE).strip()
            variants: list[tuple[str, dict[str, Any], str]] = []
            if special.gem_level > 0:
                variants.append((
                    clean_base,
                    {"misc_filters": {"filters": {"gem_level": {"min": special.gem_level}}}},
                    f"Gema: {clean_base} | Nivel ≥ {special.gem_level}",
                ))
                variants.append((
                    clean_base,
                    {"type_filters": {"filters": {"ilvl": {"min": special.gem_level}}}},
                    f"Gema: {clean_base} | iLvl ≥ {special.gem_level}",
                ))
                variants.append((f"{clean_base} (Level {special.gem_level})", {}, f"Gema: {clean_base} (Nivel {special.gem_level})"))
            variants.append((clean_base, {}, f"Gema: {clean_base}"))
            last = None
            last_err_g: Optional[Exception] = None
            for t_name, flt, summ in variants:
                q_obj: dict[str, Any] = {
                    "status": {"option": online_option},
                    "type": t_name,
                    "stats": [{"type": "and", "filters": []}],
                }
                if flt:
                    q_obj["filters"] = flt
                try:
                    last = self._run_search_and_fetch(
                        label=special.display_label,
                        league=league,
                        payload={"query": q_obj, "sort": {"price": "asc"}},
                        allow_term_fallback=False,
                        online_option=online_option,
                        filters_summary=summ,
                        max_fetch=max_fetch,
                    )
                    if last.total_found > 0:
                        return last
                except RuntimeError as exc:
                    if "429" in str(exc):
                        raise
                    last_err_g = exc
                    continue
            if last is not None:
                return last
            if last_err_g is not None:
                raise last_err_g
            raise RuntimeError(f"Sin resultados para {special.display_label}")

        if special.kind == "skill_gem":
            filters = {}
            misc_f: dict[str, Any] = {}
            type_f: dict[str, Any] = {}
            if special.gem_level >= 18:
                misc_f["gem_level"] = {"min": special.gem_level}
            if corrupted_filter in ("true", "false"):
                misc_f["corrupted"] = {"option": corrupted_filter}
            if special.quality >= 15:
                type_f["quality"] = {"min": special.quality}
            if misc_f:
                filters["misc_filters"] = {"filters": misc_f}
            if type_f:
                filters["type_filters"] = {"filters": type_f}
            q_obj = {
                "status": {"option": online_option},
                "type": special.base_type,
                "stats": [{"type": "and", "filters": []}],
            }
            if filters:
                q_obj["filters"] = filters
            summ = f"Gema: {special.base_type}"
            if special.gem_level >= 18:
                summ += f" | Nivel ≥ {special.gem_level}"
            if special.quality >= 15:
                summ += f" | Calidad ≥ {special.quality}%"
            return self._run_search_and_fetch(
                label=special.display_label,
                league=league,
                payload={"query": q_obj, "sort": {"price": "asc"}},
                allow_term_fallback=True,
                fallback_term=special.base_type,
                online_option=online_option,
                filters_summary=summ,
                max_fetch=max_fetch,
            )

        if special.kind == "waystone":
            tier = max(1, int(special.waystone_tier or 1))
            q_obj = {
                "status": {"option": online_option},
                "filters": {
                    "type_filters": {"filters": {"category": {"option": "map.waystone"}}},
                    "map_filters": {"filters": {"map_tier": {"min": tier}}},
                },
                "stats": [{"type": "and", "filters": []}],
            }
            return self._run_search_and_fetch(
                label=f"Waystone (Tier {tier}+)",
                league=league,
                payload={"query": q_obj, "sort": {"price": "asc"}},
                allow_term_fallback=False,
                online_option=online_option,
                filters_summary=f"Waystone | Tier ≥ {tier}",
                max_fetch=max_fetch,
            )

        # currency_or_misc: Currency, Omens, Essences, Runes, Soul Cores, Tablets, Relics, Pinnacle Keys
        # Primero probar caché instantánea poe.ninja solo cuando allow_instant_cache=True
        if allow_instant_cache and corrupted_filter == "any" and special.base_type:
            quote = self.economy_cache.lookup_instant_price(special.base_type, league, allow_fetch=False)
            if quote is None:
                # Si la caché local aún no existe para esta liga, intentar refrescarla una sola vez
                if not self.economy_cache.is_fresh(league):
                    quote = self.economy_cache.lookup_instant_price(special.base_type, league, allow_fetch=True)
            if quote is not None:
                quoted_league = urllib.parse.quote(league.strip())
                t_url = f"{self.BASE_WEB}/{quoted_league}"
                lbl = quote.price_label
                vol_txt = f"Vol: {quote.volume:.0f} Div" if quote.volume > 0 else "Exchange"
                note = f"⚡ poe.ninja ({quote.category}) • 7d: {quote.trend_label} • {vol_txt}"
                return TradeSearchResult(
                    item_query=special.display_label,
                    league=league,
                    query_id="poe-ninja-instant",
                    total_found=max(1, int(round(quote.volume or 1))),
                    trade_url=t_url,
                    min_price_label=lbl,
                    median_price_label=lbl,
                    exchange_rate_note=note,
                    applied_filters_summary=f"Instantáneo poe.ninja: {quote.name}",
                    listings=[],
                    sparkline_points=list(quote.sparkline_points or []),
                    estimated_exalted=round(float(quote.exalted_value or 0.0), 2),
                    stack_size=max(1, int(getattr(special, "stack_size", 1) or 1)),
                )

        q_obj = {
            "status": {"option": online_option},
            "type": special.base_type,
            "stats": [{"type": "and", "filters": []}],
        }
        if corrupted_filter in ("true", "false"):
            q_obj["filters"] = {"misc_filters": {"filters": {"corrupted": {"option": corrupted_filter}}}}
        res_m = self._run_search_and_fetch(
            label=special.display_label,
            league=league,
            payload={"query": q_obj, "sort": {"price": "asc"}},
            allow_term_fallback=True,
            online_option=online_option,
            filters_summary=f"Misc/Currency: {special.base_type}",
            max_fetch=max_fetch,
        )
        if not allow_instant_cache and not res_m.sparkline_points and special.base_type:
            cached_m = self.economy_cache.lookup_instant_price(special.base_type, league, allow_fetch=False)
            if cached_m is not None and cached_m.sparkline_points:
                res_m.sparkline_points = list(cached_m.sparkline_points)
        return res_m

    # --------------------------------------------------------------------------
    # BÚSQUEDA POR ATRIBUTOS (como el mercado de PoE: sin nombre/base del objeto)
    # --------------------------------------------------------------------------
    def parse_attribute_query(self, query_text: str) -> tuple[list[tuple[str, int]], list[str]]:
        """Convierte 'spirit>=20 spell_gems>=2 all_attr>=10' en [(alias, min), ...]."""
        parsed: list[tuple[str, int]] = []
        unknown: list[str] = []
        tokens = re.split(r"[,;\s]+", (query_text or "").strip())
        for tok in tokens:
            tok = tok.strip()
            if not tok:
                continue
            m = re.match(r"^([a-zA-Záéíóúñ_]+)\s*(?:>=|:|=)?\s*(\d+)$", tok)
            if not m:
                unknown.append(tok)
                continue
            alias_raw = m.group(1).lower()
            val = int(m.group(2))
            alias, ratio = ATTRIBUTE_QUERY_ALIASES.get(alias_raw, ("", 1.0))
            if not alias or val <= 0:
                unknown.append(tok)
                continue
            min_v = max(1, int(val * ratio))
            if alias not in [a for a, _ in parsed]:
                parsed.append((alias, min_v))
        parsed.sort(key=lambda x: MARKET_ATTRIBUTE_PRIORITY.index(x[0]) if x[0] in MARKET_ATTRIBUTE_PRIORITY else 99)
        return parsed, unknown

    def search_by_attributes(
        self,
        query_text: str,
        league: str = "Conquerors of Wraeclast",
        online_option: str = DEFAULT_TRADE_STATUS_OPTION,
        rarity_option: str = "any",
        max_fetch: int = 12,
        slot_family: str = "",
        max_price_amount: Optional[float] = None,
        max_price_currency: str = "exalted",
    ) -> TradeSearchResult:
        """Busca en Trade2 por atributos (stats), opcionalmente limitado a una familia de ranura y presupuesto."""
        if not self.stat_ids:
            self.load_or_fetch_catalog(force_refresh=False)
        if not self.stat_ids:
            self.load_or_fetch_catalog(force_refresh=True)

        parsed, unknown = self.parse_attribute_query(query_text)
        if not parsed:
            hint = ", ".join(ATTRIBUTE_LABELS.keys())
            raise ValueError(
                "Escribe al menos un atributo válido (ej.: spirit>=20 spell_gems>=2 all_attr>=10). "
                f"Atajos: {hint}"
            )

        filters: list[dict[str, Any]] = []
        labels: list[str] = []
        for alias, min_v in parsed:
            sid = self.stat_ids.get(alias)
            if not sid:
                continue
            filters.append({"id": sid, "value": {"min": min_v}})
            labels.append(f"{ATTRIBUTE_LABELS.get(alias, alias)} ≥ {min_v}")
        if not filters:
            raise RuntimeError("El catálogo de Trade2 no trae IDs para esos atributos. Prueba a actualizar el catálogo.")

        query_obj: dict[str, Any] = {
            "status": {"option": online_option},
            "stats": [{"type": "and", "filters": filters}],
        }
        q_filters: dict[str, Any] = {}
        type_filters: dict[str, Any] = {}
        if rarity_option in ("unique", "nonunique"):
            type_filters["rarity"] = {"option": rarity_option}
        cat = SLOT_FAMILY_TO_TRADE_CATEGORY.get(slot_family, "")
        if cat:
            type_filters["category"] = {"option": cat}
        if type_filters:
            q_filters["type_filters"] = {"filters": type_filters}
        if max_price_amount is not None and float(max_price_amount) > 0:
            cur_opt = (max_price_currency or "exalted").strip().lower()
            q_filters["trade_filters"] = {
                "filters": {"price": {"option": cur_opt, "max": float(max_price_amount)}}
            }
        if q_filters:
            query_obj["filters"] = q_filters

        payload = {"query": query_obj, "sort": {"price": "asc"}}
        summary = "Atributos buscados: " + " | ".join(labels)
        if cat:
            summary += f"  •  Ranura: {slot_family} ({cat})"
        if max_price_amount is not None and float(max_price_amount) > 0:
            summary += f"  •  Presupuesto ≤ {float(max_price_amount):g} {(max_price_currency or 'exalted').strip().lower()}"
        if unknown:
            summary += "  ⚠️ No reconocidos: " + ", ".join(unknown[:5])
        return self._run_search_and_fetch(
            label=query_text.strip(),
            league=league,
            payload=payload,
            allow_term_fallback=False,
            online_option=online_option,
            filters_summary=summary,
            max_fetch=max_fetch,
        )

    # --------------------------------------------------------------------------
    # TASADOR AUTOMÁTICO DE ÍTEMS RAROS (AMARILLOS) EN EL MARKET
    # --------------------------------------------------------------------------
    def search_rare_item_market(
        self,
        item: DetailedItem,
        league: str = "Conquerors of Wraeclast",
        online_option: str = DEFAULT_TRADE_STATUS_OPTION,
        preferred_attributes: Optional[list[str]] = None,
        slot_family: str = "",
        selected_stat_keys: Optional[list[str]] = None,
        min_roll_ratio: Optional[float] = None,
        min_ilvl: int = 0,
        corrupted_filter: str = "any",
    ) -> TradeSearchResult:
        if not self.stat_ids:
            self.load_or_fetch_catalog(force_refresh=False)
        if not self.stat_ids:
            # Forzar recarga si la caché vieja aún no tenía stat_ids
            self.load_or_fetch_catalog(force_refresh=True)

        st = item.stats_extracted
        # (priority, filter_dict, human_label, alias_key)
        stat_candidates: list[tuple[int, dict[str, Any], str]] = []
        selected_set = (
            {str(k).strip().lower() for k in selected_stat_keys if str(k).strip()}
            if selected_stat_keys is not None
            else None
        )
        eff_ratio_override = (
            max(0.5, min(1.0, float(min_roll_ratio)))
            if min_roll_ratio is not None
            else None
        )

        # Filtros por ATRIBUTOS, no por nombre/base: el mismo atributo puede aparecer en muchas clases.
        def add_stat(priority: int, key_alias: str, raw_val: float, ratio: float, label_tpl: str) -> None:
            if selected_set is not None and key_alias.lower() not in selected_set:
                return
            sid = self.stat_ids.get(key_alias)
            if not sid or raw_val <= 0:
                return
            eff_r = eff_ratio_override if eff_ratio_override is not None else ratio
            min_v = max(1, int(raw_val * eff_r))
            stat_candidates.append((priority, {"id": sid, "value": {"min": min_v}}, label_tpl.format(min_v)))

        # +N a habilidades y Espíritu son los atributos que más encarecen el mercado.
        if st.get("spell_gem_levels", 0) >= 1:
            add_stat(140, "spell_gems", st["spell_gem_levels"], 1.0, "+{} Spell Skills")
        if st.get("melee_gem_levels", 0) >= 1:
            add_stat(138, "melee_gems", st.get("melee_gem_levels", 0), 1.0, "+{} Melee Skills")
        if st.get("proj_gem_levels", 0) >= 1:
            add_stat(136, "proj_gems", st["proj_gem_levels"], 1.0, "+{} Projectile Skills")
        if st.get("minion_gem_levels", 0) >= 1:
            add_stat(134, "minion_gems", st["minion_gem_levels"], 1.0, "+{} Minion Skills")
        if st.get("spirit", 0) >= 12:
            add_stat(130, "spirit", st["spirit"], 0.90, "{}+ Spirit")

        # Atributos buscados por builds y escalado (muy relevantes en collares).
        if st.get("all_attr", 0) >= 8:
            add_stat(120, "all_attr", st["all_attr"], 0.85, "+{} All Attributes")
        for alias, key in (("intelligence", "intelligence"), ("strength", "strength"), ("dexterity", "dexterity")):
            if st.get(key, 0) >= 20:
                add_stat(112, alias, st[key], 0.85, f"+{{}} {alias.title()}")
        if st.get("mana", 0) >= 40:
            add_stat(105, "mana", st["mana"], 0.85, "{}+ Mana")
        if st.get("cast_speed", 0) >= 8:
            add_stat(100, "cast_speed", st["cast_speed"], 0.85, "{}% Cast Speed")
        if st.get("crit_bonus", 0) >= 12:
            add_stat(96, "crit_bonus", st["crit_bonus"], 0.82, "+{}% Crit Bonus")
        if item.is_boots and st.get("move_speed", 0) >= 10:
            add_stat(94, "move_speed", st["move_speed"], 0.88, "{}% Move Speed")
        if st.get("attack_speed", 0) >= 8 and not item.is_weapon:
            add_stat(88, "attack_speed", st["attack_speed"], 0.82, "{}% Attack Speed")

        # Stats genéricos: solo relleno, nunca desplazan a los atributos de build.
        if st.get("life", 0) >= 45:
            add_stat(60, "total_life", st["life"], 0.85, "{}+ Life")
        if st.get("es_flat", 0) >= 40 and not item.is_weapon:
            add_stat(58, "total_es", st["es_flat"], 0.85, "{}+ Energy Shield")
        if st.get("total_ele_res", 0) >= 35:
            add_stat(55, "total_ele_res", st["total_ele_res"], 0.85, "{}% Total Ele Res")
        if st.get("chaos_res", 0) >= 20:
            add_stat(50, "chaos_res", st["chaos_res"], 0.82, "{}% Chaos Res")
        if st.get("flat_phys", 0) >= 6 and not item.is_weapon:
            add_stat(84, "flat_phys_attacks", st["flat_phys"], 0.80, "{}+ Flat Phys")
        if st.get("phys_pct", 0) >= 40 and item.is_weapon:
            add_stat(78, "phys_pct", st["phys_pct"], 0.82, "{}% Phys Damage")

        if preferred_attributes:
            # La build manda: sus atributos buscados se evalúan antes que los genéricos.
            pref_ids = [self.stat_ids.get(a, "") for a in preferred_attributes if self.stat_ids.get(a)]
            stat_candidates.sort(
                key=lambda x: (
                    pref_ids.index(str(x[1].get("id"))) if str(x[1].get("id")) in pref_ids else 100,
                    -x[0],
                )
            )
        else:
            stat_candidates.sort(key=lambda x: x[0], reverse=True)

        # Filtros de equipo (pDPS / eDPS / DPS / Armour / Evasion / ES) — clave para armas físicas sin stats genéricos
        equip_filters: dict[str, Any] = {}
        equip_labels: list[str] = []
        if item.is_weapon:
            if item.phys_dps >= 55 and item.phys_dps >= item.ele_dps * 1.25:
                mp = int(item.phys_dps * 0.85)
                equip_filters["pdps"] = {"min": mp}
                equip_labels.append(f"pDPS ≥ {mp}")
            elif item.ele_dps >= 55 and item.ele_dps > item.phys_dps * 1.25:
                me = int(item.ele_dps * 0.85)
                equip_filters["edps"] = {"min": me}
                equip_labels.append(f"eDPS ≥ {me}")
            elif item.total_dps >= 55:
                md = int(item.total_dps * 0.85)
                equip_filters["dps"] = {"min": md}
                equip_labels.append(f"DPS ≥ {md}")
        elif not stat_candidates:
            if item.armour >= 180:
                ma = int(item.armour * 0.80)
                equip_filters["ar"] = {"min": ma}
                equip_labels.append(f"Armour ≥ {ma}")
            if item.evasion >= 180:
                mv = int(item.evasion * 0.80)
                equip_filters["ev"] = {"min": mv}
                equip_labels.append(f"Evasion ≥ {mv}")
            if item.energy_shield >= 100:
                ms = int(item.energy_shield * 0.80)
                equip_filters["es"] = {"min": ms}
                equip_labels.append(f"ES ≥ {ms}")

        is_jewel = (
            item.trade_category == "jewel"
            or item.item_class.strip().lower() in ("jewels", "jewel", "joyas")
        )
        if slot_family in ("weapon", "offhand") and item.trade_category:
            cat = item.trade_category
        else:
            cat = SLOT_FAMILY_TO_TRADE_CATEGORY.get(slot_family, "") or item.trade_category
        type_filters: dict[str, Any] = {"rarity": {"option": "nonunique"}}
        if cat:
            type_filters["category"] = {"option": cat}
        if int(min_ilvl or 0) > 0:
            type_filters["ilvl"] = {"min": int(min_ilvl)}

        # Bases blancas Normal (ej. Breach Ring iLvl 82, bases de crafteo) sin mods explícitos: buscar por base + rareza normal
        if (
            (item.rarity or "").strip().lower() == "normal"
            and not getattr(item, "explicit_mod_lines", None)
            and (item.base_type or "").strip()
            and not is_jewel
        ):
            n_type_flt: dict[str, Any] = {"rarity": {"option": "normal"}}
            if cat:
                n_type_flt["category"] = {"option": cat}
            eff_ilvl = int(min_ilvl or 0) or (int(item.ilvl) if int(item.ilvl or 0) >= 78 else 0)
            if eff_ilvl > 0:
                n_type_flt["ilvl"] = {"min": eff_ilvl}
            n_flt: dict[str, Any] = {"type_filters": {"filters": n_type_flt}}
            if corrupted_filter in ("true", "false"):
                n_flt["misc_filters"] = {"filters": {"corrupted": {"option": corrupted_filter}}}
            n_query: dict[str, Any] = {
                "type": item.base_type.strip(),
                "status": {"option": online_option},
                "stats": [{"type": "and", "filters": []}],
                "filters": n_flt,
            }
            n_summary = f"Base blanca: {item.base_type.strip()}"
            if eff_ilvl > 0:
                n_summary += f" | iLvl ≥ {eff_ilvl}"
            if cat:
                n_summary += f"  •  Ranura: {slot_family} ({cat})"
            return self._run_search_and_fetch(
                label=f"[Base] {item.base_type.strip()}",
                league=league,
                payload={"query": n_query, "sort": {"price": "asc"}},
                allow_term_fallback=False,
                online_option=online_option,
                filters_summary=n_summary,
                max_fetch=10,
            )

        # Joyas (Rubí, Esmeralda, Zafiro, Time-Lost) y fallback universal de mods explícitos contra /data/stats
        if is_jewel or (not stat_candidates and not equip_filters and item.mod_lines):
            if not self.explicit_stat_map:
                try:
                    self.load_or_fetch_catalog(force_refresh=False)
                except Exception:
                    pass
            if not self.explicit_stat_map:
                try:
                    self.load_or_fetch_catalog(force_refresh=True)
                except Exception:
                    pass
            if is_jewel:
                # Para Joyas usar siempre el mapa exacto de mods explícitos (cubre ~3.766 mods de PoE 2)
                stat_candidates = []
            seen_sids = {str(c[1].get("id")) for c in stat_candidates}
            src_mod_lines = getattr(item, "explicit_mod_lines", None) or item.mod_lines or []
            eff_jewel_ratio = max(0.30, min(1.0, float(min_roll_ratio))) if min_roll_ratio else 0.80
            for ln in src_mod_lines:
                matched = match_explicit_mod_line(ln, self.explicit_stat_map)
                if not matched:
                    continue
                sid, avg_val, short_lbl = matched
                if sid in seen_sids:
                    continue
                seen_sids.add(sid)
                low_ln = ln.lower()
                prio = 110 if any(kw in low_ln for kw in _JEWEL_PRIORITY_KEYWORDS) else 90
                if avg_val > 0:
                    min_v = max(1, int(avg_val * eff_jewel_ratio))
                    flt_entry: dict[str, Any] = {"id": sid, "value": {"min": min_v}}
                else:
                    flt_entry = {"id": sid}
                stat_candidates.append((prio, flt_entry, short_lbl))
            if is_jewel:
                stat_candidates.sort(key=lambda x: x[0], reverse=True)

        # Time-Lost Jewels: filtrar también por el tipo exacto (ej. "Time-Lost Ruby")
        jewel_type_filter = (
            item.base_type.strip()
            if (is_jewel and "time-lost" in (item.base_type or "").lower())
            else ""
        )

        # Si es una Joya sin mods emparejados (ej. joya normal blanca o sin identificar), buscar por base + categoría
        if is_jewel and not stat_candidates:
            j_flt: dict[str, Any] = {"type_filters": {"filters": type_filters}}
            if corrupted_filter in ("true", "false"):
                j_flt["misc_filters"] = {"filters": {"corrupted": {"option": corrupted_filter}}}
            j_query: dict[str, Any] = {
                "status": {"option": online_option},
                "stats": [{"type": "and", "filters": []}],
                "filters": j_flt,
            }
            if item.base_type:
                j_query["type"] = item.base_type
            j_summary = f"Joya: {item.base_type or 'Cualquiera'}  •  Ranura: jewel"
            return self._run_search_and_fetch(
                label=f"[Joya] {item.base_type or item.name or 'Jewel'}",
                league=league,
                payload={"query": j_query, "sort": {"price": "asc"}},
                allow_term_fallback=False,
                online_option=online_option,
                filters_summary=j_summary,
                max_fetch=10,
            )

        # Si es un arma física o armadura sin mods en STAT_TEMPLATES_TO_INDEX, buscar por equipment_filters (SIN crash)
        if not stat_candidates:
            if equip_filters:
                eq_flt: dict[str, Any] = {
                    "type_filters": {"filters": type_filters},
                    "equipment_filters": {"filters": equip_filters},
                }
                if corrupted_filter in ("true", "false"):
                    eq_flt["misc_filters"] = {"filters": {"corrupted": {"option": corrupted_filter}}}
                query_obj = {
                    "status": {"option": online_option},
                    "stats": [{"type": "and", "filters": []}],
                    "filters": eq_flt,
                }
                summary_txt = "Equipo buscado: " + " | ".join(equip_labels)
                if cat:
                    summary_txt += f"  •  Ranura: {slot_family} ({cat})"
                return self._run_search_and_fetch(
                    label=f"[Atributos] {item.name or item.base_type}",
                    league=league,
                    payload={"query": query_obj, "sort": {"price": "asc"}},
                    allow_term_fallback=False,
                    online_option=online_option,
                    filters_summary=summary_txt,
                    max_fetch=10,
                )
            raise ValueError(
                "Este raro no tiene mods ni DPS/defensas suficientes para tasar automáticamente en Trade2. "
                "Usa la barra de búsqueda manual con atributos (ej.: spirit>=20 life>=60 res>=40)."
            )

        # Estrategia PoE: mantener siempre los atributos de build; relajar primero los genéricos.
        attr_keys = ["spell_gems", "melee_gems", "proj_gems", "minion_gems", "spirit", "all_attr",
                     "intelligence", "strength", "dexterity", "mana", "cast_speed", "crit_bonus",
                     "move_speed", "attack_speed", "flat_phys_attacks", "phys_pct"]
        core_ids = {self.stat_ids.get(a, "") for a in attr_keys if self.stat_ids.get(a)}
        core = [c for c in stat_candidates if str(c[1].get("id")) in core_ids]
        filler = [c for c in stat_candidates if c not in core]

        attempts: list[list[tuple[int, dict[str, Any], str]]] = []
        seen: set[str] = set()
        if is_jewel or not core:
            # Joyas y raros por mods explícitos: primero todos los mods (hasta 4), luego relajar a 3, 2 y 1
            for n_mods in (4, 3, 2, 1):
                chosen = stat_candidates[: min(n_mods, len(stat_candidates))]
                if not chosen:
                    continue
                sig = "|".join(str(c[1].get("id")) for c in chosen)
                if sig and sig not in seen:
                    seen.add(sig)
                    attempts.append(chosen)
        else:
            for n_core in range(len(core), 0, -1):
                for n_fill in (3, 1, 0):
                    chosen = core[:n_core] + filler[:n_fill]
                    sig = "|".join(str(c[1].get("id")) for c in chosen)
                    if sig and sig not in seen:
                        seen.add(sig)
                        attempts.append(chosen)
        # Nunca caer a 0 atributos: si todo falla, al menos el mejor atributo disponible.
        if not attempts:
            attempts = [stat_candidates[:1]]

        # Para armas, probar primero con pDPS/eDPS/DPS y luego relajar el filtro de DPS; tope de 5 consultas para evitar HTTP 429
        eq_passes = [equip_filters, {}] if (item.is_weapon and equip_filters) else [{}]
        last: Optional[TradeSearchResult] = None
        query_count = 0
        max_queries = 5
        for cur_eq in eq_passes:
            for chosen in attempts:
                if query_count >= max_queries:
                    break
                query_count += 1
                flt_dict: dict[str, Any] = {"type_filters": {"filters": type_filters}}
                if cur_eq:
                    flt_dict["equipment_filters"] = {"filters": cur_eq}
                if corrupted_filter in ("true", "false"):
                    flt_dict["misc_filters"] = {"filters": {"corrupted": {"option": corrupted_filter}}}
                query_obj = {
                    "status": {"option": online_option},
                    "stats": [{"type": "and", "filters": [c[1] for c in chosen]}],
                    "filters": flt_dict,
                }
                if jewel_type_filter:
                    query_obj["type"] = jewel_type_filter
                payload = {"query": query_obj, "sort": {"price": "asc"}}
                parts_lbl = [c[2] for c in chosen] + (equip_labels if cur_eq else [])
                summary_txt = "Atributos buscados: " + " | ".join(parts_lbl)
                if int(min_ilvl or 0) > 0:
                    summary_txt += f" | iLvl ≥ {int(min_ilvl)}"
                if corrupted_filter in ("true", "false"):
                    summary_txt += " | Corrupto" if corrupted_filter == "true" else " | No corrupto"
                if cat:
                    slot_lbl = slot_family or cat
                    summary_txt += f"  •  Ranura: {slot_lbl} ({cat})"
                lbl_prefix = "[Joya]" if is_jewel else "[Atributos]"
                last = self._run_search_and_fetch(
                    label=f"{lbl_prefix} {item.name or item.base_type}",
                    league=league,
                    payload=payload,
                    allow_term_fallback=False,
                    online_option=online_option,
                    filters_summary=summary_txt,
                    max_fetch=10,
                )
                if last.total_found > 0:
                    return last
        assert last is not None
        return last

    # --------------------------------------------------------------------------
    # EJECUCIÓN COMÚN + NORMALIZACIÓN DE DIVISAS + DETECTOR DE PRICE-FIXERS
    # --------------------------------------------------------------------------
    def _run_search_and_fetch(
        self,
        label: str,
        league: str,
        payload: dict[str, Any],
        allow_term_fallback: bool,
        online_option: str,
        filters_summary: str,
        max_fetch: int,
        fallback_term: Optional[str] = None,
        fallback_base_type: str = "",
    ) -> TradeSearchResult:
        rates = self.get_exchange_rates(league)
        rate_note = self.format_exchange_note(rates)

        quoted_league = urllib.parse.quote(league.strip())
        search_url = f"{self.BASE_API}/search/poe2/{quoted_league}"
        try:
            sdata = self._request_json(search_url, payload=payload)
        except RuntimeError as exc:
            msg = str(exc)
            if "HTTP 400" in msg and ("Unknown item name" in msg or "Unknown item type" in msg):
                orig_query = payload.get("query") if isinstance(payload.get("query"), dict) else {}
                sdata = None
                if orig_query.get("name"):
                    type_query = {k: v for k, v in orig_query.items() if k != "name"}
                    type_query["type"] = fallback_base_type or orig_query["name"]
                    type_payload = dict(payload)
                    type_payload["query"] = type_query
                    try:
                        sdata = self._request_json(search_url, payload=type_payload)
                    except RuntimeError as exc2:
                        if "HTTP 400" not in str(exc2):
                            raise
                if sdata is None and allow_term_fallback:
                    term_payload = {
                        "query": {
                            "status": {"option": online_option},
                            "term": (fallback_term or label),
                            "stats": [{"type": "and", "filters": []}],
                        },
                        "sort": {"price": "asc"},
                    }
                    try:
                        sdata = self._request_json(search_url, payload=term_payload)
                    except RuntimeError:
                        raise exc
                if sdata is None:
                    raise
            else:
                raise

        query_id = str(sdata.get("id", ""))
        result_ids: list[str] = list(sdata.get("result") or [])
        total = int(sdata.get("total", len(result_ids)))
        web_url = f"{self.BASE_WEB}/{quoted_league}/{query_id}" if query_id else f"{self.BASE_WEB}/{quoted_league}"

        if not result_ids and allow_term_fallback:
            fallback_payload = {
                "query": {
                    "status": {"option": online_option},
                    "term": (fallback_term or label),
                    "stats": [{"type": "and", "filters": []}],
                },
                "sort": {"price": "asc"},
            }
            sdata2 = self._request_json(search_url, payload=fallback_payload)
            result_ids = list(sdata2.get("result") or [])
            if result_ids:
                query_id = str(sdata2.get("id", query_id))
                total = int(sdata2.get("total", len(result_ids)))
                web_url = f"{self.BASE_WEB}/{quoted_league}/{query_id}"

        if not result_ids:
            return TradeSearchResult(
                item_query=label,
                league=league,
                query_id=query_id,
                total_found=0,
                trade_url=web_url,
                min_price_label="Sin resultados",
                median_price_label="Sin resultados",
                exchange_rate_note=rate_note,
                applied_filters_summary=filters_summary,
                listings=[],
            )

        batch = result_ids[: max(1, min(10, max_fetch))]
        fetch_url = f"{self.BASE_API}/fetch/{','.join(batch)}?query={urllib.parse.quote(query_id)}"
        fdata = self._request_json(fetch_url)

        listings: list[TradeListing] = []
        for entry in fdata.get("result") or []:
            if not isinstance(entry, dict):
                continue
            item_info = entry.get("item") or {}
            listing_info = entry.get("listing") or {}
            price_info = listing_info.get("price") or {}
            account_info = listing_info.get("account") or {}

            amount = float(price_info.get("amount", 0) or 0)
            currency = str(price_info.get("currency", "?"))
            ptype = str(price_info.get("type", ""))
            mult = rates.get(currency.lower(), 0.2)
            equiv_ex = round(amount * mult, 2) if amount > 0 else 0.0

            listings.append(
                TradeListing(
                    name=str(item_info.get("name", "")).strip() or label,
                    type_line=str(item_info.get("typeLine", "")).strip(),
                    price_amount=amount,
                    price_currency=currency,
                    price_type=ptype,
                    ilvl=int(item_info.get("ilvl", 0) or 0),
                    corrupted=bool(item_info.get("corrupted", False)),
                    unidentified=not bool(item_info.get("identified", True)),
                    seller_account=str(account_info.get("name", "?")),
                    indexed_ago=format_relative_time(str(listing_info.get("indexed", ""))),
                    icon_url=str(item_info.get("icon", "")).strip(),
                    equiv_exalted=equiv_ex,
                    implicit_mods=[_clean_trade_mod_entry(m) for m in (item_info.get("implicitMods") or []) if _clean_trade_mod_entry(m)],
                    explicit_mods=[_clean_trade_mod_entry(m) for m in (item_info.get("explicitMods") or []) if _clean_trade_mod_entry(m)],
                )
            )

        min_label, med_label, fixer_warn = _analyze_prices_with_fixer_detection(listings, rates)
        clean_ex = [l.equiv_exalted for l in listings if l.price_amount > 0 and not l.is_price_fix_suspect]
        est_ex = round(statistics.median(clean_ex), 2) if clean_ex else 0.0
        return TradeSearchResult(
            item_query=label,
            league=league,
            query_id=query_id,
            total_found=total,
            trade_url=web_url,
            min_price_label=min_label,
            median_price_label=med_label,
            price_fixer_warning=fixer_warn,
            exchange_rate_note=rate_note,
            applied_filters_summary=filters_summary,
            listings=listings,
            estimated_exalted=est_ex,
        )


def _analyze_prices_with_fixer_detection(
    listings: list[TradeListing], rates: dict[str, float]
) -> tuple[str, str, str]:
    priced = [l for l in listings if l.price_amount > 0]
    if not priced:
        return "Sin precio fijo", "Sin precio fijo", ""

    min_label = priced[0].price_label

    # Si hay al menos 5 listados, evaluar mediana de los listados #3..#10 en Exalted equivalentes
    suspect_count = 0
    if len(priced) >= 5:
        tail_equivs = [l.equiv_exalted for l in priced[2:] if l.equiv_exalted > 0]
        if tail_equivs:
            stable_med_ex = statistics.median(tail_equivs)
            if stable_med_ex >= 2.0:
                for l in priced[:3]:
                    if 0 < l.equiv_exalted < (stable_med_ex * 0.46):
                        l.is_price_fix_suspect = True
                        suspect_count += 1

    clean_pool = [l for l in priced if not l.is_price_fix_suspect] or priced
    med_ex = statistics.median(l.equiv_exalted for l in clean_pool)
    div_rate = rates.get("divine", 120.0)

    # Priorizar siempre la moneda REAL en la que está publicado el ítem (ej. "3 Chaos", "10 Exalted", "2 Divine")
    # en vez de traducirlo todo a Exalted con decimales.
    dom_curr, dom_cnt = Counter(l.price_currency.lower() for l in clean_pool).most_common(1)[0]
    if dom_cnt >= len(clean_pool) / 2.0:
        dom_vals = [l.price_amount for l in clean_pool if l.price_currency.lower() == dom_curr]
        mv = statistics.median(dom_vals)
        if float(mv).is_integer():
            mv_fmt: int | float = int(mv)
        elif dom_curr == "divine":
            mv_fmt = round(mv, 1)
        elif mv >= 1.0:
            mv_fmt = int(round(mv))
        else:
            mv_fmt = round(mv, 1)
        med_label = f"~{mv_fmt} {CURRENCY_NAMES.get(dom_curr, dom_curr)}"
    elif med_ex >= div_rate * 0.9 and div_rate > 0:
        div_val = round(med_ex / div_rate, 1)
        div_fmt: int | float = int(div_val) if float(div_val).is_integer() else div_val
        med_label = f"~{div_fmt} Divine"
    elif med_ex >= 1.0:
        med_label = f"~{int(round(med_ex))} Exalted"
    else:
        dom_vals = [l.price_amount for l in clean_pool if l.price_currency.lower() == dom_curr]
        mv = statistics.median(dom_vals)
        mv_fmt = int(mv) if float(mv).is_integer() else round(mv, 1)
        med_label = f"~{mv_fmt} {CURRENCY_NAMES.get(dom_curr, dom_curr)}"

    warning = ""
    if suspect_count > 0:
        warning = (
            f"⚠️ Detectado posible Price-Fix en los primeros {suspect_count} listado(s) "
            f"({priced[0].price_label}). El precio real estable ronda {med_label}."
        )

    return min_label, med_label, warning
