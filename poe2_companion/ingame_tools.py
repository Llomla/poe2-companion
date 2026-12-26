"""
Herramientas puras de comodidad in-game para Path of Exile 2 (sin Qt, 100% offline y legal para GGG ToS):
1. Detector instantáneo de Waystones peligrosas al copiar (F9 / Ctrl+C).
2. Generador visual de Regex para alijo de Waystones, vendedores y build activa.
3. Chuleta rápida de PoE 2: 10 Emociones Destiladas, recetas populares de Instill,
   Trials (Sekhemas y Chaos) y los 7 Jefes Pinnacle.
4. Buscador universal (Ctrl+K) sobre pestañas, nodos reales, 512 únicos, gemas, zonas y comandos.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Optional

from .campaign_data import CAMPAIGN_ZONE_TIPS
from .item_evaluator import infer_build_damage_types
from .models import BuildGuide, BuildStage
from .uniques_db import get_unique_db


# ==============================================================================
# 1. DETECTOR INSTANTÁNEO DE WAYSTONES PELIGROSAS (F9 / Ctrl+C)
# ==============================================================================
@dataclass
class WaystoneCheckReport:
    name: str
    tier: int
    rarity: str
    corrupted: bool
    waystone_drop_pct: int = 0
    item_rarity_pct: int = 0
    item_quantity_pct: int = 0
    pack_size_pct: int = 0
    delirium_pct: int = 0
    danger_score: int = 0
    verdict: str = "SEGURA"  # "SEGURA" | "PRECAUCIÓN" | "PELIGROSA"
    verdict_color: str = "#4ade80"
    mods: list[str] = field(default_factory=list)
    danger_mods: list[str] = field(default_factory=list)
    caution_mods: list[str] = field(default_factory=list)
    build_specific_warnings: list[str] = field(default_factory=list)
    rewards_summary: list[str] = field(default_factory=list)
    anti_danger_regex: str = ""


_WAYSTONE_DANGER_RULES: list[tuple[str, int, str, str]] = [
    # (pattern, weight, short_tag_es, category)
    (r"cannot regenerate life", 4, "Sin regeneración de vida", "recovery"),
    (r"cannot leech", 3, "Sin robo (leech)", "recovery"),
    (r"less recovery rate", 3, "Menos recuperación de vida/ES", "recovery"),
    (r"-\d+%\s*to maximum player resistances|maximum resistances", 4, "-% Resistencias máximas", "maxres"),
    (r"elemental weakness", 3, "Maldición Elemental Weakness", "curse"),
    (r"temporal chains", 2, "Maldición Temporal Chains (lento)", "curse"),
    (r"enfeeble", 2, "Maldición Enfeeble (-daño)", "curse"),
    (r"vulnerability", 2, "Maldición Vulnerability (+daño físico)", "curse"),
    (r"penetrates?\s*\d+%\s*elemental", 3, "Monstruos penetran resistencias", "pen"),
    (r"gain\s*\d+%\s*of (?:damage|physical damage) as extra", 2, "Monstruos con +% daño extra", "extra_dmg"),
    (r"critical strike chance|critical damage bonus|(?:increased|more).*extra damage from critical", 2, "Críticos letales en monstruos", "crit_mob"),
    (r"reduced extra damage from critical strikes", 2, "Enemigos resisten tu Crítico", "player_crit"),
    (r"less cooldown recovery", 2, "Menos recuperación de cooldown", "cdr"),
    (r"less (?:armour|evasion|energy shield)|less global defences", 2, "Reducción de defensas", "def"),
    (r"less flask charges|reduced flask charges", 1, "Menos cargas de frascos", "flask"),
    (r"burning ground", 1, "Suelo ardiente (DoT)", "ground"),
    (r"chilled ground", 1, "Suelo helado (ralentiza)", "ground"),
    (r"shocked ground", 2, "Suelo electrocutado (+daño recibido)", "ground"),
    (r"increased monster.*speed|attack.*cast.*movement speed", 1, "Monstruos acelerados", "speed"),
    (r"monster(?:s)? (?:are|have).*(?:elemental|chaos) resistance", 1, "Enemigos con resistencias altas", "res_mob"),
    (r"increased monster damage", 2, "Más daño de monstruos", "extra_dmg"),
    (r"more monster life", 1, "Monstruos con más vida", "tank"),
    (r"poison on hit|bleed on hit|ignites? on hit", 1, "Ailments al golpear", "ailment"),
    (r"stun threshold|elemental ailment threshold", 1, "Enemigos resisten stun/ailments", "threshold"),
]


def is_waystone_clipboard_text(text: str) -> bool:
    raw = (text or "").strip()
    if not raw:
        return False
    low = raw.lower()
    if re.search(r"^(?:item class|clase de objeto):\s*waystones?\b", low, re.M):
        return True
    if "waystone tier:" in low or "nivel de piedra del camino:" in low:
        return True
    if re.search(r"^waystone\s*\(tier\s*\d+\)", low, re.M):
        return True
    return False


def _collect_build_keywords(build: Optional[BuildGuide]) -> set[str]:
    if not build:
        return set()
    parts: list[str] = [build.title, build.class_name, build.ascendancy]
    parts.extend(build.key_mechanics or [])
    parts.extend(build.combo_rotation or [])
    for st in build.stages[:4]:
        parts.extend(st.gear_notes or [])
        parts.append(st.gameplay_notes or "")
        for sg in st.skills:
            parts.append(sg.main_skill or "")
            parts.extend(sg.supports or [])
    txt = " ".join(parts).lower()
    kws: set[str] = set()
    for key, pats in (
        ("crit", ("crit", "ambush", "assassinate", "malice")),
        ("es", ("energy shield", "escudo de energía", "grim feast", "ci ", "chaos inoculation")),
        ("evasion", ("evasion", "evasión", "ghost dance")),
        ("armour", ("armour", "armadura", "iron reflexes")),
        ("leech", ("leech", "robo")),
        ("regen", ("regen", "regener", "recoup")),
        ("cooldown", ("cooldown", "cdr", "eclipse", "hour glass", "hourglass")),
    ):
        if any(p in txt for p in pats):
            kws.add(key)
    return kws


def analyze_clipboard_waystone(text: str, build: Optional[BuildGuide] = None) -> Optional[WaystoneCheckReport]:
    if not is_waystone_clipboard_text(text):
        return None
    raw = (text or "").replace("\r\n", "\n")
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]

    rarity = "Normal"
    name = "Waystone"
    tier = 1
    corrupted = False
    ws_drop = 0
    item_rarity = 0
    item_qty = 0
    pack_size = 0
    delirium_pct = 0

    m_rar = re.search(r"^(?:Rarity|Rareza):\s*(.+)$", raw, re.I | re.M)
    if m_rar:
        rarity = m_rar.group(1).strip()

    # Nombre después de la línea Rarity:
    for i, ln in enumerate(lines):
        if ln.lower().startswith(("rarity:", "rareza:")) and i + 1 < len(lines):
            cand = lines[i + 1]
            if not cand.startswith("----"):
                name = cand
                if i + 2 < len(lines) and not lines[i + 2].startswith("----"):
                    if lines[i + 2].lower() != name.lower() and "waystone" in lines[i + 2].lower():
                        name = f"{cand} ({lines[i + 2]})"
            break

    m_tier = re.search(r"(?:Waystone Tier|Nivel de piedra del camino):\s*(\d+)", raw, re.I)
    if not m_tier:
        m_tier = re.search(r"\(Tier\s*(\d+)\)", raw, re.I)
    if m_tier:
        tier = max(1, min(16, int(m_tier.group(1))))

    if re.search(r"^(?:Corrupted|Corrupto)$", raw, re.I | re.M):
        corrupted = True

    m_ws = re.search(r"(?:(\d+)%\s*increased Waystones found|Waystone Drop Chance:\s*\+?(\d+)%)", raw, re.I)
    if m_ws:
        ws_drop = int(m_ws.group(1) or m_ws.group(2))
    m_ir = re.search(r"(\d+)%\s*increased Rarity of Items found", raw, re.I)
    if m_ir:
        item_rarity = int(m_ir.group(1))
    m_iq = re.search(r"(\d+)%\s*increased Quantity of Items found", raw, re.I)
    if m_iq:
        item_qty = int(m_iq.group(1))
    m_pk = re.search(r"(\d+)%\s*increased Pack Size", raw, re.I)
    if m_pk:
        pack_size = int(m_pk.group(1))
    m_del = re.search(r"(\d+)%\s*Delirious", raw, re.I)
    if m_del:
        delirium_pct = int(m_del.group(1))

    # Extraer líneas de modificadores tras el último bloque de propiedades base
    sections = [s.strip() for s in re.split(r"-{4,}", raw) if s.strip()]
    mods: list[str] = []
    skip_prefixes = (
        "item class:", "rarity:", "waystone tier:", "item level:", "corrupted",
        "clase de objeto:", "rareza:", "note:", "travel to ", "requires ",
    )
    if len(sections) >= 2:
        for sec in sections[1:]:
            s_lines = [x.strip() for x in sec.splitlines() if x.strip()]
            if not s_lines:
                continue
            if all(x.lower().startswith(skip_prefixes) for x in s_lines):
                continue
            for ln in s_lines:
                low_ln = ln.lower()
                if low_ln.startswith(skip_prefixes):
                    continue
                if any(k in low_ln for k in ("travel to the map device", "can be used in the map device")):
                    continue
                mods.append(ln)

    danger_score = 0
    danger_mods: list[str] = []
    caution_mods: list[str] = []
    build_warnings: list[str] = []
    build_kws = _collect_build_keywords(build)
    dmg_types = infer_build_damage_types(build) if build else {}

    seen_rules: set[str] = set()
    for mod in mods:
        ml = mod.lower()
        for pat, weight, label_es, cat in _WAYSTONE_DANGER_RULES:
            if label_es in seen_rules:
                continue
            if re.search(pat, ml):
                seen_rules.add(label_es)
                danger_score += weight
                if weight >= 3:
                    danger_mods.append(f"{label_es} — {mod}")
                else:
                    caution_mods.append(f"{label_es} — {mod}")

                # Advertencias personalizadas según la build activa
                if cat == "player_crit" and "crit" in build_kws:
                    build_warnings.append("🎯 Tu build escala Crítico: este mod frena fuerte tu DPS.")
                elif cat == "recovery" and ("leech" in build_kws or "regen" in build_kws):
                    build_warnings.append("🩸 Tu build depende de recuperación/leech: riesgo alto de muerte.")
                elif cat == "cdr" and "cooldown" in build_kws:
                    build_warnings.append("⏱️ Tu build usa cooldowns clave: rompe tu rotación.")
                elif cat == "def" and "es" in build_kws and "energy shield" in ml:
                    build_warnings.append("🛡️ Reduce directamente tu Escudo de Energía.")
                elif cat == "def" and "evasion" in build_kws and "evasion" in ml:
                    build_warnings.append("💨 Reduce directamente tu Evasión.")
                elif cat == "res_mob" and dmg_types:
                    top_dmg = max(dmg_types, key=lambda k: dmg_types[k])
                    if top_dmg == "chaos" and "chaos" in ml:
                        build_warnings.append("☠️ Sube la resistencia al Caos (tu daño principal).")
                    elif top_dmg in ("fire", "cold", "lightning") and "elemental" in ml:
                        build_warnings.append("🔥 Sube resistencias Elementales (tu daño principal).")

    if delirium_pct >= 60:
        danger_score += 2
        caution_mods.append(f"Delirium alto ({delirium_pct}%)")

    if danger_score >= 6:
        verdict, color = "PELIGROSA", "#f87171"
    elif danger_score >= 3:
        verdict, color = "PRECAUCIÓN", "#fbbf24"
    else:
        verdict, color = "SEGURA", "#4ade80"

    rewards: list[str] = []
    if ws_drop:
        rewards.append(f"+{ws_drop}% Waystones")
    if item_rarity:
        rewards.append(f"+{item_rarity}% Rareza")
    if item_qty:
        rewards.append(f"+{item_qty}% Cantidad")
    if pack_size:
        rewards.append(f"+{pack_size}% Packs")
    if delirium_pct:
        rewards.append(f"{delirium_pct}% Delirious")

    # Deduplicar avisos de build manteniendo orden
    uniq_bw: list[str] = []
    for bw in build_warnings:
        if bw not in uniq_bw:
            uniq_bw.append(bw)

    return WaystoneCheckReport(
        name=name,
        tier=tier,
        rarity=rarity,
        corrupted=corrupted,
        waystone_drop_pct=ws_drop,
        item_rarity_pct=item_rarity,
        item_quantity_pct=item_qty,
        pack_size_pct=pack_size,
        delirium_pct=delirium_pct,
        danger_score=danger_score,
        verdict=verdict,
        verdict_color=color,
        mods=mods,
        danger_mods=danger_mods,
        caution_mods=caution_mods,
        build_specific_warnings=uniq_bw,
        rewards_summary=rewards,
        anti_danger_regex=build_poe2_regex(
            mode="waystones",
            avoid_waystone_keys=["no_regen", "less_rec", "max_res", "ele_weak", "temp_chains", "extra_dmg", "crit_mob"],
            min_tier=max(1, tier),
        )["regex"],
    )


# ==============================================================================
# 2. GENERADOR VISUAL DE REGEX PARA POE 2 (Alijo, Waystones, Vendedores, Build)
# ==============================================================================
WAYSTONE_AVOID_MODS: list[tuple[str, str, str]] = [
    ("no_regen", "Sin regen. de vida", "cannot regen"),
    ("less_rec", "Menos recuperación", "less rec"),
    ("no_leech", "Sin leech", "cannot leech"),
    ("max_res", "-% Res. máximas", "max.*res"),
    ("ele_weak", "Elemental Weakness", "elem.*weak"),
    ("temp_chains", "Temporal Chains", "temp.*chain"),
    ("enfeeble", "Enfeeble", "enfeeble"),
    ("pen", "Penetración elemental", "penetrates"),
    ("extra_dmg", "+% Daño extra", "as extra"),
    ("crit_mob", "Críticos monstruos", "crit"),
    ("ground", "Suelos (burn/chill/shock)", "burn.*ground|chill.*ground|shock.*ground"),
    ("cooldown", "Menos Cooldown Rec.", "less cooldown"),
    ("flask", "Menos cargas de frasco", "flask charges"),
]

VENDOR_FILTERS: list[tuple[str, str, str]] = [
    ("ms_20", "Botas +20–35% Vel. Mov.", r"(2[05]|3[05])%.*mov"),
    ("ms_25", "Botas +25–35% Vel. Mov.", r"(25|3[05])%.*mov"),
    ("plus_skills", "+Niveles a habilidades", "level of all"),
    ("spirit", "+Espíritu (Spirit)", "spirit"),
    ("life", "+Vida máxima", "maximum life"),
    ("res", "Resistencias elementales", "resistance"),
    ("crit", "Prob. / Daño Crítico", "critical"),
    ("cast_atk", "Vel. de ataque / casteo", "(?:attack|cast) speed"),
    ("sockets_qual", "Con engarces / Calidad", "sockets|superior"),
    ("rarity", "Rareza de objetos", "rarity of items"),
]

REGEX_PRESETS: list[dict[str, Any]] = [
    {
        "id": "ws_safe_t15",
        "label": "🗺️ Waystones Seguras T15+",
        "mode": "waystones",
        "avoid_keys": ["no_regen", "less_rec", "max_res", "ele_weak", "temp_chains", "extra_dmg"],
        "min_tier": 15,
        "min_drop_pct": 0,
        "corrupted_mode": "any",
    },
    {
        "id": "ws_juice",
        "label": "💎 Waystones +100% Drop",
        "mode": "waystones",
        "avoid_keys": ["no_regen", "max_res"],
        "min_tier": 14,
        "min_drop_pct": 100,
        "corrupted_mode": "any",
    },
    {
        "id": "vendor_boots",
        "label": "🥾 Botas +25% Vel. + Vida",
        "mode": "vendor",
        "vendor_keys": ["ms_25", "life"],
    },
    {
        "id": "vendor_levels",
        "label": "✨ +Niveles + Spirit",
        "mode": "vendor",
        "vendor_keys": ["plus_skills", "spirit"],
    },
    {
        "id": "build_items",
        "label": "🎯 Gemas/Únicos de Mi Build",
        "mode": "build",
    },
]


def _tier_regex(min_tier: int) -> str:
    t = max(1, min(16, int(min_tier)))
    if t >= 16:
        return "tier: 16"
    if t >= 10:
        d = t - 10
        return f"tier: 1[{d}-6]"
    if t >= 2:
        return f"tier: ([{t}-9]|1[0-6])"
    return ""


def _drop_pct_regex(min_drop_pct: int) -> str:
    p = max(0, int(min_drop_pct))
    if p >= 200:
        return "(?:found|chance).*\\+?([2-9]\\d\\d)%"
    if p >= 150:
        return "(?:found|chance).*\\+?(1[5-9]\\d|[2-9]\\d\\d)%"
    if p >= 100:
        return "(?:found|chance).*\\+?([1-9]\\d\\d)%"
    if p >= 50:
        return "(?:found|chance).*\\+?([5-9]\\d|\\d{3})%"
    return ""


def build_poe2_regex(
    mode: str = "waystones",
    avoid_waystone_keys: Optional[list[str]] = None,
    vendor_keys: Optional[list[str]] = None,
    min_tier: int = 1,
    min_drop_pct: int = 0,
    corrupted_mode: str = "any",  # "any" | "clean" | "corrupted"
    custom_terms: str = "",
    build: Optional[BuildGuide] = None,
    stage: Optional[BuildStage] = None,
) -> dict[str, Any]:
    parts: list[str] = []
    mode_l = (mode or "waystones").strip().lower()

    if mode_l == "waystones":
        avoid_map = {k: rx for k, _lbl, rx in WAYSTONE_AVOID_MODS}
        exclusions = [avoid_map[k] for k in (avoid_waystone_keys or []) if k in avoid_map]
        if exclusions:
            parts.append(f'"!({"|".join(exclusions)})"')
        tr = _tier_regex(min_tier)
        if tr:
            parts.append(f'"{tr}"')
        dr = _drop_pct_regex(min_drop_pct)
        if dr:
            parts.append(f'"{dr}"')
        if corrupted_mode == "clean":
            parts.append("!corrupted")
        elif corrupted_mode == "corrupted":
            parts.append("corrupted")
    elif mode_l == "vendor":
        v_map = {k: rx for k, _lbl, rx in VENDOR_FILTERS}
        selected = [v_map[k] for k in (vendor_keys or []) if k in v_map]
        if selected:
            if len(selected) == 1:
                parts.append(f'"{selected[0]}"')
            else:
                parts.append(f'"{"|".join(selected)}"')
    elif mode_l == "build":
        terms: list[str] = []
        if stage is not None:
            for sg in stage.skills:
                clean_sk = re.sub(r"\s*[|/()].*$", "", sg.main_skill or "").strip()
                if clean_sk:
                    terms.append(re.escape(clean_sk[:14].lower()))
            for un in stage.unique_items[:5]:
                clean_u = re.sub(r"\s*\(.*?\)\s*", "", un or "").strip()
                if clean_u:
                    terms.append(re.escape(clean_u[:14].lower()))
        elif build is not None and build.stages:
            for sg in build.stages[0].skills[:4]:
                clean_sk = re.sub(r"\s*[|/()].*$", "", sg.main_skill or "").strip()
                if clean_sk:
                    terms.append(re.escape(clean_sk[:14].lower()))
        dedup = list(dict.fromkeys(terms))[:6]
        if dedup:
            parts.append(f'"{"|".join(dedup)}"')

    extra = (custom_terms or "").strip()
    if extra:
        toks = [t.strip() for t in re.split(r"[,;]+", extra) if t.strip()]
        for t in toks:
            parts.append(f'"{t}"' if " " in t and not t.startswith('"') else t)

    regex_str = " ".join(parts).strip()
    length = len(regex_str)
    warning = ""
    if length > 250:
        warning = "⚠️ Supera el límite de ~250 caracteres de PoE 2: quita algún filtro."
    elif length > 50:
        warning = "ℹ️ PoE 2 en algunos NPCs recorta a 50 chars (en el Alijo admite hasta 250)."
    return {
        "regex": regex_str,
        "length": length,
        "warning": warning,
        "mode": mode_l,
    }


# ==============================================================================
# 3. CHULETA RÁPIDA POE 2: EMOCIONES / INSTILL, TRIALS Y JEFES PINNACLE
# ==============================================================================
DISTILLED_EMOTIONS_GUIDE: list[dict[str, Any]] = [
    {"tier": 1, "name": "Distilled Ire", "es": "Ira Destilada", "waystone": "Delirium leve / bajo coste", "use": "Notables básicos y de daño temprano"},
    {"tier": 2, "name": "Distilled Guilt", "es": "Culpa Destilada", "waystone": "Delirium bajo / +monstruos", "use": "Notables defensivos y de armadura"},
    {"tier": 3, "name": "Distilled Greed", "es": "Codicia Destilada", "waystone": "+Rareza en Delirium", "use": "Notables de rareza, oro y utilidad"},
    {"tier": 4, "name": "Distilled Paranoia", "es": "Paranoia Destilada", "waystone": "+Monstruos Raros", "use": "Notables de evasión, veneno y caos"},
    {"tier": 5, "name": "Distilled Envy", "es": "Envidia Destilada", "waystone": "+Simulacrum splinters", "use": "Notables de hechizos, velocidad y crítico"},
    {"tier": 6, "name": "Distilled Disgust", "es": "Repugnancia Destilada", "waystone": "+Intensidad Delirium", "use": "Notables de energía y recuperación"},
    {"tier": 7, "name": "Distilled Despair", "es": "Desesperación Destilada", "waystone": "+Splinters y riesgo alto", "use": "Notables de daño elemental y caos alto"},
    {"tier": 8, "name": "Distilled Fear", "es": "Miedo Destilado", "waystone": "+Drops de Delirium altos", "use": "Notables endgame de minions/totems"},
    {"tier": 9, "name": "Distilled Suffering", "es": "Sufrimiento Destilado", "waystone": "Delirium extremo", "use": "Notables muy potentes de escalado"},
    {"tier": 10, "name": "Distilled Isolation", "es": "Aislamiento Destilado", "waystone": "Máximo riesgo/recompensa", "use": "Notables BiS más raros del árbol"},
]

POPULAR_INSTILL_RECIPES: list[dict[str, Any]] = [
    {"notable": "Pure Power", "emotions": ("Distilled Ire", "Distilled Envy", "Distilled Paranoia"), "tag": "Rayo / INT", "note": "Gran bono de daño de rayo por Inteligencia."},
    {"notable": "Stormcharged", "emotions": ("Distilled Ire", "Distilled Greed", "Distilled Envy"), "tag": "Crítico Elemental", "note": "Enorme daño elemental y crítico tras golpe crítico."},
    {"notable": "Spaghettification", "emotions": ("Distilled Suffering", "Distilled Suffering", "Distilled Isolation"), "tag": "Caos / BiS", "note": "Top para builds de Caos y vida/energía."},
    {"notable": "Wild Storm", "emotions": ("Distilled Greed", "Distilled Paranoia", "Distilled Isolation"), "tag": "Rayo", "note": "Más daño de rayo máximo."},
    {"notable": "Melding", "emotions": ("Distilled Guilt", "Distilled Paranoia", "Distilled Disgust"), "tag": "ES / Defensa", "note": "Aumenta máximo de Escudo de Energía y maná."},
    {"notable": "Patient Barrier", "emotions": ("Distilled Guilt", "Distilled Disgust", "Distilled Despair"), "tag": "ES", "note": "Recarga rápida de Escudo de Energía."},
    {"notable": "Enhanced Reflexes", "emotions": ("Distilled Guilt", "Distilled Envy", "Distilled Disgust"), "tag": "Evasión", "note": "Gran impulso de evasión y destreza."},
    {"notable": "Leather Bound Gauntlets", "emotions": ("Distilled Ire", "Distilled Guilt", "Distilled Greed"), "tag": "Armadura / Barata", "note": "Defensa económica para campaña/early maps."},
    {"notable": "Beef", "emotions": ("Distilled Ire", "Distilled Guilt", "Distilled Ire"), "tag": "Fuerza / Barata", "note": "+25 Fuerza rápida para requisitos."},
    {"notable": "Proficiency", "emotions": ("Distilled Greed", "Distilled Greed", "Distilled Ire"), "tag": "Destreza / Barata", "note": "+25 Destreza rápida."},
    {"notable": "Ingenuity", "emotions": ("Distilled Guilt", "Distilled Envy", "Distilled Greed"), "tag": "INT / Barata", "note": "+25 Inteligencia / atributos."},
    {"notable": "High Alert", "emotions": ("Distilled Greed", "Distilled Paranoia", "Distilled Envy"), "tag": "Evasión / Early", "note": "Velocidad y evasión en mapas tempranos."},
    {"notable": "Deadly Force", "emotions": ("Distilled Ire", "Distilled Envy", "Distilled Despair"), "tag": "Crítico", "note": "Excelente aumento de daño y prob. crítica."},
    {"notable": "Heart of Ice", "emotions": ("Distilled Paranoia", "Distilled Envy", "Distilled Fear"), "tag": "Frío", "note": "Penetración y daño de frío."},
    {"notable": "Heavy Frost", "emotions": ("Distilled Guilt", "Distilled Envy", "Distilled Fear"), "tag": "Frío / Freeze", "note": "Mejor congelamiento y daño frío."},
    {"notable": "Overwhelming Strike", "emotions": ("Distilled Ire", "Distilled Paranoia", "Distilled Despair"), "tag": "Melee / Crítico", "note": "Gran opción para ataques cuerpo a cuerpo."},
    {"notable": "Blurred Motion", "emotions": ("Distilled Greed", "Distilled Envy", "Distilled Disgust"), "tag": "Velocidad", "note": "Aumenta precisión y velocidad de ataque."},
    {"notable": "Fast Metabolism", "emotions": ("Distilled Disgust", "Distilled Fear", "Distilled Isolation"), "tag": "Leech / BiS", "note": "El robo de vida no se corta al llegar a vida llena."},
    {"notable": "Subterfuge Mask", "emotions": ("Distilled Paranoia", "Distilled Disgust", "Distilled Despair"), "tag": "ES + Evasión", "note": "Evasión extra según ES del casco."},
    {"notable": "Spectral Ward", "emotions": ("Distilled Disgust", "Distilled Despair", "Distilled Fear"), "tag": "ES + Evasión", "note": "ES extra según evasión de la pechera."},
    {"notable": "Furious Wellspring", "emotions": ("Distilled Ire", "Distilled Greed", "Distilled Paranoia"), "tag": "Rage / Melee", "note": "Regeneración de Rage muy cómoda para Oso/Guerrero."},
    {"notable": "Colossal Weapon", "emotions": ("Distilled Ire", "Distilled Paranoia", "Distilled Disgust"), "tag": "Melee / AoE", "note": "Más área de efecto y fuerza para melee."},
    {"notable": "Crushing Verdict", "emotions": ("Distilled Despair", "Distilled Fear", "Distilled Suffering"), "tag": "Melee / Golpe", "note": "Gran golpe base a cambio de menor velocidad."},
    {"notable": "Searing Heat", "emotions": ("Distilled Ire", "Distilled Envy", "Distilled Disgust"), "tag": "Fuego / Ignite", "note": "Más daño de quemadura e ignite."},
    {"notable": "Endless Circuit", "emotions": ("Distilled Greed", "Distilled Despair", "Distilled Fear"), "tag": "Cargas / Spell", "note": "Muy útil en builds de Power/Frenzy/Endurance."},
    {"notable": "Determined Survivor", "emotions": ("Distilled Guilt", "Distilled Paranoia", "Distilled Greed"), "tag": "Defensa / Escudo", "note": "Mejora bloqueo y defensa con escudo."},
    {"notable": "Righteous Fury", "emotions": ("Distilled Ire", "Distilled Guilt", "Distilled Fear"), "tag": "Esbirros", "note": "Buen impulso temprano para builds de minions."},
    {"notable": "Restless Dead", "emotions": ("Distilled Paranoia", "Distilled Envy", "Distilled Suffering"), "tag": "Esbirros", "note": "Revive esbirros más rápido en combate."},
    {"notable": "Moment of Truth", "emotions": ("Distilled Envy", "Distilled Disgust", "Distilled Despair"), "tag": "Crítico", "note": "Sube fuerte tu daño crítico tras no-crítico."},
    {"notable": "Flowing Metal", "emotions": ("Distilled Guilt", "Distilled Disgust", "Distilled Suffering"), "tag": "Armadura", "note": "Sólida defensa física para endgame."},
]

TRIAL_SEKHEMAS_GUIDE: dict[str, Any] = {
    "title": "🏛️ Trial of the Sekhemas (Honour / Reliquias)",
    "pick": [
        "✅ Reliquias con +Honour Resistance (ideal llegar a 75%) y +Maximum Honour.",
        "✅ Silver Tongue (50% descuento en mercader) — te llena de boons gratis.",
        "✅ Hare Foot (+40% vel. movimiento) — facilita esquivar trampas y jefes.",
        "✅ Moment of Peace / Royal Access (inmunidad temporal o menos daño).",
        "✅ Prioriza salas con Mercader o Fuente Sagrada si tienes el Honour bajo.",
    ],
    "avoid": [
        "☠️ You gain no Armour / Evasion / ES — suele matar tu defensa al instante.",
        "☠️ Monsters deal 30% more damage / Haste — dispara la pérdida de Honour.",
        "☠️ Deceptive Mirror (te manda a una sala aleatoria) — alto riesgo de trampa.",
        "☠️ No Sacred Water / Precios +50% si estás al inicio del piso 1 o 2.",
        "☠️ Salas Gauntlet de trampas si no llevas buena velocidad o dash.",
    ],
}

TRIAL_CHAOS_GUIDE: dict[str, Any] = {
    "title": "🔥 Trial of Chaos (Ultimatum)",
    "pick": [
        "✅ Escalating Damage Taken solo en niveles 1–2 si tu DPS es muy alto.",
        "✅ Impending Doom (círculos grandes fáciles de esquivar con dash).",
        "✅ Choking Miasma / Stormcaller Runes si te mueves constantemente.",
        "✅ Monster Critical Strikes solo si vas muy tanky o con reducción de crítico.",
        "✅ Guarda un frasco instantáneo para las rondas 7–10 y el Trialmaster.",
    ],
    "avoid": [
        "☠️ Petrifying Statues — te congela/petrifica y te borran en 1 segundo.",
        "☠️ Vaal Omnitect Lasers / Volatility si el espacio es pequeño.",
        "☠️ Ruin / Stalking Ruin — 7 marcas de Ruin = pierdes la Trial entera.",
        "☠️ Elemental Resistance Penalty (-% res) si no estás sobrado sobre 75%.",
        "☠️ Less Recovery Rate combinado con Blood Globules en arena cerrada.",
    ],
}

PINNACLE_BOSS_GUIDE: list[dict[str, str]] = [
    {
        "boss": "Xesht, We That Are One",
        "key": "Breachstone (300 Breach Splinters)",
        "tips": "Evita las manos que caen en línea y limpia las olas de manos antes de la fase de rayo.",
    },
    {
        "boss": "The King in the Mists",
        "key": "An Audience with the King (Ritual)",
        "tips": "En el laberinto sigue los wisps luminosos. Quédate QUIETO en el debuff rojo; MUÉVETE en el verde/púrpura.",
    },
    {
        "boss": "Olroth, Origin of the Fall",
        "key": "Expedition Logbook (Boss)",
        "tips": "Alterna entre daño sostenido y esquivar la espada horizontal gigante; lleva inmunidad a Freeze.",
    },
    {
        "boss": "Arbiter of Ash",
        "key": "3 Crisis Fragments (Citadels)",
        "tips": "Jefe final del Atlas. Posiciónate en las zonas seguras marcadas antes de los meteoros de fuego y el rayo.",
    },
    {
        "boss": "Zarokh, the Temporal",
        "key": "Final de Trial of the Sekhemas (4 Pisos)",
        "tips": "Recoge los relojes de arena (time freeze) durante la fase rápida y lleva 75% Honour Resistance.",
    },
    {
        "boss": "The Trialmaster",
        "key": "3 Fates (Trial of Chaos 10 rondas)",
        "tips": "Equipa inmunidad a Corrupted Blood/Bleed si es posible y esquiva los cortes en arco.",
    },
    {
        "boss": "Simulacrum (Kosis & Omniphobia)",
        "key": "Simulacrum (300 Simulacrum Splinters)",
        "tips": "15 oleadas continuas: prioriza recuperación constante, buen AoE y defensas contra Stun/Ailments.",
    },
]


def search_instill_recipes(query: str = "", tree_graph: Optional[Any] = None) -> list[dict[str, Any]]:
    q = (query or "").strip().lower()
    out: list[dict[str, Any]] = []
    for rec in POPULAR_INSTILL_RECIPES:
        hay = f"{rec['notable']} {' '.join(rec['emotions'])} {rec['tag']} {rec['note']}".lower()
        if q and q not in hay:
            continue
        stats_txt = ""
        if tree_graph is not None:
            try:
                tree_graph.ensure_loaded()
                matches = tree_graph.by_name_lower.get(rec["notable"].lower(), [])
                if matches:
                    stats_txt = " · ".join((matches[0].stats or [])[:3])
            except Exception:
                pass
        out.append({**rec, "stats": stats_txt})
    return out


# ==============================================================================
# 3B. PRESETS DE ATLAS POE 2 (ESTRATEGIAS DE FARMEO Y PROGRESIÓN)
# ==============================================================================
ATLAS_STRATEGY_PRESETS: list[dict[str, Any]] = [
    {
        "id": "breach",
        "title": "Breach — Limpieza Rápida & Splinters",
        "difficulty": "Media",
        "profit_tag": "💰 Alto / Constante",
        "best_for": "Builds con buen AoE y velocidad de limpieza (Viper/Spark/Arrow/Minions).",
        "core_atlas_nodes": [
            "Rares / Pack Size / Monster Density en el árbol central",
            "Nodos de Quantity & Rarity en mapas T15+",
            "Bonus de Tablets con Increased Breach Monsters",
        ],
        "mechanic_nodes": [
            "Breach Tree: Crumbling Walls (más Breachs)",
            "Crowned Flesh (más Splinters por Rare)",
            "Interdimensional Assault (mejor densidad y tiempo)",
        ],
        "essence_dowsing_tip": "Si además llevas Esencias, usa Essence of Haste o Abrasion para vender rápido.",
        "tablets_and_waystones": "Breach Precursor Tablets (Quantity / Splinters) + Waystones T15 con +Pack Size.",
        "key_drops": ["Breachstone", "Exalted Orb", "Divine Orb", "Catalyst"],
    },
    {
        "id": "essences",
        "title": "Esencias + Crafteo — Essence Dowsing",
        "difficulty": "Fácil",
        "profit_tag": "💰 Muy Estable (Casi cero riesgo)",
        "best_for": "Cualquier build (incluso al arrancar mapas T1–T10 o SSF).",
        "core_atlas_nodes": [
            "Essence Dowsing: elegir la esencia más cara / útil para tu build",
            "Nodos de chance extra de monstruos aprisionados",
            "Doble esencia por cristal cuando esté disponible",
        ],
        "mechanic_nodes": [
            "Aumentar probabilidad de Greater / Perfect Essences",
            "Usar Vaal Orb sobre cristales con 3+ esencias para subirlas a Greater/Perfect",
        ],
        "essence_dowsing_tip": "Físico/Melee → Option 4 (Abrasion). Resistencias/General → Haste o Body. Caos/Crit → Ruin.",
        "tablets_and_waystones": "Waystones rápidos sin gastar mucho juice; el beneficio sale de las esencias.",
        "key_drops": ["Greater Essence of Abrasion", "Perfect Essence of Abrasion", "Greater Essence of Haste", "Greater Essence of Ruin"],
    },
    {
        "id": "ritual",
        "title": "Ritual — Cacería de Omens Premium",
        "difficulty": "Media-Alta",
        "profit_tag": "💎 Jackpot Alto (Omens caros)",
        "best_for": "Builds con buen single-target y supervivencia en arenas pequeñas.",
        "core_atlas_nodes": [
            "Nodos de Tributo extra y descuento en Defer (Aplazar)",
            "Re-rolls más baratos y 1 reroll adicional por mapa",
            "Probabilidad aumentada de Omens en favores",
        ],
        "mechanic_nodes": [
            "Prioriza aplazar (Defer) Omens morados/raros aunque no alcancen el tributo hoy",
            "Evita mapas con 'Less Recovery' o '-Max Res' al hacer 4 altares",
        ],
        "essence_dowsing_tip": "Combina Ritual con Essence Dowsing para ingreso fijo mientras buscas el Omen grande.",
        "tablets_and_waystones": "Ritual Precursor Tablets (+Reroll cost reduction / +Omen chance) + Waystones T14–T15.",
        "key_drops": ["Omen of Whittling", "Omen of Sinistral Erasure", "Omen of Dextral Erasure", "Omen of Sinistral Exaltation"],
    },
    {
        "id": "delirium",
        "title": "Delirium — Emociones Destiladas & Simulacrum",
        "difficulty": "Alta",
        "profit_tag": "💰 Alto (Ingrediente clave de Amuletos)",
        "best_for": "Builds tanky con daño sostenido y buena movilidad.",
        "core_atlas_nodes": [
            "Nodos de incremento rápido de recompensas Delirium",
            "Drop extra de Emociones Destiladas (tiers altos)",
            "Mayor caída de Simulacrum Splinters",
        ],
        "mechanic_nodes": [
            "Destila siempre tus mapas T15 buenos con emociones baratas (Greed/Paranoia) para sumar Pack Size",
            "No pares de moverte fuera de la niebla antes de tiempo",
        ],
        "essence_dowsing_tip": "Aporta drops constantes en moneda + emociones para hacer Instill a tus amuletos.",
        "tablets_and_waystones": "Delirium Tablets + Waystones T15 con +Rarity / +Pack Size (sin -Max Res).",
        "key_drops": ["Liquid Suffering", "Liquid Isolation", "Liquid Fear", "Simulacrum"],
    },
    {
        "id": "waystone_sustain",
        "title": "Progresión & Sustain de Waystones (T1 → T15)",
        "difficulty": "Fácil",
        "profit_tag": "🧭 Imprescindible al llegar a Atlas",
        "best_for": "Recién llegados a Endgame o personajes subiendo de T1 a T15.",
        "core_atlas_nodes": [
            "1.º: Todos los nodos de 'Increased Waystone Drop Chance'",
            "2.º: Nodos de '+Tier of Waystones found' (subir de tier más rápido)",
            "3.º: Nodos de 'Explicit Modifier Effect' cuando ya estés cómodo en T12+",
        ],
        "mechanic_nodes": [
            "Usa Alchemy/Exalt en tus mapas de mayor Tier para multiplicar Waystone Drop %",
            "Reforja 3→1 en el Reforging Bench cuando te sobren tiers bajos",
        ],
        "essence_dowsing_tip": "Elige Essence of the Body o Flames/Ice/Electricity para terminar de capear resistencias.",
        "tablets_and_waystones": "Irradiated + Boss Tablets para ganar +1/+2 al nivel de monstruo del mapa.",
        "key_drops": ["Waystone (Tier 15)", "Orb of Alchemy", "Exalted Orb"],
    },
    {
        "id": "boss_rush",
        "title": "Boss Rush — Citadels & Pinnacle Keys",
        "difficulty": "Alta",
        "profit_tag": "🏆 Loot Exclusivo de Jefes",
        "best_for": "Builds de alto DPS a un objetivo (Ice/Lightning/Bleed/Poison/Slam).",
        "core_atlas_nodes": [
            "Nodos de Boss Difficulty y drops de fragmentos de Pinnacle",
            "Incremento de chance de encontrar Citadels en la niebla",
            "Cantidad de objetos del Jefe del mapa",
        ],
        "mechanic_nodes": [
            "Haz el camino más corto al jefe del mapa, sin perder tiempo en packs aislados",
            "Usa Waystones con alto +% Waystone Drop antes de matar jefes de Citadel (sueltan más Crisis Fragments)",
        ],
        "essence_dowsing_tip": "Complementa con Essences o Ritual en mapas de transición hacia una Citadel.",
        "tablets_and_waystones": "Irradiated Tablets + Waystones T15 con alto Drop% (usa nuestra Regex para evitar mods mortales).",
        "key_drops": ["Ancient Crisis Fragment", "Faded Crisis Fragment", "Weathered Crisis Fragment", "Divine Orb"],
    },
]


# ==============================================================================
# 4. BUSCADOR UNIVERSAL IN-GAME (Ctrl+K)
# ==============================================================================
@dataclass
class PaletteEntry:
    kind: str  # "tab" | "node" | "unique" | "gem" | "zone" | "command"
    badge: str
    title: str
    subtitle: str
    payload: str


POE2_CHAT_COMMANDS: list[tuple[str, str]] = [
    ("/hideout", "Viajar al instante a tu Hideout"),
    ("/kingsmarch", "Viajar al instante a Kingsmarch"),
    ("/remaining", "Ver cuántos monstruos quedan en el mapa"),
    ("/passives", "Listar puntos de pasivas ganados en campaña"),
    ("/deaths", "Ver total de muertes del personaje"),
    ("/kills", "Ver total de enemigos eliminados"),
    ("/oos", "Resincronizar posición con el servidor"),
    ("/itemlevel", "Mostrar iLvl del ítem sostenido en el cursor"),
]

APP_TAB_ENTRIES: list[tuple[str, str, str]] = [
    ("0", "🧭 Guía Paso a Paso (Tecla 1)", "Resumen, etapas, gemas, paperdoll recomendado y decisiones"),
    ("1", "🌳 Árbol Pasivo 1:1 (Tecla 2)", "Mapa interactivo con ruta dorada y modo Calco"),
    ("2", "💰 Tasador & Mercado (Tecla 3)", "Búsqueda por atributos, Watchlist y conversor Divine/Ex"),
    ("3", "⚒️ Crafteo & Reforjas (Tecla 4)", "Simulador con arte real, Waystones y recetas"),
    ("4", "👤 Personaje & Sesión (Tecla 5)", "Mi Equipo, Tracker, Filtro, Cola Trade, Regex y Chuleta"),
    ("5", "📚 Mis Builds (Tecla 6)", "Importar desde Mobalytics, PoB2 o código portable"),
    ("6", "⚙️ Ajustes (Tecla 7)", "Overlay completo, opacidad, atajos y diagnóstico"),
    ("sub:3", "💬 Cola de Trade (In-Game)", "Compradores activos con alijo y respuestas rápidas"),
    ("sub:4", "🔎 Generador Regex PoE 2", "Crea regex para Waystones, vendedores y tu build"),
    ("sub:5", "📖 Chuleta PoE 2", "Instill / Emociones Destiladas, Trials y Jefes Pinnacle"),
]


def search_universal_palette(
    query: str,
    build: Optional[BuildGuide] = None,
    tree_graph: Optional[Any] = None,
    limit: int = 28,
) -> list[PaletteEntry]:
    q = (query or "").strip().lower()
    results: list[PaletteEntry] = []

    # 1. Pestañas y herramientas internas
    for payload, title, sub in APP_TAB_ENTRIES:
        if not q or q in f"{title} {sub}".lower():
            results.append(PaletteEntry("tab", "🧭 Pestaña", title, sub, payload))

    # 2. Comandos de chat PoE 2
    for cmd, desc in POE2_CHAT_COMMANDS:
        if (not q and len(results) < 14) or (q and q in f"{cmd} {desc}".lower()):
            results.append(PaletteEntry("command", "💬 Chat", cmd, f"Clic copia al portapapeles · {desc}", cmd))

    if not q:
        return results[:limit]

    # 3. Gemas y soportes de la build activa
    if build is not None:
        seen_gems: set[str] = set()
        for st in build.stages:
            for sg in st.skills:
                for gname, role in [(sg.main_skill, "Activa")] + [(s, "Soporte") for s in sg.supports]:
                    gn = (gname or "").strip()
                    if gn and gn.lower() not in seen_gems and q in gn.lower():
                        seen_gems.add(gn.lower())
                        results.append(
                            PaletteEntry("gem", "💎 Gema", gn, f"{role} · Etapa: {st.name}", f"gem:{gn}")
                        )
                        if len(results) >= limit:
                            return results

    # 4. Zonas con bono permanente de campaña
    for tip in CAMPAIGN_ZONE_TIPS.values():
        if q in f"{tip.zone_name} {tip.act} {tip.reward_summary} {tip.how_to_get}".lower():
            results.append(
                PaletteEntry("zone", "🌟 Bono", f"{tip.zone_name} ({tip.act})", tip.reward_summary, tip.zone_name)
            )
            if len(results) >= limit:
                return results

    # 5. Base de 512 únicos de PoE 2
    try:
        udb = get_unique_db()
        for u in udb.all_uniques():
            if (
                q in u.name.lower()
                or q in u.base_type.lower()
                or q in u.drop_source.lower()
                or q in u.drop_location.lower()
            ):
                sub = f"{u.base_type} · {u.drop_source}"
                results.append(PaletteEntry("unique", "🧡 Único", u.name, sub, u.name))
                if len(results) >= limit:
                    return results
    except Exception:
        pass

    # 6. Nodos reales del Árbol Pasivo 1:1
    if tree_graph is not None:
        try:
            tree_graph.ensure_loaded()
            node_hits = 0
            for nd in tree_graph.nodes.values():
                if not nd.name or nd.classes_start:
                    continue
                if not (nd.is_notable or nd.is_keystone or nd.ascendancy_name):
                    continue
                hay = f"{nd.name} {nd.ascendancy_name} {' '.join(nd.stats[:3])}".lower()
                if q in hay:
                    tag = f" ({nd.ascendancy_name})" if nd.ascendancy_name else ""
                    st_short = (nd.stats[0] if nd.stats else "")[:75]
                    results.append(
                        PaletteEntry("node", "🌳 Nodo", f"{nd.name}{tag}", st_short, str(nd.node_id))
                    )
                    node_hits += 1
                    if node_hits >= 10 or len(results) >= limit:
                        break
        except Exception:
            pass

    return results[:limit]
