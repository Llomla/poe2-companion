"""
Generador avanzado de Filtros de Loot oficiales (.filter) para Path of Exile 2 (1.0.1)
con progresión dinámica (AreaLevel / DropLevel / BaseArmour / BaseEvasion / BaseEnergyShield),
economía completa de PoE 2 1.0.1, escalado por StackSize, drops excepcionales (Quality/Sockets),
desguace compacto (Width/Height), atenuación de raros/únicos baratos, personalización total de
colores/sonidos/rayos/iconos, prioridad reordenable de secciones, reglas propias y simulador de drops.

Además incluye el codificador/decodificador de Perfiles Portables de Build (POE2B1:...).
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
    "mageblood": "Heavy Belt",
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
    "lavianga's spirits": "Gargantuan Mana Flask",
    "sine aequo": "Grand Bracers",
    "kalandra's touch": "Ring",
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
    "Obsidian Dagger",
    "Cinquedea",
]

DEFAULT_CHANCE_BASES: list[str] = [
    "Stellar Amulet",
    "Heavy Belt",
    "Utility Belt",
    "Sapphire Ring",
    "Silk Robe",
]

# ==============================================================================
# CATÁLOGOS DE ENFOQUE DE ARMA / DEFENSA (AUTO O MANUAL PARA CUALQUIER BUILD)
# ==============================================================================
ALL_WEAPON_OFFHAND_CLASSES: list[str] = [
    "Daggers", "Bows", "Crossbows", "One Hand Maces", "Two Hand Maces",
    "One Hand Swords", "Two Hand Swords", "Quarterstaves", "Sceptres",
    "Spears", "Talismans", "Staves", "Wands", "Traps",
    "Tower Shields", "Crest Shields", "Targes", "Bucklers", "Foci", "Quivers",
]

WEAPON_FOCUS_OPTIONS: list[tuple[str, str]] = [
    ("auto", "Auto (según mi build)"),
    ("all", "Todas las armas"),
    ("daggers", "Dagas"),
    ("bows", "Arcos + Carcaj"),
    ("crossbows", "Ballestas"),
    ("maces", "Mazas (1M/2M)"),
    ("quarterstaves", "Bastones (Quarterstaff)"),
    ("spears", "Lanzas + Escudo Ligero"),
    ("swords", "Espadas (1M/2M)"),
    ("wands", "Varitas + Foco"),
    ("sceptres", "Cetros + Escudo/Foco"),
    ("staves", "Báculos (Staves)"),
    ("talismans", "Talismanes"),
]

WEAPON_CLASS_MAP: dict[str, list[str]] = {
    "all": list(ALL_WEAPON_OFFHAND_CLASSES),
    "daggers": ["Daggers"],
    "bows": ["Bows", "Quivers"],
    "crossbows": ["Crossbows"],
    "maces": ["One Hand Maces", "Two Hand Maces"],
    "quarterstaves": ["Quarterstaves"],
    "spears": ["Spears", "Bucklers", "Targes"],
    "swords": ["One Hand Swords", "Two Hand Swords"],
    "wands": ["Wands", "Foci"],
    "sceptres": ["Sceptres", "Foci", "Crest Shields", "Tower Shields"],
    "staves": ["Staves"],
    "talismans": ["Talismans"],
}

WEAPON_TOP_CRAFT_BASES: dict[str, list[str]] = {
    "daggers": ["Obsidian Dagger", "Cinquedea", "Midnight Dirk", "Ritual Dagger"],
    "bows": ["Gemini Bow", "Warmonger Bow", "Obliterator Bow", "Primed Quiver", "Visceral Quiver"],
    "crossbows": ["Siege Crossbow", "Desolate Crossbow", "Dyad Crossbow", "Gemini Crossbow"],
    "maces": ["Ruination Maul", "Leaden Greathammer", "Massive Greathammer", "Marauding Mace", "Execratus Hammer"],
    "quarterstaves": ["Barrier Quarterstaff", "Gothic Quarterstaff", "Razor Quarterstaff", "Bolting Quarterstaff"],
    "spears": ["Grand Spear", "Akoyan Spear", "Seaglass Spear", "Spiked Spear"],
    "swords": ["Imperial Sword", "Falchion", "Claymore", "Greatsword"],
    "wands": ["Siphoning Wand", "Attuned Wand", "Volatile Wand", "Galvanic Wand", "Tasalian Focus", "Runed Focus"],
    "sceptres": ["Rattling Sceptre", "Omen Sceptre", "Stoic Sceptre", "Shrine Sceptre"],
    "staves": ["Chiming Staff", "Voltaic Staff", "Gelid Staff", "Pyrophyte Staff"],
    "talismans": ["Jade Talisman", "Ashbark Talisman", "Fang Talisman"],
}

WEAPON_SELECTABLE_BASES: dict[str, list[str]] = {
    "daggers": ["Obsidian Dagger", "Cinquedea", "Midnight Dirk", "Ritual Dagger", "Plate Piercer", "Ornate Knife", "Crescent Dagger"],
    "bows": ["Gemini Bow", "Warmonger Bow", "Obliterator Bow", "Primed Quiver", "Visceral Quiver", "Broadhead Quiver"],
    "crossbows": ["Siege Crossbow", "Desolate Crossbow", "Dyad Crossbow", "Gemini Crossbow", "Infernal Crossbow"],
    "maces": ["Ruination Maul", "Leaden Greathammer", "Massive Greathammer", "Marauding Mace", "Execratus Hammer", "Forge Maul"],
    "quarterstaves": ["Barrier Quarterstaff", "Gothic Quarterstaff", "Razor Quarterstaff", "Bolting Quarterstaff", "Crescent Quarterstaff"],
    "spears": ["Grand Spear", "Akoyan Spear", "Seaglass Spear", "Spiked Spear", "Winged Spear"],
    "swords": ["Imperial Sword", "Falchion", "Claymore", "Greatsword", "Ancestral Sword"],
    "wands": ["Siphoning Wand", "Attuned Wand", "Volatile Wand", "Galvanic Wand", "Tasalian Focus", "Runed Focus"],
    "sceptres": ["Rattling Sceptre", "Omen Sceptre", "Stoic Sceptre", "Shrine Sceptre"],
    "staves": ["Chiming Staff", "Voltaic Staff", "Gelid Staff", "Pyrophyte Staff"],
    "talismans": ["Jade Talisman", "Ashbark Talisman", "Fang Talisman", "Voltfang Talisman"],
}

DEFENSE_FOCUS_OPTIONS: list[tuple[str, str]] = [
    ("auto", "Auto (según mi build)"),
    ("all", "Todas las defensas"),
    ("armour", "Armadura (AR)"),
    ("evasion", "Evasión (EV)"),
    ("es", "Escudo Energía (ES)"),
    ("ev_es", "Evasión / ES (EV+ES)"),
    ("arm_ev", "Armadura / Evasión (AR+EV)"),
    ("arm_es", "Armadura / ES (AR+ES)"),
]

ARMOUR_DEFENSE_BASES: dict[str, list[str]] = {
    "armour": ["Abyssal Cuirass", "Warlord Cuirass", "Ornate Plate", "Imperial Greathelm", "Massive Mitts", "Tasalian Greaves"],
    "evasion": ["Slipstrike Vest", "Falconer's Jacket", "Freebooter Cap", "Stalking Bracers", "Drakeskin Boots"],
    "es": ["Vile Robe", "Enlightened Robe", "Kamasan Tiara", "Ancestral Tiara", "Sirenscale Gloves", "Sekhema Sandals"],
    "ev_es": ["Austere Garb", "Sleek Jacket", "Falconer's Jacket", "Ancestral Tiara", "Kamasan Tiara", "Secured Wraps", "Daggerfoot Shoes"],
    "arm_ev": ["Death Mail", "Thane Mail", "Cryptic Helm", "Blacksteel Gauntlets", "Blacksteel Sabatons"],
    "arm_es": ["Zenith Vestments", "Grand Regalia", "Divine Crown", "Adherent Cuffs", "Grand Cuisses"],
}

ARMOUR_CLASSES: list[str] = ["Body Armours", "Helmets", "Gloves", "Boots"]

# ==============================================================================
# ECONOMÍA Y CONTENIDO DE PoE 2 1.0.1
# ==============================================================================
POE2_1_0_1_BLOODVIAL_TIER_S: list[str] = [
    "Bloodvial of Eldra", "Bloodvial of Komaki", "Bloodvial of Rithva", "Bloodvial of Sevira",
    "Eternal Gold", "Mark of Silas", "Sovereign Iron", "Undying Hide",
]
POE2_1_0_1_BLOODVIAL_TIER_A: list[str] = [
    "Auric Gold", "Incurable Hide", "Raw Bloodstone", "Sanguine Iron", "Vermilion Gold",
]
POE2_1_0_1_BLOODVIAL_TIER_B: list[str] = [
    "Crimson Iron", "Sanguar Oil", "Sanguar Resin", "Sanguar Thread", "Scarlet Hide",
]
POE2_1_0_1_WOMBGIFT_TIER_S: list[str] = ["Revelatory Wombgift"]
POE2_1_0_1_WOMBGIFT_TIER_B: list[str] = [
    "Banded Wombgift", "Lavish Wombgift", "Ornate Wombgift", "Signet Wombgift",
]
POE2_1_0_1_ALLOY_TIER_S: list[str] = ["Celestial Alloy", "Swift Alloy", "Transcendent Alloy"]
POE2_1_0_1_ALLOY_TIER_A: list[str] = [
    "Sovereign Alloy", "Adaptive Alloy", "Prismatic Alloy", "Runic Alloy",
    "The Runebinder's Alloy", "The Runefather's Alloy",
]
POE2_1_0_1_FLUX: list[str] = [
    "Perfect Flux", "Void Flux", "Blazing Flux", "Chilling Flux", "Crackling Flux",
]
POE2_1_0_1_IDOLS: list[str] = [
    "Idol of Sirrius", "Idol of Eeshta", "Idol of Ralakesh", "Idol of Estazunti",
    "Rabbit Idol", "Fox Idol", "Hawk Idol",
]
POE2_1_0_1_SAGAS: list[str] = [
    "Aldur's Saga", "Olroth's Saga", "Uhtred's Saga", "Medved's Saga", "Vorana's Saga", "Head of the King",
]
POE2_1_0_1_LINEAGE_SUPPORTS: list[str] = [
    "Sevira's Devotion", "Sevira's Malice", "Greatwolf's Bane", "Rakiata's Flow",
    "Atalui's Bloodletting", "Uhtred's Exodus", "Uhtred's Omen", "Garukhan's Resolve",
    "Rigwald's Ferocity", "Dialla's Desire", "Vilenta's Propulsion", "Arbiter's Ignition",
    "Sione's Temper", "Kulemak's Dominion",
]
POE2_1_0_1_RELIQUARY_KEYS_S: list[str] = [
    "Olroth's Reliquary Key", "Ritualistic Reliquary Key", "Tangmazu's Reliquary Key",
    "The Arbiter's Reliquary Key", "The Trialmaster's Reliquary Key",
    "Xesht's Reliquary Key", "Zarokh's Reliquary Key",
]
POE2_1_0_1_RELIQUARY_KEYS_A: list[str] = ["Twilight Reliquary Key"]

POE2_1_0_1_TABLETS_S: list[str] = [
    "Abyss Tablet", "An Audience with the King", "Breach Tablet", "Breachlord Sac",
    "Breachstone", "Call of the Shadows", "Cowardly Fate", "Deadly Fate",
    "Idol of Estazunti", "Kulemak's Invitation", "Origin Cradle", "Origin Spark",
    "Raven's Reflection", "Simulacrum", "The Triskelion Reforged", "Victorious Fate",
]
POE2_1_0_1_TABLETS_A: list[str] = [
    "Delirium Tablet", "Expedition Tablet", "Irradiated Tablet",
    "Overseer Tablet", "Ritual Tablet", "Sacred Bloom", "Temple Tablet",
]

POE2_1_0_1_LIQUIDS_S: list[str] = [
    "Concentrated Liquid Isolation", "Ancient Potent Liquid Contempt",
    "Ancient Potent Liquid Melancholy", "Concentrated Liquid Fear",
    "Concentrated Liquid Suffering", "Potent Liquid Contempt", "Potent Liquid Ferocity",
]
POE2_1_0_1_LIQUIDS_A: list[str] = [
    "Ancient Concentrated Liquid Isolation", "Liquid Despair", "Liquid Disgust",
    "Ancient Concentrated Liquid Fear", "Ancient Concentrated Liquid Suffering",
    "Ancient Diluted Liquid Ire", "Ancient Potent Liquid Ferocity", "Potent Liquid Melancholy",
]
POE2_1_0_1_LIQUIDS_B: list[str] = [
    "Ancient Diluted Liquid Greed", "Ancient Diluted Liquid Guilt",
    "Ancient Liquid Despair", "Ancient Liquid Disgust", "Ancient Liquid Envy",
    "Ancient Liquid Paranoia", "Diluted Liquid Greed", "Diluted Liquid Guilt",
    "Liquid Envy", "Liquid Paranoia", "Diluted Liquid Ire",
]

POE2_1_0_1_CATALYSTS_S: list[str] = [
    "Refined Reaver Catalyst", "Refined Sibilant Catalyst",
    "Refined Necrotic Catalyst", "Refined Tul's Catalyst", "Sibilant Catalyst",
]
POE2_1_0_1_CATALYSTS_A: list[str] = [
    "Esh's Catalyst", "Necrotic Catalyst", "Reaver Catalyst",
    "Refined Adaptive Catalyst", "Refined Carapace Catalyst", "Refined Chayula's Catalyst",
    "Refined Esh's Catalyst", "Refined Flesh Catalyst", "Refined Neural Catalyst",
    "Refined Skittering Catalyst", "Refined Uul-Netol's Catalyst", "Refined Xoph's Catalyst",
    "Skittering Catalyst", "Tul's Catalyst", "Xoph's Catalyst",
]
POE2_1_0_1_CATALYSTS_B: list[str] = [
    "Adaptive Catalyst", "Carapace Catalyst", "Chayula's Catalyst",
    "Flesh Catalyst", "Neural Catalyst", "Uul-Netol's Catalyst",
]

POE2_1_0_1_ESSENCES_S: list[str] = [
    "Essence of Horror", "Essence of Hysteria", "Essence of Insanity",
    "Essence of the Breach", "Perfect Essence of Electricity", "Perfect Essence of Haste",
]
POE2_1_0_1_ESSENCES_A: list[str] = [
    "Essence of Delirium", "Essence of Enhancement", "Essence of the Abyss",
    "Greater Essence of Opulence", "Perfect Essence of Abrasion", "Perfect Essence of Alacrity",
    "Perfect Essence of Battle", "Perfect Essence of Command", "Perfect Essence of Enhancement",
    "Perfect Essence of Flames", "Perfect Essence of Grounding", "Perfect Essence of Ice",
    "Perfect Essence of Insulation", "Perfect Essence of Opulence", "Perfect Essence of Ruin",
    "Perfect Essence of Seeking", "Perfect Essence of Sorcery", "Perfect Essence of Thawing",
    "Perfect Essence of the Body", "Perfect Essence of the Infinite", "Perfect Essence of the Mind",
]

POE2_1_0_1_BONES: list[str] = [
    "Ancient Jawbone", "Ancient Collarbone", "Ancient Rib",
    "Preserved Jawbone", "Preserved Collarbone", "Preserved Rib",
]

POE2_1_0_1_SOUL_CORES_S: list[str] = [
    "Soul Core of Azcapa", "Soul Core of Citaqualotl", "Soul Core of Zalatl",
    "Soul Core of Ticaba", "Soul Core of Tacati",
]
POE2_1_0_1_GREATER_RUNES: list[str] = [
    "Greater Iron Rune", "Greater Storm Rune", "Greater Desert Rune", "Greater Glacial Rune",
    "Greater Body Rune", "Greater Mind Rune", "Greater Rebirth Rune",
    "Greater Inspiration Rune", "Greater Stone Rune", "Greater Ward Rune",
    "Greater Adept Rune", "Greater Resolve Rune", "Greater Robust Rune",
]

HIGH_VALUE_UNIQUE_BASES: list[str] = [
    "Diamond", "Time-Lost Diamond", "Grand Regalia", "Sacrificial Regalia",
    "Heavy Belt", "Utility Belt", "Stellar Amulet", "Sapphire Ring", "Amethyst Ring",
    "Gold Ring", "Unset Ring", "Breach Ring", "Silk Robe", "Spiral Wraps",
    "Winged Dagger", "Golden Charm", "Gargantuan Mana Flask", "Anemic Flask",
    "Loaded Belt", "Scarlet Pendant", "Solar Amulet", "Jade Amulet", "Azure Amulet",
    "Plumed Cap", "Spired Greathelm",
]
LOW_VALUE_UNIQUE_BASES: list[str] = [
    "Twig Focus", "Wicker Tiara", "Suede Bracers", "Rough Greaves",
    "Laced Boots", "Straw Sandals", "Rusted Cuirass", "Leather Vest",
    "Tattered Robe", "Wooden Club", "Crude Bow",
    "Makeshift Crossbow", "Ashen Staff", "Withered Wand", "Splintered Tower Shield",
]

SPECIAL_JEWELLERY_BASES: list[str] = [
    "Prismatic Ring", "Amethyst Ring", "Breach Ring", "Refined Breach Ring",
    "Dusk Ring", "Gloam Ring", "Penumbra Ring", "Tenebrous Ring",
    "Solar Amulet", "Gold Amulet", "Pearlescent Amulet", "Stellar Amulet",
    "Absent Amulet", "Corona Amulet",
]

# Bandas progresivas de Uncut Gems (GemLevel, AreaLevel >= min, AreaLevel < max)
_UNCUT_GEM_BANDS: list[tuple[int, int, int]] = [
    (1, 1, 3), (2, 3, 6), (3, 6, 10), (4, 10, 14), (5, 14, 18), (6, 18, 22),
    (7, 22, 26), (8, 26, 31), (9, 31, 36), (10, 36, 41), (11, 41, 46),
    (12, 46, 52), (13, 52, 58), (14, 58, 64), (15, 64, 66), (16, 66, 72), (17, 72, 78),
]


# ==============================================================================
# PALETAS DE COLOR (TEMAS) — 23 CATEGORÍAS TOTALMENTE PERSONALIZABLES
# ==============================================================================
FILTER_THEMES: dict[str, dict[str, Any]] = {
    "poe2_classic": {
        "label": "Clásico PoE 2",
        "tier_s": ((255, 0, 0, 255), (255, 0, 0, 255), (255, 255, 255, 255), "Red", "Red Star"),
        "tier_a": ((255, 207, 132, 255), (255, 170, 40, 255), (56, 32, 12, 240), "Orange", "Orange Circle"),
        "content_s": ((20, 15, 8, 255), (255, 90, 60, 255), (232, 207, 146, 255), "Red", "Red Circle"),
        "content_a": ((232, 207, 146, 255), (232, 207, 146, 255), (107, 86, 54, 235), "Yellow", "Yellow Circle"),
        "omen_s": ((79, 0, 122, 255), (155, 60, 235, 255), (237, 233, 222, 240), "Purple", "Purple Circle"),
        "waystone_hi": ((255, 110, 80, 255), (255, 150, 70, 255), (44, 24, 18, 245), "Orange", "Orange Diamond"),
        "waystone": ((160, 232, 255, 255), (70, 185, 230, 255), (16, 36, 52, 235), "Cyan", "Cyan Diamond"),
        "lineage_gem": ((20, 15, 8, 255), (255, 255, 255, 255), (27, 182, 175, 255), "Cyan", "Cyan Star"),
        "gem_hi": ((79, 0, 122, 255), (185, 85, 255, 255), (237, 233, 222, 240), "Purple", "Purple Circle"),
        "gem": ((105, 235, 222, 255), (45, 170, 165, 255), (14, 34, 36, 235), "Cyan", "Cyan Triangle"),
        "unique_build": ((20, 15, 8, 255), (125, 255, 107, 255), (255, 180, 70, 255), "Green", "Green Star"),
        "unique_high": ((255, 230, 160, 255), (255, 120, 40, 255), (125, 36, 10, 250), "Orange", "Orange Star"),
        "unique": ((255, 140, 45, 255), (255, 125, 30, 255), (56, 22, 6, 245), "Brown", "Brown Star"),
        "unique_fade": ((195, 120, 70, 210), (110, 62, 28, 175), (26, 12, 6, 165), "", ""),
        "exceptional": ((20, 15, 8, 255), (125, 255, 107, 255), (125, 255, 107, 255), "Green", "Green Diamond"),
        "build_gear": ((232, 207, 146, 255), (125, 255, 107, 255), (40, 30, 15, 235), "Green", "Green Diamond"),
        "craft_base": ((255, 235, 155, 255), (52, 211, 153, 255), (14, 42, 28, 245), "Green", "Green Hexagon"),
        "chance": ((255, 245, 200, 255), (255, 145, 40, 255), (58, 30, 10, 240), "Orange", "Orange Square"),
        "endgame_key": ((200, 40, 40, 255), (255, 65, 65, 255), (240, 234, 222, 240), "Red", "Red Circle"),
        "augment": ((232, 207, 146, 255), (125, 255, 107, 255), (60, 48, 28, 230), "Yellow", "Yellow Circle"),
        "rare_tiered": ((232, 207, 146, 255), (125, 255, 107, 255), (86, 68, 42, 230), "Yellow", "Yellow Diamond"),
        "rare_fade": ((200, 170, 95, 210), (95, 80, 45, 145), (0, 0, 0, 140), "", ""),
        "custom": ((20, 20, 28, 255), (0, 240, 255, 255), (120, 245, 255, 245), "Cyan", "Cyan Star"),
    },
    "high_contrast": {
        "label": "Alto Contraste / Neón",
        "tier_s": ((255, 0, 85, 255), (255, 255, 0, 255), (255, 255, 255, 255), "Red", "Red Star"),
        "tier_a": ((10, 10, 10, 255), (255, 230, 0, 255), (255, 210, 0, 255), "Yellow", "Yellow Circle"),
        "content_s": ((0, 0, 0, 255), (255, 60, 0, 255), (255, 205, 80, 255), "Red", "Red Circle"),
        "content_a": ((255, 235, 110, 255), (255, 180, 0, 255), (55, 38, 0, 245), "Yellow", "Yellow Circle"),
        "omen_s": ((255, 255, 255, 255), (255, 0, 255, 255), (130, 0, 180, 255), "Purple", "Purple Circle"),
        "waystone_hi": ((255, 255, 255, 255), (255, 80, 0, 255), (170, 35, 0, 255), "Red", "Red Diamond"),
        "waystone": ((0, 255, 255, 255), (0, 220, 255, 255), (0, 45, 70, 250), "Cyan", "Cyan Diamond"),
        "lineage_gem": ((0, 0, 0, 255), (255, 255, 255, 255), (0, 255, 235, 255), "Cyan", "Cyan Star"),
        "gem_hi": ((15, 15, 20, 255), (255, 0, 255, 255), (245, 180, 255, 255), "Purple", "Purple Circle"),
        "gem": ((0, 255, 210, 255), (0, 255, 210, 255), (0, 45, 45, 245), "Cyan", "Cyan Triangle"),
        "unique_build": ((0, 0, 0, 255), (0, 255, 100, 255), (255, 175, 0, 255), "Green", "Green Star"),
        "unique_high": ((0, 0, 0, 255), (255, 255, 255, 255), (255, 115, 0, 255), "Orange", "Orange Star"),
        "unique": ((255, 200, 100, 255), (255, 120, 0, 255), (110, 35, 0, 255), "Orange", "Orange Star"),
        "unique_fade": ((210, 130, 65, 220), (140, 75, 20, 180), (35, 15, 5, 170), "", ""),
        "exceptional": ((0, 0, 0, 255), (0, 255, 120, 255), (0, 255, 120, 255), "Green", "Green Diamond"),
        "build_gear": ((255, 255, 200, 255), (0, 255, 100, 255), (15, 45, 25, 245), "Green", "Green Diamond"),
        "craft_base": ((0, 0, 0, 255), (0, 255, 130, 255), (120, 255, 190, 255), "Green", "Green Hexagon"),
        "chance": ((0, 0, 0, 255), (255, 160, 0, 255), (255, 210, 120, 255), "Orange", "Orange Square"),
        "endgame_key": ((255, 255, 255, 255), (255, 0, 80, 255), (185, 0, 40, 255), "Red", "Red Circle"),
        "augment": ((0, 255, 140, 255), (0, 255, 140, 255), (10, 45, 25, 245), "Green", "Green Circle"),
        "rare_tiered": ((255, 255, 120, 255), (0, 255, 100, 255), (45, 40, 0, 245), "Yellow", "Yellow Diamond"),
        "rare_fade": ((210, 190, 95, 210), (110, 100, 40, 150), (0, 0, 0, 150), "", ""),
        "custom": ((0, 0, 0, 255), (0, 255, 255, 255), (0, 255, 255, 255), "Cyan", "Cyan Star"),
    },
    "minimal_dark": {
        "label": "Oscuro Minimalista",
        "tier_s": ((255, 225, 150, 255), (255, 190, 85, 255), (50, 20, 20, 245), "Red", "Red Star"),
        "tier_a": ((240, 210, 145, 255), (185, 145, 70, 230), (24, 20, 16, 230), "Yellow", "Yellow Circle"),
        "content_s": ((255, 220, 180, 255), (220, 110, 85, 240), (44, 22, 18, 240), "Red", "Red Circle"),
        "content_a": ((220, 205, 175, 255), (155, 130, 85, 220), (26, 22, 18, 225), "Yellow", "Yellow Circle"),
        "omen_s": ((230, 190, 255, 255), (175, 110, 240, 240), (30, 18, 42, 240), "Purple", "Purple Circle"),
        "waystone_hi": ((255, 175, 130, 255), (220, 115, 70, 240), (36, 20, 16, 235), "Orange", "Orange Diamond"),
        "waystone": ((185, 220, 235, 255), (90, 145, 175, 220), (14, 22, 30, 225), "Cyan", "Cyan Diamond"),
        "lineage_gem": ((210, 250, 245, 255), (95, 210, 200, 240), (16, 42, 42, 240), "Cyan", "Cyan Star"),
        "gem_hi": ((225, 185, 255, 255), (170, 115, 220, 235), (28, 18, 38, 235), "Purple", "Purple Circle"),
        "gem": ((160, 220, 215, 255), (75, 150, 145, 220), (14, 24, 24, 225), "Cyan", "Cyan Triangle"),
        "unique_build": ((255, 205, 140, 255), (90, 215, 140, 255), (42, 22, 10, 245), "Green", "Green Star"),
        "unique_high": ((255, 215, 155, 255), (215, 125, 65, 240), (50, 22, 10, 240), "Orange", "Orange Star"),
        "unique": ((225, 140, 75, 255), (175, 95, 40, 225), (30, 14, 8, 230), "Brown", "Brown Star"),
        "unique_fade": ((165, 110, 72, 195), (95, 60, 35, 155), (18, 10, 6, 150), "", ""),
        "exceptional": ((215, 255, 220, 255), (95, 210, 125, 240), (20, 44, 26, 240), "Green", "Green Diamond"),
        "build_gear": ((215, 225, 200, 255), (90, 190, 110, 225), (18, 28, 20, 225), "Green", "Green Diamond"),
        "craft_base": ((220, 240, 220, 255), (75, 185, 130, 225), (14, 28, 22, 230), "Green", "Green Hexagon"),
        "chance": ((230, 215, 180, 255), (185, 130, 60, 225), (28, 20, 12, 225), "Orange", "Orange Square"),
        "endgame_key": ((255, 180, 180, 255), (210, 80, 80, 240), (42, 14, 16, 240), "Red", "Red Circle"),
        "augment": ((210, 205, 185, 255), (125, 165, 120, 210), (22, 24, 20, 220), "Yellow", "Yellow Circle"),
        "rare_tiered": ((220, 205, 155, 255), (110, 180, 110, 210), (26, 24, 18, 220), "Yellow", "Yellow Diamond"),
        "rare_fade": ((170, 150, 105, 190), (80, 70, 50, 130), (0, 0, 0, 125), "", ""),
        "custom": ((195, 240, 250, 255), (80, 200, 225, 240), (16, 30, 36, 235), "Cyan", "Cyan Star"),
    },
    "colorblind": {
        "label": "Daltónico (Azul/Amarillo)",
        "tier_s": ((10, 10, 20, 255), (0, 140, 255, 255), (255, 245, 0, 255), "Blue", "Blue Star"),
        "tier_a": ((255, 245, 175, 255), (255, 215, 0, 255), (0, 50, 120, 245), "Yellow", "Yellow Circle"),
        "content_s": ((10, 10, 20, 255), (0, 175, 255, 255), (255, 220, 60, 255), "Blue", "Blue Circle"),
        "content_a": ((255, 240, 165, 255), (115, 195, 255, 255), (16, 42, 85, 240), "Yellow", "Yellow Circle"),
        "omen_s": ((255, 255, 255, 255), (0, 180, 255, 255), (0, 90, 190, 255), "Blue", "Blue Circle"),
        "waystone_hi": ((15, 15, 20, 255), (0, 120, 255, 255), (255, 195, 60, 255), "Yellow", "Yellow Diamond"),
        "waystone": ((190, 235, 255, 255), (80, 190, 255, 255), (12, 34, 64, 240), "Blue", "Blue Diamond"),
        "lineage_gem": ((10, 15, 25, 255), (255, 255, 255, 255), (85, 205, 255, 255), "Blue", "Blue Star"),
        "gem_hi": ((255, 255, 255, 255), (255, 215, 0, 255), (0, 75, 175, 255), "Blue", "Blue Circle"),
        "gem": ((210, 240, 255, 255), (90, 180, 255, 255), (14, 38, 62, 235), "Blue", "Blue Triangle"),
        "unique_build": ((10, 10, 15, 255), (255, 255, 255, 255), (255, 195, 0, 255), "Yellow", "Yellow Star"),
        "unique_high": ((10, 10, 20, 255), (0, 200, 255, 255), (255, 215, 80, 255), "Yellow", "Yellow Star"),
        "unique": ((255, 215, 120, 255), (255, 180, 40, 255), (50, 35, 8, 245), "Yellow", "Yellow Star"),
        "unique_fade": ((200, 175, 105, 200), (120, 105, 55, 160), (24, 20, 10, 155), "", ""),
        "exceptional": ((10, 10, 20, 255), (0, 205, 255, 255), (140, 225, 255, 255), "Blue", "Blue Diamond"),
        "build_gear": ((255, 245, 170, 255), (0, 190, 255, 255), (16, 40, 72, 235), "Blue", "Blue Diamond"),
        "craft_base": ((235, 245, 255, 255), (0, 180, 255, 255), (15, 42, 72, 245), "Blue", "Blue Hexagon"),
        "chance": ((255, 245, 185, 255), (255, 210, 50, 255), (42, 34, 8, 240), "Yellow", "Yellow Square"),
        "endgame_key": ((255, 255, 255, 255), (255, 230, 0, 255), (0, 60, 165, 255), "Blue", "Blue Circle"),
        "augment": ((255, 235, 160, 255), (120, 200, 255, 255), (24, 36, 56, 235), "Blue", "Blue Circle"),
        "rare_tiered": ((255, 235, 140, 255), (90, 175, 255, 255), (30, 38, 52, 235), "Blue", "Blue Diamond"),
        "rare_fade": ((190, 180, 120, 200), (85, 105, 130, 140), (0, 0, 0, 135), "", ""),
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
    "Two Hand Maces", "One Hand Maces", "Talismans", "Traps",
    "Bows", "Crossbows", "Wands", "Sceptres", "Quarterstaves", "Staves", "Spears",
    "Body Armours", "Helmets", "Gloves", "Boots",
    "Tower Shields", "Crest Shields", "Targes", "Bucklers", "Foci", "Quivers",
    "Rings", "Amulets", "Belts", "Jewels", "Charms", "Waystones",
    "Life Flasks", "Mana Flasks",
    "Uncut Skill Gems", "Uncut Spirit Gems", "Uncut Support Gems",
    "Skill Gems", "Support Gems",
    "Omen", "Augment", "Tablet", "Coin", "Wombgifts", "Incubators",
    "Relics", "Pinnacle Keys", "Vault Keys", "Map Fragments", "Expedition Logbook",
]
FILTER_CATEGORY_LABELS: dict[str, str] = {
    "tier_s": "Currency Tier S",
    "tier_a": "Currency Tier A",
    "content_s": "Contenido 1.0.1 Tier S",
    "content_a": "Contenido 1.0.1 Tier A",
    "omen_s": "Presagios & Sagas Tier S",
    "waystone_hi": "Waystones T15–16",
    "waystone": "Waystones Estándar",
    "lineage_gem": "Lineage Supports / Nv.20",
    "gem_hi": "Uncut Gems 18–19",
    "gem": "Gemas / Soportes",
    "unique_build": "Únicos de tu Build",
    "unique_high": "Únicos T0/T1 & Vaal",
    "unique": "Otros Únicos",
    "unique_fade": "Únicos Comunes (Atenuados)",
    "exceptional": "Excepcionales (Qual/Sockets)",
    "build_gear": "Equipo de tu Build",
    "craft_base": "Bases Crafteo Build",
    "chance": "Bases Chance Orb",
    "endgame_key": "Llaves Endgame / Reliquary",
    "augment": "Runas / Soul Cores",
    "rare_tiered": "Raros Tier Alto",
    "rare_fade": "Raros fuera Build (Atenuados)",
    "custom": "Bases Personalizadas",
}

FILTER_SECTION_ORDER_DEFAULT: list[str] = [
    "currency",
    "content_1_0_1",
    "omens",
    "endgame_keys",
    "waystones",
    "gems",
    "augments",
    "uniques",
    "exceptional",
    "build_gear",
    "tiered_rares",
    "jewelry_flasks",
]

FILTER_SECTION_LABELS: dict[str, str] = {
    "currency": "Currency & StackSize",
    "content_1_0_1": "Contenido 1.0.1 (Bloodvials/Alloys/Lineage)",
    "omens": "Presagios & Sagas",
    "endgame_keys": "Llaves, Tablets, Djinn & Ultimatum",
    "waystones": "Waystones (Mapas)",
    "gems": "Gemas Uncut & Soportes",
    "augments": "Runas & Soul Cores",
    "uniques": "Únicos & Chance Orb",
    "exceptional": "Excepcionales (Calidad ≥21% / Sockets)",
    "build_gear": "Equipo & Bases de tu Build",
    "tiered_rares": "Raros por UnidentifiedItemTier",
    "jewelry_flasks": "Joyería, Charms & Frascos",
}

FILTER_QUICK_BASE_PACKS: dict[str, tuple[str, list[str]]] = {
    "daggers_1_0": ("🗡️ Dagas Endgame 1.0", list(POE2_1_0_DAGGER_ENDGAME_BASES)),
    "chance_top": ("🎲 Bases Chance Top", ["Stellar Amulet", "Heavy Belt", "Utility Belt", "Sapphire Ring", "Silk Robe", "Glass Shank"]),
    "jewels_charms": ("💎 Joyas Endgame", ["Ruby", "Emerald", "Sapphire", "Diamond", "Time-Lost Diamond"]),
    "flasks_endgame": ("🧪 Frascos Endgame", ["Ultimate Life Flask", "Ultimate Mana Flask", "Gargantuan Mana Flask"]),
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


# ==============================================================================
# INFERENCIA AUTOMÁTICA DE ARMA Y DEFENSA DESDE LA BUILD ACTIVA
# ==============================================================================
def _infer_build_focus(build: Optional[BuildGuide]) -> tuple[str, str]:
    """Infiere (weapon_focus, defense_focus) para adaptar el filtro a cualquier build."""
    if not build:
        return "all", "all"

    hay = " ".join([
        build.title or "",
        build.class_name or "",
        build.ascendancy or "",
    ]).lower()
    if build.stages:
        for st in build.stages[:3]:
            for sg in (st.skills or [])[:3]:
                hay += " " + (sg.main_skill or "").lower()
            for slot_k in ("weapon", "chest"):
                rec = (st.recommended_gear or {}).get(slot_k)
                if isinstance(rec, dict):
                    hay += " " + str(rec.get("base_type") or "").lower()
                    hay += " " + str(rec.get("name") or "").lower()

    wep_plan = generate_build_crafting_plan(build, "weapon")
    chest_plan = generate_build_crafting_plan(build, "chest")
    wep_base = ITEM_BASES.get(wep_plan.recommended_base_id)
    chest_base = ITEM_BASES.get(chest_plan.recommended_base_id)
    wep_cat = (wep_base.item_class if wep_base else "").lower()
    wep_name = (wep_base.name if wep_base else "").lower()
    chest_name = (chest_base.name if chest_base else "").lower()

    # Arma
    weapon_focus = "all"
    if any(k in hay for k in ("dagger", "daga", "viper", "whirling blade")) or "dagger" in wep_cat or "dirk" in wep_name:
        weapon_focus = "daggers"
    elif any(k in hay for k in ("crossbow", "ballesta")) or "crossbow" in wep_cat:
        weapon_focus = "crossbows"
    elif any(k in hay for k in ("quarterstaff", "quarterstaves", "monk", "invoker", "chayula")) or "quarterstaff" in wep_cat:
        weapon_focus = "quarterstaves"
    elif any(k in hay for k in ("spear", "lanza", "huntress", "amazon", "ritualist")) or "spear" in wep_cat:
        weapon_focus = "spears"
    elif any(k in hay for k in ("bow", "arco", "deadeye", "pathfinder", "lightning arrow", "poison arrow")) or "bow" in wep_cat:
        weapon_focus = "bows"
    elif any(k in hay for k in ("maul", "mace", "hammer", "warrior", "titan", "warbringer", "smith of kitava", "bear", "druid")) or "mace" in wep_cat or "maul" in wep_name:
        weapon_focus = "maces"
    elif any(k in hay for k in ("sceptre", "cetro", "minion", "infernalist", "lich")) or "sceptre" in wep_cat:
        weapon_focus = "sceptres"
    elif any(k in hay for k in ("wand", "varita", "sorceress", "stormweaver", "chronomancer", "blood mage")) or "wand" in wep_cat:
        weapon_focus = "wands"
    elif any(k in hay for k in ("staff", "staves", "báculo", "baculo")) or ("staff" in wep_cat and "quarter" not in wep_cat):
        weapon_focus = "staves"
    elif any(k in hay for k in ("sword", "espada")) or "sword" in wep_cat:
        weapon_focus = "swords"
    elif any(k in hay for k in ("talisman",)) or "talisman" in wep_cat:
        weapon_focus = "talismans"

    # Defensa
    defense_focus = "all"
    if any(k in hay for k in ("shadow", "infiltrator", "assassin", "trickster", "monk", "invoker", "acolyte")):
        defense_focus = "ev_es"
    elif any(k in hay for k in ("witch", "sorceress", "stormweaver", "chronomancer", "lich", "infernalist", "blood mage", "energy shield")):
        defense_focus = "es"
    elif any(k in hay for k in ("warrior", "titan", "warbringer", "smith of kitava", "juggernaut", "armour", "armor")):
        defense_focus = "armour"
    elif any(k in hay for k in ("ranger", "deadeye", "pathfinder", "huntress", "amazon", "evasion")):
        defense_focus = "evasion"
    elif any(k in hay for k in ("mercenary", "witchhunter", "gemling", "tactician")):
        defense_focus = "arm_ev"
    elif any(k in hay for k in ("druid", "shaman", "oracle", "templar")):
        defense_focus = "arm_es"
    elif "vest" in chest_name or "robe" in chest_name:
        defense_focus = "es" if "robe" in chest_name else "evasion"
    elif "cuirass" in chest_name or "plate" in chest_name:
        defense_focus = "armour"

    return weapon_focus, defense_focus


def infer_build_focus_summary(build: Optional[BuildGuide]) -> tuple[str, str, str, str]:
    """Devuelve (weapon_key, weapon_label, defense_key, defense_label) detectados automáticamente."""
    wk, dk = _infer_build_focus(build)
    w_map = dict(WEAPON_FOCUS_OPTIONS)
    d_map = dict(DEFENSE_FOCUS_OPTIONS)
    return wk, w_map.get(wk, wk), dk, d_map.get(dk, dk)


def _normalize_section_order(order: Optional[list[str]]) -> list[str]:
    valid = set(FILTER_SECTION_ORDER_DEFAULT)
    out: list[str] = []
    seen: set[str] = set()
    for x in (order or []):
        k = str(x or "").strip()
        if k in valid and k not in seen:
            seen.add(k)
            out.append(k)
    for k in FILTER_SECTION_ORDER_DEFAULT:
        if k not in seen:
            out.append(k)
    return out


# ==============================================================================
# REGLAS PERSONALIZADAS AVANZADAS
# ==============================================================================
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
    max_area_level: int = 0
    min_sockets: int = 0
    min_quality: int = 0
    min_stack: int = 0
    min_waystone_tier: int = 0
    min_unid_tier: int = 0
    gem_level_min: int = 0
    corrupted_filter: str = ""  # "" | "True" | "False"
    max_width: int = 0
    max_height: int = 0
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
            "max_area_level": int(self.max_area_level or 0),
            "min_sockets": int(self.min_sockets or 0),
            "min_quality": int(self.min_quality or 0),
            "min_stack": int(self.min_stack or 0),
            "min_waystone_tier": int(self.min_waystone_tier or 0),
            "min_unid_tier": int(self.min_unid_tier or 0),
            "gem_level_min": int(self.gem_level_min or 0),
            "corrupted_filter": self.corrupted_filter if self.corrupted_filter in ("True", "False") else "",
            "max_width": int(self.max_width or 0),
            "max_height": int(self.max_height or 0),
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
        corr_raw = str(data.get("corrupted_filter") or "").strip()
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
            max_area_level=_safe_int(data.get("max_area_level"), 0, 0, 100),
            min_sockets=_safe_int(data.get("min_sockets"), 0, 0, 6),
            min_quality=_safe_int(data.get("min_quality"), 0, 0, 30),
            min_stack=_safe_int(data.get("min_stack"), 0, 0, 50000),
            min_waystone_tier=_safe_int(data.get("min_waystone_tier"), 0, 0, 16),
            min_unid_tier=_safe_int(data.get("min_unid_tier"), 0, 0, 5),
            gem_level_min=_safe_int(data.get("gem_level_min"), 0, 0, 20),
            corrupted_filter=corr_raw if corr_raw in ("True", "False") else "",
            max_width=_safe_int(data.get("max_width"), 0, 0, 4),
            max_height=_safe_int(data.get("max_height"), 0, 0, 4),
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
        if self.max_area_level > 0:
            conds.append(f"AreaLevel <= {self.max_area_level}")
        if self.min_sockets > 0:
            conds.append(f"Sockets >= {self.min_sockets}")
        if self.min_quality > 0:
            conds.append(f"Quality >= {self.min_quality}")
        if self.min_stack > 0:
            conds.append(f"StackSize >= {self.min_stack}")
        if self.min_waystone_tier > 0:
            conds.append(f"WaystoneTier >= {self.min_waystone_tier}")
        if self.min_unid_tier > 0:
            conds.append(f"UnidentifiedItemTier >= {self.min_unid_tier}")
        if self.gem_level_min > 0:
            conds.append(f"GemLevel >= {self.gem_level_min}")
        if self.corrupted_filter in ("True", "False"):
            conds.append(f"Corrupted {self.corrupted_filter}")
        if self.max_width > 0:
            conds.append(f"Width <= {self.max_width}")
        if self.max_height > 0:
            conds.append(f"Height <= {self.max_height}")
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
# CONFIGURACIÓN DEL CREADOR DE FILTROS (CON CHECKLIST & MOTOR PoE 2 1.0.1)
# ==============================================================================
@dataclass
class FilterConfig:
    strictness: str = "balanced"  # dynamic | campaign | balanced | endgame | uber
    color_theme: str = "poe2_classic"
    sounds_enabled: bool = True
    sound_volume: int = 250
    min_craft_ilvl: int = 75
    min_waystone_tier: int = 1
    min_gold_stack: int = 250
    min_unid_tier: int = 3

    # Enfoque de Build (Auto o manual)
    weapon_focus: str = "auto"
    defense_focus: str = "auto"

    # Motor Pro PoE 2 (1.0.1)
    dynamic_leveling_rules: bool = True
    leveling_transition_area: int = 51
    show_exceptional_bases: bool = True
    min_exceptional_quality: int = 21
    compact_salvage_only: bool = True
    fade_offbuild_rares: bool = True
    fade_low_value_uniques: bool = True
    show_1_0_1_content: bool = True
    scale_by_stack_size: bool = True
    progressive_uncut_gems: bool = True
    hide_low_runes_endgame: bool = False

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

    # Personalización avanzada del jugador
    selected_weapon_bases: list[str] = field(default_factory=list)
    custom_highlight_bases: list[str] = field(default_factory=list)
    custom_hide_bases: list[str] = field(default_factory=list)
    custom_rules: list[CustomFilterRule] = field(default_factory=list)
    category_overrides: dict[str, dict[str, Any]] = field(default_factory=dict)
    section_order: list[str] = field(default_factory=lambda: list(FILTER_SECTION_ORDER_DEFAULT))
    extra_raw_rules: str = ""

    def apply_preset(self, preset_id: str) -> None:
        pid = _normalize_strictness(preset_id)
        self.strictness = pid
        if pid == "dynamic":
            self.min_craft_ilvl = 81
            self.min_waystone_tier = 1
            self.min_gold_stack = 500
            self.min_unid_tier = 2
            self.show_low_currency = True
            self.show_gold = True
            self.show_salvage_items = True
            self.show_endgame_flasks = True
            self.show_tiered_rares = True
            self.show_jewelry_jewels = True
            self.hide_normal_magic_junk = True
            self.show_chance_bases = True
            self.dynamic_leveling_rules = True
            self.show_exceptional_bases = True
            self.compact_salvage_only = True
            self.fade_offbuild_rares = True
            self.fade_low_value_uniques = True
            self.show_1_0_1_content = True
            self.scale_by_stack_size = True
            self.progressive_uncut_gems = True
            self.hide_low_runes_endgame = False
        elif pid == "campaign":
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
            self.dynamic_leveling_rules = True
            self.show_exceptional_bases = True
            self.compact_salvage_only = False
            self.fade_offbuild_rares = False
            self.fade_low_value_uniques = False
            self.show_1_0_1_content = True
            self.scale_by_stack_size = True
            self.progressive_uncut_gems = True
            self.hide_low_runes_endgame = False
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
            self.dynamic_leveling_rules = True
            self.show_exceptional_bases = True
            self.compact_salvage_only = True
            self.fade_offbuild_rares = True
            self.fade_low_value_uniques = True
            self.show_1_0_1_content = True
            self.scale_by_stack_size = True
            self.progressive_uncut_gems = True
            self.hide_low_runes_endgame = False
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
            self.dynamic_leveling_rules = True
            self.show_exceptional_bases = True
            self.compact_salvage_only = True
            self.fade_offbuild_rares = True
            self.fade_low_value_uniques = True
            self.show_1_0_1_content = True
            self.scale_by_stack_size = True
            self.progressive_uncut_gems = True
            self.hide_low_runes_endgame = False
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
            self.dynamic_leveling_rules = True
            self.show_exceptional_bases = True
            self.compact_salvage_only = True
            self.fade_offbuild_rares = False
            self.fade_low_value_uniques = True
            self.show_1_0_1_content = True
            self.scale_by_stack_size = True
            self.progressive_uncut_gems = False
            self.hide_low_runes_endgame = True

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
            "weapon_focus": str(self.weapon_focus or "auto"),
            "defense_focus": str(self.defense_focus or "auto"),
            "dynamic_leveling_rules": bool(self.dynamic_leveling_rules),
            "leveling_transition_area": int(self.leveling_transition_area),
            "show_exceptional_bases": bool(self.show_exceptional_bases),
            "min_exceptional_quality": int(self.min_exceptional_quality),
            "compact_salvage_only": bool(self.compact_salvage_only),
            "fade_offbuild_rares": bool(self.fade_offbuild_rares),
            "fade_low_value_uniques": bool(self.fade_low_value_uniques),
            "show_1_0_1_content": bool(self.show_1_0_1_content),
            "scale_by_stack_size": bool(self.scale_by_stack_size),
            "progressive_uncut_gems": bool(self.progressive_uncut_gems),
            "hide_low_runes_endgame": bool(self.hide_low_runes_endgame),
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
            "selected_weapon_bases": [str(x).strip() for x in self.selected_weapon_bases if str(x).strip()],
            "custom_highlight_bases": [str(x).strip() for x in self.custom_highlight_bases if str(x).strip()],
            "custom_hide_bases": [str(x).strip() for x in self.custom_hide_bases if str(x).strip()],
            "custom_rules": [r.to_dict() for r in self.custom_rules if isinstance(r, CustomFilterRule)],
            "category_overrides": {
                str(k): dict(v) for k, v in (self.category_overrides or {}).items() if isinstance(v, dict)
            },
            "section_order": _normalize_section_order(self.section_order),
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
        wf = str(data.get("weapon_focus") or "auto").strip().lower()
        cfg.weapon_focus = wf if wf in dict(WEAPON_FOCUS_OPTIONS) else "auto"
        df = str(data.get("defense_focus") or "auto").strip().lower()
        cfg.defense_focus = df if df in dict(DEFENSE_FOCUS_OPTIONS) else "auto"
        cfg.leveling_transition_area = max(1, min(80, int(data.get("leveling_transition_area", 51) or 51)))
        cfg.min_exceptional_quality = max(15, min(30, int(data.get("min_exceptional_quality", 21) or 21)))
        for bf in (
            "dynamic_leveling_rules", "show_exceptional_bases", "compact_salvage_only",
            "fade_offbuild_rares", "fade_low_value_uniques", "show_1_0_1_content",
            "scale_by_stack_size", "progressive_uncut_gems", "hide_low_runes_endgame",
            "show_tier_s_currency", "show_tier_a_currency", "show_low_currency",
            "show_omens", "show_augments", "show_gold",
            "show_waystones", "show_endgame_keys", "show_tablets_trials", "show_uncut_gems",
            "show_uniques", "highlight_build_uniques", "show_chance_bases",
            "show_build_craft_bases", "show_tiered_rares", "show_jewelry_jewels",
            "show_endgame_flasks", "show_salvage_items", "hide_normal_magic_junk",
        ):
            if bf in data:
                setattr(cfg, bf, bool(data[bf]))
        if isinstance(data.get("selected_weapon_bases"), list):
            cfg.selected_weapon_bases = [str(x).strip() for x in data["selected_weapon_bases"] if str(x).strip()]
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
        if isinstance(data.get("section_order"), list):
            cfg.section_order = _normalize_section_order(data["section_order"])
        cfg.extra_raw_rules = str(data.get("extra_raw_rules") or "")
        return cfg


def _normalize_strictness(raw: str) -> str:
    s = (raw or "balanced").strip().lower()
    if s in ("dynamic", "dinamico", "dinámico", "auto", "progressive", "progresivo"):
        return "dynamic"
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


_POE2_BASE_ALIAS_FIX: dict[str, str] = {
    "Kamasa Tiara": "Kamasan Tiara",
    "Falconer Jacket": "Falconer's Jacket",
    "Titan Gauntlets": "Titan Mitts",
    "Tasseled Focus": "Tasalian Focus",
    "Silk Gloves": "Sirenscale Gloves",
}


def _collect_build_bases(build: Optional[BuildGuide]) -> tuple[list[str], list[str], list[str]]:
    """Devuelve (craft_bases, unique_drop_bases, chanceable_normal_bases) usando la BD de únicos."""
    craft_bases: list[str] = []
    seen_c: set[str] = set()
    for slot in ("weapon", "chest", "boots", "helmet", "ring", "amulet"):
        plan = generate_build_crafting_plan(build, slot)
        base = ITEM_BASES.get(plan.recommended_base_id)
        if not base:
            continue
        for variant in (base.name, re.sub(r"^(?:Expert|Advanced)\s+", "", base.name).strip()):
            variant = _POE2_BASE_ALIAS_FIX.get(variant, variant)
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

    if build:
        for st in (build.stages or []):
            for _sk, rec in (st.recommended_gear or {}).items():
                if not isinstance(rec, dict):
                    continue
                bt = str(rec.get("base_type") or "").strip()
                if bt:
                    bt = _POE2_BASE_ALIAS_FIX.get(bt, bt)
                    btl = bt.lower()
                    if btl not in seen_c:
                        seen_c.add(btl)
                        craft_bases.append(bt)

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
        clean_comment = re.sub(r"[\r\n]+", " ", str(comment)).strip()
        lines.append(f"# {clean_comment}")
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


def _strip_beam(style_tuple: tuple, keep_icon: bool = True) -> tuple:
    """Devuelve la tupla de estilo sin rayo (PlayEffect) y opcionalmente sin icono de minimapa."""
    txt_c, brd_c, bg_c, _beam_col, map_ico = style_tuple
    return (txt_c, brd_c, bg_c, "", map_ico if keep_icon else "")


def _defense_stat_conditions(defense_key: str) -> list[str]:
    """Condiciones nativas PoE 2 de BaseArmour / BaseEvasion / BaseEnergyShield que coinciden con la defensa."""
    if defense_key == "armour":
        return ["BaseArmour > 0", "BaseEvasion == 0", "BaseEnergyShield == 0"]
    if defense_key == "evasion":
        return ["BaseEvasion > 0", "BaseArmour == 0", "BaseEnergyShield == 0"]
    if defense_key == "es":
        return ["BaseEnergyShield > 0", "BaseArmour == 0", "BaseEvasion == 0"]
    if defense_key == "ev_es":
        return ["BaseArmour == 0", "BaseEnergyShield > 0"]
    if defense_key == "arm_ev":
        return ["BaseEnergyShield == 0"]
    if defense_key == "arm_es":
        return ["BaseEvasion == 0", "BaseEnergyShield > 0"]
    return []


def _off_defense_hide_cond_groups(defense_key: str) -> list[list[str]]:
    """Grupos de condiciones para ocultar armaduras blancas/mágicas de defensas ajenas a la build."""
    if defense_key == "armour":
        return [["BaseEvasion > 0"], ["BaseEnergyShield > 0"]]
    if defense_key == "evasion":
        return [["BaseArmour > 0"], ["BaseEnergyShield > 0"]]
    if defense_key == "es":
        return [["BaseArmour > 0"], ["BaseEvasion > 0"]]
    if defense_key == "ev_es":
        return [["BaseArmour > 0"], ["BaseEnergyShield == 0"]]
    if defense_key == "arm_ev":
        return [["BaseEnergyShield > 0"]]
    if defense_key == "arm_es":
        return [["BaseEvasion > 0"], ["BaseEnergyShield == 0"]]
    return []


def generate_poe2_loot_filter(
    build: Optional[BuildGuide],
    strictness: str = "balanced",
    min_craft_ilvl: int = 75,
    config: Optional[FilterConfig] = None,
) -> str:
    """Genera un archivo .filter oficial PoE 2 1.0.1 adaptado a la build y al usuario."""
    if config is None:
        cfg = FilterConfig()
        cfg.apply_preset(strictness)
        cfg.min_craft_ilvl = max(1, min(84, int(min_craft_ilvl)))
    else:
        cfg = config

    theme = FILTER_THEMES.get(cfg.color_theme, FILTER_THEMES["poe2_classic"])
    title = re.sub(r"\s+", " ", build.title).strip() if (build and build.title) else "PoE 2 Build Genérica"
    vol = max(0, min(300, int(cfg.sound_volume)))
    snd_on = bool(cfg.sounds_enabled and vol > 0)
    craft_bases, unique_drop_bases, chance_bases = _collect_build_bases(build)

    auto_wep, auto_def = _infer_build_focus(build)
    eff_wep = auto_wep if cfg.weapon_focus == "auto" else cfg.weapon_focus
    eff_def = auto_def if cfg.defense_focus == "auto" else cfg.defense_focus
    wep_label = dict(WEAPON_FOCUS_OPTIONS).get(eff_wep, eff_wep)
    def_label = dict(DEFENSE_FOCUS_OPTIONS).get(eff_def, eff_def)

    eff_wep_classes = WEAPON_CLASS_MAP.get(eff_wep, list(ALL_WEAPON_OFFHAND_CLASSES))
    off_wep_classes = [c for c in ALL_WEAPON_OFFHAND_CLASSES if c not in eff_wep_classes]
    if cfg.selected_weapon_bases:
        build_wep_top_bases = [str(x).strip() for x in cfg.selected_weapon_bases if str(x).strip()]
    else:
        build_wep_top_bases = WEAPON_TOP_CRAFT_BASES.get(eff_wep, [])
    build_arm_top_bases = ARMOUR_DEFENSE_BASES.get(eff_def, [])
    explicit_build_bases: list[str] = []
    if build:
        seen_eb: set[str] = set()
        for st in (build.stages or []):
            for _sk, rec in (st.recommended_gear or {}).items():
                if not isinstance(rec, dict):
                    continue
                bt = str(rec.get("base_type") or "").strip()
                if bt:
                    bt = _POE2_BASE_ALIAS_FIX.get(bt, bt)
                    btl = bt.lower()
                    if btl not in seen_eb:
                        seen_eb.add(btl)
                        explicit_build_bases.append(bt)
    top_white_craft_bases: list[str] = []
    seen_tw: set[str] = set()
    for nm in list(build_wep_top_bases) + list(build_arm_top_bases) + explicit_build_bases:
        nl = nm.lower()
        if nm and nl not in seen_tw:
            seen_tw.add(nl)
            top_white_craft_bases.append(nm)
    combined_craft_bases: list[str] = []
    seen_cb: set[str] = set()
    for nm in list(craft_bases) + list(build_wep_top_bases) + list(build_arm_top_bases):
        nl = nm.lower()
        if nm and nl not in seen_cb:
            seen_cb.add(nl)
            combined_craft_bases.append(nm)

    lines = [
        "# =====================================================================",
        f"# PoE 2 Companion — Filtro Pro PoE 2 1.0.1 para: {title}",
        f"# Perfil: {cfg.strictness} | Tema: {theme['label']} | iLvl crafteo: {cfg.min_craft_ilvl} | Waystone T≥{cfg.min_waystone_tier}",
        f"# Enfoque: Arma={wep_label} | Defensa={def_label}",
        "# Carpeta: Documents\\My Games\\Path of Exile 2\\",
        "# En PoE 2: Opciones -> Juego -> Filtro de Objetos -> Recargar.",
        "# =====================================================================",
        "",
    ]

    def _style_for(key: str, default_font: int, default_sound: int):
        txt, brd, bg, beam, ico, f_sz, s_id = _resolve_category_style(
            theme, cfg.category_overrides, key, default_font, default_sound
        )
        return (txt, brd, bg, beam, ico), f_sz, s_id

    # [0] Seguridad: Objetos de misión nunca se ocultan
    _emit_rule(
        lines,
        "[0] SEGURIDAD: OBJETOS DE MISIÓN (siempre visibles)",
        "Show",
        ['Class == "Quest Items" "Instance Local Items"'],
        font_size=38,
    )

    # [0a] Reglas propias avanzadas (máxima prioridad después de Quest Items)
    for cr in cfg.custom_rules:
        if isinstance(cr, CustomFilterRule) and cr.enabled:
            lines.extend(cr.to_filter_block(snd_on, vol))

    # [0b] Bases personalizadas del jugador (destacar / ocultar siempre)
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

    # [0c] Inicio Acto 1 en modo dinámico o campaña
    if cfg.dynamic_leveling_rules and cfg.strictness in ("dynamic", "campaign"):
        _emit_rule(
            lines,
            "[0c] ACTO 1 INICIO: MOSTRAR ARMAS BÁSICAS EN LA PLAYA (AreaLevel <= 1)",
            "Show",
            [
                "AreaLevel <= 1",
                "Rarity == Normal",
                f"Class == {_quote_list(ALL_WEAPON_OFFHAND_CLASSES)}",
            ],
            font_size=32,
        )
        _emit_rule(
            lines,
            "[0d] ACTO 1 TEMPRANO: MOSTRAR TODOS LOS MÁGICOS (AreaLevel <= 4)",
            "Show",
            ["AreaLevel <= 4", "Rarity == Magic"],
            font_size=32,
        )

    # ==========================================================================
    # EMISORES MODULARES POR SECCIÓN (REORDENABLES POR EL USUARIO)
    # ==========================================================================
    def _emit_currency(out: list[str]) -> None:
        if cfg.show_tier_s_currency:
            st_t, f_sz, s_id = _style_for("tier_s", 44, 6)
            _emit_rule(
                out,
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
            if cfg.scale_by_stack_size:
                _emit_rule(
                    out,
                    "[1b] STACKS ALTOS DE CURRENCY (ESCALADO TIER S)",
                    "Show",
                    [
                        "StackSize >= 10",
                        'Class == "Stackable Currency"',
                        'BaseType == "Chaos Orb"',
                    ],
                    style_tuple=st_t,
                    font_size=max(38, f_sz - 2),
                    sound_id=s_id,
                    sound_vol=vol,
                    sounds_enabled=snd_on,
                )
                _emit_rule(
                    out,
                    "[1c] STACKS >= 5 ANNUL / GREATER CHAOS / GREATER EXALTED",
                    "Show",
                    [
                        "StackSize >= 5",
                        'Class == "Stackable Currency"',
                        'BaseType == "Orb of Annulment" "Greater Chaos Orb" "Greater Exalted Orb"',
                    ],
                    style_tuple=st_t,
                    font_size=max(38, f_sz - 2),
                    sound_id=s_id,
                    sound_vol=vol,
                    sounds_enabled=snd_on,
                )

        if cfg.show_tier_a_currency:
            st_a, f_a, s_a = _style_for("tier_a", 39, 1)
            if cfg.scale_by_stack_size:
                _emit_rule(
                    out,
                    "[2a] STACKS >= 3 EXALTED / ALCHEMY / VAAL / CHANCE",
                    "Show",
                    [
                        "StackSize >= 3",
                        'Class == "Stackable Currency"',
                        'BaseType == "Exalted Orb" "Orb of Alchemy" "Vaal Orb" "Orb of Chance" "Greater Jeweller\'s Orb"',
                    ],
                    style_tuple=st_a,
                    font_size=min(45, f_a + 1),
                    sound_id=s_a,
                    sound_vol=min(300, vol + 15),
                    sounds_enabled=snd_on,
                )
                _emit_rule(
                    out,
                    "[2b] STACKS >= 20 MONEDAS COMUNES",
                    "Show",
                    [
                        "StackSize >= 20",
                        'Class == "Stackable Currency"',
                        'BaseType == "Orb of Transmutation" "Orb of Augmentation" "Regal Shard" "Artificer\'s Shard"',
                    ],
                    style_tuple=st_a,
                    font_size=max(34, f_a - 2),
                    sound_id=2,
                    sound_vol=int(vol * 0.65),
                    sounds_enabled=snd_on,
                )
            st_cs, f_cs, s_cs = _style_for("content_s", 37, 1)
            _emit_rule(
                out,
                "[2c] LIQUIDS, ESENCIAS Y CATALYSTS TIER S",
                "Show",
                [
                    'Class == "Stackable Currency"',
                    f"BaseType == {_quote_list(POE2_1_0_1_LIQUIDS_S + POE2_1_0_1_CATALYSTS_S + POE2_1_0_1_ESSENCES_S)}",
                ],
                style_tuple=st_cs,
                font_size=f_cs,
                sound_id=s_cs,
                sound_vol=vol,
                sounds_enabled=snd_on,
            )
            st_ca, f_ca, s_ca = _style_for("content_a", 35, 2)
            _emit_rule(
                out,
                "[2d] LIQUIDS, ESENCIAS, CATALYSTS Y HUESOS TIER A",
                "Show",
                [
                    'Class == "Stackable Currency"',
                    f"BaseType == {_quote_list(POE2_1_0_1_LIQUIDS_A + POE2_1_0_1_CATALYSTS_A + POE2_1_0_1_ESSENCES_A + POE2_1_0_1_BONES)}",
                ],
                style_tuple=st_ca,
                font_size=f_ca,
                sound_id=s_ca,
                sound_vol=int(vol * 0.75),
                sounds_enabled=snd_on,
            )
            if cfg.dynamic_leveling_rules and cfg.strictness != "campaign":
                _emit_rule(
                    out,
                    "[2e_lesser] LESSER JEWELLER'S ORB EN MAPAS (DISCRETO, SIN SONIDO)",
                    "Show",
                    [
                        "AreaLevel >= 65",
                        'Class == "Stackable Currency"',
                        'BaseType == "Lesser Jeweller\'s Orb"',
                    ],
                    style_tuple=((210, 195, 155, 220), (145, 125, 85, 180), (20, 16, 12, 200), "", ""),
                    font_size=30,
                    disable_sound=True,
                )
            _emit_rule(
                out,
                "[2f] MEJORAS DE FRASCOS, GEMAS Y CASTERS (CALIDAD)",
                "Show",
                [
                    'Class == "Stackable Currency"',
                    'BaseType == "Glassblower\'s Bauble" "Gemcutter\'s Prism" "Arcanist\'s Etcher"',
                ],
                style_tuple=st_ca,
                font_size=36,
                sound_id=2,
                sound_vol=int(vol * 0.7),
                sounds_enabled=snd_on,
                beam_temp=True,
            )
            if cfg.strictness != "uber" or cfg.show_low_currency:
                _emit_rule(
                    out,
                    "[2g] MEJORAS DE EQUIPO Y ORBES GREATER (DISCRETOS)",
                    "Show",
                    [
                        'Class == "Stackable Currency"',
                        'BaseType == "Blacksmith\'s Whetstone" "Armourer\'s Scrap" "Greater Orb of Transmutation" "Greater Orb of Augmentation" "Chance Shard"',
                    ],
                    style_tuple=((225, 205, 155, 230), (150, 130, 85, 185), (24, 20, 14, 205), "", ""),
                    font_size=30,
                    disable_sound=True,
                )
            _emit_rule(
                out,
                "[2] CURRENCY ALTA / CRAFTEO (TIER A)",
                "Show",
                [
                    'Class == "Stackable Currency"',
                    'BaseType "Greater Exalted Orb" "Greater Chaos Orb" "Perfect Regal Orb" "Perfect Orb of Augmentation" "Perfect Orb of Transmutation" "Exalted Orb" "Chaos Orb" "Greater Regal Orb" "Greater Jeweller\'s Orb" "Orb of Annulment" "Orb of Chance" "Orb of Alchemy" "Vaal Orb" "Artificer\'s Orb" "Regal Orb" "Lesser Jeweller\'s Orb" "Catalyst" "Essence" "Liquid "',
                ],
                style_tuple=st_a,
                font_size=f_a,
                sound_id=s_a,
                sound_vol=int(vol * 0.85),
                sounds_enabled=snd_on,
            )
            # Preservar listas B explícitas para legibilidad
            if cfg.show_1_0_1_content:
                _emit_rule(
                    out,
                    "[2e] LIQUIDS Y CATALYSTS TIER B",
                    "Show",
                    [
                        'Class == "Stackable Currency"',
                        f"BaseType == {_quote_list(POE2_1_0_1_LIQUIDS_B + POE2_1_0_1_CATALYSTS_B)}",
                    ],
                    font_size=33,
                )

    def _emit_content_1_0_1(out: list[str]) -> None:
        if not cfg.show_1_0_1_content:
            return
        st_cs, f_cs, s_cs = _style_for("content_s", 37, 1)
        st_ca, f_ca, s_ca = _style_for("content_a", 35, 2)
        st_lg, f_lg, s_lg = _style_for("lineage_gem", 40, 6)

        _emit_rule(
            out,
            "[1.0.1] BLOODVIALS, MARK OF SILAS, MATERIALES SOBERANOS (TIER S)",
            "Show",
            [f"BaseType == {_quote_list(POE2_1_0_1_BLOODVIAL_TIER_S + POE2_1_0_1_ALLOY_TIER_S + POE2_1_0_1_FLUX)}"],
            style_tuple=st_cs,
            font_size=f_cs,
            sound_id=s_cs,
            sound_vol=min(300, vol + 25),
            sounds_enabled=snd_on,
        )
        _emit_rule(
            out,
            "[1.0.1] THAUMATURGIC FLUX (NIVELES 5-20)",
            "Show",
            ['BaseType "Thaumaturgic Flux"'],
            style_tuple=st_cs,
            font_size=f_cs,
            sound_id=s_cs,
            sound_vol=min(300, vol + 15),
            sounds_enabled=snd_on,
        )
        _emit_rule(
            out,
            "[1.0.1] MATERIALES 1.0.1 TIER A (ALLOYS, AURIC, IDOLS, STARLIT ORE)",
            "Show",
            [f"BaseType == {_quote_list(POE2_1_0_1_BLOODVIAL_TIER_A + POE2_1_0_1_ALLOY_TIER_A + POE2_1_0_1_IDOLS + ['Starlit Ore'])}"],
            style_tuple=st_ca,
            font_size=f_ca,
            sound_id=s_ca,
            sound_vol=int(vol * 0.8),
            sounds_enabled=snd_on,
        )
        _emit_rule(
            out,
            "[1.0.1] MATERIALES 1.0.1 TIER B (CRIMSON, SANGUAR)",
            "Show",
            [f"BaseType == {_quote_list(POE2_1_0_1_BLOODVIAL_TIER_B)}"],
            style_tuple=_strip_beam(st_ca, keep_icon=True),
            font_size=max(32, f_ca - 1),
        )
        _emit_rule(
            out,
            "[1.0.1] WOMBGIFTS (TIER S)",
            "Show",
            ['Class == "Wombgifts"', f"BaseType == {_quote_list(POE2_1_0_1_WOMBGIFT_TIER_S)}"],
            style_tuple=st_cs,
            font_size=f_cs,
            sound_id=s_cs,
            sound_vol=vol,
            sounds_enabled=snd_on,
        )
        _emit_rule(
            out,
            "[1.0.1] WOMBGIFTS (TIER B)",
            "Show",
            ['Class == "Wombgifts"', f"BaseType == {_quote_list(POE2_1_0_1_WOMBGIFT_TIER_B)}"],
            style_tuple=_strip_beam(st_ca, keep_icon=True),
            font_size=f_ca,
        )
        _emit_rule(
            out,
            "[1.0.1] LINEAGE SUPPORT GEMS",
            "Show",
            [f"BaseType == {_quote_list(POE2_1_0_1_LINEAGE_SUPPORTS)}"],
            style_tuple=st_lg,
            font_size=f_lg,
            sound_id=s_lg,
            sound_vol=min(300, vol + 30),
            sounds_enabled=snd_on,
        )
        if cfg.scale_by_stack_size:
            for th_stack, sty_key, f_sz in ((25, "content_s", 37), (10, "content_a", 35), (2, "content_a", 34)):
                st_v, fv, sv = _style_for(sty_key, f_sz, 2 if th_stack >= 10 else 0)
                _emit_rule(
                    out,
                    f"[1.0.1] VERISIUM (StackSize >= {th_stack})",
                    "Show",
                    [f"StackSize >= {th_stack}", 'BaseType == "Verisium"'],
                    style_tuple=st_v,
                    font_size=fv,
                    sound_id=sv,
                    sound_vol=int(vol * 0.7),
                    sounds_enabled=snd_on,
                )
            for th_sp, sty_key, f_sz in ((20, "content_s", 37), (8, "content_a", 36), (4, "content_a", 35), (2, "content_a", 34)):
                st_sp, fsp, ssp = _style_for(sty_key, f_sz, 1 if th_sp >= 20 else 2)
                _emit_rule(
                    out,
                    f"[1.0.1] BREACH / SIMULACRUM SPLINTER (StackSize >= {th_sp})",
                    "Show",
                    [f"StackSize >= {th_sp}", 'Class == "Stackable Currency"', 'BaseType == "Breach Splinter" "Simulacrum Splinter"'],
                    style_tuple=st_sp,
                    font_size=fsp,
                    sound_id=ssp,
                    sound_vol=int(vol * 0.7),
                    sounds_enabled=snd_on,
                )
        else:
            _emit_rule(
                out,
                "[1.0.1] VERISIUM Y SPLINTERS",
                "Show",
                ['BaseType == "Verisium" "Breach Splinter" "Simulacrum Splinter"'],
                style_tuple=st_ca,
                font_size=f_ca,
            )

    def _emit_omens(out: list[str]) -> None:
        if cfg.show_omens:
            st_t, f_sz, s_id = _style_for("omen_s", 42, 6)
            _emit_rule(
                out,
                "[3] PRESAGIOS (OMENS) Y SAGAS TIER S",
                "Show",
                [
                    'Class == "Omen"',
                    'BaseType == "Omen of Whittling" "Omen of Sinistral Erasure" "Omen of Dextral Erasure" "Omen of Sinistral Annulment" "Omen of Dextral Annulment" "Omen of Chance" "Omen of Light" "Omen of Sanctification" ' + _quote_list(POE2_1_0_1_SAGAS),
                ],
                style_tuple=st_t,
                font_size=f_sz,
                sound_id=s_id,
                sound_vol=min(300, vol + 30),
                sounds_enabled=snd_on,
            )
            st_a, f_a, s_a = _style_for("tier_a", 37, 2)
            _emit_rule(
                out,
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
            _emit_rule(out, "[3] PRESAGIOS OCULTOS POR CHECKLIST", "Hide", ['Class == "Omen"'], font_size=20, disable_sound=True)

    def _emit_endgame_keys(out: list[str]) -> None:
        if cfg.show_endgame_keys:
            st_t, f_sz, s_id = _style_for("endgame_key", 40, 6)
            _emit_rule(
                out,
                "[4] RELIQUARY KEYS TIER S",
                "Show",
                [f"BaseType == {_quote_list(POE2_1_0_1_RELIQUARY_KEYS_S)}"],
                style_tuple=st_t,
                font_size=f_sz,
                sound_id=s_id,
                sound_vol=min(300, vol + 25),
                sounds_enabled=snd_on,
            )
            _emit_rule(
                out,
                "[4] LLAVES PINNACLE / BREACHSTONES / LOGBOOKS",
                "Show",
                ['Class == "Pinnacle Keys" "Vault Keys" "Breachstones" "Expedition Logbook" "Map Fragments"'],
                style_tuple=st_t,
                font_size=f_sz,
                sound_id=s_id,
                sound_vol=min(300, vol + 20),
                sounds_enabled=snd_on,
            )
            st_a, f_a, s_a = _style_for("tier_a", 36, 1)
            _emit_rule(
                out,
                "[4a] TWILIGHT RELIQUARY KEY",
                "Show",
                [f"BaseType == {_quote_list(POE2_1_0_1_RELIQUARY_KEYS_A)}"],
                style_tuple=st_a,
                font_size=f_a,
                sound_id=s_a,
                sound_vol=int(vol * 0.8),
                sounds_enabled=snd_on,
            )

        if cfg.show_tablets_trials:
            st_cs, f_cs, s_cs = _style_for("content_s", 37, 1)
            st_ca, f_ca, s_ca = _style_for("content_a", 35, 2)
            _emit_rule(
                out,
                "[4b] TABLETS Y ENTRADAS ENDGAME (TIER S)",
                "Show",
                [f"BaseType == {_quote_list(POE2_1_0_1_TABLETS_S)}"],
                style_tuple=st_cs,
                font_size=f_cs,
                sound_id=s_cs,
                sound_vol=vol,
                sounds_enabled=snd_on,
            )
            _emit_rule(
                out,
                "[4b] TABLETS TIER A",
                "Show",
                [f"BaseType == {_quote_list(POE2_1_0_1_TABLETS_A)}"],
                style_tuple=st_ca,
                font_size=f_ca,
                sound_id=s_ca,
                sound_vol=int(vol * 0.75),
                sounds_enabled=snd_on,
            )
            _emit_rule(
                out,
                "[4c] DJINN BARYA (iLvl >= 80)",
                "Show",
                ["ItemLevel >= 80", 'BaseType == "Djinn Barya"'],
                style_tuple=st_cs,
                font_size=f_cs,
                sound_id=s_cs,
                sound_vol=vol,
                sounds_enabled=snd_on,
            )
            _emit_rule(
                out,
                "[4c] DJINN BARYA (iLvl >= 60)",
                "Show",
                ["ItemLevel >= 60", 'BaseType == "Djinn Barya"'],
                style_tuple=st_ca,
                font_size=f_ca,
                sound_id=s_ca,
                sound_vol=int(vol * 0.8),
                sounds_enabled=snd_on,
            )
            _emit_rule(
                out,
                "[4c] DJINN BARYA (iLvl >= 45 / BASE)",
                "Show",
                ['BaseType == "Djinn Barya" "Test of Cunning Barya" "Test of Strength Barya" "Test of Time Barya" "Test of Will Barya"'],
                style_tuple=st_ca,
                font_size=max(33, f_ca - 1),
            )
            _emit_rule(
                out,
                "[4d] INSCRIBED ULTIMATUM (RARO / iLvl >= 80)",
                "Show",
                ["Rarity >= Magic", 'BaseType == "Inscribed Ultimatum"'],
                style_tuple=st_cs,
                font_size=f_cs,
                sound_id=s_cs,
                sound_vol=vol,
                sounds_enabled=snd_on,
            )
            _emit_rule(
                out,
                "[4d] INSCRIBED ULTIMATUM (iLvl >= 75)",
                "Show",
                ["ItemLevel >= 75", 'BaseType == "Inscribed Ultimatum"'],
                style_tuple=st_ca,
                font_size=f_ca,
                sound_id=s_ca,
                sound_vol=int(vol * 0.75),
                sounds_enabled=snd_on,
            )
            st_w, f_w, s_w = _style_for("waystone", 36, 2)
            _emit_rule(
                out,
                "[4e] TABLETS, TRIAL COINS, ULTIMATUM Y RELIQUIAS",
                "Show",
                ['Class == "Tablet" "Trial Coins" "Inscribed Ultimatum" "Relics" "Coin"'],
                style_tuple=st_w,
                font_size=f_w,
                sound_id=s_w,
                sound_vol=int(vol * 0.65),
                sounds_enabled=snd_on,
            )

    def _emit_waystones(out: list[str]) -> None:
        if cfg.show_waystones:
            hi_ws = max(15, int(cfg.min_waystone_tier))
            st_wh, f_wh, s_wh = _style_for("waystone_hi", 40, 1)
            _emit_rule(
                out,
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
                out,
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
                    out,
                    f"[5c] OCULTAR WAYSTONES BAJOS (< T{cfg.min_waystone_tier})",
                    "Hide",
                    ['Class == "Waystones"', f"WaystoneTier < {cfg.min_waystone_tier}"],
                    font_size=22,
                    disable_sound=True,
                )
        else:
            _emit_rule(out, "[5] WAYSTONES OCULTOS POR CHECKLIST", "Hide", ['Class == "Waystones"'], font_size=20, disable_sound=True)

    def _emit_gems(out: list[str]) -> None:
        if cfg.show_uncut_gems:
            st_lg, f_lg, s_lg = _style_for("lineage_gem", 41, 6)
            st_gh, f_gh, s_gh = _style_for("gem_hi", 38, 1)
            st_g, f_g, _s_g = _style_for("gem", 35, 0)
            _emit_rule(
                out,
                "[6] UNCUT GEMS NIVEL 20 (MÁXIMO VALOR)",
                "Show",
                [
                    'BaseType "Uncut Skill Gem" "Uncut Spirit Gem"',
                    "GemLevel >= 20",
                ],
                style_tuple=st_lg,
                font_size=f_lg,
                sound_id=s_lg,
                sound_vol=min(300, vol + 30),
                sounds_enabled=snd_on,
            )
            _emit_rule(
                out,
                "[6a] UNCUT GEMS NIVEL 19",
                "Show",
                [
                    'BaseType "Uncut Skill Gem" "Uncut Spirit Gem"',
                    "GemLevel == 19",
                ],
                style_tuple=st_gh,
                font_size=f_gh,
                sound_id=s_gh,
                sound_vol=vol,
                sounds_enabled=snd_on,
            )
            _emit_rule(
                out,
                "[6a] UNCUT GEMS NIVEL 18",
                "Show",
                [
                    'BaseType "Uncut Skill Gem" "Uncut Spirit Gem"',
                    "GemLevel == 18",
                ],
                style_tuple=st_g,
                font_size=f_g,
                sound_id=2,
                sound_vol=int(vol * 0.7),
                sounds_enabled=snd_on,
            )
            if cfg.progressive_uncut_gems:
                for glv, a_lo, a_hi in _UNCUT_GEM_BANDS:
                    _emit_rule(
                        out,
                        f"[6b] UNCUT GEM Nv.{glv} EN ZONA {a_lo}-{a_hi - 1}",
                        "Show",
                        [
                            'BaseType "Uncut Skill Gem" "Uncut Spirit Gem"',
                            f"GemLevel == {glv}",
                            f"AreaLevel >= {a_lo}",
                            f"AreaLevel < {a_hi}",
                        ],
                        style_tuple=_strip_beam(st_g, keep_icon=True),
                        font_size=max(31, f_g - 2),
                    )
            if cfg.strictness == "uber":
                _emit_rule(
                    out,
                    "[6c] OCULTAR UNCUT GEMS OBSOLETAS EN MAPAS ALTOS",
                    "Hide",
                    [
                        'Class == "Uncut Skill Gems" "Uncut Spirit Gems"',
                        "GemLevel <= 17",
                        "AreaLevel >= 78",
                    ],
                    font_size=20,
                    disable_sound=True,
                )
            elif cfg.progressive_uncut_gems:
                _emit_rule(
                    out,
                    "[6c] UNCUT SPIRIT GEMS DE NIVEL BAJO (DISCRETAS, SIN SONIDO)",
                    "Show",
                    [
                        'BaseType "Uncut Spirit Gem"',
                        "GemLevel <= 17",
                    ],
                    style_tuple=((120, 215, 210, 225), (55, 140, 140, 185), (12, 26, 28, 195), "", ""),
                    font_size=29,
                    disable_sound=True,
                )
                _emit_rule(
                    out,
                    "[6c] UNCUT SKILL GEMS DE NIVEL BAJO (DISCRETAS, SIN SONIDO)",
                    "Show",
                    [
                        'BaseType "Uncut Skill Gem"',
                        "GemLevel <= 17",
                    ],
                    style_tuple=((105, 190, 185, 205), (45, 110, 110, 155), (10, 22, 24, 180), "", ""),
                    font_size=26,
                    disable_sound=True,
                )
            if cfg.strictness != "uber":
                _emit_rule(
                    out,
                    "[6c] UNCUT SUPPORT GEMS (Nv. >= 4)",
                    "Show",
                    [
                        'BaseType "Uncut Support Gem"',
                        "GemLevel >= 4",
                    ],
                    style_tuple=_strip_beam(st_g, keep_icon=True),
                    font_size=max(32, f_g - 2),
                )
                _emit_rule(
                    out,
                    "[6c] UNCUT SUPPORT GEMS (Campaña)",
                    "Show",
                    [
                        'BaseType "Uncut Support Gem"',
                        "AreaLevel < 65",
                    ],
                    style_tuple=_strip_beam(st_g, keep_icon=True),
                    font_size=max(32, f_g - 2),
                )
                _emit_rule(
                    out,
                    "[6c] UNCUT SUPPORT GEMS DE NIVEL BAJO (DISCRETAS, SIN SONIDO)",
                    "Show",
                    [
                        'BaseType "Uncut Support Gem"',
                    ],
                    style_tuple=((105, 190, 185, 205), (45, 110, 110, 155), (10, 22, 24, 180), "", ""),
                    font_size=27,
                    disable_sound=True,
                )
            _emit_rule(
                out,
                "[6d] RESTO DE GEMAS Y SOPORTES",
                "Show",
                ['Class == "Uncut Skill Gems" "Uncut Spirit Gems" "Uncut Support Gems" "Skill Gems" "Support Gems"'],
                style_tuple=_strip_beam(st_g, keep_icon=True),
                font_size=f_g,
            )
        else:
            _emit_rule(
                out,
                "[6] GEMAS UNCUT OCULTAS POR CHECKLIST",
                "Hide",
                ['Class == "Uncut Skill Gems" "Uncut Spirit Gems" "Uncut Support Gems"'],
                font_size=20,
                disable_sound=True,
            )

    def _emit_augments(out: list[str]) -> None:
        if cfg.show_augments:
            st_cs, f_cs, s_cs = _style_for("content_s", 37, 1)
            st_aug, f_aug, s_aug = _style_for("augment", 36, 2)
            _emit_rule(
                out,
                "[7] SOUL CORES TIER S",
                "Show",
                ['Class == "Augment"', f"BaseType == {_quote_list(POE2_1_0_1_SOUL_CORES_S)}"],
                style_tuple=st_cs,
                font_size=f_cs,
                sound_id=s_cs,
                sound_vol=min(300, vol + 15),
                sounds_enabled=snd_on,
            )
            _emit_rule(
                out,
                "[7a] RUNAS GREATER / PERFECT / ANCIENT / WARDING / THESIS",
                "Show",
                [
                    'Class == "Augment"',
                    'BaseType "Ancient " "Warding " "Perfect " "Thesis" ' + _quote_list(POE2_1_0_1_GREATER_RUNES),
                ],
                style_tuple=st_aug,
                font_size=f_aug,
                sound_id=s_aug,
                sound_vol=int(vol * 0.75),
                sounds_enabled=snd_on,
            )
            if cfg.hide_low_runes_endgame:
                cond_area = [] if cfg.strictness == "uber" else ["AreaLevel >= 79"]
                _emit_rule(
                    out,
                    "[7b] OCULTAR RUNAS BÁSICAS EN ENDGAME (T15+)",
                    "Hide",
                    ['Class == "Augment"', 'BaseType "Lesser " "Rune"'] + cond_area,
                    font_size=20,
                    disable_sound=True,
                )
            _emit_rule(
                out,
                "[7b] RUNAS BÁSICAS / LESSER (DISCRETAS, SIN SONIDO)",
                "Show",
                ['Class == "Augment"', 'BaseType "Lesser " "Rune"'],
                style_tuple=((185, 175, 145, 215), (110, 105, 80, 165), (20, 18, 14, 185), "", ""),
                font_size=27,
                disable_sound=True,
            )
            _emit_rule(
                out,
                "[7c] RUNAS Y SOUL CORES (CLASS AUGMENT)",
                "Show",
                ['Class == "Augment"'],
                style_tuple=_strip_beam(st_aug, keep_icon=False),
                font_size=max(31, f_aug - 3),
            )
        else:
            _emit_rule(out, "[7] RUNAS/AUGMENTS OCULTOS POR CHECKLIST", "Hide", ['Class == "Augment"'], font_size=20, disable_sound=True)

    def _emit_uniques(out: list[str]) -> None:
        if cfg.show_uniques:
            if cfg.highlight_build_uniques and unique_drop_bases:
                st_ub, f_ub, s_ub = _style_for("unique_build", 43, 6)
                _emit_rule(
                    out,
                    "[8] ÚNICOS NARANJAS CLAVE DE TU BUILD / JEFE TIER S",
                    "Show",
                    ["Rarity == Unique", f"BaseType == {_quote_list(unique_drop_bases)}"],
                    style_tuple=st_ub,
                    font_size=f_ub,
                    sound_id=s_ub,
                    sound_vol=min(300, vol + 40),
                    sounds_enabled=snd_on,
                )
            st_uh, f_uh, s_uh = _style_for("unique_high", 41, 6)
            _emit_rule(
                out,
                "[8a] ÚNICOS T0/T1 Y ESPEJO (ALTO VALOR)",
                "Show",
                ["Rarity == Unique", f"BaseType == {_quote_list(HIGH_VALUE_UNIQUE_BASES)}"],
                style_tuple=st_uh,
                font_size=f_uh,
                sound_id=s_uh,
                sound_vol=min(300, vol + 25),
                sounds_enabled=snd_on,
            )
            _emit_rule(
                out,
                "[8a] ÚNICOS ESPECIALES PROTEGIDOS (VAAL / CORRUPT / SOCKETS / QUAL / 1x1)",
                "Show",
                ["Rarity == Unique", "HasVaalUniqueMod True"],
                style_tuple=st_uh,
                font_size=f_uh,
                sound_id=s_uh,
                sound_vol=vol,
                sounds_enabled=snd_on,
            )
            _emit_rule(
                out,
                "",
                "Show",
                ["Rarity == Unique", "IsVaalUnique True"],
                style_tuple=st_uh,
                font_size=f_uh,
                sound_id=s_uh,
                sound_vol=vol,
                sounds_enabled=snd_on,
            )
            _emit_rule(
                out,
                "",
                "Show",
                ["Rarity == Unique", "Mirrored True"],
                style_tuple=st_uh,
                font_size=45,
                sound_id=s_uh,
                sound_vol=min(300, vol + 40),
                sounds_enabled=snd_on,
            )
            _emit_rule(
                out,
                "",
                "Show",
                ["Rarity == Unique", "Sockets >= 2"],
                style_tuple=st_uh,
                font_size=max(37, f_uh - 2),
                sound_id=s_uh,
                sound_vol=int(vol * 0.85),
                sounds_enabled=snd_on,
            )
            _emit_rule(
                out,
                "",
                "Show",
                ["Rarity == Unique", "Quality >= 23"],
                style_tuple=st_uh,
                font_size=max(37, f_uh - 2),
                sound_id=s_uh,
                sound_vol=int(vol * 0.85),
                sounds_enabled=snd_on,
            )
            _emit_rule(
                out,
                "",
                "Show",
                ["Rarity == Unique", "Height == 1"],
                style_tuple=st_uh,
                font_size=max(37, f_uh - 3),
                sound_id=s_uh,
                sound_vol=int(vol * 0.8),
                sounds_enabled=snd_on,
            )
            if cfg.fade_low_value_uniques:
                build_u_lower = {b.lower() for b in unique_drop_bases}
                safe_fade_uniques = [b for b in LOW_VALUE_UNIQUE_BASES if b.lower() not in build_u_lower]
                if safe_fade_uniques:
                    st_uf, f_uf, _s_uf = _style_for("unique_fade", 26, 0)
                    _emit_rule(
                        out,
                        "[8b] ÚNICOS COMUNES DE LEVELING (ATENUADOS, SIN SONIDO)",
                        "Show",
                        ["Rarity == Unique", f"BaseType == {_quote_list(safe_fade_uniques)}"],
                        style_tuple=st_uf,
                        font_size=f_uf,
                        disable_sound=True,
                    )
            st_u, f_u, s_u = _style_for("unique", 38, 3)
            _emit_rule(
                out,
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
                out,
                "[8] ÚNICOS OCULTOS POR CHECKLIST",
                "Hide",
                ["Rarity == Unique"],
                font_size=20,
                disable_sound=True,
            )

        if cfg.show_chance_bases and chance_bases:
            st_ch, f_ch, s_ch = _style_for("chance", 36, 1)
            _emit_rule(
                out,
                "[8c] BASES BLANCAS PARA ORB OF CHANCE (NO CORRUPTAS)",
                "Show",
                ["Rarity == Normal", "Corrupted False", f"BaseType == {_quote_list(chance_bases)}"],
                style_tuple=st_ch,
                font_size=f_ch,
                sound_id=s_ch,
                sound_vol=int(vol * 0.55),
                sounds_enabled=snd_on,
                beam_temp=True,
            )

    def _emit_exceptional(out: list[str]) -> None:
        if not cfg.show_exceptional_bases:
            return
        st_ex, f_ex, s_ex = _style_for("exceptional", 37, 1)
        q_min = max(15, min(30, int(cfg.min_exceptional_quality or 21)))
        _emit_rule(
            out,
            "[EXCEPCIONAL] CALIDAD ULTRA ALTA (>= 24%)",
            "Show",
            ["Quality >= 24", "Rarity <= Rare"],
            style_tuple=st_ex,
            font_size=min(45, f_ex + 1),
            sound_id=s_ex,
            sound_vol=min(300, vol + 20),
            sounds_enabled=snd_on,
        )
        _emit_rule(
            out,
            f"[EXCEPCIONAL] ARMAS DE TU BUILD CON CALIDAD >= {q_min}%",
            "Show",
            [f"Class == {_quote_list(eff_wep_classes)}", f"Quality >= {q_min}", "Rarity <= Rare"],
            style_tuple=st_ex,
            font_size=f_ex,
            sound_id=s_ex,
            sound_vol=vol,
            sounds_enabled=snd_on,
        )
        _emit_rule(
            out,
            f"[EXCEPCIONAL] ARMAS DE TU BUILD CON SOCKETS >= 2",
            "Show",
            [f"Class == {_quote_list(eff_wep_classes)}", "Sockets >= 2", "Rarity <= Rare"],
            style_tuple=st_ex,
            font_size=f_ex,
            sound_id=s_ex,
            sound_vol=vol,
            sounds_enabled=snd_on,
        )
        arm_def_conds = _defense_stat_conditions(eff_def)
        _emit_rule(
            out,
            f"[EXCEPCIONAL] PECHOS DE TU BUILD (CALIDAD >= {q_min}%)",
            "Show",
            [
                f"AreaLevel >= {cfg.leveling_transition_area}" if cfg.dynamic_leveling_rules and eff_def != "all" else "AreaLevel >= 1",
                'Class == "Body Armours"',
                f"Quality >= {q_min}",
                "Rarity <= Rare",
            ] + arm_def_conds,
            style_tuple=st_ex,
            font_size=f_ex,
            sound_id=s_ex,
            sound_vol=vol,
            sounds_enabled=snd_on,
        )
        _emit_rule(
            out,
            "[EXCEPCIONAL] PECHOS DE TU BUILD (SOCKETS >= 3)",
            "Show",
            [
                f"AreaLevel >= {cfg.leveling_transition_area}" if cfg.dynamic_leveling_rules and eff_def != "all" else "AreaLevel >= 1",
                'Class == "Body Armours"',
                "Sockets >= 3",
                "Rarity <= Rare",
            ] + arm_def_conds,
            style_tuple=st_ex,
            font_size=f_ex,
            sound_id=s_ex,
            sound_vol=vol,
            sounds_enabled=snd_on,
        )
        _emit_rule(
            out,
            f"[EXCEPCIONAL] CASCO / GUANTES / BOTAS DE TU BUILD (CALIDAD >= {q_min}% O SOCKETS >= 2)",
            "Show",
            [
                f"AreaLevel >= {cfg.leveling_transition_area}" if cfg.dynamic_leveling_rules and eff_def != "all" else "AreaLevel >= 1",
                'Class == "Helmets" "Gloves" "Boots"',
                f"Quality >= {q_min}",
                "Rarity <= Rare",
            ] + arm_def_conds,
            style_tuple=st_ex,
            font_size=f_ex,
            sound_id=s_ex,
            sound_vol=vol,
            sounds_enabled=snd_on,
        )
        _emit_rule(
            out,
            "",
            "Show",
            [
                f"AreaLevel >= {cfg.leveling_transition_area}" if cfg.dynamic_leveling_rules and eff_def != "all" else "AreaLevel >= 1",
                'Class == "Helmets" "Gloves" "Boots"',
                "Sockets >= 2",
                "Rarity <= Rare",
            ] + arm_def_conds,
            style_tuple=st_ex,
            font_size=f_ex,
            sound_id=s_ex,
            sound_vol=vol,
            sounds_enabled=snd_on,
        )

    def _emit_build_gear(out: list[str]) -> None:
        if cfg.show_build_craft_bases:
            st_cb, f_cb, s_cb = _style_for("craft_base", 36, 1)
            txt_cb, brd_cb, bg_cb, beam_cb, ico_cb = st_cb
            if top_white_craft_bases:
                top_ilvl = max(82, int(cfg.min_craft_ilvl))
                _emit_rule(
                    out,
                    f"[9] BASES BLANCAS/AZULES TOP DE TU BUILD (iLvl >= {top_ilvl})",
                    "Show",
                    [f"ItemLevel >= {top_ilvl}", "Rarity <= Magic", f"BaseType == {_quote_list(top_white_craft_bases)}"],
                    style_tuple=(txt_cb, brd_cb, bg_cb, beam_cb, ico_cb),
                    font_size=min(37, f_cb),
                    sound_id=s_cb,
                    sound_vol=int(vol * 0.65),
                    sounds_enabled=snd_on,
                    beam_temp=True,
                )
            if combined_craft_bases:
                _emit_rule(
                    out,
                    f"[9a] BASES DE CRAFTEO PARA TU BUILD (RARO, iLvl >= {cfg.min_craft_ilvl})",
                    "Show",
                    [f"ItemLevel >= {cfg.min_craft_ilvl}", "Rarity == Rare", f"BaseType == {_quote_list(combined_craft_bases)}"],
                    style_tuple=(txt_cb, brd_cb, bg_cb, "", ""),
                    font_size=max(33, min(35, f_cb - 2)),
                )

        st_bg, f_bg, s_bg = _style_for("build_gear", 36, 2)
        txt_bg, brd_bg, bg_bg, beam_bg, ico_bg = st_bg
        arm_def_conds = _defense_stat_conditions(eff_def)
        area_cond = [f"AreaLevel >= {cfg.leveling_transition_area}"] if cfg.dynamic_leveling_rules and eff_def != "all" else []
        for ut_cond, lbl_t, f_add, s_use, is_t4 in (
            ("UnidentifiedItemTier >= 4", "TIER 4+", 1, s_bg, True),
            ("UnidentifiedItemTier == 3", "TIER 3", 0, 0, False),
        ):
            _emit_rule(
                out,
                f"[9b] EQUIPO DE TU BUILD ({lbl_t})",
                "Show",
                area_cond + [
                    f"Class == {_quote_list(eff_wep_classes + ARMOUR_CLASSES)}",
                    "Rarity >= Magic",
                    "Rarity <= Rare",
                    ut_cond,
                ] + (arm_def_conds if eff_def != "all" else []),
                style_tuple=(txt_bg, brd_bg, bg_bg, beam_bg, ico_bg) if is_t4 else _strip_beam((txt_bg, brd_bg, bg_bg, beam_bg, ico_bg), keep_icon=True),
                font_size=min(45, f_bg + f_add),
                sound_id=s_use,
                sound_vol=int(vol * 0.6),
                sounds_enabled=snd_on,
                beam_temp=is_t4,
            )
        _emit_rule(
            out,
            "[9c] ARMAS DE TU BUILD (RARO)",
            "Show",
            [f"Class == {_quote_list(eff_wep_classes)}", "Rarity == Rare"],
            style_tuple=(txt_bg, brd_bg, bg_bg, "", ""),
            font_size=max(32, f_bg - 2),
        )
        if eff_def != "all":
            _emit_rule(
                out,
                f"[9d] ARMADURA DE TU BUILD ({def_label}, RARO)",
                "Show",
                area_cond + [f"Class == {_quote_list(ARMOUR_CLASSES)}", "Rarity == Rare"] + arm_def_conds,
                style_tuple=(txt_bg, brd_bg, bg_bg, "", ""),
                font_size=max(32, f_bg - 2),
            )

    def _emit_tiered_rares(out: list[str]) -> None:
        if not cfg.show_tiered_rares:
            return
        st_rt, f_rt, s_rt = _style_for("rare_tiered", 35, 2)
        _emit_rule(
            out,
            f"[10] EQUIPO IDENTIFICABLE POR TIER (UnidentifiedItemTier >= {cfg.min_unid_tier})",
            "Show",
            [
                f"Class == {_quote_list(ALL_WEAPON_OFFHAND_CLASSES + ARMOUR_CLASSES)}",
                "Rarity >= Magic",
                "Rarity <= Rare",
                f"UnidentifiedItemTier >= {cfg.min_unid_tier}",
            ],
            style_tuple=_strip_beam(st_rt, keep_icon=True),
            font_size=f_rt,
        )

    def _emit_jewelry_flasks(out: list[str]) -> None:
        if cfg.show_jewelry_jewels:
            st_cb, f_cb, s_cb = _style_for("craft_base", 36, 2)
            _emit_rule(
                out,
                "[11a] AMULETOS ENCANTADOS (NO CORRUPTOS)",
                "Show",
                ['Class == "Amulets"', "AnyEnchantment True", "Corrupted False"],
                style_tuple=st_cb,
                font_size=f_cb,
                sound_id=s_cb,
                sound_vol=int(vol * 0.7),
                sounds_enabled=snd_on,
                beam_temp=True,
            )
            _emit_rule(
                out,
                "[11a] BASES DE JOYERÍA ESPECIAL (iLvl >= 82)",
                "Show",
                ["ItemLevel >= 82", "Rarity <= Magic", f"BaseType == {_quote_list(SPECIAL_JEWELLERY_BASES)}"],
                style_tuple=st_cb,
                font_size=f_cb,
                sound_id=s_cb,
                sound_vol=int(vol * 0.75),
                sounds_enabled=snd_on,
                beam_temp=True,
            )
            st_j, f_j, _s_j = _style_for("rare_tiered", 35, 0)
            _emit_rule(
                out,
                "[11j] JOYAS TIME-LOST (ENDGAME)",
                "Show",
                ['Class == "Jewels"', 'BaseType "Time-Lost"'],
                style_tuple=st_cb,
                font_size=36,
                sound_id=2,
                sound_vol=int(vol * 0.7),
                sounds_enabled=snd_on,
                beam_temp=True,
            )
            _emit_rule(
                out,
                "[11j] JOYAS RARAS (RUBY / EMERALD / SAPPHIRE / DIAMOND)",
                "Show",
                ['Class == "Jewels"', "Rarity == Rare"],
                style_tuple=_strip_beam(st_j, keep_icon=True),
                font_size=f_j,
            )
            _emit_rule(
                out,
                "[11j] JOYAS MÁGICAS / NORMALES (DISCRETAS, NUNCA OCULTAS)",
                "Show",
                ['Class == "Jewels"', "Rarity <= Magic"],
                style_tuple=((150, 215, 245, 235), (80, 150, 195, 190), (14, 26, 38, 205), "", ""),
                font_size=29,
                disable_sound=True,
            )
            _emit_rule(
                out,
                "[11] ANILLOS, AMULETOS, CINTURONES Y JEWELS",
                "Show",
                [
                    "Rarity >= Rare",
                    'Class == "Rings" "Amulets" "Belts" "Jewels"',
                ],
                style_tuple=_strip_beam(st_j, keep_icon=True),
                font_size=f_j,
            )
            _emit_rule(
                out,
                "[11b] JOYERÍA EN CAMPAÑA (AreaLevel < 65)",
                "Show",
                ["AreaLevel < 65", 'Class == "Rings" "Amulets"', "Rarity <= Rare"],
                style_tuple=_strip_beam(st_j, keep_icon=False),
                font_size=max(31, f_j - 3),
            )
            _emit_rule(
                out,
                "[11b] CHARMS (NORMAL / MÁGICO)",
                "Show",
                [
                    "Rarity <= Magic",
                    'Class == "Charms"',
                ],
                style_tuple=_strip_beam(st_j, keep_icon=False),
                font_size=max(30, f_j - 3),
            )

        if cfg.show_endgame_flasks:
            _emit_rule(
                out,
                "[12] GARGANTUAN MANA FLASK (BASE LAVIANGA NO CORRUPTA)",
                "Show",
                ['Class == "Mana Flasks"', 'BaseType == "Gargantuan Mana Flask"', "Rarity == Normal", "Corrupted False"],
                font_size=33,
            )
            if cfg.strictness != "uber":
                _emit_rule(
                    out,
                    "[12a] FRASCOS CON CALIDAD (PARA DESGUACE DE BAUBLES)",
                    "Show",
                    ['Class == "Life Flasks" "Mana Flasks"', "Quality >= 1", "Rarity <= Magic"],
                    style_tuple=((195, 215, 225, 220), (110, 145, 160, 175), (14, 22, 26, 190), "", ""),
                    font_size=28,
                    disable_sound=True,
                )
            _emit_rule(
                out,
                "[12b] FRASCOS ULTIMATE (VIDA Y MANÁ)",
                "Show",
                [
                    'Class == "Life Flasks" "Mana Flasks"',
                    'BaseType == "Ultimate Life Flask" "Ultimate Mana Flask"',
                    "Rarity <= Rare",
                ],
                font_size=32,
            )

    section_emitters = {
        "currency": _emit_currency,
        "content_1_0_1": _emit_content_1_0_1,
        "omens": _emit_omens,
        "endgame_keys": _emit_endgame_keys,
        "waystones": _emit_waystones,
        "gems": _emit_gems,
        "augments": _emit_augments,
        "uniques": _emit_uniques,
        "exceptional": _emit_exceptional,
        "build_gear": _emit_build_gear,
        "tiered_rares": _emit_tiered_rares,
        "jewelry_flasks": _emit_jewelry_flasks,
    }

    for sec_key in _normalize_section_order(cfg.section_order):
        fn = section_emitters.get(sec_key)
        if fn is not None:
            fn(lines)

    # ==========================================================================
    # PIE DE FILTRO: ORO, CURRENCY BÁSICA, DESGUACE, FADE Y LIMPIEZA FINAL
    # ==========================================================================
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

    if cfg.show_salvage_items:
        if cfg.compact_salvage_only:
            _emit_rule(
                lines,
                "[15] DESGUACE COMPACTO (<= 2x2): ENGARCES (>= 1) Y CALIDAD (>= 10%)",
                "Show",
                ["Sockets >= 1", "Rarity <= Rare", "Width <= 2", "Height <= 2"],
                font_size=31,
            )
            _emit_rule(
                lines,
                "[15] DESGUACE COMPACTO (1x4): ENGARCES (>= 1)",
                "Show",
                ["Sockets >= 1", "Rarity <= Rare", "Width == 1", "Height <= 4"],
                font_size=31,
            )
            _emit_rule(
                lines,
                "[15] DESGUACE COMPACTO (<= 2x2): CALIDAD (>= 10%)",
                "Show",
                ["Quality >= 10", "Rarity <= Rare", "Width <= 2", "Height <= 2"],
                font_size=31,
            )
            _emit_rule(
                lines,
                "[15] DESGUACE COMPACTO (1x4): CALIDAD (>= 10%)",
                "Show",
                ["Quality >= 10", "Rarity <= Rare", "Width == 1", "Height <= 4"],
                font_size=31,
            )
        else:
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

    if cfg.dynamic_leveling_rules:
        if off_wep_classes:
            _emit_rule(
                lines,
                "[15b] ENDGAME T15+: OCULTAR ARMAS FUERA DE TU BUILD (AreaLevel >= 79)",
                "Hide",
                ["AreaLevel >= 79", "Rarity <= Rare", f"Class == {_quote_list(off_wep_classes)}"],
                font_size=18,
                disable_sound=True,
            )
        if eff_def != "all":
            for grp in _off_defense_hide_cond_groups(eff_def):
                _emit_rule(
                    lines,
                    f"[15b] OCULTAR ARMADURA BLANCA/MÁGICA FUERA DE DEFENSA ({def_label})",
                    "Hide",
                    [
                        f"AreaLevel >= {cfg.leveling_transition_area}",
                        "Rarity <= Magic",
                        'Class == "Body Armours" "Helmets" "Gloves" "Boots"',
                        "Quality <= 20",
                        "Sockets <= 2",
                    ] + grp,
                    font_size=18,
                    disable_sound=True,
                )
        for a_min, d_lt in ((20, 10), (35, 22), (50, 36), (65, 52)):
            _emit_rule(
                lines,
                f"[15c] RETIRAR BASES OBSOLETAS (AreaLevel >= {a_min}, DropLevel < {d_lt})",
                "Hide",
                [f"AreaLevel >= {a_min}", f"DropLevel < {d_lt}", "Rarity <= Magic", "Quality <= 15", "Sockets <= 1"],
                font_size=18,
                disable_sound=True,
            )

    if cfg.fade_offbuild_rares and cfg.strictness != "uber":
        st_rf, f_rf, _s_rf = _style_for("rare_fade", 26, 0)
        _emit_rule(
            lines,
            "[15d] RAROS FUERA DE BUILD (ATENUADOS, PEQUEÑOS, SIN SONIDO)",
            "Show",
            ["AreaLevel >= 16", "Rarity == Rare"],
            style_tuple=st_rf,
            font_size=f_rf,
            disable_sound=True,
        )

    if cfg.extra_raw_rules and cfg.extra_raw_rules.strip():
        lines.extend([
            "# [16] REGLAS EXTRA IMPORTADAS",
            cfg.extra_raw_rules.strip(),
            "",
        ])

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
    "AnyEnchantment", "AreaLevel", "BaseArmour", "BaseEnergyShield", "BaseEvasion",
    "BaseType", "Class", "Corrupted", "DisableDropSound", "DropLevel", "GemLevel",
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
        _entry("Bloodvial of Sevira", "Contenido 1.0.1 Tier S", config.show_1_0_1_content, "content_s", 37, sound=True),
        _entry("Exalted Orb", "Currency Tier A", config.show_tier_a_currency, "tier_a", 39, sound=True),
        _entry("Omen of Whittling", "Presagio Tier S", config.show_omens, "omen_s", 42, sound=True),
        _entry("Waystone (Tier 15)", "Mapa Endgame", config.show_waystones and config.min_waystone_tier <= 15, "waystone_hi", 40, sound=True),
        _entry("Sevira's Malice", "Lineage Support", config.show_1_0_1_content, "lineage_gem", 40, sound=True),
        _entry("Uncut Skill Gem (20)", "Gema Alta", config.show_uncut_gems, "gem_hi", 41, sound=True),
        _entry(f"{sample_unique} ({sample_chance})", "Único de tu Build", config.show_uniques and config.highlight_build_uniques, "unique_build", 43, sound=True),
        _entry("Wanderlust (1 Ex)", "Único Común", config.show_uniques, "unique_fade" if config.fade_low_value_uniques else "unique", 26 if config.fade_low_value_uniques else 38, sound=not config.fade_low_value_uniques),
        _entry(f"{sample_craft} (22% Q / 2S)", "Excepcional Build", config.show_exceptional_bases, "exceptional", 37, sound=True),
        _entry(f"{sample_craft} (iLvl {config.min_craft_ilvl})", "Base Crafteo Build", config.show_build_craft_bases, "craft_base", 39, sound=True),
        _entry("Austere Garb (T4 Rare)", "Equipo de tu Build", True, "build_gear", 36, sound=True),
        _entry("Raro fuera de build", "Raro Atenuado", config.fade_offbuild_rares, "rare_fade", 26, sound=False),
        _entry(f"{sample_chance} (Normal)", "Base Chance Orb", config.show_chance_bases, "chance", 36, sound=True),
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
    if op == "!=":
        return actual != target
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
    num_key_map = {
        "ItemLevel": "ilvl",
        "AreaLevel": "area_level",
        "DropLevel": "drop_level",
        "GemLevel": "gem_level",
        "WaystoneTier": "waystone_tier",
        "StackSize": "stack_size",
        "Sockets": "sockets",
        "Quality": "quality",
        "UnidentifiedItemTier": "unid_tier",
        "Width": "width",
        "Height": "height",
        "BaseArmour": "base_armour",
        "BaseEvasion": "base_evasion",
        "BaseEnergyShield": "base_es",
    }
    bool_key_map = {
        "Corrupted": "corrupted",
        "Mirrored": "mirrored",
        "AnyEnchantment": "any_enchantment",
        "HasVaalUniqueMod": "has_vaal_unique_mod",
        "IsVaalUnique": "is_vaal_unique",
        "Identified": "identified",
    }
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
            m = re.match(r"^(>=|<=|==|!=|>|<|=)\s*(\w+)$", rest)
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
        elif kw in num_key_map:
            m = re.match(r"^(>=|<=|==|!=|>|<|=)\s*(\d+)$", rest)
            if not m:
                continue
            if not _eval_num_cond(int(drop.get(num_key_map[kw], 0) or 0), m.group(1), int(m.group(2))):
                return False
        elif kw in bool_key_map:
            want = rest.strip().lower() == "true"
            actual_b = bool(drop.get(bool_key_map[kw], False))
            if actual_b != want:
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
    drop_level: int = 0,
    gem_level: int = 0,
    waystone_tier: int = 0,
    stack_size: int = 1,
    sockets: int = 0,
    quality: int = 0,
    unid_tier: int = 0,
    width: int = 1,
    height: int = 2,
    corrupted: bool = False,
    mirrored: bool = False,
    any_enchantment: bool = False,
    has_vaal_unique_mod: bool = False,
    is_vaal_unique: bool = False,
    identified: bool = False,
    base_armour: int = 0,
    base_evasion: int = 0,
    base_es: int = 0,
) -> dict[str, Any]:
    """Evalúa un objeto simulado contra el texto .filter y devuelve la regla ganadora y su estilo."""
    drop = {
        "item_class": item_class,
        "base_type": base_type,
        "rarity": rarity,
        "ilvl": ilvl,
        "area_level": area_level,
        "drop_level": drop_level,
        "gem_level": gem_level,
        "waystone_tier": waystone_tier,
        "stack_size": stack_size,
        "sockets": sockets,
        "quality": quality,
        "unid_tier": unid_tier,
        "width": width,
        "height": height,
        "corrupted": corrupted,
        "mirrored": mirrored,
        "any_enchantment": any_enchantment,
        "has_vaal_unique_mod": has_vaal_unique_mod,
        "is_vaal_unique": is_vaal_unique,
        "identified": identified,
        "base_armour": base_armour,
        "base_evasion": base_evasion,
        "base_es": base_es,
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
        from .app_security import safe_zlib_decompress

        data_bytes = safe_zlib_decompress(base64.urlsafe_b64decode(b64.encode("ascii")), max_bytes=5 * 1024 * 1024)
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
