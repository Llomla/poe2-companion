"""
Evaluador inteligente de objetos copiados con Ctrl+C en Path of Exile 2 (Raros, Mágicos y Únicos).
1. Extrae DPS físico/elemental/total, crítico, velocidad, defensas (Armour/Evasion/ES) y todos los modificadores.
2. Puntúa el objeto de 0 a 100 (Tier S+ / A / B / C / Descartar) para la build de tu personaje activo.
3. Comprueba automáticamente si el objeto es una gran mejora para OTRO de tus personajes guardados
   (ej. te cae una daga increíble con el Druida y te avisa guardarla para tu Shadow Assassin).
4. Detecta combos universalmente caros en el mercado y selecciona los 2-4 filtros óptimos al ~80-85%
   del roll para tasar ítems raros en la API oficial de Trade de PoE 2 sin devolver 0 resultados.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Optional

from .models import BuildGuide, CharacterState

# Mapeo bilingüe (EN + ES) de 'Item Class:' / 'Clase de objeto:' a categoría canónica en inglés y Trade API
SPANISH_CLASS_TO_ENGLISH: dict[str, str] = {
    "dagas": "daggers",
    "garras": "claws",
    "espadas a una mano": "one hand swords",
    "espadas a dos manos": "two hand swords",
    "hachas a una mano": "one hand axes",
    "hachas a dos manos": "two hand axes",
    "mazas a una mano": "one hand maces",
    "mazas a dos manos": "two hand maces",
    "bastones de combate": "quarterstaves",
    "bastones de guerra": "quarterstaves",
    "bastones": "staves",
    "varitas": "wands",
    "cetros": "sceptres",
    "arcos": "bows",
    "ballestas": "crossbows",
    "lanzas": "spears",
    "flagelos": "flails",
    "talismanes": "talismans",
    "armaduras corporales": "body armours",
    "cascos": "helmets",
    "guantes": "gloves",
    "botas": "boots",
    "escudos": "shields",
    "escudos de torre": "tower shields",
    "escudos de blasón": "crest shields",
    "escudos de blason": "crest shields",
    "adargas": "targes",
    "rodelas": "bucklers",
    "focos": "foci",
    "carcajes": "quivers",
    "amuletos": "amulets",
    "anillos": "rings",
    "cinturones": "belts",
    "joyas": "jewels",
    "frascos de vida": "life flasks",
    "frascos de maná": "mana flasks",
}
ITEM_CLASS_TO_TRADE_CATEGORY: dict[str, str] = {
    "daggers": "weapon.dagger",
    "claws": "weapon.claw",
    "one hand swords": "weapon.onesword",
    "two hand swords": "weapon.twosword",
    "one hand axes": "weapon.oneaxe",
    "two hand axes": "weapon.twoaxe",
    "one hand maces": "weapon.onemace",
    "two hand maces": "weapon.twomace",
    "quarterstaves": "weapon.warstaff",
    "staves": "weapon.staff",
    "wands": "weapon.wand",
    "sceptres": "weapon.sceptre",
    "bows": "weapon.bow",
    "crossbows": "weapon.crossbow",
    "spears": "weapon.spear",
    "flails": "weapon.flail",
    "talismans": "weapon",
    "body armours": "armour.chest",
    "helmets": "armour.helmet",
    "gloves": "armour.gloves",
    "boots": "armour.boots",
    "shields": "armour.shield",
    "tower shields": "armour.shield",
    "crest shields": "armour.shield",
    "targes": "armour.shield",
    "bucklers": "armour.buckler",
    "foci": "armour.focus",
    "quivers": "armour.quiver",
    "amulets": "accessory.amulet",
    "rings": "accessory.ring",
    "belts": "accessory.belt",
    "jewels": "jewel",
    "life flasks": "flask.life",
    "mana flasks": "flask.mana",
    "charms": "",
}

WEAPON_CLASSES = {
    "daggers",
    "claws",
    "one hand swords",
    "two hand swords",
    "one hand axes",
    "two hand axes",
    "one hand maces",
    "two hand maces",
    "quarterstaves",
    "staves",
    "wands",
    "sceptres",
    "bows",
    "crossbows",
    "spears",
    "flails",
    "talismans",
}

ONE_HAND_WEAPON_CLASSES = {
    "daggers",
    "claws",
    "one hand swords",
    "one hand axes",
    "one hand maces",
    "wands",
    "sceptres",
    "spears",
    "flails",
}

ARMOUR_CLASSES = {
    "body armours",
    "helmets",
    "gloves",
    "boots",
    "shields",
    "tower shields",
    "crest shields",
    "targes",
    "bucklers",
    "foci",
}

MIN_UPGRADE_SCORE_DELTA = 3.5
MIN_UPGRADE_PCT = 5.0
OFF_BUILD_DAMAGE_PENALTY = 0.6

DAMAGE_TYPE_LABELS: dict[str, str] = {
    "physical": "Físico",
    "fire": "Fuego",
    "cold": "Frío",
    "lightning": "Rayo",
    "chaos": "Caos",
}
DAMAGE_TYPE_EMOJI: dict[str, str] = {
    "physical": "⚔️",
    "fire": "🔥",
    "cold": "❄️",
    "lightning": "⚡",
    "chaos": "☠️",
    "custom": "🎯",
}
DAMAGE_TYPE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "physical": (
        "physical damage", "melee physical", "brutality", "físico", "fisico",
        "maul", "rampage", "furious slam", "physical", "impale", "bleed",
        "bleeding", "herald of blood", "armour break", "maim", "heavy swing",
        "heft", "close combat", "lacerate", "puncture", "sangrado", "empalar",
    ),
    "fire": ("fire damage", "fire penetration", "herald of ash", "ignite", "fuego", "burn"),
    "cold": ("cold damage", "cold penetration", "herald of ice", "shatter", "frío", "frio", "ice", "frost"),
    "lightning": ("lightning damage", "lightning attunement", "innervate", "shock", "rayo", "spark", "arc"),
    "chaos": (
        "chaos damage", "poison", "pestilent", "venom", "caos", "despair",
        "chaos attunement", "chaos mastery", "wither", "withering", "contagion",
        "essence drain", "impending doom", "chaos",
    ),
}


@dataclass
class ItemAffixInfo:
    kind: str  # "prefix" | "suffix" | "implicit" | "enchant" | "rune"
    name: str = ""
    tier: int = 0
    text: str = ""
    is_fractured: bool = False
    is_desecrated: bool = False


@dataclass
class DetailedItem:
    item_class: str
    trade_category: str
    rarity: str  # "Unique", "Rare", "Magic", "Normal"
    name: str
    base_type: str
    ilvl: int = 0
    req_level: int = 0
    corrupted: bool = False
    unidentified: bool = False
    armour: int = 0
    evasion: int = 0
    energy_shield: int = 0
    phys_dps: float = 0.0
    ele_dps: float = 0.0
    total_dps: float = 0.0
    aps: float = 0.0
    weapon_crit: float = 0.0
    mod_lines: list[str] = field(default_factory=list)
    explicit_mod_lines: list[str] = field(default_factory=list)
    stats_extracted: dict[str, float] = field(default_factory=dict)
    raw_text: str = ""
    chaos_dps: float = 0.0
    from_ocr: bool = False
    affixes: list[ItemAffixInfo] = field(default_factory=list)
    prefix_count: int = 0
    suffix_count: int = 0
    open_prefixes: int = 0
    open_suffixes: int = 0
    has_advanced_mod_info: bool = False
    quality: int = 0
    quality_known: bool = False
    sockets_total: int = 0
    sockets_filled: int = 0
    sockets_known: bool = False

    @property
    def is_weapon(self) -> bool:
        return self.item_class.lower() in WEAPON_CLASSES or self.total_dps > 0

    @property
    def is_boots(self) -> bool:
        return self.item_class.lower() == "boots" or "boots" in self.base_type.lower() or "greaves" in self.base_type.lower() or "slippers" in self.base_type.lower()


@dataclass
class BuildFitScore:
    build_id: str
    build_title: str
    character_name: str
    score: int  # 0..100
    tier: str  # "S+", "A", "B", "C", "Descartar"
    score_float: float = 0.0
    pros: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    damage_types: dict[str, float] = field(default_factory=dict)


@dataclass
class StatDiffLine:
    text: str
    delta: float
    is_positive: bool
    stat_key: str = ""
    is_relevant: bool = False


@dataclass
class SlotUpgradeComparison:
    slot_key: str           # ej. "ring1", "ring2", "boots", "weapon"
    slot_label: str         # ej. "ANILLO 1", "BOTAS", "ARMA"
    replaced_name: str      # ej. "Vuelta de espíritu (Anillo de zafiro)" o "Ranura vacía"
    old_score: float        # ej. 44.1
    new_score: float        # ej. 90.3
    pct_improvement: float  # ej. +104.8
    is_upgrade: bool
    stat_diffs: list[StatDiffLine] = field(default_factory=list)
    build_damage_types: dict[str, float] = field(default_factory=dict)
    reasons: list[str] = field(default_factory=list)
    global_alerts: list[str] = field(default_factory=list)


@dataclass
class ItemEvaluationReport:
    item: DetailedItem
    active_fit: Optional[BuildFitScore]
    best_alt_fit: Optional[BuildFitScore]
    market_worthy: bool
    market_reason: str
    slot_comparison: Optional[SlotUpgradeComparison] = None


# ==============================================================================
# 1. PARSER COMPLETO DE BLOQUES CTRL+C DE PATH OF EXILE 2
# ==============================================================================
def parse_detailed_clipboard_item(clipboard_text: str) -> Optional[DetailedItem]:
    txt = (clipboard_text or "").strip()
    if not txt or ("Rarity:" not in txt and "Rareza:" not in txt and "--------" not in txt):
        return None

    blocks = [b.strip() for b in txt.split("--------") if b.strip()]
    if not blocks:
        return None

    hdr_lines = [ln.strip() for ln in blocks[0].splitlines() if ln.strip()]
    item_class = ""
    rarity = "Unknown"
    title_lines: list[str] = []

    for ln in hdr_lines:
        low = ln.lower()
        if low.startswith("item class:") or low.startswith("clase de objeto:"):
            item_class = ln.split(":", 1)[1].strip()
        elif low.startswith("rarity:") or low.startswith("rareza:"):
            rarity = ln.split(":", 1)[1].strip()
        else:
            title_lines.append(ln)

    name = title_lines[0] if title_lines else ""
    base_type = title_lines[1] if len(title_lines) >= 2 else (title_lines[0] if title_lines else "")

    norm_class = SPANISH_CLASS_TO_ENGLISH.get(item_class.lower(), item_class.lower())
    # Desambiguar 'Talismanes' en español: en PoE 2 puede ser Charm de cinturón o arma 2H Talisman
    if norm_class == "talismans":
        low_txt = txt.lower()
        is_charm_like = (
            ("ranuras de talism" in low_txt or "cargas" in low_txt or "charges" in low_txt or "used when" in low_txt)
            and ("physical damage:" not in low_txt and "daño físico:" not in low_txt and "attacks per second:" not in low_txt)
        )
        if is_charm_like:
            norm_class = "charms"
    if not norm_class:
        norm_class = _infer_item_class_from_title(f"{name} {base_type}")
    else:
        item_class = norm_class.title() if item_class.lower() in SPANISH_CLASS_TO_ENGLISH else item_class
    if not item_class and norm_class:
        item_class = norm_class.title()

    rarity_map = {
        "único": "Unique",
        "unico": "Unique",
        "raro": "Rare",
        "mágico": "Magic",
        "magico": "Magic",
        "normal": "Normal",
    }
    rarity = rarity_map.get(rarity.lower(), rarity)

    trade_cat = ITEM_CLASS_TO_TRADE_CATEGORY.get(norm_class, "")

    ilvl = _extract_int(r"(?:Item Level|Nivel de objeto):\s*(\d+)", txt)
    req_lvl = (
        _extract_int(r"(?:Requires|Requiere):?\s*(?:Level|Nivel)\s*(\d+)", txt)
        or _extract_int(r"^(?:Level|Nivel):\s*(\d+)", txt, multiline=True)
    )

    armour = 0
    evasion = 0
    es = 0
    if norm_class in ARMOUR_CLASSES or not norm_class:
        armour = _extract_int(r"^(?:Armour|Armadura):[ \t]*(\d[\d,.]*)(?!\s*%)", txt, multiline=True)
        evasion = _extract_int(r"^(?:Evasion(?: Rating)?|Índice de evasión|Evasión):[ \t]*(\d[\d,.]*)(?!\s*%)", txt, multiline=True)
        es = _extract_int(r"^(?:Energy Shield|Escudo de energía):[ \t]*(\d[\d,.]*)(?!\s*%)", txt, multiline=True)

    header_spirit = _extract_int(r"^(?:Spirit|Espíritu|Espiritu):[ \t]*(\d[\d,.]*)(?!\s*%)", txt, multiline=True)

    aps = _extract_float(r"^(?:Attacks per Second|Ataques por segundo):[ \t]*([0-9.,]+)", txt, multiline=True)
    w_crit = _extract_float(r"^(?:Critical Hit Chance|Probabilidad de (?:impacto |golpe )?crítico):[ \t]*([0-9.,]+)%", txt, multiline=True)

    # Calcular DPS físico, elemental y de caos del arma si aplica (EN + ES)
    phys_avg = _sum_damage_ranges(r"^(?:Physical Damage|Daño físico):[ \t]*([^\r\n]+)", txt, multiline=True)
    ele_avg = (
        _sum_damage_ranges(r"^(?:Elemental Damage|Daño elemental):[ \t]*([^\r\n]+)", txt, multiline=True)
        + _sum_damage_ranges(r"^(?:Fire Damage|Daño de fuego):[ \t]*([^\r\n]+)", txt, multiline=True)
        + _sum_damage_ranges(r"^(?:Cold Damage|Daño de frío):[ \t]*([^\r\n]+)", txt, multiline=True)
        + _sum_damage_ranges(r"^(?:Lightning Damage|Daño de rayo):[ \t]*([^\r\n]+)", txt, multiline=True)
    )
    chaos_avg = _sum_damage_ranges(r"^(?:Chaos Damage|Daño de caos):[ \t]*([^\r\n]+)", txt, multiline=True)
    eff_aps = aps if aps > 0 else (1.2 if (phys_avg + ele_avg + chaos_avg) > 0 else 0.0)
    phys_dps = round(phys_avg * eff_aps, 1)
    ele_dps = round(ele_avg * eff_aps, 1)
    chaos_dps = round(chaos_avg * eff_aps, 1)
    total_dps = round(phys_dps + ele_dps + chaos_dps, 1)

    unidentified = bool(re.search(r"^(?:Unidentified|Sin identificar)$", txt, re.IGNORECASE | re.MULTILINE))
    if unidentified and len(title_lines) == 1 and rarity == "Unique":
        name = ""
    corrupted = bool(re.search(r"^(?:Corrupted|Corrupto)$", txt, re.IGNORECASE | re.MULTILINE))

    # Calidad y engarces (para detectar mejoras gratis en Mi Equipo)
    m_qual = re.search(r"^(?:Item\s+)?(?:Quality|Calidad):[ \t]*\+?(\d+)\s*%", txt, re.IGNORECASE | re.MULTILINE)
    if m_qual:
        quality = int(m_qual.group(1))
        quality_known = True
    else:
        quality = 0
        quality_known = bool(
            not unidentified
            and len(txt.splitlines()) >= 4
            and (norm_class in WEAPON_CLASSES or norm_class in ARMOUR_CLASSES)
        )

    m_sock = re.search(r"^(?:Sockets|Engastes):[ \t]*([^\r\n]+)", txt, re.IGNORECASE | re.MULTILINE)
    if m_sock:
        sock_line = m_sock.group(1).strip()
        sockets_total = len(re.findall(r"\b[SRGBW]\b", sock_line, re.IGNORECASE))
        sockets_known = True
    else:
        sockets_total = 0
        sockets_known = bool(
            not unidentified
            and len(txt.splitlines()) >= 4
            and (norm_class in WEAPON_CLASSES or norm_class in ARMOUR_CLASSES)
        )
    rune_lines_count = len(re.findall(r"\((?:rune|soul core|runa|núcleo de alma)\)", txt, re.IGNORECASE))
    sockets_filled = min(sockets_total, rune_lines_count) if sockets_total > 0 else 0

    # Extraer líneas de modificadores (filtrando línea a línea para no perder mods que compartan bloque con metadatos)
    mod_lines: list[str] = []
    meta_prefixes = (
        "quality:",
        "item quality:",
        "armour:",
        "armadura:",
        "evasion rating:",
        "evasion:",
        "evasión:",
        "índice de evasión:",
        "energy shield:",
        "escudo de energía:",
        "block chance:",
        "probabilidad de bloqueo:",
        "physical damage:",
        "daño físico:",
        "elemental damage:",
        "daño elemental:",
        "fire damage:",
        "daño de fuego:",
        "cold damage:",
        "daño de frío:",
        "lightning damage:",
        "daño de rayo:",
        "chaos damage:",
        "daño de caos:",
        "critical hit chance:",
        "probabilidad de impacto crítico:",
        "probabilidad de golpe crítico:",
        "probabilidad de crítico:",
        "attacks per second:",
        "ataques por segundo:",
        "weapon range:",
        "alcance del arma:",
        "reload time:",
        "tiempo de recarga:",
        "requires",
        "requiere",
        "requirements:",
        "requisitos:",
        "level:",
        "nivel:",
        "str:",
        "dex:",
        "int:",
        "fue:",
        "des:",
        "sockets:",
        "engastes:",
        "item level:",
        "nivel de objeto:",
        "spirit:",
        "espíritu:",
        "charm slots:",
        "ranuras de talismán:",
        "recovers ",
        "lasts ",
        "consumes ",
        "currently has ",
        "note:",
        "nota:",
        "place into ",
        "right click to ",
        "coloca en un engaste",
        "haz clic derecho",
        "radius:",
        "radio:",
        "limited to:",
        "limitado a:",
    )

    affixes: list[ItemAffixInfo] = []
    explicit_mod_lines: list[str] = []
    has_adv_info = False

    for blk in blocks[1:]:
        b_lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
        if not b_lines:
            continue
        # Ignorar bloque de lore/flavor final en únicos (suele no tener dígitos ni %)
        if rarity.lower() in ("unique", "único") and blk == blocks[-1] and not re.search(r"\d", blk):
            continue
        active_hdr: Optional[tuple[str, str, int, bool, bool]] = None
        for ln in b_lines:
            ln_low = ln.lower()
            if ln_low.startswith("{") and ln_low.endswith("}"):
                parsed_hdr = _parse_advanced_mod_header(ln)
                if parsed_hdr is not None:
                    active_hdr = parsed_hdr
                    if parsed_hdr[0] in ("prefix", "suffix"):
                        has_adv_info = True
                continue
            if ln_low in (
                "corrupted", "unidentified", "mirrored", "corrupto", "sin identificar",
                "split", "sanctified", "twice corrupted", "fractured item",
            ):
                continue
            if any(ln_low.startswith(p) for p in meta_prefixes):
                continue
            is_non_explicit = any(tag in ln_low for tag in ("(implicit)", "(enchant)", "(rune)"))
            clean_mod = _normalize_mod_line(ln)
            if len(clean_mod) >= 4:
                mod_lines.append(clean_mod)
                if not is_non_explicit:
                    explicit_mod_lines.append(clean_mod)
                if active_hdr is not None:
                    h_kind, h_name, h_tier, h_frac, h_desc = active_hdr
                    affixes.append(
                        ItemAffixInfo(
                            kind=h_kind,
                            name=h_name,
                            tier=h_tier,
                            text=clean_mod,
                            is_fractured=h_frac,
                            is_desecrated=h_desc,
                        )
                    )
                    # Mantener active_hdr solo para mods híbridos del mismo bloque

    stats = _extract_semantic_stats(mod_lines)
    if header_spirit > 0:
        cur_sp = stats.get("spirit", 0.0)
        stats["spirit"] = max(cur_sp, float(header_spirit)) if cur_sp > 0 else float(header_spirit)

    cap = 0
    if not unidentified and rarity in ("Rare", "Magic"):
        if norm_class == "jewels":
            cap = 2 if rarity == "Rare" else 1
        else:
            cap = 3 if rarity == "Rare" else 1

    prefix_count = 0
    suffix_count = 0
    if has_adv_info:
        # En Ctrl+Alt+C los mods híbridos comparten cabecera (mismo kind+name+tier); contar affijos únicos.
        seen_slots: set[tuple[str, str, int]] = set()
        for af in affixes:
            if af.kind not in ("prefix", "suffix"):
                continue
            slot_sig = (af.kind, af.name or af.text, af.tier)
            if slot_sig in seen_slots:
                continue
            seen_slots.add(slot_sig)
            if af.kind == "prefix":
                prefix_count += 1
            else:
                suffix_count += 1
        if cap > 0:
            prefix_count = min(cap, prefix_count)
            suffix_count = min(cap, suffix_count)
    elif cap > 0:
        for ml in explicit_mod_lines:
            side = classify_mod_affix_side(ml)
            if side == "prefix":
                if prefix_count < cap:
                    prefix_count += 1
                elif suffix_count < cap:
                    suffix_count += 1
            elif side == "suffix":
                if suffix_count < cap:
                    suffix_count += 1
                elif prefix_count < cap:
                    prefix_count += 1

    open_prefixes = max(0, cap - prefix_count) if cap > 0 else 0
    open_suffixes = max(0, cap - suffix_count) if cap > 0 else 0

    return DetailedItem(
        item_class=item_class,
        trade_category=trade_cat,
        rarity=rarity,
        name=name,
        base_type=base_type,
        ilvl=ilvl,
        req_level=req_lvl,
        corrupted=corrupted,
        unidentified=unidentified,
        armour=armour,
        evasion=evasion,
        energy_shield=es,
        phys_dps=phys_dps,
        ele_dps=ele_dps,
        chaos_dps=chaos_dps,
        total_dps=total_dps,
        aps=aps,
        weapon_crit=w_crit,
        mod_lines=mod_lines,
        explicit_mod_lines=explicit_mod_lines,
        stats_extracted=stats,
        raw_text=txt,
        affixes=affixes,
        prefix_count=prefix_count,
        suffix_count=suffix_count,
        open_prefixes=open_prefixes,
        open_suffixes=open_suffixes,
        has_advanced_mod_info=has_adv_info,
        quality=quality,
        quality_known=quality_known,
        sockets_total=sockets_total,
        sockets_filled=sockets_filled,
        sockets_known=sockets_known,
    )


_ADV_MOD_HDR_RE = re.compile(
    r"^\{\s*(?P<desc>Desecrated\s+|Profanado\s+)?(?P<frac>Fractured\s+|Fracturado\s+)?"
    r"(?P<kind>Prefix|Suffix|Implicit|Enchant|Rune|Prefijo|Sufijo|Impl[ií]cito|Encantamiento|Runa)\s+"
    r"(?:Modifier|Modificador)(?:\s+\"(?P<name>[^\"]+)\")?"
    r"(?:\s*\((?:Tier|Nivel):\s*(?P<tier>\d+)\))?",
    re.IGNORECASE,
)


def _parse_advanced_mod_header(line: str) -> Optional[tuple[str, str, int, bool, bool]]:
    m = _ADV_MOD_HDR_RE.match((line or "").strip())
    if not m:
        return None
    raw_k = (m.group("kind") or "").lower()
    if raw_k in ("prefix", "prefijo"):
        kind = "prefix"
    elif raw_k in ("suffix", "sufijo"):
        kind = "suffix"
    elif raw_k.startswith("imp"):
        kind = "implicit"
    elif raw_k.startswith("ench") or raw_k.startswith("encant"):
        kind = "enchant"
    else:
        kind = "rune"
    name = (m.group("name") or "").strip()
    tier = int(m.group("tier")) if m.group("tier") else 0
    is_frac = bool(m.group("frac")) or ("fractured" in line.lower())
    is_desc = bool(m.group("desc")) or ("desecrated" in line.lower())
    return (kind, name, tier, is_frac, is_desc)


def classify_mod_affix_side(mod_line: str) -> str:
    """Heurística EN+ES para estimar si un mod explícito de PoE 2 es 'prefix' o 'suffix'."""
    low = (mod_line or "").lower()
    if not low:
        return ""
    suffix_tokens = (
        "resistance", "resistencia", "to strength", "to dexterity", "to intelligence",
        "to all attributes", "fuerza", "destreza", "inteligencia", "todos los atributos",
        "attack speed", "velocidad de ataque", "cast speed", "velocidad de lanzamiento",
        "critical hit chance", "critical damage bonus", "probabilidad de golpe crítico",
        "probabilidad de impacto crítico", "daño crítico", "bonificación de daño crítico",
        "accuracy", "precisión", "level of all", "nivel de todas", "nivel de las habilidades",
        "life regeneration", "mana regeneration", "regeneración de vida", "regeneración de maná",
        "stun threshold", "umbral de aturdimiento", "light radius", "radio de luz",
        "life per enemy killed", "mana per enemy killed", "leech", "drenaje",
        "rarity of items found", "rareza de objetos", "charm charges", "reduced attribute requirements",
        "skill effect duration", "duración de efecto",
    )
    if any(t in low for t in suffix_tokens):
        return "suffix"
    prefix_tokens = (
        "maximum life", "vida máxima", "maximum mana", "maná máximo",
        "maximum energy shield", "escudo de energía", "armour", "armadura",
        "evasion rating", "índice de evasión", "increased evasion", "increased energy shield",
        "increased physical damage", "daño físico aumentado", "adds ", "añade ",
        "to spirit", "a espíritu", "movement speed", "velocidad de movimiento",
        "increased spell damage", "daño de hechizo", "elemental damage with attacks",
        "item rarity", "increased cold damage", "increased fire damage", "increased lightning damage",
        "increased chaos damage",
    )
    if any(t in low for t in prefix_tokens):
        return "prefix"
    return "suffix"


def format_affix_summary_badge(item: DetailedItem) -> str:
    """Resumen legible de Prefijos/Sufijos abiertos y Tiers destacados para F9."""
    if item.unidentified or item.rarity not in ("Rare", "Magic"):
        return ""
    norm_cls = SPANISH_CLASS_TO_ENGLISH.get(item.item_class.lower(), item.item_class.lower())
    cap = (2 if item.rarity == "Rare" else 1) if norm_cls == "jewels" else (3 if item.rarity == "Rare" else 1)
    prefix_lbl = "lleno" if item.open_prefixes == 0 else f"{item.open_prefixes} libre{'s' if item.open_prefixes > 1 else ''}"
    suffix_lbl = "lleno" if item.open_suffixes == 0 else f"{item.open_suffixes} libre{'s' if item.open_suffixes > 1 else ''}"
    tilde = "" if item.has_advanced_mod_info else "~"
    parts = [
        f"🧩 {tilde}{item.prefix_count}/{cap} Prefijos ({prefix_lbl})",
        f"{tilde}{item.suffix_count}/{cap} Sufijos ({suffix_lbl})",
    ]
    if item.has_advanced_mod_info:
        tiered = [a for a in item.affixes if a.kind in ("prefix", "suffix") and a.tier > 0]
        if tiered:
            tiered_sorted = sorted(tiered, key=lambda x: x.tier)
            seen_t: set[tuple[str, int]] = set()
            top_txts: list[str] = []
            for a in tiered_sorted:
                sig = (a.name or a.kind, a.tier)
                if sig in seen_t:
                    continue
                seen_t.add(sig)
                nm = f" {a.name}" if a.name else (" P" if a.kind == "prefix" else " S")
                top_txts.append(f"T{a.tier}{nm}")
                if len(top_txts) >= 3:
                    break
            parts.append("Top: " + ", ".join(top_txts))
    else:
        parts.append("Ctrl+Alt+C para Tiers exactos")
    return " · ".join(parts)


def estimate_campaign_res_penalty(char_level: int) -> int:
    lvl = max(1, int(char_level or 1))
    if lvl >= 65:
        return -60
    if lvl >= 45:
        return -40
    if lvl >= 25:
        return -20
    return 0


def _accumulate_stats_into(totals: dict[str, float], st: dict[str, Any]) -> None:
    all_ele = float(st.get("all_ele_res", 0.0) or 0.0)
    totals["fire_res"] += float(st.get("fire_res", 0.0) or 0.0) + all_ele
    totals["cold_res"] += float(st.get("cold_res", 0.0) or 0.0) + all_ele
    totals["lightning_res"] += float(st.get("lightning_res", 0.0) or 0.0) + all_ele
    totals["chaos_res"] += float(st.get("chaos_res", 0.0) or 0.0)
    totals["life"] += float(st.get("life", 0.0) or 0.0)
    totals["es"] += float(st.get("es_flat", 0.0) or 0.0)
    totals["spirit"] += float(st.get("spirit", 0.0) or 0.0)
    all_attr = float(st.get("all_attr", 0.0) or 0.0)
    totals["strength"] += float(st.get("strength", 0.0) or 0.0) + all_attr
    totals["dexterity"] += float(st.get("dexterity", 0.0) or 0.0) + all_attr
    totals["intelligence"] += float(st.get("intelligence", 0.0) or 0.0) + all_attr


def compute_character_global_stats(
    char: CharacterState,
    char_level: Optional[int] = None,
    slot_override: Optional[tuple[str, DetailedItem]] = None,
) -> dict[str, float]:
    """Suma las resistencias, atributos, Vida, ES y Spirit de todo el equipo guardado en el personaje."""
    lvl = int(char_level if char_level is not None else getattr(char, "level", 1) or 1)
    penalty = float(estimate_campaign_res_penalty(lvl))
    totals: dict[str, float] = {
        "fire_res": penalty,
        "cold_res": penalty,
        "lightning_res": penalty,
        "chaos_res": 0.0,
        "raw_fire_res": 0.0,
        "raw_cold_res": 0.0,
        "raw_lightning_res": 0.0,
        "raw_chaos_res": 0.0,
        "life": 0.0,
        "es": 0.0,
        "spirit": 0.0,
        "strength": 0.0,
        "dexterity": 0.0,
        "intelligence": 0.0,
        "equipped_count": 0.0,
        "penalty": penalty,
        "calibrated": 0.0,
    }
    eq = dict(getattr(char, "equipped_items", {}) or {})
    if slot_override is not None:
        sk_ov, it_ov = slot_override
        eq[sk_ov] = {"stats": dict(it_ov.stats_extracted or {}), "energy_shield": it_ov.energy_shield}
    for entry in eq.values():
        if not isinstance(entry, dict):
            continue
        totals["equipped_count"] += 1.0
        st = dict(entry.get("stats") or {})
        hdr_es = float(entry.get("energy_shield", 0.0) or 0.0)
        if hdr_es > 0 and "es_flat" in st:
            st["es_flat"] = 0.0
        _accumulate_stats_into(totals, st)
        totals["es"] += hdr_es
    totals["raw_fire_res"] = totals["fire_res"] - penalty
    totals["raw_cold_res"] = totals["cold_res"] - penalty
    totals["raw_lightning_res"] = totals["lightning_res"] - penalty
    totals["raw_chaos_res"] = totals["chaos_res"]
    extra_res = getattr(char, "extra_resistances", None) or {}
    if isinstance(extra_res, dict):
        has_cal = False
        for rk in ("fire_res", "cold_res", "lightning_res", "chaos_res"):
            try:
                ev = float(extra_res.get(rk, 0) or 0)
            except (TypeError, ValueError):
                ev = 0.0
            if ev != 0.0:
                totals[rk] += ev
                has_cal = True
        if has_cal:
            totals["calibrated"] = 1.0
    return totals


def compute_swap_global_alerts(
    char: CharacterState,
    slot_key: str,
    new_item: DetailedItem,
    char_level: Optional[int] = None,
) -> list[str]:
    """Detecta caídas críticas de cap de resistencias (75%), atributos o Spirit al cambiar una pieza."""
    eq = getattr(char, "equipped_items", {}) or {}
    if len(eq) < 2 and slot_key not in eq:
        return []
    before = compute_character_global_stats(char, char_level=char_level)
    after = compute_character_global_stats(char, char_level=char_level, slot_override=(slot_key, new_item))
    alerts: list[str] = []
    for k, label in (("fire_res", "Fuego"), ("cold_res", "Frío"), ("lightning_res", "Rayo")):
        b = before[k]
        a = after[k]
        if a < 75.0 and a < b:
            if b >= 75.0:
                alerts.append(f"🔴 Res. {label} bajaría del cap: {b:.0f}% → {a:.0f}% (faltan {75.0 - a:.0f}% para 75%)")
            else:
                alerts.append(f"🟠 Res. {label} baja más: {b:.0f}% → {a:.0f}% (cap 75%)")
        elif b < 75.0 and a >= 75.0:
            alerts.append(f"🟢 ¡Alcanzas cap de Res. {label}! {b:.0f}% → {a:.0f}%")
    if after["chaos_res"] <= before["chaos_res"] - 10.0:
        alerts.append(f"🟠 Res. Caos bajaría: {before['chaos_res']:.0f}% → {after['chaos_res']:.0f}%")
    for k, label in (("strength", "Fuerza"), ("dexterity", "Destreza"), ("intelligence", "Inteligencia")):
        diff = before[k] - after[k]
        if diff >= 15.0:
            alerts.append(f"⚠️ Pierdes -{diff:.0f} {label} global (revisa requisitos de gemas/equipo)")
    sp_diff = before["spirit"] - after["spirit"]
    if sp_diff >= 15.0:
        alerts.append(f"⚠️ Pierdes -{sp_diff:.0f} Spirit global (puedes perder un Aura/Buff)")
    return alerts[:4]


def _parse_int_token(raw: str) -> int:
    s = (raw or "").strip()
    if not s:
        return 0
    # Separadores de miles tipo "1,245" o "1.245"
    if re.fullmatch(r"\d{1,3}(?:[,.]\d{3})+", s):
        s = re.sub(r"[,.]", "", s)
    else:
        s = s.replace(",", "").replace(".", "")
    try:
        return int(s)
    except ValueError:
        return 0


def _extract_int(pattern: str, text: str, multiline: bool = False) -> int:
    flags = re.IGNORECASE | (re.MULTILINE if multiline else 0)
    m = re.search(pattern, text, flags)
    return _parse_int_token(m.group(1)) if m else 0


def _extract_float(pattern: str, text: str, multiline: bool = False) -> float:
    flags = re.IGNORECASE | (re.MULTILINE if multiline else 0)
    m = re.search(pattern, text, flags)
    if not m:
        return 0.0
    try:
        return float(m.group(1).replace(",", "."))
    except ValueError:
        return 0.0


def _infer_item_class_from_title(title_blob: str) -> str:
    """Infiere la clase canónica de equipo a partir del nombre/base en inglés o español (útil para OCR en vivo)."""
    low = (title_blob or "").lower()
    # Armas y armaduras específicas ANTES de palabras genéricas como "ring"/"cap" y siempre con límites de palabra
    checks = [
        (("time-lost ruby", "time-lost emerald", "time-lost sapphire", "time-lost diamond", "jewel", "joya"), "jewels"),
        (("amulet", "amuleto", "talisman of", "colgante", "medallón"), "amulets"),
        (("belt", "cinturón", "cinturon", "faja", "sash", "girdle"), "belts"),
        (("boots", "botas", "greaves", "grebas", "slippers", "sandals", "sandalias", "leggings", "cuisses", "sabaton", "shoes"), "boots"),
        (("gloves", "guantes", "gauntlets", "manoplas", "mitts", "wraps", "bracers"), "gloves"),
        (("shield", "escudo", "tower shield", "kite shield"), "shields"),
        (("buckler", "rodela"), "bucklers"),
        (("focus", "foco"), "foci"),
        (("quiver", "carcaj"), "quivers"),
        (("dagger", "daga", "kris", "poignard", "stiletto", "shank", "dirk"), "daggers"),
        (("quarterstaff", "bastón de combate", "bastón de guerra", "bo staff", "gothic staff"), "quarterstaves"),
        (("two hand mace", "maza a dos manos", "greatclub", "maul", "sledgehammer", "gran maza"), "two hand maces"),
        (("mace", "maza", "club", "garrote", "hammer", "martillo", "gavel"), "one hand maces"),
        (("crossbow", "ballesta"), "crossbows"),
        (("bow", "arco"), "bows"),
        (("sceptre", "cetro"), "sceptres"),
        (("wand", "varita"), "wands"),
        (("spear", "lanza"), "spears"),
        (("flail", "flagelo"), "flails"),
        (("staff", "bastón", "baston"), "staves"),
        (("talisman", "talismán"), "talismans"),
        (("two hand sword", "espada a dos manos", "greatsword", "mandoble"), "two hand swords"),
        (("sword", "espada", "sabre", "sable", "rapier", "blade"), "one hand swords"),
        (("two hand axe", "hacha a dos manos", "greataxe"), "two hand axes"),
        (("axe", "hacha", "hatchet", "cleaver"), "one hand axes"),
        (("claw", "garra"), "claws"),
        (("armour", "cuirass", "plate", "robe", "vestment", "túnica", "tunica", "coraza", "pechera", "brigandine", "garb", "jacket", "coat", "jerkin", "hauberk", "ringmail", "mail"), "body armours"),
        (("helmet", "helm", "casco", "yelmo", "crown", "corona", "hood", "capucha", "circlet", "mask", "máscara", "tiara", "cap"), "helmets"),
        (("ring", "anillo", "sortija", "banda"), "rings"),
    ]
    for keywords, cls_en in checks:
        for kw in keywords:
            if re.search(r"\b" + re.escape(kw) + r"\b", low):
                return cls_en
    return ""


_OCR_PCT_AS_96_RE = re.compile(
    r"\b(\d{1,3})96(?=\s+(?:increased|reduced|more|less|to\s+|de\s+|a\s+la|a\s+las|a\s+todas|al\s+)|$)",
    re.IGNORECASE,
)
_OCR_NOISE_LINE_RE = re.compile(r"^(?:[\d.,\s%xX+:/-]+|[IVX]{1,4})$")
_NON_PLAYER_MOD_RE = re.compile(
    r"\b(?:minions?|enemies|allies(?:\s+in\s+your\s+presence)?|totems?|banners?|traps?|mines?|esbirros?|enemigos?|aliados?|tótems?|totems?)\b",
    re.IGNORECASE,
)
_OCR_DANGLING_PREFIX_RE = re.compile(
    r"(?:to maximum|to all|increased|a todas las|de)$",
    re.IGNORECASE,
)
_OCR_STAT_NOUN_START_RE = re.compile(
    r"^(?:energy shield|life|mana|attributes|evasion|armour|resistance|escudo|vida|atributos)\b",
    re.IGNORECASE,
)


def _has_impossible_ocr_values(
    stats: dict[str, float],
    armour: int,
    evasion: int,
    es: int,
) -> bool:
    if max(armour, evasion, es) > 4500:
        return True
    limits = (
        ("es_flat", 260.0),
        ("life", 320.0),
        ("mana", 350.0),
        ("fire_res", 85.0),
        ("cold_res", 85.0),
        ("lightning_res", 85.0),
        ("chaos_res", 85.0),
        ("all_ele_res", 45.0),
        ("move_speed", 50.0),
        ("all_attr", 60.0),
        ("strength", 120.0),
        ("dexterity", 120.0),
        ("intelligence", 120.0),
        ("crit_chance", 85.0),
    )
    for key, lim in limits:
        if abs(float(stats.get(key, 0.0) or 0.0)) > lim:
            return True
    return False


def _normalize_ocr_lines(ocr_lines: list[str]) -> list[str]:
    """Limpia errores típicos de Windows OCR sobre la fuente Fontin de PoE 2 y une líneas partidas."""
    normalized: list[str] = []
    for raw in ocr_lines:
        ln = re.sub(r"\s+", " ", (raw or "")).strip()
        if not ln:
            continue
        ln = _OCR_PCT_AS_96_RE.sub(r"\1%", ln)
        ln = re.sub(r"\b[ÍÌÏ]o\b", "to", ln, flags=re.IGNORECASE)
        ln = re.sub(r"\bmax[i1l!][mn][uv][mnk][a-z]?\b", "maximum", ln, flags=re.IGNORECASE)
        ln = re.sub(r"\bene[rk]gy\b", "energy", ln, flags=re.IGNORECASE)
        ln = re.sub(r"\bsh[i1l]eld\b", "shield", ln, flags=re.IGNORECASE)
        normalized.append(ln)

    merged: list[str] = []
    i = 0
    while i < len(normalized):
        cur = normalized[i]
        if (
            i + 1 < len(normalized)
            and _OCR_DANGLING_PREFIX_RE.search(cur)
            and _OCR_STAT_NOUN_START_RE.search(normalized[i + 1])
        ):
            merged.append(f"{cur} {normalized[i + 1]}")
            i += 2
        else:
            merged.append(cur)
            i += 1
    return merged


def parse_ocr_tooltip_item(ocr_lines: list[str]) -> Optional[DetailedItem]:
    """
    Reconstruye un DetailedItem a partir de las líneas leídas pasivamente por Windows OCR
    sobre un tooltip de objeto en pantalla (en español o inglés, sin separadores '--------').
    """
    cleaned = _normalize_ocr_lines(ocr_lines)
    if len(cleaned) < 2:
        return None

    # Descartar texto que sea de nuestro propio toast de mejora
    joined_low = "\n".join(cleaned).lower()
    if "reemplaza a:" in joined_low or "mejora +" in joined_low or "poe 2 companion" in joined_low:
        return None

    # Descartar ruido numérico/símbolos sueltos al inicio (ej. stacks de inventario "30", "II")
    while cleaned and (len(cleaned[0]) <= 2 or _OCR_NOISE_LINE_RE.match(cleaned[0])):
        cleaned.pop(0)
    if len(cleaned) < 2:
        return None

    # Anclar la cabecera en la primera línea que reconozca la clase del ítem (máx. 1 título encima)
    anchor_idx = -1
    inferred_cls = ""
    for idx, ln in enumerate(cleaned[:6]):
        cand_cls = _infer_item_class_from_title(ln)
        if cand_cls:
            anchor_idx = idx
            inferred_cls = cand_cls
            break
    if anchor_idx < 0:
        header_candidates = cleaned[:4]
        inferred_cls = _infer_item_class_from_title(" ".join(header_candidates[:3]))
    else:
        start_idx = max(0, anchor_idx - 1)
        if start_idx < anchor_idx and (
            len(cleaned[start_idx]) <= 2
            or _OCR_NOISE_LINE_RE.match(cleaned[start_idx])
            or re.search(r"^(?:requires|requiere|level|nivel|item level|\+|\d+%|adds\s|añade\s)", cleaned[start_idx], re.IGNORECASE)
        ):
            start_idx = anchor_idx
        cleaned = cleaned[start_idx:]

    stats = _extract_semantic_stats(cleaned)

    raw_join = "\n".join(cleaned)
    armour = 0
    evasion = 0
    es = 0
    if inferred_cls in ARMOUR_CLASSES:
        armour = _extract_int(r"^(?:Armour|Armadura):?[ \t]+(\d[\d,.]*)(?!\s*%)", raw_join, multiline=True)
        evasion = _extract_int(r"^(?:Evasion(?: Rating)?|Índice de evasión|Evasión):?[ \t]+(\d[\d,.]*)(?!\s*%)", raw_join, multiline=True)
        es = _extract_int(r"^(?:Energy Shield|Escudo de energía):?[ \t]+(\d[\d,.]*)(?!\s*%)", raw_join, multiline=True)
    header_spirit = _extract_int(r"^(?:Spirit|Espíritu|Espiritu):?[ \t]+(\d[\d,.]*)(?!\s*%)", raw_join, multiline=True)
    if header_spirit > 0:
        cur_sp = stats.get("spirit", 0.0)
        stats["spirit"] = max(cur_sp, float(header_spirit)) if cur_sp > 0 else float(header_spirit)

    if _has_impossible_ocr_values(stats, armour, evasion, es):
        return None

    phys_avg = 0.0
    ele_avg = 0.0
    chaos_avg = 0.0
    aps = 0.0
    w_crit = 0.0
    if inferred_cls in WEAPON_CLASSES:
        phys_avg = _sum_damage_ranges(r"^(?:Physical Damage|Daño físico):?[ \t]+([^\r\n]+)", raw_join, multiline=True)
        ele_avg = (
            _sum_damage_ranges(r"^(?:Elemental Damage|Daño elemental):?[ \t]+([^\r\n]+)", raw_join, multiline=True)
            + _sum_damage_ranges(r"^(?:Fire Damage|Daño de fuego):?[ \t]+([^\r\n]+)", raw_join, multiline=True)
            + _sum_damage_ranges(r"^(?:Cold Damage|Daño de frío):?[ \t]+([^\r\n]+)", raw_join, multiline=True)
            + _sum_damage_ranges(r"^(?:Lightning Damage|Daño de rayo):?[ \t]+([^\r\n]+)", raw_join, multiline=True)
        )
        chaos_avg = _sum_damage_ranges(r"^(?:Chaos Damage|Daño de caos):?[ \t]+([^\r\n]+)", raw_join, multiline=True)
        aps = _extract_float(r"^(?:Attacks per Second|Ataques por segundo):?[ \t]+([0-9.,]+)", raw_join, multiline=True)
        w_crit = _extract_float(r"^(?:Critical Hit Chance|Probabilidad de (?:impacto |golpe )?crítico):?[ \t]+([0-9.,]+)%", raw_join, multiline=True)

    # Para evitar falsos positivos en pantalla, exigir clase de equipo reconocible + al menos 1 stat o defensa/daño real
    if not inferred_cls:
        return None
    if not stats and (armour + evasion + es) == 0 and (phys_avg + ele_avg + chaos_avg) <= 0:
        return None

    name = cleaned[0]
    base_type = cleaned[1] if (len(cleaned) >= 2 and _infer_item_class_from_title(cleaned[1]) == inferred_cls) else cleaned[0]
    rarity = "Rare" if base_type != name else "Magic"

    eff_aps = aps if aps > 0 else (1.2 if (phys_avg + ele_avg + chaos_avg) > 0 else 0.0)
    phys_dps = round(phys_avg * eff_aps, 1)
    ele_dps = round(ele_avg * eff_aps, 1)
    chaos_dps = round(chaos_avg * eff_aps, 1)
    total_dps = round(phys_dps + ele_dps + chaos_dps, 1)

    return DetailedItem(
        item_class=inferred_cls.title(),
        trade_category=ITEM_CLASS_TO_TRADE_CATEGORY.get(inferred_cls, ""),
        rarity=rarity,
        name=name,
        base_type=base_type,
        armour=armour,
        evasion=evasion,
        energy_shield=es,
        phys_dps=phys_dps,
        ele_dps=ele_dps,
        chaos_dps=chaos_dps,
        total_dps=total_dps,
        aps=aps,
        weapon_crit=w_crit,
        mod_lines=cleaned[1:],
        stats_extracted=stats,
        raw_text=raw_join,
        from_ocr=True,
    )


def _sum_damage_ranges(pattern: str, text: str, multiline: bool = False) -> float:
    flags = re.IGNORECASE | (re.MULTILINE if multiline else 0)
    m = re.search(pattern, text, flags)
    if not m:
        return 0.0
    total = 0.0
    for lo_s, hi_s in re.findall(r"(\d[\d,.]*)\s*-\s*(\d[\d,.]*)", m.group(1)):
        total += (_parse_int_token(lo_s) + _parse_int_token(hi_s)) / 2.0
    return total


_CTRL_ALT_HEADER_RE = re.compile(r"^\s*\{[^{}]+\}\s*$")
_BRACKET_MARKUP_RE = re.compile(r"\[(?:[^|\]]*\|)?([^\]]+)\]")
_ROLL_RANGE_RE = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(%?)\s*\(\s*-?\d+(?:[.,]\d+)?%?\s*[–-]\s*-?\d+(?:[.,]\d+)?%?\s*\)"
)
_MOD_TAG_SUFFIX_RE = re.compile(
    r"\s*\((?:implicit|rune|enchant|fractured|crafted|augmented|desecrated|sanctified|corrupted|mutated|veiled|skill|unscalable)\)\s*$",
    re.IGNORECASE,
)


def _normalize_mod_line(line: str) -> str:
    """Limpia líneas de Ctrl+C / Ctrl+Alt+C y markup [Key|Text] de PoE 2 1.0."""
    s = (line or "").strip()
    if not s or _CTRL_ALT_HEADER_RE.match(s):
        return ""
    s = _BRACKET_MARKUP_RE.sub(r"\1", s)
    s = _ROLL_RANGE_RE.sub(r"\1\2", s)
    # Quitar posibles etiquetas múltiples al final (ej. "(desecrated) (implicit)")
    while True:
        ns = _MOD_TAG_SUFFIX_RE.sub("", s)
        if ns == s:
            break
        s = ns
    # Quitar sufijos tipo " — Unscalable Value"
    s = re.sub(r"\s*[—-]\s*Unscalable Value\s*$", "", s, flags=re.IGNORECASE)
    return s.strip()


def _extract_semantic_stats(mod_lines: list[str]) -> dict[str, float]:
    st: dict[str, float] = {}

    def add(k: str, v: float) -> None:
        st[k] = st.get(k, 0.0) + v

    for raw_ln in mod_lines:
        ln = _normalize_mod_line(raw_ln)
        if not ln:
            continue
        low = ln.lower()

        # Ignorar modificadores que aplican a esbirros, enemigos, aliados o tótems (no al jugador),
        # salvo '+N to Level of all Minion Skills' que SÍ escala el ítem para builds de minions.
        is_gem_level_line = (
            "level of all" in low
            or "nivel de todas las habilidades" in low
        )
        if not is_gem_level_line and _NON_PLAYER_MOD_RE.search(low):
            continue

        def _signed(sign_s: str, num_s: str) -> float:
            val = float(num_s)
            return -val if sign_s == "-" else val

        m = re.search(r"(?<![\d.,])([+-]?)\s*(\d+)\s+(?:to maximum life|de vida máxima|a la vida máxima|de vida maxima)\b", low)
        if m:
            add("life", _signed(m.group(1), m.group(2)))
            continue

        m = re.search(r"(?<![\d.,])([+-]?)\s*(\d+)\s+(?:to maximum mana|de maná máximo|al maná máximo|de mana maximo)\b", low)
        if m:
            add("mana", _signed(m.group(1), m.group(2)))
            continue

        m = re.search(r"(?<![\d.,])([+-]?)\s*(\d+)\s+(?:to maximum energy shield|de escudo de energía máximo|al escudo de energía máximo|de escudo de energia maximo)\b", low)
        if m:
            add("es_flat", _signed(m.group(1), m.group(2)))
            continue

        m = re.search(r"(\d+)%\s+(?:increased (?:maximum )?energy shield|de escudo de energía(?: máximo)? aumentado)", low)
        if m:
            add("es_pct", float(m.group(1)))
            continue

        m = re.search(r"(\d+)%\s+(?:increased armour,\s*evasion(?:\s*,)?\s*and\s*energy shield|de armadura,\s*evasión\s*y\s*escudo de energía aumentad[ao]s?)", low)
        if m:
            v = float(m.group(1))
            add("armour_pct", v)
            add("evasion_pct", v)
            add("es_pct", v)
            continue

        m = re.search(r"(\d+)%\s+(?:increased armour(?: and (?:evasion|energy shield))?|de armadura(?: y (?:evasión|escudo de energía))? aumentada)", low)
        if m:
            v = float(m.group(1))
            add("armour_pct", v)
            if "evasion" in low or "evasión" in low:
                add("evasion_pct", v)
            if "energy shield" in low or "escudo de energía" in low or "escudo de energia" in low:
                add("es_pct", v)
            continue

        m = re.search(r"(\d+)%\s+(?:increased evasion(?: rating)?(?: and energy shield)?|de evasión(?: y escudo de energía)? aumentada)", low)
        if m:
            v = float(m.group(1))
            add("evasion_pct", v)
            if "energy shield" in low or "escudo de energía" in low or "escudo de energia" in low:
                add("es_pct", v)
            continue

        m = re.search(r"(?<![\d.,])([+-]?)\s*(\d+)\s+(?:to spirit|de espíritu|al espíritu|de espiritu)\b", low)
        if m:
            add("spirit", _signed(m.group(1), m.group(2)))
            continue

        m = re.search(r"(?<![\d.,])([+-]?)\s*(\d+)%\s+(?:to all elemental resistances|a todas las resistencias elementales|de resistencia elemental)", low)
        if m:
            v = _signed(m.group(1), m.group(2))
            add("all_ele_res", v)
            add("total_ele_res", v * 3.0)
            continue

        # Resistencias dobles (EN: "+22% to Fire and Cold Resistances" / ES: "+22% a las resistencias al fuego y al frío")
        m = re.search(
            r"(?<![\d.,])([+-]?)\s*(\d+)%\s+(?:to (fire|cold|lightning)\s+and\s+(fire|cold|lightning)\s+resistances?|a las resistencias al (fuego|frío|frio|rayo)\s+y\s+al\s+(fuego|frío|frio|rayo))",
            low,
        )
        if m:
            v = _signed(m.group(1), m.group(2))
            e_map = {"fire": "fire", "fuego": "fire", "cold": "cold", "frío": "cold", "frio": "cold", "lightning": "lightning", "rayo": "lightning"}
            e1 = e_map.get((m.group(3) or m.group(5) or "").lower(), "fire")
            e2 = e_map.get((m.group(4) or m.group(6) or "").lower(), "cold")
            add(f"{e1}_res", v)
            add(f"{e2}_res", v)
            add("total_ele_res", v * 2.0)
            continue

        m = re.search(r"(?<![\d.,])([+-]?)\s*(\d+)%\s+(?:to (fire|cold|lightning) resistance|(?:de |a la )?resistencia al (fuego|frío|frio|rayo))", low)
        if m:
            v = _signed(m.group(1), m.group(2))
            elem_raw = (m.group(3) or m.group(4) or "").lower()
            elem_map = {"fire": "fire", "fuego": "fire", "cold": "cold", "frío": "cold", "frio": "cold", "lightning": "lightning", "rayo": "lightning"}
            ek = elem_map.get(elem_raw, "fire")
            add(f"{ek}_res", v)
            add("total_ele_res", v)
            continue

        m = re.search(r"(?<![\d.,])([+-]?)\s*(\d+)%\s+(?:to chaos resistance|(?:de |a la )?resistencia al caos)", low)
        if m:
            add("chaos_res", _signed(m.group(1), m.group(2)))
            continue

        m = re.search(r"(\d+)%\s+(?:increased movement speed|de velocidad de movimiento aumentada|más de velocidad de movimiento)", low)
        if m:
            add("move_speed", float(m.group(1)))
            continue

        m = re.search(r"(\d+)%\s+(?:increased attack speed|de velocidad de ataque aumentada)", low)
        if m:
            add("attack_speed", float(m.group(1)))
            continue

        m = re.search(r"(\d+)%\s+(?:increased cast speed|de velocidad de lanzamiento aumentada)", low)
        if m:
            add("cast_speed", float(m.group(1)))
            continue

        m = re.search(r"(?:\+?(\d+(?:[.,]\d+)?)%\s+to critical hit chance|(\d+(?:[.,]\d+)?)%\s+(?:increased critical (?:hit|strike) chance|de probabilidad de (?:impacto |golpe )?crítico aumentada))", low)
        if m:
            val_s = m.group(1) or m.group(2) or "0"
            add("crit_chance", float(val_s.replace(",", ".")))
            continue

        m = re.search(r"\+?(\d+(?:[.,]\d+)?)%\s+(?:(?:to|increased) critical (?:damage bonus|hit damage|strike multiplier)|(?:de |a la )?bonificación de daño crítico)", low)
        if m:
            add("crit_bonus", float(m.group(1).replace(",", ".")))
            continue

        m = re.search(r"(\d+)%\s+(?:increased physical damage|de daño físico aumentado)", low)
        if m:
            add("phys_pct", float(m.group(1)))
            continue

        m = re.search(r"(\d+)%\s+(?:increased chaos damage|de daño de caos aumentado)", low)
        if m:
            add("chaos_pct", float(m.group(1)))
            continue

        m = re.search(r"(\d+)%\s+(?:increased (?:damage with attacks|attack damage|melee damage|projectile damage)|de daño (?:con ataques|de ataque|cuerpo a cuerpo|de proyectiles) aumentado)", low)
        if m:
            add("attack_dmg_pct", float(m.group(1)))
            continue

        m = re.search(r"(\d+)%\s+(?:increased elemental damage with attacks|de daño elemental con ataques aumentado)", low)
        if m:
            add("spell_or_ele_pct", float(m.group(1)))
            continue

        is_spell_flat = ("to spells" in low or "a los hechizos" in low or "con hechizos" in low)

        m = re.search(r"(?:adds|añade(?: de)?|agrega(?: de)?)\s+(\d+)\s+(?:to|a)\s+(\d+)\s+(?:physical damage|de daño físico)", low)
        if m:
            add("flat_spell_phys" if is_spell_flat else "flat_phys", (float(m.group(1)) + float(m.group(2))) / 2.0)
            continue

        m = re.search(r"(?:adds|añade(?: de)?|agrega(?: de)?)\s+(\d+)\s+(?:to|a)\s+(\d+)\s+(?:chaos damage|de daño de caos)", low)
        if m:
            add("flat_spell_chaos" if is_spell_flat else "flat_chaos", (float(m.group(1)) + float(m.group(2))) / 2.0)
            continue

        m = re.search(r"(?:adds|añade(?: de)?|agrega(?: de)?)\s+(\d+)\s+(?:to|a)\s+(\d+)\s+(?:(cold|fire|lightning) damage|de daño de (frío|frio|fuego|rayo))", low)
        if m:
            avg = (float(m.group(1)) + float(m.group(2))) / 2.0
            er = (m.group(3) or m.group(4) or "").lower()
            ek = {"cold": "cold", "frío": "cold", "frio": "cold", "fire": "fire", "fuego": "fire", "lightning": "lightning", "rayo": "lightning"}.get(er, "cold")
            if is_spell_flat:
                add(f"flat_spell_{ek}", avg)
                add("flat_spell_ele", avg)
            else:
                add(f"flat_{ek}", avg)
                add("flat_ele", avg)
            continue

        m = re.search(r"(\d+)%\s+(?:increased (cold|fire|lightning|spell|elemental) damage|de daño (?:de )?(frío|frio|fuego|rayo|hechizos|elemental) aumentado)", low)
        if m:
            v = float(m.group(1))
            er = (m.group(2) or m.group(3) or "elemental").lower()
            ek = {"frío": "cold", "frio": "cold", "fuego": "fire", "rayo": "lightning", "hechizos": "spell"}.get(er, er)
            add(f"{ek}_pct", v)
            add("spell_or_ele_pct", v)
            continue

        m = re.search(r"\+(\d+)\s+(?:to level of all\s+([a-z ]*?)\s*skills|al nivel de todas las habilidades(?:\s+(?:de\s+)?([a-záéíóú ]+))?)", low)
        if m:
            lvl_v = float(m.group(1))
            kind = (m.group(2) or m.group(3) or "all").strip()
            add("gem_levels", lvl_v)
            if "melee" in kind or "cuerpo a cuerpo" in kind:
                add("melee_gem_levels", lvl_v)
            elif any(x in kind for x in ("spell", "hechizo", "cold", "frío", "fire", "fuego", "lightning", "rayo", "chaos", "caos")):
                add("spell_gem_levels", lvl_v)
            elif "minion" in kind or "esbirro" in kind:
                add("minion_gem_levels", lvl_v)
            elif "projectile" in kind or "proyectil" in kind:
                add("proj_gem_levels", lvl_v)
            continue

        m = re.search(r"(\d+)%\s+(?:increased cooldown recovery|de velocidad de recuperación de enfriamiento aumentada)", low)
        if m:
            add("cdr", float(m.group(1)))
            continue

        m = re.search(r"(?:leeches|roba)\s+(\d+(?:[.,]\d+)?)%\s+of physical (?:attack )?damage as (life|mana)", low)
        if m:
            add(f"{m.group(2)}_leech", float(m.group(1).replace(",", ".")))
            continue

        m = re.search(r"regenerate\s+(\d+(?:[.,]\d+)?)\s+(life|mana)\s+per second", low)
        if m:
            add(f"{m.group(2)}_regen", float(m.group(1).replace(",", ".")))
            continue

        m = re.search(r"\+?(\d+)\s+(?:to accuracy rating|de precisión|a la precisión)", low)
        if m:
            add("accuracy", float(m.group(1)))
            continue

        m = re.search(r"gain\s+(\d+)\s+life\s+per\s+enemy\s+killed", low)
        if m:
            add("life_on_kill", float(m.group(1)))
            continue

        m = re.search(r"(?<![\d.,])([+-]?)\s*(\d+)\s+(?:to all attributes|a todos los atributos|de atributos)\b", low)
        if m:
            v = _signed(m.group(1), m.group(2))
            # Guardar solo en all_attr para no crear consultas imposibles de 4 sufijos ni duplicar en la Forja
            add("all_attr", v)
            continue

        # Atributos dobles (EN: "+15 to Strength and Dexterity")
        m = re.search(
            r"(?<![\d.,])([+-]?)\s*(\d+)\s+(?:to (strength|dexterity|intelligence)\s+and\s+(strength|dexterity|intelligence)|a (fuerza|destreza|inteligencia)\s+y\s+(fuerza|destreza|inteligencia))",
            low,
        )
        if m:
            v = _signed(m.group(1), m.group(2))
            a_map = {"fuerza": "strength", "destreza": "dexterity", "inteligencia": "intelligence"}
            a1 = (m.group(3) or m.group(5) or "").lower()
            a2 = (m.group(4) or m.group(6) or "").lower()
            add(a_map.get(a1, a1), v)
            add(a_map.get(a2, a2), v)
            continue

        m = re.search(r"(?<![\d.,])([+-]?)\s*(\d+)\s+(?:to (strength|dexterity|intelligence)|(?:de |a la )?(fuerza|destreza|inteligencia))\b", low)
        if m:
            ar = (m.group(3) or m.group(4) or "").lower()
            ak = {"fuerza": "strength", "destreza": "dexterity", "inteligencia": "intelligence"}.get(ar, ar)
            if ak:
                add(ak, _signed(m.group(1), m.group(2)))
            continue

        m = re.search(r"(\d+)%\s+(?:increased rarity of items found|de rareza de objetos encontrados aumentada)", low)
        if m:
            is_cond_mf = any(
                kw in low
                for kw in (
                    "when on low life",
                    "while on low life",
                    "on low life",
                    "on full life",
                    "con poca vida",
                    "vida baja",
                    "vida completa",
                    "vida llena",
                    "recently",
                    "recientemente",
                )
            )
            add("rarity_mf_conditional" if is_cond_mf else "rarity_mf", float(m.group(1)))
            continue

        m = re.search(r"(\d+)%\s+(?:chance to impale|de probabilidad de empalar)", low)
        if m:
            add("impale_chance", float(m.group(1)))
            continue

        m = re.search(r"(\d+)%\s+(?:chance to inflict bleeding|chance to bleed|de probabilidad de (?:infligir )?sangrado)", low)
        if m:
            add("bleed_chance", float(m.group(1)))
            continue

        m = re.search(r"(\d+)%\s+(?:chance to poison|de probabilidad de envenenar)", low)
        if m:
            add("poison_chance", float(m.group(1)))
            continue

        m = re.search(r"(\d+)%\s+(?:increased (?:magnitude of )?(?:bleeding|poison|damaging ailments)|de daño de (?:sangrado|veneno) aumentado)", low)
        if m:
            add("ailment_dmg_pct", float(m.group(1)))
            continue

    return st


# ==============================================================================
# 2. PUNTUADOR INTELIGENTE DE OBJETOS CONTRA TUS BUILDS (0 A 100)
# ==============================================================================
def infer_build_archetype(build: BuildGuide) -> str:
    blob = " ".join(
        [
            build.title,
            build.class_name,
            build.ascendancy,
            " ".join(st.name + " " + " ".join(s.main_skill for s in st.skills) for st in build.stages),
        ]
    ).lower()

    if any(k in blob for k in ("bear", "shaman", "druid", "maul", "rampage", "furious slam", "titan", "warrior")):
        return "bear_melee_armour"
    if any(k in blob for k in ("eclipse", "assassin", "shadow", "dagger", "bloodstalker", "blade of night")):
        return "assassin_crit_cold_dagger"
    if any(k in blob for k in ("minion", "sceptre", "infernalist", "skeleton", "arsonist")):
        return "minion_caster"
    if any(k in blob for k in ("stormweaver", "sorceress", "lich", "chronomancer", "spark", "archmage")):
        return "spell_caster"
    if any(k in blob for k in ("deadeye", "ranger", "bow", "crossbow", "mercenary", "witchhunter", "amazon")):
        return "ranged_attack"
    if any(k in blob for k in ("invoker", "monk", "quarterstaff", "tempest flurry")):
        return "monk_quarterstaff"
    return "generic_balanced"


_DEFENSIVE_CONTEXT_RE = re.compile(
    r"resist|resis|mitig|reduc|armour|armor|armadura|defens|defen", re.IGNORECASE
)


_NOISE_NOTE_RE = re.compile(
    r"levelling\s*\+\s*endgame|other builds|check out my|mrronit|\[changelog\]|discord\.gg|youtube\.com|twitch\.tv",
    re.IGNORECASE,
)


def _strip_build_note_noise(text: str) -> str:
    if not text:
        return ""
    kept = [ln for ln in str(text).splitlines() if not _NOISE_NOTE_RE.search(ln)]
    return "\n".join(kept)


def _build_text_fields(build: BuildGuide) -> list[tuple[str, float]]:
    """Campos de la build con peso: habilidades/mecánicas mandan sobre notas sueltas."""
    fields: list[tuple[str, float]] = [
        (build.title, 1.0),
        (build.class_name, 0.6),
        (build.ascendancy, 0.8),
        (" ".join(build.key_mechanics), 1.6),
        (" ".join(build.combo_rotation), 1.0),
    ]
    for stage in build.stages:
        fields.append((stage.name, 0.4))
        fields.append((_strip_build_note_noise(stage.gameplay_notes), 0.6))
        fields.append((_strip_build_note_noise(" ".join(stage.gear_notes)), 0.6))
        fields.append((" ".join(stage.unique_items), 0.5))
        for group in stage.skills:
            fields.append((group.main_skill, 2.0))
            fields.append((" ".join(group.supports), 1.8))
            fields.append((_strip_build_note_noise(group.notes), 0.7))
    return [(str(text or ""), weight) for text, weight in fields]


_COMPILED_DAMAGE_KEYWORDS: list[tuple[str, list[tuple[str, re.Pattern[str], float]]]] = [
    (
        dtype,
        [
            (
                kw,
                re.compile(r"\b" + re.escape(kw) + r"\b", re.IGNORECASE),
                1.7 if any(m in kw for m in ("penetration", "herald", "attunement")) else 1.0,
            )
            for kw in sorted(kws, key=len, reverse=True)
        ],
    )
    for dtype, kws in DAMAGE_TYPE_KEYWORDS.items()
]


def detect_high_value_mods(item: DetailedItem) -> list[str]:
    """Identifica qué 1-4 mods de un ítem raro disparan su valor comercial (estilo PoE Overlay II)."""
    st = item.stats_extracted or {}
    badges: list[str] = []
    gem_lv = max(
        float(st.get("gem_levels", 0) or 0),
        float(st.get("melee_gem_levels", 0) or 0),
        float(st.get("spell_gem_levels", 0) or 0),
        float(st.get("minion_gem_levels", 0) or 0),
        float(st.get("proj_gem_levels", 0) or 0),
    )
    if gem_lv >= 2:
        badges.append(f"💎 +{int(gem_lv)} Nivel Gemas")
    if item.is_boots and float(st.get("move_speed", 0) or 0) >= 25:
        badges.append(f"💎 {int(st['move_speed'])}% Move Speed")
    if float(st.get("spirit", 0) or 0) >= 35:
        badges.append(f"💎 +{int(st['spirit'])} Spirit")
    if float(st.get("crit_bonus", 0) or 0) >= 22:
        badges.append(f"💎 +{int(st['crit_bonus'])}% Crit Bonus")
    if float(st.get("life", 0) or 0) >= 85:
        badges.append(f"💎 +{int(st['life'])} Vida T1")
    if float(st.get("total_ele_res", 0) or 0) >= 70:
        badges.append(f"💎 +{int(st['total_ele_res'])}% Resis Ele.")
    if float(st.get("chaos_res", 0) or 0) >= 20:
        badges.append(f"💎 +{int(st['chaos_res'])}% Res. Caos")
    if float(st.get("all_attr", 0) or 0) >= 18:
        badges.append(f"💎 +{int(st['all_attr'])} Todos Atrib.")
    if item.is_weapon and item.phys_dps >= 200:
        badges.append(f"💎 pDPS {item.phys_dps:.0f}")
    elif item.is_weapon and item.ele_dps >= 200:
        badges.append(f"💎 eDPS {item.ele_dps:.0f}")
    if float(st.get("rarity_mf", 0) or 0) >= 20:
        badges.append(f"💎 +{int(st['rarity_mf'])}% Rareza")
    return badges[:4]


def detect_dont_undersell_warning(item: DetailedItem) -> str:
    """Detecta raros con alto potencial de crafteo/venta para no regalarlos."""
    if item is None or item.unidentified or item.rarity != "Rare":
        return ""
    open_p = int(getattr(item, "open_prefixes", 0) or 0)
    open_s = int(getattr(item, "open_suffixes", 0) or 0)
    open_total = open_p + open_s
    if getattr(item, "has_advanced_mod_info", False):
        seen_slots: set[tuple[str, str, int]] = set()
        high_t = 0
        for af in getattr(item, "affixes", []) or []:
            if af.kind not in ("prefix", "suffix") or af.tier not in (1, 2):
                continue
            sig = (af.kind, af.name or af.text, af.tier)
            if sig in seen_slots:
                continue
            seen_slots.add(sig)
            high_t += 1
        if (high_t >= 2 and open_total >= 1) or high_t >= 3:
            slot_bits: list[str] = []
            if open_p > 0:
                slot_bits.append(f"{open_p} Prefijo{'s' if open_p > 1 else ''}")
            if open_s > 0:
                slot_bits.append(f"{open_s} Sufijo{'s' if open_s > 1 else ''}")
            open_txt = f" + {' y '.join(slot_bits)} libre" if slot_bits else ""
            return f"💎 NO LO REGALES: {high_t} mods T1/T2{open_txt} — alto potencial de crafteo/venta"
        return ""

    hv = detect_high_value_mods(item)
    if len(hv) >= 2 and open_total >= 1:
        return "💎 NO LO REGALES: 2+ mods clave + hueco abierto para craftear (pulsa Ctrl+Alt+C para confirmar Tiers)"
    return ""


def detect_free_gear_upgrades(char: Optional[CharacterState]) -> list[dict[str, str]]:
    """Detecta piezas equipadas no corruptas con <20% de calidad o engarces vacíos/faltantes."""
    if char is None:
        return []
    eq = dict(getattr(char, "equipped_items", {}) or {})
    alerts: list[dict[str, str]] = []
    check_slots = ("weapon", "offhand", "helmet", "chest", "gloves", "boots")
    for slot_key in check_slots:
        entry = eq.get(slot_key)
        if not isinstance(entry, dict):
            continue
        if bool(entry.get("corrupted", False)):
            continue
        slot_lbl = EQUIPMENT_SLOT_LABELS.get(slot_key, slot_key.upper())
        ic_low = str(entry.get("item_class") or "").lower()
        if bool(entry.get("quality_known", False)):
            q_val = int(round(float(entry.get("quality", 0) or 0)))
            if q_val < 20:
                if slot_key in ("weapon", "offhand") and any(k in ic_low for k in ("wand", "sceptre", "staff", "focus")):
                    q_mat = "Arcanist's Etcher"
                elif slot_key in ("weapon", "offhand") and not any(k in ic_low for k in ("shield", "buckler", "quiver")):
                    q_mat = "Blacksmith's Whetstone"
                else:
                    q_mat = "Armourer's Scrap"
                alerts.append({
                    "slot_key": slot_key,
                    "slot_label": slot_lbl,
                    "tag": f"{q_val}% Cal.",
                    "message": f"{slot_lbl}: {q_val}% calidad → aplica {q_mat}",
                })
        if bool(entry.get("sockets_known", False)):
            s_tot = int(round(float(entry.get("sockets_total", 0) or 0)))
            s_fill = int(round(float(entry.get("sockets_filled", 0) or 0)))
            if s_tot > s_fill:
                empty_n = s_tot - s_fill
                alerts.append({
                    "slot_key": slot_key,
                    "slot_label": slot_lbl,
                    "tag": f"{empty_n} Eng. vacío",
                    "message": f"{slot_lbl}: {empty_n} engarce(s) vacío(s) → inserta Runa o Soul Core",
                })
            elif s_tot == 0 and slot_key in ("weapon", "helmet", "chest", "gloves", "boots"):
                alerts.append({
                    "slot_key": slot_key,
                    "slot_label": slot_lbl,
                    "tag": "Sin engarces",
                    "message": f"{slot_lbl}: sin engarces → usa Artificer's Orb para sumar Runas",
                })
    return alerts


def infer_build_damage_types(build: BuildGuide) -> dict[str, float]:
    """Tipos de daño que la build busca, normalizados entre 0 y 1 (regex pre-compiladas)."""
    raw: dict[str, float] = {key: 0.0 for key in DAMAGE_TYPE_KEYWORDS}
    for text, field_weight in _build_text_fields(build):
        low = text.lower()
        if not low:
            continue
        for dtype, compiled_kws in _COMPILED_DAMAGE_KEYWORDS:
            seen_spans: list[tuple[int, int]] = []
            for keyword, pattern, boost in compiled_kws:
                if keyword not in low:
                    continue
                for match in pattern.finditer(low):
                    s_pos, e_pos = match.start(), match.end()
                    if any(s_pos < pe and e_pos > ps for ps, pe in seen_spans):
                        continue
                    context = low[max(0, s_pos - 26): e_pos + 26]
                    if _DEFENSIVE_CONTEXT_RE.search(context):
                        continue  # "Cold Resistance" no es daño buscado
                    seen_spans.append((s_pos, e_pos))
                    raw[dtype] += field_weight * boost

    top = max(raw.values(), default=0.0)
    if top > 0:
        return {
            key: round(min(1.0, value / top), 2)
            for key, value in raw.items()
            if value / top >= 0.18
        }

    # Sin texto ofensivo explícito, usamos solo la pista del arquetipo como último recurso.
    arch = infer_build_archetype(build)
    if arch == "bear_melee_armour":
        return {"physical": 1.0}
    if arch == "assassin_crit_cold_dagger":
        return {"cold": 1.0, "physical": 0.6}
    return {}


def format_build_damage_types(types: dict[str, float]) -> str:
    if not types:
        return "Tipo de daño no definido en la build"
    ordered = sorted(types.items(), key=lambda item: item[1], reverse=True)
    return " / ".join(
        f"{DAMAGE_TYPE_EMOJI.get(key, '•')} {DAMAGE_TYPE_LABELS.get(key, key.title())} {int(round(weight * 100))}%"
        for key, weight in ordered
    )


def score_item_for_build(
    item: DetailedItem,
    build: BuildGuide,
    char_level: int = 35,
    damage_types_override: Optional[dict[str, float]] = None,
) -> BuildFitScore:
    if damage_types_override and any(k != "custom" for k in damage_types_override):
        dmg_types = {k: float(v) for k, v in damage_types_override.items() if k != "custom" and float(v) > 0}
    else:
        dmg_types = infer_build_damage_types(build)
    if item.unidentified:
        return BuildFitScore(
            build_id=build.id,
            build_title=build.title,
            character_name=build.assigned_character,
            score=0,
            tier="Sin Identificar",
            pros=["Identifica el objeto con un Scroll of Wisdom / Hooded One para evaluar sus rolls."],
            damage_types=dmg_types,
        )

    arch = infer_build_archetype(build)
    st = item.stats_extracted
    points = 0.0
    pros: list[str] = []
    warnings: list[str] = []
    focus_types = {key for key, weight in dmg_types.items() if weight >= 0.5}
    focus_text = format_build_damage_types(dmg_types)
    wants_phys = ("physical" in focus_types) or (not focus_types)
    wants_ele = any(k in focus_types for k in ("fire", "cold", "lightning"))
    wants_chaos = ("chaos" in focus_types)
    aligned_points = 0.0
    off_build_points = 0.0

    # Si es un Único listado explícitamente en la build, es acierto directo
    build_uniques_low = {u.lower() for u in build.all_unique_items()}
    if item.rarity.lower() in ("unique", "único") and item.name.lower() in build_uniques_low:
        return BuildFitScore(
            build_id=build.id,
            build_title=build.title,
            character_name=build.assigned_character,
            score=96,
            tier="S+ (Único de tu Build)",
            score_float=96.0,
            pros=[f"🎯 ¡'{item.name}' está recomendado directamente en '{build.title}'!"],
            damage_types=dmg_types,
        )

    # Alineación ofensiva: solo suma el daño que la build busca y penaliza el daño irrelevante.
    # En armas con DPS calculado, los mods locales de daño ya están integrados en phys_dps/ele_dps/chaos_dps.
    skip_local_wep_mods = bool(item.is_weapon and item.total_dps > 0)
    if not skip_local_wep_mods:
        for dtype in ("fire", "cold", "lightning"):
            flat = float(st.get(f"flat_{dtype}", 0.0))
            pct = float(st.get(f"{dtype}_pct", 0.0))
            value = flat + pct
            if value <= 0:
                continue
            label = DAMAGE_TYPE_LABELS[dtype]
            weight = dmg_types.get(dtype, 0.0)
            magnitude = min(14.0, flat * 0.22 + pct * 0.16)
            if weight >= 0.5:
                aligned_points += magnitude * (0.6 + 0.4 * weight)
                pros.append(
                    f"✓ {DAMAGE_TYPE_EMOJI[dtype]} {label} alineado con la build "
                    f"({int(round(weight * 100))}% de prioridad)"
                )
            elif dmg_types:
                off_build_points += magnitude
                warnings.insert(0, f"⚠️ +{int(round(value))} {label} no escala con esta build (busca {focus_text})")

        chaos_flat = float(st.get("flat_chaos", 0.0))
        chaos_pct = float(st.get("chaos_pct", 0.0))
        if (chaos_flat + chaos_pct) > 0:
            c_mag = min(12.0, chaos_flat * 0.22 + chaos_pct * 0.16)
            if wants_chaos:
                aligned_points += c_mag
                pros.append("✓ ☠️ Caos/Veneno alineado con la build")
            elif dmg_types:
                off_build_points += c_mag * 0.6

        generic_ele = float(st.get("flat_ele", 0.0)) + float(st.get("spell_or_ele_pct", 0.0))
        if generic_ele > 0 and wants_ele:
            aligned_points += min(8.0, generic_ele * 0.12)

        phys_value = float(st.get("flat_phys", 0.0)) + float(st.get("phys_pct", 0.0))
        if phys_value > 0 and "physical" in focus_types:
            aligned_points += min(12.0, float(st.get("flat_phys", 0.0)) * 0.28 + float(st.get("phys_pct", 0.0)) * 0.12)
            pros.append("✓ ⚔️ Físico alineado con la build")
    else:
        # En armas, mantener solo modificadores porcentuales de daño elemental/hechizo globales si aplica
        for dtype in ("fire", "cold", "lightning"):
            pct = float(st.get(f"{dtype}_pct", 0.0))
            if pct <= 0:
                continue
            label = DAMAGE_TYPE_LABELS[dtype]
            weight = dmg_types.get(dtype, 0.0)
            magnitude = min(14.0, pct * 0.16)
            if weight >= 0.5:
                aligned_points += magnitude * (0.6 + 0.4 * weight)
                pros.append(
                    f"✓ {DAMAGE_TYPE_EMOJI[dtype]} {label} alineado con la build "
                    f"({int(round(weight * 100))}% de prioridad)"
                )
            elif dmg_types:
                off_build_points += magnitude
                warnings.insert(0, f"⚠️ +{int(round(pct))}% {label} no escala con esta build (busca {focus_text})")
        chaos_pct = float(st.get("chaos_pct", 0.0))
        if chaos_pct > 0:
            c_mag = min(12.0, chaos_pct * 0.16)
            if wants_chaos:
                aligned_points += c_mag
                pros.append("✓ ☠️ Caos/Veneno alineado con la build")
            elif dmg_types:
                off_build_points += c_mag * 0.6

    if aligned_points:
        points += min(16.0, aligned_points)
    if off_build_points:
        points -= min(14.0, off_build_points * OFF_BUILD_DAMAGE_PENALTY)

    # 1. Evaluación de ARMAS según arquetipo y tipo de daño real buscado
    if item.is_weapon:
        ic_low = item.item_class.lower()
        bt_low = item.base_type.lower()

        def _compute_effective_dps(expected_ref: float) -> tuple[float, float]:
            """Devuelve (effective_dps, ele_penalty_points)."""
            if wants_phys and not wants_ele:
                eff = item.phys_dps + (item.chaos_dps if wants_chaos else item.chaos_dps * 0.25) + item.ele_dps * 0.12
                pen = 0.0
                if item.ele_dps > 15.0 and item.ele_dps >= max(10.0, item.phys_dps * 0.6):
                    pen = min(18.0, (item.ele_dps / max(expected_ref, 40.0)) * 18.0)
                    warnings.insert(
                        0,
                        f"⚠️ Arma orientada a daño Elemental ({item.ele_dps} eDPS); tu build prioriza Físico.",
                    )
                return eff, pen
            if wants_ele and not wants_phys:
                eff = item.ele_dps + item.phys_dps * 0.35 + (item.chaos_dps if wants_chaos else 0.0)
                return eff, 0.0
            return item.total_dps, 0.0

        if arch == "assassin_crit_cold_dagger":
            if ic_low == "daggers" or "dagger" in bt_low:
                points += 20
                if "crescent" in bt_low and "cold" in focus_types:
                    points += 14
                    pros.append("✓ Base ideal: Crescent Dagger (conversión a Cold para Herald of Ice)")
                elif "cold" not in focus_types and any(w in bt_low for w in ("bloodletting", "parrying", "skinning", "flaying", "moon", "impaling", "kris", "dirk")):
                    points += 6
                    pros.append(f"✓ Buena base de Daga física: {item.base_type}")
                else:
                    pros.append("✓ Tipo de arma correcto: Dagger")
            elif ic_low in ("claws", "one hand swords", "spears"):
                points += 4
                warnings.append("⚠️ Esta build prioriza Daggers.")
            else:
                return BuildFitScore(
                    build.id,
                    build.title,
                    build.assigned_character,
                    8,
                    "Descartar",
                    score_float=8.0,
                    warnings=[f"Arma incompatible ({item.item_class or item.base_type}) para Shadow Daggers."],
                    damage_types=dmg_types,
                )

            # Escalar DPS EFECTIVO respecto al nivel esperado (no premiar eDPS si busca físico)
            expected_dps = max(35.0, char_level * 3.2)
            eff_dps, ele_pen = _compute_effective_dps(expected_dps)
            dps_ratio = min(1.5, eff_dps / expected_dps)
            points += dps_ratio * 32.0 - ele_pen
            if item.total_dps > 0:
                if wants_phys and not wants_ele:
                    ele_note = f" / Ele: {item.ele_dps} fuera de build" if item.ele_dps > 0 else ""
                    pros.append(f"• DPS Físico del arma: {item.phys_dps}{ele_note}")
                else:
                    pros.append(f"• DPS Total del arma: {item.total_dps} (Fís: {item.phys_dps} / Ele: {item.ele_dps})")

            if item.weapon_crit >= 9.0 or st.get("crit_chance", 0) >= 15:
                points += 14
                pros.append(f"✓ Buen Crítico en arma ({item.weapon_crit or st.get('crit_chance')}%)")
            if st.get("crit_bonus", 0) > 0:
                points += min(14, st["crit_bonus"] * 0.5)
                pros.append(f"✓ +{int(st['crit_bonus'])}% Critical Damage Bonus")
            if st.get("attack_speed", 0) > 0:
                points += min(14, st["attack_speed"] * 0.8)
                pros.append(f"✓ +{int(st['attack_speed'])}% Attack Speed")
            if "cold" in focus_types and (st.get("flat_cold", 0) > 0 or st.get("cold_pct", 0) > 0):
                points += 12
                pros.append("✓ Daño de Frío (sinergia con shatters y Herald of Ice)")
            if wants_phys and item.phys_dps >= expected_dps * 0.9:
                points += 6
            if st.get("melee_gem_levels", 0) > 0 or st.get("gem_levels", 0) > 0:
                gl_v = float(st.get("gem_levels") or st.get("melee_gem_levels") or 1.0)
                points += gl_v * 11
                pros.append(f"✓ +{int(gl_v)} Nivel de Gemas")
            ail_syn = (
                st.get("impale_chance", 0) * 0.2
                + st.get("bleed_chance", 0) * 0.2
                + st.get("poison_chance", 0) * 0.2
                + st.get("ailment_dmg_pct", 0) * 0.25
            )
            if ail_syn > 0:
                points += min(10.0, ail_syn)
                pros.append("✓ Sinergia Impale/Sangrado/Veneno")

        elif arch == "bear_melee_armour":
            valid_bear_weapons = {
                "two hand maces", "one hand maces", "talismans", "staves", "quarterstaves", "two hand axes", "sceptres"
            }
            if ic_low in valid_bear_weapons or any(w in bt_low for w in ("mace", "maul", "talisman", "club", "hammer")):
                points += 18
                pros.append(f"✓ Arma compatible con Bear Druid ({item.item_class or item.base_type})")
            else:
                return BuildFitScore(
                    build.id, build.title, build.assigned_character, 10, "Descartar",
                    score_float=10.0,
                    warnings=[f"Arma ({item.item_class or item.base_type}) no usada por Bear Druid."],
                    damage_types=dmg_types,
                )

            expected_pdps = max(45.0, char_level * 4.0)
            eff_dps, ele_pen = _compute_effective_dps(expected_pdps)
            dps_ratio = min(1.5, eff_dps / expected_pdps)
            points += dps_ratio * 32.0 - ele_pen
            if item.total_dps > 0:
                pros.append(f"• DPS Físico: {item.phys_dps} (Total: {item.total_dps})")

            if st.get("melee_gem_levels", 0) > 0:
                points += st["melee_gem_levels"] * 14
                pros.append(f"✓ +{int(st['melee_gem_levels'])} to Level of all Melee Skills (¡Top stat!)")
            if st.get("attack_speed", 0) > 0:
                points += min(14, st["attack_speed"] * 0.8)
                pros.append(f"✓ +{int(st['attack_speed'])}% Attack Speed (combos Maul -> Slam más fluidos)")
            if st.get("strength", 0) + st.get("all_attr", 0) >= 15:
                eff_str = st.get("strength", 0) + st.get("all_attr", 0)
                points += min(10, eff_str * 0.3)
                pros.append(f"✓ +{int(eff_str)} Strength")

        else:
            # Arma genérica / Caster / Minion / Ranged / Monk respetando tipo de daño y stats clave
            expected_g = max(40.0, char_level * 3.5)
            eff_dps, ele_pen = _compute_effective_dps(expected_g)
            is_caster_wep = ic_low in ("wands", "sceptres", "staves") or arch in ("spell_caster", "minion_caster")
            if is_caster_wep:
                if st.get("spirit", 0) > 0:
                    points += min(28.0, st["spirit"] * 0.32)
                    pros.append(f"✓ +{int(st['spirit'])} Spirit")
                if st.get("cast_speed", 0) > 0:
                    points += min(20.0, st["cast_speed"] * 0.9)
                    pros.append(f"✓ +{int(st['cast_speed'])}% Cast Speed")
                if st.get("mana", 0) > 0:
                    points += min(14.0, st["mana"] * 0.14)
                    pros.append(f"✓ +{int(st['mana'])} Maximum Mana")
                if st.get("spell_or_ele_pct", 0) > 0:
                    points += min(18.0, st["spell_or_ele_pct"] * 0.25)
                    pros.append(f"✓ +{int(st['spell_or_ele_pct'])}% Spell/Elemental Damage")
                if st.get("crit_chance", 0) > 0 or st.get("crit_bonus", 0) > 0:
                    points += min(14.0, st.get("crit_chance", 0) * 0.4 + st.get("crit_bonus", 0) * 0.45)
                    pros.append("✓ Crítico para Hechizos")
                gem_c = float(st.get("spell_gem_levels", 0) or st.get("minion_gem_levels", 0) or st.get("gem_levels", 0))
                if gem_c > 0:
                    points += min(32.0, gem_c * 14.0)
                    pros.append(f"✓ +{int(gem_c)} Nivel de Gemas")
            else:
                if eff_dps > 0 or item.total_dps > 0:
                    points += min(45.0, (eff_dps / expected_g) * 35.0) - ele_pen
                    if wants_phys and not wants_ele:
                        pros.append(f"• DPS Físico: {item.phys_dps} (Ele: {item.ele_dps})")
                    else:
                        pros.append(f"• DPS Total: {item.total_dps}")
                if st.get("attack_speed", 0) > 0:
                    points += min(14.0, st["attack_speed"] * 0.8)
                    pros.append(f"✓ +{int(st['attack_speed'])}% Attack Speed")
                if st.get("crit_chance", 0) > 0 or st.get("crit_bonus", 0) > 0:
                    points += min(14.0, st.get("crit_chance", 0) * 0.4 + st.get("crit_bonus", 0) * 0.45)
                    pros.append("✓ Crítico en arma")
                gem_a = float(st.get("proj_gem_levels", 0) or st.get("melee_gem_levels", 0) or st.get("gem_levels", 0))
                if gem_a > 0:
                    points += gem_a * 14.0
                    pros.append(f"✓ +{int(gem_a)} Nivel de Gemas")

    # 2. Evaluación de ARMADURAS, JOYERÍA Y BOTAS
    else:
        # Vida máxima
        life = st.get("life", 0)
        if life > 0:
            points += min(26.0, (life / max(45.0, char_level * 1.6)) * 22.0)
            pros.append(f"✓ +{int(life)} Maximum Life")

        # Energy Shield plano (en armaduras con ES total de cabecera ya está contado allí)
        es_flat = st.get("es_flat", 0)
        if es_flat > 0 and item.energy_shield <= 0:
            points += min(14.0, es_flat * 0.25)
            pros.append(f"✓ +{int(es_flat)} Maximum Energy Shield")

        # Resistencias Elementales y Caos
        ele_res = st.get("total_ele_res", 0)
        if ele_res > 0:
            points += min(28.0, ele_res * 0.42)
            pros.append(f"✓ +{int(ele_res)}% Resistencias Elementales totales")

        chaos_res = st.get("chaos_res", 0)
        if chaos_res > 0:
            points += min(14.0, chaos_res * 0.6)
            pros.append(f"✓ +{int(chaos_res)}% Chaos Resistance")

        # Botas: Velocidad de movimiento es crítica en PoE 2
        ms = st.get("move_speed", 0)
        if item.is_boots:
            if ms >= 25:
                points += 26
                pros.append(f"✓ +{int(ms)}% Movement Speed (Excelente en botas)")
            elif ms >= 15:
                points += 17
                pros.append(f"✓ +{int(ms)}% Movement Speed")
            elif ms > 0:
                points += 10
                pros.append(f"• +{int(ms)}% Movement Speed")
            else:
                if item.rarity.lower() in ("unique", "único"):
                    points -= 6
                    warnings.append("⚠️ Botas únicas sin Movement Speed (pueden compensarlo por su efecto/MF).")
                else:
                    points -= 12
                    warnings.append("⚠️ Botas sin Movement Speed (muy lento para limpiar mapas).")

        # Rareza de objetos (Magic Find / Item Rarity)
        rarity_mf = st.get("rarity_mf", 0)
        if rarity_mf > 0:
            points += min(10.0, rarity_mf * 0.16)
            pros.append(f"✓ +{int(rarity_mf)}% Item Rarity")

        # Spirit en Amuleto / Pecho
        if st.get("spirit", 0) > 0:
            points += min(18.0, st["spirit"] * 0.45)
            pros.append(f"✓ +{int(st['spirit'])} Spirit")

        # Atributos generales / utilidad
        if st.get("all_attr", 0) > 0:
            points += min(12.0, st["all_attr"] * 0.5)
            pros.append(f"✓ +{int(st['all_attr'])} All Attributes")
        if st.get("life_leech", 0) > 0 or st.get("life_regen", 0) >= 8:
            points += 6
            pros.append("✓ Buen sustain de Vida")
        if st.get("attack_dmg_pct", 0) > 0 and (wants_phys or arch in ("assassin_crit_cold_dagger", "bear_melee_armour", "ranged_attack", "monk_quarterstaff")):
            points += min(10.0, st["attack_dmg_pct"] * 0.3)

        # Defensas específicas por build
        if arch == "bear_melee_armour":
            if item.armour > 0:
                points += min(18.0, (item.armour / max(60.0, char_level * 4.0)) * 14.0)
                pros.append(f"✓ Base de Armour ({item.armour}) ideal para Bear Tank")
            elif item.item_class.lower() in ARMOUR_CLASSES and item.armour == 0:
                points -= 8
                warnings.append("⚠️ Pieza sin Armour (Bear Druid escala mitigación con Armour).")

            if st.get("strength", 0) > 0:
                points += min(12.0, st["strength"] * 0.38)
                pros.append(f"✓ +{int(st['strength'])} Strength (+Vida y requisitos)")
            if st.get("melee_gem_levels", 0) > 0:
                points += st["melee_gem_levels"] * 13
                pros.append(f"✓ +{int(st['melee_gem_levels'])} Nivel de Gemas Melee")
            if st.get("flat_phys", 0) > 0 or st.get("attack_speed", 0) > 0:
                points += 10
                pros.append("✓ Daño físico / Velocidad de ataque en guantes o joyería")

        elif arch == "assassin_crit_cold_dagger":
            if item.armour > 0 and item.energy_shield > 0:
                points += 15
                pros.append(f"✓ Defensa híbrida Armour ({item.armour}) + ES ({item.energy_shield})")
            elif item.evasion > 0 and item.energy_shield > 0:
                points += 14
                pros.append(f"✓ Defensa híbrida Evasión ({item.evasion}) + ES ({item.energy_shield})")
            elif item.energy_shield > 0 or item.evasion > 0 or item.armour >= 200:
                points += 9
            if st.get("crit_chance", 0) > 0 or st.get("crit_bonus", 0) > 0:
                points += 14
                pros.append("✓ Estadísticas de Crítico (clave para Assassin/Infiltrator)")
            if st.get("cdr", 0) > 0:
                points += 14
                pros.append(f"✓ +{int(st['cdr'])}% Cooldown Recovery")
            has_aligned_flat = (
                ("cold" in focus_types and st.get("flat_cold", 0) > 0)
                or (wants_phys and st.get("flat_phys", 0) > 0)
                or (wants_chaos and st.get("flat_chaos", 0) > 0)
                or st.get("attack_speed", 0) > 0
            )
            if has_aligned_flat:
                points += 11
                pros.append("✓ Daño añadido alineado / Velocidad de ataque para tus dagas")
            if st.get("dexterity", 0) > 0 or st.get("intelligence", 0) > 0 or st.get("strength", 0) >= 15:
                points += 7
            if st.get("melee_gem_levels", 0) > 0:
                points += st["melee_gem_levels"] * 12
                pros.append(f"✓ +{int(st['melee_gem_levels'])} Nivel de Gemas Melee")
            ail_syn = (
                st.get("impale_chance", 0) * 0.2
                + st.get("bleed_chance", 0) * 0.2
                + st.get("poison_chance", 0) * 0.2
                + st.get("ailment_dmg_pct", 0) * 0.25
            )
            if ail_syn > 0:
                points += min(10.0, ail_syn)
                pros.append("✓ Sinergia Impale/Sangrado/Veneno")

    final_float = round(max(0.0, min(100.0, points)), 1)
    final_score = int(round(final_float))
    tier = _score_to_tier(final_score)
    if not pros and final_score < 35:
        warnings.append("Pocos modificadores sinérgicos con esta build.")

    return BuildFitScore(
        build_id=build.id,
        build_title=build.title,
        character_name=build.assigned_character,
        score=final_score,
        tier=tier,
        score_float=final_float,
        pros=pros[:6],
        warnings=warnings[:3],
        damage_types=dmg_types,
    )


def _score_to_tier(score: int) -> str:
    if score >= 82:
        return "S+ (Excelente)"
    if score >= 66:
        return "A (Muy Bueno)"
    if score >= 48:
        return "B (Útil / Transición)"
    if score >= 30:
        return "C (Flojo)"
    return "Descartar"


def evaluate_item_across_builds(
    item: DetailedItem,
    active_build: Optional[BuildGuide],
    all_builds: list[BuildGuide],
    char_level: int = 35,
    active_char: Optional[CharacterState] = None,
    damage_types_override: Optional[dict[str, float]] = None,
) -> ItemEvaluationReport:
    active_fit = (
        score_item_for_build(
            item, active_build, char_level, damage_types_override=damage_types_override
        )
        if active_build
        else None
    )
    if active_fit and active_fit.score_float == 0.0 and active_fit.score > 0:
        active_fit.score_float = float(active_fit.score)

    alt_fits: list[BuildFitScore] = []
    for b in all_builds:
        if active_build and b.id == active_build.id:
            continue
        alt_fits.append(score_item_for_build(item, b, char_level))
    alt_fits.sort(key=lambda f: f.score, reverse=True)
    best_alt = alt_fits[0] if (alt_fits and alt_fits[0].score >= 65) else None

    slot_comp: Optional[SlotUpgradeComparison] = None
    if active_char is not None and active_fit is not None and not item.unidentified:
        slot_comp = compare_item_against_inventory(
            item=item,
            new_score=active_fit.score_float,
            char=active_char,
            damage_types=active_fit.damage_types,
        )

    market_worthy, market_reason = _check_universal_market_value(item)
    return ItemEvaluationReport(
        item=item,
        active_fit=active_fit,
        best_alt_fit=best_alt,
        market_worthy=market_worthy,
        market_reason=market_reason,
        slot_comparison=slot_comp,
    )


# ==============================================================================
# 3. COMPARADOR DE MEJORA DIRECTA POR RANURA DE EQUIPO (ESTILO ¡MEJORA +X%!)
# ==============================================================================
EQUIPMENT_SLOT_LABELS: dict[str, str] = {
    "weapon": "ARMA PRINCIPAL",
    "offhand": "MANO SECUNDARIA",
    "helmet": "CASCO",
    "chest": "PECHO",
    "gloves": "GUANTES",
    "boots": "BOTAS",
    "amulet": "AMULETO",
    "ring1": "ANILLO 1",
    "ring2": "ANILLO 2",
    "belt": "CINTURÓN",
}


def infer_equipment_slot_family(item: DetailedItem) -> str:
    """Devuelve la familia de ranura ('ring', 'amulet', 'belt', 'boots', 'gloves', 'helmet', 'chest', 'offhand', 'weapon') o ''."""
    cls_low = SPANISH_CLASS_TO_ENGLISH.get(item.item_class.lower(), item.item_class.lower())
    if not cls_low:
        cls_low = _infer_item_class_from_title(f"{item.name} {item.base_type}")

    if cls_low == "rings":
        return "ring"
    if cls_low == "amulets":
        return "amulet"
    if cls_low == "belts":
        return "belt"
    if cls_low == "boots" or item.is_boots:
        return "boots"
    if cls_low == "gloves":
        return "gloves"
    if cls_low == "helmets":
        return "helmet"
    if cls_low == "body armours":
        return "chest"
    if cls_low in ("shields", "tower shields", "crest shields", "targes", "bucklers", "foci", "quivers"):
        return "offhand"
    if cls_low in WEAPON_CLASSES or item.is_weapon:
        return "weapon"
    return ""


def make_item_fingerprint(item: DetailedItem) -> str:
    """Huella estable para no repetir alertas sobre el mismo objeto al pasar el ratón."""
    st_part = ",".join(f"{k}:{round(v,1)}" for k, v in sorted(item.stats_extracted.items()))
    return f"{item.name.lower()}|{item.base_type.lower()}|{item.total_dps}|{item.armour}|{st_part}"


DAMAGE_STAT_TYPES: dict[str, str] = {
    "flat_fire": "fire",
    "fire_pct": "fire",
    "flat_cold": "cold",
    "cold_pct": "cold",
    "flat_lightning": "lightning",
    "lightning_pct": "lightning",
    "flat_ele": "elemental",
    "spell_or_ele_pct": "elemental",
    "flat_phys": "physical",
    "phys_pct": "physical",
    "flat_chaos": "chaos",
    "chaos_pct": "chaos",
    "impale_chance": "physical",
    "bleed_chance": "physical",
    "poison_chance": "chaos",
    "ailment_dmg_pct": "physical",
}

UNIVERSAL_RELEVANT_STATS = {
    "life", "mana", "spirit", "es_flat", "all_attr", "strength", "dexterity", "intelligence",
    "all_ele_res", "total_ele_res", "fire_res", "cold_res", "lightning_res", "chaos_res",
    "move_speed", "attack_speed", "cast_speed", "cdr", "crit_chance", "crit_bonus",
    "gem_levels", "melee_gem_levels", "spell_gem_levels", "minion_gem_levels", "proj_gem_levels",
    "life_leech", "life_regen", "accuracy", "rarity_mf",
}


def detailed_item_from_serialized(entry: dict[str, Any]) -> DetailedItem:
    stats = dict(entry.get("stats") or {})
    for k, v in dict(entry.get("damage_stats") or {}).items():
        if k not in stats:
            stats[k] = v
    return DetailedItem(
        item_class=str(entry.get("item_class") or ""),
        trade_category=str(entry.get("trade_category") or ""),
        rarity=str(entry.get("rarity") or "Rare"),
        name=str(entry.get("name") or ""),
        base_type=str(entry.get("base_type") or ""),
        armour=int(float(entry.get("armour", 0.0) or 0.0)),
        evasion=int(float(entry.get("evasion", 0.0) or 0.0)),
        energy_shield=int(float(entry.get("energy_shield", 0.0) or 0.0)),
        phys_dps=float(entry.get("phys_dps", 0.0) or 0.0),
        ele_dps=float(entry.get("ele_dps", 0.0) or 0.0),
        chaos_dps=float(entry.get("chaos_dps", 0.0) or 0.0),
        total_dps=float(entry.get("total_dps", 0.0) or 0.0),
        aps=float(entry.get("aps", 0.0) or 0.0),
        weapon_crit=float(entry.get("weapon_crit", 0.0) or 0.0),
        stats_extracted=stats,
        corrupted=bool(entry.get("corrupted", False)),
        quality=int(entry.get("quality", 0) or 0),
        quality_known=bool(entry.get("quality_known", False)),
        sockets_total=int(entry.get("sockets_total", 0) or 0),
        sockets_filled=int(entry.get("sockets_filled", 0) or 0),
        sockets_known=bool(entry.get("sockets_known", False)),
    )


def serialize_equipped_item(item: DetailedItem, score: float) -> dict[str, Any]:
    """Guarda la base F10 con suficiente detalle para comparar daño por tipo."""
    return {
        "item_class": item.item_class,
        "trade_category": item.trade_category,
        "slot_family": infer_equipment_slot_family(item),
        "name": item.name,
        "base_type": item.base_type,
        "rarity": item.rarity,
        "corrupted": bool(item.corrupted),
        "quality": int(getattr(item, "quality", 0) or 0),
        "quality_known": bool(getattr(item, "quality_known", False)),
        "sockets_total": int(getattr(item, "sockets_total", 0) or 0),
        "sockets_filled": int(getattr(item, "sockets_filled", 0) or 0),
        "sockets_known": bool(getattr(item, "sockets_known", False)),
        "score": round(float(score), 1),
        "total_dps": item.total_dps,
        "phys_dps": item.phys_dps,
        "ele_dps": item.ele_dps,
        "chaos_dps": item.chaos_dps,
        "aps": item.aps,
        "weapon_crit": item.weapon_crit,
        "armour": item.armour,
        "evasion": item.evasion,
        "energy_shield": item.energy_shield,
        "stats": dict(item.stats_extracted),
        "damage_stats": {
            key: value for key, value in item.stats_extracted.items()
            if key in DAMAGE_STAT_TYPES and value > 0
        },
        "fingerprint": make_item_fingerprint(item),
    }


def _choose_target_slot_key(
    family: str,
    char: CharacterState,
    item_fp: str = "",
    for_equip: bool = False,
    item_class: str = "",
) -> str:
    if not family:
        return ""
    if family == "weapon" and for_equip and item_class.lower() in ONE_HAND_WEAPON_CLASSES:
        w1 = char.equipped_items.get("weapon")
        oh = char.equipped_items.get("offhand")
        if item_fp and w1 and w1.get("fingerprint") == item_fp:
            return "weapon"
        if item_fp and oh and oh.get("fingerprint") == item_fp:
            return "offhand"
        if not w1:
            return "weapon"
        if not oh:
            return "offhand"
        if str(oh.get("slot_family") or "") == "weapon":
            s1 = float(w1.get("score", 0.0) or 0.0)
            s2 = float(oh.get("score", 0.0) or 0.0)
            return "weapon" if s1 <= s2 else "offhand"
        return "weapon"
    if family != "ring":
        return family

    r1 = char.equipped_items.get("ring1")
    r2 = char.equipped_items.get("ring2")
    if item_fp and r1 and r1.get("fingerprint") == item_fp:
        return "ring1"
    if item_fp and r2 and r2.get("fingerprint") == item_fp:
        return "ring2"
    if for_equip:
        if not r1:
            return "ring1"
        if not r2:
            return "ring2"
    else:
        # Al comparar: si solo hay 1 anillo registrado, comparar contra ese para mostrar diffs reales
        if r1 and not r2:
            return "ring1"
        if r2 and not r1:
            return "ring2"
        if not r1 and not r2:
            return "ring1"
    s1 = float(r1.get("score", 0.0))
    s2 = float(r2.get("score", 0.0))
    return "ring1" if s1 <= s2 else "ring2"


def equip_item_in_character_slot(
    char: CharacterState,
    item: DetailedItem,
    score: float,
    preferred_slot_key: str = "",
) -> str:
    """Guarda el objeto como equipado en la ranura correspondiente del personaje y devuelve la etiqueta ('ANILLO 1', etc.)."""
    family = infer_equipment_slot_family(item)
    fp = make_item_fingerprint(item)
    norm_cls = SPANISH_CLASS_TO_ENGLISH.get(item.item_class.lower(), item.item_class.lower())
    if not norm_cls:
        norm_cls = _infer_item_class_from_title(f"{item.name} {item.base_type}")
    slot_key = preferred_slot_key or _choose_target_slot_key(
        family, char, item_fp=fp, for_equip=True, item_class=norm_cls
    )
    if not slot_key:
        return ""
    char.equipped_items[slot_key] = serialize_equipped_item(item, score)
    # Al equipar un arma de 2 manos en principal, limpiar offhand si guarda arma/escudo/foco (mantener carcaj para arcos)
    if slot_key == "weapon" and family == "weapon" and norm_cls and norm_cls not in ONE_HAND_WEAPON_CLASSES:
        oh = char.equipped_items.get("offhand")
        if isinstance(oh, dict):
            oh_cls = str(oh.get("item_class") or "").strip().lower()
            if not (norm_cls == "bows" and oh_cls == "quivers"):
                char.equipped_items.pop("offhand", None)
    return EQUIPMENT_SLOT_LABELS.get(slot_key, slot_key.upper())


def reevaluate_character_equipped_items(
    char: CharacterState,
    build: Optional[BuildGuide],
    damage_types_override: Optional[dict[str, float]] = None,
    remove_exact_duplicates: bool = True,
) -> tuple[int, list[str]]:
    """Recalcula los scores del equipo guardado y elimina copias exactas duplicadas (dual-wield/anillos)."""
    notes: list[str] = []
    if remove_exact_duplicates:
        for primary_k, secondary_k in (("weapon", "offhand"), ("ring1", "ring2")):
            e1 = char.equipped_items.get(primary_k)
            e2 = char.equipped_items.get(secondary_k)
            if not e1 or not e2:
                continue
            fp1 = str(e1.get("fingerprint") or "").strip()
            fp2 = str(e2.get("fingerprint") or "").strip()
            if fp1 and fp1 == fp2:
                dup_name = str(e2.get("name") or e2.get("base_type") or secondary_k)
                del char.equipped_items[secondary_k]
                lbl = EQUIPMENT_SLOT_LABELS.get(secondary_k, secondary_k.upper())
                notes.append(f"Eliminada copia duplicada en {lbl} ({dup_name}).")

    updated = 0
    if build is not None:
        for sk, entry in list(char.equipped_items.items()):
            if not isinstance(entry, dict):
                continue
            item = detailed_item_from_serialized(entry)
            fit = score_item_for_build(
                item,
                build,
                char_level=char.level,
                damage_types_override=damage_types_override,
            )
            entry["score"] = fit.score_float
            updated += 1
    return updated, notes


def _compare_item_against_slot(
    item: DetailedItem,
    new_score: float,
    char: CharacterState,
    damage_types: Optional[dict[str, float]] = None,
    *,
    slot_key_override: str = "",
) -> Optional[SlotUpgradeComparison]:
    """
    Compara contra la base real fijada con F10 y contra el daño que busca la build.
    Sin base registrada NO se puede afirmar que sea mejora (antes se comparaba con nada).
    """
    dmg_types = dict(damage_types or {})
    focus_types = {key for key, weight in dmg_types.items() if weight >= 0.5}
    focus_text = format_build_damage_types(dmg_types)
    elemental_focus = {k for k in ("fire", "cold", "lightning") if k in focus_types}

    def _f(value: Any) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0

    family = infer_equipment_slot_family(item)
    if not family:
        return None

    fp = make_item_fingerprint(item)
    slot_key = slot_key_override or _choose_target_slot_key(family, char, item_fp=fp)
    slot_label = EQUIPMENT_SLOT_LABELS.get(slot_key, slot_key.upper())
    cur = char.equipped_items.get(slot_key)

    # Si es exactamente el mismo objeto ya registrado en esa ranura, no es mejora sobre sí mismo
    if cur and cur.get("fingerprint") == fp:
        return SlotUpgradeComparison(
            slot_key=slot_key,
            slot_label=slot_label,
            replaced_name=f"{cur.get('name') or cur.get('base_type')} (Ya equipado)",
            old_score=_f(cur.get("score", new_score)),
            new_score=round(new_score, 1),
            pct_improvement=0.0,
            is_upgrade=False,
            stat_diffs=[],
            build_damage_types=dmg_types,
            reasons=["Es exactamente el objeto que ya fijaste con F10; no hay cambio que recomendar."],
        )

    has_baseline = bool(cur)
    old_score = _f(cur.get("score", 0.0)) if cur else 0.0
    new_score = round(new_score, 1)
    old_stats: dict[str, float] = {}
    if cur:
        old_stats = {key: _f(value) for key, value in dict(cur.get("stats") or {}).items()}
        for key, value in dict(cur.get("damage_stats") or {}).items():
            old_stats[key] = _f(value)
    new_stats = {key: _f(value) for key, value in dict(item.stats_extracted).items()}

    if cur:
        c_name = str(cur.get("name") or "").strip()
        c_base = str(cur.get("base_type") or "").strip()
        replaced_name = f"{c_name} ({c_base})" if (c_name and c_base and c_name != c_base) else (c_name or c_base or "Equipado")
    else:
        replaced_name = "Ranura sin fijar — pulsa F10 sobre tu pieza actual"

    old_total_dps = _f(cur.get("total_dps")) if cur else 0.0
    old_armour = _f(cur.get("armour")) if cur else 0.0
    old_evasion = _f(cur.get("evasion")) if cur else 0.0
    old_es = _f(cur.get("energy_shield")) if cur else 0.0
    baseline_incomplete = (
        has_baseline
        and old_score <= 0.0
        and not old_stats
        and old_total_dps <= 0.0
        and (old_armour + old_evasion + old_es) <= 0.0
    )

    score_delta = round(new_score - old_score, 1)
    pct_imp = 0.0 if (not has_baseline or baseline_incomplete) else round((score_delta / max(old_score, 12.0)) * 100.0, 1)

    # ¿El daño nuevo encaja con lo que la build busca?
    on_build_damage = False
    off_build_examples: list[str] = []
    seen_off_types: set[str] = set()
    for stat_key, dtype in DAMAGE_STAT_TYPES.items():
        delta = new_stats.get(stat_key, 0.0) - old_stats.get(stat_key, 0.0)
        if delta <= 0:
            continue
        if dtype == "elemental":
            if elemental_focus:
                on_build_damage = True
            elif dmg_types and "elemental" not in seen_off_types:
                seen_off_types.add("elemental")
                off_build_examples.append(f"+{int(round(delta))} Daño elemental")
        elif dtype in focus_types:
            on_build_damage = True
        elif dmg_types and dtype not in seen_off_types:
            seen_off_types.add(dtype)
            label = DAMAGE_TYPE_LABELS.get(dtype, dtype.title())
            off_build_examples.append(f"+{int(round(delta))} {label}")

    old_phys_dps = _f(cur.get("phys_dps")) if cur else 0.0
    old_ele_dps = _f(cur.get("ele_dps")) if cur else 0.0
    old_chaos_dps = _f(cur.get("chaos_dps")) if cur else 0.0
    wants_phys_only = ("physical" in focus_types) and not elemental_focus
    wants_ele_only = bool(elemental_focus) and ("physical" not in focus_types)

    if family == "weapon" and wants_phys_only:
        dps_gain = item.phys_dps - old_phys_dps
        dps_relevant = dps_gain > 0
        if (item.ele_dps - old_ele_dps) > 5.0 and item.phys_dps <= old_phys_dps:
            off_build_examples.append(f"+{int(round(item.ele_dps - old_ele_dps))} DPS Elemental")
    elif family == "weapon" and wants_ele_only:
        dps_gain = item.ele_dps - old_ele_dps
        dps_relevant = dps_gain > 0
    else:
        dps_gain = item.total_dps - old_total_dps
        dps_relevant = dps_gain > 0 and (on_build_damage or not focus_types)

    diffs: list[StatDiffLine] = []

    def _check_metric(
        old_v: float, new_v: float, label: str, suffix: str = "", decimals: int = 0,
        key: str = "", relevant: bool = True,
    ) -> None:
        delta = round(new_v - old_v, decimals)
        if abs(delta) < (0.5 if decimals == 0 else 0.1):
            return
        if decimals == 0:
            o_s, n_s = str(int(round(old_v))), str(int(round(new_v)))
            d_s = f"+{int(round(delta))}" if delta > 0 else f"{int(round(delta))}"
        else:
            o_s, n_s = f"{old_v:.1f}", f"{new_v:.1f}"
            d_s = f"+{delta:.1f}" if delta > 0 else f"{delta:.1f}"
        diffs.append(
            StatDiffLine(
                text=f"{d_s}{suffix} {label}  ({o_s}{suffix} → {n_s}{suffix})",
                delta=delta,
                is_positive=(delta > 0),
                stat_key=key,
                is_relevant=bool(relevant and delta > 0),
            )
        )

    def _stat_relevant(key: str) -> bool:
        if key in UNIVERSAL_RELEVANT_STATS:
            return True
        dtype = DAMAGE_STAT_TYPES.get(key, "")
        if dtype == "elemental":
            return bool(elemental_focus)
        return dtype in focus_types

    if family == "weapon":
        _check_metric(
            old_phys_dps, item.phys_dps,
            "DPS Físico", "", 1, "phys_dps", (not focus_types or "physical" in focus_types),
        )
        _check_metric(
            old_ele_dps, item.ele_dps,
            "DPS Elemental", "", 1, "ele_dps", bool(elemental_focus),
        )
        if old_chaos_dps > 0 or item.chaos_dps > 0:
            _check_metric(
                old_chaos_dps, item.chaos_dps,
                "DPS Caos", "", 1, "chaos_dps", ("chaos" in focus_types),
            )
        _check_metric(old_total_dps, item.total_dps, "DPS Total", "", 1, "total_dps", dps_relevant)
        _check_metric(
            _f(cur.get("aps")) if cur else 0.0, item.aps, "Ataques/s", "", 2, "aps", True,
        )
        _check_metric(
            _f(cur.get("weapon_crit")) if cur else 0.0, item.weapon_crit,
            "Crítico de arma", "%", 1, "weapon_crit", True,
        )
    else:
        _check_metric(_f(cur.get("armour")) if cur else 0.0, float(item.armour), "Armadura", key="armour")
        _check_metric(_f(cur.get("evasion")) if cur else 0.0, float(item.evasion), "Evasión", key="evasion")
        _check_metric(
            _f(cur.get("energy_shield")) if cur else 0.0, float(item.energy_shield),
            "Escudo de Energía", key="energy_shield",
        )

    stat_specs = [
        ("life", "Vida Máxima", ""),
        ("es_flat", "Escudo Energía plano", ""),
        ("spirit", "Espíritu", ""),
        ("move_speed", "Velocidad Mov.", "%"),
        ("fire_res", "Res. Fuego", "%"),
        ("cold_res", "Res. Frío", "%"),
        ("lightning_res", "Res. Rayo", "%"),
        ("all_ele_res", "Todas Res. Ele.", "%"),
        ("chaos_res", "Res. Caos", "%"),
        ("gem_levels", "Nivel de Gemas", ""),
        ("attack_speed", "Veloc. Ataque", "%"),
        ("cast_speed", "Veloc. Hechizo", "%"),
        ("cdr", "Recup. Enfriamiento", "%"),
        ("crit_chance", "Prob. Crítico", "%"),
        ("crit_bonus", "Daño Crítico", "%"),
        ("life_leech", "Robo de Vida", "%"),
        ("accuracy", "Precisión", ""),
        ("mana", "Maná Máximo", ""),
        ("all_attr", "Todos los Atributos", ""),
        ("strength", "Fuerza", ""),
        ("dexterity", "Destreza", ""),
        ("intelligence", "Inteligencia", ""),
        ("flat_phys", "Daño Físico plano", ""),
        ("phys_pct", "Daño Físico", "%"),
        ("flat_chaos", "Daño Caos plano", ""),
        ("chaos_pct", "Daño Caos", "%"),
        ("flat_fire", "Daño Fuego plano", ""),
        ("fire_pct", "Daño Fuego", "%"),
        ("flat_cold", "Daño Frío plano", ""),
        ("cold_pct", "Daño Frío", "%"),
        ("flat_lightning", "Daño Rayo plano", ""),
        ("lightning_pct", "Daño Rayo", "%"),
        ("flat_ele", "Daño Elemental plano", ""),
        ("spell_or_ele_pct", "Daño Ele./Hechizo", "%"),
        ("rarity_mf", "Rareza de objetos", "%"),
        ("impale_chance", "Prob. Empalar", "%"),
        ("bleed_chance", "Prob. Sangrado", "%"),
        ("poison_chance", "Prob. Veneno", "%"),
        ("ailment_dmg_pct", "Daño Sangrado/Veneno", "%"),
    ]
    exclude_local_keys: set[str] = set()
    if family == "weapon" and (item.total_dps > 0 or old_total_dps > 0):
        exclude_local_keys.update({
            "flat_phys", "phys_pct", "flat_fire", "flat_cold", "flat_lightning",
            "flat_ele", "flat_chaos", "attack_speed", "crit_chance",
        })
    elif family in ("helmet", "chest", "gloves", "boots", "offhand"):
        exclude_local_keys.add("es_flat")

    for skey, slbl, ssuf in stat_specs:
        if skey in exclude_local_keys:
            continue
        _check_metric(
            old_stats.get(skey, 0.0), new_stats.get(skey, 0.0), slbl, ssuf,
            key=skey, relevant=_stat_relevant(skey),
        )

    # Primero las ganancias relevantes, luego el resto de positivas, luego pérdidas
    diffs.sort(key=lambda d: (not d.is_positive, not d.is_relevant, -abs(d.delta)))

    reasons: list[str] = []
    if not has_baseline:
        reasons.append("Sin base fijada con F10: F9 solo muestra afinidad, no puede asegurar una mejora.")
    elif baseline_incomplete:
        reasons.append("Tu pieza equipada no tiene stats guardadas (score 0.0): re-escanea tu equipo actual con F10 / Ctrl+C en Mi Equipo.")
    else:
        if score_delta >= MIN_UPGRADE_SCORE_DELTA:
            reasons.append(
                f"Afinidad con la build: {old_score:.1f} → {new_score:.1f} (+{score_delta:.1f})."
            )
        elif score_delta < 0:
            reasons.append(
                f"Baja {abs(score_delta):.1f} de afinidad respecto a tu pieza equipada."
            )
        else:
            reasons.append(
                f"Sube solo {score_delta:.1f} de afinidad (mínimo {MIN_UPGRADE_SCORE_DELTA:.1f})."
            )
        if pct_imp < 0:
            reasons.append(f"Empeora un {abs(pct_imp):.1f}%.")
        elif pct_imp < MIN_UPGRADE_PCT:
            reasons.append(f"Mejora del {pct_imp:.1f}% (mínimo {MIN_UPGRADE_PCT:.0f}%).")

    if off_build_examples and not on_build_damage and focus_types:
        reasons.append(
            "Daño fuera de la build: " + ", ".join(off_build_examples[:2])
            + f"; busca {focus_text}."
        )

    relevant_gains = [d for d in diffs if d.is_positive and d.is_relevant]
    if relevant_gains:
        top_gains = sorted(relevant_gains, key=lambda d: -d.delta)[:2]
        reasons.append("Gana " + ", ".join(d.text.split("  (")[0] for d in top_gains))

    enough_score = (
        has_baseline
        and not baseline_incomplete
        and score_delta >= MIN_UPGRADE_SCORE_DELTA
        and pct_imp >= MIN_UPGRADE_PCT
    )
    aligned_gain = bool(relevant_gains) and not (
        off_build_examples and not on_build_damage and bool(focus_types)
    )
    weapon_phys_regression = (
        has_baseline
        and family == "weapon"
        and wants_phys_only
        and old_phys_dps > 0
        and item.phys_dps < (old_phys_dps * 0.98)
    )
    if weapon_phys_regression:
        reasons.append(
            f"Pierde DPS Físico ({old_phys_dps:.1f} → {item.phys_dps:.1f}) en build física."
        )

    is_upg = enough_score and aligned_gain and not weapon_phys_regression

    if is_upg and len(reasons) > 2:
        reasons = [reasons[0], reasons[-1]]

    global_alerts = compute_swap_global_alerts(char, slot_key, item, char_level=char.level)
    return SlotUpgradeComparison(
        slot_key=slot_key,
        slot_label=slot_label,
        replaced_name=replaced_name,
        old_score=round(old_score, 1),
        new_score=round(new_score, 1),
        pct_improvement=pct_imp,
        is_upgrade=is_upg,
        stat_diffs=diffs[:6],
        build_damage_types=dmg_types,
        reasons=reasons[:3],
        global_alerts=global_alerts,
    )


def _comparison_is_meaningful(comp: SlotUpgradeComparison) -> bool:
    if comp.is_upgrade:
        return True
    if any(d.delta != 0 for d in comp.stat_diffs):
        return True
    return any("daño fuera" in (r or "").lower() for r in (comp.reasons or []))


def compare_item_against_inventory(
    item: DetailedItem,
    new_score: float,
    char: CharacterState,
    damage_types: Optional[dict[str, float]] = None,
) -> Optional[SlotUpgradeComparison]:
    """Compara contra el inventario escaneado (F10 por lotes). Si no hay inventario útil, cae a equipado."""
    inv = [x for x in (char.inventory_items or []) if isinstance(x, dict)]
    family = infer_equipment_slot_family(item)
    if not inv or not family:
        return compare_item_against_equipped(item, new_score, char, damage_types=damage_types)

    same_slot = [x for x in inv if str(x.get("slot_family") or "") == family]
    if not same_slot:
        return compare_item_against_equipped(item, new_score, char, damage_types=damage_types)

    candidates: list[SlotUpgradeComparison] = []
    for entry in same_slot:
        fake = CharacterState(name=char.name, level=char.level, equipped_items={family: dict(entry)})
        comp = _compare_item_against_slot(item, new_score, fake, damage_types, slot_key_override=family)
        if comp is not None:
            candidates.append(comp)
    if not candidates:
        return compare_item_against_equipped(item, new_score, char, damage_types=damage_types)

    candidates.sort(key=lambda c: (c.is_upgrade, c.pct_improvement, c.new_score - c.old_score), reverse=True)
    best = candidates[0]
    equipped_comp = compare_item_against_equipped(item, new_score, char, damage_types=damage_types)
    if equipped_comp is not None and not best.is_upgrade and equipped_comp.is_upgrade:
        equipped_comp.reasons = list(equipped_comp.reasons[:2]) + ["(Sin mejora frente al inventario escaneado; comparado con equipo fijado.)"]
        return equipped_comp
    if not _comparison_is_meaningful(best) and equipped_comp is not None:
        return equipped_comp
    best.reasons = list(best.reasons[:2]) + [f"Comparado contra {len(same_slot)} objeto(s) de tu inventario escaneado."]
    return best


def compare_item_against_equipped(
    item: DetailedItem,
    new_score: float,
    char: CharacterState,
    damage_types: Optional[dict[str, float]] = None,
) -> Optional[SlotUpgradeComparison]:
    family = infer_equipment_slot_family(item)
    if not family:
        return None
    if family == "ring":
        fp = make_item_fingerprint(item)
        # Si ya es el mismo anillo, devolver ese slot.
        for rk in ("ring1", "ring2"):
            cur = char.equipped_items.get(rk)
            if cur and cur.get("fingerprint") == fp:
                return _compare_item_against_slot(item, new_score, char, damage_types, slot_key_override=rk)
        # Si solo un anillo está equipado y el otro vacío, comparar contra el equipado para no ocultar diffs
        r1 = char.equipped_items.get("ring1")
        r2 = char.equipped_items.get("ring2")
        if bool(r1) != bool(r2):
            eq_rk = "ring1" if r1 else "ring2"
            return _compare_item_against_slot(item, new_score, char, damage_types, slot_key_override=eq_rk)
        # Comparar contra ambos slots registrados/disponibles y elegir la mejor referencia.
        candidates: list[SlotUpgradeComparison] = []
        for rk in ("ring1", "ring2"):
            comp = _compare_item_against_slot(item, new_score, char, damage_types, slot_key_override=rk)
            if comp is not None:
                candidates.append(comp)
        if not candidates:
            return None
        # Prioriza upgrade real; luego mayor mejora; luego menor pérdida.
        candidates.sort(key=lambda c: (c.is_upgrade, c.pct_improvement, c.new_score - c.old_score), reverse=True)
        best = candidates[0]
        # Si ambos slots existen y ninguno es upgrade, deja claro que se comparó contra el más favorable.
        if len(candidates) == 2 and not best.is_upgrade and r1 and r2:
            other = candidates[1]
            if best.slot_key != other.slot_key and not any("comparado" in r.lower() for r in best.reasons):
                best.reasons = list(best.reasons[:2]) + [f"Comparado contra ambos anillos; mejor referencia: {best.slot_label}."]
        return best
    if family == "weapon":
        norm_w_cls = SPANISH_CLASS_TO_ENGLISH.get(item.item_class.lower(), item.item_class.lower())
        if not norm_w_cls:
            norm_w_cls = _infer_item_class_from_title(f"{item.name} {item.base_type}")
        is_one_hand = norm_w_cls in ONE_HAND_WEAPON_CLASSES
        oh = char.equipped_items.get("offhand")
        if is_one_hand and oh and str(oh.get("slot_family") or "") == "weapon":
            fp = make_item_fingerprint(item)
            for wk in ("weapon", "offhand"):
                cur_w = char.equipped_items.get(wk)
                if cur_w and cur_w.get("fingerprint") == fp:
                    return _compare_item_against_slot(item, new_score, char, damage_types, slot_key_override=wk)
            w_cands: list[SlotUpgradeComparison] = []
            for wk in ("weapon", "offhand"):
                wc = _compare_item_against_slot(item, new_score, char, damage_types, slot_key_override=wk)
                if wc is not None:
                    w_cands.append(wc)
            if w_cands:
                w_cands.sort(key=lambda c: (c.is_upgrade, c.pct_improvement, c.new_score - c.old_score), reverse=True)
                best_w = w_cands[0]
                if len(w_cands) == 2 and not best_w.is_upgrade and not any("comparado" in r.lower() for r in best_w.reasons):
                    best_w.reasons = list(best_w.reasons[:2]) + [f"Comparado contra ambas armas; mejor referencia: {best_w.slot_label}."]
                return best_w
    return _compare_item_against_slot(item, new_score, char, damage_types)

def _check_universal_market_value(item: DetailedItem) -> tuple[bool, str]:
    if item.rarity.lower() in ("unique", "único"):
        return True, "Ítem Único — comprobando valor en el mercado."

    st = item.stats_extracted
    reasons: list[str] = []

    if st.get("gem_levels", 0) >= 2:
        reasons.append(f"+{int(st['gem_levels'])} Nivel de Gemas")
    if item.is_boots and st.get("move_speed", 0) >= 25 and (st.get("life", 0) >= 50 or st.get("total_ele_res", 0) >= 45):
        reasons.append(f"Botas {int(st['move_speed'])}% Move Speed + Vida/Resis")
    if st.get("spirit", 0) >= 35 and (st.get("life", 0) >= 50 or st.get("total_ele_res", 0) >= 40 or st.get("gem_levels", 0) >= 1):
        reasons.append(f"+{int(st['spirit'])} Spirit con buenos acompañantes")
    if st.get("life", 0) >= 85 and st.get("total_ele_res", 0) >= 65:
        reasons.append("Vida alta + Resistencias altas")
    if st.get("all_attr", 0) >= 18 or (st.get("strength", 0) + st.get("dexterity", 0) + st.get("intelligence", 0)) >= 55:
        reasons.append("Stack alto de Atributos")
    if item.is_weapon and item.total_dps >= 240:
        reasons.append(f"Arma de alto DPS ({item.total_dps})")

    if reasons:
        return True, "💰 Muy vendible a otros jugadores: " + " + ".join(reasons)
    return False, "Raro estándar (probablemente uso personal o desencantar/vender en tienda)."


def compare_two_items_for_build(
    item_base: DetailedItem,
    item_candidate: DetailedItem,
    build: Optional[BuildGuide],
    char_level: int = 80,
    damage_types_override: Optional[dict[str, float]] = None,
) -> Optional[SlotUpgradeComparison]:
    """Compara dos ítems no equipados entre sí (ej. último F9 vs nuevo F9) para la misma familia de ranura."""
    fam_a = infer_equipment_slot_family(item_base)
    fam_b = infer_equipment_slot_family(item_candidate)
    if not fam_a or fam_a != fam_b:
        return None
    slot_key = "ring1" if fam_a == "ring" else fam_a
    if build is not None:
        dmg_types = damage_types_override if damage_types_override is not None else infer_build_damage_types(build)
        score_base = score_item_for_build(item_base, build, char_level, damage_types_override=dmg_types).score_float
        score_cand = score_item_for_build(item_candidate, build, char_level, damage_types_override=dmg_types).score_float
    else:
        dmg_types = damage_types_override or {}
        score_base = 50.0
        score_cand = 50.0
    tmp_char = CharacterState(
        name="_cmp_prev",
        level=int(char_level or 80),
        equipped_items={slot_key: serialize_equipped_item(item_base, score_base)},
    )
    comp = _compare_item_against_slot(
        item_candidate, score_cand, tmp_char, dmg_types, slot_key_override=slot_key
    )
    if comp is not None:
        base_nm = item_base.name or item_base.base_type or "Ítem anterior"
        comp.replaced_name = f"F9 anterior: {base_nm}"
    return comp
