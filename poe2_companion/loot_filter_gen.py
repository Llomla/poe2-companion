"""
Generador avanzado de Filtros de Loot oficiales (.filter) para Path of Exile 2
(sintaxis verificada contra filtros reales de PoE 2: WaystoneTier, UnidentifiedItemTier,
Uncut Skill/Spirit/Support Gems, Omen, Augment, Tablet, Pinnacle Keys, Gold StackSize, etc.)
y codificador/decodificador de Perfiles Portables de Build (POE2B1:...).
"""
from __future__ import annotations

import base64
import json
import os
import re
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from .crafting_engine import ITEM_BASES, generate_build_crafting_plan
from .models import BuildGuide
from .uniques_db import get_unique_db


def detect_poe2_filter_dir() -> Path:
    """Detecta la carpeta oficial de filtros de Path of Exile 2 en Windows."""
    home = Path.home()
    candidates = [
        home / "Documents" / "My Games" / "Path of Exile 2",
        home / "OneDrive" / "Documents" / "My Games" / "Path of Exile 2",
        home / "OneDrive" / "Documentos" / "My Games" / "Path of Exile 2",
        home / "Documentos" / "My Games" / "Path of Exile 2",
    ]
    for c in candidates:
        if c.is_dir():
            return c
    onedrive = os.environ.get("OneDrive")
    if onedrive:
        p = Path(onedrive) / "Documents" / "My Games" / "Path of Exile 2"
        if p.parent.is_dir():
            return p
    return home / "Documents" / "My Games" / "Path of Exile 2"


# ==============================================================================
# MAPA DE ÚNICOS NARANJAS FAMOSOS -> BASE DE PoE 2 (para destacar drop + Chance Orb)
# ==============================================================================
UNIQUE_TO_BASE_MAP: dict[str, str] = {
    "astramentis": "Stellar Amulet",
    "headhunter": "Heavy Belt",
    "ingenuity": "Utility Belt",
    "dream fragments": "Sapphire Ring",
    "polcirkeln": "Sapphire Ring",
    "ventor's gamble": "Gold Ring",
    "andvarius": "Gold Ring",
    "goldrim": "Felt Cap",
    "wanderlust": "Wrapped Sandals",
    "wondertrap": "Silk Slippers",
    "defiance of destiny": "Jade Amulet",
    "hand of wisdom and action": "Spiral Wraps",
    "temporalis": "Silk Robe",
    "original sin": "Amethyst Ring",
    "against the darkness": "Time-Lost Diamond",
    "controlled metamorphosis": "Diamond",
    "morior invictus": "Grand Regalia",
    "alpha's howl": "Plumed Cap",
    "thrillsteel": "Spired Greathelm",
    "foxshade": "Quilted Vest",
    "ghostwrithe": "Tattered Robe",
    "belt of the deceiver": "Heavy Belt",
    "darkness enthroned": "Fine Belt",
    "the everlasting gaze": "Azure Amulet",
    "beacon of azis": "Solar Amulet",
    "ming's heart": "Amethyst Ring",
    "thief's torment": "Emerald Ring",
    "lifesprig": "Attuned Wand",
    "widowhail": "Crude Bow",
    "winter's bite": "Glass Shank",
    "viper's pledge": "Bloodletting Dagger",
    "belmund's bane": "Winged Dagger",
    "seske's spoon": "Crone Knife",
}

POE2_1_0_DAGGER_ENDGAME_BASES: list[str] = [
    "Midnight Dirk",
    "Ritual Dagger",
    "Crescent Dagger",
    "Plate Piercer",
    "Ornate Knife",
    "Spectral Kris",
    "Honed Dagger",
    "Hexed Blade",
]

DEFAULT_CHANCE_BASES: list[str] = [
    "Stellar Amulet",
    "Heavy Belt",
    "Utility Belt",
    "Sapphire Ring",
    "Silk Robe",
]


# ==============================================================================
# PALETAS DE COLOR (TEMAS)
# ==============================================================================
FILTER_THEMES: dict[str, dict[str, Any]] = {
    "poe2_classic": {
        "label": "Clásico PoE 2",
        "tier_s": ((255, 0, 0, 255), (255, 0, 0, 255), (255, 255, 255, 255), "Red", "Red Star"),
        "tier_a": ((255, 207, 132, 255), (255, 170, 40, 255), (56, 32, 12, 240), "Orange", "Orange Circle"),
        "omen_s": ((79, 0, 122, 255), (155, 60, 235, 255), (237, 233, 222, 240), "Purple", "Purple Circle"),
        "waystone_hi": ((255, 110, 80, 255), (255, 150, 70, 255), (44, 24, 18, 245), "Orange", "Orange Diamond"),
        "waystone": ((160, 232, 255, 255), (70, 185, 230, 255), (16, 36, 52, 235), "Cyan", "Cyan Diamond"),
        "gem_hi": ((79, 0, 122, 255), (185, 85, 255, 255), (237, 233, 222, 240), "Purple", "Purple Circle"),
        "gem": ((105, 235, 222, 255), (45, 170, 165, 255), (14, 34, 36, 235), "Cyan", "Cyan Triangle"),
        "unique_build": ((20, 15, 8, 255), (125, 255, 107, 255), (255, 180, 70, 255), "Green", "Green Star"),
        "unique": ((255, 140, 45, 255), (255, 125, 30, 255), (56, 22, 6, 245), "Brown", "Brown Star"),
        "craft_base": ((255, 235, 155, 255), (52, 211, 153, 255), (14, 42, 28, 245), "Green", "Green Hexagon"),
        "chance": ((255, 245, 200, 255), (255, 145, 40, 255), (58, 30, 10, 240), "Orange", "Orange Square"),
        "endgame_key": ((200, 40, 40, 255), (255, 65, 65, 255), (240, 234, 222, 240), "Red", "Red Circle"),
        "augment": ((232, 207, 146, 255), (125, 255, 107, 255), (60, 48, 28, 230), "Yellow", "Yellow Circle"),
        "rare_tiered": ((232, 207, 146, 255), (125, 255, 107, 255), (86, 68, 42, 230), "Yellow", "Yellow Diamond"),
        "custom": ((20, 20, 28, 255), (0, 240, 255, 255), (120, 245, 255, 245), "Cyan", "Cyan Star"),
    },
    "high_contrast": {
        "label": "Alto Contraste / Neón",
        "tier_s": ((255, 0, 85, 255), (255, 255, 0, 255), (255, 255, 255, 255), "Red", "Red Star"),
        "tier_a": ((10, 10, 10, 255), (255, 230, 0, 255), (255, 210, 0, 255), "Yellow", "Yellow Circle"),
        "omen_s": ((255, 255, 255, 255), (255, 0, 255, 255), (130, 0, 180, 255), "Purple", "Purple Circle"),
        "waystone_hi": ((255, 255, 255, 255), (255, 80, 0, 255), (170, 35, 0, 255), "Red", "Red Diamond"),
        "waystone": ((0, 255, 255, 255), (0, 220, 255, 255), (0, 45, 70, 250), "Cyan", "Cyan Diamond"),
        "gem_hi": ((15, 15, 20, 255), (255, 0, 255, 255), (245, 180, 255, 255), "Purple", "Purple Circle"),
        "gem": ((0, 255, 210, 255), (0, 255, 210, 255), (0, 45, 45, 245), "Cyan", "Cyan Triangle"),
        "unique_build": ((0, 0, 0, 255), (0, 255, 100, 255), (255, 175, 0, 255), "Green", "Green Star"),
        "unique": ((255, 200, 100, 255), (255, 120, 0, 255), (110, 35, 0, 255), "Orange", "Orange Star"),
        "craft_base": ((0, 0, 0, 255), (0, 255, 130, 255), (120, 255, 190, 255), "Green", "Green Hexagon"),
        "chance": ((0, 0, 0, 255), (255, 160, 0, 255), (255, 210, 120, 255), "Orange", "Orange Square"),
        "endgame_key": ((255, 255, 255, 255), (255, 0, 80, 255), (185, 0, 40, 255), "Red", "Red Circle"),
        "augment": ((0, 255, 140, 255), (0, 255, 140, 255), (10, 45, 25, 245), "Green", "Green Circle"),
        "rare_tiered": ((255, 255, 120, 255), (0, 255, 100, 255), (45, 40, 0, 245), "Yellow", "Yellow Diamond"),
        "custom": ((0, 0, 0, 255), (0, 255, 255, 255), (0, 255, 255, 255), "Cyan", "Cyan Star"),
    },
    "minimal_dark": {
        "label": "Oscuro Minimalista",
        "tier_s": ((255, 225, 150, 255), (255, 190, 85, 255), (50, 20, 20, 245), "Red", "Red Star"),
        "tier_a": ((240, 210, 145, 255), (185, 145, 70, 230), (24, 20, 16, 230), "Yellow", "Yellow Circle"),
        "omen_s": ((230, 190, 255, 255), (175, 110, 240, 240), (30, 18, 42, 240), "Purple", "Purple Circle"),
        "waystone_hi": ((255, 175, 130, 255), (220, 115, 70, 240), (36, 20, 16, 235), "Orange", "Orange Diamond"),
        "waystone": ((185, 220, 235, 255), (90, 145, 175, 220), (14, 22, 30, 225), "Cyan", "Cyan Diamond"),
        "gem_hi": ((225, 185, 255, 255), (170, 115, 220, 235), (28, 18, 38, 235), "Purple", "Purple Circle"),
        "gem": ((160, 220, 215, 255), (75, 150, 145, 220), (14, 24, 24, 225), "Cyan", "Cyan Triangle"),
        "unique_build": ((255, 205, 140, 255), (90, 215, 140, 255), (42, 22, 10, 245), "Green", "Green Star"),
        "unique": ((225, 140, 75, 255), (175, 95, 40, 225), (30, 14, 8, 230), "Brown", "Brown Star"),
        "craft_base": ((220, 240, 220, 255), (75, 185, 130, 225), (14, 28, 22, 230), "Green", "Green Hexagon"),
        "chance": ((230, 215, 180, 255), (185, 130, 60, 225), (28, 20, 12, 225), "Orange", "Orange Square"),
        "endgame_key": ((255, 180, 180, 255), (210, 80, 80, 240), (42, 14, 16, 240), "Red", "Red Circle"),
        "augment": ((210, 205, 185, 255), (125, 165, 120, 210), (22, 24, 20, 220), "Yellow", "Yellow Circle"),
        "rare_tiered": ((220, 205, 155, 255), (110, 180, 110, 210), (26, 24, 18, 220), "Yellow", "Yellow Diamond"),
        "custom": ((195, 240, 250, 255), (80, 200, 225, 240), (16, 30, 36, 235), "Cyan", "Cyan Star"),
    },
    "colorblind": {
        "label": "Daltónico (Azul/Amarillo)",
        "tier_s": ((10, 10, 20, 255), (0, 140, 255, 255), (255, 245, 0, 255), "Blue", "Blue Star"),
        "tier_a": ((255, 245, 175, 255), (255, 215, 0, 255), (0, 50, 120, 245), "Yellow", "Yellow Circle"),
        "omen_s": ((255, 255, 255, 255), (0, 180, 255, 255), (0, 90, 190, 255), "Blue", "Blue Circle"),
        "waystone_hi": ((15, 15, 20, 255), (0, 120, 255, 255), (255, 195, 60, 255), "Yellow", "Yellow Diamond"),
        "waystone": ((190, 235, 255, 255), (80, 190, 255, 255), (12, 34, 64, 240), "Blue", "Blue Diamond"),
        "gem_hi": ((255, 255, 255, 255), (255, 215, 0, 255), (0, 75, 175, 255), "Blue", "Blue Circle"),
        "gem": ((210, 240, 255, 255), (90, 180, 255, 255), (14, 38, 62, 235), "Blue", "Blue Triangle"),
        "unique_build": ((10, 10, 15, 255), (255, 255, 255, 255), (255, 195, 0, 255), "Yellow", "Yellow Star"),
        "unique": ((255, 215, 120, 255), (255, 180, 40, 255), (50, 35, 8, 245), "Yellow", "Yellow Star"),
        "craft_base": ((235, 245, 255, 255), (0, 180, 255, 255), (15, 42, 72, 245), "Blue", "Blue Hexagon"),
        "chance": ((255, 245, 185, 255), (255, 210, 50, 255), (42, 34, 8, 240), "Yellow", "Yellow Square"),
        "endgame_key": ((255, 255, 255, 255), (255, 230, 0, 255), (0, 60, 165, 255), "Blue", "Blue Circle"),
        "augment": ((255, 235, 160, 255), (120, 200, 255, 255), (24, 36, 56, 235), "Blue", "Blue Circle"),
        "rare_tiered": ((255, 235, 140, 255), (90, 175, 255, 255), (30, 38, 52, 235), "Blue", "Blue Diamond"),
        "custom": ((10, 10, 20, 255), (255, 255, 255, 255), (145, 225, 255, 255), "Blue", "Blue Star"),
    },
}


FILTER_BEAM_COLORS: list[str] = [
    "", "Red", "Green", "Blue", "Brown", "White", "Yellow", "Cyan", "Grey", "Orange", "Pink", "Purple",
]
FILTER_ICON_COLORS: list[str] = [
    "Red", "Green", "Blue", "Brown", "White", "Yellow", "Cyan", "Grey", "Orange", "Pink", "Purple",
]
FILTER_ICON_SHAPES: list[str] = [
    "Circle", "Diamond", "Hexagon", "Square", "Star", "Triangle",
    "Cross", "Moon", "Raindrop", "Kite", "Pentagon", "UpsideDownHouse",
]
FILTER_ITEM_CLASSES: list[str] = [
    "", "Stackable Currency", "Daggers", "One Hand Swords", "Two Hand Swords",
    "Two Hand Maces", "One Hand Maces", "Talismans",
    "Bows", "Crossbows", "Wands", "Sceptres", "Quarterstaves", "Staves", "Spears",
    "Body Armours", "Helmets", "Gloves", "Boots",
    "Tower Shields", "Crest Shields", "Targes", "Bucklers", "Foci", "Quivers",
    "Rings", "Amulets", "Belts", "Jewels", "Charms", "Waystones",
    "Life Flasks", "Mana Flasks", "Skill Gems", "Support Gems", "Omen", "Augment", "Tablet",
]
FILTER_CATEGORY_LABELS: dict[str, str] = {
    "tier_s": "Currency Tier S",
    "tier_a": "Currency Tier A",
    "omen_s": "Presagios Tier S",
    "waystone_hi": "Waystones T15–16",
    "waystone": "Waystones Estándar",
    "gem_hi": "Uncut Gems 19–20",
    "gem": "Gemas / Soportes",
    "unique_build": "Únicos de tu Build",
    "unique": "Otros Únicos",
    "craft_base": "Bases Crafteo Build",
    "chance": "Bases Chance Orb",
    "endgame_key": "Llaves Endgame",
    "augment": "Runas / Augments",
    "rare_tiered": "Raros Tier Alto",
    "custom": "Bases Personalizadas",
}
FILTER_QUICK_BASE_PACKS: dict[str, tuple[str, list[str]]] = {
    "daggers_1_0": ("🗡️ Dagas Endgame 1.0", list(POE2_1_0_DAGGER_ENDGAME_BASES)),
    "chance_top": ("🎲 Bases Chance Top", ["Stellar Amulet", "Heavy Belt", "Utility Belt", "Sapphire Ring", "Silk Robe", "Glass Shank"]),
    "jewels_charms": ("💎 Joyas Endgame", ["Ruby", "Emerald", "Sapphire", "Diamond", "Time-Lost Diamond"]),
    "flasks_endgame": ("🧪 Frascos Endgame", ["Ultimate Life Flask", "Ultimate Mana Flask"]),
}


def _hex_to_rgba(hex_str: str, default_alpha: int = 255) -> Optional[tuple[int, int, int, int]]:
    s = (hex_str or "").strip().lstrip("#")
    if len(s) not in (6, 8):
        return None
    try:
        r = int(s[0:2], 16)
        g = int(s[2:4], 16)
        b = int(s[4:6], 16)
        a = int(s[6:8], 16) if len(s) == 8 else default_alpha
        return (r, g, b, a)
    except ValueError:
        return None


def _rgba_to_hex(rgba: tuple[int, int, int, int]) -> str:
    return f"#{rgba[0]:02x}{rgba[1]:02x}{rgba[2]:02x}"


def _resolve_category_style(
    theme: dict[str, Any],
    overrides: dict[str, dict[str, Any]],
    style_key: str,
    default_font: int,
    default_sound: int,
) -> tuple[tuple[int, int, int, int], tuple[int, int, int, int], tuple[int, int, int, int], str, str, int, int]:
    """Devuelve (text_rgba, border_rgba, bg_rgba, beam_col, map_ico, font_size, sound_id) aplicando overrides."""
    base_txt, base_brd, base_bg, base_beam, base_ico = theme[style_key]
    ov = overrides.get(style_key) if isinstance(overrides, dict) else None
    if not isinstance(ov, dict):
        return base_txt, base_brd, base_bg, base_beam, base_ico, default_font, default_sound
    txt = _hex_to_rgba(str(ov.get("text_hex") or ""), base_txt[3]) or base_txt
    brd = _hex_to_rgba(str(ov.get("border_hex") or ""), base_brd[3]) or base_brd
    bg = _hex_to_rgba(str(ov.get("bg_hex") or ""), base_bg[3]) or base_bg
    beam = str(ov["beam_color"]) if "beam_color" in ov and ov["beam_color"] is not None else base_beam
    ico = str(ov["minimap_icon"]) if "minimap_icon" in ov and ov["minimap_icon"] is not None else base_ico
    f_raw = int(ov.get("font_size") or 0)
    font_sz = max(18, min(45, f_raw)) if f_raw >= 18 else default_font
    s_raw = ov.get("sound_id", -1)
    try:
        s_int = int(s_raw)
    except (TypeError, ValueError):
        s_int = -1
    sound_id = max(0, min(16, s_int)) if s_int >= 0 else default_sound
    return txt, brd, bg, beam, ico, font_sz, sound_id


@dataclass
class CustomFilterRule:
    name: str = "Mi regla personalizada"
    enabled: bool = True
    action: str = "Show"  # Show | Hide | Minimal
    item_class: str = ""
    base_types: list[str] = field(default_factory=list)
    rarity_op: str = ""  # "" | ">=" | "==" | "<="
    rarity: str = ""  # Normal | Magic | Rare | Unique
    min_ilvl: int = 0
    min_area_level: int = 0
    min_sockets: int = 0
    min_quality: int = 0
    min_stack: int = 0
    min_waystone_tier: int = 0
    text_hex: str = ""
    border_hex: str = ""
    bg_hex: str = ""
    font_size: int = 38
    beam_color: str = "Cyan"
    beam_temp: bool = False
    minimap_icon: str = "Cyan Star"
    sound_id: int = 1
    disable_drop_sound: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": str(self.name or "Regla"),
            "enabled": bool(self.enabled),
            "action": self.action if self.action in ("Show", "Hide", "Minimal") else "Show",
            "item_class": str(self.item_class or "").strip(),
            "base_types": [str(x).strip() for x in self.base_types if str(x).strip()],
            "rarity_op": str(self.rarity_op or "").strip(),
            "rarity": str(self.rarity or "").strip(),
            "min_ilvl": int(self.min_ilvl or 0),
            "min_area_level": int(self.min_area_level or 0),
            "min_sockets": int(self.min_sockets or 0),
            "min_quality": int(self.min_quality or 0),
            "min_stack": int(self.min_stack or 0),
            "min_waystone_tier": int(self.min_waystone_tier or 0),
            "text_hex": str(self.text_hex or "").strip(),
            "border_hex": str(self.border_hex or "").strip(),
            "bg_hex": str(self.bg_hex or "").strip(),
            "font_size": max(18, min(45, int(self.font_size or 38))),
            "beam_color": str(self.beam_color or "").strip(),
            "beam_temp": bool(self.beam_temp),
            "minimap_icon": str(self.minimap_icon or "").strip(),
            "sound_id": max(0, min(16, int(self.sound_id if self.sound_id is not None else 1))),
            "disable_drop_sound": bool(self.disable_drop_sound),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CustomFilterRule:
        if not isinstance(data, dict):
            return cls()
        bt = data.get("base_types") or []
        if isinstance(bt, str):
            bt = [x.strip() for x in bt.split(",") if x.strip()]

        def _safe_int(val: Any, default: int, lo: int, hi: int) -> int:
            try:
                if val is None or (isinstance(val, str) and not val.strip()):
                    return default
                return max(lo, min(hi, int(float(val))))
            except (TypeError, ValueError):
                return default

        act_raw = str(data.get("action") or "Show")
        return cls(
            name=str(data.get("name") or "Regla"),
            enabled=bool(data.get("enabled", True)),
            action=act_raw if act_raw in ("Show", "Hide", "Minimal") else "Show",
            item_class=str(data.get("item_class") or "").strip(),
            base_types=[str(x).strip() for x in bt if str(x).strip()],
            rarity_op=str(data.get("rarity_op") or "").strip(),
            rarity=str(data.get("rarity") or "").strip(),
            min_ilvl=_safe_int(data.get("min_ilvl"), 0, 0, 100),
            min_area_level=_safe_int(data.get("min_area_level"), 0, 0, 100),
            min_sockets=_safe_int(data.get("min_sockets"), 0, 0, 6),
            min_quality=_safe_int(data.get("min_quality"), 0, 0, 30),
            min_stack=_safe_int(data.get("min_stack"), 0, 0, 50000),
            min_waystone_tier=_safe_int(data.get("min_waystone_tier"), 0, 0, 16),
            text_hex=str(data.get("text_hex") or "").strip(),
            border_hex=str(data.get("border_hex") or "").strip(),
            bg_hex=str(data.get("bg_hex") or "").strip(),
            font_size=_safe_int(data.get("font_size"), 38, 18, 45),
            beam_color=str(data.get("beam_color") or "").strip(),
            beam_temp=bool(data.get("beam_temp", False)),
            minimap_icon=str(data.get("minimap_icon") or "").strip(),
            sound_id=_safe_int(data.get("sound_id"), 1, 0, 16),
            disable_drop_sound=bool(data.get("disable_drop_sound", False)),
        )

    def to_filter_block(self, sounds_enabled: bool, sound_vol: int) -> list[str]:
        conds: list[str] = []
        if self.item_class:
            conds.append(f'Class == "{self.item_class.replace(chr(34), "")}"')
        if self.base_types:
            conds.append(f"BaseType == {_quote_list(self.base_types)}")
        if self.rarity:
            r_op = self.rarity_op if self.rarity_op in (">=", "==", "<=", "=", "!=", ">", "<") else "=="
            conds.append(f"Rarity {r_op} {self.rarity}")
        if self.min_ilvl > 0:
            conds.append(f"ItemLevel >= {self.min_ilvl}")
        if self.min_area_level > 0:
            conds.append(f"AreaLevel >= {self.min_area_level}")
        if self.min_sockets > 0:
            conds.append(f"Sockets >= {self.min_sockets}")
        if self.min_quality > 0:
            conds.append(f"Quality >= {self.min_quality}")
        if self.min_stack > 0:
            conds.append(f"StackSize >= {self.min_stack}")
        if self.min_waystone_tier > 0:
            conds.append(f"WaystoneTier >= {self.min_waystone_tier}")
        if not conds:
            return []

        act = self.action if self.action in ("Show", "Hide") else "Show"
        out: list[str] = []
        if act == "Hide":
            _emit_rule(
                out,
                f"[REGLA PROPIA] {self.name}",
                "Hide",
                conds,
                font_size=20,
                disable_sound=True,
            )
            return out

        txt_rgba = _hex_to_rgba(self.text_hex, 255) or (235, 245, 255, 255)
        brd_rgba = _hex_to_rgba(self.border_hex, 255) or (0, 230, 255, 255)
        bg_rgba = _hex_to_rgba(self.bg_hex, 242) or (14, 24, 34, 242)
        _emit_rule(
            out,
            f"[REGLA PROPIA] {self.name}",
            act,
            conds,
            style_tuple=(txt_rgba, brd_rgba, bg_rgba, self.beam_color, self.minimap_icon),
            font_size=max(18, min(45, int(self.font_size or 38))),
            sound_id=int(self.sound_id or 0),
            sound_vol=sound_vol,
            sounds_enabled=bool(sounds_enabled and not self.disable_drop_sound and int(self.sound_id or 0) > 0),
            beam_temp=bool(self.beam_temp),
            disable_sound=bool(self.disable_drop_sound),
        )
        return out


# ==============================================================================
# CONFIGURACIÓN DEL CREADOR DE FILTROS (CON CHECKLIST COMPLETO)
# ==============================================================================
@dataclass
class FilterConfig:
    strictness: str = "balanced"  # campaign | balanced | endgame | uber
    color_theme: str = "poe2_classic"
    sounds_enabled: bool = True
    sound_volume: int = 250
    min_craft_ilvl: int = 75
    min_waystone_tier: int = 1
    min_gold_stack: int = 250
    min_unid_tier: int = 3

    # Checklist: Currency & Crafteo
    show_tier_s_currency: bool = True
    show_tier_a_currency: bool = True
    show_low_currency: bool = True
    show_omens: bool = True
    show_augments: bool = True
    show_gold: bool = True

    # Checklist: Endgame, Mapas & Gemas
    show_waystones: bool = True
    show_endgame_keys: bool = True
    show_tablets_trials: bool = True
    show_uncut_gems: bool = True

    # Checklist: Equipo, Únicos & Mi Build
    show_uniques: bool = True
    highlight_build_uniques: bool = True
    show_chance_bases: bool = True
    show_build_craft_bases: bool = True
    show_tiered_rares: bool = True
    show_jewelry_jewels: bool = True
    show_endgame_flasks: bool = True
    show_salvage_items: bool = True
    hide_normal_magic_junk: bool = True

    # Bases personalizadas por el jugador
    custom_highlight_bases: list[str] = field(default_factory=list)
    custom_hide_bases: list[str] = field(default_factory=list)
    custom_rules: list[CustomFilterRule] = field(default_factory=list)
    category_overrides: dict[str, dict[str, Any]] = field(default_factory=dict)
    extra_raw_rules: str = ""

    def apply_preset(self, preset_id: str) -> None:
        pid = _normalize_strictness(preset_id)
        self.strictness = pid
        if pid == "campaign":
            self.min_craft_ilvl = 1
            self.min_waystone_tier = 1
            self.min_gold_stack = 0
            self.min_unid_tier = 1
            self.show_low_currency = True
            self.show_gold = True
            self.show_salvage_items = True
            self.show_endgame_flasks = True
            self.show_tiered_rares = True
            self.show_jewelry_jewels = True
            self.hide_normal_magic_junk = False
            self.show_chance_bases = True
        elif pid == "balanced":
            self.min_craft_ilvl = 70
            self.min_waystone_tier = 1
            self.min_gold_stack = 250
            self.min_unid_tier = 2
            self.show_low_currency = True
            self.show_gold = True
            self.show_salvage_items = True
            self.show_endgame_flasks = True
            self.show_tiered_rares = True
            self.show_jewelry_jewels = True
            self.hide_normal_magic_junk = True
            self.show_chance_bases = True
        elif pid == "endgame":
            self.min_craft_ilvl = 78
            self.min_waystone_tier = 11
            self.min_gold_stack = 500
            self.min_unid_tier = 3
            self.show_low_currency = False
            self.show_gold = True
            self.show_salvage_items = True
            self.show_endgame_flasks = True
            self.show_tiered_rares = True
            self.show_jewelry_jewels = True
            self.hide_normal_magic_junk = True
            self.show_chance_bases = True
        else:  # uber
            self.min_craft_ilvl = 81
            self.min_waystone_tier = 15
            self.min_gold_stack = 1000
            self.min_unid_tier = 4
            self.show_low_currency = False
            self.show_gold = True
            self.show_salvage_items = False
            self.show_endgame_flasks = False
            self.show_tiered_rares = False
            self.show_jewelry_jewels = True
            self.hide_normal_magic_junk = True
            self.show_chance_bases = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "strictness": self.strictness,
            "color_theme": self.color_theme,
            "sounds_enabled": bool(self.sounds_enabled),
            "sound_volume": int(self.sound_volume),
            "min_craft_ilvl": int(self.min_craft_ilvl),
            "min_waystone_tier": int(self.min_waystone_tier),
            "min_gold_stack": int(self.min_gold_stack),
            "min_unid_tier": int(self.min_unid_tier),
            "show_tier_s_currency": bool(self.show_tier_s_currency),
            "show_tier_a_currency": bool(self.show_tier_a_currency),
            "show_low_currency": bool(self.show_low_currency),
            "show_omens": bool(self.show_omens),
            "show_augments": bool(self.show_augments),
            "show_gold": bool(self.show_gold),
            "show_waystones": bool(self.show_waystones),
            "show_endgame_keys": bool(self.show_endgame_keys),
            "show_tablets_trials": bool(self.show_tablets_trials),
            "show_uncut_gems": bool(self.show_uncut_gems),
            "show_uniques": bool(self.show_uniques),
            "highlight_build_uniques": bool(self.highlight_build_uniques),
            "show_chance_bases": bool(self.show_chance_bases),
            "show_build_craft_bases": bool(self.show_build_craft_bases),
            "show_tiered_rares": bool(self.show_tiered_rares),
            "show_jewelry_jewels": bool(self.show_jewelry_jewels),
            "show_endgame_flasks": bool(self.show_endgame_flasks),
            "show_salvage_items": bool(self.show_salvage_items),
            "hide_normal_magic_junk": bool(self.hide_normal_magic_junk),
            "custom_highlight_bases": [str(x).strip() for x in self.custom_highlight_bases if str(x).strip()],
            "custom_hide_bases": [str(x).strip() for x in self.custom_hide_bases if str(x).strip()],
            "custom_rules": [r.to_dict() for r in self.custom_rules if isinstance(r, CustomFilterRule)],
            "category_overrides": {
                str(k): dict(v) for k, v in (self.category_overrides or {}).items() if isinstance(v, dict)
            },
            "extra_raw_rules": str(self.extra_raw_rules or ""),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FilterConfig:
        cfg = cls()
        if not isinstance(data, dict):
            return cfg
        cfg.strictness = _normalize_strictness(str(data.get("strictness") or "balanced"))
        theme = str(data.get("color_theme") or "poe2_classic")
        cfg.color_theme = theme if theme in FILTER_THEMES else "poe2_classic"
        cfg.sounds_enabled = bool(data.get("sounds_enabled", True))
        cfg.sound_volume = max(0, min(300, int(data.get("sound_volume", 250) or 0)))
        cfg.min_craft_ilvl = max(1, min(84, int(data.get("min_craft_ilvl", 75) or 75)))
        cfg.min_waystone_tier = max(1, min(16, int(data.get("min_waystone_tier", 1) or 1)))
        cfg.min_gold_stack = max(0, min(5000, int(data.get("min_gold_stack", 250) or 0)))
        cfg.min_unid_tier = max(1, min(5, int(data.get("min_unid_tier", 3) or 3)))
        for bf in (
            "show_tier_s_currency", "show_tier_a_currency", "show_low_currency",
            "show_omens", "show_augments", "show_gold",
            "show_waystones", "show_endgame_keys", "show_tablets_trials", "show_uncut_gems",
            "show_uniques", "highlight_build_uniques", "show_chance_bases",
            "show_build_craft_bases", "show_tiered_rares", "show_jewelry_jewels",
            "show_endgame_flasks", "show_salvage_items", "hide_normal_magic_junk",
        ):
            if bf in data:
                setattr(cfg, bf, bool(data[bf]))
        if isinstance(data.get("custom_highlight_bases"), list):
            cfg.custom_highlight_bases = [str(x).strip() for x in data["custom_highlight_bases"] if str(x).strip()]
        if isinstance(data.get("custom_hide_bases"), list):
            cfg.custom_hide_bases = [str(x).strip() for x in data["custom_hide_bases"] if str(x).strip()]
        if isinstance(data.get("custom_rules"), list):
            cfg.custom_rules = [CustomFilterRule.from_dict(r) for r in data["custom_rules"] if isinstance(r, dict)]
        if isinstance(data.get("category_overrides"), dict):
            cfg.category_overrides = {
                str(k): dict(v) for k, v in data["category_overrides"].items() if isinstance(v, dict)
            }
        cfg.extra_raw_rules = str(data.get("extra_raw_rules") or "")
        return cfg


def _normalize_strictness(raw: str) -> str:
    s = (raw or "balanced").strip().lower()
    if s in ("leveling", "campaign", "campana", "campaña"):
        return "campaign"
    if s in ("strict", "endgame"):
        return "endgame"
    if s in ("uber", "uber_strict"):
        return "uber"
    return "balanced"


def _fmt_rgba(rgba: tuple[int, int, int, int]) -> str:
    return f"{rgba[0]} {rgba[1]} {rgba[2]} {rgba[3]}"


def _quote_list(items: list[str]) -> str:
    return " ".join(f'"{x.replace(chr(34), "")}"' for x in items if x.strip())


def _collect_build_bases(build: Optional[BuildGuide]) -> tuple[list[str], list[str], list[str]]:
    """Devuelve (craft_bases, unique_drop_bases, chanceable_normal_bases) usando la BD de 512 únicos."""
    craft_bases: list[str] = []
    seen_c: set[str] = set()
    for slot in ("weapon", "chest", "boots", "helmet", "ring", "amulet"):
        plan = generate_build_crafting_plan(build, slot)
        base = ITEM_BASES.get(plan.recommended_base_id)
        if not base:
            continue
        for variant in (base.name, re.sub(r"^(?:Expert|Advanced)\s+", "", base.name).strip()):
            vl = variant.lower()
            if variant and vl not in seen_c:
                seen_c.add(vl)
                craft_bases.append(variant)
        if plan.recommended_base_id == "gothic_dagger":
            for db_name in POE2_1_0_DAGGER_ENDGAME_BASES:
                dbl = db_name.lower()
                if dbl not in seen_c:
                    seen_c.add(dbl)
                    craft_bases.append(db_name)

    unique_drop_bases: list[str] = []
    seen_u: set[str] = set()
    chance_bases: list[str] = []
    seen_ch: set[str] = set()
    udb = get_unique_db()
    uniques = build.all_unique_items() if build else []
    for u in uniques:
        info = udb.lookup(u)
        base_nm = info.base_type if (info and info.base_type) else ""
        is_chance = bool(info.chanceable) if info else True
        if not base_nm:
            ul = u.strip().lower()
            base_nm = UNIQUE_TO_BASE_MAP.get(ul, "")
            if not base_nm:
                for k, v in UNIQUE_TO_BASE_MAP.items():
                    if k in ul or ul in k:
                        base_nm = v
                        break
        if base_nm:
            bl = base_nm.lower()
            if bl not in seen_u:
                seen_u.add(bl)
                unique_drop_bases.append(base_nm)
            if is_chance and bl not in seen_ch:
                seen_ch.add(bl)
                chance_bases.append(base_nm)
    for db in DEFAULT_CHANCE_BASES:
        dbl = db.lower()
        if dbl not in seen_u:
            seen_u.add(dbl)
            unique_drop_bases.append(db)
        if dbl not in seen_ch:
            seen_ch.add(dbl)
            chance_bases.append(db)
    return craft_bases, unique_drop_bases, chance_bases


def _emit_rule(
    lines: list[str],
    comment: str,
    action: str,
    conditions: list[str],
    style_tuple: Optional[tuple] = None,
    font_size: int = 35,
    sound_id: int = 0,
    sound_vol: int = 0,
    sounds_enabled: bool = True,
    beam_temp: bool = False,
    disable_sound: bool = False,
) -> None:
    if comment:
        lines.append(f"# {comment}")
    lines.append(action)
    for c in conditions:
        lines.append(f"    {c}")
    if style_tuple is not None:
        txt_c, brd_c, bg_c, beam_col, map_ico = style_tuple
        lines.append(f"    SetTextColor {_fmt_rgba(txt_c)}")
        lines.append(f"    SetBorderColor {_fmt_rgba(brd_c)}")
        lines.append(f"    SetBackgroundColor {_fmt_rgba(bg_c)}")
        lines.append(f"    SetFontSize {max(18, min(45, int(font_size)))}")
        if beam_col:
            lines.append(f"    PlayEffect {beam_col}" + (" Temp" if beam_temp else ""))
        if map_ico:
            sz = 0 if font_size >= 40 else (1 if font_size >= 36 else 2)
            lines.append(f"    MinimapIcon {sz} {map_ico}")
    else:
        lines.append(f"    SetFontSize {max(18, min(45, int(font_size)))}")
    if disable_sound:
        lines.append("    DisableDropSound")
    elif sounds_enabled and sound_id > 0 and sound_vol > 0:
        lines.append(f"    PlayAlertSound {sound_id} {max(0, min(300, int(sound_vol)))}")
    lines.append("")


def generate_poe2_loot_filter(
    build: Optional[BuildGuide],
    strictness: str = "balanced",
    min_craft_ilvl: int = 75,
    config: Optional[FilterConfig] = None,
) -> str:
    """Genera un archivo .filter válido para PoE 2 adaptado a la build y al checklist del jugador."""
    if config is None:
        cfg = FilterConfig()
        cfg.apply_preset(strictness)
        cfg.min_craft_ilvl = max(1, min(84, int(min_craft_ilvl)))
    else:
        cfg = config

    theme = FILTER_THEMES.get(cfg.color_theme, FILTER_THEMES["poe2_classic"])
    title = build.title if build else "PoE 2 Build Genérica"
    vol = max(0, min(300, int(cfg.sound_volume)))
    snd_on = bool(cfg.sounds_enabled and vol > 0)
    craft_bases, unique_drop_bases, chance_bases = _collect_build_bases(build)

    lines = [
        "# =====================================================================",
        f"# PoE 2 Companion — Filtro generado para: {title}",
        f"# Perfil: {cfg.strictness} | Tema: {theme['label']} | iLvl crafteo: {cfg.min_craft_ilvl} | Waystone T≥{cfg.min_waystone_tier}",
        "# Carpeta: Documents\\My Games\\Path of Exile 2\\",
        "# En PoE 2: Opciones → Juego → Filtro de Objetos → Recargar.",
        "# =====================================================================",
        "",
    ]

    # [0] Seguridad: Objetos de misión nunca se ocultan
    _emit_rule(
        lines,
        "[0] SEGURIDAD: OBJETOS DE MISIÓN (siempre visibles)",
        "Show",
        ['Class == "Quest Items" "Instance Local Items"'],
        font_size=38,
    )

    def _style_for(key: str, default_font: int, default_sound: int):
        txt, brd, bg, beam, ico, f_sz, s_id = _resolve_category_style(
            theme, cfg.category_overrides, key, default_font, default_sound
        )
        return (txt, brd, bg, beam, ico), f_sz, s_id

    # [0a] Reglas propias avanzadas (máxima prioridad después de Quest Items)
    for cr in cfg.custom_rules:
        if isinstance(cr, CustomFilterRule) and cr.enabled:
            lines.extend(cr.to_filter_block(snd_on, vol))

    # [0b] Reglas personalizadas del jugador (destacar / ocultar siempre)
    if cfg.custom_highlight_bases:
        st_t, f_sz, s_id = _style_for("custom", 40, 1)
        _emit_rule(
            lines,
            "[PERSONALIZADO] BASES DESTACADAS POR EL JUGADOR",
            "Show",
            [f"BaseType == {_quote_list(cfg.custom_highlight_bases)}"],
            style_tuple=st_t,
            font_size=f_sz,
            sound_id=s_id,
            sound_vol=vol,
            sounds_enabled=snd_on,
        )
    if cfg.custom_hide_bases:
        _emit_rule(
            lines,
            "[PERSONALIZADO] BASES OCULTAS POR EL JUGADOR",
            "Hide",
            [f"BaseType == {_quote_list(cfg.custom_hide_bases)}"],
            font_size=20,
            disable_sound=True,
        )

    # [1] Currency Tier S
    if cfg.show_tier_s_currency:
        st_t, f_sz, s_id = _style_for("tier_s", 44, 6)
        _emit_rule(
            lines,
            "[1] CURRENCY DE MÁXIMO VALOR (TIER S)",
            "Show",
            [
                'Class == "Stackable Currency"',
                'BaseType == "Mirror of Kalandra" "Hinekora\'s Lock" "Divine Orb" "Fracturing Orb" "Perfect Exalted Orb" "Perfect Chaos Orb" "Perfect Jeweller\'s Orb" "Vaal Cultivation Orb" "Albino Rhoa Feather"',
            ],
            style_tuple=st_t,
            font_size=f_sz,
            sound_id=s_id,
            sound_vol=min(300, vol + 40),
            sounds_enabled=snd_on,
        )

    # [2] Currency Tier A
    if cfg.show_tier_a_currency:
        st_t, f_sz, s_id = _style_for("tier_a", 39, 1)
        _emit_rule(
            lines,
            "[2] CURRENCY ALTA / CRAFTEO (TIER A)",
            "Show",
            [
                'Class == "Stackable Currency"',
                'BaseType "Greater Exalted Orb" "Greater Chaos Orb" "Perfect Regal Orb" "Perfect Orb of Augmentation" "Perfect Orb of Transmutation" "Exalted Orb" "Chaos Orb" "Greater Regal Orb" "Greater Jeweller\'s Orb" "Orb of Annulment" "Orb of Alchemy" "Vaal Orb" "Artificer\'s Orb" "Regal Orb" "Lesser Jeweller\'s Orb" "Catalyst" "Essence" "Liquid "',
            ],
            style_tuple=st_t,
            font_size=f_sz,
            sound_id=s_id,
            sound_vol=int(vol * 0.85),
            sounds_enabled=snd_on,
        )

    # [3] Omens (Presagios)
    if cfg.show_omens:
        st_t, f_sz, s_id = _style_for("omen_s", 42, 6)
        _emit_rule(
            lines,
            "[3] PRESAGIOS (OMENS) TIER S",
            "Show",
            [
                'Class == "Omen"',
                'BaseType == "Omen of Whittling" "Omen of Sinistral Erasure" "Omen of Dextral Erasure" "Omen of Sinistral Annulment" "Omen of Dextral Annulment" "Omen of Chance" "Omen of Light" "Omen of Sanctification"',
            ],
            style_tuple=st_t,
            font_size=f_sz,
            sound_id=s_id,
            sound_vol=min(300, vol + 30),
            sounds_enabled=snd_on,
        )
        st_a, f_a, s_a = _style_for("tier_a", 37, 2)
        _emit_rule(
            lines,
            "[3b] OTROS PRESAGIOS (OMENS)",
            "Show",
            ['Class == "Omen"'],
            style_tuple=st_a,
            font_size=f_a,
            sound_id=s_a,
            sound_vol=int(vol * 0.75),
            sounds_enabled=snd_on,
        )
    else:
        _emit_rule(lines, "[3] PRESAGIOS OCULTOS POR CHECKLIST", "Hide", ['Class == "Omen"'], font_size=20, disable_sound=True)

    # [4] Llaves de Pinnacle, Breachstones, Logbooks, Map Fragments
    if cfg.show_endgame_keys:
        st_t, f_sz, s_id = _style_for("endgame_key", 40, 6)
        _emit_rule(
            lines,
            "[4] LLAVES PINNACLE / BREACHSTONES / LOGBOOKS",
            "Show",
            ['Class == "Pinnacle Keys" "Vault Keys" "Breachstones" "Expedition Logbook" "Map Fragments"'],
            style_tuple=st_t,
            font_size=f_sz,
            sound_id=s_id,
            sound_vol=min(300, vol + 20),
            sounds_enabled=snd_on,
        )

    # [4b] Precursor Tablets, Trial Coins, Ultimatum, Relics
    if cfg.show_tablets_trials:
        st_t, f_sz, s_id = _style_for("waystone", 37, 2)
        _emit_rule(
            lines,
            "[4b] TABLETS, TRIAL COINS, ULTIMATUM Y RELIQUIAS",
            "Show",
            ['Class == "Tablet" "Trial Coins" "Inscribed Ultimatum" "Relics"'],
            style_tuple=st_t,
            font_size=f_sz,
            sound_id=s_id,
            sound_vol=int(vol * 0.7),
            sounds_enabled=snd_on,
        )

    # [5] Waystones por Tier
    if cfg.show_waystones:
        hi_ws = max(15, int(cfg.min_waystone_tier))
        st_wh, f_wh, s_wh = _style_for("waystone_hi", 40, 1)
        _emit_rule(
            lines,
            f"[5] WAYSTONES ALTOS (TIER >= {hi_ws})",
            "Show",
            ['Class == "Waystones"', f"WaystoneTier >= {hi_ws}"],
            style_tuple=st_wh,
            font_size=f_wh,
            sound_id=s_wh,
            sound_vol=int(vol * 0.9),
            sounds_enabled=snd_on,
        )
        st_w, f_w, s_w = _style_for("waystone", 36, 4)
        _emit_rule(
            lines,
            f"[5b] WAYSTONES (TIER >= {cfg.min_waystone_tier})",
            "Show",
            ['Class == "Waystones"', f"WaystoneTier >= {cfg.min_waystone_tier}"],
            style_tuple=st_w,
            font_size=f_w,
            sound_id=s_w,
            sound_vol=int(vol * 0.65),
            sounds_enabled=snd_on,
        )
        if cfg.min_waystone_tier > 1:
            _emit_rule(
                lines,
                f"[5c] OCULTAR WAYSTONES BAJOS (< T{cfg.min_waystone_tier})",
                "Hide",
                ['Class == "Waystones"', f"WaystoneTier < {cfg.min_waystone_tier}"],
                font_size=22,
                disable_sound=True,
            )
    else:
        _emit_rule(lines, "[5] WAYSTONES OCULTOS POR CHECKLIST", "Hide", ['Class == "Waystones"'], font_size=20, disable_sound=True)

    # [6] Uncut Skill / Spirit / Support Gems
    if cfg.show_uncut_gems:
        st_gh, f_gh, s_gh = _style_for("gem_hi", 41, 6)
        _emit_rule(
            lines,
            "[6] UNCUT GEMS NIVEL 19-20 (ALTO VALOR)",
            "Show",
            [
                'Class == "Uncut Skill Gems" "Uncut Spirit Gems" "Uncut Support Gems"',
                'BaseType == "Uncut Skill Gem" "Uncut Spirit Gem"',
                "ItemLevel >= 19",
            ],
            style_tuple=st_gh,
            font_size=f_gh,
            sound_id=s_gh,
            sound_vol=vol,
            sounds_enabled=snd_on,
        )
        st_g, f_g, _s_g = _style_for("gem", 35, 0)
        _emit_rule(
            lines,
            "[6b] RESTO DE GEMAS Y SOPORTES",
            "Show",
            ['Class == "Uncut Skill Gems" "Uncut Spirit Gems" "Uncut Support Gems" "Skill Gems" "Support Gems"'],
            style_tuple=st_g,
            font_size=f_g,
        )
    else:
        _emit_rule(
            lines,
            "[6] GEMAS UNCUT OCULTAS POR CHECKLIST",
            "Hide",
            ['Class == "Uncut Skill Gems" "Uncut Spirit Gems" "Uncut Support Gems"'],
            font_size=20,
            disable_sound=True,
        )

    # [7] Runas y Soul Cores (Class == "Augment" en PoE 2)
    if cfg.show_augments:
        st_t, f_sz, s_id = _style_for("augment", 35, 2)
        _emit_rule(
            lines,
            "[7] RUNAS Y SOUL CORES (CLASS AUGMENT)",
            "Show",
            ['Class == "Augment"'],
            style_tuple=st_t,
            font_size=f_sz,
            sound_id=s_id,
            sound_vol=int(vol * 0.6),
            sounds_enabled=snd_on,
        )
    else:
        _emit_rule(lines, "[7] RUNAS/AUGMENTS OCULTOS POR CHECKLIST", "Hide", ['Class == "Augment"'], font_size=20, disable_sound=True)

    # [8] Objetos Únicos (Naranjas) + Destacado de únicos de tu build
    if cfg.show_uniques:
        if cfg.highlight_build_uniques and unique_drop_bases:
            st_ub, f_ub, s_ub = _style_for("unique_build", 43, 6)
            _emit_rule(
                lines,
                "[8] ÚNICOS NARANJAS CLAVE DE TU BUILD / JEFE TIER S",
                "Show",
                ["Rarity == Unique", f"BaseType == {_quote_list(unique_drop_bases)}"],
                style_tuple=st_ub,
                font_size=f_ub,
                sound_id=s_ub,
                sound_vol=min(300, vol + 40),
                sounds_enabled=snd_on,
            )
        st_u, f_u, s_u = _style_for("unique", 39, 3)
        _emit_rule(
            lines,
            "[8b] TODOS LOS DEMÁS ÚNICOS (NARANJAS)",
            "Show",
            ["Rarity == Unique"],
            style_tuple=st_u,
            font_size=f_u,
            sound_id=s_u,
            sound_vol=int(vol * 0.85),
            sounds_enabled=snd_on,
        )
    else:
        _emit_rule(
            lines,
            "[8] ÚNICOS OCULTOS POR CHECKLIST",
            "Hide",
            ["Rarity == Unique"],
            font_size=20,
            disable_sound=True,
        )

    # [8c] Bases Blancas para Orb of Chance (Astramentis, Headhunter, etc.)
    if cfg.show_chance_bases and chance_bases:
        st_ch, f_ch, s_ch = _style_for("chance", 36, 1)
        _emit_rule(
            lines,
            "[8c] BASES BLANCAS PARA ORB OF CHANCE (ÚNICOS TIER S)",
            "Show",
            ["Rarity == Normal", f"BaseType == {_quote_list(chance_bases)}"],
            style_tuple=st_ch,
            font_size=f_ch,
            sound_id=s_ch,
            sound_vol=int(vol * 0.7),
            sounds_enabled=snd_on,
        )

    # [9] Bases de Crafteo para tu Build (iLvl >= min_craft_ilvl)
    if cfg.show_build_craft_bases and craft_bases:
        st_cb, f_cb, s_cb = _style_for("craft_base", 39, 1)
        _emit_rule(
            lines,
            f"[9] BASES DE CRAFTEO PARA TU BUILD (iLvl >= {cfg.min_craft_ilvl})",
            "Show",
            [f"ItemLevel >= {cfg.min_craft_ilvl}", f"BaseType == {_quote_list(craft_bases)}"],
            style_tuple=st_cb,
            font_size=f_cb,
            sound_id=s_cb,
            sound_vol=int(vol * 0.75),
            sounds_enabled=snd_on,
        )

    # [10] Raros con UnidentifiedItemTier alto (igual que filtros pro de PoE 2)
    if cfg.show_tiered_rares:
        st_rt, f_rt, s_rt = _style_for("rare_tiered", 35, 2)
        _emit_rule(
            lines,
            f"[10] EQUIPO IDENTIFICABLE POR TIER (UnidentifiedItemTier >= {cfg.min_unid_tier})",
            "Show",
            [
                'Class == "Body Armours" "Helmets" "Gloves" "Boots" "Daggers" "Two Hand Maces" "One Hand Maces" "Bows" "Crossbows" "Wands" "Sceptres" "Quarterstaves" "Staves" "Spears" "Foci"',
                "Rarity >= Magic",
                "Rarity <= Rare",
                f"UnidentifiedItemTier >= {cfg.min_unid_tier}",
            ],
            style_tuple=st_rt,
            font_size=f_rt,
            sound_id=s_rt,
            sound_vol=int(vol * 0.55),
            sounds_enabled=snd_on,
        )

    # [11] Joyería, Jewels y Charms (en PoE 2 los Charms solo existen Normal/Magic/Unique)
    if cfg.show_jewelry_jewels:
        st_j, f_j, _s_j = _style_for("rare_tiered", 35, 0)
        _emit_rule(
            lines,
            "[11] ANILLOS, AMULETOS, CINTURONES Y JEWELS",
            "Show",
            [
                "Rarity >= Rare",
                'Class == "Rings" "Amulets" "Belts" "Jewels"',
            ],
            style_tuple=st_j,
            font_size=f_j,
        )
        _emit_rule(
            lines,
            "[11b] CHARMS (NORMAL / MÁGICO)",
            "Show",
            [
                "Rarity <= Magic",
                'Class == "Charms"',
            ],
            style_tuple=st_j,
            font_size=max(30, f_j - 2),
        )

    # [12] Frascos Endgame
    if cfg.show_endgame_flasks:
        _emit_rule(
            lines,
            "[12] FRASCOS ULTIMATE (VIDA Y MANÁ)",
            "Show",
            [
                'Class == "Life Flasks" "Mana Flasks"',
                'BaseType == "Ultimate Life Flask" "Ultimate Mana Flask"',
                "Rarity <= Rare",
            ],
            font_size=32,
        )

    # [13] Oro por tamaño de pila (StackSize)
    if cfg.show_gold:
        big_gold = max(1500, cfg.min_gold_stack * 2)
        _emit_rule(
            lines,
            f"[13] ORO GRANDE (>= {big_gold})",
            "Show",
            [f"StackSize >= {big_gold}", 'Class == "Stackable Currency"', 'BaseType == "Gold"'],
            font_size=32,
        )
        if cfg.min_gold_stack > 0:
            _emit_rule(
                lines,
                f"[13b] ORO VISIBLE (>= {cfg.min_gold_stack})",
                "Show",
                [f"StackSize >= {cfg.min_gold_stack}", 'Class == "Stackable Currency"', 'BaseType == "Gold"'],
                font_size=28,
            )
            _emit_rule(
                lines,
                f"[13c] OCULTAR ORO PEQUEÑO (< {cfg.min_gold_stack})",
                "Hide",
                [f"StackSize < {cfg.min_gold_stack}", 'Class == "Stackable Currency"', 'BaseType == "Gold"'],
                font_size=20,
                disable_sound=True,
            )
        else:
            _emit_rule(
                lines,
                "[13b] TODO EL ORO VISIBLE",
                "Show",
                ['Class == "Stackable Currency"', 'BaseType == "Gold"'],
                font_size=28,
            )
    else:
        _emit_rule(
            lines,
            "[13] ORO OCULTO POR CHECKLIST",
            "Hide",
            ['Class == "Stackable Currency"', 'BaseType == "Gold"'],
            font_size=20,
            disable_sound=True,
        )

    # [14] Currency básica restante
    if cfg.show_low_currency:
        _emit_rule(
            lines,
            "[14] CURRENCY BÁSICA (Transmutation, Augmentation, Shards...)",
            "Show",
            ['Class == "Stackable Currency"'],
            font_size=33,
        )
    else:
        _emit_rule(
            lines,
            "[14] CURRENCY BÁSICA OCULTA",
            "Hide",
            ['Class == "Stackable Currency"'],
            font_size=20,
            disable_sound=True,
        )

    # [15] Desguace (Salvage Bench: Sockets / Quality)
    if cfg.show_salvage_items:
        _emit_rule(
            lines,
            "[15] DESGUACE: ENGARCES (>= 1) Y CALIDAD (>= 10%)",
            "Show",
            ["Sockets >= 1", "Rarity <= Rare"],
            font_size=32,
        )
        _emit_rule(
            lines,
            "",
            "Show",
            ["Quality >= 10", "Rarity <= Rare"],
            font_size=32,
        )

    # [16] Reglas extra importadas por el usuario
    if cfg.extra_raw_rules and cfg.extra_raw_rules.strip():
        lines.extend([
            "# [16] REGLAS EXTRA IMPORTADAS",
            cfg.extra_raw_rules.strip(),
            "",
        ])

    # [17] Basura final según perfil/checklist
    if cfg.hide_normal_magic_junk:
        if cfg.strictness == "uber":
            _emit_rule(lines, "[17] MODO UBER: ocultar equipo <= Raro", "Hide", ["Rarity <= Rare"], font_size=20, disable_sound=True)
        else:
            _emit_rule(
                lines,
                "[17] OCULTAR BASURA NORMAL / MÁGICA",
                "Hide",
                ["Rarity <= Magic", "ItemLevel >= 20" if cfg.strictness == "balanced" else "ItemLevel >= 1"],
                font_size=21,
                disable_sound=True,
            )
    else:
        _emit_rule(lines, "[17] MOSTRAR TODO (sin ocultar blancos/azules)", "Show", ["Rarity >= Normal"], font_size=30)

    return "\n".join(lines).strip() + "\n"


# ==============================================================================
# VALIDADOR DE SINTAXIS PoE 2 (.filter)
# ==============================================================================
_VALID_FILTER_KEYWORDS = {
    "AnyEnchantment", "AreaLevel", "BaseType", "Class", "Corrupted", "DisableDropSound",
    "HasExplicitMod", "HasVaalUniqueMod", "Height", "Identified", "IsVaalUnique",
    "ItemLevel", "MinimapIcon", "Mirrored", "PlayAlertSound", "PlayEffect", "Quality",
    "Rarity", "SetBackgroundColor", "SetBorderColor", "SetFontSize", "SetTextColor",
    "Sockets", "StackSize", "UnidentifiedItemTier", "WaystoneTier", "Width",
    "CustomAlertSound", "Continue",
}


DEPRECATED_POE2_BASETYPE_TOKENS: tuple[str, ...] = ("Distilled", "Expert ", "Advanced ")
INVALID_POE2_CLASSES: set[str] = {
    "Shields",
    "Claws",
    "One Hand Axes",
    "Two Hand Axes",
    "Thrusting One Hand Swords",
}


def sanitize_legacy_poe2_filter_text(raw: str) -> tuple[str, list[str]]:
    """Limpia tokens obsoletos de PoE 2 0.x (ej. 'Distilled') en filtros importados para evitar error de carga."""
    notes: list[str] = []
    out_lines: list[str] = []
    removed_distilled = 0
    for line in (raw or "").splitlines():
        s = line.strip()
        if s.startswith("BaseType") and '"Distilled"' in line:
            cleaned = re.sub(r'\s*"Distilled"\s*', " ", line)
            cleaned = re.sub(r"\s{2,}", " ", cleaned).rstrip()
            if '"Liquid "' not in cleaned and '"Liquid"' not in cleaned:
                cleaned = f'{cleaned} "Liquid "'
            out_lines.append(cleaned)
            removed_distilled += 1
        else:
            out_lines.append(line)
    if removed_distilled:
        notes.append(f"reemplazado 'Distilled' por 'Liquid ' en {removed_distilled} línea(s)")
    return "\n".join(out_lines), notes


def validate_poe2_filter_text(text: str) -> tuple[bool, list[str], int]:
    """Comprueba sintaxis básica de un archivo .filter de PoE 2. Devuelve (ok, warnings, rule_count)."""
    warnings: list[str] = []
    rule_count = 0
    for idx, raw in enumerate((text or "").splitlines(), 1):
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        if s in ("Show", "Hide", "Minimal"):
            rule_count += 1
            continue
        if s.count('"') % 2 != 0:
            warnings.append(f"Línea {idx}: comillas desbalanceadas.")
        parts = s.split()
        kw = parts[0]
        if kw not in _VALID_FILTER_KEYWORDS:
            warnings.append(f"Línea {idx}: palabra clave no reconocida '{kw}'.")
        elif kw == "BaseType":
            quoted = re.findall(r'"([^"]*)"', s)
            if not quoted and len(parts) < 2:
                warnings.append(f"Línea {idx}: BaseType vacío.")
            for tok in quoted:
                for dep in DEPRECATED_POE2_BASETYPE_TOKENS:
                    if dep.lower() in tok.lower():
                        warnings.append(
                            f"Línea {idx}: BaseType obsoleto en PoE 2 ('{tok}') — PoE 2 rechazará el filtro."
                        )
                        break
        elif kw == "Class":
            quoted = re.findall(r'"([^"]*)"', s)
            if not quoted and len(parts) < 2:
                warnings.append(f"Línea {idx}: Class vacío.")
            for cls_name in quoted:
                if cls_name in INVALID_POE2_CLASSES:
                    warnings.append(
                        f"Línea {idx}: Class no válida en PoE 2 ('{cls_name}')."
                    )
        elif kw == "Rarity":
            valid_rarities = {"Normal", "Magic", "Rare", "Unique"}
            valid_ops = {"=", "==", "!=", "<", "<=", ">", ">="}
            args = parts[1:]
            if len(args) == 1 and args[0] in valid_rarities:
                pass
            elif len(args) == 2 and args[0] in valid_ops and args[1] in valid_rarities:
                pass
            else:
                warnings.append(
                    f"Línea {idx}: sintaxis Rarity inválida en PoE 2 ('{s}') — usa un solo valor con operador (ej. 'Rarity <= Rare')."
                )
        elif kw == "SetFontSize":
            try:
                fv = int(parts[1])
                if fv < 18 or fv > 45:
                    warnings.append(f"Línea {idx}: SetFontSize {fv} fuera de rango (18-45).")
            except (IndexError, ValueError):
                warnings.append(f"Línea {idx}: SetFontSize inválido.")
        elif kw in ("SetTextColor", "SetBorderColor", "SetBackgroundColor"):
            nums = parts[1:5]
            if len(nums) not in (3, 4):
                warnings.append(f"Línea {idx}: {kw} requiere 3 o 4 valores RGBA.")
            else:
                for n in nums:
                    if not n.isdigit() or not (0 <= int(n) <= 255):
                        warnings.append(f"Línea {idx}: valor RGBA inválido '{n}'.")
                        break
    return (len(warnings) == 0, warnings, rule_count)


# ==============================================================================
# MUESTRAS VISUALES PARA LA VISTA PREVIA TIPO SUELO DE PoE 2
# ==============================================================================
def get_filter_preview_samples(
    config: FilterConfig, build: Optional[BuildGuide]
) -> list[dict[str, Any]]:
    theme = FILTER_THEMES.get(config.color_theme, FILTER_THEMES["poe2_classic"])
    craft_bases, _unique_drop_bases, chance_bases = _collect_build_bases(build)
    sample_craft = craft_bases[0] if craft_bases else "Midnight Dirk"
    sample_chance = chance_bases[0] if chance_bases else "Stellar Amulet"
    sample_unique = (build.all_unique_items()[0] if (build and build.all_unique_items()) else "Goldrim")

    def _entry(label: str, cat: str, visible: bool, style_key: str, font_size: int, sound: bool = False) -> dict[str, Any]:
        txt_c, brd_c, bg_c, beam, icon, eff_font, eff_snd = _resolve_category_style(
            theme, config.category_overrides, style_key, font_size, 1 if sound else 0
        )
        return {
            "label": label,
            "category": cat,
            "visible": bool(visible),
            "text_rgb": txt_c,
            "border_rgb": brd_c,
            "bg_rgb": bg_c,
            "font_size": eff_font,
            "beam": beam if visible else "",
            "icon": icon if visible else "",
            "sound": bool(eff_snd > 0 and visible and config.sounds_enabled and config.sound_volume > 0),
            "sound_id": eff_snd if eff_snd > 0 else 1,
        }

    return [
        _entry("Divine Orb", "Currency Tier S", config.show_tier_s_currency, "tier_s", 44, sound=True),
        _entry("Exalted Orb", "Currency Tier A", config.show_tier_a_currency, "tier_a", 39, sound=True),
        _entry("Omen of Whittling", "Presagio Tier S", config.show_omens, "omen_s", 42, sound=True),
        _entry("Waystone (Tier 15)", "Mapa Endgame", config.show_waystones and config.min_waystone_tier <= 15, "waystone_hi", 40, sound=True),
        _entry("Uncut Skill Gem (Level 20)", "Gema Alta", config.show_uncut_gems, "gem_hi", 41, sound=True),
        _entry(f"{sample_unique} ({sample_chance})", "Único de tu Build", config.show_uniques and config.highlight_build_uniques, "unique_build", 43, sound=True),
        _entry(f"{sample_chance} (Normal)", "Base Chance Orb", config.show_chance_bases, "chance", 36, sound=True),
        _entry(f"{sample_craft} (iLvl {config.min_craft_ilvl})", "Base Crafteo Build", config.show_build_craft_bases, "craft_base", 39, sound=True),
        _entry("Breachstone / Pinnacle Key", "Llave Endgame", config.show_endgame_keys, "endgame_key", 40, sound=True),
        _entry("Greater Iron Rune", "Runa / Augment", config.show_augments, "augment", 35, sound=True),
        _entry(f"{max(500, config.min_gold_stack)}x Gold", "Oro", config.show_gold, "rare_tiered", 31, sound=False),
        _entry("Random White Club (Basura)", "Normal / Mágico", not config.hide_normal_magic_junk, "augment", 22, sound=False),
    ]


# ==============================================================================
# SIMULADOR DE DROPS SOBRE EL FILTRO ACTUAL (.filter)
# ==============================================================================
_RARITY_RANK = {"normal": 0, "magic": 1, "rare": 2, "unique": 3}


def _eval_num_cond(actual: int, op: str, target: int) -> bool:
    if op == ">=":
        return actual >= target
    if op == "<=":
        return actual <= target
    if op == ">":
        return actual > target
    if op == "<":
        return actual < target
    return actual == target


def _parse_filter_blocks(filter_text: str) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    cur: Optional[dict[str, Any]] = None
    last_comment = ""
    for raw in (filter_text or "").splitlines():
        s = raw.strip()
        if not s:
            continue
        if s.startswith("#"):
            last_comment = s.lstrip("#").strip()
            continue
        if s in ("Show", "Hide", "Minimal"):
            if cur is not None:
                blocks.append(cur)
            cur = {"action": s, "comment": last_comment, "conds": [], "styles": {}, "continue": False}
            last_comment = ""
            continue
        if cur is None:
            continue
        if s == "Continue":
            cur["continue"] = True
        elif s.startswith(("SetTextColor", "SetBorderColor", "SetBackgroundColor", "SetFontSize", "PlayEffect", "MinimapIcon", "PlayAlertSound", "DisableDropSound")):
            parts = s.split(None, 1)
            cur["styles"][parts[0]] = parts[1] if len(parts) > 1 else ""
        else:
            cur["conds"].append(s)
    if cur is not None:
        blocks.append(cur)
    return blocks


def _block_matches_drop(block: dict[str, Any], drop: dict[str, Any]) -> bool:
    for cond in block["conds"]:
        toks = cond.split(None, 1)
        kw = toks[0]
        rest = toks[1] if len(toks) > 1 else ""
        if kw in ("Class", "BaseType"):
            exact = rest.startswith("==")
            val_str = rest[2:].strip() if exact else (rest[1:].strip() if rest.startswith("=") else rest)
            quoted = re.findall(r'"([^"]+)"', val_str)
            if not quoted:
                quoted = val_str.split()
            actual = str(drop.get("item_class" if kw == "Class" else "base_type") or "").strip().lower()
            if not actual:
                return False
            if exact:
                if actual not in {q.lower() for q in quoted}:
                    return False
            else:
                if not any(q.lower() in actual for q in quoted):
                    return False
        elif kw == "Rarity":
            m = re.match(r"^(>=|<=|==|>|<|=)\s*(\w+)$", rest)
            if m:
                op = "==" if m.group(1) == "=" else m.group(1)
                a_r = _RARITY_RANK.get(str(drop.get("rarity") or "rare").lower(), 2)
                t_r = _RARITY_RANK.get(m.group(2).lower(), 0)
                if not _eval_num_cond(a_r, op, t_r):
                    return False
            else:
                allowed = {x.lower() for x in rest.split()}
                if str(drop.get("rarity") or "rare").lower() not in allowed:
                    return False
        elif kw in ("ItemLevel", "AreaLevel", "WaystoneTier", "StackSize", "Sockets", "Quality", "UnidentifiedItemTier"):
            m = re.match(r"^(>=|<=|==|>|<|=)\s*(\d+)$", rest)
            if not m:
                continue
            key_map = {
                "ItemLevel": "ilvl",
                "AreaLevel": "area_level",
                "WaystoneTier": "waystone_tier",
                "StackSize": "stack_size",
                "Sockets": "sockets",
                "Quality": "quality",
                "UnidentifiedItemTier": "unid_tier",
            }
            if not _eval_num_cond(int(drop.get(key_map[kw], 0) or 0), m.group(1), int(m.group(2))):
                return False
    return True


def _parse_rgba_str(s: str, default: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    nums = [int(x) for x in re.findall(r"\d+", s or "")]
    if len(nums) == 3:
        return (nums[0], nums[1], nums[2], 255)
    if len(nums) >= 4:
        return (nums[0], nums[1], nums[2], nums[3])
    return default


def simulate_drop_in_filter(
    filter_text: str,
    *,
    item_class: str = "",
    base_type: str = "",
    rarity: str = "Rare",
    ilvl: int = 75,
    area_level: int = 79,
    waystone_tier: int = 0,
    stack_size: int = 1,
    sockets: int = 0,
    quality: int = 0,
    unid_tier: int = 0,
) -> dict[str, Any]:
    """Evalúa un objeto simulado contra el texto .filter y devuelve la regla ganadora y su estilo."""
    drop = {
        "item_class": item_class,
        "base_type": base_type,
        "rarity": rarity,
        "ilvl": ilvl,
        "area_level": area_level,
        "waystone_tier": waystone_tier,
        "stack_size": stack_size,
        "sockets": sockets,
        "quality": quality,
        "unid_tier": unid_tier,
    }
    res: dict[str, Any] = {
        "matched": False,
        "action": "Show",
        "rule_comment": "Sin regla específica (comportamiento por defecto de PoE 2)",
        "font_size": 32,
        "text_rgb": (200, 200, 200, 255),
        "border_rgb": (100, 100, 100, 255),
        "bg_rgb": (20, 20, 24, 230),
        "beam": "",
        "icon": "",
        "sound": "",
    }
    for block in _parse_filter_blocks(filter_text):
        if _block_matches_drop(block, drop):
            st = block["styles"]
            res["matched"] = True
            res["action"] = block["action"]
            res["rule_comment"] = block["comment"] or block["action"]
            if "SetFontSize" in st:
                m_f = re.search(r"\d+", st["SetFontSize"])
                if m_f:
                    res["font_size"] = int(m_f.group(0))
            if "SetTextColor" in st:
                res["text_rgb"] = _parse_rgba_str(st["SetTextColor"], res["text_rgb"])
            if "SetBorderColor" in st:
                res["border_rgb"] = _parse_rgba_str(st["SetBorderColor"], res["border_rgb"])
            if "SetBackgroundColor" in st:
                res["bg_rgb"] = _parse_rgba_str(st["SetBackgroundColor"], res["bg_rgb"])
            if "PlayEffect" in st:
                res["beam"] = st["PlayEffect"].strip()
            if "MinimapIcon" in st:
                res["icon"] = st["MinimapIcon"].strip()
            if "DisableDropSound" in st:
                res["sound"] = ""
            elif "PlayAlertSound" in st:
                res["sound"] = st["PlayAlertSound"].strip()
            if not block["continue"]:
                break
    return res


# ==============================================================================
# PERFILES PORTABLES DE BUILD (1 CLIC: POE2B1:...)
# ==============================================================================
PORTABLE_PREFIX = "POE2B1:"


def encode_portable_build_code(build: BuildGuide) -> str:
    """Empaqueta una build completa (sin datos personales) en un código compartible."""
    payload = build.to_dict()
    payload["assigned_character"] = ""
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    comp = zlib.compress(raw, level=9)
    b64 = base64.urlsafe_b64encode(comp).decode("ascii").rstrip("=")
    return PORTABLE_PREFIX + b64


def decode_portable_build_code(raw_text: str) -> BuildGuide:
    """Decodifica un código POE2B1:..., un JSON de BuildGuide o un perfil poe2-companion-profile-v1."""
    s = (raw_text or "").strip()
    if not s:
        raise ValueError("Texto vacío.")

    if s.startswith(PORTABLE_PREFIX):
        b64 = s[len(PORTABLE_PREFIX) :].strip()
        pad = (-len(b64)) % 4
        if pad:
            b64 += "=" * pad
        data_bytes = zlib.decompress(base64.urlsafe_b64decode(b64.encode("ascii")))
        obj = json.loads(data_bytes.decode("utf-8"))
        if isinstance(obj, dict):
            obj["assigned_character"] = ""
            return BuildGuide.from_dict(obj)
        raise ValueError("Código POE2B1 inválido.")

    if s.startswith("{"):
        obj = json.loads(s)
        if isinstance(obj, dict):
            if "build" in obj and isinstance(obj["build"], dict):
                obj = obj["build"]
            obj["assigned_character"] = ""
            return BuildGuide.from_dict(obj)
    raise ValueError("El texto no es un código POE2B1:... ni un JSON de build válido.")
