"""
Motor del Árbol de Habilidades Pasivas Oficial de Path of Exile 2 (Patch 1.0).
Descarga y convierte una sola vez el árbol de PathOfBuilding-PoE2 (TreeData/1_0/tree.lua)
a un JSON compacto local (data/poe2_tree_1_0_v3.json), mapea cada 'stringId' de Client.txt
exactamente a su nodo real, y calcula la ruta óptima paso a paso hacia los Notables/Keystones
de tu build usando BFS multi-origen en Python puro (sin dependencias pesadas).
"""
from __future__ import annotations

import collections
import json
import math
import re
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from .mobalytics_importer import POE2_ASCENDANCIES, canonical_ascendancy_name
from .storage import DATA_DIR, ensure_data_dir

TREE_LUA_URL = (
    "https://raw.githubusercontent.com/PathOfBuildingCommunity/"
    "PathOfBuilding-PoE2/dev/src/TreeData/1_0/tree.lua"
)
TREE_ASSETS_BASE_URL = (
    "https://raw.githubusercontent.com/PathOfBuildingCommunity/"
    "PathOfBuilding-PoE2/dev/src/TreeData/1_0"
)
TREE_ASSETS_FALLBACK_URLS: tuple[str, ...] = (
    "https://raw.githubusercontent.com/Llomla/poe2-companion/main/build_seed_data/assets/tree",
    TREE_ASSETS_BASE_URL,
)
TREE_JSON_CACHE = DATA_DIR / "poe2_tree_1_0_v3.json"
TREE_SPRITES_DIR = DATA_DIR / "assets" / "tree"


@dataclass
class PassiveNode:
    node_id: int
    string_id: str
    name: str
    x: float
    y: float
    icon: str = ""
    group_id: int = 0
    orbit: int = 0
    group_x: float = 0.0
    group_y: float = 0.0
    is_notable: bool = False
    is_keystone: bool = False
    is_jewel: bool = False
    is_attribute: bool = False
    is_ascendancy_start: bool = False
    ascendancy_name: str = ""
    custom_overlay: tuple[str, str, str] = ("", "", "")
    classes_start: list[str] = field(default_factory=list)
    stats: list[str] = field(default_factory=list)
    neighbors: list[int] = field(default_factory=list)


# ==============================================================================
# PARSER ULTRARRÁPIDO DE TABLA LUA (tree.lua -> Python dict)
# ==============================================================================
_TOKEN_RE = re.compile(
    r"""
    \s*(?:
        (?P<num>-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)
      | (?P<str>"(?:[^"\\]|\\.)*")
      | (?P<bool>\b(?:true|false)\b)
      | (?P<ident>[A-Za-z_][A-Za-z0-9_]*)
      | (?P<sym>[{}\[\]=,])
    )
    """,
    re.VERBOSE,
)


def _parse_lua_return_table(lua_src: str) -> dict[str, Any]:
    start = lua_src.find("{")
    if start == -1:
        raise ValueError("No se encontró tabla raíz en tree.lua")

    tokens: list[tuple[str, str]] = []
    pos = start
    n = len(lua_src)
    match = _TOKEN_RE.match
    while pos < n:
        m = match(lua_src, pos)
        if not m:
            # Saltar comentarios o caracteres sueltos
            nl = lua_src.find("\n", pos)
            pos = nl + 1 if nl != -1 else n
            continue
        pos = m.end()
        kind = m.lastgroup or ""
        tokens.append((kind, m.group(kind)))

    idx = 0
    total = len(tokens)

    def parse_value() -> Any:
        nonlocal idx
        if idx >= total:
            return None
        kind, val = tokens[idx]
        if kind == "sym" and val == "{":
            return parse_table()
        idx += 1
        if kind == "num":
            return float(val) if ("." in val or "e" in val or "E" in val) else int(val)
        if kind == "str":
            return json.loads(val)
        if kind == "bool":
            return val == "true"
        return val

    def parse_table() -> dict[Any, Any]:
        nonlocal idx
        idx += 1  # consumir '{'
        out: dict[Any, Any] = {}
        auto_i = 1
        while idx < total:
            kind, val = tokens[idx]
            if kind == "sym" and val == "}":
                idx += 1
                break
            if kind == "sym" and val == ",":
                idx += 1
                continue

            # [key] = val
            if kind == "sym" and val == "[":
                idx += 1
                k = parse_value()
                if idx < total and tokens[idx][1] == "]":
                    idx += 1
                if idx < total and tokens[idx][1] == "=":
                    idx += 1
                out[k] = parse_value()
            # ident = val
            elif kind == "ident" and idx + 1 < total and tokens[idx + 1][1] == "=":
                idx += 2
                out[val] = parse_value()
            else:
                out[auto_i] = parse_value()
                auto_i += 1
        return out

    res = parse_value()
    return res if isinstance(res, dict) else {}


def build_or_load_tree_cache(force_download: bool = False) -> dict[str, Any]:
    ensure_data_dir()
    if TREE_JSON_CACHE.is_file() and not force_download:
        try:
            return json.loads(TREE_JSON_CACHE.read_text(encoding="utf-8"))
        except Exception:
            pass

    req = urllib.request.Request(
        TREE_LUA_URL,
        headers={"User-Agent": "Mozilla/5.0 PoE2Companion/2.0"},
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        lua_text = resp.read().decode("utf-8", errors="ignore")

    raw = _parse_lua_return_table(lua_text)
    constants = raw.get("constants", {})
    radii_tbl = constants.get("orbitRadii", {})
    angles_tbl = constants.get("orbitAnglesByOrbit", {})
    skills_per_tbl = constants.get("skillsPerOrbit", {})

    max_orb_idx = max((int(k) for k in radii_tbl.keys() if str(k).isdigit()), default=10)
    orbit_radii: list[float] = [
        float(radii_tbl.get(i + 1, 0.0)) for i in range(max_orb_idx)
    ]

    groups = raw.get("groups", {})
    nodes_raw = raw.get("nodes", {})

    compact_nodes: dict[str, Any] = {}
    only_images: list[dict[str, Any]] = []
    edges_map: dict[int, set[int]] = {}
    connectors_seen: dict[tuple[int, int], tuple[int, int, int]] = {}
    group_has_asc: set[int] = set()

    def _compute_node_xy(grp: dict[str, Any], orbit: int, orbit_idx: int) -> tuple[float, float, float, float]:
        gx = float(grp.get("x", 0.0))
        gy = float(grp.get("y", 0.0))
        radius = float(radii_tbl.get(orbit + 1, 0.0))
        orbit_angles = angles_tbl.get(orbit + 1, {})
        if isinstance(orbit_angles, dict) and (orbit_idx + 1) in orbit_angles:
            angle = float(orbit_angles[orbit_idx + 1])
        else:
            cnt = int(skills_per_tbl.get(orbit + 1, 1) or 1)
            angle = (2.0 * math.pi * orbit_idx) / max(1, cnt)
        nx_pos = round(gx + radius * math.sin(angle), 2)
        ny_pos = round(gy - radius * math.cos(angle), 2)
        return nx_pos, ny_pos, round(gx, 2), round(gy, 2)

    # Primero calcular coordenadas y metadatos de cada nodo válido + marcas de agua OnlyImage
    for raw_nid, nd in nodes_raw.items():
        if not isinstance(nd, dict):
            continue
        if nd.get("isMastery"):
            continue

        grp_id_raw = nd.get("group")
        grp = groups.get(grp_id_raw) or groups.get(str(grp_id_raw))
        if not isinstance(grp, dict):
            continue
        grp_id_int = int(grp_id_raw) if str(grp_id_raw).isdigit() else 0

        orbit = int(nd.get("orbit", 0))
        orbit_idx = int(nd.get("orbitIndex", 0))
        nx_pos, ny_pos, gx_pos, gy_pos = _compute_node_xy(grp, orbit, orbit_idx)

        if nd.get("isOnlyImage"):
            eff_img = str(nd.get("activeEffectImage", "")).strip()
            if eff_img:
                only_images.append(
                    {
                        "g": grp_id_int,
                        "x": nx_pos,
                        "y": ny_pos,
                        "img": eff_img,
                    }
                )
            continue

        try:
            nid = int(nd.get("skill", raw_nid))
        except (ValueError, TypeError):
            continue

        cls_start_tbl = nd.get("classesStart", {})
        cls_start = (
            [str(v) for v in cls_start_tbl.values()]
            if isinstance(cls_start_tbl, dict)
            else []
        )
        stats_tbl = nd.get("stats", {})
        stats_list = (
            [str(v) for v in stats_tbl.values()]
            if isinstance(stats_tbl, dict)
            else []
        )
        if not stats_list and nd.get("isAttribute"):
            stats_list = ["+5 a Fuerza, Destreza o Inteligencia (a elección)"]

        asc_name = str(nd.get("ascendancyName", "")).strip()
        if asc_name and grp_id_int:
            group_has_asc.add(grp_id_int)

        ov_raw = nd.get("nodeOverlay")
        ov_list: list[str] = []
        if isinstance(ov_raw, dict) and ov_raw.get("unalloc"):
            ov_list = [
                str(ov_raw.get("alloc", "")),
                str(ov_raw.get("path", "")),
                str(ov_raw.get("unalloc", "")),
            ]

        node_entry: dict[str, Any] = {
            "id": nid,
            "sid": str(nd.get("stringId", "")),
            "name": str(nd.get("name", "")).strip(),
            "icon": str(nd.get("icon", "")).strip(),
            "x": nx_pos,
            "y": ny_pos,
            "g": grp_id_int,
            "o": orbit,
            "gx": gx_pos,
            "gy": gy_pos,
            "notable": bool(nd.get("isNotable", False)),
            "keystone": bool(nd.get("isKeystone", False)),
            "jewel": bool(nd.get("isJewelSocket", False) or nd.get("containJewelSocket", False)),
            "attr": bool(nd.get("isAttribute", False)),
            "asc_start": bool(nd.get("isAscendancyStart", False)),
            "asc": asc_name,
            "start": cls_start,
            "stats": stats_list[:6],
            "out": [],
        }
        if ov_list:
            node_entry["ov"] = ov_list
        compact_nodes[str(nid)] = node_entry
        edges_map[nid] = set()

    for oi in only_images:
        if oi["g"] in group_has_asc:
            oi["asc"] = True

    # Construir aristas bidireccionales limpias + conectores dirigidos con su órbita exacta
    for raw_nid, nd in nodes_raw.items():
        if not isinstance(nd, dict) or nd.get("isOnlyImage") or nd.get("isMastery"):
            continue
        try:
            nid = int(nd.get("skill", raw_nid))
        except (ValueError, TypeError):
            continue
        if str(nid) not in compact_nodes:
            continue

        src_asc = compact_nodes[str(nid)]["asc"]
        conns = nd.get("connections", {})
        if isinstance(conns, dict):
            for c in conns.values():
                if not isinstance(c, dict):
                    continue
                tid = c.get("id")
                if tid is None:
                    continue
                tid_int = int(tid)
                if str(tid_int) not in compact_nodes or tid_int == nid:
                    continue
                dst_asc = compact_nodes[str(tid_int)]["asc"]
                if bool(src_asc) != bool(dst_asc):
                    continue
                edges_map[nid].add(tid_int)
                edges_map[tid_int].add(nid)

                orb_val = int(c.get("orbit", 0))
                pair = (nid, tid_int) if nid < tid_int else (tid_int, nid)
                if pair not in connectors_seen or (connectors_seen[pair][2] == 0 and orb_val != 0):
                    connectors_seen[pair] = (nid, tid_int, orb_val)

    for nid, nbrs in edges_map.items():
        compact_nodes[str(nid)]["out"] = sorted(nbrs)

    compact_connectors = [
        [src_id, dst_id, orb_val] for (src_id, dst_id, orb_val) in connectors_seen.values()
    ]

    # Extraer grupos con órbitas reales para dibujar los anillos del árbol
    compact_groups: list[dict[str, Any]] = []
    for grp in groups.values():
        if not isinstance(grp, dict):
            continue
        g_nodes = grp.get("nodes", {})
        if not g_nodes:
            continue
        orbits_tbl = grp.get("orbits", {})
        orbits_list = [int(v) for v in orbits_tbl.values()] if isinstance(orbits_tbl, dict) else []
        radii_used = [
            float(radii_tbl.get(orb + 1, 0.0))
            for orb in orbits_list
            if orb > 0 and float(radii_tbl.get(orb + 1, 0.0)) > 0
        ]
        if radii_used or len(g_nodes) >= 3:
            compact_groups.append(
                {
                    "x": round(float(grp.get("x", 0.0)), 1),
                    "y": round(float(grp.get("y", 0.0)), 1),
                    "r": sorted(set(radii_used)),
                }
            )

    # Extraer fondos oficiales de Clases y Ascendencias + coordenadas de sprites WebP
    compact_classes: list[dict[str, Any]] = []
    classes_raw = raw.get("classes", {})
    if isinstance(classes_raw, dict):
        for cl in classes_raw.values():
            if not isinstance(cl, dict):
                continue
            c_bg = cl.get("background") if isinstance(cl.get("background"), dict) else {}
            ascs_out: list[dict[str, Any]] = []
            ascs_raw = cl.get("ascendancies", {})
            if isinstance(ascs_raw, dict):
                for asc in ascs_raw.values():
                    if not isinstance(asc, dict) or asc.get("replace"):
                        continue
                    abg = asc.get("background") if isinstance(asc.get("background"), dict) else {}
                    ascs_out.append(
                        {
                            "id": str(asc.get("id", "")),
                            "name": str(asc.get("name", "")),
                            "img": str(abg.get("image", "")),
                            "x": float(abg.get("x", 0.0)),
                            "y": float(abg.get("y", 0.0)),
                            "w": float(abg.get("width", 1500.0)),
                            "h": float(abg.get("height", 1500.0)),
                        }
                    )
            compact_classes.append(
                {
                    "name": str(cl.get("name", "")),
                    "img": str(c_bg.get("image", "")),
                    "w": float(c_bg.get("width", 1500.0)),
                    "h": float(c_bg.get("height", 1500.0)),
                    "ascendancies": ascs_out,
                }
            )

    sprite_coords_raw = raw.get("spriteCoords", {})
    compact_sprites: dict[str, dict[str, list[int]]] = {}
    if isinstance(sprite_coords_raw, dict):
        for sheet_name, entries in sprite_coords_raw.items():
            if not isinstance(entries, dict):
                continue
            sheet_map: dict[str, list[int]] = {}
            for sp_key, rect in entries.items():
                if isinstance(rect, dict) and "x" in rect and "y" in rect:
                    sheet_map[str(sp_key)] = [
                        int(rect.get("x", 0)),
                        int(rect.get("y", 0)),
                        int(rect.get("w", 49)),
                        int(rect.get("h", 49)),
                    ]
            if sheet_map:
                compact_sprites[str(sheet_name)] = sheet_map

    cache_obj = {
        "version": "1_0_v3",
        "orbit_radii": orbit_radii,
        "nodes": compact_nodes,
        "connectors": compact_connectors,
        "only_images": only_images,
        "groups": compact_groups,
        "classes": compact_classes,
        "sprites": compact_sprites,
    }
    _tmp_tree = TREE_JSON_CACHE.with_suffix(".tmp")
    _tmp_tree.write_text(
        json.dumps(cache_obj, separators=(",", ":"), ensure_ascii=False),
        encoding="utf-8",
    )
    _tmp_tree.replace(TREE_JSON_CACHE)
    return cache_obj


# ==============================================================================
# GRAFO LIGERO EN PYTHON PURO Y CALCULADOR DE CAMINO PUNTO POR PUNTO (BFS)
# ==============================================================================
class _SimpleGraph:
    """Grafo no dirigido ligero que reemplaza a networkx (ahorra ~37 MB en el EXE)."""

    def __init__(self) -> None:
        self._adj: dict[int, set[int]] = {}

    def clear(self) -> None:
        self._adj.clear()

    def add_node(self, u: int) -> None:
        self._adj.setdefault(u, set())

    def add_edge(self, u: int, v: int) -> None:
        self._adj.setdefault(u, set()).add(v)
        self._adj.setdefault(v, set()).add(u)

    def neighbors(self, u: int) -> set[int]:
        return self._adj.get(u, set())

    def __contains__(self, u: object) -> bool:
        return u in self._adj

    def number_of_nodes(self) -> int:
        return len(self._adj)

    def number_of_edges(self) -> int:
        return sum(len(nbrs) for nbrs in self._adj.values()) // 2

    @property
    def nodes(self) -> dict[int, set[int]]:
        return self._adj

    @property
    def edges(self) -> list[tuple[int, int]]:
        out: list[tuple[int, int]] = []
        for u, nbrs in self._adj.items():
            for v in nbrs:
                if u <= v:
                    out.append((u, v))
        return out


def _bfs_nearest_target(
    graph: _SimpleGraph,
    frontier: set[int],
    targets: set[int],
    allowed_nodes: Optional[set[int]] = None,
) -> Optional[list[int]]:
    """BFS multi-origen exacto: devuelve el camino más corto [origen, ..., objetivo] desde `frontier`."""
    if not frontier or not targets:
        return None
    parent: dict[int, int] = {}
    q: collections.deque[int] = collections.deque()
    for src in frontier:
        if src in graph and (allowed_nodes is None or src in allowed_nodes):
            parent[src] = -1
            q.append(src)
    while q:
        cur = q.popleft()
        for nbr in graph.neighbors(cur):
            if nbr in parent:
                continue
            if allowed_nodes is not None and nbr not in allowed_nodes:
                continue
            parent[nbr] = cur
            if nbr in targets:
                path: list[int] = [nbr]
                p = cur
                while p != -1:
                    path.append(p)
                    p = parent[p]
                path.reverse()
                return path
            q.append(nbr)
    return None


class PassiveTreeGraph:
    def __init__(self) -> None:
        self.nodes: dict[int, PassiveNode] = {}
        self.by_string_id: dict[str, PassiveNode] = {}
        self.by_name_lower: dict[str, list[PassiveNode]] = {}
        self.class_start_nodes: dict[str, int] = {}
        self.orbit_radii: list[float] = []
        self.connectors: list[tuple[int, int, int]] = []
        self.connector_by_pair: dict[tuple[int, int], tuple[int, int, int]] = {}
        self.only_images: list[dict[str, Any]] = []
        self.groups_visual: list[dict[str, Any]] = []
        self.classes_visual: list[dict[str, Any]] = []
        self.sprite_coords: dict[str, dict[str, list[int]]] = {}
        self.graph = _SimpleGraph()
        self._sorted_notable_names: list[tuple[str, list[PassiveNode], re.Pattern[str]]] = []
        self.loaded: bool = False

    def ensure_loaded(self, force_download: bool = False) -> None:
        if self.loaded and not force_download:
            return
        data = build_or_load_tree_cache(force_download=force_download)
        self.nodes.clear()
        self.by_string_id.clear()
        self.by_name_lower.clear()
        self.class_start_nodes.clear()
        self.connectors.clear()
        self.connector_by_pair.clear()
        self.graph.clear()
        self._sorted_notable_names.clear()

        self.orbit_radii = [float(r) for r in (data.get("orbit_radii") or [0, 82, 162, 335, 493, 662, 846, 251, 1080, 1322])]
        self.only_images = list(data.get("only_images") or [])
        self.groups_visual = list(data.get("groups") or [])
        self.classes_visual = list(data.get("classes") or [])
        self.sprite_coords = dict(data.get("sprites") or {})

        for item in (data.get("nodes") or {}).values():
            ov_raw = item.get("ov")
            ov_tuple = (
                (str(ov_raw[0]), str(ov_raw[1]), str(ov_raw[2]))
                if isinstance(ov_raw, list) and len(ov_raw) == 3
                else ("", "", "")
            )
            pn = PassiveNode(
                node_id=int(item["id"]),
                string_id=str(item.get("sid", "")),
                name=str(item.get("name", "")),
                icon=str(item.get("icon", "")),
                x=float(item["x"]),
                y=float(item["y"]),
                group_id=int(item.get("g", 0)),
                orbit=int(item.get("o", 0)),
                group_x=float(item.get("gx", 0.0)),
                group_y=float(item.get("gy", 0.0)),
                is_notable=bool(item.get("notable", False)),
                is_keystone=bool(item.get("keystone", False)),
                is_jewel=bool(item.get("jewel", False)),
                is_attribute=bool(item.get("attr", False)),
                is_ascendancy_start=bool(item.get("asc_start", False)),
                ascendancy_name=str(item.get("asc", "")),
                custom_overlay=ov_tuple,
                classes_start=list(item.get("start") or []),
                stats=list(item.get("stats") or []),
                neighbors=[int(x) for x in (item.get("out") or [])],
            )
            self.nodes[pn.node_id] = pn
            if pn.string_id:
                self.by_string_id[pn.string_id.lower()] = pn
            if pn.name:
                self.by_name_lower.setdefault(pn.name.lower(), []).append(pn)
            for cname in pn.classes_start:
                self.class_start_nodes[cname.lower()] = pn.node_id

            self.graph.add_node(pn.node_id)
            for nb in pn.neighbors:
                self.graph.add_edge(pn.node_id, nb)

        for c_entry in data.get("connectors") or []:
            if isinstance(c_entry, list) and len(c_entry) == 3:
                s_id, d_id, orb = int(c_entry[0]), int(c_entry[1]), int(c_entry[2])
                tup = (s_id, d_id, orb)
                self.connectors.append(tup)
                pair = (s_id, d_id) if s_id < d_id else (d_id, s_id)
                self.connector_by_pair[pair] = tup

        self.loaded = True

    def get_class_start_id(self, class_name: str = "", ascendancy: str = "") -> Optional[int]:
        cls = (class_name or "").strip().lower()
        asc = canonical_ascendancy_name(ascendancy).strip().lower()
        if not cls and asc in POE2_ASCENDANCIES:
            cls = POE2_ASCENDANCIES[asc].lower()
        if cls in self.class_start_nodes:
            return self.class_start_nodes[cls]
        # Mapeos compartidos en PoE 2 (ej. Druid comparte inicio Str/Int con Templar si aplica, Huntress con Ranger, etc.)
        fallback_aliases = {
            "druid": ["druid", "templar", "warrior"],
            "shadow": ["shadow", "monk"],
            "huntress": ["huntress", "ranger"],
            "sorceress": ["sorceress", "witch"],
            "mercenary": ["mercenary", "duelist", "ranger"],
            "marauder": ["marauder", "warrior"],
        }
        for candidate in fallback_aliases.get(cls, []):
            if candidate in self.class_start_nodes:
                return self.class_start_nodes[candidate]
        return next(iter(self.class_start_nodes.values()), None)

    def get_ascendancy_meta(self, ascendancy: str) -> Optional[dict[str, Any]]:
        """Devuelve metadatos visuales (x, y, w, h, img, class_name) de una Ascendencia si existe."""
        self.ensure_loaded()
        asc_low = canonical_ascendancy_name(ascendancy).strip().lower()
        if not asc_low:
            return None
        for cl in self.classes_visual:
            for asc in cl.get("ascendancies") or []:
                if (
                    str(asc.get("name", "")).lower() == asc_low
                    or str(asc.get("id", "")).lower() == asc_low
                ):
                    out = dict(asc)
                    out["class_name"] = str(cl.get("name", ""))
                    return out
        return None

    def get_ascendancy_start_id(self, ascendancy: str) -> Optional[int]:
        """Devuelve el node_id inicial (is_ascendancy_start) de la Ascendencia indicada."""
        self.ensure_loaded()
        asc_low = canonical_ascendancy_name(ascendancy).strip().lower()
        if not asc_low:
            return None
        for nd in self.nodes.values():
            if nd.is_ascendancy_start and nd.ascendancy_name.lower() == asc_low:
                return nd.node_id
        return None

    def resolve_allocated_from_client_log(
        self,
        allocated_entries: list[dict[str, str]],
        class_name: str = "",
        ascendancy: str = "",
    ) -> set[int]:
        """Convierte el historial de pasivas de Client.txt en IDs exactos del árbol 1.0."""
        self.ensure_loaded()
        out: set[int] = set()
        start_id = self.get_class_start_id(class_name, ascendancy)
        if start_id is not None:
            out.add(start_id)

        for entry in allocated_entries:
            sid = (entry.get("id") or "").strip().lower()
            nm = (entry.get("name") or "").strip().lower()
            if sid and sid in self.by_string_id:
                out.add(self.by_string_id[sid].node_id)
                continue
            # Si viene como ID numérico directo
            if sid.isdigit() and int(sid) in self.nodes:
                out.add(int(sid))
                continue
            # Respaldo por nombre único (Notables / Keystones)
            if nm and nm in self.by_name_lower:
                cands = [c for c in self.by_name_lower[nm] if c.is_notable or c.is_keystone]
                if len(cands) == 1:
                    out.add(cands[0].node_id)

        # Si hay pasivas de Ascendencia asignadas, incluir el nodo raíz de esa Ascendencia para conectar el trazo verde
        allocated_ascs = {
            self.nodes[nid].ascendancy_name
            for nid in out
            if nid in self.nodes and self.nodes[nid].ascendancy_name
        }
        for asc_nm in allocated_ascs:
            asc_sid = self.get_ascendancy_start_id(asc_nm)
            if asc_sid is not None:
                out.add(asc_sid)

        return out

    def extract_target_nodes_from_stage(
        self,
        passives_lines: list[str],
        anchor_ids: set[int],
        ascendancy: str = "",
    ) -> tuple[list[int], list[int]]:
        """
        Extrae nodos objetivo del árbol principal y de la Ascendencia a partir de las líneas
        de pasivas de la etapa (soporta nombres exactos, nombres incrustados en frases e IDs numéricos).
        """
        self.ensure_loaded()
        main_targets: list[int] = []
        asc_targets: list[int] = []
        asc_low = canonical_ascendancy_name(ascendancy).strip().lower()

        # Coordenada centroide de referencia (para desempatar si 2 nodos se llaman igual)
        anchor_pts = [
            (self.nodes[nid].x, self.nodes[nid].y) for nid in anchor_ids if nid in self.nodes
        ]
        ref_x = sum(p[0] for p in anchor_pts) / len(anchor_pts) if anchor_pts else 0.0
        ref_y = sum(p[1] for p in anchor_pts) / len(anchor_pts) if anchor_pts else 0.0

        # Índice pre-compilado y ordenado de Notables/Keystones (excluye nodos pequeños genéricos de Ascendencia como 'Life'/'Armour')
        if not self._sorted_notable_names:
            notable_entries = [
                (nm, nlist, re.compile(rf"(?<![a-z0-9]){re.escape(nm)}(?![a-z0-9])"))
                for nm, nlist in self.by_name_lower.items()
                if len(nm) >= 4
                and any((n.is_notable or n.is_keystone) and not n.is_ascendancy_start for n in nlist)
            ]
            notable_entries.sort(key=lambda triple: len(triple[0]), reverse=True)
            self._sorted_notable_names = notable_entries
        notable_names = self._sorted_notable_names

        seen_ids: set[int] = set()

        for line in passives_lines:
            clean = line.strip()
            if not clean:
                continue

            # 1. ¿Contiene IDs numéricos explícitos (solo después de ':' para no capturar '[Act 4]' / '[Level 40]')?
            clean_low = clean.lower()
            if (
                "nodos arma 1 ids" in clean_low
                or "nodos arma 2 ids" in clean_low
                or "weapon set 1 ids" in clean_low
                or "weapon set 2 ids" in clean_low
            ):
                continue
            is_id_line = (
                "nodos árbol ids" in clean_low
                or "node_ids" in clean_low
                or "primeros nodos id" in clean_low
                or clean_low.startswith("ids:")
            )
            if is_id_line:
                id_part = clean.split(":", 1)[1] if ":" in clean else clean
                for num_str in re.findall(r"\b(\d{1,6})\b", id_part):
                    nid = int(num_str)
                    nd = self.nodes.get(nid)
                    if nd is not None and not nd.classes_start and nid not in seen_ids:
                        seen_ids.add(nid)
                        if nd.ascendancy_name:
                            asc_targets.append(nid)
                        else:
                            main_targets.append(nid)
                continue

            # 2. ¿Coincide con Notables o Keystones mencionados en la línea?
            # Consumimos cada coincidencia para evitar falsos positivos parciales (ej. 'Wellspring' dentro de 'Furious Wellspring')
            working_line = clean.lower()
            for nm, nlist, nm_rx in notable_names:
                if nm not in working_line:
                    continue
                m_not = nm_rx.search(working_line)
                if m_not:
                    # Filtrar ascendencia correcta y exigir que el nodo sea Notable/Keystone (no travel node pequeño)
                    valid = [
                        n
                        for n in nlist
                        if (n.is_notable or n.is_keystone)
                        and not n.is_ascendancy_start
                        and (
                            not n.ascendancy_name
                            or (asc_low and n.ascendancy_name.lower() == asc_low)
                        )
                    ]
                    if not valid:
                        continue
                    best = min(
                        valid,
                        key=lambda n: (n.x - ref_x) ** 2 + (n.y - ref_y) ** 2,
                    )
                    if best.node_id not in seen_ids:
                        seen_ids.add(best.node_id)
                        if best.ascendancy_name:
                            asc_targets.append(best.node_id)
                        else:
                            main_targets.append(best.node_id)
                    working_line = (
                        working_line[: m_not.start()]
                        + (" " * (m_not.end() - m_not.start()))
                        + working_line[m_not.end() :]
                    )

        return main_targets, asc_targets

    def compute_next_steps_path(
        self,
        allocated_ids: set[int],
        target_ids: list[int],
        class_name: str = "",
        ascendancy: str = "",
    ) -> list[int]:
        """
        Calcula el camino más corto punto por punto (Steiner greedy) desde tus nodos ya asignados
        hacia los Notables/Keystones objetivo que aún te faltan en esta etapa.
        """
        self.ensure_loaded()
        frontier: set[int] = {
            nid for nid in allocated_ids if nid in self.nodes and not self.nodes[nid].ascendancy_name
        }
        start_id = self.get_class_start_id(class_name, ascendancy)
        if start_id is not None and start_id in self.nodes:
            frontier.add(start_id)

        blocked_starts = {
            nid for nid, nd in self.nodes.items() if nd.classes_start and nid != start_id
        }
        all_allowed = set(self.nodes.keys()) - blocked_starts

        remaining = [
            tid
            for tid in target_ids
            if tid in self.nodes
            and tid not in frontier
            and tid not in blocked_starts
            and not self.nodes[tid].ascendancy_name
        ]
        if not frontier or not remaining:
            return []

        ordered_steps: list[int] = []
        steps_set: set[int] = set()

        remaining_set = set(remaining)
        # En cada iteración seguimos primero estrictamente los nodos de la build; solo si están
        # desconectados de la frontera hacemos fallback a BFS general (sin cruzar inicios de otras clases).
        while remaining_set:
            allowed = (frontier | remaining_set) - blocked_starts
            best_path = _bfs_nearest_target(
                self.graph, frontier, remaining_set, allowed_nodes=allowed
            )
            if best_path is None:
                best_path = _bfs_nearest_target(
                    self.graph, frontier, remaining_set, allowed_nodes=all_allowed
                )
            if best_path is None:
                break
            best_target = best_path[-1]
            for step_nid in best_path[1:]:
                if step_nid not in frontier and step_nid not in steps_set:
                    ordered_steps.append(step_nid)
                    steps_set.add(step_nid)
                frontier.add(step_nid)
            remaining_set.discard(best_target)

        return ordered_steps

    def compute_ascendancy_path(
        self,
        allocated_ids: set[int],
        asc_target_ids: list[int],
        ascendancy: str = "",
    ) -> list[int]:
        """
        Calcula el camino punto por punto dentro del árbol de Ascendencia activo (desde el nodo
        de inicio de Ascendencia y los puntos ya asignados hacia los Notables de Ascendencia objetivo).
        """
        self.ensure_loaded()
        asc_low = canonical_ascendancy_name(ascendancy).strip().lower()
        if not asc_low and asc_target_ids:
            first_nd = self.nodes.get(asc_target_ids[0])
            if first_nd and first_nd.ascendancy_name:
                asc_low = canonical_ascendancy_name(first_nd.ascendancy_name).strip().lower()
        if not asc_low:
            return []

        frontier: set[int] = {
            nid
            for nid in allocated_ids
            if nid in self.nodes and self.nodes[nid].ascendancy_name.lower() == asc_low
        }
        asc_start = self.get_ascendancy_start_id(asc_low)
        if asc_start is not None:
            frontier.add(asc_start)

        remaining = [
            tid
            for tid in asc_target_ids
            if tid in self.nodes
            and tid not in frontier
            and self.nodes[tid].ascendancy_name.lower() == asc_low
        ]
        if not frontier or not remaining:
            return []

        ordered_steps: list[int] = []
        steps_set: set[int] = set()

        remaining_set = set(remaining)
        while remaining_set:
            allowed = frontier | remaining_set
            best_path = _bfs_nearest_target(
                self.graph, frontier, remaining_set, allowed_nodes=allowed
            )
            if best_path is None:
                best_path = _bfs_nearest_target(self.graph, frontier, remaining_set)
            if best_path is None:
                break
            best_target = best_path[-1]
            for step_nid in best_path[1:]:
                if step_nid not in frontier and step_nid not in steps_set:
                    ordered_steps.append(step_nid)
                    steps_set.add(step_nid)
                frontier.add(step_nid)
            remaining_set.discard(best_target)

        return ordered_steps

    def extract_weapon_set_nodes_from_stage(
        self,
        passives_lines: list[str],
        stage_set1: Optional[list[int]] = None,
        stage_set2: Optional[list[int]] = None,
    ) -> tuple[list[int], list[int]]:
        """Extrae nodos válidos del árbol principal para Conjunto de Arma 1 (Rojo) y Arma 2 (Verde)."""
        self.ensure_loaded()
        set1: list[int] = []
        set2: list[int] = []
        seen1: set[int] = set()
        seen2: set[int] = set()

        def _accept(nid: int) -> bool:
            nd = self.nodes.get(nid)
            return nd is not None and not nd.classes_start and not nd.ascendancy_name

        for raw in (stage_set1 or []):
            try:
                nid = int(raw)
            except (TypeError, ValueError):
                continue
            if _accept(nid) and nid not in seen1:
                seen1.add(nid)
                set1.append(nid)

        for raw in (stage_set2 or []):
            try:
                nid = int(raw)
            except (TypeError, ValueError):
                continue
            if _accept(nid) and nid not in seen1 and nid not in seen2:
                seen2.add(nid)
                set2.append(nid)

        for line in (passives_lines or []):
            clean = str(line or "").strip()
            low = clean.lower()
            is_s1 = "nodos arma 1 ids" in low or "weapon set 1 ids" in low
            is_s2 = "nodos arma 2 ids" in low or "weapon set 2 ids" in low
            if not (is_s1 or is_s2):
                continue
            id_part = clean.split(":", 1)[1] if ":" in clean else clean
            for tok in re.findall(r"\b(\d{1,6})\b", id_part):
                nid = int(tok)
                if not _accept(nid):
                    continue
                if is_s1:
                    if nid not in seen1:
                        seen1.add(nid)
                        set1.append(nid)
                elif is_s2:
                    if nid not in seen1 and nid not in seen2:
                        seen2.add(nid)
                        set2.append(nid)

        return set1, set2

    def compute_weapon_set_path(
        self,
        base_anchor_ids: set[int],
        set_target_ids: list[int],
        forbidden_other_set_ids: set[int],
        class_name: str = "",
        ascendancy: str = "",
    ) -> list[int]:
        """Calcula la rama más corta para un conjunto de arma (1 o 2) evitando cruzar el conjunto opuesto."""
        self.ensure_loaded()
        start_id = self.get_class_start_id(class_name, ascendancy)
        blocked_starts = {
            nid for nid, nd in self.nodes.items() if nd.classes_start and nid != start_id
        }
        blocked = blocked_starts | set(forbidden_other_set_ids or set())
        frontier: set[int] = {
            nid for nid in base_anchor_ids
            if nid in self.nodes and not self.nodes[nid].ascendancy_name and nid not in blocked
        }
        if start_id is not None and start_id in self.nodes and start_id not in blocked:
            frontier.add(start_id)

        remaining_set = {
            tid for tid in (set_target_ids or [])
            if tid in self.nodes
            and not self.nodes[tid].ascendancy_name
            and tid not in blocked
            and tid not in frontier
        }
        if not frontier or not remaining_set:
            return []

        all_allowed = set(self.nodes.keys()) - blocked
        ordered: list[int] = []
        ordered_set: set[int] = set()
        while remaining_set:
            allowed_strict = (frontier | remaining_set) - blocked
            best_path = _bfs_nearest_target(
                self.graph, frontier, remaining_set, allowed_nodes=allowed_strict
            )
            if best_path is None:
                best_path = _bfs_nearest_target(
                    self.graph, frontier, remaining_set, allowed_nodes=all_allowed
                )
            if best_path is None:
                break
            target_hit = best_path[-1]
            for step_nid in best_path[1:]:
                if step_nid not in frontier and step_nid not in ordered_set:
                    ordered.append(step_nid)
                    ordered_set.add(step_nid)
                frontier.add(step_nid)
            remaining_set.discard(target_hit)
        return ordered
