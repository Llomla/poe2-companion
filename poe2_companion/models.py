from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional


def new_id() -> str:
    return uuid.uuid4().hex[:10]


@dataclass
class SkillGroup:
    main_skill: str
    supports: list[str] = field(default_factory=list)
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "main_skill": self.main_skill,
            "supports": list(self.supports),
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SkillGroup:
        return cls(
            main_skill=str(data.get("main_skill", "")).strip(),
            supports=[str(s).strip() for s in data.get("supports", []) if str(s).strip()],
            notes=str(data.get("notes", "")).strip(),
        )


@dataclass
class BuildStage:
    id: str = field(default_factory=new_id)
    name: str = "Etapa General"
    min_level: int = 1
    max_level: int = 100
    act_or_zones: list[str] = field(default_factory=list)
    passives: list[str] = field(default_factory=list)
    skills: list[SkillGroup] = field(default_factory=list)
    gear_notes: list[str] = field(default_factory=list)
    unique_items: list[str] = field(default_factory=list)
    gameplay_notes: str = ""
    recommended_gear: dict[str, dict[str, Any]] = field(default_factory=dict)
    weapon_set1_nodes: list[int] = field(default_factory=list)
    weapon_set2_nodes: list[int] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        def _clean_ids(raw_list: list[int]) -> list[int]:
            seen: set[int] = set()
            out: list[int] = []
            for x in raw_list or []:
                try:
                    n = int(x)
                except (TypeError, ValueError):
                    continue
                if n > 0 and n not in seen:
                    seen.add(n)
                    out.append(n)
                    if len(out) >= 200:
                        break
            return out

        return {
            "id": self.id,
            "name": self.name,
            "min_level": int(self.min_level),
            "max_level": int(self.max_level),
            "act_or_zones": list(self.act_or_zones),
            "passives": list(self.passives),
            "skills": [s.to_dict() for s in self.skills],
            "gear_notes": list(self.gear_notes),
            "unique_items": list(self.unique_items),
            "gameplay_notes": self.gameplay_notes,
            "recommended_gear": {
                str(k): dict(v) for k, v in (self.recommended_gear or {}).items() if isinstance(v, dict)
            },
            "weapon_set1_nodes": _clean_ids(self.weapon_set1_nodes),
            "weapon_set2_nodes": _clean_ids(self.weapon_set2_nodes),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BuildStage:
        def _parse_ids(key: str) -> list[int]:
            raw = data.get(key)
            if not isinstance(raw, list):
                return []
            seen: set[int] = set()
            out: list[int] = []
            for x in raw:
                try:
                    n = int(str(x).strip())
                except (TypeError, ValueError):
                    continue
                if n > 0 and n not in seen:
                    seen.add(n)
                    out.append(n)
                    if len(out) >= 200:
                        break
            return out

        return cls(
            id=str(data.get("id") or new_id()),
            name=str(data.get("name", "Etapa")).strip() or "Etapa",
            min_level=int(data.get("min_level", 1)),
            max_level=int(data.get("max_level", 100)),
            act_or_zones=[str(x).strip() for x in data.get("act_or_zones", []) if str(x).strip()],
            passives=[str(x).strip() for x in data.get("passives", []) if str(x).strip()],
            skills=[SkillGroup.from_dict(s) for s in data.get("skills", []) if isinstance(s, dict)],
            gear_notes=[str(x).strip() for x in data.get("gear_notes", []) if str(x).strip()],
            unique_items=[str(x).strip() for x in data.get("unique_items", []) if str(x).strip()],
            gameplay_notes=str(data.get("gameplay_notes", "")).strip(),
            recommended_gear={
                str(k): dict(v)
                for k, v in (data.get("recommended_gear") or {}).items()
                if isinstance(v, dict)
            } if isinstance(data.get("recommended_gear"), dict) else {},
            weapon_set1_nodes=_parse_ids("weapon_set1_nodes"),
            weapon_set2_nodes=_parse_ids("weapon_set2_nodes"),
        )


@dataclass
class BuildGuide:
    id: str = field(default_factory=new_id)
    title: str = "Nueva Build"
    source_url: str = ""
    author: str = ""
    class_name: str = ""
    ascendancy: str = ""
    assigned_character: str = ""
    stages: list[BuildStage] = field(default_factory=list)
    combo_rotation: list[str] = field(default_factory=list)
    quest_choices: list[str] = field(default_factory=list)
    ascendancy_order: list[str] = field(default_factory=list)
    key_mechanics: list[str] = field(default_factory=list)
    active_stage_override: Optional[str] = None
    created_at: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M"))
    import_source: str = ""  # mobalytics|pob|clipboard|manual
    last_synced_at: str = ""
    source_fingerprint: str = ""

    def get_recommended_stage(
        self, level: int = 1, zone: str = "", act: str = ""
    ) -> Optional[BuildStage]:
        if not self.stages:
            return None

        if self.active_stage_override:
            for st in self.stages:
                if st.id == self.active_stage_override:
                    return st

        zone_l = (zone or "").lower()
        act_l = (act or "").lower()

        best_stage: Optional[BuildStage] = None
        best_score = -10_000

        for idx, st in enumerate(self.stages):
            score = 0
            if st.min_level <= level <= st.max_level:
                score += 500
                # Prefer tighter / more specific level brackets over 1..100 catch-alls
                span = max(1, st.max_level - st.min_level)
                score += max(0, 100 - span)
            else:
                dist = min(abs(level - st.min_level), abs(level - st.max_level))
                score -= dist * 5

            for kw in st.act_or_zones:
                kw_l = kw.lower()
                if kw_l and ((zone_l and kw_l in zone_l) or (act_l and kw_l == act_l)):
                    score += 250

            # Slight tie-breaker for stage order
            score -= idx
            if score > best_score:
                best_score = score
                best_stage = st

        return best_stage or self.stages[0]

    def all_unique_items(self) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for st in self.stages:
            for u in st.unique_items:
                key = u.lower().strip()
                if key and key not in seen:
                    seen.add(key)
                    out.append(u.strip())
        return out

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "source_url": self.source_url,
            "author": self.author,
            "class_name": self.class_name,
            "ascendancy": self.ascendancy,
            "assigned_character": self.assigned_character,
            "stages": [s.to_dict() for s in self.stages],
            "combo_rotation": list(self.combo_rotation),
            "quest_choices": list(self.quest_choices),
            "ascendancy_order": list(self.ascendancy_order),
            "key_mechanics": list(self.key_mechanics),
            "active_stage_override": self.active_stage_override,
            "created_at": self.created_at,
            "import_source": self.import_source,
            "last_synced_at": self.last_synced_at,
            "source_fingerprint": self.source_fingerprint,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BuildGuide:
        stages = [BuildStage.from_dict(s) for s in data.get("stages", []) if isinstance(s, dict)]
        if not stages:
            stages = [BuildStage(name="General (1-100)", min_level=1, max_level=100)]
        return cls(
            id=str(data.get("id") or new_id()),
            title=str(data.get("title", "Build")).strip() or "Build",
            source_url=str(data.get("source_url", "")).strip(),
            author=str(data.get("author", "")).strip(),
            class_name=str(data.get("class_name", "")).strip(),
            ascendancy=str(data.get("ascendancy", "")).strip(),
            assigned_character=str(data.get("assigned_character", "")).strip(),
            stages=stages,
            combo_rotation=[str(x).strip() for x in data.get("combo_rotation", []) if str(x).strip()],
            quest_choices=[str(x).strip() for x in data.get("quest_choices", []) if str(x).strip()],
            ascendancy_order=[str(x).strip() for x in data.get("ascendancy_order", []) if str(x).strip()],
            key_mechanics=[str(x).strip() for x in data.get("key_mechanics", []) if str(x).strip()],
            active_stage_override=data.get("active_stage_override") or None,
            created_at=str(data.get("created_at") or datetime.now().strftime("%Y-%m-%d %H:%M")),
            import_source=str(data.get("import_source", "")).strip(),
            last_synced_at=str(data.get("last_synced_at", "")).strip(),
            source_fingerprint=str(data.get("source_fingerprint", "")).strip(),
        )


@dataclass
class CharacterState:
    name: str = "Exiliado"
    class_or_ascendancy: str = ""
    level: int = 1
    current_zone: str = ""
    current_act: str = ""
    area_level: int = 0
    allocated_passives: list[dict[str, str]] = field(default_factory=list)
    completed_bonuses: list[str] = field(default_factory=list)
    equipped_items: dict[str, dict[str, Any]] = field(default_factory=dict)
    # Inventario escaneado por lotes (F10 en modo inventario / Ctrl+C en modo inventario).
    # Cada entrada usa el mismo formato que serialize_equipped_item() + slot_family/slot_key.
    inventory_items: list[dict[str, Any]] = field(default_factory=list)
    manual_allocated_passive_ids: list[int] = field(default_factory=list)
    manual_unallocated_passive_ids: list[int] = field(default_factory=list)
    campaign_completed_keys: list[str] = field(default_factory=list)
    owned_gems: list[str] = field(default_factory=list)
    owned_uniques: list[str] = field(default_factory=list)
    active_spirit_buffs: list[str] = field(default_factory=list)
    atlas_progress: dict[str, int] = field(default_factory=dict)
    extra_resistances: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "class_or_ascendancy": self.class_or_ascendancy,
            "level": int(self.level),
            "current_zone": self.current_zone,
            "current_act": self.current_act,
            "area_level": int(self.area_level),
            "allocated_passives": list(self.allocated_passives[-250:]),
            "completed_bonuses": list(self.completed_bonuses),
            "equipped_items": dict(self.equipped_items),
            "inventory_items": [dict(x) for x in list(self.inventory_items[-300:]) if isinstance(x, dict)],
            "manual_allocated_passive_ids": [int(x) for x in self.manual_allocated_passive_ids if str(x).strip().isdigit()][:500],
            "manual_unallocated_passive_ids": [int(x) for x in self.manual_unallocated_passive_ids if str(x).strip().isdigit()][:500],
            "campaign_completed_keys": [str(x) for x in self.campaign_completed_keys if str(x).strip()][:500],
            "owned_gems": [str(x).strip() for x in self.owned_gems if str(x).strip()][:300],
            "owned_uniques": [str(x).strip() for x in self.owned_uniques if str(x).strip()][:200],
            "active_spirit_buffs": [str(x).strip() for x in self.active_spirit_buffs if str(x).strip()][:80],
            "atlas_progress": {
                str(k).strip(): max(0, int(v))
                for k, v in (self.atlas_progress or {}).items()
                if str(k).strip()
            },
            "extra_resistances": {
                str(k): int(v)
                for k, v in (self.extra_resistances or {}).items()
                if str(k) in ("fire_res", "cold_res", "lightning_res", "chaos_res") and int(v) != 0
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CharacterState:
        raw_eq = data.get("equipped_items")
        eq_dict = {str(k): dict(v) for k, v in raw_eq.items() if isinstance(v, dict)} if isinstance(raw_eq, dict) else {}
        raw_inv = data.get("inventory_items")
        inv_list = [dict(x) for x in raw_inv if isinstance(x, dict)] if isinstance(raw_inv, list) else []
        def _int_list(key: str) -> list[int]:
            raw = data.get(key)
            out: list[int] = []
            if isinstance(raw, list):
                for x in raw:
                    try:
                        out.append(int(str(x).strip()))
                    except (TypeError, ValueError):
                        continue
            return out[:500]

        raw_campaign = data.get("campaign_completed_keys")
        campaign = [str(x).strip() for x in raw_campaign if str(x).strip()] if isinstance(raw_campaign, list) else []
        raw_gems = data.get("owned_gems")
        owned_gems = [str(x).strip() for x in raw_gems if str(x).strip()] if isinstance(raw_gems, list) else []
        raw_uniques = data.get("owned_uniques")
        owned_uniques = [str(x).strip() for x in raw_uniques if str(x).strip()] if isinstance(raw_uniques, list) else []
        raw_buffs = data.get("active_spirit_buffs")
        active_buffs = [str(x).strip() for x in raw_buffs if str(x).strip()] if isinstance(raw_buffs, list) else []
        raw_atlas = data.get("atlas_progress")
        atlas_prog: dict[str, int] = {}
        if isinstance(raw_atlas, dict):
            for ak, av in raw_atlas.items():
                try:
                    atlas_prog[str(ak).strip()] = max(0, int(av))
                except (TypeError, ValueError):
                    continue
        raw_extra_res = data.get("extra_resistances")
        extra_res: dict[str, int] = {}
        if isinstance(raw_extra_res, dict):
            for rk in ("fire_res", "cold_res", "lightning_res", "chaos_res"):
                if rk in raw_extra_res:
                    try:
                        rv = int(raw_extra_res[rk])
                        if rv != 0:
                            extra_res[rk] = rv
                    except (TypeError, ValueError):
                        continue
        return cls(
            name=str(data.get("name", "Exiliado")),
            class_or_ascendancy=str(data.get("class_or_ascendancy", "")),
            level=int(data.get("level", 1)),
            current_zone=str(data.get("current_zone", "")),
            current_act=str(data.get("current_act", "")),
            area_level=int(data.get("area_level", 0)),
            allocated_passives=list(data.get("allocated_passives", [])),
            completed_bonuses=list(data.get("completed_bonuses", [])),
            equipped_items=eq_dict,
            inventory_items=inv_list[-300:],
            manual_allocated_passive_ids=_int_list("manual_allocated_passive_ids"),
            manual_unallocated_passive_ids=_int_list("manual_unallocated_passive_ids"),
            campaign_completed_keys=campaign[:500],
            owned_gems=owned_gems[:300],
            owned_uniques=owned_uniques[:200],
            active_spirit_buffs=active_buffs[:80],
            atlas_progress=atlas_prog,
            extra_resistances=extra_res,
        )
