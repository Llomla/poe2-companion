"""
Mini-HUD Overlay flotante transparente (Always-on-Top) + Tarjeta Flotante de Mejora Automática
(¡MEJORA +X%! — CAMBIAR) para Path of Exile 2:
- Mini-HUD compacto ordenado por prioridad (🎯 Prioridades | 🧬 Atributos | 🛡️ Equipo | 💎 Habilidades | ⚡ Combo).
  El árbol de pasivas se consulta en su propia ventana 1:1 con "Próximo Paso" y "Build Completa".
- UpgradeAlertPopup: tarjeta flotante independiente con borde verde esmeralda que avisa al instante
  cuando un objeto mejora tu pieza equipada actual (mostrando % de mejora, Score antiguo -> nuevo,
  diferencias +verde / -rojo stat por stat, botón 'Equipado ahora (F10)' e 'Ignorar').
"""
from __future__ import annotations

import ctypes
from html import escape as _esc
import re
from typing import Callable, Optional

from PySide6.QtCore import QPoint, QPointF, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QKeySequence, QMouseEvent, QPainter, QPainterPath, QPen, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizeGrip,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)


class _MiniSparklineWidget(QWidget):
    """Mini-gráfico visual de tendencia de 7 días (poe.ninja) sin dependencias externas."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._points: list[float] = []
        self.setFixedHeight(32)
        self.setMinimumWidth(120)
        self.hide()

    def set_points(self, points: list[float]) -> None:
        clean = [float(x) for x in (points or []) if isinstance(x, (int, float))]
        self._points = clean
        self.setVisible(len(clean) >= 2)
        self.update()

    def paintEvent(self, event) -> None:
        if len(self._points) < 2:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())
        p.fillRect(0, 0, int(w), int(h), QColor(20, 24, 34, 190))

        mn = min(self._points)
        mx = max(self._points)
        span = (mx - mn) if (mx - mn) > 1e-6 else 1.0
        pad_x, pad_y = 6.0, 5.0
        usable_w = max(1.0, w - 2.0 * pad_x - 26.0)
        usable_h = max(1.0, h - 2.0 * pad_y)
        n = len(self._points)

        coords = [
            QPointF(
                pad_x + (usable_w * i / max(1, n - 1)),
                pad_y + usable_h * (1.0 - (val - mn) / span),
            )
            for i, val in enumerate(self._points)
        ]
        rising = self._points[-1] >= self._points[0]
        line_col = QColor("#34d399") if rising else QColor("#f87171")
        fill_col = QColor(52, 211, 153, 55) if rising else QColor(248, 113, 113, 55)

        fill_path = QPainterPath()
        fill_path.moveTo(coords[0].x(), h - pad_y)
        for pt in coords:
            fill_path.lineTo(pt)
        fill_path.lineTo(coords[-1].x(), h - pad_y)
        fill_path.closeSubpath()
        p.fillPath(fill_path, fill_col)

        stroke_path = QPainterPath()
        stroke_path.moveTo(coords[0])
        for pt in coords[1:]:
            stroke_path.lineTo(pt)
        p.setPen(QPen(line_col, 1.8))
        p.drawPath(stroke_path)

        p.setPen(line_col)
        p.drawText(int(w - 24), int(h * 0.65), "7d")
        p.end()


def snap_rect_to_screen_edges(rect: QRect, avail: QRect, threshold: int = 16) -> QPoint:
    """Imanta magnéticamente una ventana a los bordes del monitor si está dentro de `threshold` px."""
    x = rect.x()
    y = rect.y()
    w = rect.width()
    h = rect.height()
    right_edge = avail.x() + avail.width()
    bottom_edge = avail.y() + avail.height()
    if abs(x - avail.x()) <= threshold:
        x = avail.x()
    elif abs((x + w) - right_edge) <= threshold:
        x = right_edge - w
    if abs(y - avail.y()) <= threshold:
        y = avail.y()
    elif abs((y + h) - bottom_edge) <= threshold:
        y = bottom_edge - h
    x = max(avail.x(), min(x, right_edge - min(w, avail.width())))
    y = max(avail.y(), min(y, bottom_edge - min(h, avail.height())))
    return QPoint(x, y)

from .campaign_data import ZoneTip
from .icon_manager import IconManager
from .item_evaluator import (
    EQUIPMENT_SLOT_LABELS,
    DetailedItem,
    ItemEvaluationReport,
    SlotUpgradeComparison,
    detect_dont_undersell_warning,
    detect_high_value_mods,
    format_affix_summary_badge,
    format_build_damage_types,
)
from .models import BuildGuide, BuildStage, CharacterState
from .phase_progress import PhaseProgressReport
from .trade_api import TradeSearchResult
from .ui_text_utils import _clear_layout as _wipe_layout, _split_title_and_subtitle as _split_clean_title

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020


def _fmt_dec(val: float) -> str:
    return f"{val:.1f}".replace(".", ",")


def _clamp_popup_pos(x: int, y: int, w: int, h: int) -> QPoint:
    """Garantiza que la posición guardada de una tarjeta flotante quede dentro de un monitor visible."""
    pt = QPoint(int(x), int(y))
    screen = QGuiApplication.screenAt(QPoint(int(x) + max(10, w // 2), int(y) + 20)) or QGuiApplication.primaryScreen()
    if screen is None:
        return pt
    sg = screen.availableGeometry()
    cx = max(sg.left() + 8, min(int(x), sg.right() - max(80, w) - 8))
    cy = max(sg.top() + 8, min(int(y), sg.bottom() - max(60, h) - 8))
    return QPoint(cx, cy)


class UpgradeAlertPopup(QWidget):
    """
    Tarjeta flotante de alerta automática de mejora de equipo (estilo '¡MEJORA +104,8%! — CAMBIAR'):
    - Borde esmeralda brillante cuando el ítem supera a tu pieza equipada en esa ranura.
    - Muestra nombre del objeto con su color de rareza, pieza reemplazada (Score A -> B),
      comparativa línea por línea (+verde / -rojo) y acciones rápidas (equipar/ignorar/buscar/copiar).
    """

    def __init__(
        self,
        on_confirm_equip: Callable[[DetailedItem, float, str], None],
        on_ignore_item: Callable[[DetailedItem], None],
        on_copy_search: Optional[Callable[[DetailedItem], None]] = None,
        on_search_market: Optional[Callable[[DetailedItem], None]] = None,
        on_open_trade: Optional[Callable[[str], None]] = None,
        on_recheck_custom_mods: Optional[Callable[..., None]] = None,
        on_position_changed: Optional[Callable[[int, int], None]] = None,
    ) -> None:
        super().__init__(None)
        self.on_confirm_equip = on_confirm_equip
        self.on_ignore_item = on_ignore_item
        self.on_copy_search = on_copy_search
        self.on_search_market = on_search_market
        self.on_open_trade = on_open_trade
        self.on_recheck_custom_mods = on_recheck_custom_mods
        self.on_position_changed = on_position_changed
        self._mod_checkboxes: list[tuple[str, QCheckBox]] = []

        self._current_item: Optional[DetailedItem] = None
        self._current_score: float = 0.0
        self._current_slot_key: str = ""
        self._last_trade_url: str = ""
        self._drag_offset: Optional[QPoint] = None
        self._did_drag: bool = False
        self._saved_pos: Optional[tuple[int, int]] = None
        self._auto_hide_ms: int = 24_000
        self._comp_equipped: Optional[SlotUpgradeComparison] = None
        self._comp_vs_prev: Optional[SlotUpgradeComparison] = None
        self._showing_vs_prev: bool = False
        self._extra_html_saved: str = ""

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setWindowTitle("PoE 2 Companion — Tasador F9")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setMinimumWidth(420)
        self.setMaximumWidth(500)

        self._auto_hide_timer = QTimer(self)
        self._auto_hide_timer.setSingleShot(True)
        self._auto_hide_timer.timeout.connect(self.hide)

        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self.card = QFrame(self)
        self.card.setObjectName("UpgradeCardRoot")
        self.card.setStyleSheet(
            """
            QFrame#UpgradeCardRoot {
                background-color: rgba(13, 16, 22, 246);
                border: 1.5px solid #34d399;
                border-radius: 12px;
            }
            QLabel {
                background: transparent;
                font-family: "Segoe UI", sans-serif;
            }
            """
        )
        outer.addWidget(self.card)

        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(16, 13, 16, 13)
        lay.setSpacing(6)

        # Fila 1: ¡MEJORA +X%! — CAMBIAR  |  ANILLO 1
        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(8)
        self.lbl_headline = QLabel("¡MEJORA! — CAMBIAR")
        self.lbl_headline.setStyleSheet("color: #4ade80; font-size: 14px; font-weight: 900;")
        hdr_row.addWidget(self.lbl_headline, 1)

        self.lbl_slot = QLabel("ANILLO 1")
        self.lbl_slot.setStyleSheet("color: #d9a05b; font-size: 12px; font-weight: 800;")
        hdr_row.addWidget(self.lbl_slot)

        self.btn_ignore = QPushButton("✕")
        self.btn_ignore.setFixedSize(24, 24)
        self.btn_ignore.setToolTip("Cerrar / ignorar este objeto")
        self.btn_ignore.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_ignore.setStyleSheet(
            """
            QPushButton {
                background-color: #262b36;
                color: #d1d5db;
                border: 1px solid #3f4656;
                border-radius: 5px;
                padding: 0px;
                font-size: 12px;
                font-weight: 800;
            }
            QPushButton:hover { background-color: #3f262a; color: #fecaca; border-color: #f87171; }
            """
        )
        self.btn_ignore.clicked.connect(self._handle_ignore)
        hdr_row.addWidget(self.btn_ignore)
        lay.addLayout(hdr_row)

        # Fila 2: Nombre del objeto según rareza
        self.lbl_item_name = QLabel("")
        self.lbl_item_name.setWordWrap(True)
        self.lbl_item_name.setStyleSheet("color: #8da2fb; font-size: 15px; font-weight: 800;")
        lay.addWidget(self.lbl_item_name)

        # Fila 3: Pieza guardada contra la que se compara (resaltada para detectar rápido si quedó vieja)
        self.lbl_replaces = QLabel("")
        self.lbl_replaces.setWordWrap(True)
        self.lbl_replaces.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_replaces.setStyleSheet(
            "background-color: #1f1c16; border: 1px solid #6b5328; border-radius: 6px; "
            "color: #e5dcc8; font-size: 11.5px; padding: 4px 8px;"
        )
        lay.addWidget(self.lbl_replaces)

        # Fila 4: Daño que busca la build (para no recomendar fuego en una build de rayo)
        self.lbl_damage = QLabel("")
        self.lbl_damage.setWordWrap(True)
        self.lbl_damage.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_damage.setStyleSheet("font-size: 11px; color: #93c5fd;")
        lay.addWidget(self.lbl_damage)

        # Fila 5: Razón verde/ámbar de por qué se recomienda (o no) el cambio
        self.lbl_reason = QLabel("")
        self.lbl_reason.setWordWrap(True)
        self.lbl_reason.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_reason.setStyleSheet("font-size: 11px; font-weight: 700;")
        lay.addWidget(self.lbl_reason)

        # Fila 5b: Prefijos/Sufijos abiertos y Tiers (Ctrl+Alt+C / F9)
        self.lbl_affix_summary = QLabel("")
        self.lbl_affix_summary.setWordWrap(True)
        self.lbl_affix_summary.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_affix_summary.setStyleSheet(
            "color:#bae6fd; background:rgba(14,42,58,190); border:1px solid #38bdf8; "
            "border-radius:5px; padding:3px 7px; font-size:10.5px; font-weight:700;"
        )
        self.lbl_affix_summary.hide()
        lay.addWidget(self.lbl_affix_summary)

        # Fila 5c: Alertas globales de resistencias/atributos/Spirit al cambiar pieza
        self.lbl_global_alerts = QLabel("")
        self.lbl_global_alerts.setWordWrap(True)
        self.lbl_global_alerts.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_global_alerts.setStyleSheet(
            "color:#fecaca; background:rgba(68,18,18,210); border:1px solid #f87171; "
            "border-radius:5px; padding:4px 7px; font-size:10.5px; font-weight:700;"
        )
        self.lbl_global_alerts.hide()
        lay.addWidget(self.lbl_global_alerts)

        # Contenedor de diferencias (+Verde / -Rojo)
        self.diffs_wrap = QWidget()
        self.diffs_lay = QVBoxLayout(self.diffs_wrap)
        self.diffs_lay.setContentsMargins(0, 4, 0, 4)
        self.diffs_lay.setSpacing(3)
        lay.addWidget(self.diffs_wrap)

        # Línea opcional de precio o aviso para otro PJ
        self.lbl_extra_info = QLabel("")
        self.lbl_extra_info.setWordWrap(True)
        self.lbl_extra_info.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_extra_info.setStyleSheet("font-size: 11px; color: #fcd34d;")
        self.lbl_extra_info.hide()
        lay.addWidget(self.lbl_extra_info)

        # Botones inferiores en 2 filas limpias (cero recorte de texto)
        primary_row = QHBoxLayout()
        primary_row.setSpacing(6)

        self.btn_equip = QPushButton("📌 Guardar en Mi Equipo (F10)")
        self.btn_equip.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_equip.setStyleSheet(
            """
            QPushButton {
                background-color: #1f7a4c;
                color: #ffffff;
                border: 1px solid #34d399;
                border-radius: 5px;
                padding: 6px 12px;
                font-size: 11px;
                font-weight: 800;
            }
            QPushButton:hover { background-color: #25965d; }
            """
        )
        self.btn_equip.clicked.connect(self.confirm_current_equip)
        primary_row.addWidget(self.btn_equip, 1)

        self.btn_compare_prev = QPushButton("⚖️ vs F9 anterior")
        self.btn_compare_prev.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_compare_prev.setToolTip("Alternar comparativa entre tu equipo equipado y el último objeto evaluado con F9 en la misma ranura")
        self.btn_compare_prev.setStyleSheet(
            """
            QPushButton {
                background-color: #1e293b;
                color: #93c5fd;
                border: 1px solid #3b82f6;
                border-radius: 5px;
                padding: 6px 9px;
                font-size: 10.5px;
                font-weight: 800;
            }
            QPushButton:hover { background-color: #253652; }
            """
        )
        self.btn_compare_prev.clicked.connect(self.toggle_compare_previous)
        self.btn_compare_prev.hide()
        primary_row.addWidget(self.btn_compare_prev)
        lay.addLayout(primary_row)

        market_row = QHBoxLayout()
        market_row.setSpacing(6)

        self.btn_search = QPushButton("🔍 Buscar mejora")
        self.btn_search.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_search.setObjectName("PrimaryBtn")
        self.btn_search.clicked.connect(self._handle_search_market)
        market_row.addWidget(self.btn_search, 1)

        self.btn_copy = QPushButton("📋 Copiar búsqueda")
        self.btn_copy.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_copy.setToolTip("Copia los atributos recomendados para buscar esta mejora en Trade")
        self.btn_copy.clicked.connect(self._handle_copy_search)
        market_row.addWidget(self.btn_copy, 1)

        self.btn_trade = QPushButton("🌐 Trade")
        self.btn_trade.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_trade.setEnabled(False)
        self.btn_trade.clicked.connect(self._handle_open_trade)
        market_row.addWidget(self.btn_trade)

        self.btn_toggle_mods = QPushButton("🎛️ Mods")
        self.btn_toggle_mods.setCheckable(True)
        self.btn_toggle_mods.setToolTip("Elige qué mods y % mínimo usar para re-tasar (estilo EE2)")
        self.btn_toggle_mods.toggled.connect(self._on_toggle_mods_panel)
        market_row.addWidget(self.btn_toggle_mods)
        lay.addLayout(market_row)

        self.lbl_value_mods = QLabel("")
        self.lbl_value_mods.setWordWrap(True)
        self.lbl_value_mods.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_value_mods.setStyleSheet(
            "color:#fde68a; background:rgba(120,76,12,70); border:1px solid #d49b3c; "
            "border-radius:5px; padding:3px 7px; font-size:10.5px; font-weight:700;"
        )
        self.lbl_value_mods.hide()
        lay.addWidget(self.lbl_value_mods)

        self.mods_panel = QFrame()
        self.mods_panel.setStyleSheet(
            "QFrame { background: rgba(20, 24, 34, 220); border: 1px solid #3f485c; border-radius: 6px; }"
        )
        mp_lay = QVBoxLayout(self.mods_panel)
        mp_lay.setContentsMargins(8, 6, 8, 6)
        mp_lay.setSpacing(4)
        self.mods_checks_lay = QGridLayout()
        self.mods_checks_lay.setSpacing(4)
        mp_lay.addLayout(self.mods_checks_lay)
        mp_ctrl = QHBoxLayout()
        mp_ctrl.addWidget(QLabel("<span style='color:#cbd5e1;font-size:10.5px;'>Mínimo:</span>"))
        self.cmb_mod_ratio = QComboBox()
        self.cmb_mod_ratio.addItem("80%", 0.80)
        self.cmb_mod_ratio.addItem("85%", 0.85)
        self.cmb_mod_ratio.addItem("90%", 0.90)
        self.cmb_mod_ratio.addItem("100%", 1.00)
        self.cmb_mod_ratio.setCurrentIndex(1)
        mp_ctrl.addWidget(self.cmb_mod_ratio)
        mp_ctrl.addStretch(1)
        self.btn_recheck_mods = QPushButton("🔄 Re-tasar")
        self.btn_recheck_mods.setObjectName("PrimaryBtn")
        self.btn_recheck_mods.clicked.connect(self._handle_recheck_custom_mods)
        mp_ctrl.addWidget(self.btn_recheck_mods)
        mp_lay.addLayout(mp_ctrl)

        mp_extra = QHBoxLayout()
        mp_extra.setSpacing(5)
        self.spn_mod_ilvl = QSpinBox()
        self.spn_mod_ilvl.setRange(0, 84)
        self.spn_mod_ilvl.setSpecialValueText("iLvl: Cualq.")
        self.spn_mod_ilvl.setPrefix("iLvl ≥ ")
        self.spn_mod_ilvl.setStyleSheet("font-size:10px;")
        mp_extra.addWidget(self.spn_mod_ilvl, 1)

        self.cmb_mod_corrupted = QComboBox()
        self.cmb_mod_corrupted.addItem("Corrupto: Cualq.", "any")
        self.cmb_mod_corrupted.addItem("No corrupto", "false")
        self.cmb_mod_corrupted.addItem("Corrupto", "true")
        self.cmb_mod_corrupted.setStyleSheet("font-size:10px;")
        mp_extra.addWidget(self.cmb_mod_corrupted, 1)

        self.cmb_mod_online = QComboBox()
        self.cmb_mod_online.addItem("Online", "online")
        self.cmb_mod_online.addItem("Todos", "any")
        self.cmb_mod_online.setStyleSheet("font-size:10px;")
        mp_extra.addWidget(self.cmb_mod_online)
        mp_lay.addLayout(mp_extra)
        self.mods_panel.hide()
        lay.addWidget(self.mods_panel)

    def _on_toggle_mods_panel(self, checked: bool) -> None:
        self.mods_panel.setVisible(bool(checked))
        self.adjustSize()

    def _populate_mod_checkboxes(self, item: DetailedItem) -> None:
        _wipe_layout(self.mods_checks_lay)
        self._mod_checkboxes.clear()
        st = item.stats_extracted or {}
        alias_specs = (
            ("spell_gem_levels", "spell_gems", "+N Hechizos"),
            ("melee_gem_levels", "melee_gems", "+N Melee"),
            ("proj_gem_levels", "proj_gems", "+N Proyectiles"),
            ("minion_gem_levels", "minion_gems", "+N Esbirros"),
            ("spirit", "spirit", "Spirit"),
            ("all_attr", "all_attr", "Todos Atrib."),
            ("life", "total_life", "Vida"),
            ("total_ele_res", "total_ele_res", "Res. Ele."),
            ("chaos_res", "chaos_res", "Res. Caos"),
            ("move_speed", "move_speed", "Move Speed"),
            ("attack_speed", "attack_speed", "Vel. Ataque"),
            ("cast_speed", "cast_speed", "Vel. Hechizo"),
            ("crit_bonus", "crit_bonus", "Crit Bonus"),
            ("es_flat", "total_es", "ES plano"),
            ("flat_phys", "flat_phys_attacks", "Físico plano"),
            ("phys_pct", "phys_pct", "% Físico"),
        )
        added = 0
        for st_key, alias, lbl in alias_specs:
            val = float(st.get(st_key, 0.0) or 0.0)
            if val <= 0:
                continue
            if item.is_weapon and st_key in ("attack_speed", "flat_phys"):
                continue
            cb = QCheckBox(f"{lbl} ({int(round(val))})")
            cb.setChecked(added < 3)
            cb.setStyleSheet("color:#e5e7eb; font-size:10.5px; background:transparent; border:none;")
            self.mods_checks_lay.addWidget(cb, added // 2, added % 2)
            self._mod_checkboxes.append((alias, cb))
            added += 1
            if added >= 6:
                break
        self.btn_toggle_mods.setVisible(added > 0)
        if added == 0:
            self.btn_toggle_mods.setChecked(False)
            self.mods_panel.hide()

    def _handle_recheck_custom_mods(self) -> None:
        if self._current_item is None or self.on_recheck_custom_mods is None:
            return
        selected = [alias for alias, cb in self._mod_checkboxes if cb.isChecked()]
        ratio = float(self.cmb_mod_ratio.currentData() or 0.85)
        min_ilvl = int(self.spn_mod_ilvl.value()) if hasattr(self, "spn_mod_ilvl") else 0
        corr_opt = str(self.cmb_mod_corrupted.currentData() or "any") if hasattr(self, "cmb_mod_corrupted") else "any"
        online_opt = str(self.cmb_mod_online.currentData() or "online") if hasattr(self, "cmb_mod_online") else "online"
        try:
            self.on_recheck_custom_mods(self._current_item, selected, ratio, min_ilvl, corr_opt, online_opt)
        except TypeError:
            self.on_recheck_custom_mods(self._current_item, selected, ratio)

    def show_comparison(
        self,
        item: DetailedItem,
        comp: SlotUpgradeComparison,
        extra_html: str = "",
        anchor_pos: Optional[QPoint] = None,
        vs_prev_comp: Optional[SlotUpgradeComparison] = None,
    ) -> None:
        self._comp_equipped = comp
        self._comp_vs_prev = vs_prev_comp
        self._showing_vs_prev = False
        self._extra_html_saved = extra_html
        if hasattr(self, "btn_compare_prev"):
            if vs_prev_comp is not None:
                self.btn_compare_prev.setText("⚖️ vs F9 anterior")
                self.btn_compare_prev.show()
            else:
                self.btn_compare_prev.hide()
        self._render_comparison_data(item, comp, extra_html=extra_html, anchor_pos=anchor_pos, is_vs_prev=False)

    def toggle_compare_previous(self) -> bool:
        """Alterna entre comparar contra el equipo guardado y contra el último F9 de la misma ranura."""
        if self._current_item is None or self._comp_equipped is None or self._comp_vs_prev is None:
            return False
        self._showing_vs_prev = not self._showing_vs_prev
        target_comp = self._comp_vs_prev if self._showing_vs_prev else self._comp_equipped
        self.btn_compare_prev.setText("🛡️ vs Mi Equipo" if self._showing_vs_prev else "⚖️ vs F9 anterior")
        self._render_comparison_data(
            self._current_item, target_comp, extra_html=self._extra_html_saved, is_vs_prev=self._showing_vs_prev
        )
        return self._showing_vs_prev

    def _render_comparison_data(
        self,
        item: DetailedItem,
        comp: SlotUpgradeComparison,
        extra_html: str = "",
        anchor_pos: Optional[QPoint] = None,
        is_vs_prev: bool = False,
    ) -> None:
        self._current_item = item
        self._current_score = comp.new_score
        self._current_slot_key = comp.slot_key
        self._last_trade_url = ""
        if hasattr(self, "btn_trade"):
            self.btn_trade.setEnabled(False)

        if comp.is_upgrade:
            border_col = "#34d399"
            head_col = "#4ade80"
            sign = "+" if comp.pct_improvement >= 0 else ""
            pct_str = _fmt_dec(comp.pct_improvement)
            self.lbl_headline.setText(f"¡MEJORA {sign}{pct_str}%! — CAMBIAR")
        else:
            border_col = "#f59e0b" if comp.new_score >= comp.old_score - 5 else "#ef4444"
            head_col = "#fbbf24" if comp.new_score >= comp.old_score - 5 else "#f87171"
            pct_str = _fmt_dec(comp.pct_improvement)
            sign = "+" if comp.pct_improvement >= 0 else ""
            tag = "SIMILAR" if abs(comp.new_score - comp.old_score) <= 5 else "NO MEJORA"
            self.lbl_headline.setText(f"{tag} ({sign}{pct_str}%)")

        self.card.setStyleSheet(
            f"""
            QFrame#UpgradeCardRoot {{
                background-color: rgba(13, 16, 22, 246);
                border: 1.5px solid {border_col};
                border-radius: 12px;
            }}
            QLabel {{
                background: transparent;
                font-family: "Segoe UI", sans-serif;
            }}
            """
        )
        self.lbl_headline.setStyleSheet(f"color: {head_col}; font-size: 14px; font-weight: 900;")
        self.lbl_slot.setText(comp.slot_label)

        r_low = item.rarity.lower()
        name_col = (
            "#ff9b4e"
            if r_low.startswith("uniq")
            else ("#fde047" if r_low.startswith("rar") else "#8da2fb")
        )
        disp_name = item.name or item.base_type
        if item.base_type and item.name and item.base_type.lower() not in item.name.lower():
            disp_name = f"{item.name} ({item.base_type})"
        self.lbl_item_name.setText(disp_name)
        self.lbl_item_name.setStyleSheet(f"color: {name_col}; font-size: 15px; font-weight: 800;")

        rep_name = _esc(comp.replaced_name)
        has_eq_piece = bool(comp.replaced_name) and (
            "ranura vacía" not in comp.replaced_name.lower()
            and "sin fijar" not in comp.replaced_name.lower()
        )
        hint_html = (
            "<br><span style='color:#a89f8e;font-size:10px;'>Si ya cambiaste esta pieza en PoE 2, pulsa F10 sobre tu pieza actual.</span>"
            if has_eq_piece
            else ""
        )
        cmp_hdr = "⚖️ <b>Comparando 2 ítems (F9):</b> " if is_vs_prev else "⚖️ <b>Comparando contra tu equipo guardado:</b> "
        self.lbl_replaces.setText(
            f"{cmp_hdr}"
            f"<b style='color:#ffd98a;'>{rep_name}</b> "
            f"<span style='color:#cbd5e1;'>(Score {_fmt_dec(comp.old_score)} → {_fmt_dec(comp.new_score)})</span>"
            f"{hint_html}"
        )

        self.lbl_damage.setText(
            "🎯 <b>Daño buscado:</b> "
            + _esc(format_build_damage_types(comp.build_damage_types))
        )
        self.lbl_damage.show()

        if comp.reasons:
            reason_col = "#86efac" if comp.is_upgrade else "#fbbf24"
            reason_icon = "✅" if comp.is_upgrade else "⚠️"
            reason_txt = " • ".join(comp.reasons[:2])
            self.lbl_reason.setText(
                f"<span style='color:{reason_col};'>{reason_icon} Por qué: {_esc(reason_txt)}</span>"
            )
            self.lbl_reason.show()
        else:
            self.lbl_reason.hide()

        affix_badge = format_affix_summary_badge(item)
        dont_undersell = detect_dont_undersell_warning(item)
        affix_parts = [p for p in (affix_badge, dont_undersell) if p]
        if affix_parts:
            self.lbl_affix_summary.setText("<br>".join(_esc(p) for p in affix_parts))
            self.lbl_affix_summary.show()
        else:
            self.lbl_affix_summary.hide()

        if getattr(comp, "global_alerts", None):
            self.lbl_global_alerts.setText("<br>".join(_esc(a) for a in comp.global_alerts[:3]))
            self.lbl_global_alerts.show()
        else:
            self.lbl_global_alerts.hide()

        _wipe_layout(self.diffs_lay)
        if comp.stat_diffs:
            for d in comp.stat_diffs:
                lbl_txt = re.sub(r"(\d)\.(\d)", r"\1,\2", d.text)
                if d.is_positive and not d.is_relevant:
                    lbl_txt += " (fuera de build)"
                    d_col = "#9ca3af"
                    d_weight = 500
                elif d.is_positive:
                    d_col = "#6ee7b7"
                    d_weight = 600
                else:
                    d_col = "#fca5a5"
                    d_weight = 600
                dl = QLabel(lbl_txt)
                dl.setStyleSheet(f"color: {d_col}; font-size: 12px; font-weight: {d_weight};")
                self.diffs_lay.addWidget(dl)
            self.diffs_wrap.show()
        else:
            self.diffs_wrap.hide()

        if extra_html:
            self.lbl_extra_info.setText(extra_html)
            self.lbl_extra_info.show()
        else:
            self.lbl_extra_info.hide()

        hv_badges = detect_high_value_mods(item) if not item.rarity.lower().startswith("uniq") else []
        if hv_badges:
            self.lbl_value_mods.setText("  •  ".join(_esc(b) for b in hv_badges))
            self.lbl_value_mods.show()
        else:
            self.lbl_value_mods.hide()
        self._populate_mod_checkboxes(item)

        self.adjustSize()

        if anchor_pos is not None and not self.isVisible():
            self.move(anchor_pos)
        elif self._saved_pos is not None and not self.isVisible():
            self.move(_clamp_popup_pos(self._saved_pos[0], self._saved_pos[1], self.width(), self.height()))
        else:
            screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
            if screen is not None:
                sg = screen.availableGeometry()
                if not self.isVisible():
                    tx = sg.x() + max(0, sg.width() - self.width() - 36)
                    ty = sg.y() + max(0, sg.height() - self.height() - 60)
                    self.move(tx, ty)
                else:
                    # Reajustar solo si al crecer se sale por abajo o por la derecha
                    cx, cy = self.x(), self.y()
                    max_x = sg.x() + max(0, sg.width() - self.width() - 12)
                    max_y = sg.y() + max(0, sg.height() - self.height() - 12)
                    if cx > max_x or cy > max_y:
                        self.move(min(cx, max_x), min(cy, max_y))

        self.show()
        self.raise_()
        self._auto_hide_ms = 24_000
        self._auto_hide_timer.start(self._auto_hide_ms)

    def enterEvent(self, event) -> None:
        self._auto_hide_timer.stop()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if self.isVisible():
            self._auto_hide_timer.start(max(5_000, int(getattr(self, "_auto_hide_ms", 24_000))))
        super().leaveEvent(event)

    def _handle_copy_search(self) -> None:
        if self._current_item is not None and self.on_copy_search is not None:
            self.on_copy_search(self._current_item)

    def _handle_search_market(self) -> None:
        if self._current_item is not None and self.on_search_market is not None:
            self.on_search_market(self._current_item)

    def _handle_open_trade(self) -> None:
        if self._last_trade_url and self.on_open_trade is not None:
            self.on_open_trade(self._last_trade_url)

    def append_market_price_line(self, res: TradeSearchResult) -> None:
        if not self.isVisible():
            return
        self._last_trade_url = str(getattr(res, "trade_url", "") or "")
        self.btn_trade.setEnabled(bool(self._last_trade_url))
        p_txt = (
            f"💰 Mercado: Real <b style='color:#7ee787;'>{_esc(res.median_price_label)}</b> "
            f"| Mín <b style='color:#fde047;'>{_esc(res.min_price_label)}</b> ({res.total_found})"
        )
        cur = self.lbl_extra_info.text()
        # avoid duplicating market line
        if "💰 Mercado:" in cur:
            lines = [ln for ln in cur.split("<br>") if "💰 Mercado:" not in ln]
            cur = "<br>".join([ln for ln in lines if ln])
        self.lbl_extra_info.setText(f"{cur}<br>{p_txt}" if cur else p_txt)
        self.lbl_extra_info.show()
        self.adjustSize()

    def confirm_current_equip(self) -> bool:
        if not self.isVisible() or self._current_item is None:
            return False
        it = self._current_item
        sc = self._current_score
        sk = self._current_slot_key
        self.hide()
        self.on_confirm_equip(it, sc, sk)
        return True

    def _handle_ignore(self) -> None:
        it = self._current_item
        self.hide()
        if it is not None:
            self.on_ignore_item(it)

    def enterEvent(self, event) -> None:
        self._auto_hide_timer.stop()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if self.isVisible():
            self._auto_hide_timer.start(max(5_000, int(getattr(self, "_auto_hide_ms", 18_000))))
        super().leaveEvent(event)

    def set_saved_position(self, pos: Optional[tuple[int, int]]) -> None:
        self._saved_pos = (int(pos[0]), int(pos[1])) if pos is not None else None

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._did_drag = False
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self._did_drag = True
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._did_drag:
            self._saved_pos = (self.x(), self.y())
            if self.on_position_changed is not None:
                self.on_position_changed(self.x(), self.y())
        self._did_drag = False
        self._drag_offset = None
        super().mouseReleaseEvent(event)


def format_quick_price_tag(res: Optional[TradeSearchResult]) -> str:
    """Extrae una etiqueta '~price X currency' lista para pegar en la pestaña de venta de PoE 2."""
    if res is None:
        return ""
    for raw in (res.median_price_label, res.min_price_label):
        s = str(raw or "").strip()
        m = re.search(r"(\d+(?:[.,]\d+)?)\s*([a-zA-Z]+)", s)
        if m:
            amt = m.group(1).replace(",", ".")
            cur = m.group(2).lower()
            cur_map = {
                "div": "divine",
                "divine": "divine",
                "ex": "exalted",
                "exa": "exalted",
                "exalted": "exalted",
                "chaos": "chaos",
                "c": "chaos",
                "alch": "alch",
                "alchemy": "alch",
                "regal": "regal",
                "vaal": "vaal",
            }
            cur_norm = cur_map.get(cur, cur)
            return f"~price {amt} {cur_norm}"
    return ""


def _parse_price_to_ex_hint(price_label: str) -> float:
    s = str(price_label or "").lower()
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*([a-z]+)", s)
    if not m:
        return 0.0
    val = float(m.group(1).replace(",", "."))
    cur = m.group(2)
    if cur.startswith("div"):
        return val * 60.0
    if cur.startswith("ex"):
        return val
    if cur.startswith("chaos"):
        return val * 0.5
    return 0.0


def classify_f9_verdict(
    res: Optional[TradeSearchResult],
    report: Optional[ItemEvaluationReport] = None,
) -> tuple[str, str, str]:
    """Devuelve (etiqueta_veredicto, color_texto, color_fondo) para el semáforo instantáneo F9."""
    ex_hint = 0.0
    if res is not None:
        ex_hint = _parse_price_to_ex_hint(res.median_price_label or res.min_price_label)
    if ex_hint >= 5.0:
        return ("🔥 VENDER — Alto valor", "#fde68a", "#451a03")
    if report is not None:
        comp = getattr(report, "slot_comparison", None)
        af = getattr(report, "active_fit", None)
        if (comp is not None and comp.is_upgrade) or (af is not None and af.score >= 66):
            return ("✅ MEJORA / MUY BUENO", "#86efac", "#064e3b")
        if getattr(report, "best_alt_fit", None) is not None:
            return ("💡 GUARDAR PARA OTRO PJ", "#93c5fd", "#0c2d48")
        if ex_hint < 5.0 and getattr(report, "item", None) is not None:
            if detect_dont_undersell_warning(report.item):
                return ("💎 NO LO REGALES — Crafteable / T1-T2", "#fde047", "#422006")
    if ex_hint >= 2.0:
        return ("💰 VENDIBLE", "#fcd34d", "#3b2307")
    return ("🗑️ NPC / DESENCANTAR", "#cbd5e1", "#1e293b")


class PriceCheckToastPopup(QWidget):
    """
    Tarjeta flotante independiente para resultados de tasación F9 (Djinn Barya, Currency,
    Gemas, Omens, Jewels, errores o cualquier objeto) cuando F7/Mini-HUD está oculto o compactado.
    Incluye semáforo de veredicto, historial rápido (10 últimos F9) y copia de '~price X currency'.
    Nunca roba foco a Path of Exile 2 (WA_ShowWithoutActivating).
    """

    def __init__(
        self,
        on_open_trade: Optional[Callable[[str], None]] = None,
        on_add_to_session: Optional[Callable[[str, float], None]] = None,
        on_position_changed: Optional[Callable[[int, int], None]] = None,
    ) -> None:
        super().__init__(None)
        self.on_open_trade = on_open_trade
        self.on_add_to_session = on_add_to_session
        self.on_position_changed = on_position_changed
        self._saved_pos: Optional[tuple[int, int]] = None
        self._drag_offset: Optional[QPoint] = None
        self._did_drag: bool = False
        self._auto_hide_ms: int = 18_000
        self._last_trade_url: str = ""
        self._last_eval_html: str = ""
        self._last_report: Optional[ItemEvaluationReport] = None
        self._last_quick_price: str = ""
        self._last_session_label: str = ""
        self._last_session_ex: float = 0.0
        self._last_sparkline: list[float] = []
        self._history: list[dict] = []
        self._history_idx: int = -1

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setWindowTitle("PoE 2 Companion — Tasador F9")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setMinimumWidth(365)
        self.setMaximumWidth(470)

        self._auto_hide_timer = QTimer(self)
        self._auto_hide_timer.setSingleShot(True)
        self._auto_hide_timer.timeout.connect(self.hide)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self.card = QFrame(self)
        self.card.setObjectName("PriceToastRoot")
        self.card.setStyleSheet(
            """
            QFrame#PriceToastRoot {
                background-color: rgba(14, 16, 24, 246);
                border: 1.5px solid #e58538;
                border-radius: 11px;
            }
            QLabel { background: transparent; font-family: "Segoe UI", sans-serif; }
            """
        )
        outer.addWidget(self.card)

        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(13, 10, 13, 10)
        lay.setSpacing(6)

        self.lbl_verdict = QLabel("")
        self.lbl_verdict.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_verdict.setStyleSheet(
            "background:#1e293b; color:#cbd5e1; border-radius:5px; padding:3px 8px; font-size:11px; font-weight:900;"
        )
        self.lbl_verdict.hide()
        lay.addWidget(self.lbl_verdict)

        hdr = QHBoxLayout()
        hdr.setSpacing(6)
        self.lbl_title = QLabel("💰 Tasador PoE 2 (F9)")
        self.lbl_title.setWordWrap(True)
        self.lbl_title.setStyleSheet("color: #ffb06e; font-size: 13px; font-weight: 800;")
        hdr.addWidget(self.lbl_title, 1)

        self.btn_hist_prev = QPushButton("◀")
        self.btn_hist_prev.setFixedSize(22, 22)
        self.btn_hist_prev.setToolTip("Tasación anterior")
        self.btn_hist_prev.clicked.connect(lambda: self._step_history(-1))
        self.btn_hist_prev.hide()
        hdr.addWidget(self.btn_hist_prev)

        self.lbl_hist_pos = QLabel("")
        self.lbl_hist_pos.setStyleSheet("color:#9ca3af; font-size:10px; font-weight:700;")
        self.lbl_hist_pos.hide()
        hdr.addWidget(self.lbl_hist_pos)

        self.btn_hist_next = QPushButton("▶")
        self.btn_hist_next.setFixedSize(22, 22)
        self.btn_hist_next.setToolTip("Tasación siguiente")
        self.btn_hist_next.clicked.connect(lambda: self._step_history(1))
        self.btn_hist_next.hide()
        hdr.addWidget(self.btn_hist_next)

        btn_x = QPushButton("✕")
        btn_x.setFixedSize(24, 22)
        btn_x.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_x.setStyleSheet("font-size: 11px; font-weight: 800; padding: 0px;")
        btn_x.clicked.connect(self.hide)
        hdr.addWidget(btn_x)
        lay.addLayout(hdr)

        self.lbl_body = QLabel("")
        self.lbl_body.setWordWrap(True)
        self.lbl_body.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_body.setStyleSheet("color: #ece5d8; font-size: 11.5px;")
        lay.addWidget(self.lbl_body)

        self.sparkline_widget = _MiniSparklineWidget(self.card)
        lay.addWidget(self.sparkline_widget)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        self.btn_trade = QPushButton("🌐 Abrir en Trade")
        self.btn_trade.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_trade.setEnabled(False)
        self.btn_trade.setStyleSheet(
            """
            QPushButton {
                background-color: #1d3557; color: #dbeafe; border: 1px solid #3b82f6;
                border-radius: 5px; padding: 5px 10px; font-size: 11px; font-weight: 700;
            }
            QPushButton:hover { background-color: #264673; }
            QPushButton:disabled { background-color: #1f2430; color: #6b7280; border-color: #374151; }
            """
        )
        self.btn_trade.clicked.connect(self._handle_open_trade)
        btn_row.addWidget(self.btn_trade, 1)

        self.btn_copy_price = QPushButton("🏷️ ~price")
        self.btn_copy_price.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_copy_price.setEnabled(False)
        self.btn_copy_price.setToolTip("Copia '~price X currency' para pegar en tu pestaña de venta")
        self.btn_copy_price.setStyleSheet(
            """
            QPushButton {
                background-color: #3b2a14; color: #fde68a; border: 1px solid #d97706;
                border-radius: 5px; padding: 5px 9px; font-size: 11px; font-weight: 700;
            }
            QPushButton:hover { background-color: #4f3718; }
            QPushButton:disabled { background-color: #1f2430; color: #6b7280; border-color: #374151; }
            """
        )
        self.btn_copy_price.clicked.connect(self._handle_copy_price)
        btn_row.addWidget(self.btn_copy_price)

        self.btn_add_session = QPushButton("💰 +Sesión")
        self.btn_add_session.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_add_session.setEnabled(False)
        self.btn_add_session.setToolTip("Suma el valor estimado de este drop a tu sesión (Ex/h y Div/h)")
        self.btn_add_session.setStyleSheet(
            """
            QPushButton {
                background-color: #143326; color: #86efac; border: 1px solid #22c55e;
                border-radius: 5px; padding: 5px 8px; font-size: 11px; font-weight: 700;
            }
            QPushButton:hover { background-color: #1c4a36; }
            QPushButton:disabled { background-color: #1f2430; color: #6b7280; border-color: #374151; }
            """
        )
        self.btn_add_session.clicked.connect(self._handle_add_session)
        btn_row.addWidget(self.btn_add_session)

        self.btn_close = QPushButton("Cerrar")
        self.btn_close.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_close.setStyleSheet(
            """
            QPushButton {
                background-color: #262b36; color: #d1d5db; border: 1px solid #3f4656;
                border-radius: 5px; padding: 5px 12px; font-size: 11px; font-weight: 700;
            }
            QPushButton:hover { background-color: #343b4a; }
            """
        )
        self.btn_close.clicked.connect(self.hide)
        btn_row.addWidget(self.btn_close)
        lay.addLayout(btn_row)

    def _handle_open_trade(self) -> None:
        if self._last_trade_url and self.on_open_trade is not None:
            self.on_open_trade(self._last_trade_url)

    def _handle_copy_price(self) -> None:
        if not self._last_quick_price:
            return
        if QApplication.instance():
            QApplication.clipboard().setText(self._last_quick_price)
        self.btn_copy_price.setText("✓ Copiado")
        QTimer.singleShot(1400, self, lambda: self.btn_copy_price.setText("🏷️ ~price"))

    def _handle_add_session(self) -> None:
        if self._last_session_ex <= 0 or self.on_add_to_session is None:
            return
        self.on_add_to_session(self._last_session_label or "Drop F9", self._last_session_ex)
        self.btn_add_session.setText("✓ Sumado")
        QTimer.singleShot(1400, self, lambda: self.btn_add_session.setText("💰 +Sesión"))

    def _set_verdict_pill(self, text: str, fg: str, bg: str) -> None:
        if not text:
            self.lbl_verdict.hide()
            return
        self.lbl_verdict.setText(text)
        self.lbl_verdict.setStyleSheet(
            f"background:{bg}; color:{fg}; border:1px solid {fg}; border-radius:5px; "
            "padding:3px 8px; font-size:11px; font-weight:900;"
        )
        self.lbl_verdict.show()

    def _update_history_nav(self) -> None:
        n = len(self._history)
        show = n >= 2
        self.btn_hist_prev.setVisible(show)
        self.btn_hist_next.setVisible(show)
        self.lbl_hist_pos.setVisible(show)
        if show:
            self.lbl_hist_pos.setText(f"{self._history_idx + 1}/{n}")
            self.btn_hist_prev.setEnabled(self._history_idx > 0)
            self.btn_hist_next.setEnabled(self._history_idx < n - 1)

    def _step_history(self, delta: int) -> None:
        if not self._history:
            return
        new_i = max(0, min(len(self._history) - 1, self._history_idx + delta))
        if new_i == self._history_idx:
            return
        self._history_idx = new_i
        snap = self._history[new_i]
        self._last_trade_url = snap["trade_url"]
        self._last_quick_price = snap["quick_price"]
        self._last_session_label = snap.get("session_label", "")
        self._last_session_ex = float(snap.get("session_ex", 0.0) or 0.0)
        self._last_sparkline = list(snap.get("sparkline") or [])
        self.btn_trade.setEnabled(bool(self._last_trade_url))
        self.btn_copy_price.setEnabled(bool(self._last_quick_price))
        self.btn_add_session.setEnabled(self._last_session_ex > 0 and self.on_add_to_session is not None)
        self.sparkline_widget.set_points(self._last_sparkline)
        self.lbl_title.setText(snap["title"])
        self.lbl_title.setStyleSheet(snap["title_style"])
        self.lbl_body.setText(snap["body"])
        self._set_verdict_pill(*snap["verdict"])
        self._update_history_nav()
        self._auto_hide_timer.start(18_000)

    def enterEvent(self, event) -> None:
        self._auto_hide_timer.stop()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if self.isVisible():
            self._auto_hide_timer.start(max(5_000, int(getattr(self, "_auto_hide_ms", 18_000))))
        super().leaveEvent(event)

    def set_saved_position(self, pos: Optional[tuple[int, int]]) -> None:
        self._saved_pos = (int(pos[0]), int(pos[1])) if pos is not None else None

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._did_drag = False
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self._did_drag = True
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._did_drag:
            self._saved_pos = (self.x(), self.y())
            if self.on_position_changed is not None:
                self.on_position_changed(self.x(), self.y())
        self._did_drag = False
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    def _position_bottom_right(self, avoid_widget: Optional[QWidget] = None) -> None:
        self.adjustSize()
        if self._saved_pos is not None:
            self.move(_clamp_popup_pos(self._saved_pos[0], self._saved_pos[1], self.width(), self.height()))
            return
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        sg = screen.availableGeometry()
        x = max(sg.left() + 12, sg.right() - self.width() - 28)
        y = max(sg.top() + 12, sg.bottom() - self.height() - 56)
        if avoid_widget is not None and avoid_widget.isVisible():
            ag = avoid_widget.frameGeometry()
            if ag.intersects(QRect(x, y, self.width(), self.height())):
                y = max(sg.top() + 12, ag.top() - self.height() - 12)
        self.move(x, y)

    def show_message(
        self,
        message: str,
        title: str = "💰 Tasador PoE 2 (F9)",
        duration_ms: int = 8000,
        avoid_widget: Optional[QWidget] = None,
    ) -> None:
        self._last_eval_html = ""
        self._last_report = None
        self._last_trade_url = ""
        self._last_quick_price = ""
        self._last_session_ex = 0.0
        self._last_session_label = ""
        self._last_sparkline = []
        self.btn_trade.setEnabled(False)
        self.btn_copy_price.setEnabled(False)
        self.btn_add_session.setEnabled(False)
        self.btn_add_session.setText("💰 +Sesión")
        self.sparkline_widget.set_points([])
        self._set_verdict_pill("", "", "")
        self.lbl_title.setText(title)
        self.lbl_body.setText(f"<span style='color:#ffd8a8;'>{_esc(message)}</span>")
        self._update_history_nav()
        self._position_bottom_right(avoid_widget=avoid_widget)
        self.show()
        self.raise_()
        self._auto_hide_timer.start(duration_ms)

    def show_eval_preview(
        self,
        report: ItemEvaluationReport,
        avoid_widget: Optional[QWidget] = None,
    ) -> None:
        it = report.item
        rarity_col = "#ff9b4e" if it.rarity.lower().startswith("uniq") else "#fde047"
        self._last_report = report
        self._last_trade_url = ""
        self._last_quick_price = ""
        self._last_session_ex = 0.0
        self._last_session_label = ""
        self._last_sparkline = []
        self.btn_trade.setEnabled(False)
        self.btn_copy_price.setEnabled(False)
        self.btn_add_session.setEnabled(False)
        self.btn_add_session.setText("💰 +Sesión")
        self.sparkline_widget.set_points([])
        self._set_verdict_pill(*classify_f9_verdict(None, report))
        self.lbl_title.setText(f"🔎 {it.name or it.base_type}")
        self.lbl_title.setStyleSheet(f"color: {rarity_col}; font-size: 13px; font-weight: 800;")
        parts: list[str] = []
        if report.active_fit:
            af = report.active_fit
            sc_col = "#4ade80" if af.score >= 66 else ("#fde047" if af.score >= 48 else "#cbd5e1")
            parts.append(f"Tu Build: <b style='color:{sc_col};'>{_esc(af.tier)} ({af.score}/100)</b>")
        affix_badge = format_affix_summary_badge(it)
        if affix_badge:
            parts.append(f"<span style='color:#93c5fd;font-size:10.5px;'>{_esc(affix_badge)}</span>")
        dont_undersell = detect_dont_undersell_warning(it)
        if dont_undersell:
            parts.append(f"<b style='color:#fde047;font-size:10.5px;'>{_esc(dont_undersell)}</b>")
        if report.best_alt_fit:
            bf = report.best_alt_fit
            who = bf.character_name or bf.build_title[:20]
            parts.append(f"<b style='color:#38bdf8;'>💡 Guárdalo para {_esc(who)} ({_esc(bf.tier)})</b>")
        self._last_eval_html = "<br>".join(parts)
        body = (self._last_eval_html + "<br>" if self._last_eval_html else "") + (
            "<i style='color:#b8b0a0;'>⏳ Tasando en PoE 2 Trade...</i>"
        )
        self.lbl_body.setText(body)
        self._update_history_nav()
        self._position_bottom_right(avoid_widget=avoid_widget)
        self.show()
        self.raise_()
        self._auto_hide_timer.start(18_000)

    def show_trade_result(
        self,
        res: TradeSearchResult,
        append_to_eval: bool = False,
        avoid_widget: Optional[QWidget] = None,
    ) -> None:
        self._last_trade_url = str(getattr(res, "trade_url", "") or "")
        self._last_quick_price = format_quick_price_tag(res)
        stack_n = max(1, int(getattr(res, "stack_size", 1) or 1))
        unit_ex = float(getattr(res, "estimated_exalted", 0.0) or 0.0)
        total_ex = round(unit_ex * stack_n, 2) if unit_ex > 0 else 0.0
        self._last_session_label = f"{res.item_query}" + (f" (×{stack_n})" if stack_n > 1 else "")
        self._last_session_ex = total_ex
        self._last_sparkline = list(getattr(res, "sparkline_points", []) or [])
        self.btn_trade.setEnabled(bool(self._last_trade_url))
        self.btn_copy_price.setEnabled(bool(self._last_quick_price))
        self.btn_add_session.setEnabled(total_ex > 0 and self.on_add_to_session is not None)
        self.btn_add_session.setText(f"💰 +{total_ex:.0f} Ex" if (stack_n > 1 and total_ex >= 1.0) else "💰 +Sesión")
        self.sparkline_widget.set_points(self._last_sparkline)
        verdict = classify_f9_verdict(res, self._last_report if append_to_eval else None)
        self._set_verdict_pill(*verdict)
        title_txt = f"💰 {res.item_query}"
        title_style = "color: #ffb06e; font-size: 13px; font-weight: 800;"
        self.lbl_title.setText(title_txt)
        self.lbl_title.setStyleSheet(title_style)

        lines: list[str] = [
            f"Real: <b style='color:#7ee787;font-size:12.5px;'>{_esc(res.median_price_label)}</b>  ·  "
            f"Mín: <b style='color:#fde047;'>{_esc(res.min_price_label)}</b> "
            f"<span style='color:#a9a092;'>({res.total_found})</span>"
        ]
        if stack_n > 1 and total_ex > 0:
            lines.append(f"<span style='color:#86efac;font-weight:700;'>📦 Stack ×{stack_n}: ~{total_ex:.1f} Ex total</span>")
        if res.applied_filters_summary:
            lines.append(f"<span style='color:#93c5fd;font-size:10.5px;'>{_esc(res.applied_filters_summary[:110])}</span>")
        if res.price_fixer_warning:
            lines.append(f"<span style='color:#ff7b7b;font-weight:700;'>{_esc(res.price_fixer_warning)}</span>")
        if res.listings:
            for lst in res.listings[:3]:
                short_nm = (lst.name or lst.type_line or "")[:28]
                flag = "⚠️ " if lst.is_price_fix_suspect else "• "
                lines.append(
                    f"<span style='color:#cfc6b6;font-size:10.5px;'>{flag}"
                    f"<b style='color:#fde68a;'>{_esc(lst.price_label)}</b> · {_esc(short_nm)}</span>"
                )
        body = "<br>".join(lines)
        if append_to_eval and self._last_eval_html:
            body = self._last_eval_html + "<br>" + body
        self.lbl_body.setText(body)

        snap = {
            "title": title_txt,
            "title_style": title_style,
            "body": body,
            "trade_url": self._last_trade_url,
            "quick_price": self._last_quick_price,
            "session_label": self._last_session_label,
            "session_ex": self._last_session_ex,
            "sparkline": list(self._last_sparkline),
            "verdict": verdict,
        }
        self._history.append(snap)
        if len(self._history) > 10:
            self._history = self._history[-10:]
        self._history_idx = len(self._history) - 1
        self._update_history_nav()

        self._position_bottom_right(avoid_widget=avoid_widget)
        self.show()
        self.raise_()
        self._auto_hide_timer.start(18_000)


class TradeWhisperPopup(QWidget):
    """Mini-panel flotante no intrusivo para responder susurros de compra de PoE 2 en 1 clic."""

    def __init__(
        self,
        on_copy_feedback: Optional[Callable[[str], None]] = None,
        on_position_changed: Optional[Callable[[int, int], None]] = None,
    ) -> None:
        super().__init__(None)
        self.on_copy_feedback = on_copy_feedback
        self.on_position_changed = on_position_changed
        self._saved_pos: Optional[tuple[int, int]] = None
        self._drag_offset: Optional[QPoint] = None
        self._did_drag: bool = False
        self._auto_hide_ms: int = 18_000
        self._queue: list[dict] = []
        self._idx: int = 0

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setMinimumWidth(340)
        self.setMaximumWidth(430)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = QFrame(self)
        card.setObjectName("TradeWhisperRoot")
        card.setStyleSheet(
            """
            QFrame#TradeWhisperRoot {
                background-color: rgba(24, 19, 38, 246);
                border: 1.5px solid #a78bfa;
                border-radius: 10px;
            }
            QLabel { background: transparent; font-family: "Segoe UI", sans-serif; }
            """
        )
        outer.addWidget(card)

        lay = QVBoxLayout(card)
        lay.setContentsMargins(12, 9, 12, 9)
        lay.setSpacing(6)

        hdr = QHBoxLayout()
        self.lbl_hdr = QLabel("🔔 Compra 1/1")
        self.lbl_hdr.setStyleSheet("color:#c4b5fd; font-size:12px; font-weight:800;")
        hdr.addWidget(self.lbl_hdr, 1)

        self.btn_prev = QPushButton("◀")
        self.btn_prev.setFixedSize(22, 20)
        self.btn_prev.clicked.connect(lambda: self._step(-1))
        hdr.addWidget(self.btn_prev)
        self.btn_next = QPushButton("▶")
        self.btn_next.setFixedSize(22, 20)
        self.btn_next.clicked.connect(lambda: self._step(1))
        hdr.addWidget(self.btn_next)
        btn_x = QPushButton("✕")
        btn_x.setFixedSize(22, 20)
        btn_x.clicked.connect(self.hide)
        hdr.addWidget(btn_x)
        lay.addLayout(hdr)

        self.lbl_info = QLabel("")
        self.lbl_info.setWordWrap(True)
        self.lbl_info.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_info.setStyleSheet("color:#f3e8ff; font-size:11.5px;")
        lay.addWidget(self.lbl_info)

        r1 = QHBoxLayout()
        r1.setSpacing(4)
        self.btn_invite = QPushButton("📨 /invite")
        self.btn_invite.clicked.connect(lambda: self._copy_tpl("/invite {b}", direct_send=True))
        self.btn_trade = QPushButton("🤝 Trade")
        self.btn_trade.clicked.connect(lambda: self._copy_tpl("/tradewith {b}", direct_send=True))
        self.btn_wait = QPushButton("⏳ 1 min")
        self.btn_wait.clicked.connect(lambda: self._copy_tpl("@{b} 1 min, finishing map!", direct_send=True))
        self.btn_ty = QPushButton("✅ ty gl!")
        self.btn_ty.clicked.connect(lambda: self._copy_tpl("@{b} ty gl!", direct_send=True))
        self.btn_sold = QPushButton("🚫 Sold")
        self.btn_sold.setToolTip("Avisar que ya se vendió")
        self.btn_sold.clicked.connect(lambda: self._copy_tpl("@{b} sorry, sold!", direct_send=True))
        self.btn_kick = QPushButton("🚪 Kick")
        self.btn_kick.clicked.connect(lambda: self._copy_tpl("/kick {b}", direct_send=True))
        self.btn_ho = QPushButton("🏠 HO")
        self.btn_ho.setToolTip("Ir al Hideout (/hideout)")
        self.btn_ho.clicked.connect(lambda: self._copy_tpl("/hideout", direct_send=True))
        self.btn_done = QPushButton("✓")
        self.btn_done.setToolTip("Marcar atendido")
        self.btn_done.clicked.connect(self._dismiss_current)
        for b in (self.btn_invite, self.btn_trade, self.btn_wait, self.btn_ty, self.btn_sold, self.btn_kick, self.btn_ho, self.btn_done):
            b.setStyleSheet("font-size:10px; padding:3px 5px;")
            r1.addWidget(b)
        lay.addLayout(r1)

    def enterEvent(self, event) -> None:
        self._auto_hide_timer.stop()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if self.isVisible():
            self._auto_hide_timer.start(max(5_000, int(getattr(self, "_auto_hide_ms", 18_000))))
        super().leaveEvent(event)

    def set_saved_position(self, pos: Optional[tuple[int, int]]) -> None:
        self._saved_pos = (int(pos[0]), int(pos[1])) if pos is not None else None

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._did_drag = False
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self._did_drag = True
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._did_drag:
            self._saved_pos = (self.x(), self.y())
            if self.on_position_changed is not None:
                self.on_position_changed(self.x(), self.y())
        self._did_drag = False
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    def add_whisper(self, data: dict) -> None:
        if not isinstance(data, dict):
            return
        self._queue.append(dict(data))
        if len(self._queue) > 20:
            self._queue = self._queue[-20:]
        self._idx = len(self._queue) - 1
        self._render_current()
        self.adjustSize()
        if self._saved_pos is not None:
            self.move(_clamp_popup_pos(self._saved_pos[0], self._saved_pos[1], self.width(), self.height()))
        else:
            screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
            if screen is not None:
                sg = screen.availableGeometry()
                self.move(max(sg.left() + 12, sg.right() - self.width() - 28), max(sg.top() + 12, sg.top() + 90))
        self.show()
        self.raise_()

    def _step(self, delta: int) -> None:
        if not self._queue:
            return
        self._idx = max(0, min(len(self._queue) - 1, self._idx + delta))
        self._render_current()

    def _dismiss_current(self) -> None:
        if not self._queue:
            self.hide()
            return
        self._queue.pop(self._idx)
        if not self._queue:
            self._idx = 0
            self.hide()
            return
        self._idx = min(self._idx, len(self._queue) - 1)
        self._render_current()

    def _copy_tpl(self, tpl: str, direct_send: bool = False) -> None:
        if not self._queue:
            return
        buyer = str(self._queue[self._idx].get("buyer") or "").strip()
        if not buyer:
            return
        txt = tpl.format(b=buyer)
        sent = False
        if direct_send:
            try:
                from .hotkeys import send_poe2_chat_command
                sent = bool(send_poe2_chat_command(txt))
            except Exception:
                sent = False
        if sent:
            if self.on_copy_feedback is not None:
                self.on_copy_feedback(f"📤 Enviado a PoE 2: {txt}")
            return
        if QApplication.instance():
            QApplication.clipboard().setText(txt)
        if self.on_copy_feedback is not None:
            self.on_copy_feedback(f"📋 Copiado para chat: {txt}")

    def _render_current(self) -> None:
        if not self._queue:
            return
        d = self._queue[self._idx]
        n = len(self._queue)
        buyer = str(d.get("buyer") or "?")
        item = str(d.get("item") or "?")
        price = str(d.get("price") or "?")
        loc = f" · Alijo '{d['tab']}'" if d.get("tab") else ""
        self.lbl_hdr.setText(f"🔔 Compra {self._idx + 1}/{n} — {buyer}")
        self.lbl_info.setText(
            f"<b style='color:#fde68a;'>{_esc(item)}</b><br>"
            f"<span style='color:#86efac;'>{_esc(price)}</span>{_esc(loc)}"
        )
        self.btn_prev.setVisible(n >= 2)
        self.btn_next.setVisible(n >= 2)
        self.btn_prev.setEnabled(self._idx > 0)
        self.btn_next.setEnabled(self._idx < n - 1)


_BUILD_ATTRIBUTE_LABELS_ES: dict[str, str] = {
    "spell_gems": "+Niveles de Hechizos",
    "melee_gems": "+Niveles de Cuerpo a Cuerpo",
    "proj_gems": "+Niveles de Proyectiles",
    "minion_gems": "+Niveles de Esbirros",
    "spirit": "Espíritu",
    "all_attr": "Todos los atributos",
    "intelligence": "Inteligencia",
    "strength": "Fuerza",
    "dexterity": "Destreza",
    "mana": "Maná",
    "cast_speed": "Velocidad de lanzamiento",
    "crit_bonus": "Bonificación crítica",
    "attack_speed": "Velocidad de ataque",
    "move_speed": "Velocidad de movimiento",
    "total_life": "Vida total",
    "total_ele_res": "Resistencia elemental",
    "chaos_res": "Resistencia al caos",
}


class InGameOverlayWindow(QWidget):
    def __init__(
        self,
        on_step_stage: Callable[[int], None],
        on_auto_stage: Callable[[], None],
        on_mark_bonus_done: Callable[[str], None],
        on_position_changed: Callable[[int, int], None],
        on_hide_overlay: Optional[Callable[[], None]] = None,
        on_quit_app: Optional[Callable[[], None]] = None,
        on_open_main_window: Optional[Callable[[int], None]] = None,
        icon_mgr: Optional[IconManager] = None,
        on_toggle_equip_scan: Optional[Callable[[bool], None]] = None,
        on_paste_equipped_item: Optional[Callable[[str], None]] = None,
        on_remove_equipped_slot: Optional[Callable[[str], None]] = None,
        on_toggle_gem_owned: Optional[Callable[[str, bool], None]] = None,
        on_toggle_unique_owned: Optional[Callable[[str, bool], None]] = None,
        on_search_market_from_overlay: Optional[Callable[[str, str], None]] = None,
        on_open_last_trade_url: Optional[Callable[[], None]] = None,
        on_select_stage: Optional[Callable[[str], None]] = None,
        on_open_full_app: Optional[Callable[[bool], None]] = None,
        on_open_trade_queue: Optional[Callable[[], None]] = None,
        on_opacity_changed: Optional[Callable[[float], None]] = None,
        on_lock_changed: Optional[Callable[[bool], None]] = None,
        on_hover_fade_changed: Optional[Callable[[bool], None]] = None,
        on_size_changed: Optional[Callable[[int, int], None]] = None,
        on_auto_hide_blur_toggled: Optional[Callable[[bool], None]] = None,
        on_reset_all_windows: Optional[Callable[[], None]] = None,
        on_open_slot_in_forge: Optional[Callable[[str, Optional[dict]], None]] = None,
        on_craft_perfect_slot: Optional[Callable[[str, dict], None]] = None,
        on_open_unique_guide: Optional[Callable[[str], None]] = None,
        on_preset_changed: Optional[Callable[[str], None]] = None,
    ) -> None:
        super().__init__(None)
        self.setWindowTitle("PoE 2 Companion — Overlay")
        self.on_step_stage = on_step_stage
        self.on_auto_stage = on_auto_stage
        self.on_mark_bonus_done = on_mark_bonus_done
        self.on_position_changed = on_position_changed
        self.on_hide_overlay = on_hide_overlay
        self.on_quit_app = on_quit_app
        self.on_open_main_window = on_open_main_window
        self.icon_mgr = icon_mgr
        self.on_toggle_equip_scan = on_toggle_equip_scan
        self.on_paste_equipped_item = on_paste_equipped_item
        self.on_remove_equipped_slot = on_remove_equipped_slot
        self.on_toggle_gem_owned = on_toggle_gem_owned
        self.on_toggle_unique_owned = on_toggle_unique_owned
        self.on_search_market_from_overlay = on_search_market_from_overlay
        self.on_open_last_trade_url = on_open_last_trade_url
        self.on_select_stage = on_select_stage
        self.on_open_full_app = on_open_full_app
        self.on_open_trade_queue = on_open_trade_queue
        self.on_opacity_changed = on_opacity_changed
        self.on_lock_changed = on_lock_changed
        self.on_hover_fade_changed = on_hover_fade_changed
        self.on_size_changed = on_size_changed
        self.on_auto_hide_blur_toggled = on_auto_hide_blur_toggled
        self.on_reset_all_windows = on_reset_all_windows
        self.on_open_slot_in_forge = on_open_slot_in_forge
        self.on_craft_perfect_slot = on_craft_perfect_slot
        self.on_open_unique_guide = on_open_unique_guide
        self.on_preset_changed = on_preset_changed
        self._active_preset: str = "campaign"
        self._suppress_size_persist: bool = False

        self._drag_offset: Optional[QPoint] = None
        self._collapsed: bool = False
        self._view_mode: str = "normal"  # "compact" | "normal" | "expanded"
        self._click_through: bool = False
        self._position_locked: bool = False
        self._hover_fade_enabled: bool = True
        self._is_hovered: bool = False
        self._current_bonus_zone_key: str = ""
        self._last_eval_html: str = ""
        self._last_whisper_buyer: str = ""
        self._equip_scan_active: bool = False
        self._last_char: Optional[CharacterState] = None
        self._last_build: Optional[BuildGuide] = None
        self._last_stage: Optional[BuildStage] = None
        self._last_progress: Optional[PhaseProgressReport] = None
        self._last_trade_result: Optional[TradeSearchResult] = None

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setWindowTitle("PoE 2 Companion — Tasador F9")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMinimumWidth(455)
        self.setMaximumWidth(510)

        self._price_hide_timer = QTimer(self)
        self._price_hide_timer.setSingleShot(True)
        self._price_hide_timer.timeout.connect(self._hide_price_toast)

        self._whisper_hide_timer = QTimer(self)
        self._whisper_hide_timer.setSingleShot(True)
        self._whisper_hide_timer.timeout.connect(self._hide_whisper_toast)

        self._build_ui()
        sc_esc = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        sc_esc.activated.connect(self._on_escape_pressed)

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self.container = QFrame(self)
        self.container.setObjectName("OverlayContainer")
        self.container.setStyleSheet(
            """
            QFrame#OverlayContainer {
                background-color: rgba(12, 13, 19, 236);
                border: 1px solid #8a6830;
                border-radius: 10px;
            }
            QLabel {
                background: transparent;
                color: #ece5d8;
                font-family: "Segoe UI", sans-serif;
            }
            QPushButton {
                background-color: rgba(34, 32, 44, 225);
                color: #e8d5b0;
                border: 1px solid #4d3f28;
                border-radius: 5px;
                padding: 3px 6px;
                font-size: 11px;
                font-weight: 700;
            }
            QPushButton:hover {
                background-color: #46351f;
                border-color: #d49b3c;
            }
            QPushButton:checked {
                background-color: #7d491b;
                color: #fff8eb;
                border: 1px solid #f0b354;
            }
            QTabWidget::pane {
                border: 1px solid #3f3526;
                border-radius: 7px;
                background: rgba(15, 16, 24, 238);
            }
            QTabBar::tab {
                background: rgba(28, 27, 38, 230);
                color: #cfc6b6;
                padding: 5px 10px;
                border: 1px solid #3a3125;
                border-bottom: none;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                font-size: 11px;
                font-weight: 700;
                margin-right: 3px;
            }
            QTabBar::tab:selected {
                background: rgba(52, 40, 22, 245);
                color: #ffd98a;
                border-color: #c89b3c;
            }
            QProgressBar {
                background: #1b1d28;
                border: 1px solid #3c3428;
                border-radius: 5px;
                text-align: center;
                color: #f8f4ec;
                font-size: 10px;
                font-weight: 700;
            }
            QProgressBar::chunk {
                background: #34d399;
                border-radius: 4px;
            }
            QLineEdit, QComboBox {
                background: #141620;
                color: #f2ece0;
                border: 1px solid #4a3f2d;
                border-radius: 5px;
                padding: 4px 7px;
                font-size: 11px;
            }
            QCheckBox {
                color: #e8e1d3;
                font-size: 11px;
                spacing: 6px;
            }
            """
        )
        outer.addWidget(self.container)

        lay = QVBoxLayout(self.container)
        lay.setContentsMargins(10, 8, 10, 9)
        lay.setSpacing(6)

        # --- BARRA 1-LÍNEA PARA FARMEAR MAPAS (modo "strip") ---
        self.strip_bar = QWidget(self.container)
        s_lay = QHBoxLayout(self.strip_bar)
        s_lay.setContentsMargins(2, 0, 2, 0)
        s_lay.setSpacing(8)
        self.lbl_strip_info = QLabel("⚔️ PoE 2 · ⏱️ 00:00 · 🗺️ 0.0/h · 💀 0")
        self.lbl_strip_info.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_strip_info.setStyleSheet("color:#ffd98a; font-size:11px; font-weight:700;")
        s_lay.addWidget(self.lbl_strip_info, 1)
        self.btn_strip_trade = QPushButton("💬 0")
        self.btn_strip_trade.setToolTip("Abrir Cola de Trade In-Game")
        self.btn_strip_trade.setFixedHeight(22)
        self.btn_strip_trade.clicked.connect(
            lambda: self.on_open_trade_queue() if self.on_open_trade_queue else None
        )
        s_lay.addWidget(self.btn_strip_trade)
        b_st_ho = QPushButton("🏠")
        b_st_ho.setFixedSize(24, 22)
        b_st_ho.setToolTip("Ir al Hideout (/hideout)")
        b_st_ho.clicked.connect(self._handle_go_hideout_clicked)
        s_lay.addWidget(b_st_ho)
        b_st_norm = QPushButton("📖")
        b_st_norm.setFixedSize(24, 22)
        b_st_norm.setToolTip("Preset Campaña — volver al Mini-HUD completo")
        b_st_norm.clicked.connect(lambda: self.apply_overlay_preset("campaign"))
        s_lay.addWidget(b_st_norm)
        b_st_trade = QPushButton("💰")
        b_st_trade.setFixedSize(24, 22)
        b_st_trade.setToolTip("Preset Alijo / Trade — ocultar HUD (dejar F9 y susurros)")
        b_st_trade.clicked.connect(lambda: self.apply_overlay_preset("trade"))
        s_lay.addWidget(b_st_trade)
        b_st_full = QPushButton("⛶")
        b_st_full.setFixedSize(24, 22)
        b_st_full.setToolTip("Abrir App Completa Superpuesta")
        b_st_full.clicked.connect(self._handle_open_full_app_clicked)
        s_lay.addWidget(b_st_full)
        b_st_hide = QPushButton("✕")
        b_st_hide.setFixedSize(24, 22)
        b_st_hide.setToolTip("Ocultar barra (F7)")
        b_st_hide.clicked.connect(self._handle_hide_clicked)
        s_lay.addWidget(b_st_hide)
        self.strip_bar.hide()
        lay.addWidget(self.strip_bar)

        self.top_bar_widget = QWidget(self.container)
        self.top_bar_widget.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.top_bar_widget.setMaximumHeight(40)
        top_bar = QHBoxLayout(self.top_bar_widget)
        top_bar.setContentsMargins(0, 0, 0, 0)
        top_bar.setSpacing(4)

        self.lbl_drag_grip = QLabel("⠿")
        self.lbl_drag_grip.setCursor(QCursor(Qt.CursorShape.SizeAllCursor))
        self.lbl_drag_grip.setToolTip("Arrastra para mover el Mini-HUD (se imanta a los bordes)")
        self.lbl_drag_grip.setStyleSheet("color:#8c7f6a; font-size:13px; padding:0px 2px;")
        top_bar.addWidget(self.lbl_drag_grip)

        self.lbl_portrait = QLabel()
        self.lbl_portrait.setFixedSize(30, 30)
        self.lbl_portrait.hide()
        top_bar.addWidget(self.lbl_portrait)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(0)
        self.lbl_char_hero = QLabel("⚔️ PoE 2 Companion")
        self.lbl_char_hero.setStyleSheet("color: #ffd98a; font-weight: 800; font-size: 12px;")
        title_col.addWidget(self.lbl_char_hero)

        self.lbl_zone_sub = QLabel("📍 Esperando zona...")
        self.lbl_zone_sub.setStyleSheet("color: #a9a192; font-size: 10px;")
        title_col.addWidget(self.lbl_zone_sub)
        top_bar.addLayout(title_col, 1)

        # Cabecera minimalista de 5 controles: 🏠 | ⤢ | − | ⋯ | ✕
        self.btn_mini_ho = QPushButton("🏠")
        self.btn_mini_ho.setToolTip("Ir al Hideout (/hideout — 1 clic = 1 acción)")
        self.btn_mini_ho.setFixedWidth(26)
        self.btn_mini_ho.clicked.connect(self._handle_go_hideout_clicked)
        top_bar.addWidget(self.btn_mini_ho)

        self.btn_expand = QPushButton("⤢")
        self.btn_expand.setToolTip("Agrandar Overlay dentro del juego (Avance, Equipo, Gemas, Únicos y Mercado)")
        self.btn_expand.setFixedWidth(26)
        self.btn_expand.clicked.connect(self._toggle_expand)
        top_bar.addWidget(self.btn_expand)

        self.btn_collapse = QPushButton("−")
        self.btn_collapse.setToolTip("Compactar / Expandir Mini-HUD")
        self.btn_collapse.setFixedWidth(24)
        self.btn_collapse.clicked.connect(self._toggle_collapse)
        top_bar.addWidget(self.btn_collapse)

        self.btn_mini_more = QPushButton("⋯")
        self.btn_mini_more.setToolTip("Más acciones: App completa, Árbol, Escanear, Esquinas, Bloquear, Opacidad y Apagar")
        self.btn_mini_more.setFixedWidth(26)
        self.mini_more_menu = QMenu(self)
        self._preset_actions: dict[str, object] = {}
        for p_key, p_lbl in (
            ("campaign", "📖 Preset: Campaña (guía completa)"),
            ("farming", "⚡ Preset: Farmeo (barra 1-línea)"),
            ("trade", "💰 Preset: Alijo / Trade (solo F9 y susurros)"),
        ):
            pa = self.mini_more_menu.addAction(p_lbl)
            pa.setCheckable(True)
            pa.setChecked(p_key == self._active_preset)
            pa.triggered.connect(lambda _=False, pk=p_key: self.apply_overlay_preset(pk))
            self._preset_actions[p_key] = pa
        self.mini_more_menu.addSeparator()
        act_full = self.mini_more_menu.addAction("⛶ App Completa Superpuesta (Alt+P)")
        act_full.triggered.connect(self._handle_open_full_app_clicked)
        act_tree = self.mini_more_menu.addAction("🗺️ Árbol Pasivo 1:1")
        act_tree.triggered.connect(self._handle_open_tree_clicked)
        self.act_mini_scan = self.mini_more_menu.addAction("🎯 Escanear Mi Equipo (Ctrl+C)")
        self.act_mini_scan.setCheckable(True)
        self.act_mini_scan.triggered.connect(self._handle_quick_scan_clicked)
        act_strip = self.mini_more_menu.addAction("▬ Barra 1-Línea (Farmeo)")
        act_strip.triggered.connect(lambda: self.set_view_mode("strip"))
        self.mini_more_menu.addSeparator()

        self.act_mini_lock = self.mini_more_menu.addAction("🔒 Bloquear posición")
        self.act_mini_lock.setCheckable(True)
        self.act_mini_lock.toggled.connect(self.set_position_locked)

        self.act_mini_hover = self.mini_more_menu.addAction("✨ Atenuar botones sin ratón")
        self.act_mini_hover.setCheckable(True)
        self.act_mini_hover.setChecked(True)
        self.act_mini_hover.toggled.connect(self.set_hover_fade_enabled)

        self.act_mini_auto_hide_blur = self.mini_more_menu.addAction("🌙 Auto-ocultar fuera de PoE 2")
        self.act_mini_auto_hide_blur.setCheckable(True)
        self.act_mini_auto_hide_blur.setChecked(False)
        self.act_mini_auto_hide_blur.toggled.connect(
            lambda checked: self.on_auto_hide_blur_toggled(bool(checked))
            if self.on_auto_hide_blur_toggled
            else None
        )

        act_mini_reset_wins = self.mini_more_menu.addAction("🎯 Centrar / Resetear ventanas")
        act_mini_reset_wins.triggered.connect(
            lambda: self.on_reset_all_windows()
            if self.on_reset_all_windows
            else self.snap_to_corner("tl")
        )

        sub_corners = self.mini_more_menu.addMenu("📍 Mover a esquina")
        for c_lbl, c_code in (
            ("↖ Superior Izquierda", "tl"),
            ("↗ Superior Derecha", "tr"),
            ("↙ Inferior Izquierda", "bl"),
            ("↘ Inferior Derecha", "br"),
        ):
            ac = sub_corners.addAction(c_lbl)
            ac.triggered.connect(lambda _=False, cc=c_code: self.snap_to_corner(cc))

        op_wrap = QWidget()
        op_lay = QHBoxLayout(op_wrap)
        op_lay.setContentsMargins(10, 4, 10, 4)
        op_lay.setSpacing(6)
        op_lay.addWidget(QLabel("<span style='font-size:11px;color:#d6cfc2;'>Opacidad:</span>"))
        self.sld_mini_opacity = QSlider(Qt.Orientation.Horizontal)
        self.sld_mini_opacity.setRange(45, 100)
        self.sld_mini_opacity.setValue(90)
        self.sld_mini_opacity.setFixedWidth(100)
        self.sld_mini_opacity.valueChanged.connect(
            lambda v: (
                self.setWindowOpacity(v / 100.0),
                self.on_opacity_changed(v / 100.0) if self.on_opacity_changed else None,
            )
        )
        op_lay.addWidget(self.sld_mini_opacity)
        op_act = QWidgetAction(self.mini_more_menu)
        op_act.setDefaultWidget(op_wrap)
        self.mini_more_menu.addAction(op_act)

        self.mini_more_menu.addSeparator()
        act_quit = self.mini_more_menu.addAction("⏻ Apagar PoE 2 Companion")
        act_quit.triggered.connect(self._handle_quit_clicked)

        self.btn_mini_more.setMenu(self.mini_more_menu)
        top_bar.addWidget(self.btn_mini_more)

        self.btn_hide = QPushButton("✕")
        self.btn_hide.setToolTip("Ocultar solo el Overlay (F7 para volver a verlo)")
        self.btn_hide.setFixedWidth(24)
        self.btn_hide.clicked.connect(self._handle_hide_clicked)
        top_bar.addWidget(self.btn_hide)

        # Botones de compatibilidad (no añadidos a la barra visible para mantenerla en 4 controles limpios)
        self.btn_quick_scan = QPushButton("🎯", self.container)
        self.btn_quick_scan.setCheckable(True)
        self.btn_quick_scan.clicked.connect(self._handle_quick_scan_clicked)
        self.btn_quick_scan.hide()
        self.btn_open_tree = QPushButton("🗺️", self.container)
        self.btn_open_tree.clicked.connect(self._handle_open_tree_clicked)
        self.btn_open_tree.hide()
        self.btn_fullscreen_app = QPushButton("⛶", self.container)
        self.btn_fullscreen_app.clicked.connect(self._handle_open_full_app_clicked)
        self.btn_fullscreen_app.hide()
        self.btn_strip_mode = QPushButton("▬", self.container)
        self.btn_strip_mode.clicked.connect(lambda: self.set_view_mode("strip"))
        self.btn_strip_mode.hide()
        self.btn_power = QPushButton("⏻", self.container)
        self.btn_power.clicked.connect(self._handle_quit_clicked)
        self.btn_power.hide()

        self._apply_hover_fade(False)
        lay.addWidget(self.top_bar_widget, 0, Qt.AlignmentFlag.AlignTop)

        self.lbl_now_line = QLabel("👉 AHORA: selecciona una build en la ventana principal")
        self.lbl_now_line.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.lbl_now_line.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_now_line.setWordWrap(True)
        self.lbl_now_line.setStyleSheet(
            "color: #ffe0a3; font-size: 10px; font-weight: 700; border: none;"
        )
        lay.addWidget(self.lbl_now_line)

        self.lbl_ghost_badge = QLabel("👻 Click-Through activo (F8 para interactuar)")
        self.lbl_ghost_badge.setStyleSheet("color: #7ee787; font-size: 10px; font-weight: 700;")
        self.lbl_ghost_badge.hide()
        lay.addWidget(self.lbl_ghost_badge)

        self.body_widget = QWidget(self.container)
        body_lay = QVBoxLayout(self.body_widget)
        body_lay.setContentsMargins(0, 2, 0, 0)
        body_lay.setSpacing(6)

        self.bonus_frame = QFrame()
        self.bonus_frame.setStyleSheet(
            ".QFrame { background-color: rgba(23, 43, 24, 235); border: 1px solid #59a853; border-radius: 7px; }"
        )
        b_lay = QVBoxLayout(self.bonus_frame)
        b_lay.setContentsMargins(8, 5, 8, 5)
        b_lay.setSpacing(2)

        b_top = QHBoxLayout()
        self.lbl_bonus_title = QLabel("🌟 BONO EN ESTA ZONA")
        self.lbl_bonus_title.setStyleSheet("color: #9be98c; font-weight: 800; font-size: 11px; border: none;")
        b_top.addWidget(self.lbl_bonus_title, 1)

        self.btn_bonus_done = QPushButton("✓ Listo")
        self.btn_bonus_done.setStyleSheet(
            "background-color: #245e2e; color: #eaffea; border: 1px solid #59a864; font-size: 10px; padding: 1px 7px;"
        )
        self.btn_bonus_done.clicked.connect(self._mark_current_bonus)
        b_top.addWidget(self.btn_bonus_done)
        b_lay.addLayout(b_top)

        self.lbl_bonus_desc = QLabel("")
        self.lbl_bonus_desc.setWordWrap(True)
        self.lbl_bonus_desc.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_bonus_desc.setStyleSheet("color: #d8efd3; font-size: 10px; border: none;")
        b_lay.addWidget(self.lbl_bonus_desc)
        self.bonus_frame.hide()
        body_lay.addWidget(self.bonus_frame)

        stage_nav = QHBoxLayout()
        stage_nav.setSpacing(4)
        self.btn_prev = QPushButton("◀")
        self.btn_prev.setFixedWidth(22)
        self.btn_prev.clicked.connect(lambda: self.on_step_stage(-1))
        stage_nav.addWidget(self.btn_prev)

        self.lbl_stage_pill = QLabel("Etapa: -")
        self.lbl_stage_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_stage_pill.setStyleSheet(
            "background-color: rgba(34, 29, 21, 210); border: 1px solid #4d3c24; border-radius: 5px; "
            "color: #f3cf85; font-size: 11px; font-weight: 700; padding: 2px 6px;"
        )
        stage_nav.addWidget(self.lbl_stage_pill, 1)

        self.btn_auto = QPushButton("Auto")
        self.btn_auto.clicked.connect(self.on_auto_stage)
        stage_nav.addWidget(self.btn_auto)

        self.btn_next = QPushButton("▶")
        self.btn_next.setFixedWidth(22)
        self.btn_next.clicked.connect(lambda: self.on_step_stage(1))
        stage_nav.addWidget(self.btn_next)
        body_lay.addLayout(stage_nav)

        # Mini-Píldoras ordenadas por prioridad del jugador:
        # 1) atributos buscados  2) objetos/equipamiento  3) habilidades siguientes  4) combo.
        mode_row = QHBoxLayout()
        mode_row.setSpacing(4)
        self.btn_tab_now = QPushButton("🎯 Prioridades")
        self.btn_tab_now.setCheckable(True)
        self.btn_tab_now.setChecked(True)
        self.btn_tab_now.setToolTip("Resumen ordenado: atributos → equipo → habilidades")
        self.btn_tab_attributes = QPushButton("🧬 Atributos")
        self.btn_tab_attributes.setCheckable(True)
        self.btn_tab_attributes.setToolTip("Qué atributos y tipo de daño busca tu build")
        self.btn_tab_gear = QPushButton("🛡️ Equipo")
        self.btn_tab_gear.setCheckable(True)
        self.btn_tab_gear.setToolTip("Objetos y stats de equipo a priorizar")
        self.btn_tab_gems = QPushButton("💎 Habilidades")
        self.btn_tab_gems.setCheckable(True)
        self.btn_tab_gems.setToolTip("Habilidades y soportes siguientes de esta etapa")
        self.btn_tab_combo = QPushButton("⚡ Combo")
        self.btn_tab_combo.setCheckable(True)
        self.btn_tab_combo.setToolTip("Rotación y decisiones de misión")

        self.btn_tab_now.clicked.connect(lambda: self._switch_mini_tab(0))
        self.btn_tab_attributes.clicked.connect(lambda: self._switch_mini_tab(1))
        self.btn_tab_gear.clicked.connect(lambda: self._switch_mini_tab(2))
        self.btn_tab_gems.clicked.connect(lambda: self._switch_mini_tab(3))
        self.btn_tab_combo.clicked.connect(lambda: self._switch_mini_tab(4))

        for _mb in (
            self.btn_tab_now,
            self.btn_tab_attributes,
            self.btn_tab_gear,
            self.btn_tab_gems,
            self.btn_tab_combo,
        ):
            _mb.setStyleSheet("padding: 3px 3px; font-size: 10px;")

        mode_row.addWidget(self.btn_tab_now, 1)
        mode_row.addWidget(self.btn_tab_attributes, 1)
        mode_row.addWidget(self.btn_tab_gear, 1)
        mode_row.addWidget(self.btn_tab_gems, 1)
        mode_row.addWidget(self.btn_tab_combo, 1)
        body_lay.addLayout(mode_row)

        self.stack = QStackedWidget()

        p_now = QWidget()
        self.now_lay = QVBoxLayout(p_now)
        self.now_lay.setContentsMargins(2, 2, 2, 0)
        self.now_lay.setSpacing(4)
        self.stack.addWidget(p_now)

        p_attributes = QWidget()
        self.attributes_lay = QVBoxLayout(p_attributes)
        self.attributes_lay.setContentsMargins(2, 2, 2, 0)
        self.attributes_lay.setSpacing(4)
        self.stack.addWidget(p_attributes)

        p_gear = QWidget()
        self.gear_lay = QVBoxLayout(p_gear)
        self.gear_lay.setContentsMargins(0, 2, 0, 0)
        self.gear_lay.setSpacing(4)
        self.stack.addWidget(p_gear)

        p_gems = QWidget()
        self.skills_lay = QVBoxLayout(p_gems)
        self.skills_lay.setContentsMargins(0, 2, 0, 0)
        self.skills_lay.setSpacing(5)
        self.stack.addWidget(p_gems)

        p_combo = QWidget()
        self.combo_lay = QVBoxLayout(p_combo)
        self.combo_lay.setContentsMargins(0, 2, 0, 0)
        self.combo_lay.setSpacing(4)
        self.stack.addWidget(p_combo)

        body_lay.addWidget(self.stack)

        self.whisper_frame = QFrame()
        self.whisper_frame.setStyleSheet(
            ".QFrame { background-color: rgba(34, 29, 52, 240); border: 1px solid #a78bfa; border-radius: 7px; }"
        )
        w_lay = QVBoxLayout(self.whisper_frame)
        w_lay.setContentsMargins(8, 5, 8, 5)
        w_lay.setSpacing(3)
        self.lbl_whisper_toast = QLabel("")
        self.lbl_whisper_toast.setWordWrap(True)
        self.lbl_whisper_toast.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_whisper_toast.setStyleSheet("font-size: 11px; border: none;")
        w_lay.addWidget(self.lbl_whisper_toast)
        w_btns = QHBoxLayout()
        w_btns.setSpacing(4)
        for lbl_b, tpl in (
            ("1 min", "@{b} 1 min, in map!"),
            ("Inviting", "@{b} inviting!"),
            ("ty", "@{b} ty!"),
        ):
            qb = QPushButton(lbl_b)
            qb.setStyleSheet("font-size: 9.5px; padding: 1px 6px;")
            qb.setToolTip("Copia respuesta rápida al portapapeles (Enter → Ctrl+V → Enter en PoE 2)")
            qb.clicked.connect(lambda _=False, t=tpl: self._copy_quick_whisper_reply(t))
            w_btns.addWidget(qb)
        btn_open_q = QPushButton("💬 Cola")
        btn_open_q.setStyleSheet("font-size: 9.5px; padding: 1px 6px;")
        btn_open_q.setToolTip("Abrir la Cola de Trade completa con historial y ubicación en alijo")
        btn_open_q.clicked.connect(
            lambda: self.on_open_trade_queue() if self.on_open_trade_queue else None
        )
        w_btns.addWidget(btn_open_q)
        w_btns.addStretch(1)
        w_lay.addLayout(w_btns)
        self.whisper_frame.hide()
        body_lay.addWidget(self.whisper_frame)

        self.inventory_mode_frame = QFrame()
        self.inventory_mode_frame.setStyleSheet(
            ".QFrame { background-color: rgba(18, 52, 70, 245); border: 1px solid #67d8ff; border-radius: 7px; }"
        )
        im_lay = QVBoxLayout(self.inventory_mode_frame)
        im_lay.setContentsMargins(8, 5, 8, 5)
        self.lbl_inventory_mode = QLabel("")
        self.lbl_inventory_mode.setWordWrap(True)
        self.lbl_inventory_mode.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_inventory_mode.setStyleSheet("font-size: 10px; color: #d7f6ff; border: none;")
        im_lay.addWidget(self.lbl_inventory_mode)
        self.inventory_mode_frame.hide()
        body_lay.addWidget(self.inventory_mode_frame)

        self.price_frame = QFrame()
        self.price_frame.setStyleSheet(
            ".QFrame { background-color: rgba(36, 22, 12, 246); border: 1px solid #e58538; border-radius: 7px; }"
        )
        p_lay = QVBoxLayout(self.price_frame)
        p_lay.setContentsMargins(8, 6, 8, 6)
        p_lay.setSpacing(3)
        self.lbl_price_toast = QLabel("")
        self.lbl_price_toast.setWordWrap(True)
        self.lbl_price_toast.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_price_toast.setStyleSheet("font-size: 11px; border: none;")
        p_lay.addWidget(self.lbl_price_toast)
        self.price_frame.hide()
        body_lay.addWidget(self.price_frame)

        lay.addWidget(self.body_widget)

        # --- PANEL EXPANDIDO IN-GAME (⤢): sustituye Alt-Tab en 1 solo monitor ---
        self.expanded_panel = self._build_expanded_panel()
        self.expanded_panel.hide()
        lay.addWidget(self.expanded_panel, 1)

        grip_row = QHBoxLayout()
        grip_row.setContentsMargins(0, 0, 0, 0)
        grip_row.addStretch(1)
        self.size_grip = QSizeGrip(self.container)
        self.size_grip.setFixedSize(12, 12)
        self.size_grip.setToolTip("Arrastra para ajustar el tamaño del Mini-HUD")
        grip_row.addWidget(self.size_grip)
        self.grip_row_widget = QWidget(self.container)
        self.grip_row_widget.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.grip_row_widget.setLayout(grip_row)
        lay.addWidget(self.grip_row_widget)

    def _build_expanded_panel(self) -> QWidget:
        wrap = QWidget(self.container)
        wl = QVBoxLayout(wrap)
        wl.setContentsMargins(0, 4, 0, 0)
        wl.setSpacing(6)

        self.expanded_tabs = QTabWidget()

        # Tab 1: 📊 Avance de Fase + Únicos Naranjas
        t_prog = QWidget()
        tp_lay = QVBoxLayout(t_prog)
        tp_lay.setContentsMargins(8, 8, 8, 8)
        tp_lay.setSpacing(6)

        exp_nav = QHBoxLayout()
        exp_nav.setSpacing(5)
        b_eprev = QPushButton("◀ Fase anterior")
        b_eprev.clicked.connect(lambda: self.on_step_stage(-1))
        exp_nav.addWidget(b_eprev)
        self.lbl_exp_stage = QLabel("Fase: -")
        self.lbl_exp_stage.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_exp_stage.setStyleSheet("color:#ffd98a; font-weight:800; font-size:12px;")
        exp_nav.addWidget(self.lbl_exp_stage, 1)
        b_eauto = QPushButton("🔄 Auto")
        b_eauto.clicked.connect(self.on_auto_stage)
        exp_nav.addWidget(b_eauto)
        b_enext = QPushButton("Siguiente fase ▶")
        b_enext.clicked.connect(lambda: self.on_step_stage(1))
        exp_nav.addWidget(b_enext)
        tp_lay.addLayout(exp_nav)

        self.prg_exp_overall = QProgressBar()
        self.prg_exp_overall.setRange(0, 100)
        self.prg_exp_overall.setFixedHeight(20)
        self.prg_exp_overall.setFormat("Avance comparativo de fase: %v%")
        tp_lay.addWidget(self.prg_exp_overall)

        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(6)
        self._exp_kpis: dict[str, QLabel] = {}
        for k, title, col in (
            ("passives", "Pasivas", "#86efac"),
            ("gems", "Gemas", "#93c5fd"),
            ("gear", "Equipo", "#fde68a"),
            ("res", "Resistencias", "#6ee7b7"),
        ):
            box = QFrame()
            box.setStyleSheet(".QFrame { background:#151824; border:1px solid #352f24; border-radius:6px; }")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(8, 5, 8, 5)
            bl.setSpacing(1)
            lt = QLabel(f"<span style='color:#a9a192;font-size:10px;'>{title}</span>")
            lt.setStyleSheet("border:none;")
            lv = QLabel("0%")
            lv.setStyleSheet(f"color:{col}; font-size:14px; font-weight:800; border:none;")
            bl.addWidget(lt)
            bl.addWidget(lv)
            self._exp_kpis[k] = lv
            kpi_row.addWidget(box, 1)
        tp_lay.addLayout(kpi_row)

        res_row = QHBoxLayout()
        res_row.setSpacing(8)
        self._exp_res_bars: dict[str, QProgressBar] = {}
        for k, lbl_r, col_r in (
            ("fire_res", "Fuego", "#ef4444"),
            ("cold_res", "Frío", "#38bdf8"),
            ("lightning_res", "Rayo", "#facc15"),
            ("chaos_res", "Caos", "#a855f7"),
        ):
            rb = QProgressBar()
            rb.setRange(0, 75)
            rb.setFixedHeight(16)
            rb.setFormat(f"{lbl_r}: %v%")
            rb.setStyleSheet(f"QProgressBar::chunk {{ background:{col_r}; border-radius:4px; }}")
            self._exp_res_bars[k] = rb
            res_row.addWidget(rb, 1)
        tp_lay.addLayout(res_row)

        prog_scroll = QScrollArea()
        prog_scroll.setWidgetResizable(True)
        prog_scroll.setFrameShape(QFrame.Shape.NoFrame)
        prog_scroll.setStyleSheet("background:transparent;")
        prog_inner = QWidget()
        self.exp_prog_lay = QVBoxLayout(prog_inner)
        self.exp_prog_lay.setContentsMargins(0, 2, 4, 2)
        self.exp_prog_lay.setSpacing(6)
        prog_scroll.setWidget(prog_inner)
        tp_lay.addWidget(prog_scroll, 1)
        self.expanded_tabs.addTab(t_prog, "📊 Avance de Fase")

        # Tab 2: 🧩 Build vs Yo (Paperdoll visual estilo Mobalytics dentro del juego)
        from .ui_build_paperdoll import BuildGearPaperdollWidget

        self.exp_paperdoll = BuildGearPaperdollWidget(
            icon_mgr=self.icon_mgr,
            compact=True,
            show_stage_bar=True,
            on_select_stage=lambda sid: self.on_select_stage(sid) if self.on_select_stage else None,
            on_search_slot=lambda _sk, rec: self._trigger_unique_search_in_overlay(str(rec.get("name") or ""))
            if str(rec.get("rarity") or "").lower().startswith("uniq")
            else self._trigger_rare_slot_search_in_overlay(rec),
            on_open_slot_in_forge=(
                (lambda sk, eq=None: self.on_open_slot_in_forge(sk, eq))
                if self.on_open_slot_in_forge
                else None
            ),
            on_craft_perfect_slot=(
                (lambda sk, rec: self.on_craft_perfect_slot(sk, rec))
                if self.on_craft_perfect_slot
                else None
            ),
            on_open_unique_guide=(
                (lambda unm: self.on_open_unique_guide(unm))
                if self.on_open_unique_guide
                else None
            ),
            on_paste_my_slot=lambda sk: self.on_paste_equipped_item(sk) if self.on_paste_equipped_item else None,
        )
        pd_scroll = QScrollArea()
        pd_scroll.setWidgetResizable(True)
        pd_scroll.setFrameShape(QFrame.Shape.NoFrame)
        pd_scroll.setStyleSheet("background:transparent;")
        pd_scroll.setWidget(self.exp_paperdoll)
        self.expanded_tabs.addTab(pd_scroll, "🧩 Build vs Yo")

        # Tab 3: 🛡️ Mi Equipo (10 Ranuras)
        t_gear = QWidget()
        tg_lay = QVBoxLayout(t_gear)
        tg_lay.setContentsMargins(8, 8, 8, 8)
        tg_lay.setSpacing(6)

        gt_bar = QHBoxLayout()
        gt_bar.setSpacing(6)
        self.btn_exp_scan = QPushButton("🎯 Escanear con Ctrl+C")
        self.btn_exp_scan.setCheckable(True)
        self.btn_exp_scan.clicked.connect(self._handle_quick_scan_clicked)
        gt_bar.addWidget(self.btn_exp_scan)
        b_exp_paste = QPushButton("📋 Pegar pieza copiada")
        b_exp_paste.clicked.connect(
            lambda: self.on_paste_equipped_item("") if self.on_paste_equipped_item else None
        )
        gt_bar.addWidget(b_exp_paste)
        self.lbl_exp_gear_count = QLabel("0/10 fijadas")
        self.lbl_exp_gear_count.setStyleSheet("color:#ffd98a; font-weight:700; font-size:11px;")
        gt_bar.addWidget(self.lbl_exp_gear_count)
        gt_bar.addStretch(1)
        tg_lay.addLayout(gt_bar)

        g_scroll = QScrollArea()
        g_scroll.setWidgetResizable(True)
        g_scroll.setFrameShape(QFrame.Shape.NoFrame)
        g_scroll.setStyleSheet("background:transparent;")
        g_inner = QWidget()
        self.exp_gear_grid = QGridLayout(g_inner)
        self.exp_gear_grid.setContentsMargins(0, 0, 4, 0)
        self.exp_gear_grid.setSpacing(6)
        g_scroll.setWidget(g_inner)
        tg_lay.addWidget(g_scroll, 1)
        self.expanded_tabs.addTab(t_gear, "🛡️ Mi Equipo (10)")

        # Tab 3: 💎 Gemas & Combo
        t_gems = QWidget()
        gm_lay = QVBoxLayout(t_gems)
        gm_lay.setContentsMargins(8, 8, 8, 8)
        gm_scroll = QScrollArea()
        gm_scroll.setWidgetResizable(True)
        gm_scroll.setFrameShape(QFrame.Shape.NoFrame)
        gm_scroll.setStyleSheet("background:transparent;")
        gm_inner = QWidget()
        self.exp_gems_lay = QVBoxLayout(gm_inner)
        self.exp_gems_lay.setContentsMargins(0, 0, 4, 0)
        self.exp_gems_lay.setSpacing(5)
        gm_scroll.setWidget(gm_inner)
        gm_lay.addWidget(gm_scroll, 1)
        self.expanded_tabs.addTab(t_gems, "💎 Gemas && Combo")

        # Tab 4: 💰 Mercado & F9 (Únicos Naranjas + Atributos)
        t_mkt = QWidget()
        mk_lay = QVBoxLayout(t_mkt)
        mk_lay.setContentsMargins(8, 8, 8, 8)
        mk_lay.setSpacing(6)

        mk_bar = QHBoxLayout()
        mk_bar.setSpacing(5)
        self.cmb_exp_mkt_mode = QComboBox()
        self.cmb_exp_mkt_mode.addItem("🧡 Único (Naranja)", "unique")
        self.cmb_exp_mkt_mode.addItem("🧬 Atributos", "attributes")
        self.cmb_exp_mkt_mode.setFixedWidth(145)
        mk_bar.addWidget(self.cmb_exp_mkt_mode)
        self.txt_exp_mkt_query = QLineEdit()
        self.txt_exp_mkt_query.setPlaceholderText("Ej.: Goldrim  o  spirit>=20 spell_gems>=2")
        self.txt_exp_mkt_query.returnPressed.connect(self._run_exp_market_search)
        mk_bar.addWidget(self.txt_exp_mkt_query, 1)
        b_mk_go = QPushButton("🔍 Buscar")
        b_mk_go.clicked.connect(self._run_exp_market_search)
        mk_bar.addWidget(b_mk_go)
        b_mk_web = QPushButton("🌐 Web")
        b_mk_web.clicked.connect(
            lambda: self.on_open_last_trade_url() if self.on_open_last_trade_url else None
        )
        mk_bar.addWidget(b_mk_web)
        mk_lay.addLayout(mk_bar)

        self.lbl_exp_mkt_summary = QLabel("Pulsa 🔍 Buscar o apunta un objeto en PoE 2 y pulsa F9.")
        self.lbl_exp_mkt_summary.setWordWrap(True)
        self.lbl_exp_mkt_summary.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_exp_mkt_summary.setStyleSheet("color:#d6cfc2; font-size:11px;")
        mk_lay.addWidget(self.lbl_exp_mkt_summary)

        mk_scroll = QScrollArea()
        mk_scroll.setWidgetResizable(True)
        mk_scroll.setFrameShape(QFrame.Shape.NoFrame)
        mk_scroll.setStyleSheet("background:transparent;")
        mk_inner = QWidget()
        self.exp_mkt_results_lay = QVBoxLayout(mk_inner)
        self.exp_mkt_results_lay.setContentsMargins(0, 0, 4, 0)
        self.exp_mkt_results_lay.setSpacing(5)
        mk_scroll.setWidget(mk_inner)
        mk_lay.addWidget(mk_scroll, 1)
        self.exp_mkt_tab = t_mkt
        self.expanded_tabs.addTab(t_mkt, "💰 Mercado && F9")

        wl.addWidget(self.expanded_tabs, 1)
        return wrap

    def _switch_mini_tab(self, idx: int) -> None:
        self.btn_tab_now.setChecked(idx == 0)
        self.btn_tab_attributes.setChecked(idx == 1)
        self.btn_tab_gear.setChecked(idx == 2)
        self.btn_tab_gems.setChecked(idx == 3)
        self.btn_tab_combo.setChecked(idx == 4)
        self.stack.setCurrentIndex(idx)
        self.adjustSize()

    def _handle_open_tree_clicked(self) -> None:
        if self.on_open_main_window is not None:
            # El mini-menú ya no muestra el árbol: el botón 🗺️ abre siempre la pestaña del Árbol 1:1.
            target_tab = 1
            self.on_open_main_window(target_tab)

    def _handle_open_full_app_clicked(self) -> None:
        if self.on_open_full_app is not None:
            self.on_open_full_app(True)
        elif self.on_open_main_window is not None:
            self.on_open_main_window(0)

    def set_click_through(self, enabled: bool) -> None:
        self._click_through = enabled
        self.lbl_ghost_badge.setVisible(enabled)
        try:
            hwnd = int(self.winId())
            user32 = ctypes.windll.user32
            ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            if enabled:
                ex_style |= WS_EX_LAYERED | WS_EX_TRANSPARENT
            else:
                ex_style &= ~WS_EX_TRANSPARENT
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex_style)
        except Exception:
            pass
        self.adjustSize()

    def is_click_through(self) -> bool:
        return self._click_through

    def _handle_quick_scan_clicked(self) -> None:
        new_state = not self._equip_scan_active
        self.set_equip_scan_mode(new_state, len(self._last_char.equipped_items) if self._last_char else 0)
        if self.on_toggle_equip_scan:
            self.on_toggle_equip_scan(new_state)

    def _run_exp_market_search(self) -> None:
        q = (self.txt_exp_mkt_query.text() or "").strip()
        mode = str(self.cmb_exp_mkt_mode.currentData() or "unique")
        if not q or not self.on_search_market_from_overlay:
            return
        self.lbl_exp_mkt_summary.setText(f"<i style='color:#fde68a;'>⏳ Buscando '{_esc(q)}' en el Mercado…</i>")
        self.on_search_market_from_overlay(mode, q)

    def _trigger_unique_search_in_overlay(self, unique_name: str) -> None:
        if not unique_name:
            return
        self.set_view_mode("expanded")
        self.expanded_tabs.setCurrentWidget(self.exp_mkt_tab)
        self.cmb_exp_mkt_mode.setCurrentIndex(0)
        self.txt_exp_mkt_query.setText(unique_name)
        self._run_exp_market_search()

    def _copy_quick_whisper_reply(self, template: str) -> None:
        buyer = self._last_whisper_buyer or ""
        if not buyer:
            return
        from PySide6.QtWidgets import QApplication

        if QApplication.instance():
            QApplication.clipboard().setText(template.format(b=buyer))
        self.show_price_message(f"📋 Copiado: {template.format(b=buyer)}")

    def _on_escape_pressed(self) -> None:
        if self._view_mode == "expanded":
            self.set_view_mode("normal")

    def _toggle_expand(self) -> None:
        if self._view_mode == "expanded":
            self.set_view_mode("normal")
        else:
            self.set_view_mode("expanded")

    def update_farming_strip(
        self,
        char_label: str,
        elapsed_str: str,
        maps_per_hour: float,
        deaths: int,
        bonus_text: str = "",
        pending_trades: int = 0,
    ) -> None:
        if not hasattr(self, "lbl_strip_info"):
            return
        bonus_html = f"  ·  <b style='color:#86efac;'>🌟 {_esc(bonus_text[:34])}</b>" if bonus_text else ""
        self.lbl_strip_info.setText(
            f"⚔️ <b>{_esc(char_label)}</b>  ·  ⏱️ {_esc(elapsed_str)}  ·  "
            f"🗺️ {maps_per_hour:.1f}/h  ·  💀 {int(deaths)}{bonus_html}"
        )
        self.btn_strip_trade.setText(f"💬 {int(pending_trades)}")
        if pending_trades > 0:
            self.btn_strip_trade.setStyleSheet(
                "background-color:#4c287a;color:#f3e8ff;border:1px solid #c084fc;font-size:10px;padding:1px 6px;"
            )
        else:
            self.btn_strip_trade.setStyleSheet("font-size:10px;padding:1px 6px;")

    def apply_section_visibility(self, sections: dict[str, bool]) -> None:
        """Muestra u oculta bloques del modo mini-HUD según preferencias del usuario."""
        cfg = dict(sections or {})
        self._overlay_sections = cfg
        show_stage = bool(cfg.get("stage_bar", True))
        show_next = bool(cfg.get("next_passive", True))
        show_tabs = bool(cfg.get("tabs_body", True))
        show_strip = bool(cfg.get("farming_strip", True))
        for w in (self.btn_prev, self.lbl_stage_pill, self.btn_auto, self.btn_next):
            w.setVisible(show_stage)
        self.lbl_now_line.setVisible(show_next if self._view_mode != "strip" else False)
        for w in (
            self.btn_tab_now, self.btn_tab_attributes, self.btn_tab_gear,
            self.btn_tab_gems, self.btn_tab_combo, self.stack,
        ):
            w.setVisible(show_tabs)
        if self._view_mode == "strip":
            self.strip_bar.setVisible(show_strip)
        self._suppress_size_persist = True
        try:
            self.adjustSize()
        finally:
            self._suppress_size_persist = False

    @property
    def view_mode(self) -> str:
        return self._view_mode

    def apply_overlay_preset(self, preset: str, emit_callback: bool = True) -> str:
        p = str(preset or "campaign").strip().lower()
        if p not in ("campaign", "farming", "trade"):
            p = "campaign"
        self._active_preset = p
        for pk, act in getattr(self, "_preset_actions", {}).items():
            try:
                act.setChecked(pk == p)
            except Exception:
                pass
        if p == "campaign":
            self.apply_section_visibility({
                "stage_bar": True,
                "next_passive": True,
                "tabs_body": True,
                "farming_strip": True,
            })
            self.set_view_mode("normal")
            self.show()
        elif p == "farming":
            self.set_view_mode("strip")
            self.show()
        elif p == "trade":
            self.hide()
        if emit_callback and self.on_preset_changed is not None:
            self.on_preset_changed(p)
        return p

    def set_view_mode(self, mode: str) -> None:
        if mode not in ("strip", "compact", "normal", "expanded"):
            mode = "normal"
        self._view_mode = mode
        if mode != "strip" and getattr(self, "_overlay_body_dirty", False) and getattr(self, "_pending_overlay_args", None):
            p_args = self._pending_overlay_args
            self._overlay_body_dirty = False
            self.update_overlay(*p_args)
        self._suppress_size_persist = True
        try:
            if mode == "strip":
                self._collapsed = True
                self.top_bar_widget.hide()
                self.lbl_now_line.hide()
                self.expanded_panel.hide()
                self.body_widget.hide()
                self.size_grip.hide()
                if hasattr(self, "grip_row_widget"):
                    self.grip_row_widget.hide()
                self.strip_bar.show()
                self.setMinimumSize(560, 0)
                self.setMaximumSize(860, 48)
                self.container.layout().activate()
                self.layout().activate()
                self.adjustSize()
                return

            self.strip_bar.hide()
            self.top_bar_widget.show()
            show_now = bool(getattr(self, "_overlay_sections", {}).get("next_passive", True))
            self.lbl_now_line.setVisible(show_now)

            if mode == "expanded":
                self._collapsed = False
                self.body_widget.hide()
                self.expanded_panel.show()
                self.size_grip.show()
                if hasattr(self, "grip_row_widget"):
                    self.grip_row_widget.show()
                self.btn_expand.setText("⤡")
                self.btn_collapse.setText("−")
                self.setMinimumSize(760, 520)
                self.setMaximumSize(920, 680)
                self.resize(800, 560)
                self._refresh_expanded_panel()
            elif mode == "compact":
                self._collapsed = True
                self.expanded_panel.hide()
                self.body_widget.hide()
                self.size_grip.hide()
                if hasattr(self, "grip_row_widget"):
                    self.grip_row_widget.hide()
                self.btn_expand.setText("⤢")
                self.btn_collapse.setText("+")
                self.setMinimumSize(455, 0)
                self.setMaximumSize(510, 16777215)
                if self.container.layout() is not None:
                    self.container.layout().activate()
                if self.layout() is not None:
                    self.layout().activate()
                sh_h = max(68, self.container.sizeHint().height())
                self.setMinimumSize(455, sh_h)
                self.setMaximumSize(510, sh_h + 10)
                self.resize(470, sh_h)
            else:
                self._collapsed = False
                self.expanded_panel.hide()
                self.body_widget.show()
                self.size_grip.show()
                if hasattr(self, "grip_row_widget"):
                    self.grip_row_widget.show()
                self.btn_expand.setText("⤢")
                self.btn_collapse.setText("−")
                self.setMinimumSize(455, 0)
                self.setMaximumSize(510, 16777215)
                if self.container.layout() is not None:
                    self.container.layout().activate()
                if self.layout() is not None:
                    self.layout().activate()
                sh = self.sizeHint()
                self.resize(max(455, min(510, sh.width())), max(160, sh.height()))
        finally:
            self._suppress_size_persist = False

    def _handle_go_hideout_clicked(self) -> None:
        try:
            from .hotkeys import send_poe2_chat_command
            if send_poe2_chat_command("/hideout"):
                return
        except Exception:
            pass
        if QApplication.instance():
            QApplication.clipboard().setText("/hideout")

    def _toggle_collapse(self) -> None:
        if self._view_mode == "compact":
            self.set_view_mode("normal")
        else:
            self.set_view_mode("compact")

    def _handle_hide_clicked(self) -> None:
        if self.on_hide_overlay:
            self.on_hide_overlay()
        else:
            self.hide()

    def _handle_quit_clicked(self) -> None:
        if self.on_quit_app:
            self.on_quit_app()

    def _mark_current_bonus(self) -> None:
        if self._current_bonus_zone_key:
            self.on_mark_bonus_done(self._current_bonus_zone_key)

    def update_overlay(
        self,
        char: CharacterState,
        build: Optional[BuildGuide],
        stage: Optional[BuildStage],
        zone_tip: Optional[ZoneTip],
        gear_advice: str = "",
        zone_quest_choice: str = "",
        build_attributes: Optional[list[str]] = None,
        damage_summary: str = "",
        level_alerts: Optional[list[str]] = None,
        phase_progress: Optional[PhaseProgressReport] = None,
    ) -> None:
        self._last_char = char
        self._last_build = build
        self._last_stage = stage
        self._last_progress = phase_progress
        self._pending_overlay_args = (
            char, build, stage, zone_tip, gear_advice, zone_quest_choice,
            build_attributes, damage_summary, level_alerts, phase_progress,
        )
        if not self.isVisible() or self._view_mode == "strip":
            self._overlay_body_dirty = True
            return
        self._overlay_body_dirty = False
        if self.icon_mgr is not None:
            cls_n = build.class_name if build else ""
            asc_n = build.ascendancy if build and build.ascendancy else char.class_or_ascendancy
            portrait = self.icon_mgr.find_class_or_ascendancy_portrait(cls_n, asc_n, size=30)
            if portrait is not None and not portrait.isNull():
                self.lbl_portrait.setPixmap(portrait)
                self.lbl_portrait.show()
            else:
                self.lbl_portrait.hide()

        asc_txt = f" • {char.class_or_ascendancy}" if char.class_or_ascendancy else ""
        self.lbl_char_hero.setText(f"{char.name} (Nv.{char.level}{asc_txt})")

        zone_txt = char.current_zone or "En espera de zona"
        act_txt = f" [{char.current_act}]" if char.current_act else ""
        self.lbl_zone_sub.setText(f"📍 {zone_txt}{act_txt}")

        if zone_tip and zone_tip.zone_name.lower() not in [x.lower() for x in char.completed_bonuses]:
            self._current_bonus_zone_key = zone_tip.zone_name
            self.lbl_bonus_title.setText(f"🌟 {zone_tip.reward_summary}")
            desc_html = _esc(zone_tip.how_to_get)
            if zone_quest_choice:
                desc_html += f"<br><b style='color:#fde047;'>👉 {_esc(zone_quest_choice)}</b>"
            self.lbl_bonus_desc.setText(desc_html)
            self.bonus_frame.show()
        else:
            self._current_bonus_zone_key = ""
            self.bonus_frame.hide()

        self.lbl_now_line.setText("👉 AHORA: selecciona una build en la ventana principal")
        _wipe_layout(self.now_lay)
        _wipe_layout(self.attributes_lay)
        _wipe_layout(self.gear_lay)
        _wipe_layout(self.skills_lay)
        _wipe_layout(self.combo_lay)

        if not build or not stage:
            self.lbl_stage_pill.setText("Selecciona una Build")
            self.now_lay.addWidget(QLabel("<i>Abre la ventana principal para elegir build.</i>"))
            self.adjustSize()
            return

        short_stage, _ = _split_clean_title(stage.name)
        if len(short_stage) > 26:
            short_stage = short_stage[:25] + "…"
        mode_dot = " • Manual" if build.active_stage_override else ""
        self.lbl_stage_pill.setText(f"{short_stage} (Nv.{stage.min_level}-{stage.max_level}){mode_dot}")

        # --- MINI-TAB 0: RESUMEN PRIORIZADO (ATRIBUTOS → EQUIPO → HABILIDADES) ---
        attrs = [a for a in (build_attributes or []) if a]
        if not attrs:
            attrs = ["spell_gems", "spirit", "all_attr"]
        first_attr = _BUILD_ATTRIBUTE_LABELS_ES.get(attrs[0], attrs[0])
        if damage_summary:
            attr_focus = f"{damage_summary} · {first_attr}"
        else:
            attr_focus = first_attr
        self.lbl_now_line.setText(
            f"👉 AHORA: 1️⃣ {_esc(attr_focus)} → 2️⃣ Equipo → 3️⃣ Habilidades"
        )

        gear_tip = (
            gear_advice.split("  •  ")[0]
            if gear_advice
            else (stage.gear_notes[0] if stage.gear_notes else "Vida y resistencias")
        )
        main_skill = stage.skills[0].main_skill if stage.skills else "Revisa tus gemas"
        for num, ico, txt in (
            ("1️⃣", "🧬", f"Atributos: <b style='color:#bfdbfe;'>{_esc(attr_focus)}</b>"),
            ("2️⃣", "🛡️", f"Equipo: {_esc(gear_tip[:80])}"),
            ("3️⃣", "💎", f"Habilidades: {_esc(main_skill.split('/')[0].strip()[:45])}"),
        ):
            row = QLabel(f"{num} {ico} {txt}")
            row.setTextFormat(Qt.TextFormat.RichText)
            row.setWordWrap(True)
            row.setStyleSheet("color: #ece5d8; font-size: 10px; border: none;")
            self.now_lay.addWidget(row)

        # Alertas por nivel/hito (informativas; no cambian la prioridad 1→2→3).
        for alert in list(level_alerts or [])[:2]:
            arow = QLabel(alert)
            arow.setTextFormat(Qt.TextFormat.RichText)
            arow.setWordWrap(True)
            arow.setStyleSheet(
                "color: #86efac; font-size: 10px; border: none; margin-top: 2px;"
            )
            self.now_lay.addWidget(arow)

        # --- MINI-TAB 1: ATRIBUTOS QUE BUSCA LA BUILD (PRIORIDAD 1) ---
        a_hdr = QLabel(
            "<b style='color:#93c5fd;font-size:11px;'>1️⃣ ATRIBUTOS QUE BUSCA TU BUILD</b>"
        )
        self.attributes_lay.addWidget(a_hdr)
        if damage_summary:
            d_lbl = QLabel(
                f"🎯 Daño buscado: <b style='color:#bfdbfe;'>{_esc(damage_summary)}</b>"
            )
            d_lbl.setTextFormat(Qt.TextFormat.RichText)
            d_lbl.setWordWrap(True)
            d_lbl.setStyleSheet("color: #dbeafe; font-size: 10px; border: none;")
            self.attributes_lay.addWidget(d_lbl)
        for idx, attr in enumerate(attrs[:5], start=1):
            label = _BUILD_ATTRIBUTE_LABELS_ES.get(attr, attr)
            a_row = QLabel(
                f"<b style='color:#fde047;'>{idx}.</b> {_esc(label)}"
            )
            a_row.setTextFormat(Qt.TextFormat.RichText)
            a_row.setStyleSheet("color: #e8e1d3; font-size: 10px; border: none;")
            self.attributes_lay.addWidget(a_row)
        a_tip = QLabel(
            "<span style='color:#9c9488;font-size:9px;'>Se usan también para tasar objetos en el mercado.</span>"
        )
        a_tip.setTextFormat(Qt.TextFormat.RichText)
        self.attributes_lay.addWidget(a_tip)

        # --- MINI-TAB 2: EQUIPO Y ÚNICOS CLAVE ---
        tips: list[str] = []
        if gear_advice:
            tips.append(gear_advice.split("  •  ")[0])
        for gn in stage.gear_notes[:2]:
            if len(tips) < 3:
                tips.append(gn)
        for t in tips[:3]:
            tl = QLabel(f"<span style='color:#e5dec9;font-size:11px;'>• {_esc(t[:135])}</span>")
            tl.setWordWrap(True)
            self.gear_lay.addWidget(tl)

        if stage.unique_items:
            u_row = QHBoxLayout()
            u_row.setContentsMargins(0, 2, 0, 0)
            u_row.setSpacing(5)
            for un in stage.unique_items[:3]:
                u_chip = QFrame()
                u_chip.setStyleSheet(
                    ".QFrame { background-color: #2b180d; border: 1px solid #a85b22; border-radius: 5px; }"
                )
                ul = QHBoxLayout(u_chip)
                ul.setContentsMargins(5, 2, 6, 2)
                ul.setSpacing(4)
                if self.icon_mgr is not None:
                    uic = QLabel()
                    uic.setFixedSize(16, 16)
                    uic.setPixmap(self.icon_mgr.get_unique_pixmap(un, size=16))
                    ul.addWidget(uic)
                ut = QLabel(f"<b style='color:#ffab66;font-size:10px;'>{_esc(un[:24])}</b>")
                ul.addWidget(ut)
                u_row.addWidget(u_chip)
            u_row.addStretch(1)
            self.gear_lay.addLayout(u_row)

        # --- MINI-TAB 3: HABILIDADES SIGUIENTES (PRIORIDAD 3) ---
        h_hdr = QLabel("<b style='color:#7ee0ec;font-size:11px;'>3️⃣ HABILIDADES SIGUIENTES</b>")
        self.skills_lay.addWidget(h_hdr)
        if stage.skills:
            for sg in stage.skills[:4]:
                clean_sk, sk_role = _split_clean_title(sg.main_skill)
                card = QFrame()
                card.setStyleSheet(
                    ".QFrame { background-color: rgba(24, 24, 34, 200); border: 1px solid #383126; border-radius: 6px; }"
                )
                cl = QHBoxLayout(card)
                cl.setContentsMargins(6, 4, 6, 4)
                cl.setSpacing(7)

                if self.icon_mgr is not None:
                    ic_lbl = QLabel()
                    ic_lbl.setFixedSize(26, 26)
                    ic_lbl.setPixmap(self.icon_mgr.get_skill_pixmap(clean_sk, size=26))
                    cl.addWidget(ic_lbl)

                vcol = QVBoxLayout()
                vcol.setContentsMargins(0, 0, 0, 0)
                vcol.setSpacing(2)

                sk_lbl = QLabel(f"<b style='color:#ffd98a;font-size:11px;'>{_esc(clean_sk)}</b>")
                if sk_role or sg.notes:
                    sk_lbl.setToolTip(" — ".join(x for x in (sk_role, sg.notes) if x))
                vcol.addWidget(sk_lbl)

                if sg.supports:
                    sup_row = QHBoxLayout()
                    sup_row.setContentsMargins(0, 0, 0, 0)
                    sup_row.setSpacing(4)
                    for sp in sg.supports[:4]:
                        sp_short = sp.split("/")[0].strip()
                        if self.icon_mgr is not None:
                            sp_ic = QLabel()
                            sp_ic.setFixedSize(16, 16)
                            sp_ic.setPixmap(self.icon_mgr.get_support_pixmap(sp_short, size=16))
                            sp_ic.setToolTip(sp)
                            sup_row.addWidget(sp_ic)
                    sup_names = " · ".join(_esc(s.split("/")[0].strip()) for s in sg.supports[:3])
                    sup_txt = QLabel(f"<span style='color:#9fe8f0;font-size:10px;'>{sup_names}</span>")
                    sup_row.addWidget(sup_txt, 1)
                    vcol.addLayout(sup_row)

                cl.addLayout(vcol, 1)
                self.skills_lay.addWidget(card)
        else:
            self.skills_lay.addWidget(QLabel("<span style='color:#9c9488;font-size:11px;'>Sin gemas en esta etapa.</span>"))

        # --- MINI-TAB 4: COMBO / ROTACIÓN Y ELECCIONES DE MISIÓN ---
        c_top = QLabel("<b style='color:#fbbf24;font-size:11px;'>4️⃣ CÓMO JUGAR</b>")
        self.combo_lay.addWidget(c_top)
        if build.combo_rotation:
            c_hdr = QLabel("<b style='color:#fbbf24;font-size:11px;'>🔥 Cómo jugar / Combo:</b>")
            self.combo_lay.addWidget(c_hdr)
            for cb_ln in build.combo_rotation[:2]:
                short_cb = cb_ln.split("(")[0].strip() if len(cb_ln) > 150 and "(" in cb_ln[60:] else cb_ln
                cl_lbl = QLabel(f"• {short_cb}")
                cl_lbl.setStyleSheet("color: #ece4d4; font-size: 10px;")
                cl_lbl.setWordWrap(True)
                self.combo_lay.addWidget(cl_lbl)

        if build.quest_choices:
            q_hdr = QLabel("<b style='color:#86efac;font-size:11px;margin-top:2px;'>🏆 Qué elegir en Misiones:</b>")
            self.combo_lay.addWidget(q_hdr)
            for q_ln in build.quest_choices[:2]:
                short_q = q_ln.split("(")[0].strip() if len(q_ln) > 140 and "(" in q_ln[55:] else q_ln
                ql_lbl = QLabel(f"• {short_q}")
                ql_lbl.setStyleSheet("color: #d8eed5; font-size: 10px;")
                ql_lbl.setWordWrap(True)
                self.combo_lay.addWidget(ql_lbl)

        if not build.combo_rotation and not build.quest_choices:
            nt = stage.gameplay_notes or "Revisa la pestaña principal para detalles completos."
            nl = QLabel(f"<span style='color:#dcd4c4;font-size:10px;'>{_esc(nt[:180])}</span>")
            nl.setWordWrap(True)
            self.combo_lay.addWidget(nl)

        if self._view_mode == "expanded":
            self._refresh_expanded_panel()
        self._suppress_size_persist = True
        try:
            self.adjustSize()
        finally:
            self._suppress_size_persist = False

    def _refresh_expanded_panel(self) -> None:
        if not hasattr(self, "exp_prog_lay"):
            return
        char = self._last_char
        build = self._last_build
        stage = self._last_stage
        prog = self._last_progress

        _wipe_layout(self.exp_prog_lay)
        _wipe_layout(self.exp_gear_grid)
        _wipe_layout(self.exp_gems_lay)

        if stage and prog:
            self.lbl_exp_stage.setText(f"{stage.name} ({prog.stage_level_range})")
            self.prg_exp_overall.setValue(max(0, min(100, int(prog.overall_pct))))
            self._exp_kpis["passives"].setText(
                f"{prog.passives_done}/{prog.passives_total} ({prog.passives_pct}%)" if prog.passives_total else "-"
            )
            self._exp_kpis["gems"].setText(
                f"{prog.gems_done}/{prog.gems_total} ({prog.gems_pct}%)" if prog.gems_total else "-"
            )
            self._exp_kpis["gear"].setText(f"{prog.equipped_count}/10 ({prog.gear_pct}%)")
            self._exp_kpis["res"].setText(f"{prog.res_pct}% (meta {prog.res_target}%)")
            for rk, bar in self._exp_res_bars.items():
                bar.setMaximum(max(35, prog.res_target if rk != "chaos_res" else 75))
                val = int(prog.res_totals.get(rk, 0))
                bar.setValue(min(bar.maximum(), val))
                lbl_r = {"fire_res": "Fuego", "cold_res": "Frío", "lightning_res": "Rayo", "chaos_res": "Caos"}[rk]
                bar.setFormat(f"{lbl_r}: {val}% / {bar.maximum()}%")

            if prog.next_actions:
                act_box = QFrame()
                act_box.setStyleSheet(".QFrame { background:#18201a; border:1px solid #3c7a52; border-radius:6px; }")
                al = QVBoxLayout(act_box)
                al.setContentsMargins(9, 6, 9, 6)
                al.setSpacing(2)
                hdr = QLabel("<b style='color:#86efac;font-size:11px;'>🎯 Próximos pasos recomendados en esta fase:</b>")
                hdr.setStyleSheet("border:none;")
                al.addWidget(hdr)
                for a in prog.next_actions:
                    la = QLabel(f"• {a}")
                    la.setWordWrap(True)
                    la.setStyleSheet("color:#e6f4ea; font-size:11px; border:none;")
                    al.addWidget(la)
                self.exp_prog_lay.addWidget(act_box)

            # Objetos Únicos (Naranjas) con búsqueda 1-clic
            u_hdr_txt = "🧡 Objetos Únicos (Naranjas) de esta fase"
            if prog.uniques_from_other_stages:
                u_hdr_txt = "🧡 Objetos Únicos (Naranjas) de la build (esta fase no lista ninguno propio)"
            u_hdr = QLabel(f"<b style='color:#ff9b4e;font-size:11.5px;'>{u_hdr_txt} ({prog.uniques_done}/{prog.uniques_total})</b>")
            self.exp_prog_lay.addWidget(u_hdr)
            if prog.uniques:
                for u in prog.uniques:
                    ucard = QFrame()
                    u_border = "#34d399" if u.owned else "#c26d2a"
                    ucard.setStyleSheet(f".QFrame {{ background:#1d1612; border:1px solid {u_border}; border-radius:6px; }}")
                    if u.drop_tooltip:
                        ucard.setToolTip(u.drop_tooltip)
                    ul = QHBoxLayout(ucard)
                    ul.setContentsMargins(8, 6, 8, 6)
                    ul.setSpacing(8)
                    if self.icon_mgr is not None:
                        uic = QLabel()
                        uic.setFixedSize(32, 32)
                        uic.setPixmap(self.icon_mgr.get_unique_pixmap(u.name, size=32))
                        uic.setStyleSheet("border:none;")
                        ul.addWidget(uic)
                    chk_u = QCheckBox()
                    chk_u.setChecked(u.owned)
                    chk_u.setEnabled(not u.equipped)
                    chk_u.setToolTip("Equipado automáticamente" if u.equipped else "Marcar como conseguido")
                    chk_u.toggled.connect(
                        lambda checked, un=u.name: self.on_toggle_unique_owned(un, checked)
                        if self.on_toggle_unique_owned
                        else None
                    )
                    ul.addWidget(chk_u)
                    utxt_col = QVBoxLayout()
                    utxt_col.setContentsMargins(0, 0, 0, 0)
                    utxt_col.setSpacing(1)
                    st_tag = " <span style='color:#4ade80;'>[Equipado]</span>" if u.equipped else (
                        " <span style='color:#86efac;'>[Lo tengo]</span>" if u.owned else ""
                    )
                    base_part = f" <span style='color:#a9a192;font-size:10px;'>({_esc(u.base_type)})</span>" if u.base_type else ""
                    ulbl = QLabel(f"<b style='color:#ffb06e;font-size:11.5px;'>{_esc(u.name)}</b>{base_part}{st_tag}")
                    ulbl.setStyleSheet("border:none;")
                    utxt_col.addWidget(ulbl)
                    if u.drop_short:
                        d_col = "#fde68a" if u.boss_exclusive else "#7ee0ec"
                        loc_extra = f" — {_esc(u.drop_location)}" if (u.boss_exclusive and u.drop_location) else ""
                        dlbl = QLabel(f"<span style='color:{d_col};font-size:10px;'>{_esc(u.drop_short)}{loc_extra}</span>")
                        dlbl.setWordWrap(True)
                        dlbl.setStyleSheet("border:none;")
                        utxt_col.addWidget(dlbl)
                    ul.addLayout(utxt_col, 1)
                    b_find = QPushButton("🔍 Buscar Precio")
                    b_find.setStyleSheet("font-size:10.5px; padding:3px 8px;")
                    b_find.clicked.connect(lambda _=False, un=u.name: self._trigger_unique_search_in_overlay(un))
                    ul.addWidget(b_find)
                    self.exp_prog_lay.addWidget(ucard)
            else:
                self.exp_prog_lay.addWidget(QLabel("<i style='color:#8c8478;font-size:11px;'>Esta build no enumera objetos únicos naranjas todavía.</i>"))
        else:
            self.lbl_exp_stage.setText("Selecciona una build en la ventana principal")
            self.exp_prog_lay.addWidget(QLabel("<i>Sin datos de fase.</i>"))
        self.exp_prog_lay.addStretch(1)

        # Tab 2: Mi Equipo (10 Ranuras)
        equipped = dict(char.equipped_items or {}) if char else {}
        self.lbl_exp_gear_count.setText(f"{len(equipped)}/10 fijadas")
        for idx, (sk, slbl) in enumerate(EQUIPMENT_SLOT_LABELS.items()):
            ent = equipped.get(sk)
            card = QFrame()
            if ent:
                sc = float(ent.get("score", 0.0) or 0.0)
                bcol = "#34d399" if sc >= 70 else ("#f59e0b" if sc >= 45 else "#ef4444")
                card.setStyleSheet(f".QFrame {{ background:#131622; border:1px solid {bcol}; border-radius:6px; }}")
            else:
                card.setStyleSheet(".QFrame { background:#0f1119; border:1px dashed #3a332a; border-radius:6px; }")
            cl = QHBoxLayout(card)
            cl.setContentsMargins(8, 5, 8, 5)
            cl.setSpacing(6)
            if ent and self.icon_mgr is not None:
                lic = QLabel()
                lic.setFixedSize(28, 30)
                lic.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lic.setStyleSheet("border:none;")
                pm = self.icon_mgr.get_base_item_pixmap(
                    str(ent.get("base_type") or ""), item_class=str(ent.get("item_class") or ""), max_w=26, max_h=28
                )
                if pm is not None and not pm.isNull():
                    lic.setPixmap(pm)
                    cl.addWidget(lic)
            vcol = QVBoxLayout()
            vcol.setSpacing(1)
            if ent:
                sc = float(ent.get("score", 0.0) or 0.0)
                nm = str(ent.get("name") or ent.get("base_type") or "?")[:22]
                l1 = QLabel(f"<b style='color:#d9a05b;font-size:10px;'>{_esc(slbl)}</b> <span style='color:#86efac;'>({sc:.0f})</span>")
                l1.setStyleSheet("border:none;")
                l2 = QLabel(f"<span style='color:#f3ede0;font-size:11px;'>{_esc(nm)}</span>")
                l2.setStyleSheet("border:none;")
                vcol.addWidget(l1)
                vcol.addWidget(l2)
                cl.addLayout(vcol, 1)
                brm = QPushButton("✕")
                brm.setFixedSize(22, 22)
                brm.clicked.connect(
                    lambda _=False, key=sk: self.on_remove_equipped_slot(key)
                    if self.on_remove_equipped_slot
                    else None
                )
                cl.addWidget(brm)
            else:
                l1 = QLabel(f"<b style='color:#8f8575;font-size:10px;'>{_esc(slbl)}</b>")
                l1.setStyleSheet("border:none;")
                l2 = QLabel("<i style='color:#6b7280;font-size:10px;'>Sin fijar</i>")
                l2.setStyleSheet("border:none;")
                vcol.addWidget(l1)
                vcol.addWidget(l2)
                cl.addLayout(vcol, 1)
                bp = QPushButton("📋 Pegar")
                bp.setStyleSheet("font-size:10px; padding:2px 6px;")
                bp.clicked.connect(
                    lambda _=False, key=sk: self.on_paste_equipped_item(key)
                    if self.on_paste_equipped_item
                    else None
                )
                cl.addWidget(bp)
            self.exp_gear_grid.addWidget(card, idx // 2, idx % 2)

        # Tab 3: Gemas Checklist + Combo
        if prog and prog.gem_items:
            gh = QLabel(f"<b style='color:#93c5fd;font-size:11.5px;'>💎 Checklist de Gemas y Soportes ({prog.gems_done}/{prog.gems_total})</b>")
            self.exp_gems_lay.addWidget(gh)
            for g in prog.gem_items:
                row_w = QFrame()
                row_w.setStyleSheet(
                    f".QFrame {{ background:{'#122219' if g.owned else '#151621'}; border:1px solid {'#34d399' if g.owned else '#32303e'}; border-radius:5px; }}"
                )
                rl = QHBoxLayout(row_w)
                rl.setContentsMargins(7, 3, 7, 3)
                rl.setSpacing(6)
                cb = QCheckBox()
                cb.setChecked(g.owned)
                cb.toggled.connect(
                    lambda checked, gk=g.key: self.on_toggle_gem_owned(gk, checked)
                    if self.on_toggle_gem_owned
                    else None
                )
                rl.addWidget(cb)
                if self.icon_mgr is not None:
                    gic = QLabel()
                    gic.setFixedSize(20, 20)
                    gic.setPixmap(
                        self.icon_mgr.get_support_pixmap(g.name, size=20)
                        if g.is_support
                        else self.icon_mgr.get_skill_pixmap(g.name, size=20)
                    )
                    gic.setStyleSheet("border:none;")
                    rl.addWidget(gic)
                tag = f"<span style='color:#9ca3af;'>({ _esc(g.parent_skill) })</span>" if g.is_support else "<b style='color:#ffd98a;'>[Activa]</b>"
                gl = QLabel(f"<span style='color:#f3ede0;font-size:11px;'>{_esc(g.name)}</span> {tag}")
                gl.setStyleSheet("border:none;")
                rl.addWidget(gl, 1)
                self.exp_gems_lay.addWidget(row_w)
        if build and build.combo_rotation:
            self.exp_gems_lay.addWidget(QLabel("<b style='color:#fbbf24;font-size:11.5px;'>🔥 Combo / Rotación</b>"))
            for c_ln in build.combo_rotation[:4]:
                lc = QLabel(f"• {c_ln}")
                lc.setWordWrap(True)
                lc.setStyleSheet("color:#e6dfd1; font-size:10.5px;")
                self.exp_gems_lay.addWidget(lc)
        self.exp_gems_lay.addStretch(1)

        if self._last_trade_result is not None:
            self._populate_expanded_market(self._last_trade_result)
        if hasattr(self, "exp_paperdoll"):
            self.exp_paperdoll.update_state(char, build, stage)

    def _populate_expanded_market(self, res: TradeSearchResult) -> None:
        if not hasattr(self, "exp_mkt_results_lay"):
            return
        _wipe_layout(self.exp_mkt_results_lay)
        warn = f" <span style='color:#ff7b7b;'>· {_esc(res.price_fixer_warning)}</span>" if res.price_fixer_warning else ""
        self.lbl_exp_mkt_summary.setText(
            f"<b style='color:#ffd98a;'>{_esc(res.item_query)}</b> · "
            f"Real: <b style='color:#7ee787;'>{_esc(res.median_price_label)}</b> · "
            f"Mín: <b style='color:#fde68a;'>{_esc(res.min_price_label)}</b> ({res.total_found} ofertas){warn}"
        )
        for lst in (res.listings or [])[:6]:
            card = QFrame()
            card.setStyleSheet(".QFrame { background:#151622; border:1px solid #3c3428; border-radius:6px; }")
            cl = QHBoxLayout(card)
            cl.setContentsMargins(8, 5, 8, 5)
            cl.setSpacing(8)
            p_col = "#ff7b7b" if lst.is_price_fix_suspect else "#7ee787"
            plbl = QLabel(f"<b style='color:{p_col};font-size:12px;'>{_esc(lst.price_label)}</b>")
            plbl.setFixedWidth(90)
            plbl.setStyleSheet("border:none;")
            cl.addWidget(plbl)
            mods_short = " · ".join((lst.explicit_mods or [])[:2])
            if len(mods_short) > 95:
                mods_short = mods_short[:94] + "…"
            d_txt = f"<b style='color:#f3ede0;'>{_esc(lst.name or lst.type_line)}</b> <span style='color:#9c9488;'>(iLvl {lst.ilvl})</span>"
            if mods_short:
                d_txt += f"<br><span style='color:#93c5fd;font-size:10px;'>{_esc(mods_short)}</span>"
            dlbl = QLabel(d_txt)
            dlbl.setWordWrap(True)
            dlbl.setStyleSheet("border:none;")
            cl.addWidget(dlbl, 1)
            slbl = QLabel(f"<span style='color:#9c9488;font-size:10px;'>{_esc(lst.indexed_ago)}</span>")
            slbl.setStyleSheet("border:none;")
            cl.addWidget(slbl)
            self.exp_mkt_results_lay.addWidget(card)
        if not res.listings:
            self.exp_mkt_results_lay.addWidget(QLabel("<i style='color:#8c8478;'>Sin ofertas encontradas.</i>"))
        self.exp_mkt_results_lay.addStretch(1)

    def show_item_evaluation_preview(self, report: ItemEvaluationReport) -> None:
        it = report.item
        rarity_col = "#ff9b4e" if it.rarity.lower().startswith("uniq") else "#fde047"
        parts: list[str] = [
            f"<b style='color:{rarity_col};'>🔎 {_esc(it.name or it.base_type)}</b>"
        ]
        if report.active_fit:
            af = report.active_fit
            sc_col = "#4ade80" if af.score >= 66 else ("#fde047" if af.score >= 48 else "#cbd5e1")
            parts.append(f"Tu Build: <b style='color:{sc_col};'>{af.tier} ({af.score}/100)</b>")
        if report.best_alt_fit:
            bf = report.best_alt_fit
            who = bf.character_name or bf.build_title[:20]
            parts.append(f"<b style='color:#38bdf8;'>💡 Guárdalo para {_esc(who)} ({bf.tier})</b>")

        self._last_eval_html = "<br>".join(parts)
        self.lbl_price_toast.setText(
            self._last_eval_html + "<br><i style='color:#b8b0a0;'>⏳ Tasando en Market...</i>"
        )
        self.price_frame.show()
        self.adjustSize()
        self._price_hide_timer.start(20_000)

    def show_price_toast(self, res: TradeSearchResult, append_to_eval: bool = False) -> None:
        self._last_trade_result = res
        self._populate_expanded_market(res)
        price_block = (
            f"💰 Real: <b style='color:#7ee787;'>{_esc(res.median_price_label)}</b>  |  "
            f"Mín: <b style='color:#ffd875;'>{_esc(res.min_price_label)}</b> "
            f"<span style='color:#a9a092;'>({res.total_found})</span>"
        )
        if res.price_fixer_warning:
            price_block += f"<br><span style='color:#ff7b7b;font-weight:700;'>{_esc(res.price_fixer_warning)}</span>"
        if res.listings:
            top_lines = []
            for lst in res.listings[:3]:
                short_nm = (lst.name or lst.type_line or "")[:24]
                flag = "⚠️ " if lst.is_price_fix_suspect else ""
                top_lines.append(f"{flag}<b style='color:#fde68a;'>{_esc(lst.price_label)}</b> · {_esc(short_nm)}")
            price_block += "<br><span style='color:#cfc6b6;font-size:10px;'>" + "<br>".join(top_lines) + "</span>"

        if append_to_eval and self._last_eval_html:
            html = self._last_eval_html + "<br>" + price_block
        else:
            html = f"<b style='color:#ff9b4e;'>🧡 {_esc(res.item_query)}</b><br>" + price_block
        self.lbl_price_toast.setText(html)
        self.price_frame.show()
        self.adjustSize()
        self._price_hide_timer.start(20_000)

    def set_inventory_scan_mode(self, active: bool, count: int = 0) -> None:
        if active:
            self.inventory_mode_frame.setStyleSheet(
                ".QFrame { background:#10222e; border:1px solid #38bdf8; border-radius:6px; }"
            )
            self.lbl_inventory_mode.setText(
                f"<b style='color:#9ef0ff;'>📦 MODO LOTE INVENTARIO ACTIVO</b> — F10/Ctrl+C guardan objetos ({int(count)} guardados). "
                f"<span style='color:#ffd88a;'>Desactívalo para volver a evaluar drops con F9.</span>"
            )
            self.inventory_mode_frame.show()
        else:
            self.inventory_mode_frame.hide()
        self.adjustSize()

    def set_equip_scan_mode(self, active: bool, count: int = 0, slot_summary_html: str = "") -> None:
        self._equip_scan_active = bool(active)
        if hasattr(self, "btn_quick_scan"):
            self.btn_quick_scan.blockSignals(True)
            self.btn_quick_scan.setChecked(self._equip_scan_active)
            self.btn_quick_scan.blockSignals(False)
        if hasattr(self, "act_mini_scan"):
            self.act_mini_scan.blockSignals(True)
            self.act_mini_scan.setChecked(self._equip_scan_active)
            self.act_mini_scan.blockSignals(False)
        if hasattr(self, "btn_exp_scan"):
            self.btn_exp_scan.blockSignals(True)
            self.btn_exp_scan.setChecked(self._equip_scan_active)
            self.btn_exp_scan.setText("⏹️ Terminar Escaneo" if self._equip_scan_active else "🎯 Escanear con Ctrl+C")
            self.btn_exp_scan.blockSignals(False)
        if active:
            self.inventory_mode_frame.setStyleSheet(
                ".QFrame { background:#0f261b; border:1px solid #34d399; border-radius:6px; }"
            )
            extra = f"<br><span style='font-size:9.5px;'>{slot_summary_html}</span>" if slot_summary_html else ""
            self.lbl_inventory_mode.setText(
                f"<b style='color:#6ee7b7;'>🛡️ ESCANEO DE MI EQUIPO ACTIVO ({int(count)}/10)</b> — Pulsa <b>Ctrl+C</b> sobre tus piezas en PoE 2.{extra}"
            )
            self.inventory_mode_frame.show()
        else:
            self.inventory_mode_frame.hide()
        self.adjustSize()

    def show_price_message(self, message: str) -> None:
        self._last_eval_html = ""
        self.lbl_price_toast.setText(f"<span style='color:#ffad66;'>💰 {_esc(message)}</span>")
        self.price_frame.show()
        self.adjustSize()
        self._price_hide_timer.start(8_000)

    def show_trade_whisper_toast(self, data: dict[str, str]) -> None:
        self._last_whisper_buyer = str(data.get("buyer", "") or "").strip()
        loc = f" • Alijo <b>'{_esc(data['tab'])}'</b>" if data.get("tab") else ""
        self.lbl_whisper_toast.setText(
            f"<b style='color:#c4b5fd;'>🔔 COMPRA:</b> <b>{_esc(data.get('buyer', '?'))}</b> → "
            f"<b>{_esc(data.get('item', ''))}</b> (<b style='color:#fde047;'>{_esc(data.get('price', ''))}</b>){loc}"
        )
        self.whisper_frame.show()
        self.adjustSize()
        self._whisper_hide_timer.start(24_000)

    def _hide_price_toast(self) -> None:
        self._last_eval_html = ""
        self.price_frame.hide()
        self.adjustSize()

    def _hide_whisper_toast(self) -> None:
        self.whisper_frame.hide()
        self.adjustSize()

    def set_position_locked(self, locked: bool) -> None:
        self._position_locked = bool(locked)
        if hasattr(self, "act_mini_lock"):
            self.act_mini_lock.blockSignals(True)
            self.act_mini_lock.setChecked(self._position_locked)
            self.act_mini_lock.blockSignals(False)
        if hasattr(self, "lbl_drag_grip"):
            self.lbl_drag_grip.setText("🔒" if self._position_locked else "⠿")
            self.lbl_drag_grip.setCursor(
                QCursor(Qt.CursorShape.ArrowCursor if self._position_locked else Qt.CursorShape.SizeAllCursor)
            )
            self.lbl_drag_grip.setToolTip(
                "Posición bloqueada (desbloquea en ⋯)" if self._position_locked else "Arrastra para mover el Mini-HUD (se imanta a los bordes)"
            )
        if self.on_lock_changed is not None:
            self.on_lock_changed(self._position_locked)

    def set_hover_fade_enabled(self, enabled: bool) -> None:
        self._hover_fade_enabled = bool(enabled)
        if hasattr(self, "act_mini_hover"):
            self.act_mini_hover.blockSignals(True)
            self.act_mini_hover.setChecked(self._hover_fade_enabled)
            self.act_mini_hover.blockSignals(False)
        self._apply_hover_fade(self._is_hovered)
        if self.on_hover_fade_changed is not None:
            self.on_hover_fade_changed(self._hover_fade_enabled)

    def set_auto_hide_blur_checked(self, enabled: bool) -> None:
        if hasattr(self, "act_mini_auto_hide_blur"):
            self.act_mini_auto_hide_blur.blockSignals(True)
            self.act_mini_auto_hide_blur.setChecked(bool(enabled))
            self.act_mini_auto_hide_blur.blockSignals(False)

    def _apply_hover_fade(self, hovered: bool) -> None:
        self._is_hovered = bool(hovered)
        dim = self._hover_fade_enabled and not self._is_hovered
        btn_style = (
            "QPushButton { background: transparent; border: 1px solid transparent; color: rgba(214,207,194,105); padding: 2px 4px; }"
            "QPushButton:hover { background: rgba(50,46,66,220); border-color: #b0843e; color: #ffd98a; }"
            if dim
            else ""
        )
        no_ind = " QPushButton::menu-indicator { image: none; width: 0px; }"
        for attr in ("btn_expand", "btn_collapse", "btn_mini_more", "btn_hide"):
            w = getattr(self, attr, None)
            if w is not None:
                if attr == "btn_mini_more":
                    w.setStyleSheet((btn_style + no_ind) if dim else no_ind.strip())
                else:
                    w.setStyleSheet(btn_style)
        if hasattr(self, "lbl_drag_grip"):
            self.lbl_drag_grip.setStyleSheet(
                "color: rgba(140,127,106,80); font-size:13px; padding:0px 2px;"
                if dim
                else "color:#b09b76; font-size:13px; padding:0px 2px;"
            )

    def snap_to_corner(self, corner: str, margin: int = 16) -> None:
        screen = QGuiApplication.screenAt(self.geometry().center()) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        av = screen.availableGeometry()
        self.adjustSize()
        w = max(120, self.width())
        h = max(40, self.height())
        if corner == "tr":
            nx, ny = av.right() - w - margin, av.top() + margin
        elif corner == "bl":
            nx, ny = av.left() + margin, av.bottom() - h - margin
        elif corner == "br":
            nx, ny = av.right() - w - margin, av.bottom() - h - margin
        else:
            nx, ny = av.left() + margin, av.top() + margin
        self.move(nx, ny)
        self.on_position_changed(nx, ny)

    def enterEvent(self, event) -> None:
        self._apply_hover_fade(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if not (hasattr(self, "mini_more_menu") and self.mini_more_menu.isVisible()):
            self._apply_hover_fade(False)
        super().leaveEvent(event)

    def _trigger_rare_slot_search_in_overlay(self, rec: dict) -> None:
        self.set_view_mode("expanded")
        self.expanded_tabs.setCurrentWidget(self.exp_mkt_tab)
        if hasattr(self, "cmb_exp_mkt_mode"):
            idx = self.cmb_exp_mkt_mode.findData("attributes")
            if idx >= 0:
                self.cmb_exp_mkt_mode.setCurrentIndex(idx)
        slot_low = str(rec.get("slot") or rec.get("slot_key") or "").strip().lower()
        query_by_slot = {
            "boots": "move_speed>=25 ele_res>=30",
            "botas": "move_speed>=25 ele_res>=30",
            "weapon": "attack_speed>=12 crit_bonus>=15",
            "arma": "attack_speed>=12 crit_bonus>=15",
            "amulet": "spirit>=20 life>=40",
            "amuleto": "spirit>=20 life>=40",
        }
        q_str = query_by_slot.get(slot_low, "life>=50 ele_res>=40")
        if hasattr(self, "txt_exp_mkt_query"):
            self.txt_exp_mkt_query.setText(q_str)
            if hasattr(self, "_run_exp_market_search"):
                self._run_exp_market_search()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if (
            self.isVisible()
            and not getattr(self, "_suppress_size_persist", False)
            and self._view_mode == "normal"
            and self.on_size_changed is not None
        ):
            self.on_size_changed(self.width(), self.height())

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and not self._position_locked:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None and not self._position_locked and (event.buttons() & Qt.MouseButton.LeftButton):
            target_pos = event.globalPosition().toPoint() - self._drag_offset
            screen = QGuiApplication.screenAt(event.globalPosition().toPoint()) or QGuiApplication.primaryScreen()
            if screen is not None:
                target_pos = snap_rect_to_screen_edges(
                    QRect(target_pos, self.size()), screen.availableGeometry(), threshold=16
                )
            self.move(target_pos)
            event.accept()

    def clamp_to_visible_screens(self) -> None:
        """Evita que el Mini-HUD quede perdido fuera de pantalla tras desconectar o cambiar un monitor."""
        screens = QGuiApplication.screens()
        if not screens:
            return
        pos = self.pos()
        w = max(120, self.width())
        h = max(40, self.height())
        for sc in screens:
            av = sc.availableGeometry()
            # Consideramos visible si al menos 80x30 px intersectan con el monitor
            if (
                pos.x() + w > av.left() + 80
                and pos.x() < av.right() - 80
                and pos.y() + h > av.top() + 30
                and pos.y() < av.bottom() - 30
            ):
                return
        prim = QGuiApplication.primaryScreen() or screens[0]
        av = prim.availableGeometry()
        self.move(av.left() + 30, av.top() + 80)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if getattr(self, "_overlay_body_dirty", False) and getattr(self, "_pending_overlay_args", None):
            p_args = self._pending_overlay_args
            self._overlay_body_dirty = False
            self.update_overlay(*p_args)
        self.clamp_to_visible_screens()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None:
            self._drag_offset = None
            pos = self.pos()
            self.on_position_changed(pos.x(), pos.y())
            event.accept()
