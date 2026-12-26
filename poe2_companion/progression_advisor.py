"""Recordatorios cortos de progreso: nivel, gemas siguientes y hitos de campaña.

No sustituye a la guía web y no inventa datos: solo traduce la build activa y
los hitos ya curados en frases accionables para el overlay.
"""
from __future__ import annotations

from typing import Optional

from .campaign_data import CAMPAIGN_MILESTONES
from .models import BuildGuide, CharacterState


def _level_from_text(text: str) -> Optional[int]:
    import re

    m = re.search(r"\b(\d{1,3})\b", text or "")
    return int(m.group(1)) if m else None


def get_next_level_alerts(char: CharacterState, build: Optional[BuildGuide], limit: int = 3) -> list[str]:
    """Devuelve hasta `limit` recordatorios: primero gemas de la etapa, luego hitos."""
    alerts: list[str] = []
    lvl = max(1, int(getattr(char, "level", 1) or 1))
    done = {str(x).lower() for x in getattr(char, "campaign_completed_keys", [])}

    # 1) Gemas de la etapa recomendada (respeta active_stage_override) — lo accionable en juego.
    if build is not None:
        current = build.get_recommended_stage(
            lvl, getattr(char, "current_zone", ""), getattr(char, "current_act", "")
        )
        if current is not None:
            for group in list(getattr(current, "skills", []) or [])[:2]:
                main = str(getattr(group, "main_skill", "")).strip()
                if not main:
                    continue
                support = next((str(s).strip() for s in getattr(group, "supports", []) if str(s).strip()), "")
                if support:
                    alerts.append(f"💎 Etapa '{current.name}': usa {main} + {support}")
                else:
                    alerts.append(f"💎 Etapa '{current.name}': equipa {main}")
                if len(alerts) >= limit:
                    return alerts[:limit]

    # 2) Hitos de campaña que tocan por nivel (complementarios).
    for ms in CAMPAIGN_MILESTONES:
        if ms["key"].lower() in done:
            continue
        min_lvl = _level_from_text(ms["level"])
        if min_lvl is not None and lvl >= min_lvl:
            alerts.append(f"🎯 [{ms['act']}] {ms['label']}")
        if len(alerts) >= limit:
            break

    return alerts[:limit]


_ARCHETYPE_LEVEL_MILESTONES: dict[str, dict[int, tuple[str, str]]] = {
    "assassin_crit_cold_dagger": {
        22: ("⚡ Nv.22: Whirling Blades", "Ya puedes equipar Whirling Blades para empezar el bucle rápido de movilidad e impales."),
        33: ("🗡️ Nv.33: Base Obsidian Dagger", "Se habilita Obsidian Dagger (Bleeding al emboscar). Revisa vendedores de Acto 3."),
        39: ("🗡️ Nv.39: Base Bloodletting Dagger", "Buena mejora de base media antes de mapas (Corrupted Blood al emboscar)."),
        58: ("🗡️ Nv.58: Base Charged Dirk", "Nueva base de daga de nivel alto; revisa drops para subir tu DPS físico."),
        67: ("🗡️ Nv.67: Base Hexed Blade", "Salto fuerte de daño físico base mientras llegas a Nv.74."),
        72: ("🗡️ Nv.72: Base Honed Dagger", "Base de daga muy rápida (1.90 APS) ideal de transición endgame."),
        74: ("🔥 Nv.74: ¡Midnight Dirk desbloqueada!", "Ya puedes equipar Midnight Dirk (versión Endgame de Obsidian Dagger, mismo implícito de Sangrado)."),
        78: ("🗡️ Nv.78: Base Ritual Dagger", "Top base de daga para Corrupted Blood en mapas altos."),
        79: ("🗡️ Nv.79: Base Crescent Dagger", "Base de daga de máximo nivel en PoE 2 1.0."),
    },
    "bear_melee_armour": {
        18: ("🐻 Nv.18: Upgrade de Maza/Armour", "Busca una maza de mayor daño físico plano y revisa vendedores por piezas de Armour."),
        34: ("🐻 Nv.34: Gear Check de Mitigación", "Prioriza +1/+2 Nivel de Gemas Melee y resistencias elementales ≥ 50%."),
        52: ("🐻 Nv.52: Transición a Acto 4/Mapas", "Actualiza pechera/casco de Armour y busca botas con ≥ 20% Movement Speed."),
        65: ("🗺️ Nv.65: ¡Entrada a Mapas!", "Apunta a 75% Resistencias Elementales y arma endgame de alto DPS físico."),
    },
}


def get_level_up_milestone_toast(
    char: CharacterState,
    build: Optional[BuildGuide],
    prev_stage_id: str = "",
) -> Optional[tuple[str, str]]:
    """Devuelve (título, mensaje) para un toast inteligente al subir de nivel (cambio de fase o hito real)."""
    lvl = max(1, int(getattr(char, "level", 1) or 1))
    if build is not None:
        st_now = build.get_recommended_stage(lvl, char.current_zone, char.current_act)
        if st_now and st_now.id != prev_stage_id:
            parts = [f"Nivel {lvl} alcanzado."]
            if st_now.skills:
                sk0 = st_now.skills[0]
                sup = f" + {sk0.supports[0]}" if sk0.supports else ""
                parts.append(f"Gema clave: {sk0.main_skill}{sup}.")
            parts.append("Pulsa F7 para ver árbol y gemas actualizados.")
            return (f"🎉 Nueva Fase: {st_now.name[:42]}", " ".join(parts))

    from .item_evaluator import infer_build_archetype

    arch = infer_build_archetype(build) if build is not None else "generic_balanced"
    ms = _ARCHETYPE_LEVEL_MILESTONES.get(arch, {}).get(lvl)
    if ms:
        return ms
    if lvl == 45:
        return ("🛡️ Nv.45: Revisa Resistencias", "Entras en tramo de penalización alta; busca acercar Fuego/Frío/Rayo al 75%.")
    if lvl == 65:
        return ("🗺️ Nv.65: ¡Listo para Mapas!", "Revisa tus resistencias (75%), botas (+25% MS) y genera tu filtro Endgame.")
    return None


def compute_app_health_items(
    char: Optional[CharacterState],
    build: Optional[BuildGuide],
    settings: dict,
    filter_dir=None,
) -> list[dict[str, str]]:
    """Devuelve hasta 3 avisos accionables de salud de la app para la franja superior del Dashboard."""
    from pathlib import Path

    items: list[dict[str, str]] = []
    if not str(settings.get("client_txt_path") or "").strip():
        items.append({"id": "client_txt", "text": "⚠️ Client.txt sin detectar", "action": "wizard", "cta": "Configurar"})
    if build is None:
        items.append({"id": "build", "text": "📚 Sin build activa", "action": "builds", "cta": "Importar"})
    if char is not None:
        eq = dict(char.equipped_items or {})
        unscanned = [
            sk for sk, ent in eq.items()
            if isinstance(ent, dict)
            and float(ent.get("score", 0.0) or 0.0) <= 0.0
            and not (ent.get("stats") or {})
        ]
        if unscanned:
            items.append({
                "id": "unscanned_gear",
                "text": f"⚠️ {len(unscanned)} pieza(s) sin stats",
                "action": "gear",
                "cta": "Mi Equipo",
            })
        elif len(eq) < 6 and build is not None:
            items.append({
                "id": "few_gear",
                "text": f"🛡️ {len(eq)}/10 piezas fijadas",
                "action": "gear",
                "cta": "Escanear",
            })
        if eq and char.level >= 45:
            totals = {"fire_res": 0, "cold_res": 0, "lightning_res": 0}
            for ent in eq.values():
                if not isinstance(ent, dict):
                    continue
                st = dict(ent.get("stats") or {})
                all_e = int(round(float(st.get("all_ele_res", 0) or 0)))
                for rk in totals:
                    totals[rk] += int(round(float(st.get(rk, 0) or 0))) + all_e
            low_res = min(totals.items(), key=lambda x: x[1])
            if low_res[1] < 55:
                lbl = {"fire_res": "Fuego", "cold_res": "Frío", "lightning_res": "Rayo"}[low_res[0]]
                items.append({
                    "id": "low_res",
                    "text": f"🛡️ Res. {lbl} baja ({low_res[1]}%)",
                    "action": "gear",
                    "cta": "Mejorar",
                })
    if filter_dir is not None:
        try:
            fd = Path(filter_dir)
            has_flt = fd.is_dir() and any(fd.glob("PoE2Companion_*.filter"))
            if not has_flt:
                items.append({"id": "filter", "text": "🎯 Filtro sin instalar", "action": "filter", "cta": "Instalar"})
        except OSError:
            pass
    return items[:3]
