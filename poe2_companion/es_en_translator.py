"""
Traductor ligero ES -> EN para clientes de Path of Exile 2 en español.
Traduce divisas, llaves, gemas sin cortar, esencias, presagios (omens), runas,
waystones y modificadores frecuentes para consultar la API oficial de Trade2 en inglés.
"""
from __future__ import annotations

import re
import unicodedata


def _strip_accents_low(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", (text or "").strip())
    no_acc = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", no_acc).lower().strip()


SPANISH_TO_ENGLISH_ITEMS: dict[str, str] = {
    # Divisas principales
    "orbe divino": "Divine Orb",
    "orbe exaltado": "Exalted Orb",
    "orbe del caos": "Chaos Orb",
    "orbe de caos": "Chaos Orb",
    "orbe de anulacion": "Orb of Annulment",
    "orbe vaal": "Vaal Orb",
    "orbe real": "Regal Orb",
    "orbe de alquimia": "Orb of Alchemy",
    "orbe de transmutacion": "Orb of Transmutation",
    "orbe de aumento": "Orb of Augmentation",
    "orbe de artifice": "Artificer's Orb",
    "orbe de probabilidad": "Orb of Chance",
    "orbe de fractura": "Fracturing Orb",
    "espejo de kalandra": "Mirror of Kalandra",
    "piedra de afilar": "Blacksmith's Whetstone",
    "piedra de afilar del herrero": "Blacksmith's Whetstone",
    "chatarra de armero": "Armourer's Scrap",
    "chatarra del armero": "Armourer's Scrap",
    "grabador arcanista": "Arcanist's Etcher",
    "prisma de tallador": "Gemcutter's Prism",
    "prisma del tallador": "Gemcutter's Prism",
    "baratija de soplador de vidrio": "Glassblower's Bauble",
    "pergamino de sabiduria": "Scroll of Wisdom",
    "fragmento de orbe real": "Regal Shard",
    "fragmento de orbe de artifice": "Artificer's Shard",
    "fragmento de orbe de probabilidad": "Chance Shard",
    # Llaves, trials, gemas y mapas
    "barya de djinn": "Djinn Barya",
    "barya del djinn": "Djinn Barya",
    "moneda de djinn": "Djinn Barya",
    "ultimatum inscrito": "Inscribed Ultimatum",
    "diario de expedicion": "Expedition Logbook",
    "gema de habilidad sin cortar": "Uncut Skill Gem",
    "gema de espiritu sin cortar": "Uncut Spirit Gem",
    "gema de asistencia sin cortar": "Uncut Support Gem",
    "gema de soporte sin cortar": "Uncut Support Gem",
    "piedra de camino": "Waystone",
    "piedra de brecha": "Breachstone",
    "simulacro": "Simulacrum",
    "fragmento de crisis antiguo": "Ancient Crisis Fragment",
    "fragmento de crisis desvanecido": "Faded Crisis Fragment",
    "fragmento de crisis erosionado": "Weathered Crisis Fragment",
    # Esencias base (sufijos)
    "esencia del cuerpo": "Essence of the Body",
    "esencia de la mente": "Essence of the Mind",
    "esencia de mejora": "Essence of Enhancement",
    "esencia de abrasion": "Essence of Abrasion",
    "esencia de llamas": "Essence of Flames",
    "esencia de hielo": "Essence of Ice",
    "esencia electrica": "Essence of Electricity",
    "esencia de electricidad": "Essence of Electricity",
    "esencia de celeridad": "Essence of Haste",
    "esencia de hechiceria": "Essence of Sorcery",
    "esencia de ruina": "Essence of Ruin",
    "esencia de batalla": "Essence of Battle",
    "esencia de tormento": "Essence of Torment",
    "esencia de aislamiento": "Essence of Insulation",
    "esencia de deshielo": "Essence of Thawing",
    "esencia de conexion a tierra": "Essence of Grounding",
    # Presagios (Omens)
    "presagio de tallado": "Omen of Whittling",
    "presagio de exaltacion siniestra": "Omen of Sinistral Exaltation",
    "presagio de exaltacion diestra": "Omen of Dextral Exaltation",
    "presagio de anulacion siniestra": "Omen of Sinistral Annulment",
    "presagio de anulacion diestra": "Omen of Dextral Annulment",
    "presagio de borrado siniestro": "Omen of Sinistral Erasure",
    "presagio de borrado diestro": "Omen of Dextral Erasure",
    "presagio de corrupcion": "Omen of Corruption",
    "presagio de exaltacion mayor": "Omen of Greater Exaltation",
    "presagio de coronacion real": "Omen of Regal Coronation",
    # Runas comunes
    "runa de hierro": "Iron Rune",
    "runa del desierto": "Desert Rune",
    "runa glacial": "Glacial Rune",
    "runa de tormenta": "Storm Rune",
    "runa mental": "Mind Rune",
    "runa corporal": "Body Rune",
    "runa de inspiracion": "Inspiration Rune",
    "runa de vision": "Vision Rune",
    "runa de renacimiento": "Rebirth Rune",
    "runa de piedra": "Stone Rune",
    "runa de robustez": "Robust Rune",
    "runa de resolucion": "Resolve Rune",
    "runa de adepto": "Adept Rune",
    # Emociones líquidas (Delirium)
    "ira liquida": "Liquid Ire",
    "culpa liquida": "Liquid Guilt",
    "codicia liquida": "Liquid Greed",
    "paranoia liquida": "Liquid Paranoia",
    "envidia liquida": "Liquid Envy",
    "disgusto liquido": "Liquid Disgust",
    "desesperacion liquida": "Liquid Despair",
    "miedo liquido": "Liquid Fear",
    "sufrimiento liquido": "Liquid Suffering",
    "aislamiento liquido": "Liquid Isolation",
}

_ESSENCE_TIER_PREFIXES: tuple[tuple[str, str], ...] = (
    ("esencia perfecta ", "Perfect "),
    ("esencia mayor ", "Greater "),
    ("esencia menor ", "Lesser "),
)

_LEVEL_SUFFIX_RE = re.compile(r"\s*\((?:nivel|level|grado|tier)\s+(\d+)\)\s*$", re.IGNORECASE)


def translate_spanish_item_name(name: str) -> str:
    """Traduce un nombre base/divisa/llave/gema de PoE 2 del español al inglés."""
    raw = (name or "").strip()
    if not raw:
        return ""

    suffix = ""
    base = raw
    m_lvl = _LEVEL_SUFFIX_RE.search(raw)
    if m_lvl:
        num = m_lvl.group(1)
        low_suf = m_lvl.group(0).lower()
        tag = "Tier" if ("tier" in low_suf or "piedra de camino" in _strip_accents_low(raw)) else "Level"
        suffix = f" ({tag} {num})"
        base = raw[: m_lvl.start()].strip()

    key = _strip_accents_low(base)
    if key in SPANISH_TO_ENGLISH_ITEMS:
        return SPANISH_TO_ENGLISH_ITEMS[key] + suffix

    # Esencias compuestas: "Esencia mayor de abrasión" -> "Greater Essence of Abrasion"
    for sp_pref, en_pref in _ESSENCE_TIER_PREFIXES:
        if key.startswith(sp_pref):
            rest = "esencia " + key[len(sp_pref):]
            if rest in SPANISH_TO_ENGLISH_ITEMS:
                return en_pref + SPANISH_TO_ENGLISH_ITEMS[rest] + suffix

    # Variantes con "greater/perfect" delante de llave española
    if key.startswith("runa ") and key in SPANISH_TO_ENGLISH_ITEMS:
        return SPANISH_TO_ENGLISH_ITEMS[key] + suffix

    return raw


_MOD_TRANSLATION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^([+-]?\d+(?:\.\d+)?)%\s+a\s+todas\s+las\s+resistencias\s+elementales$", re.I), r"\1% to all Elemental Resistances"),
    (re.compile(r"^([+-]?\d+(?:\.\d+)?)%\s+a\s+la\s+resistencia\s+al\s+fuego$", re.I), r"\1% to Fire Resistance"),
    (re.compile(r"^([+-]?\d+(?:\.\d+)?)%\s+a\s+la\s+resistencia\s+al\s+fr[ií]o$", re.I), r"\1% to Cold Resistance"),
    (re.compile(r"^([+-]?\d+(?:\.\d+)?)%\s+a\s+la\s+resistencia\s+al\s+rayo$", re.I), r"\1% to Lightning Resistance"),
    (re.compile(r"^([+-]?\d+(?:\.\d+)?)%\s+a\s+la\s+resistencia\s+al\s+caos$", re.I), r"\1% to Chaos Resistance"),
    (re.compile(r"^([+-]?\d+(?:\.\d+)?)\s+a\s+la\s+vida\s+m[aá]xima$", re.I), r"\1 to maximum Life"),
    (re.compile(r"^([+-]?\d+(?:\.\d+)?)\s+al?\s+man[aá]\s+m[aá]ximo$", re.I), r"\1 to maximum Mana"),
    (re.compile(r"^([+-]?\d+(?:\.\d+)?)\s+al?\s+escudo\s+de\s+energ[ií]a\s+m[aá]ximo$", re.I), r"\1 to maximum Energy Shield"),
    (re.compile(r"^([+-]?\d+(?:\.\d+)?)\s+al?\s+esp[ií]ritu$", re.I), r"\1 to Spirit"),
    (re.compile(r"^([+-]?\d+(?:\.\d+)?)%\s+de\s+velocidad\s+de\s+movimiento\s+aumentada$", re.I), r"\1% increased Movement Speed"),
    (re.compile(r"^([+-]?\d+(?:\.\d+)?)%\s+de\s+velocidad\s+de\s+ataque\s+aumentada$", re.I), r"\1% increased Attack Speed"),
    (re.compile(r"^([+-]?\d+(?:\.\d+)?)%\s+de\s+velocidad\s+de\s+lanzamiento\s+aumentada$", re.I), r"\1% increased Cast Speed"),
    (re.compile(r"^([+-]?\d+(?:\.\d+)?)%\s+de\s+da[ñn]o\s+f[ií]sico\s+aumentado$", re.I), r"\1% increased Physical Damage"),
    (re.compile(r"^([+-]?\d+(?:\.\d+)?)\s+a\s+todos\s+los\s+atributos$", re.I), r"\1 to all Attributes"),
    (re.compile(r"^([+-]?\d+(?:\.\d+)?)\s+a\s+la\s+fuerza$", re.I), r"\1 to Strength"),
    (re.compile(r"^([+-]?\d+(?:\.\d+)?)\s+a\s+la\s+destreza$", re.I), r"\1 to Dexterity"),
    (re.compile(r"^([+-]?\d+(?:\.\d+)?)\s+a\s+la\s+inteligencia$", re.I), r"\1 to Intelligence"),
    (re.compile(r"^([+-]?\d+)\s+al?\s+nivel\s+de\s+todas\s+las\s+habilidades\s+de\s+hechizos$", re.I), r"\1 to Level of all Spell Skills"),
    (re.compile(r"^([+-]?\d+)\s+al?\s+nivel\s+de\s+todas\s+las\s+habilidades\s+cuerpo\s+a\s+cuerpo$", re.I), r"\1 to Level of all Melee Skills"),
    (re.compile(r"^([+-]?\d+)\s+al?\s+nivel\s+de\s+todas\s+las\s+habilidades\s+de\s+proyectil(?:es)?$", re.I), r"\1 to Level of all Projectile Skills"),
    (re.compile(r"^([+-]?\d+)\s+al?\s+nivel\s+de\s+todas\s+las\s+habilidades\s+de\s+esbirros$", re.I), r"\1 to Level of all Minion Skills"),
)


def translate_spanish_mod_line_to_english(line: str) -> str:
    """Traduce modificadores explícitos frecuentes de PoE 2 del español al inglés de Trade2."""
    raw = (line or "").strip()
    if not raw:
        return ""
    for pat, repl in _MOD_TRANSLATION_PATTERNS:
        if pat.match(raw):
            return pat.sub(repl, raw)
    return raw
