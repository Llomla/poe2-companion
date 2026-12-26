"""
Pestaña interactiva avanzada de Crafteo, Reforjas (3→1), Desguace y Guía por Build para Path of Exile 2:
- Imágenes oficiales reales de PoE 2 (poe2db.tw) para orbes, esencias, omens, runas, catalysts,
  emociones destiladas y bases de armas/armaduras (con respaldo vectorial offline instantáneo).
- Visor de arte del ítem con engarces y runas superpuestos como en el inventario del juego.
- Cursor del orbe (clic derecho agarra el material, clic izquierdo aplica sobre el ítem, Esc suelta).
- Guía personalizada 'Cómo Craftear para mi Build' por ranura y presupuesto + badges en vivo.
- Inspector de Mods Posibles por Tier/iLvl, Instill (Delirium) en Amuletos, Simulador ×50 y enlace a Mercado.
"""
from __future__ import annotations

from datetime import datetime
from html import escape as _esc
from typing import Any, Callable, Optional
from uuid import uuid4

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .crafting_engine import (
    CRAFTING_MATERIALS,
    GUIDED_RECIPES,
    ITEM_BASES,
    RUNE_EFFECTS,
    BuildCraftingPlan,
    CraftedItem,
    CraftingMaterial,
    ParsedCraftTarget,
    PerfectItemCraftPlan,
    analyze_waystone_danger,
    apply_amulet_instill,
    apply_material,
    build_market_query_from_crafted,
    compare_crafted_items,
    from_detailed_item,
    from_equipped_entry,
    generate_build_crafting_plan,
    generate_perfect_item_craft_plan,
    generate_random_rare_item,
    get_available_mods_for_base,
    get_whittling_target_index,
    new_base_item,
    parse_item_for_perfect_craft,
    reforge_three_to_one,
    salvage_item_preview,
    simulate_crafting_trials,
    to_clipboard_text,
)
from .icon_manager import IconManager
from .item_evaluator import parse_detailed_clipboard_item, score_item_for_build
from .models import BuildGuide, CharacterState
from .storage import load_crafting_projects, save_crafting_projects
from .theme import APP_STYLESHEET
from .ui_text_utils import _clear_layout
from .uniques_db import build_unique_hunting_guide, get_unique_db


def render_material_icon(mat: CraftingMaterial, size: int = 40) -> QPixmap:
    """Dibuja un icono ARPG nítido 100% offline como respaldo si aún no se descargó el real."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)

    c = size * 0.5
    r = size * 0.36
    base_col = QColor(mat.color)
    acc_col = QColor(mat.accent)

    if mat.category == "orb":
        grad = QRadialGradient(c - r * 0.3, c - r * 0.32, r * 1.25)
        grad.setColorAt(0.0, acc_col)
        grad.setColorAt(0.55, base_col)
        grad.setColorAt(1.0, base_col.darker(230))
        p.setBrush(QBrush(grad))
        p.setPen(QPen(acc_col.darker(130), 1.6))
        p.drawEllipse(QPointF(c, c), r, r)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 110), 1.1))
        p.drawEllipse(QPointF(c, c), r * 0.56, r * 0.56)
    elif mat.category == "quality_socket":
        path = QPainterPath()
        path.moveTo(QPointF(c, c - r * 1.05))
        path.lineTo(QPointF(c + r * 0.95, c))
        path.lineTo(QPointF(c, c + r * 1.05))
        path.lineTo(QPointF(c - r * 0.95, c))
        path.closeSubpath()
        p.setBrush(QBrush(base_col))
        p.setPen(QPen(acc_col, 1.5))
        p.drawPath(path)
    elif mat.category in ("essence", "greater_essence", "catalyst"):
        path = QPainterPath()
        path.moveTo(QPointF(c, c - r * 1.1))
        path.lineTo(QPointF(c + r * 0.72, c - r * 0.2))
        path.lineTo(QPointF(c + r * 0.5, c + r * 0.95))
        path.lineTo(QPointF(c, c + r * 1.1))
        path.lineTo(QPointF(c - r * 0.5, c + r * 0.95))
        path.lineTo(QPointF(c - r * 0.72, c - r * 0.2))
        path.closeSubpath()
        p.setBrush(QBrush(base_col))
        p.setPen(QPen(QColor("#fde047") if mat.category == "greater_essence" else acc_col, 1.8))
        p.drawPath(path)
    elif mat.category == "omen":
        path = QPainterPath()
        path.moveTo(QPointF(c - r * 1.05, c))
        path.quadTo(QPointF(c, c - r * 1.1), QPointF(c + r * 1.05, c))
        path.quadTo(QPointF(c, c + r * 1.1), QPointF(c - r * 1.05, c))
        path.closeSubpath()
        p.setBrush(QBrush(base_col.darker(150)))
        p.setPen(QPen(acc_col, 1.8))
        p.drawPath(path)
        p.setBrush(QBrush(acc_col))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(c, c), r * 0.34, r * 0.34)
    elif mat.category == "distilled":
        # Frasco / vial de emoción líquida
        p.setBrush(QBrush(base_col))
        p.setPen(QPen(acc_col, 1.5))
        p.drawEllipse(QPointF(c, c + r * 0.2), r * 0.72, r * 0.78)
        p.drawRect(QRectF(c - r * 0.25, c - r * 0.95, r * 0.5, r * 0.55))
    else:  # rune / soul core
        rect = QRectF(c - r * 0.72, c - r * 0.95, r * 1.44, r * 1.9)
        p.setBrush(QBrush(QColor("#1d202b")))
        p.setPen(QPen(base_col, 1.9))
        p.drawRoundedRect(rect, 5, 5)
        p.setPen(QPen(acc_col, 2.0))
        p.drawLine(QPointF(c, c - r * 0.55), QPointF(c, c + r * 0.55))

    p.end()
    return pm


def get_material_pixmap(
    mat: CraftingMaterial, icon_mgr: Optional[IconManager] = None, size: int = 34
) -> QPixmap:
    if icon_mgr is not None:
        real_pm = icon_mgr.get_crafting_material_pixmap(mat.name_en, size=size)
        if real_pm is not None and not real_pm.isNull():
            return real_pm
    return render_material_icon(mat, size=size)


from .ui_common_widgets import rarity_colors as _shared_rarity_colors


def _rarity_colors(rarity: str, corrupted: bool) -> tuple[str, str, str]:
    return _shared_rarity_colors(rarity, corrupted=corrupted)


class _ItemArtWithSocketsWidget(QWidget):
    """Muestra el arte oficial del arma/armadura/joya con engarces y runas superpuestos."""

    def __init__(
        self,
        item: CraftedItem,
        icon_mgr: Optional[IconManager] = None,
        box_w: int = 128,
        box_h: int = 104,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.item = item
        self.icon_mgr = icon_mgr
        self.box_w = box_w
        self.box_h = box_h
        self.setFixedSize(box_w, box_h)
        self._cached_base_pm: Optional[QPixmap] = (
            self.icon_mgr.get_base_item_pixmap(
                self.item.base_name,
                item_class=self.item.item_class,
                max_w=box_w - 16,
                max_h=box_h - 12,
            )
            if self.icon_mgr is not None
            else None
        )
        self._cached_rune_pms: list[Optional[QPixmap]] = [
            (
                get_material_pixmap(CRAFTING_MATERIALS[r], self.icon_mgr, size=18)
                if r in CRAFTING_MATERIALS
                else None
            )
            for r in (item.runes or [])
        ]

        # Tooltips informativos de engarces/runas
        if item.runes:
            rnames = [CRAFTING_MATERIALS[r].name_es for r in item.runes if r in CRAFTING_MATERIALS]
            self.setToolTip(f"{item.base_name}\nRunas insertadas: {', '.join(rnames)}")
        elif item.sockets > 0:
            self.setToolTip(f"{item.base_name}\n{item.sockets} engarce(s) abierto(s)")
        else:
            self.setToolTip(item.base_name)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)

        border_hex, _hdr, _fg = _rarity_colors(self.item.rarity, self.item.corrupted)
        rect = QRectF(1.5, 1.5, self.width() - 3, self.height() - 3)
        grad = QRadialGradient(self.width() * 0.5, self.height() * 0.5, max(self.width(), self.height()) * 0.65)
        grad.setColorAt(0.0, QColor("#202230"))
        grad.setColorAt(1.0, QColor("#0a0b10"))
        p.setBrush(QBrush(grad))
        p.setPen(QPen(QColor(border_hex), 1.4))
        p.drawRoundedRect(rect, 8, 8)

        # Arte real del objeto desde caché (evita lookup O(N) en cada frame de paintEvent)
        pm = self._cached_base_pm
        if pm is not None and not pm.isNull():
            x = (self.width() - pm.width()) * 0.5
            y = (self.height() - pm.height()) * 0.5
            p.drawPixmap(int(x), int(y), pm)
        else:
            p.setPen(QColor("#9ca3af"))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.item.item_class)

        # Engarces y Runas dibujados encima del arte (igual que en el inventario de PoE 2)
        total_slots = max(self.item.sockets, self.item.max_sockets)
        if total_slots > 0:
            r_sz = 24
            gap = 6
            total_w = total_slots * r_sz + (total_slots - 1) * gap
            start_x = (self.width() - total_w) * 0.5
            cy = self.height() * 0.5
            for idx in range(total_slots):
                sx = start_x + idx * (r_sz + gap)
                sr = QRectF(sx, cy - r_sz * 0.5, r_sz, r_sz)
                if idx < len(self.item.runes):
                    rmat = CRAFTING_MATERIALS.get(self.item.runes[idx])
                    p.setBrush(QBrush(QColor(12, 15, 22, 235)))
                    p.setPen(QPen(QColor(rmat.color if rmat else "#38bdf8"), 2.0))
                    p.drawEllipse(sr)
                    rpm = self._cached_rune_pms[idx] if idx < len(self._cached_rune_pms) else None
                    if rpm is not None and not rpm.isNull():
                        p.drawPixmap(
                            int(sr.x() + (r_sz - rpm.width()) * 0.5),
                            int(sr.y() + (r_sz - rpm.height()) * 0.5),
                            rpm,
                        )
                elif idx < self.item.sockets:
                    p.setBrush(QBrush(QColor(8, 12, 18, 220)))
                    p.setPen(QPen(QColor("#38bdf8"), 2.0))
                    p.drawEllipse(sr)
                else:
                    p.setBrush(QBrush(QColor(10, 10, 14, 150)))
                    p.setPen(QPen(QColor("#4b5563"), 1.2, Qt.PenStyle.DashLine))
                    p.drawEllipse(sr)
        p.end()


class _CraftingSlotButton(QPushButton):
    """Casilla interactiva estilo alijo PoE 2: clic izq selecciona, clic der agarra en el cursor."""

    hovered = Signal(str)
    unhovered = Signal()
    double_clicked = Signal(str)
    right_clicked = Signal(str)

    def __init__(
        self,
        mat: CraftingMaterial,
        icon_mgr: Optional[IconManager] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.mat = mat
        self.icon_mgr = icon_mgr
        self._selected = False
        self._omen_active = False
        self._guided_hint = False
        self._held_cursor = False

        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFixedSize(78, 62)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 4, 2, 2)
        lay.setSpacing(1)
        self.lbl_icon = QLabel()
        self.lbl_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_icon.setFixedHeight(36)
        self.lbl_icon.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        lay.addWidget(self.lbl_icon)

        self.lbl_tag = QLabel(mat.short_tag)
        self.lbl_tag.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_tag.setStyleSheet("font-size: 9.5px; font-weight: 700; color: #e2dacb; background: transparent; border: none;")
        self.lbl_tag.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        lay.addWidget(self.lbl_tag)

        self.refresh_icon()
        self.setToolTip(
            f"<b>{_esc(mat.name_en)}</b> ({_esc(mat.name_es)})<br>"
            f"<span style='color:#93c5fd;'>Aplica a: {_esc(mat.applies_to)}</span><br><br>"
            f"{_esc(mat.what_it_does)}<br>"
            f"<span style='color:#fde68a;'><i>{_esc(mat.poe2_note)}</i></span><br><br>"
            f"<span style='color:#a7f3d0;'>Clic izq.: elegir · Clic der.: agarrar en cursor · Doble clic: aplicar</span>"
        )
        self._refresh_style()

    def refresh_icon(self) -> None:
        self.lbl_icon.setPixmap(get_material_pixmap(self.mat, self.icon_mgr, size=34))

    def set_states(
        self,
        selected: bool = False,
        omen_active: bool = False,
        guided: bool = False,
        held: bool = False,
    ) -> None:
        if (
            self._selected == selected
            and self._omen_active == omen_active
            and self._guided_hint == guided
            and self._held_cursor == held
        ):
            return
        self._selected = selected
        self._omen_active = omen_active
        self._guided_hint = guided
        self._held_cursor = held
        self._refresh_style()

    def _refresh_style(self) -> None:
        if self._omen_active:
            border, bg = "#ff3b5c", "#3b111b"
        elif self._held_cursor:
            border, bg = "#22d3ee", "#10323c"
        elif self._selected:
            border, bg = "#fde047", "#332712"
        elif self._guided_hint:
            border, bg = "#38bdf8", "#112838"
        else:
            border = "#3a3228" if self.mat.category != "greater_essence" else "#78602d"
            bg = "#13151f"
        bw = "2px" if (self._omen_active or self._selected or self._guided_hint or self._held_cursor) else "1px"
        self.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {bg};
                border: {bw} solid {border};
                border-radius: 7px;
            }}
            QPushButton:hover {{
                background-color: #242130;
                border-color: #e5b352;
            }}
            """
        )

    def enterEvent(self, event) -> None:
        self.hovered.emit(self.mat.id)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.unhovered.emit()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self.right_clicked.emit(self.mat.id)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.double_clicked.emit(self.mat.id)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class _CraftItemCardWidget(QFrame):
    """Tarjeta visual del objeto en el yunque con arte oficial, engarces y objetivos de tu build."""

    item_clicked = Signal()
    item_right_clicked = Signal()

    def __init__(self, icon_mgr: Optional[IconManager] = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.icon_mgr = icon_mgr
        self.setObjectName("CraftItemCard")
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setMinimumWidth(340)
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(14, 12, 14, 12)
        self._lay.setSpacing(6)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.item_clicked.emit()
            event.accept()
            return
        if event.button() == Qt.MouseButton.RightButton:
            self.item_right_clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)

    def render_item(
        self,
        item: CraftedItem,
        whittling_preview_idx: Optional[int] = None,
        highlighted_mod_id: str = "",
        selected_mat: Optional[CraftingMaterial] = None,
        preview_note: str = "",
        target_mod_groups: Optional[set[str]] = None,
        held_mat_name: str = "",
    ) -> None:
        _clear_layout(self._lay)
        targets = target_mod_groups or set()

        border, hdr_bg, title_fg = _rarity_colors(item.rarity, item.corrupted)
        self.setStyleSheet(
            f"""
            QFrame#CraftItemCard {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #141620, stop:1 #090a0f);
                border: 2px solid {border};
                border-radius: 10px;
            }}
            QLabel {{ background: transparent; border: none; }}
            """
        )

        # Cabecera del objeto
        hdr = QFrame()
        hdr.setStyleSheet(f".QFrame {{ background-color: {hdr_bg}; border: 1px solid {border}; border-radius: 7px; }}")
        h_lay = QVBoxLayout(hdr)
        h_lay.setContentsMargins(10, 6, 10, 6)
        h_lay.setSpacing(1)
        lbl_name = QLabel(_esc(item.name))
        lbl_name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_name.setStyleSheet(f"color: {title_fg}; font-size: 16px; font-weight: 800;")
        h_lay.addWidget(lbl_name)
        if item.rarity == "Rare":
            lbl_base = QLabel(_esc(item.base_name))
            lbl_base.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl_base.setStyleSheet(f"color: {title_fg}; font-size: 12px; font-weight: 600;")
            h_lay.addWidget(lbl_base)
        self._lay.addWidget(hdr)

        # Arte real del objeto con engarces y runas dibujados encima + metadatos
        art_row = QHBoxLayout()
        art_row.setSpacing(10)
        art_row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        art_widget = _ItemArtWithSocketsWidget(item, self.icon_mgr, box_w=122, box_h=98)
        art_row.addWidget(art_widget)

        meta_col = QVBoxLayout()
        meta_col.setSpacing(4)
        q_txt = f"+{item.quality}% ({item.catalyst_type})" if item.catalyst_type else (f"+{item.quality}%" if item.quality else "0%")
        meta_lbl = QLabel(
            f"<b>{_esc(item.rarity)}</b> · {_esc(item.item_class)}<br>"
            f"Item Level: <b>{item.ilvl}</b><br>"
            f"Calidad: <span style='color:#93c5fd;'>{_esc(q_txt)}</span>"
        )
        meta_lbl.setStyleSheet("color: #d6cfc2; font-size: 11px;")
        meta_col.addWidget(meta_lbl)

        if targets and item.slot_family != "waystone":
            matched_cnt = sum(1 for m in item.mods if m.group in targets)
            goal_max = min(4, len(targets))
            prg = QProgressBar()
            prg.setRange(0, max(1, goal_max))
            prg.setValue(min(matched_cnt, goal_max))
            prg.setFixedHeight(16)
            prg.setFormat(f"Build: {matched_cnt}/{goal_max} mods clave")
            prg.setStyleSheet("font-size: 10px;")
            meta_col.addWidget(prg)
        meta_col.addStretch(1)
        art_row.addLayout(meta_col, 1)
        art_wrap = QWidget()
        art_wrap.setLayout(art_row)
        self._lay.addWidget(art_wrap)

        if item.slot_family == "waystone":
            ws = analyze_waystone_danger(item)
            ws_frame = QFrame()
            ws_frame.setStyleSheet(
                f".QFrame {{ background:#161522; border:1.5px solid {ws['danger_color']}; border-radius:6px; }}"
            )
            wl = QVBoxLayout(ws_frame)
            wl.setContentsMargins(8, 6, 8, 6)
            wl.setSpacing(2)
            lw_hdr = QLabel(
                f"<b style='color:{ws['danger_color']};font-size:12px;'>🗺️ Peligro del Mapa: {_esc(ws['danger_level'])}</b>"
                f"  <span style='color:#fde68a;font-size:10.5px;'>Drop +{ws['drop_pct']}% · Rareza +{ws['rarity_pct']}% · Packs +{ws['pack_pct']}%</span>"
            )
            lw_hdr.setTextFormat(Qt.TextFormat.RichText)
            lw_hdr.setWordWrap(True)
            wl.addWidget(lw_hdr)
            for warn in ws["warnings"][:4]:
                lw = QLabel(_esc(warn))
                lw.setWordWrap(True)
                lw.setStyleSheet("color:#e5e7eb; font-size:10.5px; border:none; background:transparent;")
                wl.addWidget(lw)
            self._lay.addWidget(ws_frame)

        stats_sum = item.compute_stats_summary()
        if stats_sum:
            lbl_stats = QLabel(stats_sum)
            lbl_stats.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl_stats.setWordWrap(True)
            lbl_stats.setStyleSheet(
                "color: #fde68a; font-size: 11px; font-weight: 700; "
                "background:#141824; border:1px solid #2b3242; border-radius:5px; padding:3px 6px;"
            )
            self._lay.addWidget(lbl_stats)

        if item.corrupted_implicit:
            lbl_ci = QLabel(f"◆ {_esc(item.corrupted_implicit)} <span style='color:#f87171;'>(corrupto)</span>")
            lbl_ci.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl_ci.setWordWrap(True)
            lbl_ci.setStyleSheet("color:#fca5a5; font-size:11.5px; font-weight:700;")
            self._lay.addWidget(lbl_ci)
        if item.instilled_notable:
            lbl_in = QLabel(f"✨ Allocates <b>{_esc(item.instilled_notable)}</b> <span style='color:#c084fc;'>(Instill Delirium)</span>")
            lbl_in.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl_in.setWordWrap(True)
            lbl_in.setStyleSheet("color:#e9d5ff; font-size:11.5px;")
            self._lay.addWidget(lbl_in)
        if item.implicit:
            lbl_im = QLabel(f"◆ {_esc(item.implicit)} <span style='color:#6b8cc2;'>(implícito)</span>")
            lbl_im.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl_im.setWordWrap(True)
            lbl_im.setStyleSheet("color:#88b8ff; font-size:11.5px;")
            self._lay.addWidget(lbl_im)

        if item.runes:
            rkind = "weapon" if item.slot_family.startswith("weapon") else "armour"
            for rid in item.runes:
                eff = RUNE_EFFECTS.get(rid, {}).get(rkind, "")
                if eff:
                    lr = QLabel(f"◈ {_esc(eff)} <span style='color:#5eead4;'>(runa)</span>")
                    lr.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    lr.setStyleSheet("color:#99f6e4; font-size:11px;")
                    self._lay.addWidget(lr)

        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet(f"background-color: {border};")
        self._lay.addWidget(sep)

        cap = item.max_per_side()
        if item.rarity == "Normal":
            empty = QLabel("<i>Objeto blanco sin modificadores.<br>Aplica Transmutation, Alchemy o una Esencia.</i>")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setWordWrap(True)
            empty.setStyleSheet("color: #8c92a4; font-size: 12px; padding: 12px 6px;")
            self._lay.addWidget(empty)
        else:
            for side_key, side_label, side_color in (
                ("prefix", "PREFIJOS", "#7ee0ec"),
                ("suffix", "SUFIJOS", "#d9a8ff"),
            ):
                side_mods = [(i, m) for i, m in enumerate(item.mods) if m.kind == side_key]
                sh = QLabel(f"<b style='color:{side_color};font-size:10px;'>{side_label} ({len(side_mods)}/{cap})</b>")
                self._lay.addWidget(sh)
                if not side_mods:
                    self._lay.addWidget(QLabel("  <i style='color:#5b6070;font-size:11px;'>— espacio libre —</i>"))
                for idx_in_all, m in side_mods:
                    is_whittle = (whittling_preview_idx is not None and idx_in_all == whittling_preview_idx)
                    is_new = bool(highlighted_mod_id and m.mod_id == highlighted_mod_id)
                    is_goal = m.group in targets
                    row_f = QFrame()
                    extra_parts: list[str] = []
                    if is_whittle:
                        row_f.setStyleSheet(".QFrame { background:#3d1f0a; border:1.5px solid #fb923c; border-radius:5px; }")
                        txt_col = "#fdba74"
                        extra_parts.append("<b style='color:#fb923c;'>🔥 Whittling borrará</b>")
                    elif m.fractured:
                        row_f.setStyleSheet(".QFrame { background:#2b210d; border:1px solid #d97706; border-radius:5px; }")
                        txt_col = "#fde047"
                        extra_parts.append("<span style='color:#fbbf24;'>🔒 Fract.</span>")
                    elif is_goal:
                        row_f.setStyleSheet(".QFrame { background:#10291c; border:1px solid #34d399; border-radius:5px; }")
                        txt_col = "#d1fae5"
                        extra_parts.append("<b style='color:#4ade80;'>✅ Build</b>")
                    elif is_new:
                        row_f.setStyleSheet(".QFrame { background:#13252a; border:1px solid #38bdf8; border-radius:5px; }")
                        txt_col = "#e0f2fe"
                    else:
                        row_f.setStyleSheet(".QFrame { background:#10121a; border:1px solid #202432; border-radius:5px; }")
                        txt_col = "#eef2ff"
                    extra_html = (" " + " ".join(extra_parts)) if extra_parts else ""
                    rl = QHBoxLayout(row_f)
                    rl.setContentsMargins(8, 4, 8, 4)
                    rl.setSpacing(6)
                    lm = QLabel(f"{_esc(m.render_text())}{extra_html}")
                    lm.setTextFormat(Qt.TextFormat.RichText)
                    lm.setWordWrap(True)
                    lm.setStyleSheet(f"color: {txt_col}; font-size: 11.5px; font-weight: 600; border: none; background: transparent;")
                    rl.addWidget(lm, 1)
                    badge = QLabel(f"T{m.tier} · i{m.req_ilvl}")
                    badge.setStyleSheet(
                        "color:#cbd5e1; font-size:10px; font-weight:700; "
                        "background:#1e2232; border:1px solid #353b52; border-radius:4px; padding:1px 5px;"
                    )
                    rl.addWidget(badge)
                    self._lay.addWidget(row_f)

        if item.corrupted:
            lbl_cor = QLabel("CORRUPTO — No admite más orbes ni calidad")
            lbl_cor.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl_cor.setStyleSheet(
                "color:#ff7b7b; font-size:11.5px; font-weight:900; "
                "background:#2d0e11; border:1px solid #b91c1c; border-radius:5px; padding:4px;"
            )
            self._lay.addWidget(lbl_cor)

        if preview_note:
            lbl_pn = QLabel(preview_note)
            lbl_pn.setWordWrap(True)
            lbl_pn.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl_pn.setStyleSheet(
                "color:#fde68a; font-size:11px; background:#231b0e; "
                "border:1px solid #9a6d28; border-radius:5px; padding:4px 6px;"
            )
            self._lay.addWidget(lbl_pn)
        elif held_mat_name:
            lbl_h = QLabel(f"🖱️ En mano: <b>{_esc(held_mat_name)}</b> — Clic izq. para aplicar · Clic der. / Esc para soltar")
            lbl_h.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl_h.setWordWrap(True)
            lbl_h.setStyleSheet("color:#67e8f9; font-size:10.5px; padding-top:2px;")
            self._lay.addWidget(lbl_h)
        elif selected_mat is not None:
            lbl_hint = QLabel(
                f"Clic aquí para aplicar <b>{_esc(selected_mat.name_es)}</b> (clic der. en un orbe = agarrarlo en cursor)"
            )
            lbl_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl_hint.setWordWrap(True)
            lbl_hint.setStyleSheet("color:#93c5fd; font-size:10.5px; padding-top:2px;")
            self._lay.addWidget(lbl_hint)

        self._lay.addStretch(1)


class _ModPoolDialog(QDialog):
    """Diálogo limpio con todos los Prefijos/Sufijos posibles de la base y bloqueo por iLvl."""

    def __init__(self, base_id: str, ilvl: int, target_groups: set[str], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        base = ITEM_BASES.get(base_id) or next(iter(ITEM_BASES.values()))
        self.setWindowTitle(f"Mods posibles — {base.name} (iLvl {ilvl})")
        self.resize(780, 560)
        self.setStyleSheet(APP_STYLESHEET)

        lay = QVBoxLayout(self)
        hdr = QLabel(
            f"<b style='color:#ffd98a;font-size:14px;'>📖 Pool de modificadores: {_esc(base.name)}</b> "
            f"<span style='color:#93c5fd;'>(iLvl actual: {ilvl})</span><br>"
            "<span style='color:#a9a192;font-size:11px;'>En <b style='color:#4ade80;'>verde</b> = objetivo de tu build · "
            "en <b style='color:#6b7280;'>gris</b> = Tier bloqueado (necesitas mayor iLvl).</span>"
        )
        hdr.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(hdr)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        cols = QHBoxLayout(inner)
        cols.setSpacing(10)

        data = get_available_mods_for_base(base_id, ilvl)
        for key, title, color in (
            ("prefixes", "PREFIJOS POSIBLES", "#7ee0ec"),
            ("suffixes", "SUFIJOS POSIBLES", "#d9a8ff"),
        ):
            grp = QGroupBox(f"{title} ({len(data[key])})")
            grp.setStyleSheet(f"QGroupBox {{ color: {color}; }}")
            gl = QVBoxLayout(grp)
            gl.setSpacing(6)
            for md in data[key]:
                is_goal = md["group"] in target_groups
                card = QFrame()
                card.setStyleSheet(
                    ".QFrame { background:#11261b; border:1px solid #34d399; border-radius:6px; }"
                    if is_goal
                    else ".QFrame { background:#141620; border:1px solid #2b2f3e; border-radius:6px; }"
                )
                cl = QVBoxLayout(card)
                cl.setContentsMargins(8, 6, 8, 6)
                cl.setSpacing(2)
                tag = " <b style='color:#4ade80;'>✅ Build</b>" if is_goal else ""
                lt = QLabel(f"<b>{_esc(md['template'])}</b>{tag}")
                lt.setTextFormat(Qt.TextFormat.RichText)
                lt.setWordWrap(True)
                lt.setStyleSheet("border:none; background:transparent; font-size:11.5px;")
                cl.addWidget(lt)
                tier_spans: list[str] = []
                for t in md["tiers"]:
                    txt = f"T{t['tier']}({t['min_val']}-{t['max_val']} @i{t['req_ilvl']})"
                    col = "#e5e7eb" if t["unlocked"] else "#6b7280"
                    tier_spans.append(f"<span style='color:{col};'>{txt}</span>")
                ltiers = QLabel(" · ".join(tier_spans))
                ltiers.setWordWrap(True)
                ltiers.setTextFormat(Qt.TextFormat.RichText)
                ltiers.setStyleSheet("border:none; background:transparent; font-size:10px;")
                cl.addWidget(ltiers)
                gl.addWidget(card)
            gl.addStretch(1)
            cols.addWidget(grp, 1)

        scroll.setWidget(inner)
        lay.addWidget(scroll, 1)

        btn_close = QPushButton("Cerrar")
        btn_close.clicked.connect(self.accept)
        lay.addWidget(btn_close, alignment=Qt.AlignmentFlag.AlignRight)


class CraftingSimulatorWidget(QWidget):
    """Pestaña completa de Crafteo, Reforjas (3→1), Desguace y Guía de Crafteo por Build."""

    def __init__(
        self,
        get_active_build: Optional[Callable[[], Optional[BuildGuide]]] = None,
        get_active_char: Optional[Callable[[], Optional[CharacterState]]] = None,
        icon_mgr: Optional[IconManager] = None,
        on_compare_in_market: Optional[Callable[[str, str], None]] = None,
        get_damage_override: Optional[Callable[[], dict[str, float]]] = None,
        on_search_unique: Optional[Callable[[str], None]] = None,
        on_add_watchlist: Optional[Callable[[str], None]] = None,
        get_unique_price_ex: Optional[Callable[[str], Optional[float]]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.get_active_build = get_active_build
        self.get_active_char = get_active_char
        self.icon_mgr = icon_mgr
        self.on_compare_in_market = on_compare_in_market
        self.get_damage_override = get_damage_override
        self.on_search_unique = on_search_unique
        self.on_add_watchlist = on_add_watchlist
        self.get_unique_price_ex = get_unique_price_ex
        self._current_hunt_unique_name: str = ""

        self._item: CraftedItem = new_base_item("gothic_dagger", ilvl=80)
        self._history: list[CraftedItem] = []
        self._saved_projects: list[dict[str, Any]] = load_crafting_projects()
        self._active_omens: set[str] = set()
        self._selected_mat_id: Optional[str] = "transmutation"
        self._held_cursor_mat_id: Optional[str] = None
        self._hovered_mat_id: Optional[str] = None
        self._last_highlighted_mod_id: str = ""
        self._spent_cost_ex: float = 0.0
        self._spent_count: int = 0
        self._slot_buttons: dict[str, _CraftingSlotButton] = {}
        self._guided_recipe_id: str = ""
        self._guided_custom_steps: list[tuple[str, str]] = []
        self._guided_step_idx: int = 0
        self._active_target_groups: set[str] = set()
        self._current_plan: Optional[BuildCraftingPlan] = None

        self._icon_refresh_timer = QTimer(self)
        self._icon_refresh_timer.setSingleShot(True)
        self._icon_refresh_timer.setInterval(260)
        self._icon_refresh_timer.timeout.connect(self._refresh_downloaded_icons)
        if self.icon_mgr is not None:
            self.icon_mgr.assets_updated.connect(self._on_icon_assets_updated)

        self._build_ui()

        self._inspect_material("transmutation")
        self._refresh_all()

    def _on_icon_assets_updated(self) -> None:
        if self.isVisible():
            self._icon_refresh_timer.start()

    def release_cursor_material_if_held(self) -> bool:
        """Suelta el material agarrado en el cursor si hay uno (API pública)."""
        if self._held_cursor_mat_id is not None:
            self._release_cursor_material()
            return True
        return False

    def disconnect_signals(self) -> None:
        if self.icon_mgr is not None:
            try:
                self.icon_mgr.assets_updated.disconnect(self._on_icon_assets_updated)
            except Exception:
                pass

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape and self._held_cursor_mat_id is not None:
            self._release_cursor_material()
            event.accept()
            return
        super().keyPressEvent(event)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        self.sub_tabs = QTabWidget()
        self.sub_tabs.setObjectName("GuideTabs")
        self.sub_tabs.addTab(self._build_anvil_tab(), "⚒️ Mesa de Crafteo")
        self.sub_tabs.addTab(self._build_guide_for_build_tab(), "🎯 Cómo Craftear para mi Build")
        self.sub_tabs.addTab(self._build_perfect_item_builder_tab(), "✨ Armar Ítem Perfecto")
        self.sub_tabs.addTab(self._build_reforge_tab(), "🔥 Reforjas (3→1) && ♻️ Desguace")
        self.sub_tabs.addTab(self._build_unique_hunting_tab(), "🎯 Guía de Únicos")
        root.addWidget(self.sub_tabs, 1)

    # ------------------------------------------------------------------
    # SUB-PESTAÑA 1: MESA DE CRAFTEO INTERACTIVA
    # ------------------------------------------------------------------
    def _build_anvil_tab(self) -> QWidget:
        page = QWidget()
        lay = QHBoxLayout(page)
        lay.setContentsMargins(6, 8, 6, 6)
        lay.setSpacing(10)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        # --- IZQUIERDA: Stash de materiales + Caja de tooltip instantáneo ---
        stash_pane = QWidget()
        stash_pane.setMinimumWidth(385)
        sp_lay = QVBoxLayout(stash_pane)
        sp_lay.setContentsMargins(0, 0, 4, 0)
        sp_lay.setSpacing(6)

        stash_scroll = QScrollArea()
        stash_scroll.setWidgetResizable(True)
        stash_scroll.setFrameShape(QFrame.Shape.NoFrame)
        stash_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        stash_scroll.setStyleSheet("background: transparent;")
        stash_inner = QWidget()
        si_lay = QVBoxLayout(stash_inner)
        si_lay.setContentsMargins(2, 2, 6, 2)
        si_lay.setSpacing(6)

        sections = [
            ("orb", "Orbes Principales (clic der. = agarrar en cursor)", 4),
            ("tiered_orb", "Orbes Greater y Perfect (Tier mínimo garantizado)", 4),
            ("quality_socket", "Calidad y Engarces", 4),
            ("essence", "Esencias Normales (Blanco → Azul garantizado)", 4),
            ("greater_essence", "Esencias Mayores (Azul → Amarillo garantizado)", 4),
            ("omen", "Presagios / Omens (clic = activar en rojo)", 4),
            ("rune", "Runas y Soul Cores (insertables en engarces)", 4),
            ("catalyst", "Catalysts (Calidad para Anillos y Amuletos)", 4),
            ("distilled", "Emociones Destiladas (Delirium / Referencia)", 4),
        ]
        for cat, title, cols in sections:
            grp = QGroupBox(title)
            grp.setStyleSheet("QGroupBox { margin-top: 10px; padding: 12px 8px 8px 8px; font-size: 11px; }")
            grid = QGridLayout(grp)
            grid.setSpacing(5)
            mats = [m for m in CRAFTING_MATERIALS.values() if m.category == cat]
            for idx, m in enumerate(mats):
                btn = _CraftingSlotButton(m, icon_mgr=self.icon_mgr)
                btn.hovered.connect(self._on_material_hovered)
                btn.unhovered.connect(self._on_material_unhovered)
                btn.clicked.connect(lambda _=False, mid=m.id: self._on_material_clicked(mid))
                btn.double_clicked.connect(self._on_material_double_clicked)
                btn.right_clicked.connect(self._on_material_right_clicked)
                self._slot_buttons[m.id] = btn
                grid.addWidget(btn, idx // cols, idx % cols)
            si_lay.addWidget(grp)
        si_lay.addStretch(1)
        stash_scroll.setWidget(stash_inner)
        sp_lay.addWidget(stash_scroll, 1)

        self.tooltip_box = QFrame()
        self.tooltip_box.setObjectName("CraftTooltipBox")
        tb_lay = QHBoxLayout(self.tooltip_box)
        tb_lay.setContentsMargins(10, 8, 10, 8)
        tb_lay.setSpacing(10)
        self.lbl_tip_icon = QLabel()
        self.lbl_tip_icon.setFixedSize(44, 44)
        self.lbl_tip_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_tip_icon.setStyleSheet("border:none; background:transparent;")
        tb_lay.addWidget(self.lbl_tip_icon)
        self.lbl_tip_text = QLabel("Pasa el ratón por cualquier objeto para ver qué hace.")
        self.lbl_tip_text.setWordWrap(True)
        self.lbl_tip_text.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_tip_text.setStyleSheet("font-size: 11px; background: transparent; border: none;")
        tb_lay.addWidget(self.lbl_tip_text, 1)
        sp_lay.addWidget(self.tooltip_box)
        splitter.addWidget(stash_pane)

        # --- CENTRO: Base + Botones de Build/Pool + Ítem + Instill ---
        center_pane = QWidget()
        center_pane.setMinimumWidth(365)
        cp_lay = QVBoxLayout(center_pane)
        cp_lay.setContentsMargins(4, 0, 4, 0)
        cp_lay.setSpacing(6)

        top_bar = QFrame()
        top_bar.setObjectName("Card")
        tb_top = QHBoxLayout(top_bar)
        tb_top.setContentsMargins(9, 6, 9, 6)
        tb_top.setSpacing(5)
        tb_top.addWidget(QLabel("<b>Base:</b>"))
        self.cmb_base = QComboBox()
        for b in ITEM_BASES.values():
            self.cmb_base.addItem(f"{b.label_es} — {b.name}", b.id)
        self.cmb_base.currentIndexChanged.connect(self._on_base_changed)
        tb_top.addWidget(self.cmb_base, 1)

        tb_top.addWidget(QLabel("iLvl:"))
        self.spn_ilvl = QSpinBox()
        self.spn_ilvl.setRange(1, 84)
        self.spn_ilvl.setValue(80)
        self.spn_ilvl.valueChanged.connect(self._on_ilvl_changed)
        tb_top.addWidget(self.spn_ilvl)

        btn_clip = QPushButton("📋 Copiado")
        btn_clip.setToolTip("Trae una copia de un ítem copiado desde PoE 2 (Ctrl+C).")
        btn_clip.clicked.connect(self._import_from_clipboard)
        tb_top.addWidget(btn_clip)

        btn_from_eq = QPushButton("📥 Mi F10")
        btn_from_eq.setToolTip("Importa una copia de tu pieza equipada fijada con F10 para simular crafteos sin riesgo.")
        btn_from_eq.clicked.connect(self._open_import_equipped_menu)
        tb_top.addWidget(btn_from_eq)
        cp_lay.addWidget(top_bar)

        # Fila rápida: Práctica guiada + Receta de mi Build + Pool de Mods
        guide_bar = QFrame()
        guide_bar.setObjectName("Card")
        gb_lay = QVBoxLayout(guide_bar)
        gb_lay.setContentsMargins(9, 6, 9, 6)
        gb_lay.setSpacing(4)
        g_row = QHBoxLayout()
        g_row.setSpacing(5)
        self.cmb_guided = QComboBox()
        self.cmb_guided.addItem("🎓 Práctica libre", "")
        for rec in GUIDED_RECIPES:
            self.cmb_guided.addItem(rec["title"], rec["id"])
        self.cmb_guided.currentIndexChanged.connect(self._on_guided_changed)
        g_row.addWidget(self.cmb_guided, 1)

        btn_build_rec = QPushButton("🎯 Receta Build")
        btn_build_rec.setToolTip("Carga la base recomendada de tu build y resalta en verde los mods objetivo.")
        btn_build_rec.clicked.connect(self._apply_quick_build_recipe_for_current_base)
        g_row.addWidget(btn_build_rec)

        btn_mods_pool = QPushButton("📖 Mods (Tiers)")
        btn_mods_pool.setToolTip("Ver todos los Prefijos y Sufijos posibles en esta base según su iLvl.")
        btn_mods_pool.clicked.connect(self._open_mod_pool_dialog)
        g_row.addWidget(btn_mods_pool)
        gb_lay.addLayout(g_row)

        self.lbl_guided_step = QLabel("")
        self.lbl_guided_step.setWordWrap(True)
        self.lbl_guided_step.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_guided_step.setStyleSheet("color: #bae6fd; font-size: 11px;")
        self.lbl_guided_step.hide()
        gb_lay.addWidget(self.lbl_guided_step)
        cp_lay.addWidget(guide_bar)

        # Tarjeta visual del ítem
        item_scroll = QScrollArea()
        item_scroll.setWidgetResizable(True)
        item_scroll.setFrameShape(QFrame.Shape.NoFrame)
        item_scroll.setStyleSheet("background: transparent;")
        self.item_card = _CraftItemCardWidget(icon_mgr=self.icon_mgr)
        self.item_card.item_clicked.connect(self._apply_selected_or_held_material)
        self.item_card.item_right_clicked.connect(self._release_cursor_material)
        item_scroll.setWidget(self.item_card)
        cp_lay.addWidget(item_scroll, 1)

        # Barra especial Instill (Delirium) — solo visible en Amuletos
        self.instill_bar = QFrame()
        self.instill_bar.setObjectName("Card")
        ib_lay = QHBoxLayout(self.instill_bar)
        ib_lay.setContentsMargins(9, 6, 9, 6)
        ib_lay.setSpacing(6)
        ib_lay.addWidget(QLabel("<b style='color:#c084fc;'>✨ Instill:</b>"))
        self.cmb_instill_notable = QComboBox()
        ib_lay.addWidget(self.cmb_instill_notable, 1)
        btn_instill = QPushButton("Aplicar (3 Emociones)")
        btn_instill.clicked.connect(self._do_amulet_instill)
        ib_lay.addWidget(btn_instill)
        self.instill_bar.hide()
        cp_lay.addWidget(self.instill_bar)

        # Botonera inferior
        act_row = QHBoxLayout()
        act_row.setSpacing(4)
        _compact_btn_css = "padding: 5px 7px; font-size: 11px;"
        self.btn_undo = QPushButton("↩️")
        self.btn_undo.setToolTip("Deshacer último cambio.")
        self.btn_undo.setFixedWidth(34)
        self.btn_undo.setStyleSheet(_compact_btn_css)
        self.btn_undo.clicked.connect(self._undo_last)
        act_row.addWidget(self.btn_undo)
        btn_reset = QPushButton("🔄 Blanca")
        btn_reset.setStyleSheet(_compact_btn_css)
        btn_reset.clicked.connect(self._reset_white_base)
        act_row.addWidget(btn_reset)
        btn_rand = QPushButton("🎲 Raro")
        btn_rand.setStyleSheet(_compact_btn_css)
        btn_rand.clicked.connect(self._roll_random_rare)
        act_row.addWidget(btn_rand)
        btn_cmp = QPushButton("⚖️ Comparar")
        btn_cmp.setStyleSheet(_compact_btn_css)
        btn_cmp.setToolTip("Compara el estado actual contra el paso anterior o tu snapshot guardado.")
        btn_cmp.clicked.connect(self._show_before_after_dialog)
        act_row.addWidget(btn_cmp)
        btn_snap = QPushButton("💾 Guardar")
        btn_snap.setStyleSheet(_compact_btn_css)
        btn_snap.setToolTip("Guarda una foto rápida (snapshot) y persiste este proyecto en disco.")
        btn_snap.clicked.connect(self._save_snapshot)
        act_row.addWidget(btn_snap)
        self.btn_projects = QPushButton(f"📂 Proy. ({len(self._saved_projects)})")
        self.btn_projects.setStyleSheet(_compact_btn_css)
        self.btn_projects.setToolTip("Carga, compara o elimina proyectos de crafteo guardados en disco.")
        self.btn_projects.clicked.connect(self._open_projects_menu)
        act_row.addWidget(self.btn_projects)
        btn_eval = QPushButton("📊 Evaluar")
        btn_eval.setObjectName("SuccessBtn")
        btn_eval.setStyleSheet(_compact_btn_css)
        btn_eval.clicked.connect(self._evaluate_with_active_build)
        act_row.addWidget(btn_eval)
        cp_lay.addLayout(act_row)
        splitter.addWidget(center_pane)

        # --- DERECHA: Costo, Simulación ×50, Mercado, Evaluación e Historial ---
        log_pane = QWidget()
        log_pane.setMinimumWidth(250)
        log_pane.setMaximumWidth(350)
        lp_lay = QVBoxLayout(log_pane)
        lp_lay.setContentsMargins(4, 0, 0, 0)
        lp_lay.setSpacing(6)

        cost_card = QFrame()
        cost_card.setObjectName("MetricCard")
        cost_card.setMinimumHeight(86)
        cc_lay = QVBoxLayout(cost_card)
        cc_lay.setContentsMargins(11, 8, 11, 8)
        cc_lay.setSpacing(3)
        lbl_gc = QLabel("<span style='color:#a9a193;font-size:10.5px;font-weight:700;'>GASTO SIMULADO</span>")
        lbl_gc.setStyleSheet("border:none; background:transparent;")
        cc_lay.addWidget(lbl_gc)
        self.lbl_cost_summary = QLabel("0 materiales · ~0.0 Ex")
        self.lbl_cost_summary.setWordWrap(True)
        self.lbl_cost_summary.setStyleSheet("color:#ffd57a; font-size:14px; font-weight:800; border:none; background:transparent;")
        cc_lay.addWidget(self.lbl_cost_summary)
        self.lbl_active_omens = QLabel("Presagios activos: ninguno")
        self.lbl_active_omens.setWordWrap(True)
        self.lbl_active_omens.setStyleSheet("color:#fda4af; font-size:10.5px; border:none; background:transparent;")
        cc_lay.addWidget(self.lbl_active_omens)
        lp_lay.addWidget(cost_card)

        sim_mkt_row = QHBoxLayout()
        sim_mkt_row.setSpacing(5)
        btn_sim = QPushButton("🎲 Simular ×50")
        btn_sim.setToolTip("Prueba 50 intentos del material elegido para estimar probabilidad y costo en Ex.")
        btn_sim.clicked.connect(self._run_simulation_50)
        sim_mkt_row.addWidget(btn_sim)
        btn_cmp_mkt = QPushButton("💰 En Mercado")
        btn_cmp_mkt.setObjectName("PrimaryBtn")
        btn_cmp_mkt.setToolTip("Busca un objeto similar en el Mercado para comparar si conviene craftear o comprar.")
        btn_cmp_mkt.clicked.connect(self._compare_in_market)
        sim_mkt_row.addWidget(btn_cmp_mkt)
        lp_lay.addLayout(sim_mkt_row)

        self.lbl_sim_result = QLabel("Pulsa <b>🎲 Simular ×50</b> para medir riesgo/costo.")
        self.lbl_sim_result.setWordWrap(True)
        self.lbl_sim_result.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_sim_result.setStyleSheet(
            "background:#131622; border:1px solid #353042; border-radius:7px; padding:7px 9px; font-size:11px;"
        )
        lp_lay.addWidget(self.lbl_sim_result)

        self.lbl_build_eval = QLabel("Pulsa <b>📊 Evaluar Build</b> para calificar tu objeto.")
        self.lbl_build_eval.setWordWrap(True)
        self.lbl_build_eval.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_build_eval.setStyleSheet(
            "background:#131622; border:1px solid #2e3447; border-radius:7px; padding:7px 9px; font-size:11px;"
        )
        lp_lay.addWidget(self.lbl_build_eval)

        lp_lay.addWidget(QLabel("<b>📜 Historial de Crafteo:</b>"))
        self.lst_craft_log = QListWidget()
        self.lst_craft_log.setWordWrap(True)
        lp_lay.addWidget(self.lst_craft_log, 1)

        splitter.addWidget(log_pane)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 5)
        splitter.setStretchFactor(2, 2)
        splitter.setSizes([405, 595, 290])
        lay.addWidget(splitter, 1)
        return page

    # ------------------------------------------------------------------
    # SUB-PESTAÑA 2: 🎯 CÓMO CRAFTEAR PARA MI BUILD
    # ------------------------------------------------------------------
    def _build_guide_for_build_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(10)

        top = QFrame()
        top.setObjectName("MarketHeroCard")
        t_lay = QHBoxLayout(top)
        t_lay.setContentsMargins(12, 9, 12, 9)
        t_lay.setSpacing(8)
        t_lay.addWidget(QLabel("<b style='color:#ffd98a;'>Ranura:</b>"))
        self.cmb_plan_slot = QComboBox()
        for k, lbl in (
            ("weapon", "⚔️ Arma Principal"),
            ("chest", "🛡️ Pechera"),
            ("boots", "👢 Botas"),
            ("helmet", "🪖 Casco"),
            ("ring", "💍 Anillo"),
            ("amulet", "📿 Amuleto"),
        ):
            self.cmb_plan_slot.addItem(lbl, k)
        self.cmb_plan_slot.currentIndexChanged.connect(lambda _=0: self._render_build_crafting_plan())
        t_lay.addWidget(self.cmb_plan_slot)

        t_lay.addWidget(QLabel("<b style='color:#ffd98a;'>Presupuesto:</b>"))
        self.cmb_plan_budget = QComboBox()
        self.cmb_plan_budget.addItem("Campaña / Barato", "campana")
        self.cmb_plan_budget.addItem("Midgame / Esencias", "midgame")
        self.cmb_plan_budget.addItem("Endgame / Fractura + Omens", "endgame")
        self.cmb_plan_budget.setCurrentIndex(1)
        self.cmb_plan_budget.currentIndexChanged.connect(lambda _=0: self._render_build_crafting_plan())
        t_lay.addWidget(self.cmb_plan_budget)

        t_lay.addStretch(1)
        self.btn_practice_plan = QPushButton("⚡ Cargar esta base y practicar paso a paso")
        self.btn_practice_plan.setObjectName("SuccessBtn")
        self.btn_practice_plan.clicked.connect(self._load_plan_into_anvil)
        t_lay.addWidget(self.btn_practice_plan)
        lay.addWidget(top)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background: transparent;")
        self.plan_body = QWidget()
        self.plan_body_lay = QVBoxLayout(self.plan_body)
        self.plan_body_lay.setContentsMargins(2, 2, 6, 2)
        self.plan_body_lay.setSpacing(10)
        scroll.setWidget(self.plan_body)
        lay.addWidget(scroll, 1)
        return page

    # ------------------------------------------------------------------
    # SUB-PESTAÑA 3: BANCO DE REFORJAS (3 → 1) Y BANCO DE DESGUACE
    # ------------------------------------------------------------------
    def _build_reforge_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(12)

        grp_ref = QGroupBox("🔥 Banco de Reforjas (3 → 1) — Desbloqueado en Acto 3")
        rl = QVBoxLayout(grp_ref)
        rl.setSpacing(10)

        top = QHBoxLayout()
        top.addWidget(QLabel("<b>Receta:</b>"))
        self.cmb_reforge_type = QComboBox()
        self.cmb_reforge_type.addItem("3x Ítem Raro igual → 1x Raro nuevo (ilvl mínimo)", "rare_gear")
        self.cmb_reforge_type.addItem("3x Waystones mismo Tier → 1x Waystone Tier +1", "waystones")
        self.cmb_reforge_type.addItem("3x Esencias iguales → 1x Esencia aleatoria distinta", "essences")
        self.cmb_reforge_type.addItem("3x Runas/Soul Cores → 1x Runa aleatoria", "runes")
        self.cmb_reforge_type.addItem("3x Mismo Único → 1x Único con rolls re-tirados", "uniques")
        self.cmb_reforge_type.currentIndexChanged.connect(self._on_reforge_type_changed)
        top.addWidget(self.cmb_reforge_type, 1)

        self.cmb_reforge_base = QComboBox()
        for b in ITEM_BASES.values():
            self.cmb_reforge_base.addItem(b.name, b.id)
        self.cmb_reforge_base.currentIndexChanged.connect(self._on_reforge_type_changed)
        top.addWidget(self.cmb_reforge_base)

        self.spn_reforge_tier = QSpinBox()
        self.spn_reforge_tier.setRange(1, 15)
        self.spn_reforge_tier.setPrefix("Tier ")
        self.spn_reforge_tier.setValue(5)
        self.spn_reforge_tier.valueChanged.connect(self._on_reforge_type_changed)
        self.spn_reforge_tier.hide()
        top.addWidget(self.spn_reforge_tier)
        rl.addLayout(top)

        bench_row = QHBoxLayout()
        bench_row.setSpacing(10)
        self._reforge_ilvls: list[QSpinBox] = []
        self._reforge_slot_labels: list[QLabel] = []
        for idx in range(3):
            slot = QFrame()
            slot.setObjectName("CraftBenchSlot")
            sl = QVBoxLayout(slot)
            sl.setContentsMargins(10, 12, 10, 12)
            sl.setSpacing(5)
            lbl_t = QLabel(f"<b>Ranura {idx + 1}</b>")
            lbl_t.setAlignment(Qt.AlignmentFlag.AlignCenter)
            sl.addWidget(lbl_t)
            lbl_d = QLabel("Expert Gothic Dagger")
            lbl_d.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl_d.setWordWrap(True)
            lbl_d.setStyleSheet("color: #fde047; font-size: 11px; font-weight: 700; border:none; background:transparent;")
            sl.addWidget(lbl_d)
            self._reforge_slot_labels.append(lbl_d)
            spn = QSpinBox()
            spn.setRange(1, 84)
            spn.setPrefix("iLvl ")
            spn.setValue([82, 74, 80][idx])
            sl.addWidget(spn)
            self._reforge_ilvls.append(spn)
            bench_row.addWidget(slot, 1)

        arrow_col = QVBoxLayout()
        arrow_col.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_arr = QLabel("➜")
        lbl_arr.setStyleSheet("color: #f0b84b; font-size: 28px; font-weight: 900;")
        lbl_arr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        arrow_col.addWidget(lbl_arr)
        btn_reforge = QPushButton("🔥 Reforjar (3→1)")
        btn_reforge.setObjectName("PrimaryBtn")
        btn_reforge.clicked.connect(self._do_reforge)
        arrow_col.addWidget(btn_reforge)
        bench_row.addLayout(arrow_col)

        out_slot = QFrame()
        out_slot.setObjectName("ItemInspectorCard")
        out_slot.setMinimumHeight(185)
        ol = QVBoxLayout(out_slot)
        ol.setContentsMargins(14, 12, 14, 12)
        self.lbl_reforge_out = QLabel(
            "<span style='color:#9e9688;'>Pulsa <b>🔥 Reforjar (3→1)</b> para probar la regla.<br>"
            "<i>Observa cómo el ilvl resultante siempre es el mínimo de los 3.</i></span>"
        )
        self.lbl_reforge_out.setWordWrap(True)
        self.lbl_reforge_out.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_reforge_out.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_reforge_out.setStyleSheet("border:none; background:transparent;")
        ol.addWidget(self.lbl_reforge_out)
        bench_row.addWidget(out_slot, 2)
        rl.addLayout(bench_row)
        lay.addWidget(grp_ref)

        grp_sal = QGroupBox("♻️ Banco de Desguace (Salvage Bench) — Desbloqueado en Acto 1")
        sl_lay = QVBoxLayout(grp_sal)
        sl_lay.setSpacing(8)
        btn_row = QHBoxLayout()
        btn_sal_cur = QPushButton("♻️ Probar con mi ítem del Yunque")
        btn_sal_cur.clicked.connect(self._preview_salvage_current)
        btn_row.addWidget(btn_sal_cur)
        btn_sal_wpn = QPushButton("Ejemplo: Arma 2 engarces +20% calidad")
        btn_sal_wpn.clicked.connect(self._preview_salvage_example_weapon)
        btn_row.addWidget(btn_sal_wpn)
        btn_sal_arm = QPushButton("Ejemplo: Pechera 1 engarce +15% calidad")
        btn_sal_arm.clicked.connect(self._preview_salvage_example_armour)
        btn_row.addWidget(btn_sal_arm)
        btn_row.addStretch(1)
        sl_lay.addLayout(btn_row)

        self.lbl_salvage_out = QLabel(
            "El Salvage Bench destruye ítems con engarces o calidad a cambio de <b>Artificer's Shards</b>, "
            "<b>Whetstones</b>, <b>Armourer's Scraps</b> y <b>Arcanist's Etchers</b>."
        )
        self.lbl_salvage_out.setWordWrap(True)
        self.lbl_salvage_out.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_salvage_out.setMinimumHeight(92)
        self.lbl_salvage_out.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.lbl_salvage_out.setStyleSheet(
            "background:#12151f; border:1px solid #2e3447; border-radius:8px; padding:10px 12px; font-size:12px;"
        )
        sl_lay.addWidget(self.lbl_salvage_out)
        lay.addWidget(grp_sal)
        lay.addStretch(1)
        return page

    # ------------------------------------------------------------------
    # CONTEXTO DE BUILD Y RENDER DEL PLAN PERSONALIZADO
    # ------------------------------------------------------------------
    def refresh_build_context(self) -> None:
        self._render_build_crafting_plan()
        self._refresh_instill_notables()
        if hasattr(self, "lst_hunt_build_uniques"):
            self._refresh_unique_hunt_lists()
        build = self.get_active_build() if self.get_active_build else None
        bid = str(build.id) if build is not None else ""
        if not self._active_target_groups or bid != getattr(self, "_last_target_build_id", ""):
            self._last_target_build_id = bid
            plan = generate_build_crafting_plan(build, self._infer_slot_choice_for_base(self._item.base_id))
            self._active_target_groups = set(plan.target_mod_groups)
        self._refresh_item_card()

    def _infer_slot_choice_for_base(self, base_id: str) -> str:
        fam = ITEM_BASES.get(base_id, ITEM_BASES["gothic_dagger"]).slot_family
        if fam.startswith("weapon"):
            return "weapon"
        if fam == "armour":
            return "chest"
        return fam if fam in ("boots", "helmet", "ring", "amulet") else "weapon"

    def _refresh_instill_notables(self) -> None:
        build = self.get_active_build() if self.get_active_build else None
        plan = generate_build_crafting_plan(build, "amulet")
        self.cmb_instill_notable.clear()
        for nm in plan.recommended_instill_notables:
            self.cmb_instill_notable.addItem(nm, nm)
        self.instill_bar.setVisible(self._item.slot_family == "amulet")

    def _render_build_crafting_plan(self) -> None:
        _clear_layout(self.plan_body_lay)
        build = self.get_active_build() if self.get_active_build else None
        slot = str(self.cmb_plan_slot.currentData() or "weapon")
        budget = str(self.cmb_plan_budget.currentData() or "midgame")
        plan = generate_build_crafting_plan(build, slot)
        self._current_plan = plan
        base = ITEM_BASES.get(plan.recommended_base_id, ITEM_BASES["gothic_dagger"])

        # Tarjeta resumen con arte real de la base recomendada
        hero = QFrame()
        hero.setObjectName("Card")
        hl = QHBoxLayout(hero)
        hl.setContentsMargins(14, 12, 14, 12)
        hl.setSpacing(14)
        sample_it = new_base_item(base.id, ilvl=plan.recommended_ilvl)
        sample_it.rarity = "Rare"
        sample_it.name = f"Ideal {plan.slot_label.split()[-1]}"
        sample_it.sockets = base.max_sockets
        sample_it.runes = list(plan.recommended_runes[: base.max_sockets])
        hl.addWidget(_ItemArtWithSocketsWidget(sample_it, self.icon_mgr, box_w=120, box_h=106))

        info_col = QVBoxLayout()
        info_col.setSpacing(4)
        info_col.addWidget(
            QLabel(
                f"<b style='color:#ffd98a;font-size:15px;'>{plan.slot_label} — {_esc(base.name)}</b> "
                f"<span style='color:#93c5fd;font-size:12px;'>(iLvl recomendado: {plan.recommended_ilvl}+)</span>"
            )
        )
        lbl_arch = QLabel(
            f"<b>Build:</b> {_esc(plan.build_title)}<br>"
            f"<span style='color:#d6cfc2;'>{_esc(plan.archetype_summary)}</span>"
        )
        lbl_arch.setWordWrap(True)
        lbl_arch.setTextFormat(Qt.TextFormat.RichText)
        lbl_arch.setStyleSheet("font-size:12px; border:none; background:transparent;")
        info_col.addWidget(lbl_arch)

        # Extras (runas, catalyst, instill)
        extras: list[str] = []
        if plan.recommended_runes:
            rnames = [CRAFTING_MATERIALS[r].name_es for r in plan.recommended_runes if r in CRAFTING_MATERIALS]
            extras.append(f"<b>Runas:</b> {', '.join(rnames)}")
        if plan.recommended_catalyst_id and plan.recommended_catalyst_id in CRAFTING_MATERIALS:
            extras.append(f"<b>Catalyst:</b> {CRAFTING_MATERIALS[plan.recommended_catalyst_id].name_es}")
        if slot == "amulet" and plan.recommended_instill_notables:
            extras.append(f"<b>Instill sugeridos:</b> {', '.join(plan.recommended_instill_notables[:3])}")
        if extras:
            le = QLabel("  ·  ".join(extras))
            le.setWordWrap(True)
            le.setTextFormat(Qt.TextFormat.RichText)
            le.setStyleSheet("color:#86efac; font-size:11.5px; border:none; background:transparent;")
            info_col.addWidget(le)
        hl.addLayout(info_col, 1)
        self.plan_body_lay.addWidget(hero)

        # Prefijos / Sufijos objetivo en 2 columnas
        mods_row = QHBoxLayout()
        mods_row.setSpacing(10)
        for title, col, items in (
            ("PREFIJOS OBJETIVO", "#7ee0ec", plan.target_prefixes),
            ("SUFIJOS OBJETIVO", "#d9a8ff", plan.target_suffixes),
        ):
            grp = QGroupBox(title)
            grp.setStyleSheet(f"QGroupBox {{ color: {col}; }}")
            gl = QVBoxLayout(grp)
            gl.setSpacing(4)
            for it_txt in items:
                li = QLabel(f"✅ {_esc(it_txt)}")
                li.setWordWrap(True)
                li.setStyleSheet("font-size:12px; color:#e5e7eb; border:none; background:transparent;")
                gl.addWidget(li)
            gl.addStretch(1)
            mods_row.addWidget(grp, 1)
        mods_wrap = QWidget()
        mods_wrap.setLayout(mods_row)
        self.plan_body_lay.addWidget(mods_wrap)

        # Pasos del presupuesto seleccionado con iconos reales
        steps = plan.budget_plans.get(budget) or []
        budget_titles = {
            "campana": "Ruta Campaña / Barato",
            "midgame": "Ruta Midgame (Dirigida con Esencias)",
            "endgame": "Ruta Endgame (Fractura + Omens + Cirugía)",
        }
        s_grp = QGroupBox(f"Paso a paso — {budget_titles.get(budget, budget)}")
        s_lay = QVBoxLayout(s_grp)
        s_lay.setSpacing(8)
        for idx, (mat_id, desc) in enumerate(steps, start=1):
            mat = CRAFTING_MATERIALS.get(mat_id)
            rf = QFrame()
            rf.setMinimumHeight(56)
            rf.setStyleSheet(".QFrame { background:#131622; border:1px solid #2e3447; border-radius:7px; }")
            rl = QHBoxLayout(rf)
            rl.setContentsMargins(10, 8, 10, 8)
            rl.setSpacing(10)
            lic = QLabel()
            lic.setFixedSize(36, 36)
            lic.setAlignment(Qt.AlignmentFlag.AlignCenter)
            if mat:
                lic.setPixmap(get_material_pixmap(mat, self.icon_mgr, size=32))
            lic.setStyleSheet("border:none; background:transparent;")
            rl.addWidget(lic)
            mname = f"{mat.name_en} ({mat.name_es})" if mat else mat_id
            ltxt = QLabel(f"<b style='color:#ffd98a;'>Paso {idx}: {_esc(mname)}</b><br><span style='color:#e5e7eb;'>{_esc(desc)}</span>")
            ltxt.setWordWrap(True)
            ltxt.setTextFormat(Qt.TextFormat.RichText)
            ltxt.setStyleSheet("font-size:12px; border:none; background:transparent;")
            rl.addWidget(ltxt, 1)
            s_lay.addWidget(rf)
        self.plan_body_lay.addWidget(s_grp)
        self.plan_body_lay.addStretch(1)

    def _load_plan_into_anvil(self) -> None:
        if not self._current_plan:
            return
        plan = self._current_plan
        budget = str(self.cmb_plan_budget.currentData() or "midgame")
        self._load_recipe_into_anvil(plan, budget)
        self.sub_tabs.setCurrentIndex(0)

    def _apply_quick_build_recipe_for_current_base(self) -> None:
        slot = self._infer_slot_choice_for_base(self._item.base_id)
        build = self.get_active_build() if self.get_active_build else None
        plan = generate_build_crafting_plan(build, slot)
        self._load_recipe_into_anvil(plan, "midgame")

    def _load_recipe_into_anvil(self, plan: BuildCraftingPlan, budget: str) -> None:
        pos = self.cmb_base.findData(plan.recommended_base_id)
        if pos >= 0:
            self.cmb_base.blockSignals(True)
            self.cmb_base.setCurrentIndex(pos)
            self.cmb_base.blockSignals(False)
        self.spn_ilvl.blockSignals(True)
        self.spn_ilvl.setValue(plan.recommended_ilvl)
        self.spn_ilvl.blockSignals(False)
        self._item = new_base_item(plan.recommended_base_id, ilvl=plan.recommended_ilvl)
        self._history.clear()
        self._active_omens.clear()
        self._spent_count = 0
        self._spent_cost_ex = 0.0
        self._last_highlighted_mod_id = ""
        self._active_target_groups = set(plan.target_mod_groups)
        self._guided_recipe_id = "__custom_build__"
        self._guided_custom_steps = list(plan.budget_plans.get(budget) or [])
        self._guided_step_idx = 0
        self._refresh_instill_notables()
        self._add_log(f"🎯 Cargada receta de tu build: {plan.slot_label} ({self._item.base_name}).", "#4ade80")
        self._refresh_all()

    # ------------------------------------------------------------------
    # LÓGICA DE ICONOS, CURSOR DEL ORBE, SIMULACIÓN Y MERCADO
    # ------------------------------------------------------------------
    def _refresh_downloaded_icons(self) -> None:
        for btn in self._slot_buttons.values():
            btn.refresh_icon()
        if self._hovered_mat_id:
            self._inspect_material(self._hovered_mat_id)
        elif self._selected_mat_id:
            self._inspect_material(self._selected_mat_id)
        self._refresh_item_card()
        self._render_build_crafting_plan()

    def _inspect_material(self, mat_id: str) -> None:
        mat = CRAFTING_MATERIALS.get(mat_id)
        if not mat:
            return
        self.lbl_tip_icon.setPixmap(get_material_pixmap(mat, self.icon_mgr, size=40))
        cat_label = {
            "orb": "Orbe",
            "tiered_orb": "Orbe Greater/Perfect",
            "quality_socket": "Calidad / Engarce",
            "essence": "Esencia",
            "greater_essence": "Esencia Mayor",
            "omen": "Presagio (Omen)",
            "rune": "Runa / Soul Core",
            "catalyst": "Catalyst",
            "distilled": "Emoción Destilada",
        }.get(mat.category, mat.category)
        self.lbl_tip_text.setText(
            f"<b style='color:#ffd98a;font-size:12.5px;'>{_esc(mat.name_en)}</b> "
            f"<span style='color:#bfb5a4;'>({_esc(mat.name_es)})</span><br>"
            f"<span style='color:#7ee0ec;font-size:10.5px;'><b>{cat_label}</b> · {_esc(mat.applies_to)} · ~{mat.cost_ex} Ex</span><br>"
            f"{_esc(mat.what_it_does)}<br>"
            f"<span style='color:#fde68a;font-size:10.5px;'>💡 {_esc(mat.poe2_note)}</span>"
        )

    def _on_material_hovered(self, mat_id: str) -> None:
        self._hovered_mat_id = mat_id
        self._inspect_material(mat_id)
        if mat_id == "omen_whittling" or "omen_whittling" in self._active_omens:
            self._refresh_item_card()

    def _on_material_unhovered(self) -> None:
        prev_hovered = self._hovered_mat_id
        self._hovered_mat_id = None
        if self._selected_mat_id:
            self._inspect_material(self._selected_mat_id)
        if prev_hovered == "omen_whittling" or "omen_whittling" in self._active_omens:
            self._refresh_item_card()

    def _on_material_right_clicked(self, mat_id: str) -> None:
        mat = CRAFTING_MATERIALS.get(mat_id)
        if not mat:
            return
        if mat.category == "omen":
            self._on_material_clicked(mat_id)
            return
        if self._held_cursor_mat_id == mat_id:
            self._release_cursor_material()
            return
        self._held_cursor_mat_id = mat_id
        self._selected_mat_id = mat_id
        pm = get_material_pixmap(mat, self.icon_mgr, size=34)
        self.setCursor(QCursor(pm, pm.width() // 2, pm.height() // 2))
        self.item_card.setCursor(QCursor(pm, pm.width() // 2, pm.height() // 2))
        self._inspect_material(mat_id)
        self._add_log(f"🖱️ Agarrado {mat.name_es} — clic izq. en el ítem para aplicar (Esc / clic der. suelta).", "#67e8f9")
        self._refresh_all()

    def _release_cursor_material(self) -> None:
        if self._held_cursor_mat_id is not None:
            self._held_cursor_mat_id = None
            self.unsetCursor()
            self.item_card.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            self._refresh_all()

    def _on_material_clicked(self, mat_id: str) -> None:
        mat = CRAFTING_MATERIALS.get(mat_id)
        if not mat:
            return
        if mat.category == "omen":
            if mat_id in self._active_omens:
                self._active_omens.remove(mat_id)
                self._add_log(f"Desactivado {mat.name_es}.", "#9ca3af")
            else:
                if "erasure" in mat_id or mat_id == "omen_whittling":
                    self._active_omens -= {"omen_whittling", "omen_sinistral_erasure", "omen_dextral_erasure"}
                elif "exaltation" in mat_id:
                    self._active_omens -= {"omen_sinistral_exaltation", "omen_dextral_exaltation"}
                elif "annulment" in mat_id:
                    self._active_omens -= {"omen_sinistral_annulment", "omen_dextral_annulment"}
                self._active_omens.add(mat_id)
                self._add_log(f"ACTIVO {mat.name_es} (se consumirá en el próximo orbe).", "#fda4af")
                self._advance_guided_if_match(mat_id)
            self._inspect_material(mat_id)
            self._refresh_all()
            return
        self._selected_mat_id = mat_id
        self._inspect_material(mat_id)
        self._refresh_all()

    def _on_material_double_clicked(self, mat_id: str) -> None:
        mat = CRAFTING_MATERIALS.get(mat_id)
        if not mat or mat.category == "omen":
            return
        self._selected_mat_id = mat_id
        self._apply_selected_or_held_material()

    def _apply_selected_or_held_material(self) -> None:
        mat_id = self._held_cursor_mat_id or self._selected_mat_id
        if not mat_id:
            return
        mat = CRAFTING_MATERIALS.get(mat_id)
        if not mat:
            return
        res = apply_material(self._item, mat.id, active_omens=self._active_omens)
        if not res.ok:
            self._add_log(f"⚠️ {res.message}", "#fbbf24")
            self._refresh_item_card(preview_note=f"⚠️ {res.message}")
            return
        self._history.append(self._item.copy())
        self._item = res.new_item
        self._last_highlighted_mod_id = res.highlighted_mod_id
        self._spent_count += 1
        self._spent_cost_ex += mat.cost_ex
        for oid in res.consumed_omens:
            self._active_omens.discard(oid)
            self._spent_cost_ex += CRAFTING_MATERIALS[oid].cost_ex
            self._spent_count += 1
        self._add_log(f"✓ {res.message}", "#86efac")
        self._advance_guided_if_match(mat.id)
        self._refresh_all()

    def _do_amulet_instill(self) -> None:
        notable = str(self.cmb_instill_notable.currentText() or "").strip()
        res = apply_amulet_instill(self._item, notable)
        if not res.ok:
            self._add_log(f"⚠️ {res.message}", "#fbbf24")
            return
        self._history.append(self._item.copy())
        self._item = res.new_item
        self._spent_count += 3
        self._spent_cost_ex += 8.0
        self._add_log(res.message, "#e9d5ff")
        self._refresh_all()

    def _open_mod_pool_dialog(self) -> None:
        dlg = _ModPoolDialog(self._item.base_id, self._item.ilvl, self._active_target_groups, self)
        dlg.exec()

    def _run_simulation_50(self) -> None:
        mat_id = self._held_cursor_mat_id or self._selected_mat_id or "chaos"
        if mat_id not in CRAFTING_MATERIALS or CRAFTING_MATERIALS[mat_id].category == "omen":
            mat_id = "chaos"
        targets = self._active_target_groups or {"phys_pct", "flat_phys", "attack_speed", "life_arm", "move_speed", "spell_dmg", "level_spell"}
        sim = simulate_crafting_trials(
            self._item, mat_id, targets, active_omens=self._active_omens, trials=50
        )
        if sim.trials == 0:
            self.lbl_sim_result.setText(f"<span style='color:#fbbf24;'>⚠️ {_esc(sim.advice)}</span>")
            return
        self.lbl_sim_result.setText(
            f"<b style='color:#93c5fd;'>🎲 Simulación ×{sim.trials} ({_esc(sim.material_name)})</b><br>"
            f"Éxito: <b>{sim.hits}/{sim.trials} ({sim.hit_rate_pct}%)</b> · Prom.: <b>{sim.avg_attempts}</b> intentos<br>"
            f"Costo est.: <b style='color:#ffd57a;'>~{sim.est_cost_ex} Ex</b><br>"
            f"<span style='color:#e5e7eb;'>{_esc(sim.advice)}</span>"
        )

    def _compare_in_market(self) -> None:
        query = build_market_query_from_crafted(self._item)
        summary = f"Forja: gastaste ~{self._spent_cost_ex:.1f} Ex ({self._spent_count} mat.) en {self._item.name}"
        if self.on_compare_in_market is not None:
            self.on_compare_in_market(query, summary)
        else:
            self._add_log(f"Query de mercado sugerida: {query}", "#93c5fd")

    def _current_guided_steps(self) -> list[tuple[str, str]]:
        if self._guided_recipe_id == "__custom_build__":
            return self._guided_custom_steps
        rec = next((r for r in GUIDED_RECIPES if r["id"] == self._guided_recipe_id), None)
        return list(rec["steps"]) if rec else []

    def _advance_guided_if_match(self, used_mat_id: str) -> None:
        steps = self._current_guided_steps()
        if not steps or self._guided_step_idx >= len(steps):
            return
        if used_mat_id == steps[self._guided_step_idx][0]:
            self._guided_step_idx += 1

    def _on_guided_changed(self, _idx: int = 0) -> None:
        self._guided_recipe_id = str(self.cmb_guided.currentData() or "")
        self._guided_custom_steps = []
        self._guided_step_idx = 0
        if self._guided_recipe_id == "essence_targeted":
            cur_base = ITEM_BASES.get(str(self.cmb_base.currentData() or ""))
            if cur_base is None or cur_base.slot_family.startswith("weapon"):
                idx_b = self.cmb_base.findData("lizardscale_boots")
                if idx_b >= 0:
                    self.cmb_base.blockSignals(True)
                    self.cmb_base.setCurrentIndex(idx_b)
                    self.cmb_base.blockSignals(False)
        if self._guided_recipe_id:
            self._reset_white_base()
        else:
            self._refresh_all()

    def _on_base_changed(self, _idx: int = 0) -> None:
        base_id = str(self.cmb_base.currentData() or "gothic_dagger")
        self._item = new_base_item(base_id, ilvl=self.spn_ilvl.value())
        self._history.clear()
        self._last_highlighted_mod_id = ""
        self._spent_cost_ex = 0.0
        self._spent_count = 0
        slot = self._infer_slot_choice_for_base(base_id)
        plan = generate_build_crafting_plan(self.get_active_build() if self.get_active_build else None, slot)
        self._active_target_groups = set(plan.target_mod_groups)
        self._refresh_instill_notables()
        self._add_log(f"Base cambiada a {self._item.base_name} (iLvl {self._item.ilvl}).", "#93c5fd")
        self._refresh_all()

    def _on_ilvl_changed(self, val: int) -> None:
        self._item.ilvl = int(val)
        self._refresh_item_card()

    def _undo_last(self) -> None:
        if not self._history:
            return
        self._item = self._history.pop()
        self._last_highlighted_mod_id = ""
        idx_b = self.cmb_base.findData(self._item.base_id)
        if idx_b >= 0 and self.cmb_base.currentIndex() != idx_b:
            self.cmb_base.blockSignals(True)
            self.cmb_base.setCurrentIndex(idx_b)
            self.cmb_base.blockSignals(False)
        if self.spn_ilvl.value() != int(self._item.ilvl):
            self.spn_ilvl.blockSignals(True)
            self.spn_ilvl.setValue(max(1, min(84, int(self._item.ilvl))))
            self.spn_ilvl.blockSignals(False)
        slot = self._infer_slot_choice_for_base(self._item.base_id)
        plan = generate_build_crafting_plan(self.get_active_build() if self.get_active_build else None, slot)
        self._active_target_groups = set(plan.target_mod_groups)
        self._refresh_instill_notables()
        self._add_log("↩️ Deshecho último cambio.", "#d1d5db")
        self._refresh_all()

    def _reset_white_base(self) -> None:
        base_id = str(self.cmb_base.currentData() or "gothic_dagger")
        self._item = new_base_item(base_id, ilvl=self.spn_ilvl.value())
        self._history.clear()
        self._active_omens.clear()
        self._last_highlighted_mod_id = ""
        self._spent_cost_ex = 0.0
        self._spent_count = 0
        self._guided_step_idx = 0
        self._add_log(f"🔄 Nueva base blanca: {self._item.base_name}.", "#cbd5e1")
        self._refresh_all()

    def _roll_random_rare(self) -> None:
        base_id = str(self.cmb_base.currentData() or "gothic_dagger")
        self._history.append(self._item.copy())
        self._item = generate_random_rare_item(base_id, ilvl=self.spn_ilvl.value())
        self._last_highlighted_mod_id = ""
        self._add_log(f"🎲 Raro aleatorio generado: {self._item.name}.", "#fde047")
        self._refresh_all()

    def _import_from_clipboard(self) -> None:
        clip = QApplication.clipboard().text() if QApplication.instance() else ""
        det = parse_detailed_clipboard_item(clip or "")
        if det is None:
            self._add_log("⚠️ El portapapeles no contiene un ítem válido de PoE 2 (Ctrl+C).", "#fbbf24")
            return
        self._history.append(self._item.copy())
        self._item = from_detailed_item(det)
        pos_b = self.cmb_base.findData(self._item.base_id)
        if pos_b >= 0:
            self.cmb_base.blockSignals(True)
            self.cmb_base.setCurrentIndex(pos_b)
            self.cmb_base.blockSignals(False)
        self.spn_ilvl.blockSignals(True)
        self.spn_ilvl.setValue(max(1, min(84, self._item.ilvl)))
        self.spn_ilvl.blockSignals(False)
        self._refresh_instill_notables()
        self._add_log(f"📋 Importada copia de '{self._item.name}'.", "#93c5fd")
        self._refresh_all()

    def _evaluate_with_active_build(self) -> None:
        build = self.get_active_build() if self.get_active_build else None
        char = self.get_active_char() if self.get_active_char else None
        if build is None:
            self.lbl_build_eval.setText("⚠️ No hay build activa seleccionada.")
            return
        det = parse_detailed_clipboard_item(to_clipboard_text(self._item))
        if det is None:
            self.lbl_build_eval.setText("⚠️ No se pudo evaluar este ítem.")
            return
        dmg_ov = self.get_damage_override() if self.get_damage_override else None
        fit = score_item_for_build(
            det,
            build,
            int(char.level if char else 70),
            damage_types_override=dmg_ov,
        )
        color = "#4ade80" if fit.score >= 65 else ("#fbbf24" if fit.score >= 40 else "#f87171")
        notes_lines = [f"<span style='color:#86efac;'>+ {_esc(p)}</span>" for p in (fit.pros or [])[:3]]
        notes_lines += [f"<span style='color:#fbbf24;'>! {_esc(w)}</span>" for w in (fit.warnings or [])[:2]]
        self.lbl_build_eval.setText(
            f"<b style='color:{color};font-size:12.5px;'>Nota: {fit.score}/100 — Tier {_esc(fit.tier)}</b><br>"
            f"<span style='color:#bfb5a4;font-size:10px;'>Build: {_esc(build.title)}</span><br>"
            + "<br>".join(notes_lines)
        )

    def _add_log(self, text: str, color: str = "#e5e7eb") -> None:
        it = QListWidgetItem(text)
        it.setForeground(QColor(color))
        self.lst_craft_log.insertItem(0, it)
        while self.lst_craft_log.count() > 60:
            self.lst_craft_log.takeItem(self.lst_craft_log.count() - 1)

    def _refresh_all(self) -> None:
        guided_target = ""
        steps = self._current_guided_steps()
        if steps:
            if self._guided_step_idx < len(steps):
                guided_target, hint = steps[self._guided_step_idx]
                mname = CRAFTING_MATERIALS[guided_target].name_es if guided_target in CRAFTING_MATERIALS else guided_target
                self.lbl_guided_step.setText(
                    f"Paso {self._guided_step_idx + 1}/{len(steps)} — <b>{_esc(mname)}</b>: {_esc(hint)}"
                )
            else:
                self.lbl_guided_step.setText("<b style='color:#4ade80;'>✅ ¡Práctica completada!</b>")
            self.lbl_guided_step.show()
        else:
            self.lbl_guided_step.hide()

        for mid, btn in self._slot_buttons.items():
            btn.set_states(
                selected=(mid == self._selected_mat_id),
                omen_active=(mid in self._active_omens),
                guided=(bool(guided_target) and mid == guided_target),
                held=(mid == self._held_cursor_mat_id),
            )

        self.lbl_cost_summary.setText(f"{self._spent_count} materiales · ~{self._spent_cost_ex:.1f} Ex")
        if self._active_omens:
            names = ", ".join(CRAFTING_MATERIALS[o].name_es for o in sorted(self._active_omens))
            self.lbl_active_omens.setText(f"🔴 Presagios activos: {names}")
        else:
            self.lbl_active_omens.setText("Presagios activos: ninguno")
        self.btn_undo.setEnabled(bool(self._history))
        self._refresh_item_card()

    def _refresh_item_card(self, preview_note: str = "") -> None:
        active_preview_id = self._hovered_mat_id or self._held_cursor_mat_id or self._selected_mat_id
        whittling_idx: Optional[int] = None
        if active_preview_id in ("chaos", "greater_chaos", "perfect_chaos") and "omen_whittling" in self._active_omens and self._item.rarity == "Rare":
            whittling_idx = get_whittling_target_index(self._item)
            if whittling_idx is not None and not preview_note:
                preview_note = "🔥 Preview Omen of Whittling: el mod en naranja será reemplazado por Chaos Orb."
        sel_mat = CRAFTING_MATERIALS.get(self._selected_mat_id or "")
        held_name = CRAFTING_MATERIALS[self._held_cursor_mat_id].name_es if self._held_cursor_mat_id in CRAFTING_MATERIALS else ""
        self.item_card.render_item(
            self._item,
            whittling_preview_idx=whittling_idx,
            highlighted_mod_id=self._last_highlighted_mod_id,
            selected_mat=sel_mat,
            preview_note=preview_note,
            target_mod_groups=self._active_target_groups,
            held_mat_name=held_name,
        )

    # ------------------------------------------------------------------
    # REFORJAS 3→1 Y DESGUACE
    # ------------------------------------------------------------------
    def _on_reforge_type_changed(self, _idx: int = 0) -> None:
        rtype = str(self.cmb_reforge_type.currentData() or "rare_gear")
        self.cmb_reforge_base.setVisible(rtype == "rare_gear")
        self.spn_reforge_tier.setVisible(rtype == "waystones")
        labels = {
            "rare_gear": ITEM_BASES.get(str(self.cmb_reforge_base.currentData() or "gothic_dagger"), ITEM_BASES["gothic_dagger"]).name,
            "waystones": f"Waystone Tier {self.spn_reforge_tier.value()}",
            "essences": "Esencia del Cuerpo",
            "runes": "Runa del Desierto",
            "uniques": "Defiance of Destiny",
        }
        for lbl in self._reforge_slot_labels:
            lbl.setText(labels.get(rtype, "Objeto"))

    def _do_reforge(self) -> None:
        rtype = str(self.cmb_reforge_type.currentData() or "rare_gear")
        ilvls = (
            self._reforge_ilvls[0].value(),
            self._reforge_ilvls[1].value(),
            self._reforge_ilvls[2].value(),
        )
        base_id = str(self.cmb_reforge_base.currentData() or "gothic_dagger")
        res = reforge_three_to_one(rtype, ilvls=ilvls, base_id=base_id, waystone_tier=self.spn_reforge_tier.value())
        extra = ""
        if res.item_result is not None:
            mods_html = "<br>".join(
                f"<span style='color:#e5e7eb;'>• {_esc(m.render_text())} (T{m.tier})</span>"
                for m in res.item_result.mods
            )
            extra = f"<div style='text-align:left;margin-top:6px;padding:6px;background:#10121a;border-radius:6px;'>{mods_html}</div>"
        self.lbl_reforge_out.setText(
            f"<b style='color:#fde047;font-size:13px;'>✨ {_esc(res.title)}</b><br>"
            f"<span style='color:#d1d5db;font-size:11px;'>{_esc(res.explanation)}</span>{extra}"
        )

    def _preview_salvage_current(self) -> None:
        lines = salvage_item_preview(self._item)
        self.lbl_salvage_out.setText(
            f"<b>Desguazando {_esc(self._item.name)} ({self._item.sockets} eng., +{self._item.quality}% cal.):</b><br>"
            + "<br>".join(lines)
        )

    def _preview_salvage_example_weapon(self) -> None:
        ex = new_base_item("gothic_dagger", ilvl=75)
        ex.sockets = 2
        ex.quality = 20
        self.lbl_salvage_out.setText(
            f"<b>Ejemplo Arma ({_esc(ex.name)}, 2 engarces, +20% calidad):</b><br>" + "<br>".join(salvage_item_preview(ex))
        )

    def _preview_salvage_example_armour(self) -> None:
        ex = new_base_item("vaal_cuirass", ilvl=75)
        ex.sockets = 1
        ex.quality = 15
        self.lbl_salvage_out.setText(
            f"<b>Ejemplo Armadura ({_esc(ex.name)}, 1 engarce, +15% calidad):</b><br>" + "<br>".join(salvage_item_preview(ex))
        )

    # ------------------------------------------------------------------
    # IMPORTAR DESDE F10, SNAPSHOT Y COMPARADOR ANTES/DESPUÉS
    # ------------------------------------------------------------------
    def _open_import_equipped_menu(self) -> None:
        char = self.get_active_char() if self.get_active_char else None
        equipped = dict(char.equipped_items or {}) if char else {}
        if not equipped:
            QMessageBox.information(
                self,
                "Sin equipo fijado",
                "Todavía no tienes piezas fijadas con F10.\nEn PoE 2 pon el ratón encima de tu equipo y pulsa F10.",
            )
            return
        menu = QMenu(self)
        for slot_key, entry in equipped.items():
            nm = str(entry.get("name") or entry.get("base_type") or "?")
            act = menu.addAction(f"{slot_key.upper()}: {nm}")
            act.triggered.connect(lambda _=False, sk=slot_key, ent=entry: self.load_slot_or_equipped(sk, ent))
        menu.exec(QCursor.pos())

    def load_slot_or_equipped(self, slot_key: str, equipped_entry: Optional[dict] = None) -> None:
        """Carga una pieza equipada F10 o la receta de build de esa ranura en la Mesa de Crafteo."""
        self.sub_tabs.setCurrentIndex(0)
        if equipped_entry:
            self._history.append(self._item.copy())
            self._snapshot_item = from_equipped_entry(slot_key, equipped_entry)
            self._item = self._snapshot_item.copy()
            if hasattr(self, "spn_ilvl"):
                self.spn_ilvl.blockSignals(True)
                self.spn_ilvl.setValue(int(getattr(self._item, "ilvl", 80) or 80))
                self.spn_ilvl.blockSignals(False)
            pos = self.cmb_base.findData(self._item.base_id)
            if pos >= 0:
                self.cmb_base.blockSignals(True)
                self.cmb_base.setCurrentIndex(pos)
                self.cmb_base.blockSignals(False)
            self._active_target_groups = set(
                generate_build_crafting_plan(
                    self.get_active_build() if self.get_active_build else None,
                    self._infer_slot_choice_for_base(self._item.base_id),
                ).target_mod_groups
            )
            self._refresh_instill_notables()
            self._add_log(f"📥 Importada copia F10 de {slot_key.upper()}: {self._item.name} (snapshot guardado).", "#93c5fd")
            self._refresh_all()
            return
        slot_map = {"ring1": "ring", "ring2": "ring", "offhand": "weapon", "gloves": "helmet", "belt": "ring"}
        norm_slot = slot_map.get(slot_key, slot_key)
        plan = generate_build_crafting_plan(self.get_active_build() if self.get_active_build else None, norm_slot)
        self._load_recipe_into_anvil(plan, "midgame")

    def _update_projects_button_label(self) -> None:
        if hasattr(self, "btn_projects"):
            self.btn_projects.setText(f"📂 Proy. ({len(self._saved_projects)})")

    def _save_snapshot(self, prompt_name: bool = False) -> None:
        self._snapshot_item = self._item.copy()
        default_label = f"{self._item.name} ({self._item.base_name}, iLvl {self._item.ilvl})"
        label = default_label
        if prompt_name:
            entered, ok = QInputDialog.getText(
                self,
                "Guardar proyecto de crafteo",
                "Nombre para este proyecto:",
                text=default_label,
            )
            if not ok:
                return
            label = (entered or "").strip() or default_label
        entry = {
            "id": uuid4().hex[:10],
            "label": label,
            "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "item": self._item.to_dict(),
        }
        self._saved_projects = [entry] + [
            p for p in self._saved_projects if p.get("label") != label
        ]
        self._saved_projects = self._saved_projects[:25]
        save_crafting_projects(self._saved_projects)
        self._update_projects_button_label()
        self._add_log(f"💾 Proyecto guardado: {label} ({len(self._item.mods)} mods).", "#93c5fd")

    def _open_projects_menu(self) -> None:
        menu = QMenu(self)
        act_save = menu.addAction("💾 Guardar ítem actual como proyecto…")
        act_save.triggered.connect(lambda: self._save_snapshot(prompt_name=True))
        menu.addSeparator()
        if not self._saved_projects:
            empty = menu.addAction("(Sin proyectos guardados)")
            empty.setEnabled(False)
        else:
            for proj in self._saved_projects[:20]:
                pid = str(proj.get("id") or "")
                lbl = str(proj.get("label") or "Proyecto")
                when = str(proj.get("saved_at") or "")
                sub_title = f"{lbl}  [{when}]" if when else lbl
                sub = menu.addMenu(sub_title)
                a_load = sub.addAction("📥 Cargar en el Yunque")
                a_load.triggered.connect(lambda _=False, p=proj: self._load_saved_project(p))
                a_cmp = sub.addAction("⚖️ Comparar contra el actual")
                a_cmp.triggered.connect(lambda _=False, p=proj: self._compare_with_saved_project(p))
                sub.addSeparator()
                a_del = sub.addAction("🗑️ Eliminar proyecto")
                a_del.triggered.connect(lambda _=False, target_id=pid: self._delete_saved_project(target_id))
        menu.exec(QCursor.pos())

    def _load_saved_project(self, proj: dict[str, Any]) -> None:
        raw_item = proj.get("item")
        if not isinstance(raw_item, dict):
            return
        self._history.append(self._item.copy())
        loaded = CraftedItem.from_dict(raw_item)
        self._item = loaded
        self._snapshot_item = loaded.copy()
        pos = self.cmb_base.findData(self._item.base_id)
        if pos >= 0:
            self.cmb_base.blockSignals(True)
            self.cmb_base.setCurrentIndex(pos)
            self.cmb_base.blockSignals(False)
        self.spn_ilvl.blockSignals(True)
        self.spn_ilvl.setValue(max(1, min(84, self._item.ilvl)))
        self.spn_ilvl.blockSignals(False)
        self._last_highlighted_mod_id = ""
        self._refresh_instill_notables()
        self._add_log(f"📂 Proyecto cargado: {proj.get('label', loaded.name)}.", "#93c5fd")
        self._refresh_all()

    def _compare_with_saved_project(self, proj: dict[str, Any]) -> None:
        raw_item = proj.get("item")
        if not isinstance(raw_item, dict):
            return
        before = CraftedItem.from_dict(raw_item)
        self._render_before_after_dialog(before, self._item, title_prefix=f"Proyecto '{proj.get('label', before.name)}'")

    def _delete_saved_project(self, proj_id: str) -> None:
        self._saved_projects = [p for p in self._saved_projects if str(p.get("id") or "") != proj_id]
        save_crafting_projects(self._saved_projects)
        self._update_projects_button_label()
        self._add_log("🗑️ Proyecto eliminado.", "#9ca3af")

    def _show_before_after_dialog(self) -> None:
        before = getattr(self, "_snapshot_item", None) or (self._history[-1] if self._history else None)
        if before is None:
            QMessageBox.information(
                self,
                "Antes vs Después",
                "Haz al menos un cambio en el ítem o pulsa '💾 Guardar' para comparar.",
            )
            return
        self._render_before_after_dialog(before, self._item)

    def _render_before_after_dialog(
        self, before: CraftedItem, after: CraftedItem, title_prefix: str = "Antes"
    ) -> None:
        diff = compare_crafted_items(before, after)
        added_html = "".join(f"<div style='color:#4ade80;'>+ {_esc(m)}</div>" for m in diff["added_mods"]) or "<i style='color:#6b7280;'>Ninguno</i>"
        rem_html = "".join(f"<div style='color:#f87171;'>− {_esc(m)}</div>" for m in diff["removed_mods"]) or "<i style='color:#6b7280;'>Ninguno</i>"
        kept_html = "".join(f"<div style='color:#cbd5e1;'>= {_esc(m)}</div>" for m in diff["kept_mods"]) or "<i style='color:#6b7280;'>Ninguno</i>"
        html = (
            f"<b>{_esc(title_prefix)}:</b> {_esc(diff['before_name'])}<br><span style='color:#93c5fd;'>{_esc(diff['before_summary'])}</span><br><br>"
            f"<b>Después:</b> {_esc(diff['after_name'])}<br><span style='color:#fde68a;'>{_esc(diff['after_summary'])}</span><hr>"
            f"<b>Añadidos:</b>{added_html}<br>"
            f"<b>Eliminados:</b>{rem_html}<br>"
            f"<b>Conservados:</b>{kept_html}"
        )
        msg = QMessageBox(self)
        msg.setWindowTitle("⚖️ Comparación: Antes vs Después")
        msg.setTextFormat(Qt.TextFormat.RichText)
        msg.setText(html)
        msg.exec()

    # ------------------------------------------------------------------
    # SUB-PESTAÑA 3: ✨ ARMAR TU ÍTEM PERFECTO -> GUÍA DE FABRICACIÓN
    # ------------------------------------------------------------------
    def _build_perfect_item_builder_tab(self) -> QWidget:
        page = QWidget()
        root = QHBoxLayout(page)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(10)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        # Panel izquierdo: selección de base, Tier y mods (máx. 3 Prefijos + 3 Sufijos)
        left = QWidget()
        left.setMinimumWidth(390)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 6, 0)
        ll.setSpacing(8)

        cfg = QFrame()
        cfg.setObjectName("Card")
        cl = QGridLayout(cfg)
        cl.setContentsMargins(10, 8, 10, 8)
        cl.setSpacing(6)

        cl.addWidget(QLabel("<b>Base:</b>"), 0, 0)
        self.cmb_perf_base = QComboBox()
        for bid, bspec in ITEM_BASES.items():
            if bspec.slot_family == "waystone":
                continue
            self.cmb_perf_base.addItem(bspec.label_es, bid)
        self.cmb_perf_base.currentIndexChanged.connect(self._rebuild_perfect_mod_lists)
        cl.addWidget(self.cmb_perf_base, 0, 1, 1, 2)

        cl.addWidget(QLabel("<b>Tier objetivo:</b>"), 1, 0)
        self.cmb_perf_tier = QComboBox()
        self.cmb_perf_tier.addItem("Tier 1 (Endgame / Máximo)", 1)
        self.cmb_perf_tier.addItem("Tier 2 (Muy bueno / Equilibrado)", 2)
        self.cmb_perf_tier.addItem("Tier 3 (Económico)", 3)
        self.cmb_perf_tier.setCurrentIndex(1)
        self.cmb_perf_tier.currentIndexChanged.connect(self._rebuild_perfect_plan_preview)
        cl.addWidget(self.cmb_perf_tier, 1, 1, 1, 2)

        self.chk_perf_qual = QCheckBox("Incluir Calidad 20% && Engarces")
        self.chk_perf_qual.setChecked(True)
        self.chk_perf_qual.toggled.connect(self._rebuild_perfect_plan_preview)
        cl.addWidget(self.chk_perf_qual, 2, 0, 1, 2)

        self.chk_perf_vaal = QCheckBox("Vaal Orb final")
        self.chk_perf_vaal.setChecked(False)
        self.chk_perf_vaal.toggled.connect(self._rebuild_perfect_plan_preview)
        cl.addWidget(self.chk_perf_vaal, 2, 2)

        btn_preload = QPushButton("🎯 Pre-cargar mods de mi Build")
        btn_preload.setObjectName("PrimaryBtn")
        btn_preload.clicked.connect(self._preload_perfect_mods_from_build)
        cl.addWidget(btn_preload, 3, 0, 1, 3)

        import_row = QHBoxLayout()
        import_row.setSpacing(6)
        self.btn_perf_paste = QPushButton("📋 Pegar ítem (Mobalytics / PoE 2)")
        self.btn_perf_paste.setToolTip(
            "Pega el texto de un arma/armadura copiado de Mobalytics o con Ctrl+C en PoE 2 para generar su guía exacta de crafteo."
        )
        self.btn_perf_paste.clicked.connect(self._open_paste_item_for_perfect_dialog)
        import_row.addWidget(self.btn_perf_paste, 1)

        self.btn_perf_from_build = QPushButton("📦 Pieza de mi Build ▾")
        self.btn_perf_from_build.setToolTip(
            "Elige cualquier ranura recomendada de la etapa activa de tu build para armar su guía paso a paso."
        )
        self.btn_perf_from_build.clicked.connect(self._open_build_slot_menu_for_perfect)
        import_row.addWidget(self.btn_perf_from_build)
        cl.addLayout(import_row, 4, 0, 1, 3)

        self.lbl_perf_import_note = QLabel("")
        self.lbl_perf_import_note.setWordWrap(True)
        self.lbl_perf_import_note.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_perf_import_note.setStyleSheet(
            "color:#a7f3d0; background:#0f261b; border:1px solid #34d399; border-radius:6px; padding:5px 8px; font-size:10.5px;"
        )
        self.lbl_perf_import_note.hide()
        cl.addWidget(self.lbl_perf_import_note, 5, 0, 1, 3)
        ll.addWidget(cfg)

        self._perf_prefix_checks: dict[str, QCheckBox] = {}
        self._perf_suffix_checks: dict[str, QCheckBox] = {}
        self._current_perfect_plan: Optional[PerfectItemCraftPlan] = None

        mods_scroll = QScrollArea()
        mods_scroll.setWidgetResizable(True)
        mods_scroll.setFrameShape(QFrame.Shape.NoFrame)
        mods_scroll.setStyleSheet("background:transparent;")
        mods_inner = QWidget()
        ml = QVBoxLayout(mods_inner)
        ml.setContentsMargins(0, 0, 4, 0)
        ml.setSpacing(8)

        self.grp_perf_prefixes = QGroupBox("PREFIJOS (0/3)")
        self.grp_perf_prefixes.setStyleSheet("QGroupBox { color: #7ee0ec; }")
        self._perf_pref_lay = QVBoxLayout(self.grp_perf_prefixes)
        self._perf_pref_lay.setSpacing(4)
        ml.addWidget(self.grp_perf_prefixes)

        self.grp_perf_suffixes = QGroupBox("SUFIJOS (0/3)")
        self.grp_perf_suffixes.setStyleSheet("QGroupBox { color: #d9a8ff; }")
        self._perf_suff_lay = QVBoxLayout(self.grp_perf_suffixes)
        self._perf_suff_lay.setSpacing(4)
        ml.addWidget(self.grp_perf_suffixes)
        ml.addStretch(1)

        mods_scroll.setWidget(mods_inner)
        ll.addWidget(mods_scroll, 1)
        splitter.addWidget(left)

        # Panel derecho: hoja de ruta paso a paso + botones de acción
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(6, 0, 0, 0)
        rl.setSpacing(8)

        self.lbl_perf_summary = QLabel("")
        self.lbl_perf_summary.setWordWrap(True)
        self.lbl_perf_summary.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_perf_summary.setStyleSheet(
            "background:#171925; border:1px solid #d49b3c; border-radius:8px; padding:10px 12px; font-size:12px;"
        )
        rl.addWidget(self.lbl_perf_summary)

        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        self.btn_perf_practice = QPushButton("⚒️ Practicar este plan en el Simulador")
        self.btn_perf_practice.setObjectName("PrimaryBtn")
        self.btn_perf_practice.clicked.connect(self._practice_perfect_plan_in_simulator)
        action_row.addWidget(self.btn_perf_practice, 1)

        self.btn_perf_market = QPushButton("🔍 Comparar precio en Mercado")
        self.btn_perf_market.clicked.connect(self._compare_perfect_plan_in_market)
        action_row.addWidget(self.btn_perf_market)
        rl.addLayout(action_row)

        steps_scroll = QScrollArea()
        steps_scroll.setWidgetResizable(True)
        steps_scroll.setFrameShape(QFrame.Shape.NoFrame)
        steps_scroll.setStyleSheet("background:transparent;")
        steps_inner = QWidget()
        self._perf_steps_lay = QVBoxLayout(steps_inner)
        self._perf_steps_lay.setContentsMargins(0, 0, 4, 0)
        self._perf_steps_lay.setSpacing(7)
        steps_scroll.setWidget(steps_inner)
        rl.addWidget(steps_scroll, 1)

        splitter.addWidget(right)
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 6)
        root.addWidget(splitter, 1)

        self._rebuild_perfect_mod_lists()
        return page

    def _rebuild_perfect_mod_lists(self) -> None:
        base_id = str(self.cmb_perf_base.currentData() or "gothic_dagger")
        base = ITEM_BASES.get(base_id) or next(iter(ITEM_BASES.values()))
        cap = 2 if base.slot_family == "jewel" else 3
        _clear_layout(self._perf_pref_lay)
        _clear_layout(self._perf_suff_lay)
        self._perf_prefix_checks.clear()
        self._perf_suffix_checks.clear()

        pool = get_available_mods_for_base(base_id, ilvl=82)
        for kind, entries, lay, store, grp_box in (
            ("prefix", pool["prefixes"], self._perf_pref_lay, self._perf_prefix_checks, self.grp_perf_prefixes),
            ("suffix", pool["suffixes"], self._perf_suff_lay, self._perf_suffix_checks, self.grp_perf_suffixes),
        ):
            grp_box.setTitle(f"{'PREFIJOS' if kind == 'prefix' else 'SUFIJOS'} (0/{cap})")
            for md in entries:
                top_t = md["tiers"][0] if md["tiers"] else None
                hint = f"  [T1: {top_t['min_val']}-{top_t['max_val']} @i{top_t['req_ilvl']}]" if top_t else ""
                cb = QCheckBox(f"{md['template']}{hint}")
                cb.setStyleSheet("font-size:11px;")
                cb.toggled.connect(lambda _chk, k=kind, c=cap, box=grp_box: self._on_perf_mod_toggled(k, c, box))
                lay.addWidget(cb)
                store[md["group"]] = cb

        self._rebuild_perfect_plan_preview()

    def _on_perf_mod_toggled(self, kind: str, cap: int, grp_box: QGroupBox) -> None:
        store = self._perf_prefix_checks if kind == "prefix" else self._perf_suffix_checks
        checked_cnt = sum(1 for cb in store.values() if cb.isChecked())
        if checked_cnt > cap:
            sender = self.sender()
            if isinstance(sender, QCheckBox):
                sender.blockSignals(True)
                sender.setChecked(False)
                sender.blockSignals(False)
                checked_cnt -= 1
        grp_box.setTitle(f"{'PREFIJOS' if kind == 'prefix' else 'SUFIJOS'} ({checked_cnt}/{cap})")
        self._rebuild_perfect_plan_preview()

    def _preload_perfect_mods_from_build(self) -> None:
        build = self.get_active_build() if self.get_active_build else None
        if build is None:
            QMessageBox.information(self, "Sin build activa", "Activa o importa una build primero para pre-cargar sus mods.")
            return
        plan = generate_build_crafting_plan(build, "weapon", damage_types_override=self.get_damage_override() if self.get_damage_override else None)
        idx = self.cmb_perf_base.findData(plan.recommended_base_id)
        if idx >= 0:
            self.cmb_perf_base.setCurrentIndex(idx)
        for store in (self._perf_prefix_checks, self._perf_suffix_checks):
            for grp, cb in store.items():
                cb.blockSignals(True)
                cb.setChecked(False)
                cb.blockSignals(False)
        for grp in plan.target_mod_groups:
            if grp in self._perf_prefix_checks and sum(1 for c in self._perf_prefix_checks.values() if c.isChecked()) < 3:
                self._perf_prefix_checks[grp].blockSignals(True)
                self._perf_prefix_checks[grp].setChecked(True)
                self._perf_prefix_checks[grp].blockSignals(False)
            elif grp in self._perf_suffix_checks and sum(1 for c in self._perf_suffix_checks.values() if c.isChecked()) < 3:
                self._perf_suffix_checks[grp].blockSignals(True)
                self._perf_suffix_checks[grp].setChecked(True)
                self._perf_suffix_checks[grp].blockSignals(False)
        self.grp_perf_prefixes.setTitle(f"PREFIJOS ({sum(1 for c in self._perf_prefix_checks.values() if c.isChecked())}/3)")
        self.grp_perf_suffixes.setTitle(f"SUFIJOS ({sum(1 for c in self._perf_suffix_checks.values() if c.isChecked())}/3)")
        self._rebuild_perfect_plan_preview()

    def _rebuild_perfect_plan_preview(self) -> None:
        base_id = str(self.cmb_perf_base.currentData() or "gothic_dagger")
        tier = int(self.cmb_perf_tier.currentData() or 2)
        chosen = [g for g, cb in self._perf_prefix_checks.items() if cb.isChecked()] + [
            g for g, cb in self._perf_suffix_checks.items() if cb.isChecked()
        ]
        plan = generate_perfect_item_craft_plan(
            base_id=base_id,
            desired_mod_groups=chosen,
            target_tier=tier,
            include_sockets_quality=self.chk_perf_qual.isChecked(),
            include_vaal=self.chk_perf_vaal.isChecked(),
        )
        self._current_perfect_plan = plan

        div_est = plan.total_est_cost_ex / 95.0
        warn_html = (
            "<br><span style='color:#fbbf24;font-size:11px;'>" + " · ".join(_esc(w) for w in plan.warnings[:2]) + "</span>"
            if plan.warnings
            else ""
        )
        self.lbl_perf_summary.setText(
            f"<b style='color:#ffd98a;font-size:14px;'>✨ Plan para {_esc(plan.base_name)}</b> "
            f"<span style='color:#93c5fd;'>(iLvl mín. {plan.ilvl_required} · T{plan.target_tier})</span><br>"
            f"<b>Mods objetivo:</b> {len(plan.selected_prefixes)} Prefijo(s) + {len(plan.selected_suffixes)} Sufijo(s) · "
            f"<b>Coste est.:</b> <b style='color:#fde68a;'>~{plan.total_est_cost_ex:.0f} Ex</b> "
            f"<span style='color:#a9a192;'>(~{div_est:.1f} Div)</span> · "
            f"<b>Dificultad:</b> {_esc(plan.difficulty_label)}{warn_html}"
        )

        _clear_layout(self._perf_steps_lay)
        for st in plan.steps:
            card = QFrame()
            card.setStyleSheet(".QFrame { background:#141622; border:1px solid #353c52; border-radius:8px; }")
            cl = QHBoxLayout(card)
            cl.setContentsMargins(10, 8, 10, 8)
            cl.setSpacing(10)

            mat = CRAFTING_MATERIALS.get(st.material_id)
            lbl_ic = QLabel()
            lbl_ic.setFixedSize(40, 40)
            lbl_ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
            if mat is not None:
                lbl_ic.setPixmap(get_material_pixmap(mat, self.icon_mgr, size=36))
            cl.addWidget(lbl_ic)

            meta = f"<span style='color:#fde68a;font-weight:700;'>~{st.est_cost_ex:.1f} Ex</span>"
            if st.success_note:
                meta += f" · <span style='color:#86efac;'>{_esc(st.success_note)}</span>"
            txt = QLabel(
                f"<b style='color:#ffd98a;'>Paso {st.step_num}: {_esc(st.title)}</b>  ({meta})<br>"
                f"<span style='color:#f3ede0;font-size:11.5px;'>{_esc(st.action_detail)}</span><br>"
                f"<span style='color:#a9a192;font-size:10.5px;'><i>Por qué:</i> {_esc(st.why)}</span>"
            )
            txt.setWordWrap(True)
            txt.setTextFormat(Qt.TextFormat.RichText)
            txt.setStyleSheet("border:none; background:transparent;")
            cl.addWidget(txt, 1)
            self._perf_steps_lay.addWidget(card)
        self._perf_steps_lay.addStretch(1)

    def _practice_perfect_plan_in_simulator(self) -> None:
        plan = self._current_perfect_plan
        if plan is None or not plan.simulator_steps:
            return
        idx = self.cmb_base.findData(plan.base_id)
        if idx >= 0:
            self.cmb_base.blockSignals(True)
            self.cmb_base.setCurrentIndex(idx)
            self.cmb_base.blockSignals(False)
        self.spn_ilvl.blockSignals(True)
        self.spn_ilvl.setValue(max(1, min(84, plan.ilvl_required)))
        self.spn_ilvl.blockSignals(False)
        self._item = new_base_item(plan.base_id, ilvl=plan.ilvl_required)
        self._history.clear()
        self._active_omens.clear()
        self._spent_cost_ex = 0.0
        self._spent_count = 0
        self._last_highlighted_mod_id = ""
        self._active_target_groups = {
            m["group"] for m in (plan.selected_prefixes + plan.selected_suffixes)
        }
        self._guided_recipe_id = "__custom_build__"
        self._guided_custom_steps = list(plan.simulator_steps)
        self._guided_step_idx = 0
        self._refresh_instill_notables()
        self.sub_tabs.setCurrentIndex(0)
        self._add_log(
            f"✨ Plan perfecto cargado ({len(plan.simulator_steps)} pasos) para {plan.base_name} iLvl {plan.ilvl_required}.",
            "#fde68a",
        )
        self._refresh_all()

    def _compare_perfect_plan_in_market(self) -> None:
        plan = self._current_perfect_plan
        if plan is None or self.on_compare_in_market is None:
            return
        self.on_compare_in_market(plan.market_query, f"Ítem perfecto: {plan.base_name}")

    def _open_paste_item_for_perfect_dialog(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("📋 Pegar ítem de Mobalytics / PoE 2")
        dlg.setMinimumSize(460, 320)
        dl = QVBoxLayout(dlg)
        dl.setContentsMargins(12, 12, 12, 12)
        dl.setSpacing(8)
        info = QLabel(
            "Copia el bloque del arma/armadura desde <b>Mobalytics</b> (nombre + base + mods) o pulsa "
            "<b>Ctrl+C</b> sobre un ítem en PoE 2 y pégalo aquí abajo:"
        )
        info.setWordWrap(True)
        info.setTextFormat(Qt.TextFormat.RichText)
        dl.addWidget(info)

        txt_edit = QPlainTextEdit()
        txt_edit.setPlaceholderText(
            "Ej:\nObsidian Dagger\n(100-139)% increased Physical Damage\nAdds 19 to 25 Physical Damage\n"
            "+2 to Level of all Melee Skills\n22% increased Attack Speed"
        )
        clip = (QApplication.clipboard().text() or "").strip() if QApplication.instance() else ""
        if clip and ("\n" in clip or len(clip) >= 24):
            txt_edit.setPlainText(clip)
        dl.addWidget(txt_edit, 1)

        btns = QHBoxLayout()
        btns.addStretch(1)
        b_cancel = QPushButton("Cancelar")
        b_cancel.clicked.connect(dlg.reject)
        btns.addWidget(b_cancel)
        b_ok = QPushButton("✨ Analizar y armar guía")
        b_ok.setObjectName("PrimaryBtn")
        b_ok.clicked.connect(dlg.accept)
        btns.addWidget(b_ok)
        dl.addLayout(btns)

        if dlg.exec() == QDialog.DialogCode.Accepted:
            raw = txt_edit.toPlainText().strip()
            if not raw:
                return
            parsed = parse_item_for_perfect_craft(raw)
            self._apply_parsed_perfect_target(parsed)

    def _open_build_slot_menu_for_perfect(self) -> None:
        build = self.get_active_build() if self.get_active_build else None
        char = self.get_active_char() if self.get_active_char else None
        if build is None:
            QMessageBox.information(self, "Sin build activa", "Activa o importa una build primero.")
            return
        from .item_evaluator import EQUIPMENT_SLOT_LABELS
        from .ui_build_paperdoll import build_stage_paperdoll_slots

        stage = build.get_recommended_stage(
            int(char.level if char else 70),
            str(char.current_zone if char else ""),
            str(char.current_act if char else ""),
        )
        slots = build_stage_paperdoll_slots(build, stage)
        menu = QMenu(self)
        for sk, lbl in EQUIPMENT_SLOT_LABELS.items():
            rec = slots.get(sk)
            if not rec:
                continue
            r_nm = str(rec.get("name") or rec.get("base_type") or lbl)
            act = menu.addAction(f"{lbl}: {r_nm}")
            act.triggered.connect(lambda _=False, s_k=sk, r_d=rec: self.load_perfect_item_from_entry(s_k, r_d))
        menu.exec(QCursor.pos())

    def load_perfect_item_from_entry(self, slot_key: str, rec: dict[str, Any]) -> None:
        """Carga una pieza recomendada de la build en la pestaña '✨ Armar Ítem Perfecto'."""
        if self.sub_tabs.count() >= 3:
            self.sub_tabs.setCurrentIndex(2)
        parsed = parse_item_for_perfect_craft(rec, slot_hint=slot_key)
        self._apply_parsed_perfect_target(parsed)

    def _apply_parsed_perfect_target(self, parsed: ParsedCraftTarget) -> None:
        idx = self.cmb_perf_base.findData(parsed.base_id)
        if idx >= 0:
            self.cmb_perf_base.setCurrentIndex(idx)
        idx_t = self.cmb_perf_tier.findData(parsed.target_tier)
        if idx_t >= 0:
            self.cmb_perf_tier.blockSignals(True)
            self.cmb_perf_tier.setCurrentIndex(idx_t)
            self.cmb_perf_tier.blockSignals(False)

        for store in (self._perf_prefix_checks, self._perf_suffix_checks):
            for cb in store.values():
                cb.blockSignals(True)
                cb.setChecked(False)
                cb.blockSignals(False)

        base = ITEM_BASES.get(parsed.base_id) or next(iter(ITEM_BASES.values()))
        cap = 2 if base.slot_family == "jewel" else 3
        for grp in parsed.desired_mod_groups:
            if grp in self._perf_prefix_checks and sum(1 for c in self._perf_prefix_checks.values() if c.isChecked()) < cap:
                self._perf_prefix_checks[grp].blockSignals(True)
                self._perf_prefix_checks[grp].setChecked(True)
                self._perf_prefix_checks[grp].blockSignals(False)
            elif grp in self._perf_suffix_checks and sum(1 for c in self._perf_suffix_checks.values() if c.isChecked()) < cap:
                self._perf_suffix_checks[grp].blockSignals(True)
                self._perf_suffix_checks[grp].setChecked(True)
                self._perf_suffix_checks[grp].blockSignals(False)

        self.grp_perf_prefixes.setTitle(f"PREFIJOS ({sum(1 for c in self._perf_prefix_checks.values() if c.isChecked())}/{cap})")
        self.grp_perf_suffixes.setTitle(f"SUFIJOS ({sum(1 for c in self._perf_suffix_checks.values() if c.isChecked())}/{cap})")

        if hasattr(self, "lbl_perf_import_note"):
            src_txt = {"poe2_clipboard": "Ctrl+C PoE 2", "build_slot": "Tu Build", "mobalytics_text": "Texto Mobalytics"}.get(parsed.source_kind, "Texto")
            note = f"📋 <b>{_esc(parsed.item_label)}</b> ({src_txt}) → <b>{_esc(parsed.base_name)}</b> · {len(parsed.desired_mod_groups)} mod(s) detectados"
            if parsed.unmatched_lines:
                miss = ", ".join(_esc(u[:42]) for u in parsed.unmatched_lines[:2])
                note += f"<br><span style='color:#fde68a;'>⚠️ Sin equivalente exacto en pool: {miss}</span>"
            self.lbl_perf_import_note.setText(note)
            self.lbl_perf_import_note.show()
        self._rebuild_perfect_plan_preview()

    # ------------------------------------------------------------------
    # SUB-PESTAÑA 5: GUÍA DE OBTENCIÓN Y PROBABILIDADES DE ÚNICOS
    # ------------------------------------------------------------------
    def _build_unique_hunting_tab(self) -> QWidget:
        page = QWidget()
        root = QHBoxLayout(page)
        root.setContentsMargins(6, 8, 6, 6)
        root.setSpacing(10)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        # --- IZQUIERDA: Únicos de la Build Activa + Buscador Global ---
        left = QWidget()
        left.setMinimumWidth(290)
        left.setMaximumWidth(390)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 4, 0)
        ll.setSpacing(6)

        grp_build = QGroupBox("⭐ ÚNICOS DE TU BUILD ACTIVA")
        gb_l = QVBoxLayout(grp_build)
        gb_l.setContentsMargins(6, 10, 6, 6)
        self.lst_hunt_build_uniques = QListWidget()
        self.lst_hunt_build_uniques.setIconSize(QSize(26, 26))
        self.lst_hunt_build_uniques.setMaximumHeight(220)
        self.lst_hunt_build_uniques.setStyleSheet(
            "QListWidget { background:#11131a; border:1px solid #353028; border-radius:6px; }"
            "QListWidget::item { padding:5px 6px; border-bottom:1px solid #1e2029; }"
            "QListWidget::item:selected { background:#2a2216; color:#ffd98a; }"
        )
        self.lst_hunt_build_uniques.currentItemChanged.connect(self._on_hunt_list_selection_changed)
        self.lst_hunt_build_uniques.itemClicked.connect(
            lambda it: self._render_unique_hunting_detail(str(it.data(Qt.ItemDataRole.UserRole) or ""))
        )
        gb_l.addWidget(self.lst_hunt_build_uniques)
        ll.addWidget(grp_build)

        grp_search = QGroupBox("🔎 BUSCAR CUALQUIER ÚNICO DE POE 2")
        gs_l = QVBoxLayout(grp_search)
        gs_l.setContentsMargins(6, 10, 6, 6)
        gs_l.setSpacing(5)
        self.txt_hunt_search = QLineEdit()
        self.txt_hunt_search.setPlaceholderText("Nombre o base (ej. Mageblood, Winged Dagger...)")
        self.txt_hunt_search.textChanged.connect(self._filter_hunt_catalog)
        gs_l.addWidget(self.txt_hunt_search)
        self.lst_hunt_catalog = QListWidget()
        self.lst_hunt_catalog.setIconSize(QSize(24, 24))
        self.lst_hunt_catalog.setStyleSheet(
            "QListWidget { background:#11131a; border:1px solid #353028; border-radius:6px; }"
            "QListWidget::item { padding:4px 6px; border-bottom:1px solid #1a1c24; }"
            "QListWidget::item:selected { background:#2a2216; color:#ffd98a; }"
        )
        self.lst_hunt_catalog.currentItemChanged.connect(self._on_hunt_list_selection_changed)
        self.lst_hunt_catalog.itemClicked.connect(
            lambda it: self._render_unique_hunting_detail(str(it.data(Qt.ItemDataRole.UserRole) or ""))
        )
        gs_l.addWidget(self.lst_hunt_catalog, 1)
        ll.addWidget(grp_search, 1)

        splitter.addWidget(left)

        # --- DERECHA: Guía detallada en tarjetas estilo ARPG ---
        right_scroll = QScrollArea()
        right_scroll.setWidgetResizable(True)
        right_scroll.setFrameShape(QFrame.Shape.NoFrame)
        right_scroll.setStyleSheet("background: transparent;")
        self._hunt_detail_container = QWidget()
        self._hunt_detail_lay = QVBoxLayout(self._hunt_detail_container)
        self._hunt_detail_lay.setContentsMargins(8, 2, 8, 10)
        self._hunt_detail_lay.setSpacing(10)
        self._hunt_detail_lay.addStretch(1)
        right_scroll.setWidget(self._hunt_detail_container)
        splitter.addWidget(right_scroll)

        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        root.addWidget(splitter, 1)

        self._refresh_unique_hunt_lists()
        return page

    def _on_hunt_list_selection_changed(
        self, cur: Optional[QListWidgetItem], _prev: Optional[QListWidgetItem] = None
    ) -> None:
        if cur is None:
            return
        uname = str(cur.data(Qt.ItemDataRole.UserRole) or "").strip()
        if uname:
            self._render_unique_hunting_detail(uname)

    def _refresh_unique_hunt_lists(self) -> None:
        if not hasattr(self, "lst_hunt_build_uniques"):
            return
        udb = get_unique_db()
        build = self.get_active_build() if self.get_active_build else None
        build_uniques: list[str] = []
        if build is not None:
            seen_low: set[str] = set()
            for u in build.all_unique_items():
                clean = str(u or "").strip()
                if clean and clean.lower() not in seen_low:
                    seen_low.add(clean.lower())
                    build_uniques.append(clean)

        self.lst_hunt_build_uniques.blockSignals(True)
        self.lst_hunt_build_uniques.clear()
        if not build_uniques:
            empty_it = QListWidgetItem("(Tu build activa no lista ítems únicos)")
            empty_it.setFlags(Qt.ItemFlag.NoItemFlags)
            self.lst_hunt_build_uniques.addItem(empty_it)
        else:
            for uname in build_uniques:
                info = udb.lookup(uname)
                chip = ""
                if info is not None:
                    guide = build_unique_hunting_guide(uname, db=udb)
                    if info.boss_exclusive:
                        chip = "  [👑 Jefe]"
                    elif str(guide.get("rarity_tier") or "").startswith("T0"):
                        chip = "  [🔥 T0]"
                    elif info.chanceable:
                        chip = "  [🎲 Chance]"
                    else:
                        chip = "  [🌍 Drop]"
                it = QListWidgetItem(f"{uname}{chip}")
                it.setData(Qt.ItemDataRole.UserRole, uname)
                if self.icon_mgr is not None:
                    it.setIcon(QIcon(self.icon_mgr.get_unique_pixmap(uname, size=26)))
                self.lst_hunt_build_uniques.addItem(it)
        self.lst_hunt_build_uniques.blockSignals(False)

        self._filter_hunt_catalog(self.txt_hunt_search.text() if hasattr(self, "txt_hunt_search") else "")

        if not self._current_hunt_unique_name:
            if build_uniques:
                self._render_unique_hunting_detail(build_uniques[0])
            else:
                self._render_unique_hunting_detail("Belmund's Bane")
        else:
            self._render_unique_hunting_detail(self._current_hunt_unique_name)

    def _filter_hunt_catalog(self, text: str) -> None:
        if not hasattr(self, "lst_hunt_catalog"):
            return
        q = (text or "").strip().lower()
        udb = get_unique_db()
        all_items = sorted(udb.all_uniques(), key=lambda u: u.name.lower())
        matches = []
        for u in all_items:
            if not q or q in u.name.lower() or q in u.base_type.lower() or q in u.item_class.lower():
                matches.append(u)
            if len(matches) >= 60:
                break

        self.lst_hunt_catalog.blockSignals(True)
        self.lst_hunt_catalog.clear()
        for u in matches:
            sub = f" — {u.base_type}" if u.base_type else ""
            it = QListWidgetItem(f"{u.name}{sub}")
            it.setData(Qt.ItemDataRole.UserRole, u.name)
            if self.icon_mgr is not None:
                it.setIcon(QIcon(self.icon_mgr.get_unique_pixmap(u.name, size=24)))
            self.lst_hunt_catalog.addItem(it)
        self.lst_hunt_catalog.blockSignals(False)

    def open_unique_hunting_guide(self, unique_name: str = "") -> None:
        """Abre la sub-pestaña '🎯 Guía de Únicos' enfocada en el único solicitado."""
        idx = self.sub_tabs.count() - 1
        if idx >= 0:
            self.sub_tabs.setCurrentIndex(idx)
        self._refresh_unique_hunt_lists()
        if unique_name and unique_name.strip():
            self._render_unique_hunting_detail(unique_name.strip())

    def _lookup_unique_online_for_hunt(self, unique_name: str) -> None:
        import threading

        if getattr(self, "_hunt_lookup_busy", False):
            return
        self._hunt_lookup_busy = True
        udb = get_unique_db()

        def _worker() -> None:
            info = None
            try:
                info = udb.fetch_single_unique(unique_name)
            except Exception:
                info = None
            QTimer.singleShot(
                0,
                self,
                lambda res=info, req_name=unique_name: self._on_hunt_online_lookup_done(req_name, res),
            )

        threading.Thread(target=_worker, daemon=True, name="poe2_unique_lookup").start()

    def _on_hunt_online_lookup_done(self, unique_name: str, info: Any) -> None:
        self._hunt_lookup_busy = False
        if info is not None:
            self._render_unique_hunting_detail(info.name)
            self._filter_hunt_catalog(self.txt_hunt_search.text() if hasattr(self, "txt_hunt_search") else "")
        else:
            QMessageBox.information(
                self,
                "poe2db.tw",
                f"No se encontró '{unique_name}' en poe2db.tw. Revisa el nombre exacto en inglés.",
            )

    def _render_unique_hunting_detail(self, unique_name: str) -> None:
        if not hasattr(self, "_hunt_detail_lay"):
            return
        name = (unique_name or "").strip()
        if not name:
            return
        self._current_hunt_unique_name = name
        _clear_layout(self._hunt_detail_lay)

        market_ex: Optional[float] = None
        if self.get_unique_price_ex is not None:
            try:
                market_ex = self.get_unique_price_ex(name)
            except Exception:
                market_ex = None

        g = build_unique_hunting_guide(name, db=get_unique_db(), market_price_ex=market_ex)

        # 1. Cabecera del único
        hdr_card = QFrame()
        hdr_card.setStyleSheet(
            "QFrame { background:#181410; border:1.5px solid #9a5628; border-radius:10px; }"
            "QLabel { border:none; background:transparent; }"
        )
        hl = QHBoxLayout(hdr_card)
        hl.setContentsMargins(14, 12, 14, 12)
        hl.setSpacing(12)

        lbl_ic = QLabel()
        lbl_ic.setFixedSize(56, 56)
        lbl_ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_ic.setStyleSheet("background:#0e0c0a; border:1px solid #4d351d; border-radius:8px;")
        if self.icon_mgr is not None:
            lbl_ic.setPixmap(self.icon_mgr.get_unique_pixmap(g["name"], size=48))
        hl.addWidget(lbl_ic)

        info_col = QVBoxLayout()
        info_col.setSpacing(3)
        lbl_nm = QLabel(f"<b style='color:#ff9e4a;font-size:17px;'>{_esc(g['name'])}</b>")
        info_col.addWidget(lbl_nm)
        meta_parts = []
        if g["base_type"]:
            meta_parts.append(f"Base: <b>{_esc(g['base_type'])}</b>")
        if g["item_class"]:
            meta_parts.append(_esc(g["item_class"]))
        if g["req_level"]:
            meta_parts.append(f"Req. Nv. {g['req_level']}")
        lbl_meta = QLabel(f"<span style='color:#cbc2b2;font-size:11.5px;'>{' · '.join(meta_parts) or 'Sin base registrada'}</span>")
        info_col.addWidget(lbl_meta)

        badges = [
            f"<span style='color:{g['rarity_color']};font-weight:800;'>● {_esc(g['rarity_tier'])}</span>"
        ]
        if market_ex is not None and market_ex > 0:
            badges.append(f"<span style='color:#fde047;font-weight:700;'>💰 ~{market_ex:,.0f} Ex en caché</span>")
        lbl_badge = QLabel("  ·  ".join(badges))
        lbl_badge.setStyleSheet("font-size:11.5px;")
        info_col.addWidget(lbl_badge)
        hl.addLayout(info_col, 1)

        btn_col = QVBoxLayout()
        btn_col.setSpacing(5)
        if self.on_search_unique is not None:
            btn_mkt = QPushButton("🛒 Buscar en Mercado")
            btn_mkt.setStyleSheet(
                "QPushButton { background:#2a2013; color:#ffd98a; border:1px solid #c89b3c; border-radius:6px; padding:5px 10px; font-weight:700; }"
                "QPushButton:hover { background:#3a2d1b; }"
            )
            btn_mkt.clicked.connect(lambda _=False, n=g["name"]: self.on_search_unique(n))
            btn_col.addWidget(btn_mkt)
        if self.on_add_watchlist is not None:
            btn_wl = QPushButton("📌 Vigilar precio")
            btn_wl.clicked.connect(lambda _=False, n=g["name"]: self.on_add_watchlist(n))
            btn_col.addWidget(btn_wl)
        if not g["found"]:
            btn_onl = QPushButton("🔄 Consultar poe2db online")
            btn_onl.clicked.connect(lambda _=False, n=g["name"]: self._lookup_unique_online_for_hunt(n))
            btn_col.addWidget(btn_onl)
        hl.addLayout(btn_col)
        self._hunt_detail_lay.addWidget(hdr_card)

        # 2. Mejor Estrategia Recomendada
        strat_card = QFrame()
        strat_card.setStyleSheet(
            "QFrame { background:#111b18; border:1.5px solid #2b6b54; border-radius:9px; }"
            "QLabel { border:none; background:transparent; }"
        )
        sl = QVBoxLayout(strat_card)
        sl.setContentsMargins(12, 10, 12, 10)
        sl.setSpacing(5)
        sl.addWidget(QLabel("<span style='color:#6ee7b7;font-size:10.5px;font-weight:800;'>🏆 MEJOR ESTRATEGIA RECOMENDADA</span>"))
        lbl_st_t = QLabel(f"<b style='color:#ecfdf5;font-size:13.5px;'>{_esc(g['best_strategy_title'])}</b>")
        lbl_st_t.setWordWrap(True)
        sl.addWidget(lbl_st_t)
        lbl_st_s = QLabel(f"<span style='color:#cde7dc;font-size:11.5px;'>{_esc(g['best_strategy_summary'])}</span>")
        lbl_st_s.setWordWrap(True)
        sl.addWidget(lbl_st_s)
        for m in g["methods"]:
            lm = QLabel(
                f"<span style='color:#fde68a;font-weight:700;'>{_esc(m['title'])}</span> "
                f"<span style='color:#7ee0ec;'>[{_esc(m['verdict'])}]</span> — "
                f"<span style='color:#d4d4d8;'>{_esc(m['detail'])}</span>"
            )
            lm.setWordWrap(True)
            lm.setStyleSheet("font-size:11px; padding-left:4px;")
            sl.addWidget(lm)
        self._hunt_detail_lay.addWidget(strat_card)

        # 3. Tarjeta Orb of Chance (semáforo)
        ch_colors = {
            "ok": ("#102016", "#2f855a", "#86efac"),
            "warn": ("#241b0e", "#b7791f", "#fde68a"),
            "no": ("#241114", "#9b2c2c", "#fca5a5"),
        }
        cbg, cbrd, cfg = ch_colors.get(g["chance_status"], ch_colors["warn"])
        ch_card = QFrame()
        ch_card.setStyleSheet(
            f"QFrame {{ background:{cbg}; border:1.5px solid {cbrd}; border-radius:9px; }}"
            "QLabel { border:none; background:transparent; }"
        )
        chl = QVBoxLayout(ch_card)
        chl.setContentsMargins(12, 10, 12, 10)
        chl.setSpacing(4)
        chl.addWidget(QLabel("<span style='color:#e2e8f0;font-size:10.5px;font-weight:800;'>🎲 ¿SIRVE ORB OF CHANCE?</span>"))
        lbl_ct = QLabel(f"<b style='color:{cfg};font-size:13px;'>{_esc(g['chance_title'])}</b>")
        lbl_ct.setWordWrap(True)
        chl.addWidget(lbl_ct)
        lbl_co = QLabel(f"<span style='color:#ece5d8;font-size:11.5px;'>{_esc(g['chance_odds_text'])}</span>")
        lbl_co.setWordWrap(True)
        chl.addWidget(lbl_co)
        for note in g["chance_notes"]:
            ln = QLabel(f"• {_esc(note)}")
            ln.setWordWrap(True)
            ln.setStyleSheet("color:#d6cfc2; font-size:11px; padding-left:4px;")
            chl.addWidget(ln)
        if g["shared_base_uniques"]:
            sh_lbl = QLabel(
                f"<span style='color:#fbbf24;font-size:11px;'><b>Otros únicos en '{_esc(g['base_type'])}':</b> "
                f"{_esc(', '.join(g['shared_base_uniques']))}</span>"
            )
            sh_lbl.setWordWrap(True)
            chl.addWidget(sh_lbl)
        self._hunt_detail_lay.addWidget(ch_card)

        # 4. Dónde cae y cómo invocar al Jefe (si aplica)
        loc_card = QFrame()
        loc_card.setStyleSheet(
            "QFrame { background:#141620; border:1px solid #353b4d; border-radius:9px; }"
            "QLabel { border:none; background:transparent; }"
        )
        ll2 = QVBoxLayout(loc_card)
        ll2.setContentsMargins(12, 10, 12, 10)
        ll2.setSpacing(4)
        ll2.addWidget(QLabel("<span style='color:#93c5fd;font-size:10.5px;font-weight:800;'>🗺️ DÓNDE CAE Y CÓMO FARMEARLO</span>"))
        lbl_src = QLabel(f"<b>Origen:</b> {_esc(g['drop_source'])}")
        lbl_src.setWordWrap(True)
        lbl_src.setStyleSheet("color:#f1f5f9; font-size:12px;")
        ll2.addWidget(lbl_src)
        lbl_loc = QLabel(f"<b>Ubicación:</b> {_esc(g['drop_location'])}")
        lbl_loc.setWordWrap(True)
        lbl_loc.setStyleSheet("color:#cbd5e1; font-size:11.5px;")
        ll2.addWidget(lbl_loc)
        boss_howto = g.get("boss_howto")
        if isinstance(boss_howto, dict):
            ll2.addWidget(QLabel(
                f"<b style='color:#fde68a;font-size:11.5px;'>Cómo llegar a {_esc(boss_howto.get('title',''))}:</b>"
            ))
            for idx_s, st_txt in enumerate(boss_howto.get("steps") or [], start=1):
                ls = QLabel(f"  <b>{idx_s}.</b> {_esc(st_txt)}")
                ls.setWordWrap(True)
                ls.setStyleSheet("color:#e2e8f0; font-size:11px;")
                ll2.addWidget(ls)
        if g["summary_mods"]:
            ll2.addWidget(QLabel("<span style='color:#a78bfa;font-size:10.5px;font-weight:700;'>STATS CLAVE DEL ÚNICO:</span>"))
            for sm in g["summary_mods"][:4]:
                lsm = QLabel(f"• {_esc(sm)}")
                lsm.setWordWrap(True)
                lsm.setStyleSheet("color:#d6cfc2; font-size:11px;")
                ll2.addWidget(lsm)
        self._hunt_detail_lay.addWidget(loc_card)
        self._hunt_detail_lay.addStretch(1)
