"""
Paperdoll visual estilo Mobalytics / PoE 2 por fase de build:
- Arriba: píldoras de cada etapa/acto/nivel (1-21, 22-32, 33-40, 41-Maps, Endgame...).
- Abajo: cuadrícula exacta de ranuras de equipo con arte real, borde por rareza, runas superpuestas,
  número de prioridad y badge ✅ cuando ya tienes la pieza equipada.
- Al pasar el ratón por encima de cualquier ranura: tarjeta flotante comparativa lado a lado
  (Recomendado en esta fase vs Tu equipo actual en Mi Equipo + origen de drop si es Único).
- Al hacer clic: Buscar en Mercado, Abrir en la Forja o Pegar tu pieza equipada.
"""
from __future__ import annotations

from html import escape as _esc
from typing import Any, Callable, Optional

from PySide6.QtCore import QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .crafting_engine import ITEM_BASES, generate_build_crafting_plan
from .icon_manager import IconManager
from .item_evaluator import EQUIPMENT_SLOT_LABELS
from .models import BuildGuide, BuildStage, CharacterState
from .ui_text_utils import _clear_layout
from .uniques_db import format_drop_short, get_unique_db

SLOT_PRIORITIES: dict[str, int] = {
    "weapon": 1,
    "offhand": 2,
    "gloves": 3,
    "helmet": 4,
    "boots": 5,
    "ring1": 6,
    "chest": 7,
    "amulet": 8,
    "ring2": 9,
    "belt": 10,
}

EXTRA_SLOT_LABELS: dict[str, str] = {
    "flask1": "FRASCO DE VIDA",
    "flask2": "FRASCO DE MANÁ",
    "charm1": "CHARM 1",
    "charm2": "CHARM 2",
    "charm3": "CHARM 3",
}


def _slot_key_from_item_class(item_class: str, used_slots: set[str]) -> str:
    ic = (item_class or "").strip().lower()
    if any(k in ic for k in ("dagger", "mace", "sword", "axe", "bow", "crossbow", "wand", "sceptre", "staff", "quarterstaff", "spear", "flail", "talisman", "claw")):
        if "weapon" not in used_slots:
            return "weapon"
        if "offhand" not in used_slots:
            return "offhand"
        return "weapon"
    if any(k in ic for k in ("shield", "buckler", "foci", "focus", "quiver", "targe")):
        return "offhand"
    if "helmet" in ic:
        return "helmet"
    if "body" in ic or "armour" in ic:
        return "chest"
    if "glove" in ic:
        return "gloves"
    if "boot" in ic:
        return "boots"
    if "amulet" in ic:
        return "amulet"
    if "ring" in ic:
        return "ring1" if "ring1" not in used_slots else "ring2"
    if "belt" in ic:
        return "belt"
    if "life flask" in ic:
        return "flask1"
    if "mana flask" in ic:
        return "flask2"
    if "charm" in ic:
        for ck in ("charm1", "charm2", "charm3"):
            if ck not in used_slots:
                return ck
        return "charm1"
    return ""


def _class_for_slot(slot_key: str, base_id: str) -> str:
    b = ITEM_BASES.get(base_id)
    if b:
        return b.item_class
    return {
        "weapon": "Dagger",
        "offhand": "Dagger",
        "helmet": "Helmet",
        "chest": "Body Armour",
        "gloves": "Gloves",
        "boots": "Boots",
        "amulet": "Amulet",
        "ring1": "Ring",
        "ring2": "Ring",
        "belt": "Belt",
        "flask1": "Life Flask",
        "flask2": "Mana Flask",
        "charm1": "Charm",
        "charm2": "Charm",
        "charm3": "Charm",
    }.get(slot_key, "")


def _default_runes_for_slot(slot_key: str) -> list[str]:
    if slot_key in ("weapon", "offhand"):
        return ["Iron Rune"]
    if slot_key == "chest":
        return ["Iron Rune", "Desert Rune", "Glacial Rune"]
    if slot_key in ("helmet", "gloves", "boots"):
        return ["Storm Rune"]
    return []


def build_stage_paperdoll_slots(
    build: Optional[BuildGuide],
    stage: Optional[BuildStage],
) -> dict[str, dict[str, Any]]:
    """Construye las 15 ranuras (10 equipo + 2 frascos + 3 charms) para la fase indicada."""
    slots: dict[str, dict[str, Any]] = {}
    if stage is None:
        return slots

    # 1. Respetar cualquier ranura estructurada capturada directamente desde Mobalytics
    for sk, entry in (stage.recommended_gear or {}).items():
        if isinstance(entry, dict) and (entry.get("name") or entry.get("base_type")):
            norm = dict(entry)
            norm.setdefault("slot", sk)
            norm.setdefault("priority", SLOT_PRIORITIES.get(sk, 0))
            norm.setdefault("rarity", "Rare")
            norm.setdefault("mods", [])
            norm.setdefault("runes", [])
            slots[str(sk)] = norm

    udb = get_unique_db()
    used_unique_slots: set[str] = {k for k, v in slots.items() if str(v.get("rarity") or "").lower() == "unique"}

    # 2. Ubicar los Únicos Naranjas reales de la etapa (o de la build si esta etapa no lista)
    stage_uniques = list(stage.unique_items or [])
    if not stage_uniques and build is not None:
        stage_uniques = build.all_unique_items()
    for uname in stage_uniques:
        info = udb.lookup(uname)
        if not info:
            continue
        sk = _slot_key_from_item_class(info.item_class, used_unique_slots)
        if not sk or sk in used_unique_slots:
            continue
        # No pisar una ranura ya capturada de Mobalytics como Único
        if sk in slots and str(slots[sk].get("rarity") or "").lower() == "unique":
            continue
        used_unique_slots.add(sk)
        slots[sk] = {
            "slot": sk,
            "name": info.name,
            "base_type": info.base_type,
            "item_class": info.item_class,
            "rarity": "Unique",
            "priority": SLOT_PRIORITIES.get(sk, 0),
            "runes": _default_runes_for_slot(sk),
            "mods": list(info.summary_mods[:4]),
            "drop_source": info.drop_source,
            "drop_location": info.drop_location,
            "boss_exclusive": info.boss_exclusive,
            "chanceable": info.chanceable,
            "drop_short": format_drop_short(info),
        }

    # 3. Rellenar ranuras raras faltantes usando el plan de crafteo real de la build
    gear_notes = [str(g).strip() for g in (stage.gear_notes or []) if str(g).strip()]
    for sk in ("weapon", "offhand", "helmet", "chest", "gloves", "boots", "amulet", "ring1", "ring2", "belt"):
        if sk in slots:
            continue
        plan_slot = {"ring1": "ring", "ring2": "ring", "belt": "ring", "gloves": "helmet", "offhand": "weapon"}.get(sk, sk)
        plan = generate_build_crafting_plan(build, plan_slot)
        base_obj = ITEM_BASES.get(plan.recommended_base_id)
        if sk == "gloves":
            base_name = "Gauze Wraps"
            item_cls = "Gloves"
        elif sk == "belt":
            base_name = "Heavy Belt"
            item_cls = "Belt"
        else:
            base_name = base_obj.name if base_obj else sk.title()
            item_cls = _class_for_slot(sk, plan.recommended_base_id)
        mods = [m for m in ((plan.target_prefixes or [])[:2] + (plan.target_suffixes or [])[:2]) if m]
        if not mods and gear_notes:
            mods = gear_notes[:3]
        runes_rec = list(plan.recommended_runes or [])[:3] or _default_runes_for_slot(sk)
        slots[sk] = {
            "slot": sk,
            "name": f"{EQUIPMENT_SLOT_LABELS.get(sk, sk.upper()).title()} Recomendado",
            "base_type": base_name,
            "item_class": item_cls,
            "rarity": "Rare",
            "priority": SLOT_PRIORITIES.get(sk, 0),
            "runes": runes_rec,
            "mods": mods[:4],
            "drop_source": "Drop / Crafteo / Mercado",
            "drop_location": f"Base recomendada: {base_name} (iLvl ≥ {plan.recommended_ilvl})",
            "boss_exclusive": False,
            "chanceable": False,
            "drop_short": f"🛠️ Craft / Trade · {base_name}",
        }

    # 4. Frascos y Charms estándar recomendados de PoE 2
    defaults_extra = {
        "flask1": {"slot": "flask1", "name": "Ultimate Life Flask", "base_type": "Ultimate Life Flask", "item_class": "Life Flask", "rarity": "Magic", "priority": 0, "runes": [], "mods": ["Instant Recovery on Low Life", "Increased Recovery / Charges"]},
        "flask2": {"slot": "flask2", "name": "Ultimate Mana Flask", "base_type": "Ultimate Mana Flask", "item_class": "Mana Flask", "rarity": "Magic", "priority": 0, "runes": [], "mods": ["Increased Mana Recovery", "Reduced Charges per use"]},
        "charm1": {"slot": "charm1", "name": "Thawing Charm", "base_type": "Thawing Charm", "item_class": "Charm", "rarity": "Magic", "priority": 0, "runes": [], "mods": ["Inmunidad breve al Congelamiento"]},
        "charm2": {"slot": "charm2", "name": "Stone Charm", "base_type": "Stone Charm", "item_class": "Charm", "rarity": "Magic", "priority": 0, "runes": [], "mods": ["Inmunidad breve al Aturdimiento"]},
        "charm3": {"slot": "charm3", "name": "Staunching Charm", "base_type": "Staunching Charm", "item_class": "Charm", "rarity": "Magic", "priority": 0, "runes": [], "mods": ["Elimina Sangrado al activarse"]},
    }
    for ek, ev in defaults_extra.items():
        if ek not in slots:
            slots[ek] = ev
    return slots


from .ui_common_widgets import rarity_colors as _shared_rarity_colors


def _rarity_colors(rarity: str) -> tuple[str, str, str]:
    brd, bg, txt = _shared_rarity_colors(rarity, corrupted=False)
    return (brd, txt, bg)


def _build_equipped_summary_html(slot_key: str, equipped_entry: Optional[dict[str, Any]]) -> str:
    if not equipped_entry:
        return (
            "<div style='color:#6b7280;font-style:italic;font-size:11px;margin-top:4px;'>"
            "Sin pieza fijada en esta ranura.<br><br>"
            "Usa <b>🎯 Escanear Mi Equipo (Ctrl+C)</b> o clic derecho → <b>Pegar mi pieza aquí</b>."
            "</div>"
        )
    nm = str(equipped_entry.get("name") or equipped_entry.get("base_type") or "?")
    bt = str(equipped_entry.get("base_type") or "")
    sc = float(equipped_entry.get("score", 0.0) or 0.0)
    sc_col = "#4ade80" if sc >= 70 else ("#fbbf24" if sc >= 45 else "#f87171")
    lines = [
        f"<b style='color:#f3ede0;font-size:12px;'>{_esc(nm)}</b>",
        f"<span style='color:#a9a192;font-size:10.5px;'>{_esc(bt)}</span>",
        f"<span style='color:{sc_col};font-weight:800;font-size:11px;'>Score Build: {sc:.0f}/100</span>",
    ]
    dps = float(equipped_entry.get("total_dps", 0) or 0)
    if dps > 0:
        lines.append(f"<span style='color:#fde68a;font-size:10.5px;'>• DPS Total: {dps:.1f}</span>")
    for lbl, k in (("Armour", "armour"), ("Evasion", "evasion"), ("ES", "energy_shield")):
        v = int(round(float(equipped_entry.get(k, 0) or 0)))
        if v > 0:
            lines.append(f"<span style='color:#cbd5e1;font-size:10.5px;'>• {lbl}: {v}</span>")
    st = dict(equipped_entry.get("stats") or {})
    stat_labels = [
        ("life", "life_total", "+{} Vida"),
        ("spirit", "", "+{} Spirit"),
        ("move_speed", "move_speed_pct", "+{}% Vel. Mov."),
        ("fire_res", "", "+{}% Res. Fuego"),
        ("cold_res", "", "+{}% Res. Frío"),
        ("lightning_res", "", "+{}% Res. Rayo"),
        ("all_ele_res", "", "+{}% All Ele Res"),
        ("chaos_res", "", "+{}% Res. Caos"),
        ("melee_gem_levels", "", "+{} Nv. Melee"),
        ("spell_gem_levels", "", "+{} Nv. Spell"),
    ]
    for k1, k2, fmt in stat_labels:
        raw = st.get(k1, st.get(k2, 0) if k2 else 0)
        try:
            v = int(round(float(raw or 0)))
        except (TypeError, ValueError):
            v = 0
        if v > 0:
            lines.append(f"<span style='color:#93c5fd;font-size:10.5px;'>• {fmt.format(v)}</span>")
    return "<br>".join(lines)


class _PaperdollHoverTooltip(QFrame):
    """Tarjeta flotante estilo PoE 2 / Mobalytics: Recomendado vs Tu Equipo lado a lado."""

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.ToolTip
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setStyleSheet(
            """
            QFrame#PDTooltip {
                background-color: rgba(12, 14, 20, 248);
                border: 1.5px solid #c89b3c;
                border-radius: 10px;
            }
            QLabel { background: transparent; border: none; color: #ece5d8; font-family: "Segoe UI", sans-serif; }
            """
        )
        self.setObjectName("PDTooltip")
        self.setFixedWidth(540)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(14)

        self.lbl_left = QLabel("")
        self.lbl_left.setWordWrap(True)
        self.lbl_left.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_left.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        lay.addWidget(self.lbl_left, 1)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.VLine)
        sep.setStyleSheet("color: #3a3326; background: #3a3326; max-width: 1px;")
        lay.addWidget(sep)

        self.lbl_right = QLabel("")
        self.lbl_right.setWordWrap(True)
        self.lbl_right.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_right.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        lay.addWidget(self.lbl_right, 1)

    def show_for_slot(
        self,
        slot_key: str,
        rec: dict[str, Any],
        equipped_entry: Optional[dict[str, Any]],
        global_pos: QPoint,
    ) -> None:
        slot_lbl = EQUIPMENT_SLOT_LABELS.get(slot_key) or EXTRA_SLOT_LABELS.get(slot_key, slot_key.upper())
        _brd, name_col, _bg = _rarity_colors(str(rec.get("rarity") or "Rare"))
        nm = str(rec.get("name") or rec.get("base_type") or slot_lbl)
        bt = str(rec.get("base_type") or "")
        prio = int(rec.get("priority") or 0)
        prio_txt = f" · Prioridad #{prio}" if prio > 0 else ""

        left_parts = [
            f"<span style='color:#d9a05b;font-size:10px;font-weight:800;'>RECOMENDADO — {_esc(slot_lbl)}{prio_txt}</span>",
            f"<b style='color:{name_col};font-size:13px;'>{_esc(nm)}</b>",
        ]
        if bt and bt.lower() != nm.lower():
            left_parts.append(f"<span style='color:#a9a192;font-size:10.5px;'>{_esc(bt)}</span>")
        runes = list(rec.get("runes") or [])
        if runes:
            left_parts.append(f"<span style='color:#67e8f9;font-size:10px;'>💠 Engarces: {_esc(', '.join(runes))}</span>")
        mods = list(rec.get("mods") or [])
        if mods:
            left_parts.append("<span style='color:#d6cfc2;font-size:10.5px;'>" + "<br>".join(f"• {_esc(m)}" for m in mods[:4]) + "</span>")
        drop_short = str(rec.get("drop_short") or "")
        drop_loc = str(rec.get("drop_location") or "")
        if drop_short:
            dc = "#fde68a" if rec.get("boss_exclusive") else "#7ee0ec"
            extra = f"<br><span style='color:#cfc6b6;font-size:10px;'>📍 {_esc(drop_loc)}</span>" if (drop_loc and rec.get("boss_exclusive")) else ""
            left_parts.append(f"<span style='color:{dc};font-size:10.5px;font-weight:700;'>{_esc(drop_short)}</span>{extra}")
        left_parts.append("<span style='color:#8c8478;font-size:9.5px;'><i>Clic para Mercado / Forja / Pegar tu pieza</i></span>")

        self.lbl_left.setText("<br>".join(left_parts))
        self.lbl_right.setText(
            f"<span style='color:#6ee7b7;font-size:10px;font-weight:800;'>TU EQUIPO ACTUAL ({_esc(slot_lbl)})</span><br>"
            + _build_equipped_summary_html(slot_key, equipped_entry)
        )
        self.adjustSize()

        # Colocar inteligentemente sin salirse del monitor
        screen = QGuiApplication.screenAt(global_pos) or QGuiApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else QRectF(0, 0, 1920, 1080).toRect()
        x = global_pos.x() + 18
        y = global_pos.y() + 12
        if x + self.width() > geo.right() - 8:
            x = max(geo.left() + 8, global_pos.x() - self.width() - 18)
        if y + self.height() > geo.bottom() - 8:
            y = max(geo.top() + 8, geo.bottom() - self.height() - 8)
        self.move(x, y)
        self.show()


class _PaperdollSlotTile(QFrame):
    """Ranura visual con arte real de PoE 2, runas superpuestas, badge de prioridad y hover."""

    def __init__(
        self,
        slot_key: str,
        width: int,
        height: int,
        icon_mgr: Optional[IconManager],
        tooltip_win: _PaperdollHoverTooltip,
        on_action: Callable[[str, str, dict[str, Any]], None],
    ) -> None:
        super().__init__()
        self.slot_key = slot_key
        self.icon_mgr = icon_mgr
        self.tooltip_win = tooltip_win
        self.on_action = on_action
        self._rec: dict[str, Any] = {}
        self._equipped: Optional[dict[str, Any]] = None
        self._art_pm: Optional[QPixmap] = None
        self.setFixedSize(width, height)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))

    def set_data(self, rec: dict[str, Any], equipped: Optional[dict[str, Any]]) -> None:
        self._rec = dict(rec or {})
        self._equipped = dict(equipped) if equipped else None
        self._art_pm = self._resolve_pixmap()
        self.update()

    def _resolve_pixmap(self) -> Optional[QPixmap]:
        # Evitar coincidencias difusas (ej. 'charm' -> 'Charmed Shoes') en frascos/charms
        if self.slot_key.startswith("flask") or self.slot_key.startswith("charm"):
            return None
        if self.icon_mgr is None:
            return None
        rarity = str(self._rec.get("rarity") or "Rare").lower()
        nm = str(self._rec.get("name") or "")
        bt = str(self._rec.get("base_type") or "")
        ic = str(self._rec.get("item_class") or "")
        mw = max(24, self.width() - 14)
        mh = max(24, self.height() - 14)
        if rarity.startswith("uniq") and nm:
            pm = self.icon_mgr.get_unique_pixmap(nm, size=min(mw, mh))
            if pm is not None and not pm.isNull():
                return pm
        if bt:
            pm = self.icon_mgr.get_base_item_pixmap(bt, item_class=ic, max_w=mw, max_h=mh)
            if pm is not None and not pm.isNull():
                return pm
        return None

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)

        brd_hex, _name_hex, bg_hex = _rarity_colors(str(self._rec.get("rarity") or "Rare"))
        is_eq = self._equipped is not None
        exact_unique = (
            is_eq
            and str(self._rec.get("rarity") or "").lower().startswith("uniq")
            and str(self._rec.get("name") or "").lower() in str(self._equipped.get("name") or "").lower()
        )
        if exact_unique:
            brd_hex = "#34d399"

        rect = QRectF(1, 1, self.width() - 2, self.height() - 2)
        p.setBrush(QColor(bg_hex))
        p.setPen(QPen(QColor(brd_hex), 2.0 if exact_unique else 1.4))
        p.drawRoundedRect(rect, 7, 7)

        # Arte real del objeto o silueta ARPG limpia para Frascos / Charms / Guantes
        if self._art_pm is not None and not self._art_pm.isNull():
            x = (self.width() - self._art_pm.width()) // 2
            y = (self.height() - self._art_pm.height()) // 2
            p.drawPixmap(x, y, self._art_pm)
        elif self.slot_key.startswith("flask"):
            is_life = self.slot_key == "flask1"
            fill_c = QColor("#b91c1c" if is_life else "#1d4ed8")
            rim_c = QColor("#fca5a5" if is_life else "#93c5fd")
            cx = self.width() / 2.0
            # Cuello del frasco
            p.setBrush(QColor("#2c251c"))
            p.setPen(QPen(QColor("#d4a44a"), 1.2))
            p.drawRoundedRect(QRectF(cx - 6, 8, 12, 8), 2, 2)
            # Cuerpo de cristal con líquido
            body = QRectF(cx - 12, 16, 24, self.height() - 26)
            p.setBrush(QColor("#14151c"))
            p.setPen(QPen(rim_c, 1.4))
            p.drawRoundedRect(body, 6, 6)
            liq = QRectF(cx - 10, 26, 20, self.height() - 38)
            p.setBrush(fill_c)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(liq, 4, 4)
        elif self.slot_key.startswith("charm"):
            ccol = {"charm1": ("#0284c7", "#7dd3fc", "❄"), "charm2": ("#92400e", "#fcd34d", "⛨"), "charm3": ("#991b1b", "#fca5a5", "✚")}.get(self.slot_key, ("#57534e", "#e7e5e4", "✦"))
            cx, cy = self.width() / 2.0, self.height() / 2.0
            r = min(self.width(), self.height()) * 0.30
            p.setBrush(QColor(ccol[0]))
            p.setPen(QPen(QColor(ccol[1]), 1.6))
            p.drawEllipse(QRectF(cx - r, cy - r, r * 2, r * 2))
            p.setPen(QColor("#ffffff"))
            fnt = p.font()
            fnt.setPointSize(max(9, int(r * 0.95)))
            fnt.setBold(True)
            p.setFont(fnt)
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, ccol[2])
        else:
            p.setPen(QColor("#d9a05b"))
            lbl = {"gloves": "🧤", "belt": "Belt"}.get(self.slot_key, (self._rec.get("name") or self.slot_key)[:6])
            fnt = p.font()
            fnt.setPointSize(16 if self.slot_key == "gloves" else 9)
            p.setFont(fnt)
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, lbl)

        # Runas / sockets superpuestas estilo Mobalytics
        runes = list(self._rec.get("runes") or [])[:3]
        if runes:
            r_sz = 14 if self.width() >= 76 else 11
            gap = 4
            cx_start = self.width() / 2.0 - ((len(runes) * r_sz + (len(runes) - 1) * gap) / 2.0)
            cy = self.height() * 0.48 - r_sz / 2.0
            for i in range(len(runes)):
                rx = cx_start + i * (r_sz + gap)
                p.setBrush(QColor("#0d2238"))
                p.setPen(QPen(QColor("#67e8f9"), 1.6))
                p.drawEllipse(QRectF(rx, cy, r_sz, r_sz))
                p.setBrush(QColor("#bae6fd"))
                p.setPen(Qt.PenStyle.NoPen)
                d = r_sz * 0.36
                p.drawEllipse(QRectF(rx + (r_sz - d) / 2, cy + (r_sz - d) / 2, d, d))

        # Badge de estado en esquina superior izquierda si tienes pieza equipada
        if is_eq:
            badge_bg = "#14532d" if exact_unique else "#1e3a5f"
            badge_fg = "#4ade80" if exact_unique else "#93c5fd"
            p.setBrush(QColor(badge_bg))
            p.setPen(QPen(QColor(badge_fg), 1.0))
            p.drawRoundedRect(QRectF(4, 4, 17, 15), 4, 4)
            p.setPen(QColor("#ffffff"))
            fnt = p.font()
            fnt.setPointSize(7)
            fnt.setBold(True)
            p.setFont(fnt)
            p.drawText(QRectF(4, 4, 17, 15), Qt.AlignmentFlag.AlignCenter, "✓")

        # Badge numérico de prioridad estilo Mobalytics (esquina inferior derecha)
        prio = int(self._rec.get("priority") or 0)
        if prio > 0:
            pw, ph = 18, 15
            px, py = self.width() - pw - 3, self.height() - ph - 3
            p.setBrush(QColor("#141418"))
            p.setPen(QPen(QColor("#c89b3c"), 1.0))
            p.drawRoundedRect(QRectF(px, py, pw, ph), 4, 4)
            p.setPen(QColor("#ffd98a"))
            fnt = p.font()
            fnt.setPointSize(7)
            fnt.setBold(True)
            p.setFont(fnt)
            p.drawText(QRectF(px, py, pw, ph), Qt.AlignmentFlag.AlignCenter, str(prio))

        p.end()

    def enterEvent(self, event) -> None:
        self.tooltip_win.show_for_slot(
            self.slot_key, self._rec, self._equipped, QCursor.pos()
        )
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.tooltip_win.hide()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        self.tooltip_win.hide()
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            menu = QMenu(self)
            a_mkt = menu.addAction("🔍 Buscar en Mercado")
            a_mkt.triggered.connect(lambda: self.on_action("market", self.slot_key, self._rec))
            if str(self._rec.get("rarity") or "").lower().startswith("uniq"):
                a_hunt = menu.addAction("🎯 Cómo conseguir / Probabilidades")
                a_hunt.triggered.connect(lambda: self.on_action("unique_guide", self.slot_key, self._rec))
            if self.slot_key in EQUIPMENT_SLOT_LABELS:
                a_perf = menu.addAction("✨ Guía para armar este ítem")
                a_perf.triggered.connect(lambda: self.on_action("perfect_craft", self.slot_key, self._rec))
                a_forge = menu.addAction("⚒️ Abrir en la Forja")
                a_forge.triggered.connect(lambda: self.on_action("forge", self.slot_key, self._rec))
                a_paste = menu.addAction("📋 Pegar mi pieza aquí (Ctrl+C)")
                a_paste.triggered.connect(lambda: self.on_action("paste", self.slot_key, self._rec))
            menu.exec(QCursor.pos())


class BuildGearPaperdollWidget(QWidget):
    """Diagrama visual Mobalytics/PoE 2 con píldoras de fase arriba y ranuras con hover abajo."""

    def __init__(
        self,
        icon_mgr: Optional[IconManager] = None,
        compact: bool = False,
        show_stage_bar: bool = True,
        on_select_stage: Optional[Callable[[str], None]] = None,
        on_search_slot: Optional[Callable[[str, dict[str, Any]], None]] = None,
        on_open_slot_in_forge: Optional[Callable[[str, Optional[dict]], None]] = None,
        on_craft_perfect_slot: Optional[Callable[[str, dict[str, Any]], None]] = None,
        on_paste_my_slot: Optional[Callable[[str], None]] = None,
        on_open_unique_guide: Optional[Callable[[str], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.icon_mgr = icon_mgr
        self.compact = compact
        self.show_stage_bar = show_stage_bar
        self.on_select_stage = on_select_stage
        self.on_search_slot = on_search_slot
        self.on_open_slot_in_forge = on_open_slot_in_forge
        self.on_craft_perfect_slot = on_craft_perfect_slot
        self.on_paste_my_slot = on_paste_my_slot
        self.on_open_unique_guide = on_open_unique_guide

        self._tooltip_win = _PaperdollHoverTooltip()
        self.destroyed.connect(lambda *_: self._cleanup_tooltip())
        self._tiles: dict[str, _PaperdollSlotTile] = {}
        self._last_char: Optional[CharacterState] = None
        self._last_build: Optional[BuildGuide] = None
        self._last_stage: Optional[BuildStage] = None
        self._build_ui()

    def _cleanup_tooltip(self) -> None:
        tw = getattr(self, "_tooltip_win", None)
        if tw is not None:
            try:
                tw.hide()
                tw.close()
                tw.deleteLater()
            except Exception:
                pass
            self._tooltip_win = None

    def hideEvent(self, event) -> None:
        tw = getattr(self, "_tooltip_win", None)
        if tw is not None:
            try:
                tw.hide()
            except Exception:
                pass
        super().hideEvent(event)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(6 if self.compact else 8)

        # Barra de fases (1-21, 22-32, 33-40, 41-Maps, Min/Max...) estilo Mobalytics
        if self.show_stage_bar:
            self.stage_pills_lay = QHBoxLayout()
            self.stage_pills_lay.setSpacing(5)
            root.addLayout(self.stage_pills_lay)

        canvas = QFrame()
        canvas.setStyleSheet(".QFrame { background:#11121a; border:1px solid #352f24; border-radius:10px; }")
        c_lay = QVBoxLayout(canvas)
        c_lay.setContentsMargins(10, 8, 10, 10)
        c_lay.setSpacing(6)

        hdr = QHBoxLayout()
        self.lbl_phase_caption = QLabel(
            "<span style='color:#d9a05b;font-size:10.5px;font-weight:800;'>🧩 EQUIPO RECOMENDADO POR FASE</span>"
            " <span style='color:#9c9488;font-size:10px;'>(pasa el ratón para comparar vs tu equipo · clic para Mercado/Forja)</span>"
        )
        self.lbl_phase_caption.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_phase_caption.setStyleSheet("border:none; background:transparent;")
        hdr.addWidget(self.lbl_phase_caption, 1)
        c_lay.addLayout(hdr)

        # Escala compacta (Overlay 800×560) vs normal (Dashboard 1280×840)
        s = 0.78 if self.compact else 1.0
        def _sz(w: int, h: int) -> tuple[int, int]:
            return (int(round(w * s)), int(round(h * s)))

        grid_wrap = QHBoxLayout()
        grid_wrap.addStretch(1)
        grid = QGridLayout()
        grid.setHorizontalSpacing(7 if self.compact else 10)
        grid.setVerticalSpacing(6 if self.compact else 8)

        layout_spec = [
            ("weapon", 0, 0, 2, 1, *_sz(106, 168)),
            ("helmet", 0, 2, 1, 1, *_sz(94, 82)),
            ("offhand", 0, 4, 2, 1, *_sz(106, 168)),
            ("ring1", 1, 1, 1, 1, *_sz(56, 56)),
            ("chest", 1, 2, 2, 1, *_sz(102, 142)),
            ("amulet", 1, 3, 1, 1, *_sz(56, 56)),
            ("gloves", 2, 0, 1, 1, *_sz(90, 82)),
            ("ring2", 2, 3, 1, 1, *_sz(56, 56)),
            ("boots", 2, 4, 1, 1, *_sz(90, 82)),
            ("belt", 3, 2, 1, 1, *_sz(102, 48)),
        ]
        for sk, r, c, rs, cs, w, h in layout_spec:
            tile = _PaperdollSlotTile(sk, w, h, self.icon_mgr, self._tooltip_win, self._on_tile_action)
            self._tiles[sk] = tile
            grid.addWidget(tile, r, c, rs, cs, Qt.AlignmentFlag.AlignCenter)

        grid_wrap.addLayout(grid)
        grid_wrap.addStretch(1)
        c_lay.addLayout(grid_wrap)

        # Fila inferior: Frasco de Vida · Charm 1 · Charm 2 · Charm 3 · Frasco de Maná
        bot_row = QHBoxLayout()
        bot_row.setSpacing(6 if self.compact else 8)
        bot_row.addStretch(1)
        for sk, w, h in (
            ("flask1", *_sz(54, 80)),
            ("charm1", *_sz(52, 52)),
            ("charm2", *_sz(52, 52)),
            ("charm3", *_sz(52, 52)),
            ("flask2", *_sz(54, 80)),
        ):
            tile = _PaperdollSlotTile(sk, w, h, self.icon_mgr, self._tooltip_win, self._on_tile_action)
            self._tiles[sk] = tile
            bot_row.addWidget(tile, 0, Qt.AlignmentFlag.AlignVCenter)
        bot_row.addStretch(1)
        c_lay.addLayout(bot_row)

        root.addWidget(canvas)

    def _on_tile_action(self, action: str, slot_key: str, rec: dict[str, Any]) -> None:
        if action == "market" and self.on_search_slot:
            self.on_search_slot(slot_key, rec)
        elif action == "unique_guide" and self.on_open_unique_guide:
            nm = str(rec.get("name") or "").strip()
            if nm:
                self.on_open_unique_guide(nm)
        elif action == "perfect_craft" and self.on_craft_perfect_slot:
            self.on_craft_perfect_slot(slot_key, rec)
        elif action == "forge" and self.on_open_slot_in_forge:
            eq = (self._last_char.equipped_items or {}).get(slot_key) if self._last_char else None
            self.on_open_slot_in_forge(slot_key, eq)
        elif action == "paste" and self.on_paste_my_slot:
            self.on_paste_my_slot(slot_key)

    def update_state(
        self,
        char: Optional[CharacterState],
        build: Optional[BuildGuide],
        stage: Optional[BuildStage],
    ) -> None:
        self._last_char = char
        self._last_build = build
        self._last_stage = stage

        if self.show_stage_bar and hasattr(self, "stage_pills_lay"):
            _clear_layout(self.stage_pills_lay)
            if build and build.stages:
                for st in build.stages:
                    short = st.name if len(st.name) <= 22 else st.name[:21] + "…"
                    btn = QPushButton(f"📘 {short} ({st.min_level}-{st.max_level})".replace("&", "&&"))
                    btn.setCheckable(True)
                    btn.setChecked(stage is not None and st.id == stage.id)
                    btn.setStyleSheet(
                        "QPushButton { font-size:10.5px; padding:3px 8px; border-radius:6px; }"
                        "QPushButton:checked { background:#4a3519; color:#ffd98a; border:1px solid #d49b3c; }"
                    )
                    btn.clicked.connect(
                        lambda _=False, sid=st.id: self.on_select_stage(sid)
                        if self.on_select_stage
                        else None
                    )
                    self.stage_pills_lay.addWidget(btn)
                self.stage_pills_lay.addStretch(1)

        if stage:
            self.lbl_phase_caption.setText(
                f"<span style='color:#d9a05b;font-size:10.5px;font-weight:800;'>🧩 {_esc(stage.name)} (Nv.{stage.min_level}–{stage.max_level})</span>"
                " <span style='color:#9c9488;font-size:10px;'>· Pasa el ratón para comparar vs tu equipo</span>"
            )

        rec_slots = build_stage_paperdoll_slots(build, stage)
        equipped_map = dict(char.equipped_items or {}) if char else {}
        for sk, tile in self._tiles.items():
            tile.set_data(rec_slots.get(sk) or {"slot": sk, "name": sk, "rarity": "Rare"}, equipped_map.get(sk))
