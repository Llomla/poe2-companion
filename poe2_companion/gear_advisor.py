"""
Asesor contextual de equipo, penalizaciones de resistencias por Acto y puntos clave de mejora
de arma/defensas según el nivel actual y el arquetipo de la build activa.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .item_evaluator import EQUIPMENT_SLOT_LABELS, infer_build_archetype
from .models import BuildGuide, CharacterState


@dataclass
class UpgradeRecommendation:
    slot_key: str
    slot_label: str
    urgency: int
    headline: str
    detail: str
    attribute_query: str
    budget_exalted: int
    target_base_hint: str = ""


def _sum_equipped_res(equipped: dict) -> dict[str, int]:
    totals = {"fire_res": 0, "cold_res": 0, "lightning_res": 0, "chaos_res": 0}
    for entry in (equipped or {}).values():
        if not isinstance(entry, dict):
            continue
        st = dict(entry.get("stats") or {})
        def _iv(k: str) -> int:
            try:
                return int(round(float(st.get(k, 0) or 0)))
            except (TypeError, ValueError):
                return 0
        all_ele = _iv("all_ele_res")
        totals["fire_res"] += _iv("fire_res") + all_ele
        totals["cold_res"] += _iv("cold_res") + all_ele
        totals["lightning_res"] += _iv("lightning_res") + all_ele
        totals["chaos_res"] += _iv("chaos_res")
    return totals


def _res_penalty_for_level(lvl: int) -> int:
    """Penalización acumulada aproximada de resistencias elementales en PoE 2 por progresión de campaña/mapas."""
    if lvl >= 65:
        return 60
    if lvl >= 55:
        return 50
    if lvl >= 45:
        return 40
    if lvl >= 32:
        return 30
    if lvl >= 20:
        return 10
    return 0


def compute_priority_upgrades(
    char: Optional[CharacterState],
    build: Optional[BuildGuide],
    budget_exalted: int = 15,
    limit: int = 3,
) -> list[UpgradeRecommendation]:
    """Detecta los mayores cuellos de botella reales del equipo y genera consultas listas para Trade."""
    if char is None:
        return []
    equipped = dict(char.equipped_items or {})
    lvl = max(1, int(char.level or 1))
    arch = infer_build_archetype(build) if build else "generic_balanced"
    recs: list[UpgradeRecommendation] = []
    res_cap = 75 if lvl >= 45 else 50
    res_penalty = _res_penalty_for_level(lvl)
    raw_res_totals = _sum_equipped_res(equipped)
    extra_res = getattr(char, "extra_resistances", None) or {}
    res_totals = {
        rk: (
            raw_res_totals[rk]
            - (res_penalty if rk in ("fire_res", "cold_res", "lightning_res") else 0)
            + int(extra_res.get(rk, 0) or 0)
        )
        for rk in raw_res_totals
    }

    # 1) Arma desactualizada / vacía / puntaje bajo
    w = equipped.get("weapon") if isinstance(equipped.get("weapon"), dict) else None
    w_base = str((w or {}).get("base_type") or "").strip()
    w_base_low = w_base.lower()
    w_score = float((w or {}).get("score", 0.0) or 0.0)
    if arch == "assassin_crit_cold_dagger":
        if lvl >= 74 and (not w or any(old in w_base_low for old in ("obsidian", "bloodletting", "glass shank", "flint", "iron"))):
            recs.append(UpgradeRecommendation(
                slot_key="weapon",
                slot_label=EQUIPMENT_SLOT_LABELS["weapon"],
                urgency=95,
                headline="Mejora tu base de daga a Endgame (Nv.74+)",
                detail=f"Llevas '{w_base or 'sin fijar'}'. A Nv.{lvl} busca Midnight Dirk, Ritual Dagger o Crescent Dagger.",
                attribute_query="attack_speed>=15 crit_bonus>=20",
                budget_exalted=budget_exalted,
                target_base_hint="Midnight Dirk",
            ))
        elif 67 <= lvl < 74 and (not w or any(old in w_base_low for old in ("obsidian", "bloodletting", "glass shank"))):
            recs.append(UpgradeRecommendation(
                slot_key="weapon",
                slot_label=EQUIPMENT_SLOT_LABELS["weapon"],
                urgency=88,
                headline="Actualiza base de daga mientras subes a Nv.74",
                detail=f"Llevas '{w_base or 'sin fijar'}'. Hexed Blade (Nv.67) u Honed Dagger (Nv.72) suben mucho el DPS físico.",
                attribute_query="attack_speed>=12",
                budget_exalted=budget_exalted,
                target_base_hint="Hexed Blade",
            ))
        elif not w or w_score < 50:
            recs.append(UpgradeRecommendation(
                slot_key="weapon",
                slot_label=EQUIPMENT_SLOT_LABELS["weapon"],
                urgency=82,
                headline="Tu Arma Principal puede subir bastante DPS",
                detail=f"Score actual: {w_score:.0f}/100. Busca más DPS físico, Attack Speed y Crítico.",
                attribute_query="attack_speed>=15 crit_bonus>=15",
                budget_exalted=budget_exalted,
                target_base_hint="Midnight Dirk" if lvl >= 74 else "Honed Dagger",
            ))
    elif not w or w_score < 45:
        wep_q_map = {
            "bear_melee_armour": "melee_gems>=1 attack_speed>=10",
            "ranged_attack": "proj_gems>=2 attack_speed>=10",
            "monk_quarterstaff": "melee_gems>=2 attack_speed>=12",
            "minion_caster": "minion_gems>=2 spirit>=30",
            "spell_caster": "spell_gems>=2 cast_speed>=10",
        }
        recs.append(UpgradeRecommendation(
            slot_key="weapon",
            slot_label=EQUIPMENT_SLOT_LABELS["weapon"],
            urgency=85,
            headline="Mejora prioritaria en Arma Principal",
            detail=f"Score actual: {w_score:.0f}/100 ({w_base or 'sin fijar'}).",
            attribute_query=wep_q_map.get(arch, "attack_speed>=10"),
            budget_exalted=budget_exalted,
        ))

    # 2) Botas sin Movement Speed en nivel >= 45
    boots = equipped.get("boots") if isinstance(equipped.get("boots"), dict) else None
    b_stats = dict((boots or {}).get("stats") or {})
    b_ms = int(round(float(b_stats.get("move_speed", 0) or 0)))
    if lvl >= 45 and b_ms < 20:
        recs.append(UpgradeRecommendation(
            slot_key="boots",
            slot_label=EQUIPMENT_SLOT_LABELS["boots"],
            urgency=86 if b_ms == 0 else 72,
            headline=f"Botas lentas ({b_ms}% Movement Speed)",
            detail="En mapas, pasar a botas +25%–30% Move Speed + Resistencias acelera muchísimo tu farmeo.",
            attribute_query="move_speed>=25 ele_res>=30",
            budget_exalted=budget_exalted,
        ))

    # 3) Déficit de Resistencias Elementales (elegimos la ranura más débil entre anillos/cinturón/casco/guantes)
    deficits = [(rk, res_cap - res_totals[rk]) for rk in ("fire_res", "cold_res", "lightning_res") if res_totals[rk] < res_cap]
    deficits.sort(key=lambda x: -x[1])
    if deficits:
        worst_k, worst_def = deficits[0]
        res_labels = {"fire_res": "Res. Fuego", "cold_res": "Res. Frío", "lightning_res": "Res. Rayo"}
        res_candidates = []
        for sk in ("amulet", "belt", "ring1", "ring2", "helmet", "gloves", "chest"):
            ent = equipped.get(sk)
            sc = float(ent.get("score", 0.0) or 0.0) if isinstance(ent, dict) else -1.0
            res_candidates.append((sc, sk))
        res_candidates.sort(key=lambda x: x[0])
        target_sk = res_candidates[0][1]
        slot_family = "ring" if target_sk in ("ring1", "ring2") else target_sk
        need_ele = min(85, max(25, sum(df for _rk, df in deficits[:2])))
        q_parts = [f"ele_res>={need_ele}"]
        q_parts.append("life>=50" if lvl >= 55 else "life>=30")
        miss_txt = ", ".join(f"{res_labels[rk]} (falta {df}%)" for rk, df in deficits[:2])
        recs.append(UpgradeRecommendation(
            slot_key=slot_family,
            slot_label=EQUIPMENT_SLOT_LABELS.get(target_sk, target_sk.upper()),
            urgency=min(92, 55 + worst_def // 2),
            headline=f"Falta capear resistencias ({res_totals[worst_k]}%/{res_cap}%)",
            detail=f"Del equipo fijado: {miss_txt}. Busca el parche en {EQUIPMENT_SLOT_LABELS.get(target_sk, target_sk)}.",
            attribute_query=" ".join(q_parts),
            budget_exalted=budget_exalted,
        ))

    # 4) Ranuras legacy sin stats o puntaje muy bajo (evitar duplicar ranuras ya recomendadas)
    used_slots = {r.slot_key for r in recs}
    empty_or_zero = [
        sk for sk in ("amulet", "belt", "helmet", "chest", "gloves", "ring1", "ring2")
        if (
            (("ring" if sk in ("ring1", "ring2") else sk) not in used_slots)
            and (
                not isinstance(equipped.get(sk), dict)
                or (
                    float(equipped[sk].get("score", 0.0) or 0.0) <= 0.0
                    and not (equipped[sk].get("stats") or {})
                )
            )
        )
    ]
    if empty_or_zero:
        sk0 = empty_or_zero[0]
        fam0 = "ring" if sk0 in ("ring1", "ring2") else sk0
        q0 = "life>=50 ele_res>=35"
        if sk0 == "amulet":
            q0 = "spirit>=20 life>=40" if arch != "bear_melee_armour" else "melee_gems>=1 life>=45"
        recs.append(UpgradeRecommendation(
            slot_key=fam0,
            slot_label=EQUIPMENT_SLOT_LABELS.get(sk0, sk0.upper()),
            urgency=60,
            headline=f"Ranura sin datos o muy débil: {EQUIPMENT_SLOT_LABELS.get(sk0, sk0.upper())}",
            detail="Fija tu pieza actual con Ctrl+C en Mi Equipo o busca una mejora directa en Trade.",
            attribute_query=q0,
            budget_exalted=budget_exalted,
        ))

    recs.sort(key=lambda r: -r.urgency)
    return recs[:max(1, limit)]


def get_gear_check_advice(char: CharacterState, build: Optional[BuildGuide]) -> str:
    lvl = char.level
    act_low = (char.current_act or "").lower()
    zone_low = (char.current_zone or "").lower()
    arch = infer_build_archetype(build) if build else "generic_balanced"

    tips: list[str] = []

    # 1. Avisos de penalización de Resistencias según Acto / Zona
    if "act 1" in act_low:
        tips.append("❄️ Acto 1: Sube Cold Resistance (anillos de zafiro) antes del jefe final Count Geonor.")
    elif "act 2" in act_low:
        tips.append("⚡ Acto 2 (-10% Resis): Prioriza Lightning y Fire Resistance (clave contra Jamanra).")
    elif "act 3" in act_low:
        if "venom" in zone_low or "jungle" in zone_low or "filth" in zone_low:
            tips.append("☠️ Acto 3 (-20% Resis acumulada): Cuidado con daño de Veneno/Caos (Viper Napuatzi) y Fuego.")
        else:
            tips.append("🔥 Acto 3 (-20% Resis acumulada): Revisa que tus Resistencias Elementales no hayan bajado del 50-60%.")
    elif "act 4" in act_low or "interlude" in act_low or lvl >= 46:
        tips.append("🛡️ Acto 4+ / Endgame: Penalización alta de resistencias; apunta a capear Fuego/Frío/Rayo al 75%.")

    # 2. Recordatorio de cambio de base de Arma / Equipo según tu nivel y build
    if arch == "bear_melee_armour":
        if lvl < 18:
            tips.append("🐻 Arma Oso (Nv.1-17): Revisa el vendedor del pueblo cada 4 niveles por mazas/talismans con Physical Damage plano.")
        elif 18 <= lvl <= 42:
            tips.append(
                f"🐻 Gear Check Oso (Nv.{lvl}): Busca un arma nueva con alto Physical Damage + '+1/+2 Level of Melee Skills' "
                "y actualiza pecho/casco a bases de mayor Armour."
            )
        else:
            tips.append(
                f"🐻 Endgame Oso (Nv.{lvl}): Prioriza 25-30% Move Speed en botas, 1000+ Armour en pecho y busca Defiance of Destiny."
            )

    elif arch == "assassin_crit_cold_dagger":
        if lvl < 24:
            tips.append("🗡️ Gear Check Shadow (Nv.1-23): Usa equipo híbrido Armour/Energy Shield (evasión pura es frágil temprano).")
        elif 24 <= lvl <= 48:
            tips.append(
                f"🗡️ Gear Check Shadow (Nv.{lvl}): Ya caen mejores bases de Dagas; busca Crescent Daggers (conversión a Cold) "
                "con Critical Hit Chance (9%+) y Attack Speed para activar explosiones de Herald of Ice."
            )
        else:
            tips.append(
                f"🗡️ Endgame Shadow (Nv.{lvl}): Busca doble Crescent Dagger de alto DPS/Crit, Cooldown Recovery y 75% resis."
            )
    else:
        if 25 <= lvl <= 50:
            tips.append(f"⚔️ Gear Check (Nv.{lvl}): Si tu arma tiene más de 8 niveles de antigüedad, busca una base de tier superior.")

    return "  •  ".join(tips)
