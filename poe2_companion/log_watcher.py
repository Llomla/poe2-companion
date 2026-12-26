from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any, Callable, Optional

from .models import CharacterState

# Patrones reales verificados en Client.txt de Path of Exile 2
RE_TIMESTAMP = re.compile(r"^(?P<ts>\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2})\s+")
RE_LEVEL_UP_EN = re.compile(
    r"\[INFO Client \d+\]\s*:\s*(?P<name>[^(\r\n:@]+?)\s*\((?P<asc>[^)\r\n]+)\)\s+is now level\s+(?P<level>\d+)",
    re.IGNORECASE,
)
RE_LEVEL_UP_ES = re.compile(
    r"\[INFO Client \d+\]\s*:\s*(?P<name>[^(\r\n:@]+?)\s*\((?P<asc>[^)\r\n]+)\)\s+ha alcanzado el nivel\s+(?P<level>\d+)",
    re.IGNORECASE,
)
RE_LOADING_SCREEN = re.compile(
    r"\[LOADING SCREEN\]\s*\((?P<zone>[^)\r\n]+)\)\s*Duration\s*=",
    re.IGNORECASE,
)
RE_SCENE_SOURCE = re.compile(
    r"\[SCENE\]\s*Set Source\s*\[(?P<source>[^\]\r\n]+)\]",
    re.IGNORECASE,
)
RE_ENTERED_EN = re.compile(
    r"\[INFO Client \d+\]\s*:\s*You have entered\s+(?P<zone>[^.\r\n]+)\.",
    re.IGNORECASE,
)
RE_ENTERED_ES = re.compile(
    r"\[INFO Client \d+\]\s*:\s*Has entrado en\s+(?P<zone>[^.\r\n]+)\.",
    re.IGNORECASE,
)
RE_AREA_GEN = re.compile(
    r'Generating level (?P<alvl>\d+) area "(?P<code>[^"]+)"',
    re.IGNORECASE,
)
RE_PASSIVE_ALLOC = re.compile(
    r"Successfully allocated passive skill id:\s*(?P<id>[^,\r\n]+),\s*name:\s*(?P<name>[^\r\n]+)",
    re.IGNORECASE,
)
RE_PASSIVE_UNALLOC = re.compile(
    r"Successfully unallocated passive skill id:\s*(?P<id>[^,\r\n]+),\s*name:\s*(?P<name>[^\r\n]+)",
    re.IGNORECASE,
)
# Variantes defensivas (locale/formato)
RE_PASSIVE_ALLOC_ES = re.compile(
    r"Has asignado (?:la )?habilidad pasiva\s+id:\s*(?P<id>[^,\r\n]+),\s*nombre:\s*(?P<name>[^\r\n]+)",
    re.IGNORECASE,
)
RE_PASSIVE_ALLOC_ALT = re.compile(
    r"(?<!un)allocated passive skill id:\s*(?P<id>[^,\r\n]+),\s*name:\s*(?P<name>[^\r\n]+)",
    re.IGNORECASE,
)
RE_PASSIVE_UNALLOC_ES = re.compile(
    r"Has desasignado (?:la )?habilidad pasiva\s+id:\s*(?P<id>[^,\r\n]+),\s*nombre:\s*(?P<name>[^\r\n]+)",
    re.IGNORECASE,
)
RE_PASSIVE_UNALLOC_ALT = re.compile(
    r"(?<!successfully\s)unallocated passive skill id:\s*(?P<id>[^,\r\n]+),\s*name:\s*(?P<name>[^\r\n]+)",
    re.IGNORECASE,
)
RE_PASSIVE_POINTS_REWARD = re.compile(
    r"\[INFO Client \d+\]\s*:\s*You have received\s+(?P<pts>\d+)\s*(?P<kind>Weapon Set\s+)?Passive Skill Points\.",
    re.IGNORECASE,
)
RE_OTHER_PLAYER_AREA = re.compile(
    r"\[INFO Client \d+\]\s*:\s*(?P<name>[^(\r\n:@]+?)\s+(?:has joined the area|has left the area|se ha unido al área|ha abandonado el área)\.",
    re.IGNORECASE,
)
RE_WHISPER_PEER = re.compile(
    r"(?:@From|@To|@Desde|@Para)\s+(?:<[^>]+>\s*)?(?P<name>[^:\r\n]+?):",
    re.IGNORECASE,
)
from .session_tracker import is_town_or_hideout as _is_town_zone
RE_GAME_CLOSING = re.compile(
    r"\[INFO Client \d+\]\s*Closing game gracefully",
    re.IGNORECASE,
)
RE_PLAYER_DEATH_EN = re.compile(
    r"\[INFO Client \d+\]\s*:\s*(?P<name>[^(\r\n:@]+?)\s+has been slain\.",
    re.IGNORECASE,
)
RE_PLAYER_DEATH_ES = re.compile(
    r"\[INFO Client \d+\]\s*:\s*(?P<name>[^(\r\n:@]+?)\s+(?:ha sido asesinado|ha muerto)\.",
    re.IGNORECASE,
)
RE_TRADE_WHISPER = re.compile(
    r"(?:@From|@Desde)\s+(?:<[^>]+>\s*)?(?P<buyer>[^:\r\n]+):\s*Hi,\s*I would like to buy your\s+(?P<item>.+?)\s+listed for\s+(?P<price>[0-9.,]+\s+[a-zA-Z' -]+)\s+in\s+[^(\r\n]+(?:\(stash tab \"(?P<tab>[^\"]+)\";\s*position:\s*left\s*(?P<left>\d+),\s*top\s*(?P<top>\d+)\))?",
    re.IGNORECASE,
)
RE_TRADE_WHISPER_ES = re.compile(
    r"(?:@Desde|@From)\s+(?:<[^>]+>\s*)?(?P<buyer>[^:\r\n]+):\s*Hola,\s*me gustar[íi]a comprar tu\s+(?P<item>.+?)\s+listad[oa] por\s+(?P<price>[0-9.,]+\s+[a-zA-Záéíóú' -]+)\s+en\s+[^(\r\n]+(?:\((?:pesta[ñn]a(?: de alijo)?|stash tab)\s+\"(?P<tab>[^\"]+)\";\s*(?:posici[óo]n|position):\s*(?:izquierda|left)\s*(?P<left>\d+),\s*(?:arriba|top)\s*(?P<top>\d+)\))?",
    re.IGNORECASE,
)

IGNORED_SCENE_SOURCES = {
    "(null)",
    "null",
    "login",
    "characterselect",
    "charactercreation",
    "mainmenu",
    "splash",
}
RE_ACT_LABEL = re.compile(r"^(Act\s+\d+|Interlude.*)$", re.IGNORECASE)


def detect_default_client_txt() -> str:
    """Busca automáticamente Client.txt de Path of Exile 2 en rutas estándar de Windows."""
    drives = ["C", "D", "E", "F", "G"]
    rel_paths = [
        r"Program Files (x86)\Steam\steamapps\common\Path of Exile 2\logs\Client.txt",
        r"SteamLibrary\steamapps\common\Path of Exile 2\logs\Client.txt",
        r"Steam\steamapps\common\Path of Exile 2\logs\Client.txt",
        r"Games\Steam\steamapps\common\Path of Exile 2\logs\Client.txt",
        r"Program Files (x86)\Grinding Gear Games\Path of Exile 2\logs\Client.txt",
        r"Grinding Gear Games\Path of Exile 2\logs\Client.txt",
    ]
    for d in drives:
        for rel in rel_paths:
            candidate = f"{d}:\\{rel}"
            if os.path.isfile(candidate):
                return candidate
    return r"C:\Program Files (x86)\Steam\steamapps\common\Path of Exile 2\logs\Client.txt"


@dataclass
class LogEvent:
    kind: str  # "level_up", "zone_change", "act_change", "area_level", "passive_allocated", "passive_unallocated", "passive_reward"
    data: dict[str, Any]
    timestamp: str = ""


def _passive_key(entry: dict[str, Any]) -> str:
    """Clave estable para una pasiva: prioriza el ID real del log; el nombre es fallback."""
    return str(entry.get("id", "")).strip().lower() or str(entry.get("name", "")).strip().lower()


def parse_log_line(line: str) -> Optional[LogEvent]:
    """Analiza una línea individual de Client.txt (detectando también susurros de compra de tienda)."""
    if not line:
        return None

    ts_match = RE_TIMESTAMP.match(line)
    ts = ts_match.group("ts") if ts_match else ""

    # Detectar susurro oficial de compra de objeto de tu tienda (EN / ES) antes de filtrar el resto del chat
    if "@From " in line or "@Desde " in line:
        mw = RE_TRADE_WHISPER.search(line) or RE_TRADE_WHISPER_ES.search(line)
        if mw:
            raw_price = mw.group("price").strip()
            # Normalizar coma decimal europea ("1,5 divine" -> "1.5 divine") antes de quitar separador de miles
            norm_price = re.sub(r"(\d),(\d{1,2})\b", r"\1.\2", raw_price).replace(",", "")
            return LogEvent(
                kind="trade_whisper",
                timestamp=ts,
                data={
                    "buyer": mw.group("buyer").strip(),
                    "item": mw.group("item").strip(),
                    "price": norm_price,
                    "tab": (mw.group("tab") or "").strip(),
                    "left": mw.group("left") or "",
                    "top": mw.group("top") or "",
                },
            )
        return None

    # Ignorar canales de chat (@To, @Para, #Global, $Trade, %Party, &Guild)
    if any(tok in line for tok in ("@To ", "@Para ", "] #", "] $", "] %", "] &")):
        return None

    # Filtro rápido de subcadenas antes de ejecutar ~19 regexes sobre líneas irrelevantes de Client.txt
    if not any(
        tok in line
        for tok in (
            "level", "Level", "nivel", "Nivel", "alcanzado",
            "entered", "entrado", "LOADING SCREEN", "LoadingScreen", "SCENE", "Scene",
            "Generating", "Generando",
            "allocated", "asignado", "desasignado",
            "Passive Skill", "slain", "asesinado", "muerto",
            "joined the area", "left the area", "unido al", "abandonado",
            "Closing game",
        )
    ):
        return None

    m = RE_LEVEL_UP_EN.search(line) or RE_LEVEL_UP_ES.search(line)
    if m:
        return LogEvent(
            kind="level_up",
            timestamp=ts,
            data={
                "character": m.group("name").strip(),
                "ascendancy": m.group("asc").strip(),
                "level": int(m.group("level")),
            },
        )

    m = RE_LOADING_SCREEN.search(line)
    if m:
        zone = m.group("zone").strip()
        if zone.lower() not in IGNORED_SCENE_SOURCES and not RE_ACT_LABEL.match(zone):
            return LogEvent(kind="zone_change", timestamp=ts, data={"zone": zone})

    m = RE_ENTERED_EN.search(line) or RE_ENTERED_ES.search(line)
    if m:
        zone = m.group("zone").strip()
        return LogEvent(kind="zone_change", timestamp=ts, data={"zone": zone})

    m = RE_SCENE_SOURCE.search(line)
    if m:
        src = m.group("source").strip()
        if src.lower() in IGNORED_SCENE_SOURCES:
            return None
        if RE_ACT_LABEL.match(src):
            return LogEvent(kind="act_change", timestamp=ts, data={"act": src})
        return LogEvent(kind="zone_change", timestamp=ts, data={"zone": src})

    m = RE_AREA_GEN.search(line)
    if m:
        code = m.group("code")
        alvl = int(m.group("alvl"))
        act_guess = ""
        if code.startswith("G1_"):
            act_guess = "Act 1"
        elif code.startswith("G2_"):
            act_guess = "Act 2"
        elif code.startswith("G3_"):
            act_guess = "Act 3"
        elif code.startswith("G4_"):
            act_guess = "Act 4"
        return LogEvent(
            kind="area_level",
            timestamp=ts,
            data={"area_level": alvl, "area_code": code, "act": act_guess},
        )

    # Importante: verificar desasignaciones ANTES que asignaciones.
    # "unallocated" contiene "allocated" y un regex defensivo podria clasificarlo como alta.
    m = (
        RE_PASSIVE_UNALLOC.search(line)
        or RE_PASSIVE_UNALLOC_ALT.search(line)
        or RE_PASSIVE_UNALLOC_ES.search(line)
    )
    if m:
        return LogEvent(
            kind="passive_unallocated",
            timestamp=ts,
            data={"id": m.group("id").strip(), "name": m.group("name").strip()},
        )

    m = RE_PASSIVE_ALLOC.search(line) or RE_PASSIVE_ALLOC_ALT.search(line) or RE_PASSIVE_ALLOC_ES.search(line)
    if m:
        return LogEvent(
            kind="passive_allocated",
            timestamp=ts,
            data={"id": m.group("id").strip(), "name": m.group("name").strip()},
        )

    m = RE_PASSIVE_POINTS_REWARD.search(line)
    if m:
        return LogEvent(
            kind="passive_reward",
            timestamp=ts,
            data={
                "points": int(m.group("pts")),
                "weapon_set": bool(m.group("kind")),
            },
        )

    m = RE_OTHER_PLAYER_AREA.search(line)
    if m:
        return LogEvent(
            kind="other_player",
            timestamp=ts,
            data={"character": m.group("name").strip()},
        )

    m = RE_PLAYER_DEATH_EN.search(line) or RE_PLAYER_DEATH_ES.search(line)
    if m:
        return LogEvent(
            kind="player_death",
            timestamp=ts,
            data={"character": m.group("name").strip()},
        )

    if RE_GAME_CLOSING.search(line):
        return LogEvent(kind="game_closed", timestamp=ts, data={})

    return None


def scan_recent_history(
    filepath: str,
    max_bytes: int = 25_000_000,
    ignored_characters: Optional[set[str]] = None,
) -> tuple[dict[str, CharacterState], Optional[str], set[str]]:
    """
    Escanea el final de Client.txt al iniciar la app para detectar automáticamente
    los personajes jugados recientemente, su nivel, última zona, acto y pasivas asignadas.

    Excluye otros jugadores detectados en:
    - '<Nombre> has joined/left the area.'
    - Interlocutores de susurros (@From / @To / @Desde / @Para)
    - La lista persistente ignored_characters
    - Jugadores que solo registraron 1 subida de nivel en ciudad/refugio sin pasivas propias

    El tercer valor son las claves de pasivas desasignadas en el período analizado;
    se usa al fusionar con el historial guardado para no 'resucitar' nodos quitados
    mientras la app estaba cerrada.
    """
    characters: dict[str, CharacterState] = {}
    last_active_name: Optional[str] = None
    unallocated_keys: set[str] = set()

    if not filepath or not os.path.isfile(filepath):
        return characters, last_active_name, unallocated_keys

    try:
        with open(filepath, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            truncated_head = size > max_bytes
            f.seek(max(0, size - max_bytes))
            raw = f.read().decode("utf-8-sig", errors="ignore")
    except OSError:
        return characters, last_active_name, unallocated_keys

    # Primero identificar nombres de otros jugadores (compañeros de party/instancia/susurros/ignorados)
    raw_lines = raw.splitlines()
    if truncated_head and raw_lines:
        raw_lines = raw_lines[1:]
    other_players: set[str] = {str(x).strip().lower() for x in (ignored_characters or set()) if str(x).strip()}
    # Detectar auto-susurros (@To X y @From X con el mismo mensaje) para no bloquear al propio personaje
    to_msgs: set[tuple[str, str]] = set()
    from_msgs: set[tuple[str, str]] = set()
    for line in raw_lines:
        m_wh = RE_WHISPER_PEER.search(line)
        if m_wh and ":" in line:
            peer = m_wh.group("name").strip().lower()
            msg_body = line.split(":", 1)[1].strip().lower()
            if "@To " in line or "@Para " in line:
                to_msgs.add((peer, msg_body))
            elif "@From " in line or "@Desde " in line:
                from_msgs.add((peer, msg_body))
    self_whisper_peers = {p for (p, m) in (to_msgs & from_msgs)}
    for line in raw_lines:
        m_other = RE_OTHER_PLAYER_AREA.search(line)
        if m_other and not any(tok in line for tok in ("@From ", "@To ", "@Desde ", "@Para ", "] #", "] $", "] %", "] &")):
            other_players.add(m_other.group("name").strip().lower())
        m_wh = RE_WHISPER_PEER.search(line)
        if m_wh:
            peer = m_wh.group("name").strip().lower()
            if peer and peer not in self_whisper_peers:
                other_players.add(peer)

    # Estado temporal global en caso de que haya eventos de zona antes/después de un level up
    latest_zone = ""
    latest_act = ""
    latest_area_lvl = 0
    pending_passives: list[dict[str, str]] = []
    # Evidencia para distinguir personajes propios vs extraños en la misma ciudad/party
    ev_level_ups: dict[str, int] = {}
    ev_passive_alloc: set[str] = set()
    ev_combat_lvl: set[str] = set()
    ev_town_only_lvl: dict[str, bool] = {}
    unallocated_by_char: dict[str, set[str]] = {}
    seen_order: list[str] = []

    for line in raw_lines:
        ev = parse_log_line(line)
        if not ev:
            continue

        if ev.kind == "level_up":
            cname = ev.data["character"]
            if cname.lower() in other_players:
                continue
            asc = ev.data["ascendancy"]
            lvl = ev.data["level"]
            ev_level_ups[cname] = ev_level_ups.get(cname, 0) + 1
            in_town_now = (not latest_zone) or _is_town_zone(latest_zone)
            if not in_town_now:
                ev_combat_lvl.add(cname)
                ev_town_only_lvl[cname] = False
            else:
                ev_town_only_lvl.setdefault(cname, True)
            if cname in seen_order:
                seen_order.remove(cname)
            seen_order.append(cname)
            last_active_name = cname
            if cname not in characters:
                characters[cname] = CharacterState(
                    name=cname,
                    class_or_ascendancy=asc,
                    level=lvl,
                    current_zone=latest_zone,
                    current_act=latest_act,
                    area_level=latest_area_lvl,
                )
                if pending_passives and not in_town_now:
                    characters[cname].allocated_passives.extend(pending_passives)
                    ev_passive_alloc.add(cname)
                    pending_passives.clear()
            else:
                st = characters[cname]
                st.class_or_ascendancy = asc or st.class_or_ascendancy
                st.level = max(st.level, lvl)
                if latest_zone:
                    st.current_zone = latest_zone
                if latest_act:
                    st.current_act = latest_act

        elif ev.kind == "zone_change":
            latest_zone = ev.data["zone"]
            if last_active_name and last_active_name in characters:
                characters[last_active_name].current_zone = latest_zone

        elif ev.kind == "act_change":
            latest_act = ev.data["act"]
            if last_active_name and last_active_name in characters:
                characters[last_active_name].current_act = latest_act

        elif ev.kind == "area_level":
            latest_area_lvl = ev.data["area_level"]
            if ev.data.get("act"):
                latest_act = ev.data["act"]
            if last_active_name and last_active_name in characters:
                characters[last_active_name].area_level = latest_area_lvl
                if latest_act:
                    characters[last_active_name].current_act = latest_act

        elif ev.kind in {"passive_allocated", "passive_unallocated"}:
            entry = {
                "id": str(ev.data.get("id", "")).strip(),
                "name": str(ev.data.get("name", "")).strip(),
                "time": ev.timestamp,
            }
            key = _passive_key(entry)
            if not key:
                continue
            owner_key = last_active_name or "__global__"
            char_unalloc = unallocated_by_char.setdefault(owner_key, set())
            if ev.kind == "passive_unallocated":
                char_unalloc.add(key)
            else:
                char_unalloc.discard(key)
            target = (
                characters.get(last_active_name)
                if last_active_name and last_active_name in characters
                else None
            )
            if target is None:
                pending_passives = [e for e in pending_passives if _passive_key(e) != key]
                if ev.kind == "passive_allocated":
                    pending_passives.append(entry)
                continue
            target.allocated_passives = [e for e in (target.allocated_passives or []) if _passive_key(e) != key]
            if ev.kind == "passive_allocated":
                target.allocated_passives.append(entry)
                ev_passive_alloc.add(last_active_name or "")

    # Si ya hay al menos un personaje con evidencia real propia (pasivas, subida en combate o 2+ subidas),
    # descartar candidatos que solo tuvieron 1 subida aislada en ciudad/refugio sin ninguna pasiva.
    strong = {
        cn
        for cn in characters
        if (cn in ev_passive_alloc) or (cn in ev_combat_lvl) or (ev_level_ups.get(cn, 0) >= 2)
    }
    if strong:
        for cn in list(characters.keys()):
            if cn not in strong and ev_town_only_lvl.get(cn, _is_town_zone(characters[cn].current_zone)):
                characters.pop(cn, None)
                if cn in seen_order:
                    seen_order.remove(cn)
        if last_active_name not in characters:
            last_active_name = seen_order[-1] if seen_order else next(iter(characters.keys()), None)

    # Recomponer unallocated_keys solo desde el personaje activo (o sin asignar), evitando que un respec del PJ A borre pasivas del PJ B
    unallocated_keys.clear()
    if last_active_name and last_active_name in unallocated_by_char:
        unallocated_keys |= unallocated_by_char[last_active_name]
    elif "__global__" in unallocated_by_char:
        unallocated_keys |= unallocated_by_char["__global__"]

    # Si no se pudo asociar por personaje activo, asignar al último conocido (mejor que perderlas).
    # Se aplica el mismo orden allocate/unallocate para no resucitar pasivas desasignadas.
    if pending_passives:
        target = None
        if last_active_name and last_active_name in characters:
            target = characters[last_active_name]
        elif characters:
            target = list(characters.values())[-1]
        if target is not None:
            for entry in pending_passives:
                key = _passive_key(entry)
                target.allocated_passives = [e for e in (target.allocated_passives or []) if _passive_key(e) != key]
                target.allocated_passives.append(entry)

    # Limitar historial de pasivas por personaje
    for st in characters.values():
        st.allocated_passives = st.allocated_passives[-500:]

    return characters, last_active_name, unallocated_keys


def filter_unallocated_passives(
    entries: list[dict[str, Any]], unallocated_keys: set[str]
) -> list[dict[str, Any]]:
    """Quita del historial guardado las pasivas que el log marca explícitamente como desasignadas."""
    if not unallocated_keys:
        return list(entries or [])
    return [e for e in (entries or []) if _passive_key(e) not in unallocated_keys]


def scan_log_for_passive_allocations(filepath: str) -> list[dict[str, str]]:
    """
    Escanea TODO el Client.txt y devuelve el estado FINAL de pasivas asignadas.
    Aplica asignaciones y desasignaciones en orden cronológico para no inflar el historial.
    """
    out: list[dict[str, str]] = []
    if not filepath or not os.path.isfile(filepath):
        return out
    try:
        with open(filepath, "r", encoding="utf-8-sig", errors="ignore") as f:
            for line in f:
                ev = parse_log_line(line.strip())
                if not ev or ev.kind not in {"passive_allocated", "passive_unallocated"}:
                    continue
                entry = {
                    "id": str(ev.data.get("id", "")).strip(),
                    "name": str(ev.data.get("name", "")).strip(),
                    "time": ev.timestamp,
                }
                key = _passive_key(entry)
                if not key:
                    continue
                out = [e for e in out if _passive_key(e) != key]
                if ev.kind == "passive_allocated":
                    out.append(entry)
    except OSError:
        return out
    return out[-500:]


class ClientLogTailer:
    """Lector incremental no bloqueante para consultar cada ~400ms desde un QTimer."""

    def __init__(self, filepath: str, on_event: Callable[[LogEvent], None]) -> None:
        self.filepath = filepath
        self.on_event = on_event
        self._offset: int = 0
        self._partial_bytes: bytes = b""
        self.seek_to_end()

    def set_filepath(self, filepath: str) -> None:
        self.filepath = filepath
        self._partial_bytes = b""
        self.seek_to_end()

    def seek_to_end(self) -> None:
        if self.filepath and os.path.isfile(self.filepath):
            try:
                self._offset = os.path.getsize(self.filepath)
            except OSError:
                self._offset = 0
        else:
            self._offset = 0

    def poll(self) -> None:
        if not self.filepath or not os.path.isfile(self.filepath):
            return
        try:
            size = os.path.getsize(self.filepath)
            if size < self._offset:
                # El archivo fue truncado o recreado
                self._offset = 0
                self._partial_bytes = b""
            if size == self._offset:
                return

            with open(self.filepath, "rb") as f:
                f.seek(self._offset)
                chunk = f.read(size - self._offset)
                self._offset = f.tell()

            raw_buf = self._partial_bytes + chunk
            split_idx = max(raw_buf.rfind(b"\n"), raw_buf.rfind(b"\r"))
            if split_idx < 0:
                self._partial_bytes = raw_buf
                return
            complete = raw_buf[: split_idx + 1]
            self._partial_bytes = raw_buf[split_idx + 1 :]
            text = complete.decode("utf-8", errors="ignore").lstrip("\ufeff")
            for ln in text.splitlines():
                ev = parse_log_line(ln.strip())
                if ev:
                    self.on_event(ev)
        except OSError:
            pass


CLIENT_TXT_WARN_MB: float = 200.0


def get_client_txt_size_mb(filepath: str) -> float:
    """Devuelve el tamaño de Client.txt en MB (0.0 si no existe o no es legible)."""
    fp = (filepath or "").strip()
    if not fp:
        return 0.0
    try:
        return max(0.0, os.path.getsize(fp) / (1024.0 * 1024.0))
    except OSError:
        return 0.0


def trim_client_txt_safely(filepath: str, keep_tail_mb: float = 8.0) -> dict[str, Any]:
    """
    Optimiza Client.txt conservando únicamente los últimos `keep_tail_mb` MB sin cortar líneas.
    Debe ejecutarse con Path of Exile 2 cerrado para evitar bloqueos de archivo.
    """
    fp = (filepath or "").strip()
    if not fp or not os.path.isfile(fp):
        return {"ok": False, "error": "Archivo Client.txt no encontrado.", "before_mb": 0.0, "after_mb": 0.0, "saved_mb": 0.0}
    try:
        before_bytes = os.path.getsize(fp)
        before_mb = before_bytes / (1024.0 * 1024.0)
        keep_bytes = max(64 * 1024, int(float(keep_tail_mb) * 1024.0 * 1024.0))
        if before_bytes <= keep_bytes:
            return {
                "ok": True,
                "before_mb": round(before_mb, 2),
                "after_mb": round(before_mb, 2),
                "saved_mb": 0.0,
                "skipped": True,
            }
        with open(fp, "rb") as src:
            src.seek(before_bytes - keep_bytes)
            tail = src.read()
        # Avanzar al primer salto de línea completo para no partir un registro a la mitad
        nl_idx = tail.find(b"\n")
        if nl_idx >= 0 and nl_idx + 1 < len(tail):
            tail = tail[nl_idx + 1 :]
        tmp_path = fp + ".poe2c_trim.tmp"
        with open(tmp_path, "wb") as dst:
            dst.write(tail)
            dst.flush()
        os.replace(tmp_path, fp)
        after_bytes = os.path.getsize(fp)
        after_mb = after_bytes / (1024.0 * 1024.0)
        return {
            "ok": True,
            "before_mb": round(before_mb, 2),
            "after_mb": round(after_mb, 2),
            "saved_mb": round(max(0.0, before_mb - after_mb), 2),
            "skipped": False,
        }
    except OSError as exc:
        try:
            tmp_path = fp + ".poe2c_trim.tmp"
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass
        return {"ok": False, "error": str(exc), "before_mb": 0.0, "after_mb": 0.0, "saved_mb": 0.0}
