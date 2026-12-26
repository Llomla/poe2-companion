"""
Motor comparativo de avance por fase de una build de Path of Exile 2 (sin dependencias de UI).
Compara tu personaje actual (pasivas, gemas marcadas, equipo fijado, resistencias y objetos únicos
naranjas) contra la etapa recomendada de la build y calcula acciones concretas.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from .item_evaluator import EQUIPMENT_SLOT_LABELS
from .models import BuildGuide, BuildStage, CharacterState
from .uniques_db import format_drop_short, format_drop_tooltip, get_unique_db


def normalize_gem_key(raw: str) -> str:
    """Normaliza el nombre de una gema/soporte para checklists estables."""
    txt = re.sub(r"\([^)]*\)", "", str(raw or ""))
    txt = re.sub(r"\[[^\]]*\]", "", txt)
    txt = txt.split("/", 1)[0].split("—", 1)[0].strip().lower()
    return re.sub(r"\s+", " ", txt)


def _clean_display_name(raw: str) -> str:
    txt = re.sub(r"\([^)]*\)", "", str(raw or "")).strip()
    return txt or str(raw or "").strip()


def _infer_res_target(stage: Optional[BuildStage], char: Optional[CharacterState]) -> int:
    lvl = int(char.level if char else 1)
    if stage is not None:
        name_low = (stage.name or "").lower()
        if any(k in name_low for k in ("map", "endgame", "t15", "atlas", "interlud")) or stage.min_level >= 55:
            return 75
        if any(k in name_low for k in ("act 1", "acto 1", "act 2", "acto 2")) or stage.max_level <= 30:
            return 35
        if any(k in name_low for k in ("act 3", "acto 3", "act 4", "acto 4")) or stage.max_level <= 55:
            return 55
    if lvl >= 55:
        return 75
    if lvl >= 31:
        return 55
    return 35


@dataclass
class UniqueStatus:
    name: str
    owned: bool
    equipped: bool
    stage_name: str = ""
    base_type: str = ""
    drop_source: str = ""
    drop_location: str = ""
    boss_exclusive: bool = False
    chanceable: bool = False
    drop_short: str = ""
    drop_tooltip: str = ""


@dataclass
class GemCheckItem:
    key: str
    name: str
    is_support: bool
    parent_skill: str
    owned: bool


@dataclass
class PhaseProgressReport:
    stage_name: str = ""
    stage_level_range: str = ""
    overall_pct: int = 0
    passives_done: int = 0
    passives_total: int = 0
    passives_pct: int = 0
    gems_done: int = 0
    gems_total: int = 0
    gems_pct: int = 0
    gem_items: list[GemCheckItem] = field(default_factory=list)
    equipped_count: int = 0
    gear_pct: int = 0
    weakest_slot_label: str = ""
    weakest_slot_score: float = 0.0
    res_totals: dict[str, int] = field(default_factory=dict)
    res_target: int = 75
    res_pct: int = 0
    uniques_done: int = 0
    uniques_total: int = 0
    uniques: list[UniqueStatus] = field(default_factory=list)
    uniques_from_other_stages: bool = False
    next_actions: list[str] = field(default_factory=list)


def _ival(stats: dict, key: str, alt: str = "") -> int:
    raw = stats.get(key, stats.get(alt, 0) if alt else 0)
    try:
        return int(round(float(raw or 0)))
    except (TypeError, ValueError):
        return 0


def compute_phase_progress(
    char: Optional[CharacterState],
    build: Optional[BuildGuide],
    stage: Optional[BuildStage],
    tree_graph: Optional[Any] = None,
) -> PhaseProgressReport:
    if stage is None:
        return PhaseProgressReport(stage_name="Sin etapa")

    lvl_rng = f"Nv.{stage.min_level}–{stage.max_level}"
    equipped = dict(char.equipped_items or {}) if char else {}
    owned_gems_set = {normalize_gem_key(g) for g in (char.owned_gems if char else []) if g}
    owned_uniques_set = {re.sub(r"\([^)]*\)", "", str(u)).replace("\u2019", "'").strip().lower() for u in (char.owned_uniques if char else []) if u}

    # 1. Pasivas de la etapa (acepta líneas 'Nodos Árbol IDs: 101, 102...' o nombres de notables)
    cls_name = build.class_name if build else ""
    asc_name = (build.ascendancy if (build and build.ascendancy) else (char.class_or_ascendancy if char else ""))
    stage_node_ids: set[int] = set()
    for line in (stage.passives or []):
        low_ln = line.lower()
        if "nodos árbol ids" in low_ln or "node_ids" in low_ln or low_ln.strip().startswith("ids:"):
            id_part = line.split(":", 1)[1] if ":" in line else line
            for num in re.findall(r"\b(\d{1,6})\b", id_part):
                nid_i = int(num)
                if tree_graph is not None and hasattr(tree_graph, "nodes"):
                    nd = tree_graph.nodes.get(nid_i)
                    if nd is not None and not nd.classes_start:
                        stage_node_ids.add(nid_i)
                else:
                    stage_node_ids.add(nid_i)
    char_node_ids: set[int] = set()
    if char:
        for x in (char.manual_allocated_passive_ids or []):
            try:
                char_node_ids.add(int(x))
            except (TypeError, ValueError):
                pass
        if tree_graph is not None and hasattr(tree_graph, "resolve_allocated_from_client_log"):
            try:
                char_node_ids |= set(
                    tree_graph.resolve_allocated_from_client_log(
                        char.allocated_passives or [],
                        class_name=cls_name,
                        ascendancy=asc_name,
                    )
                )
            except Exception:
                pass
        for entry in (char.allocated_passives or []):
            nid = entry.get("node_id") or entry.get("id")
            if nid is not None and str(nid).isdigit():
                char_node_ids.add(int(nid))
        manual_off = {int(x) for x in (char.manual_unallocated_passive_ids or []) if str(x).isdigit()}
        char_node_ids -= manual_off

    if not stage_node_ids and tree_graph is not None and hasattr(tree_graph, "extract_target_nodes_from_stage"):
        try:
            m_t, a_t = tree_graph.extract_target_nodes_from_stage(
                list(stage.passives or []),
                anchor_ids=char_node_ids,
                ascendancy=asc_name,
            )
            stage_node_ids = set(m_t) | set(a_t)
        except Exception:
            stage_node_ids = set()

    if stage_node_ids:
        passives_total = len(stage_node_ids)
        passives_done = len(stage_node_ids & char_node_ids)
        passives_pct = int(round((passives_done / passives_total) * 100))
    else:
        stage_pnames = [
            p.strip().lower()
            for p in (stage.passives or [])
            if p.strip()
            and not p.lower().startswith("bono")
            and not p.lower().startswith("defensa temprana")
            and "resumen árbol" not in p.lower()
            and "nodos árbol ids" not in p.lower()
        ]
        char_pnames = {str(e.get("name") or "").strip().lower() for e in (char.allocated_passives if char else []) if e.get("name")}
        if tree_graph is not None and hasattr(tree_graph, "nodes"):
            for nid_c in char_node_ids:
                nd_c = tree_graph.nodes.get(nid_c)
                if nd_c and nd_c.name:
                    char_pnames.add(nd_c.name.strip().lower())
        passives_total = len(stage_pnames)
        passives_done = sum(1 for pn in stage_pnames if pn in char_pnames)
        passives_pct = int(round((passives_done / passives_total) * 100)) if passives_total > 0 else 0

    # 2. Gemas y soportes de la etapa
    gem_items: list[GemCheckItem] = []
    seen_keys: set[str] = set()
    for sg in (stage.skills or []):
        main_disp = _clean_display_name(sg.main_skill)
        main_key = normalize_gem_key(sg.main_skill)
        if main_key and main_key not in seen_keys:
            seen_keys.add(main_key)
            gem_items.append(
                GemCheckItem(
                    key=main_key,
                    name=main_disp,
                    is_support=False,
                    parent_skill="",
                    owned=(main_key in owned_gems_set),
                )
            )
        for sp in (sg.supports or []):
            sp_disp = _clean_display_name(sp)
            sp_key = normalize_gem_key(sp)
            if sp_key and sp_key not in seen_keys:
                seen_keys.add(sp_key)
                gem_items.append(
                    GemCheckItem(
                        key=sp_key,
                        name=sp_disp,
                        is_support=True,
                        parent_skill=main_disp,
                        owned=(sp_key in owned_gems_set),
                    )
                )
    gems_total = len(gem_items)
    gems_done = sum(1 for g in gem_items if g.owned)
    gems_pct = int(round((gems_done / gems_total) * 100)) if gems_total > 0 else 0

    # 3. Equipo fijado y resistencias (con penalización de campaña PoE 2 igual que el Paperdoll)
    from .item_evaluator import estimate_campaign_res_penalty

    pen = estimate_campaign_res_penalty(int(char.level if char else 1))
    res_totals = {"fire_res": pen, "cold_res": pen, "lightning_res": pen, "chaos_res": 0}
    equipped_names_low: set[str] = set()
    scored_slots: list[tuple[str, float]] = []
    for sk, entry in equipped.items():
        if not isinstance(entry, dict):
            continue
        sc = float(entry.get("score", 0.0) or 0.0)
        scored_slots.append((EQUIPMENT_SLOT_LABELS.get(sk, sk.upper()), sc))
        nm = str(entry.get("name") or "").strip().lower()
        if nm:
            equipped_names_low.add(nm)
        stats = dict(entry.get("stats") or {})
        all_r = _ival(stats, "all_ele_res")
        res_totals["fire_res"] += _ival(stats, "fire_res") + all_r
        res_totals["cold_res"] += _ival(stats, "cold_res") + all_r
        res_totals["lightning_res"] += _ival(stats, "lightning_res") + all_r
        res_totals["chaos_res"] += _ival(stats, "chaos_res")

    equipped_count = len(scored_slots)
    gear_pct = int(round(min(1.0, equipped_count / 10.0) * 100))
    weak_lbl, weak_sc = min(scored_slots, key=lambda x: x[1]) if scored_slots else ("", 0.0)

    res_target = _infer_res_target(stage, char)
    ele_ratios = [
        max(0.0, min(1.0, res_totals[k] / max(1, res_target)))
        for k in ("fire_res", "cold_res", "lightning_res")
    ]
    res_pct = int(round((sum(ele_ratios) / 3.0) * 100))

    # 4. Objetos Únicos (Naranjas) de la fase (o del resto de la build si esta fase no lista ninguno)
    uniques: list[UniqueStatus] = []
    uniques_from_other = False
    raw_uniques: list[tuple[str, str]] = []
    seen_u: set[str] = set()
    for u in (stage.unique_items or []):
        ul = u.strip().lower()
        if ul and ul not in seen_u:
            seen_u.add(ul)
            raw_uniques.append((u.strip(), stage.name))
    if not raw_uniques and build is not None:
        uniques_from_other = True
        for st2 in (build.stages or []):
            for u in (st2.unique_items or []):
                ul = u.strip().lower()
                if ul and ul not in seen_u:
                    seen_u.add(ul)
                    raw_uniques.append((u.strip(), st2.name))

    udb = get_unique_db()
    for uname, sname in raw_uniques:
        ul = re.sub(r"\([^)]*\)", "", uname).replace("\u2019", "'").strip().lower()
        is_eq = any(
            (enm == ul) or (len(enm) >= 5 and re.search(rf"(?<![a-z0-9]){re.escape(enm)}(?![a-z0-9])", ul))
            for enm in (re.sub(r"\([^)]*\)", "", e).replace("\u2019", "'").strip().lower() for e in equipped_names_low)
            if enm
        )
        is_owned = is_eq or (ul in owned_uniques_set) or (uname.lower() in owned_uniques_set)
        info = udb.lookup(uname)
        uniques.append(
            UniqueStatus(
                name=uname,
                owned=is_owned,
                equipped=is_eq,
                stage_name=sname,
                base_type=(info.base_type if info else ""),
                drop_source=(info.drop_source if info else ""),
                drop_location=(info.drop_location if info else ""),
                boss_exclusive=(info.boss_exclusive if info else False),
                chanceable=(info.chanceable if info else False),
                drop_short=format_drop_short(info),
                drop_tooltip=format_drop_tooltip(info),
            )
        )

    uniques_total = len(uniques)
    uniques_done = sum(1 for u in uniques if u.owned)

    # 5. Avance global ponderado (solo componentes con objetivo real)
    weighted_parts: list[tuple[float, float]] = [(float(gear_pct), 0.25), (float(res_pct), 0.25)]
    if passives_total > 0:
        weighted_parts.append((float(passives_pct), 0.25))
    if gems_total > 0:
        weighted_parts.append((float(gems_pct), 0.15))
    if uniques_total > 0:
        u_pct = (uniques_done / uniques_total) * 100.0
        weighted_parts.append((u_pct, 0.10))
    total_w = sum(w for _v, w in weighted_parts) or 1.0
    overall_pct = int(round(sum(v * w for v, w in weighted_parts) / total_w))

    # 6. Top acciones recomendadas para esta fase
    next_actions: list[str] = []
    if equipped_count < 10:
        next_actions.append(f"Escanea tu equipo actual ({equipped_count}/10 ranuras fijadas).")
    low_ele = min(
        (("Fuego", res_totals["fire_res"]), ("Frío", res_totals["cold_res"]), ("Rayo", res_totals["lightning_res"])),
        key=lambda x: x[1],
    )
    if low_ele[1] < res_target:
        next_actions.append(f"Sube Res. {low_ele[0]}: llevas {low_ele[1]}% (meta fase: {res_target}%).")
    missing_uniques = [u.name for u in uniques if not u.owned]
    if missing_uniques:
        next_actions.append(f"Busca único naranja: {missing_uniques[0]}" + (f" (+{len(missing_uniques)-1} más)" if len(missing_uniques) > 1 else ""))
    missing_gems = [g.name for g in gem_items if not g.owned]
    if missing_gems:
        next_actions.append(f"Consigue gema pendiente: {missing_gems[0]} ({len(missing_gems)} faltan).")
    if passives_total > 0 and passives_done < passives_total:
        next_actions.append(f"Asigna {passives_total - passives_done} pasiva(s) más de esta fase.")
    if weak_lbl and weak_sc < 55:
        next_actions.append(f"Mejora tu pieza más débil: {weak_lbl} ({weak_sc:.0f}/100).")

    return PhaseProgressReport(
        stage_name=stage.name,
        stage_level_range=lvl_rng,
        overall_pct=overall_pct,
        passives_done=passives_done,
        passives_total=passives_total,
        passives_pct=passives_pct,
        gems_done=gems_done,
        gems_total=gems_total,
        gems_pct=gems_pct,
        gem_items=gem_items,
        equipped_count=equipped_count,
        gear_pct=gear_pct,
        weakest_slot_label=weak_lbl,
        weakest_slot_score=weak_sc,
        res_totals=res_totals,
        res_target=res_target,
        res_pct=res_pct,
        uniques_done=uniques_done,
        uniques_total=uniques_total,
        uniques=uniques,
        uniques_from_other_stages=uniques_from_other,
        next_actions=next_actions[:4],
    )
