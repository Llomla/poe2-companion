"""
Pestaña '👤 Personaje & Sesión' que reúne:
1. 🛡️ Mi Equipo (Paperdoll visual de las 10 ranuras fijadas con F10 + resistencias + botones a Forja/Mercado).
2. 📊 Sesión & Mapas (Client.txt: mapas/h, tiempo promedio, muertes y ventas susurradas).
3. 🎯 Filtro de Loot (.filter oficial de PoE 2 generado para tu build).
"""
from __future__ import annotations

import os
from html import escape as _esc
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .gear_advisor import compute_priority_upgrades
from .icon_manager import IconManager
from .item_evaluator import EQUIPMENT_SLOT_LABELS, detect_free_gear_upgrades
from .progression_advisor import ATLAS_PROGRESSION_TRACKS, POE2_SPIRIT_BUFFS, compute_spirit_budget
from .ui_ingame_widgets import Poe2CheatsheetWidget, RegexBuilderWidget, TradeQueueWidget
from .loot_filter_gen import (
    DEFENSE_FOCUS_OPTIONS,
    FILTER_BEAM_COLORS,
    FILTER_CATEGORY_LABELS,
    FILTER_ICON_COLORS,
    FILTER_ICON_SHAPES,
    FILTER_ITEM_CLASSES,
    FILTER_QUICK_BASE_PACKS,
    FILTER_SECTION_LABELS,
    FILTER_SECTION_ORDER_DEFAULT,
    FILTER_THEMES,
    WEAPON_FOCUS_OPTIONS,
    WEAPON_SELECTABLE_BASES,
    WEAPON_TOP_CRAFT_BASES,
    CustomFilterRule,
    FilterConfig,
    _normalize_section_order,
    _rgba_to_hex,
    detect_poe2_filter_dir,
    generate_poe2_loot_filter,
    get_filter_preview_samples,
    infer_build_focus_summary,
    sanitize_legacy_poe2_filter_text,
    simulate_drop_in_filter,
    validate_poe2_filter_text,
)
from .models import BuildGuide, CharacterState
from .phase_progress import PhaseProgressReport
from .session_tracker import SessionTracker
from .sound_fx import play_sample_sound
from .storage import load_filter_config, save_filter_config
from .ui_common_widgets import make_metric_card
from .ui_text_utils import _clear_layout


def _fmt_duration(sec: float) -> str:
    s = int(max(0, round(sec)))
    if s >= 3600:
        return f"{s // 3600}h {(s % 3600) // 60:02d}m"
    if s >= 60:
        return f"{s // 60}m {s % 60:02d}s"
    return f"{s}s"


class CharacterHubWidget(QWidget):
    def __init__(
        self,
        session_tracker: SessionTracker,
        icon_mgr: Optional[IconManager] = None,
        on_send_slot_to_forge: Optional[Callable[[str, Optional[dict]], None]] = None,
        on_search_slot_upgrade: Optional[Callable[[str, Optional[dict]], None]] = None,
        on_toggle_equip_scan: Optional[Callable[[bool], None]] = None,
        on_paste_equipped_item: Optional[Callable[[str], None]] = None,
        on_remove_equipped_slot: Optional[Callable[[str], None]] = None,
        on_clear_all_equipped: Optional[Callable[[], None]] = None,
        on_reevaluate_equipped: Optional[Callable[[], None]] = None,
        on_search_priority_upgrade: Optional[Callable[[str, str, Optional[float], str], None]] = None,
        on_search_unique: Optional[Callable[[str], None]] = None,
        on_toggle_unique_owned: Optional[Callable[[str, bool], None]] = None,
        tree_graph: Optional[object] = None,
        on_focus_tree_node: Optional[Callable[[str], None]] = None,
        on_copy_feedback: Optional[Callable[[str], None]] = None,
        on_toggle_auto_f9_loot: Optional[Callable[[bool], None]] = None,
        on_character_state_changed: Optional[Callable[[], None]] = None,
        on_open_watchlist: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.session_tracker = session_tracker
        self.icon_mgr = icon_mgr
        self.on_send_slot_to_forge = on_send_slot_to_forge
        self.on_search_slot_upgrade = on_search_slot_upgrade
        self.on_toggle_equip_scan = on_toggle_equip_scan
        self.on_paste_equipped_item = on_paste_equipped_item
        self.on_remove_equipped_slot = on_remove_equipped_slot
        self.on_clear_all_equipped = on_clear_all_equipped
        self.on_reevaluate_equipped = on_reevaluate_equipped
        self.on_search_priority_upgrade = on_search_priority_upgrade
        self.on_search_unique = on_search_unique
        self.on_toggle_unique_owned = on_toggle_unique_owned
        self.tree_graph = tree_graph
        self.on_focus_tree_node = on_focus_tree_node
        self.on_copy_feedback = on_copy_feedback
        self.on_toggle_auto_f9_loot = on_toggle_auto_f9_loot
        self.on_character_state_changed = on_character_state_changed
        self.on_open_watchlist = on_open_watchlist

        self._equip_scan_active: bool = False
        self._spirit_checks: dict[str, QCheckBox] = {}
        self._atlas_spinboxes: dict[str, QSpinBox] = {}
        self._atlas_bars: dict[str, QProgressBar] = {}
        self._loading_spirit_atlas_ui: bool = False
        self._last_char: Optional[CharacterState] = None
        self._last_build: Optional[BuildGuide] = None
        self._last_progress: Optional[PhaseProgressReport] = None
        self._filter_cfg: FilterConfig = FilterConfig.from_dict(load_filter_config())
        self._loading_filter_ui: bool = False
        self._filter_checks: dict[str, QCheckBox] = {}
        self._wep_base_checks: dict[str, QCheckBox] = {}
        self._wep_bases_rendered_key: str = ""
        self._selected_custom_rule_idx: int = -1
        self._pending_filter_sound_id: int = 1
        self._filter_sound_preview_timer = QTimer(self)
        self._filter_sound_preview_timer.setSingleShot(True)
        self._filter_sound_preview_timer.setInterval(140)
        self._filter_sound_preview_timer.timeout.connect(self._play_pending_filter_sound)
        self._active_filter_char: str = ""
        self._filter_save_timer = QTimer(self)
        self._filter_save_timer.setSingleShot(True)
        self._filter_save_timer.setInterval(200)
        self._filter_save_timer.timeout.connect(self._flush_filter_preview_and_save)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        self.sub_tabs = QTabWidget()
        self.sub_tabs.setObjectName("GuideTabs")
        self.sub_tabs.addTab(self._build_paperdoll_tab(), "🛡️ Mi Equipo")
        self.sub_tabs.addTab(self._build_session_tab(), "📊 Sesión")
        self.sub_tabs.addTab(self._build_filter_tab(), "🎯 Filtro")
        self.trade_queue_widget = TradeQueueWidget(
            on_copy_feedback=self.on_copy_feedback,
            on_count_changed=self._on_trade_queue_count_changed,
        )
        self.sub_tabs.addTab(self.trade_queue_widget, "💬 Trade (0)")
        self.regex_builder = RegexBuilderWidget(on_copy_feedback=self.on_copy_feedback)
        self.sub_tabs.addTab(self.regex_builder, "🔎 Regex")
        self.cheatsheet = Poe2CheatsheetWidget(
            tree_graph=self.tree_graph,
            on_focus_tree_node=self.on_focus_tree_node,
            on_search_unique=self.on_search_unique,
        )
        self.sub_tabs.addTab(self.cheatsheet, "📖 Chuleta")
        self.sub_tabs.addTab(self._build_spirit_atlas_tab(), "✨ Spirit && Atlas")
        root.addWidget(self.sub_tabs, 1)

    def _on_trade_queue_count_changed(self, count: int) -> None:
        if hasattr(self, "sub_tabs") and self.sub_tabs.count() >= 4:
            self.sub_tabs.setTabText(3, f"💬 Trade ({int(count)})")

    def add_trade_whisper(self, data: dict, timestamp: str = "", equiv_exalted: float = 0.0) -> None:
        if hasattr(self, "trade_queue_widget"):
            self.trade_queue_widget.add_whisper(data, timestamp=timestamp, equiv_exalted=equiv_exalted)

    def pending_trades_count(self) -> int:
        return self.trade_queue_widget.pending_count() if hasattr(self, "trade_queue_widget") else 0

    def open_sub_tab(self, index: int) -> None:
        if hasattr(self, "sub_tabs") and 0 <= index < self.sub_tabs.count():
            self.sub_tabs.setCurrentIndex(index)

    # ------------------------------------------------------------------
    # SUB-PESTAÑA 1: PAPERDOLL (10 RANURAS EQUIPADAS CON F10)
    # ------------------------------------------------------------------
    def _build_paperdoll_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(10)

        # Resumen de resistencias y pieza más débil
        summary_card = QFrame()
        summary_card.setObjectName("MarketHeroCard")
        sc_lay = QVBoxLayout(summary_card)
        sc_lay.setContentsMargins(14, 10, 14, 10)
        sc_lay.setSpacing(6)

        self.lbl_gear_headline = QLabel(
            "🛡️ <b>Resumen del equipo fijado:</b> activa <b>Escaneo Ctrl+C</b> o pega tus piezas copiadas."
        )
        self.lbl_gear_headline.setWordWrap(True)
        self.lbl_gear_headline.setTextFormat(Qt.TextFormat.RichText)
        sc_lay.addWidget(self.lbl_gear_headline)

        actions_row = QHBoxLayout()
        actions_row.setSpacing(8)
        self.btn_equip_scan = QPushButton("🎯 Escanear Mi Equipo (Ctrl+C)")
        self.btn_equip_scan.setObjectName("PrimaryBtn")
        self.btn_equip_scan.setCheckable(True)
        self.btn_equip_scan.setToolTip(
            "Modo sin conflictos: en PoE 2 abre tu inventario (I), pon el ratón sobre cada pieza equipada "
            "y pulsa Ctrl+C. Se fijará automáticamente en su ranura sin abrir el Mercado."
        )
        self.btn_equip_scan.clicked.connect(self._on_equip_scan_clicked)
        actions_row.addWidget(self.btn_equip_scan)

        btn_paste_any = QPushButton("📋 Pegar pieza copiada")
        btn_paste_any.setToolTip("Fija al instante el objeto de PoE 2 que tengas copiado en el portapapeles (detecta la ranura).")
        btn_paste_any.clicked.connect(
            lambda: self.on_paste_equipped_item("") if self.on_paste_equipped_item else None
        )
        actions_row.addWidget(btn_paste_any)

        self.btn_reevaluate_gear = QPushButton("🔄 Re-evaluar")
        self.btn_reevaluate_gear.setToolTip(
            "Recalcula los puntajes de tu equipo con la build activa y limpia copias duplicadas "
            "(ej. la misma daga en ambas manos)."
        )
        self.btn_reevaluate_gear.clicked.connect(
            lambda: self.on_reevaluate_equipped() if self.on_reevaluate_equipped else None
        )
        actions_row.addWidget(self.btn_reevaluate_gear)

        self.btn_calibrate_res = QPushButton("⚙️ Calibrar Res.")
        self.btn_calibrate_res.setToolTip(
            "Ingresa tus 4 resistencias reales de PoE 2 (tecla C) para sumar automáticamente "
            "bonos de campaña, árbol de pasivas y joyas."
        )
        self.btn_calibrate_res.clicked.connect(self._calibrate_resistances_dialog)
        actions_row.addWidget(self.btn_calibrate_res)

        actions_row.addStretch(1)
        btn_clear_all = QPushButton("🗑️ Limpiar todo")
        btn_clear_all.setToolTip("Quita todas las piezas fijadas de este personaje.")
        btn_clear_all.clicked.connect(
            lambda: self.on_clear_all_equipped() if self.on_clear_all_equipped else None
        )
        actions_row.addWidget(btn_clear_all)
        sc_lay.addLayout(actions_row)

        self.lbl_equip_scan_banner = QLabel(
            "🟢 <b>ESCANEO ACTIVO</b> — En PoE 2 abre tu inventario (I), pon el cursor sobre cada pieza equipada "
            "y pulsa <b>Ctrl+C</b>. Se fija sola aquí sin tocar el Mercado."
        )
        self.lbl_equip_scan_banner.setWordWrap(True)
        self.lbl_equip_scan_banner.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_equip_scan_banner.setStyleSheet(
            "color:#a7f3d0; background:#0f261b; border:1px solid #34d399; "
            "border-radius:6px; padding:6px 10px; font-size:11.5px;"
        )
        self.lbl_equip_scan_banner.hide()
        sc_lay.addWidget(self.lbl_equip_scan_banner)

        bars_row = QHBoxLayout()
        bars_row.setSpacing(10)
        self._res_bars: dict[str, QProgressBar] = {}
        self._res_bar_labels: dict[str, QLabel] = {}
        for key, label, chunk_col in (
            ("fire_res", "Fuego", "#ef4444"),
            ("cold_res", "Frío", "#38bdf8"),
            ("lightning_res", "Rayo", "#facc15"),
            ("chaos_res", "Caos", "#a855f7"),
        ):
            col_w = QWidget()
            cl = QVBoxLayout(col_w)
            cl.setContentsMargins(0, 0, 0, 0)
            cl.setSpacing(2)
            lbl = QLabel(f"<span style='color:#cfc6b6;font-size:10.5px;font-weight:700;'>{label} (real est.)</span>")
            cl.addWidget(lbl)
            self._res_bar_labels[key] = lbl
            bar = QProgressBar()
            bar.setRange(0, 75)
            bar.setValue(0)
            bar.setFormat("%v% / 75%")
            bar.setFixedHeight(16)
            bar.setStyleSheet(
                f"QProgressBar {{ font-size:10px; }} QProgressBar::chunk {{ background: {chunk_col}; border-radius:4px; }}"
            )
            cl.addWidget(bar)
            self._res_bars[key] = bar
            bars_row.addWidget(col_w, 1)
        sc_lay.addLayout(bars_row)

        self.lbl_global_caps_bar = QLabel(
            "<span style='color:#a9a192;font-size:11px;'>🌐 Totales estimados con penalización de campaña: fija tus piezas para ver tus caps reales.</span>"
        )
        self.lbl_global_caps_bar.setWordWrap(True)
        self.lbl_global_caps_bar.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_global_caps_bar.setStyleSheet(
            "background:#141724; border:1px solid #2e354a; border-radius:6px; padding:5px 9px; font-size:11px;"
        )
        sc_lay.addWidget(self.lbl_global_caps_bar)

        self.lbl_free_upgrades_strip = QLabel("")
        self.lbl_free_upgrades_strip.setWordWrap(True)
        self.lbl_free_upgrades_strip.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_free_upgrades_strip.setStyleSheet(
            "color:#fde68a; background:#2b2110; border:1px solid #d97706; border-radius:6px; padding:5px 9px; font-size:10.5px;"
        )
        self.lbl_free_upgrades_strip.hide()
        sc_lay.addWidget(self.lbl_free_upgrades_strip)

        self.phase_uniques_row = QHBoxLayout()
        self.phase_uniques_row.setSpacing(6)
        sc_lay.addLayout(self.phase_uniques_row)

        # Franja "Próxima Mejora Prioritaria" con presupuesto en 1 clic
        prio_hdr = QHBoxLayout()
        prio_hdr.setSpacing(6)
        prio_lbl = QLabel("<b style='color:#ffd98a;font-size:11px;'>🎯 Próxima Mejora Prioritaria:</b>")
        prio_lbl.setTextFormat(Qt.TextFormat.RichText)
        prio_hdr.addWidget(prio_lbl)
        prio_hdr.addStretch(1)
        prio_hdr.addWidget(QLabel("<span style='color:#a9a192;font-size:10.5px;'>Presupuesto:</span>"))
        self.cmb_prio_budget = QComboBox()
        self.cmb_prio_budget.addItem("≤ 10 Ex", (10.0, "exalted"))
        self.cmb_prio_budget.addItem("≤ 25 Ex", (25.0, "exalted"))
        self.cmb_prio_budget.addItem("≤ 1 Div", (1.0, "divine"))
        self.cmb_prio_budget.addItem("Sin límite", (None, "exalted"))
        self.cmb_prio_budget.setFixedWidth(100)
        self.cmb_prio_budget.currentIndexChanged.connect(
            lambda _=0: self._refresh_priority_upgrades(self._last_char, self._last_build)
        )
        prio_hdr.addWidget(self.cmb_prio_budget)
        sc_lay.addLayout(prio_hdr)

        self.prio_upgrades_lay = QVBoxLayout()
        self.prio_upgrades_lay.setContentsMargins(0, 0, 0, 0)
        self.prio_upgrades_lay.setSpacing(4)
        sc_lay.addLayout(self.prio_upgrades_lay)

        lay.addWidget(summary_card)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background: transparent;")
        self.paperdoll_container = QWidget()
        self.paperdoll_grid = QGridLayout(self.paperdoll_container)
        self.paperdoll_grid.setContentsMargins(2, 2, 6, 2)
        self.paperdoll_grid.setSpacing(9)
        scroll.setWidget(self.paperdoll_container)
        lay.addWidget(scroll, 1)
        return page

    # ------------------------------------------------------------------
    # SUB-PESTAÑA 2: SESIÓN Y MAPAS (Client.txt)
    # ------------------------------------------------------------------
    def _build_session_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(10)

        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(8)
        self.lbl_sess_maps = make_metric_card(kpi_row, "Mapas / Zonas", "0", "MetricCard", "#ffd57a")
        self.lbl_sess_avg = make_metric_card(kpi_row, "Prom. / Mapa", "-", "MetricCardBlue", "#93c5fd")
        self.lbl_sess_rate = make_metric_card(kpi_row, "Mapas / h", "0.0", "MetricCardGreen", "#6ee7b7")
        self.lbl_sess_ex_hr = make_metric_card(kpi_row, "💰 Ex / hora", "0.0", "MetricCardGreen", "#4ade80")
        self.lbl_sess_div_hr = make_metric_card(kpi_row, "✨ Div / hora", "0.00", "MetricCardBlue", "#60a5fa")
        self.lbl_sess_deaths = make_metric_card(kpi_row, "Muertes", "0", "MetricCard", "#fca5a5")
        self.lbl_sess_sales = make_metric_card(kpi_row, "Ventas / Drops", "0 (~0 Ex)", "MetricCardGreen", "#86efac")
        lay.addLayout(kpi_row)

        ctl_row = QHBoxLayout()
        self.lbl_sess_zone = QLabel("📍 Zona actual: —")
        self.lbl_sess_zone.setStyleSheet("color:#d6cfc2; font-size:12px;")
        ctl_row.addWidget(self.lbl_sess_zone, 1)
        for lbl_d, ex_v, drop_nm in (
            ("+1 Divine", 100.0, "Drop: 1 Divine Orb"),
            ("+10 Ex", 10.0, "Drop: 10 Exalted"),
            ("+1 Ex", 1.0, "Drop: 1 Exalted"),
        ):
            bd = QPushButton(lbl_d)
            bd.setToolTip(f"Registra un drop rápido ({lbl_d}) en la ganancia por hora de esta sesión.")
            bd.clicked.connect(lambda _=False, nm=drop_nm, val=ex_v: self._record_quick_drop(nm, val))
            ctl_row.addWidget(bd)
        btn_undo_drop = QPushButton("↩️ Deshacer")
        btn_undo_drop.setToolTip("Elimina el último drop o venta registrada en esta sesión.")
        btn_undo_drop.clicked.connect(self._undo_last_session_sale)
        ctl_row.addWidget(btn_undo_drop)
        btn_reset = QPushButton("🔄 Reiniciar Sesión")
        btn_reset.clicked.connect(self._reset_session)
        ctl_row.addWidget(btn_reset)
        lay.addLayout(ctl_row)

        goal_row = QHBoxLayout()
        goal_row.setSpacing(8)
        goal_row.addWidget(QLabel("<span style='color:#d6cfc2;font-size:11px;'>🎯 Meta horaria:</span>"))
        self.spn_sess_goal_ex = QSpinBox()
        self.spn_sess_goal_ex.setRange(10, 5000)
        self.spn_sess_goal_ex.setSingleStep(10)
        self.spn_sess_goal_ex.setValue(100)
        self.spn_sess_goal_ex.setSuffix(" Ex/h")
        self.spn_sess_goal_ex.setFixedWidth(92)
        self.spn_sess_goal_ex.valueChanged.connect(lambda _=0: self._refresh_session())
        goal_row.addWidget(self.spn_sess_goal_ex)
        self.prg_sess_hourly = QProgressBar()
        self.prg_sess_hourly.setRange(0, 100)
        self.prg_sess_hourly.setValue(0)
        self.prg_sess_hourly.setFormat("0 / 100 Ex/h (0%)")
        self.prg_sess_hourly.setFixedHeight(18)
        self.prg_sess_hourly.setStyleSheet(
            "QProgressBar { font-size:10.5px; } QProgressBar::chunk { background: #34d399; border-radius:4px; }"
        )
        goal_row.addWidget(self.prg_sess_hourly, 1)
        lay.addLayout(goal_row)

        self.chk_auto_log_f9_loot = QCheckBox(
            "💰 Auto-sumar drops a Sesión al tasar con F9 (modo WealthyExile — dedupe 5s)"
        )
        self.chk_auto_log_f9_loot.toggled.connect(
            lambda chk: self.on_toggle_auto_f9_loot(bool(chk)) if self.on_toggle_auto_f9_loot else None
        )
        lay.addWidget(self.chk_auto_log_f9_loot)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)

        left_grp = QGroupBox("🗺️ Zonas / Mapas recientes")
        lg_lay = QVBoxLayout(left_grp)
        self.tbl_runs = QTableWidget(0, 4)
        self.tbl_runs.setObjectName("MarketTable")
        self.tbl_runs.verticalHeader().setVisible(False)
        self.tbl_runs.setAlternatingRowColors(True)
        self.tbl_runs.setShowGrid(False)
        self.tbl_runs.setHorizontalHeaderLabels(["Hora", "Zona / Mapa", "Nv.Área", "Duración"])
        self.tbl_runs.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tbl_runs.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        lg_lay.addWidget(self.tbl_runs)
        split.addWidget(left_grp)

        right_grp = QGroupBox("💰 Ventas y Drops de la sesión")
        rg_lay = QVBoxLayout(right_grp)
        self.tbl_sales = QTableWidget(0, 5)
        self.tbl_sales.setObjectName("MarketTable")
        self.tbl_sales.verticalHeader().setVisible(False)
        self.tbl_sales.setAlternatingRowColors(True)
        self.tbl_sales.setShowGrid(False)
        self.tbl_sales.setHorizontalHeaderLabels(["Hora", "Tipo / Comprador", "Objeto / Drop", "Precio", ""])
        self.tbl_sales.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.tbl_sales.setColumnWidth(4, 34)
        self.tbl_sales.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        rg_lay.addWidget(self.tbl_sales)
        split.addWidget(right_grp)

        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 1)
        lay.addWidget(split, 1)
        return page

    # ------------------------------------------------------------------
    # SUB-PESTAÑA 3: CREADOR INTERACTIVO DE FILTROS DE LOOT (.filter)
    # ------------------------------------------------------------------
    def _build_filter_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(8)

        # Barra superior: perfil, tema y acciones en 1 clic
        bar = QFrame()
        bar.setObjectName("Card")
        bl = QVBoxLayout(bar)
        bl.setContentsMargins(10, 6, 10, 6)
        bl.setSpacing(5)

        bar_r1 = QHBoxLayout()
        bar_r1.setSpacing(7)
        bar_r1.addWidget(QLabel("<b>Perfil:</b>"))
        self.cmb_filter_strict = QComboBox()
        self.cmb_filter_strict.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_filter_strict.setMinimumContentsLength(10)
        self.cmb_filter_strict.addItem("🌟 Progresivo 1→T15+ (Auto)", "dynamic")
        self.cmb_filter_strict.addItem("Campaña (Nv.1-45)", "campaign")
        self.cmb_filter_strict.addItem("Mapas (T1-T10)", "balanced")
        self.cmb_filter_strict.addItem("Endgame (T11-T15)", "endgame")
        self.cmb_filter_strict.addItem("Uber Estricto", "uber")
        self.cmb_filter_strict.currentIndexChanged.connect(self._on_filter_preset_changed)
        bar_r1.addWidget(self.cmb_filter_strict, 1)

        bar_r1.addWidget(QLabel("<b>Tema:</b>"))
        self.cmb_filter_theme = QComboBox()
        self.cmb_filter_theme.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_filter_theme.setMinimumContentsLength(10)
        for tid, tdata in FILTER_THEMES.items():
            self.cmb_filter_theme.addItem(tdata["label"], tid)
        self.cmb_filter_theme.currentIndexChanged.connect(self._on_filter_control_changed)
        bar_r1.addWidget(self.cmb_filter_theme, 1)
        bl.addLayout(bar_r1)

        bar_r2 = QHBoxLayout()
        bar_r2.setSpacing(6)
        btn_install = QPushButton("⚡ Instalar en PoE 2")
        btn_install.setObjectName("PrimaryBtn")
        btn_install.setToolTip("Guarda en 1 clic en Documents\\My Games\\Path of Exile 2\\ sin diálogo.")
        btn_install.clicked.connect(self._install_filter_one_click)
        bar_r2.addWidget(btn_install)

        btn_save = QPushButton("💾 Guardar…")
        btn_save.setToolTip("Guardar el archivo .filter en la carpeta que elijas")
        btn_save.clicked.connect(self._save_filter_file)
        bar_r2.addWidget(btn_save)

        btn_copy = QPushButton("📋 Copiar")
        btn_copy.clicked.connect(self._copy_filter_text)
        bar_r2.addWidget(btn_copy)

        btn_open_dir = QPushButton("📂 Carpeta")
        btn_open_dir.setToolTip("Abre la carpeta de filtros de Path of Exile 2")
        btn_open_dir.clicked.connect(self._open_poe2_filter_dir)
        bar_r2.addWidget(btn_open_dir)
        bar_r2.addStretch(1)
        bl.addLayout(bar_r2)
        lay.addWidget(bar)

        # Cuerpo principal: izquierda = Checklist y ajustes | derecha = Vista previa visual / código
        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)

        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setFrameShape(QFrame.Shape.NoFrame)
        left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        left_scroll.setStyleSheet("background: transparent;")
        left_inner = QWidget()
        ll = QVBoxLayout(left_inner)
        ll.setContentsMargins(2, 2, 6, 2)
        ll.setSpacing(8)

        # Enfoque de Build (Auto o manual)
        grp_focus = QGroupBox("🎯 Enfoque de Build (Auto / Manual)")
        fg = QGridLayout(grp_focus)
        fg.setHorizontalSpacing(8)
        fg.setVerticalSpacing(4)
        fg.addWidget(QLabel("Arma:"), 0, 0)
        self.cmb_filter_weapon = QComboBox()
        self.cmb_filter_weapon.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_filter_weapon.setMinimumContentsLength(10)
        for wk, wl in WEAPON_FOCUS_OPTIONS:
            self.cmb_filter_weapon.addItem(wl, wk)
        self.cmb_filter_weapon.currentIndexChanged.connect(self._on_filter_control_changed)
        fg.addWidget(self.cmb_filter_weapon, 0, 1)

        fg.addWidget(QLabel("Defensa:"), 1, 0)
        self.cmb_filter_defense = QComboBox()
        self.cmb_filter_defense.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_filter_defense.setMinimumContentsLength(10)
        for dk, dl in DEFENSE_FOCUS_OPTIONS:
            self.cmb_filter_defense.addItem(dl, dk)
        self.cmb_filter_defense.currentIndexChanged.connect(self._on_filter_control_changed)
        fg.addWidget(self.cmb_filter_defense, 1, 1)

        self.lbl_filter_auto_focus = QLabel("Auto detectó: Todas las armas · Todas las defensas")
        self.lbl_filter_auto_focus.setWordWrap(True)
        self.lbl_filter_auto_focus.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_filter_auto_focus.setStyleSheet("color:#93c5fd; font-size:10.5px;")
        fg.addWidget(self.lbl_filter_auto_focus, 2, 0, 1, 2)

        self._wep_bases_wrap = QWidget()
        wb_v = QVBoxLayout(self._wep_bases_wrap)
        wb_v.setContentsMargins(0, 4, 0, 0)
        wb_v.setSpacing(3)
        wb_hdr = QHBoxLayout()
        wb_hdr.setSpacing(6)
        lbl_wb = QLabel("<span style='color:#d4c9b4;font-size:10.5px;'><b>Bases blancas/azules de arma:</b></span>")
        lbl_wb.setTextFormat(Qt.TextFormat.RichText)
        wb_hdr.addWidget(lbl_wb, 1)
        self.btn_wep_bases_reset = QPushButton("↩️ Auto")
        self.btn_wep_bases_reset.setStyleSheet("font-size:10px; padding:1px 6px;")
        self.btn_wep_bases_reset.setToolTip("Restaurar las bases recomendadas por defecto")
        self.btn_wep_bases_reset.clicked.connect(self._reset_weapon_base_selection)
        wb_hdr.addWidget(self.btn_wep_bases_reset)
        wb_v.addLayout(wb_hdr)
        self._wep_bases_grid = QGridLayout()
        self._wep_bases_grid.setContentsMargins(0, 0, 0, 0)
        self._wep_bases_grid.setHorizontalSpacing(8)
        self._wep_bases_grid.setVerticalSpacing(2)
        wb_v.addLayout(self._wep_bases_grid)
        fg.addWidget(self._wep_bases_wrap, 3, 0, 1, 2)
        ll.addWidget(grp_focus)

        # Umbrales y sonido
        grp_thr = QGroupBox("⚙️ Umbrales y Sonido")
        tg = QGridLayout(grp_thr)
        tg.setHorizontalSpacing(8)
        tg.setVerticalSpacing(4)
        tg.addWidget(QLabel("iLvl crafteo ≥"), 0, 0)
        self.spn_filter_ilvl = QSpinBox()
        self.spn_filter_ilvl.setRange(1, 84)
        self.spn_filter_ilvl.valueChanged.connect(self._on_filter_control_changed)
        tg.addWidget(self.spn_filter_ilvl, 0, 1)

        tg.addWidget(QLabel("Waystone T ≥"), 1, 0)
        self.spn_filter_ws = QSpinBox()
        self.spn_filter_ws.setRange(1, 16)
        self.spn_filter_ws.valueChanged.connect(self._on_filter_control_changed)
        tg.addWidget(self.spn_filter_ws, 1, 1)

        tg.addWidget(QLabel("Oro mín."), 2, 0)
        self.spn_filter_gold = QSpinBox()
        self.spn_filter_gold.setRange(0, 5000)
        self.spn_filter_gold.setSingleStep(50)
        self.spn_filter_gold.valueChanged.connect(self._on_filter_control_changed)
        tg.addWidget(self.spn_filter_gold, 2, 1)

        tg.addWidget(QLabel("Tier Unid ≥"), 3, 0)
        self.spn_filter_unid = QSpinBox()
        self.spn_filter_unid.setRange(1, 5)
        self.spn_filter_unid.valueChanged.connect(self._on_filter_control_changed)
        tg.addWidget(self.spn_filter_unid, 3, 1)

        tg.addWidget(QLabel("Calidad Excep. ≥"), 4, 0)
        self.spn_filter_exc_qual = QSpinBox()
        self.spn_filter_exc_qual.setRange(15, 30)
        self.spn_filter_exc_qual.setSuffix("%")
        self.spn_filter_exc_qual.valueChanged.connect(self._on_filter_control_changed)
        tg.addWidget(self.spn_filter_exc_qual, 4, 1)

        tg.addWidget(QLabel("Cambio defensa Nv."), 5, 0)
        self.spn_filter_trans_area = QSpinBox()
        self.spn_filter_trans_area.setRange(1, 80)
        self.spn_filter_trans_area.valueChanged.connect(self._on_filter_control_changed)
        tg.addWidget(self.spn_filter_trans_area, 5, 1)

        self.chk_filter_sounds = QCheckBox("🔊 Sonidos")
        self.chk_filter_sounds.toggled.connect(self._on_filter_sounds_toggled)
        tg.addWidget(self.chk_filter_sounds, 6, 0, 1, 2)

        vol_row = QHBoxLayout()
        vol_row.setSpacing(6)
        self.sld_filter_vol = QSlider(Qt.Orientation.Horizontal)
        self.sld_filter_vol.setRange(0, 300)
        self.sld_filter_vol.valueChanged.connect(self._on_filter_vol_changed)
        vol_row.addWidget(self.sld_filter_vol, 1)
        self.lbl_filter_vol = QLabel("250/300")
        self.lbl_filter_vol.setMinimumWidth(52)
        self.lbl_filter_vol.setStyleSheet("color:#d4c9b4; font-size:10.5px; font-weight:700;")
        vol_row.addWidget(self.lbl_filter_vol)
        self.btn_test_filter_sound = QPushButton("▶")
        self.btn_test_filter_sound.setFixedWidth(28)
        self.btn_test_filter_sound.setToolTip("Reproducir sonido de ejemplo al volumen actual")
        self.btn_test_filter_sound.clicked.connect(self._play_test_filter_sound)
        vol_row.addWidget(self.btn_test_filter_sound)
        tg.addLayout(vol_row, 7, 0, 1, 2)
        ll.addWidget(grp_thr)

        # Checklist de categorías (1 columna limpia para evitar recorte horizontal)
        def _add_checklist_group(title: str, items: list[tuple[str, str]]) -> None:
            grp = QGroupBox(title)
            gl = QVBoxLayout(grp)
            gl.setContentsMargins(8, 6, 8, 6)
            gl.setSpacing(3)
            for field_name, label in items:
                cb = QCheckBox(label)
                cb.toggled.connect(self._on_filter_control_changed)
                self._filter_checks[field_name] = cb
                gl.addWidget(cb)
            ll.addWidget(grp)

        _add_checklist_group(
            "⚡ Motor Pro PoE 2 (1.0.1)",
            [
                ("dynamic_leveling_rules", "Progresión por AreaLevel / DropLevel"),
                ("show_exceptional_bases", "Excepcionales (Qual ≥21% / Sockets)"),
                ("compact_salvage_only", "Desguace compacto (≤2x2 / 1x4)"),
                ("fade_offbuild_rares", "Atenuar raros fuera de build"),
                ("fade_low_value_uniques", "Atenuar únicos comunes (salva Vaal/T0)"),
                ("show_1_0_1_content", "Contenido 1.0.1 (Bloodvials, Alloys)"),
                ("scale_by_stack_size", "Escalar alertas por StackSize"),
                ("progressive_uncut_gems", "Uncut Gems progresivas (bajas discretas)"),
                ("hide_low_runes_endgame", "Ocultar runas básicas en T15+ (sino discretas)"),
            ],
        )
        _add_checklist_group(
            "🪙 Currency && Crafteo",
            [
                ("show_tier_s_currency", "Tier S (Divine, Mirror, Perfect)"),
                ("show_tier_a_currency", "Tier A (Exalted, Chaos, Baubles, Prism)"),
                ("show_low_currency", "Currency básica (Transm., Aug.)"),
                ("show_omens", "Presagios (Omens)"),
                ("show_augments", "Runas && Soul Cores (Augment)"),
                ("show_gold", "Oro (por pila mínima)"),
            ],
        )
        _add_checklist_group(
            "🗺️ Endgame, Mapas && Gemas",
            [
                ("show_waystones", "Waystones (por Tier)"),
                ("show_endgame_keys", "Pinnacle Keys, Breach, Logbooks"),
                ("show_tablets_trials", "Tablets, Trial Coins, Relics"),
                ("show_uncut_gems", "Gemas Uncut (19–20 en Tier S)"),
            ],
        )
        _add_checklist_group(
            "🛡️ Equipo, Únicos && Mi Build",
            [
                ("show_uniques", "Mostrar Únicos (Naranjas)"),
                ("highlight_build_uniques", "Destacar Únicos de mi Build"),
                ("show_chance_bases", "Bases blancas Chance Orb"),
                ("show_build_craft_bases", "Bases de crafteo de mi Build"),
                ("show_tiered_rares", "Raros Tier alto (Unid Tier)"),
                ("show_jewelry_jewels", "Joyería rara, Jewels (todas) && Charms"),
                ("show_endgame_flasks", "Frascos Ultimate && con Calidad"),
                ("show_salvage_items", "Desguace (Sockets / Calidad)"),
                ("hide_normal_magic_junk", "Ocultar basura blanca/azul"),
            ],
        )

        # Bases personalizadas
        grp_custom = QGroupBox("⭐ Bases personalizadas (por coma)")
        cg = QVBoxLayout(grp_custom)
        cg.setSpacing(4)
        self.txt_filter_custom_show = QLineEdit()
        self.txt_filter_custom_show.setPlaceholderText("Destacar siempre: Stellar Amulet, Crescent Dagger...")
        self.txt_filter_custom_show.editingFinished.connect(self._on_filter_control_changed)
        cg.addWidget(QLabel("<span style='color:#6ee7b7;font-size:10.5px;'>Destacar siempre:</span>"))
        cg.addWidget(self.txt_filter_custom_show)

        self.txt_filter_custom_hide = QLineEdit()
        self.txt_filter_custom_hide.setPlaceholderText("Ocultar siempre: Crude Bow, Driftwood Club...")
        self.txt_filter_custom_hide.editingFinished.connect(self._on_filter_control_changed)
        cg.addWidget(QLabel("<span style='color:#fca5a5;font-size:10.5px;'>Ocultar siempre:</span>"))
        cg.addWidget(self.txt_filter_custom_hide)

        qrow = QGridLayout()
        qrow.setHorizontalSpacing(5)
        qrow.setVerticalSpacing(4)
        b_all = QPushButton("✅ Todo")
        b_all.setStyleSheet("font-size:10.5px; padding:3px 7px;")
        b_all.clicked.connect(self._filter_check_all)
        qrow.addWidget(b_all, 0, 0)
        b_rec = QPushButton("🎯 Recomendado")
        b_rec.setStyleSheet("font-size:10.5px; padding:3px 7px;")
        b_rec.clicked.connect(self._on_filter_preset_changed)
        qrow.addWidget(b_rec, 0, 1)
        b_imp = QPushButton("📥 Importar reglas…")
        b_imp.setStyleSheet("font-size:10.5px; padding:3px 7px;")
        b_imp.clicked.connect(self._import_extra_filter_rules)
        qrow.addWidget(b_imp, 1, 0)
        b_clr = QPushButton("🗑️ Extras")
        b_clr.setStyleSheet("font-size:10.5px; padding:3px 7px;")
        b_clr.setToolTip("Limpia reglas extra importadas")
        b_clr.clicked.connect(self._clear_extra_filter_rules)
        qrow.addWidget(b_clr, 1, 1)
        cg.addLayout(qrow)

        pack_row = QVBoxLayout()
        pack_row.setSpacing(3)
        for pk_id, (pk_lbl, pk_bases) in FILTER_QUICK_BASE_PACKS.items():
            bp = QPushButton(f"+ {pk_lbl}")
            bp.setStyleSheet("font-size:10px; padding:3px 6px; text-align:left;")
            bp.setToolTip(f"Añade: {', '.join(pk_bases[:6])}")
            bp.clicked.connect(lambda _=False, bs=pk_bases, lbl=pk_lbl: self._append_base_pack(bs, lbl))
            pack_row.addWidget(bp)
        cg.addLayout(pack_row)
        ll.addWidget(grp_custom)
        ll.addStretch(1)

        left_scroll.setWidget(left_inner)

        self.filter_left_tabs = QTabWidget()
        self.filter_left_tabs.setMinimumWidth(280)
        self.filter_left_tabs.addTab(left_scroll, "☑️ Checklist")
        self.filter_left_tabs.addTab(self._build_custom_rules_subtab(), "🧩 Reglas Propias")
        self.filter_left_tabs.addTab(self._build_category_styles_subtab(), "🎨 Colores y Prioridad")
        split.addWidget(self.filter_left_tabs)

        # Panel derecho: Vista previa visual (tipo suelo PoE 2) + Código .filter + Probar Drop
        right_tabs = QTabWidget()
        right_tabs.setMinimumWidth(280)

        vis_wrap = QWidget()
        vw_lay = QVBoxLayout(vis_wrap)
        vw_lay.setContentsMargins(6, 6, 6, 6)
        vw_lay.setSpacing(6)
        self.lbl_filter_validation = QLabel("✅ Sintaxis PoE 2 válida")
        self.lbl_filter_validation.setWordWrap(True)
        self.lbl_filter_validation.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_filter_validation.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_filter_validation.setStyleSheet("color:#6ee7b7; font-size:11px; font-weight:700;")
        vw_lay.addWidget(self.lbl_filter_validation)

        vis_scroll = QScrollArea()
        vis_scroll.setObjectName("FilterFloorScroll")
        vis_scroll.setWidgetResizable(True)
        vis_scroll.setFrameShape(QFrame.Shape.NoFrame)
        vis_scroll.setStyleSheet("QScrollArea#FilterFloorScroll { background: #0c0d12; border: 1px solid #352f24; border-radius: 8px; }")
        vis_inner = QWidget()
        vis_inner.setStyleSheet("background: #0c0d12;")
        self.filter_vis_lay = QVBoxLayout(vis_inner)
        self.filter_vis_lay.setContentsMargins(14, 12, 14, 12)
        self.filter_vis_lay.setSpacing(7)
        vis_scroll.setWidget(vis_inner)
        vw_lay.addWidget(vis_scroll, 1)
        right_tabs.addTab(vis_wrap, "👁️ Vista Previa Visual")

        self.txt_filter_preview = QPlainTextEdit()
        self.txt_filter_preview.setReadOnly(True)
        self.txt_filter_preview.setFont(QFont("Consolas", 9.5))
        right_tabs.addTab(self.txt_filter_preview, "📄 Código .filter")

        right_tabs.addTab(self._build_drop_simulator_subtab(), "🧪 Probar Drop")

        split.addWidget(right_tabs)
        split.setStretchFactor(0, 5)
        split.setStretchFactor(1, 5)
        split.setSizes([500, 500])
        lay.addWidget(split, 1)

        self.lbl_filter_status = QLabel(
            f"Perfil: <b>Global</b> · Carpeta PoE 2: <code>{_esc(str(detect_poe2_filter_dir()))}</code>"
        )
        self.lbl_filter_status.setWordWrap(True)
        self.lbl_filter_status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_filter_status.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_filter_status.setStyleSheet("color:#a9a192; font-size:11px;")
        lay.addWidget(self.lbl_filter_status)

        self._apply_filter_config_to_ui()
        return page

    # ------------------------------------------------------------------
    # REFRESCO GENERAL
    # ------------------------------------------------------------------
    def _on_equip_scan_clicked(self, checked: bool) -> None:
        self.set_equip_scan_active(bool(checked))
        if self.on_toggle_equip_scan:
            self.on_toggle_equip_scan(bool(checked))

    def set_equip_scan_active(self, active: bool) -> None:
        self._equip_scan_active = bool(active)
        if hasattr(self, "btn_equip_scan"):
            self.btn_equip_scan.blockSignals(True)
            self.btn_equip_scan.setChecked(self._equip_scan_active)
            self.btn_equip_scan.setText(
                "⏹️ Terminar Escaneo (Ctrl+C)" if self._equip_scan_active else "🎯 Escanear Mi Equipo (Ctrl+C)"
            )
            self.btn_equip_scan.blockSignals(False)
        if hasattr(self, "lbl_equip_scan_banner"):
            self.lbl_equip_scan_banner.setVisible(self._equip_scan_active)

    def refresh_view(
        self,
        char: Optional[CharacterState],
        build: Optional[BuildGuide],
        phase_progress: Optional[PhaseProgressReport] = None,
    ) -> None:
        if (
            phase_progress is None
            and self._last_progress is not None
            and char is self._last_char
            and build is self._last_build
        ):
            phase_progress = self._last_progress
        build_changed = build is not self._last_build
        new_char_name = (char.name if char else "").strip()
        char_changed = bool(new_char_name and new_char_name.lower() != self._active_filter_char.lower())
        if char_changed:
            self.flush_pending_filter_save()
            self._active_filter_char = new_char_name
            self._filter_cfg = FilterConfig.from_dict(load_filter_config(new_char_name))
            self._apply_filter_config_to_ui()
            if hasattr(self, "lbl_filter_status"):
                self.lbl_filter_status.setText(
                    f"Perfil: <b>{_esc(new_char_name)}</b> · Carpeta PoE 2: <code>{_esc(str(detect_poe2_filter_dir()))}</code>"
                )
        self._last_char = char
        self._last_build = build
        self._last_progress = phase_progress
        self._refresh_paperdoll(char)
        self._refresh_spirit_atlas(char)
        self._refresh_phase_uniques_strip(phase_progress)
        self._refresh_priority_upgrades(char, build)
        self._refresh_session()
        if hasattr(self, "regex_builder"):
            stage = (
                build.get_recommended_stage(char.level, char.current_zone, char.current_act)
                if (build and char)
                else None
            )
            self.regex_builder.set_build_context(build, stage)
        if build_changed or char_changed or not self.txt_filter_preview.toPlainText().strip():
            self._regenerate_filter_preview()

    def _refresh_phase_uniques_strip(self, prog: Optional[PhaseProgressReport]) -> None:
        if not hasattr(self, "phase_uniques_row"):
            return
        _clear_layout(self.phase_uniques_row)
        if not prog:
            return
        p_lbl = QLabel(
            f"<b style='color:#6ee7b7;font-size:11px;'>📊 Avance de fase: {prog.overall_pct}%</b> "
            f"<span style='color:#a9a192;font-size:10.5px;'>(Gemas {prog.gems_done}/{prog.gems_total} · Únicos {prog.uniques_done}/{prog.uniques_total})</span>"
        )
        p_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.phase_uniques_row.addWidget(p_lbl)
        for u in prog.uniques[:4]:
            tag = "✅ " if u.owned else ("👑 " if u.boss_exclusive else "🧡 ")
            btn = QPushButton(f"{tag}{u.name}")
            btn.setStyleSheet(
                f"font-size:10.5px; padding:2px 8px; border-color:{'#34d399' if u.owned else ('#eab308' if u.boss_exclusive else '#c26d2a')}; color:{'#a7f3d0' if u.owned else ('#fde68a' if u.boss_exclusive else '#ffb06e')};"
            )
            btn.setToolTip(
                (u.drop_tooltip + "\n\n" if u.drop_tooltip else "")
                + f"Clic: abre '{u.name}' en Mercado (F9) listo para buscar o guardar en ⭐ Watchlist."
            )
            btn.clicked.connect(
                lambda _=False, un=u.name: self.on_search_unique(un) if self.on_search_unique else None
            )
            self.phase_uniques_row.addWidget(btn)
        if self.on_open_watchlist is not None:
            btn_wl = QPushButton("⭐ Watchlist (Mercado)")
            btn_wl.setStyleSheet(
                "font-size:10.5px; padding:2px 9px; border-color:#d97706; color:#fde68a; font-weight:700;"
            )
            btn_wl.setToolTip(
                "Ir al buscador de Objetos / Únicos y a la Watchlist automática en la pestaña Mercado (F9)."
            )
            btn_wl.clicked.connect(lambda: self.on_open_watchlist() if self.on_open_watchlist else None)
            self.phase_uniques_row.addWidget(btn_wl)
        self.phase_uniques_row.addStretch(1)

    def _refresh_paperdoll(self, char: Optional[CharacterState]) -> None:
        _clear_layout(self.paperdoll_grid)
        equipped = dict(char.equipped_items or {}) if char else {}

        totals = {"fire_res": 0, "cold_res": 0, "lightning_res": 0, "chaos_res": 0, "life": 0, "spirit": 0}
        scored: list[tuple[str, float]] = []
        dup_notes: dict[str, str] = {}
        w1 = equipped.get("weapon")
        oh = equipped.get("offhand")
        if w1 and oh and w1.get("fingerprint") and w1.get("fingerprint") == oh.get("fingerprint"):
            dup_notes["offhand"] = "⚠️ Duplicada con Arma Principal — pulsa ✕ o Re-evaluar"
        r1 = equipped.get("ring1")
        r2 = equipped.get("ring2")
        if r1 and r2 and r1.get("fingerprint") and r1.get("fingerprint") == r2.get("fingerprint"):
            dup_notes["ring2"] = "⚠️ Duplicado con Anillo 1 — pulsa ✕ o Re-evaluar"

        free_upgrades = detect_free_gear_upgrades(char)
        free_by_slot: dict[str, list[str]] = {}
        for fu in free_upgrades:
            free_by_slot.setdefault(fu["slot_key"], []).append(fu["tag"])

        for idx, (slot_key, slot_label) in enumerate(EQUIPMENT_SLOT_LABELS.items()):
            entry = equipped.get(slot_key)
            card = QFrame()
            if entry:
                sc = float(entry.get("score", 0.0) or 0.0)
                scored.append((slot_label, sc))
                border_col = "#34d399" if sc >= 70 else ("#f59e0b" if sc >= 45 else "#ef4444")
                card.setStyleSheet(
                    f".QFrame {{ background:#131622; border:1.5px solid {border_col}; border-radius:9px; }}"
                )
                stats = dict(entry.get("stats") or {})
                def _ival(key: str, alt: str = "") -> int:
                    raw = stats.get(key, stats.get(alt, 0) if alt else 0)
                    try:
                        return int(round(float(raw or 0)))
                    except (TypeError, ValueError):
                        return 0

                all_res = _ival("all_ele_res")
                totals["fire_res"] += _ival("fire_res") + all_res
                totals["cold_res"] += _ival("cold_res") + all_res
                totals["lightning_res"] += _ival("lightning_res") + all_res
                totals["chaos_res"] += _ival("chaos_res")
                totals["life"] += _ival("life", "life_total")
                totals["spirit"] += _ival("spirit")
            else:
                card.setStyleSheet(
                    ".QFrame { background:#0f1119; border:1px dashed #353028; border-radius:9px; }"
                )

            cl = QVBoxLayout(card)
            cl.setContentsMargins(10, 8, 10, 8)
            cl.setSpacing(5)

            top = QHBoxLayout()
            lbl_sl = QLabel(f"<b style='color:#d9a05b;font-size:10.5px;'>{_esc(slot_label)}</b>")
            lbl_sl.setStyleSheet("border:none; background:transparent;")
            top.addWidget(lbl_sl, 1)
            if entry:
                sc = float(entry.get("score", 0.0) or 0.0)
                sc_col = "#4ade80" if sc >= 70 else ("#fbbf24" if sc >= 45 else "#f87171")
                lbl_sc = QLabel(f"<b style='color:{sc_col};font-size:11px;'>{sc:.0f}/100</b>")
                lbl_sc.setStyleSheet("border:none; background:transparent;")
                top.addWidget(lbl_sc)
                btn_rm = QPushButton("✕")
                btn_rm.setFixedSize(22, 20)
                btn_rm.setToolTip("Quitar esta pieza")
                btn_rm.setStyleSheet("font-size:10px; font-weight:800; padding:0px;")
                btn_rm.clicked.connect(
                    lambda _=False, sk=slot_key: self.on_remove_equipped_slot(sk)
                    if self.on_remove_equipped_slot
                    else None
                )
                top.addWidget(btn_rm)
            cl.addLayout(top)

            mid = QHBoxLayout()
            mid.setSpacing(8)
            if entry and self.icon_mgr is not None:
                lic = QLabel()
                lic.setFixedSize(40, 44)
                lic.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lic.setStyleSheet("border:none; background:#0b0c12; border-radius:5px;")
                pm = self.icon_mgr.get_base_item_pixmap(
                    str(entry.get("base_type") or ""),
                    item_class=str(entry.get("item_class") or ""),
                    max_w=36,
                    max_h=40,
                )
                if pm is not None and not pm.isNull():
                    lic.setPixmap(pm)
                else:
                    lic.setText("🛡️")
                mid.addWidget(lic)

            txt_col = QVBoxLayout()
            txt_col.setSpacing(2)
            if entry:
                nm = str(entry.get("name") or entry.get("base_type") or "?")
                bt = str(entry.get("base_type") or "")
                stats_bits = []
                pdps = float(entry.get("phys_dps", 0) or 0)
                edps = float(entry.get("ele_dps", 0) or 0)
                dps = float(entry.get("total_dps", 0) or 0)
                if pdps > 0:
                    stats_bits.append(f"pDPS {pdps:.0f}")
                if edps >= 15:
                    stats_bits.append(f"eDPS {edps:.0f}")
                elif dps > 0 and pdps <= 0:
                    stats_bits.append(f"DPS {dps:.0f}")
                st_d = dict(entry.get("stats") or {})
                arm_v = int(round(float(entry.get("armour", 0) or 0)))
                eva_v = int(round(float(entry.get("evasion", 0) or 0)))
                es_v = int(round(float(entry.get("energy_shield", 0) or 0)))
                life_v = int(round(float(st_d.get("life", st_d.get("life_total", 0)) or 0)))
                spirit_v = int(round(float(st_d.get("spirit", 0) or 0)))
                ms_v = int(round(float(st_d.get("move_speed", st_d.get("move_speed_pct", 0)) or 0)))
                ele_res_v = int(round(float(st_d.get("total_ele_res", 0) or 0)))
                es_flat_v = int(round(float(st_d.get("es_flat", 0) or 0)))
                rar_v = int(round(float(st_d.get("rarity_mf", 0) or 0)))
                if life_v > 0:
                    stats_bits.append(f"+{life_v} Vida")
                if es_flat_v > 0 and es_v <= 0:
                    stats_bits.append(f"+{es_flat_v} ES")
                if spirit_v > 0:
                    stats_bits.append(f"+{spirit_v} Spirit")
                if ms_v > 0:
                    stats_bits.append(f"+{ms_v}% MS")
                if ele_res_v > 0:
                    stats_bits.append(f"+{ele_res_v}% Res tot.")
                if rar_v > 0:
                    stats_bits.append(f"+{rar_v}% Rarity")
                if arm_v > 0:
                    stats_bits.append(f"Arm {arm_v}")
                if eva_v > 0:
                    stats_bits.append(f"Eva {eva_v}")
                if es_v > 0:
                    stats_bits.append(f"ES {es_v}")
                l_nm = QLabel(f"<b style='color:#f3ede0;font-size:12px;'>{_esc(nm[:26])}</b>")
                l_nm.setStyleSheet("border:none; background:transparent;")
                txt_col.addWidget(l_nm)
                l_sub = QLabel(f"<span style='color:#a9a192;font-size:10px;'>{_esc(bt[:28])}</span>")
                l_sub.setStyleSheet("border:none; background:transparent;")
                txt_col.addWidget(l_sub)
                if stats_bits:
                    l_st = QLabel(f"<span style='color:#93c5fd;font-size:10px;'>{' · '.join(stats_bits[:3])}</span>")
                    l_st.setStyleSheet("border:none; background:transparent;")
                    txt_col.addWidget(l_st)
                if nm.strip().isdigit():
                    l_ocr_bad = QLabel("<span style='color:#f87171;font-size:9.5px;'>⚠️ Dato OCR inválido — re-escanea con Ctrl+C</span>")
                    l_ocr_bad.setStyleSheet("border:none; background:transparent;")
                    txt_col.addWidget(l_ocr_bad)
                elif not st_d and dps <= 0:
                    l_warn = QLabel("<span style='color:#fbbf24;font-size:9.5px;'>⚠️ Re-escanea con Ctrl+C para leer sus stats</span>")
                    l_warn.setStyleSheet("border:none; background:transparent;")
                    txt_col.addWidget(l_warn)
                if slot_key in dup_notes:
                    l_dup = QLabel(f"<span style='color:#fbbf24;font-size:9.5px;'>{dup_notes[slot_key]}</span>")
                    l_dup.setStyleSheet("border:none; background:transparent;")
                    l_dup.setWordWrap(True)
                    txt_col.addWidget(l_dup)
                if slot_key in free_by_slot:
                    l_fu = QLabel(
                        f"<span style='color:#fde68a;font-size:9.5px;font-weight:700;'>⚡ Gratis: {_esc(' · '.join(free_by_slot[slot_key]))}</span>"
                    )
                    l_fu.setStyleSheet("border:none; background:transparent;")
                    l_fu.setWordWrap(True)
                    txt_col.addWidget(l_fu)
            else:
                l_emp = QLabel("<i style='color:#6b7280;font-size:11px;'>Sin fijar — usa Escaneo Ctrl+C o pega aquí</i>")
                l_emp.setWordWrap(True)
                l_emp.setStyleSheet("border:none; background:transparent;")
                txt_col.addWidget(l_emp)
            mid.addLayout(txt_col, 1)
            cl.addLayout(mid)

            btns = QHBoxLayout()
            btns.setSpacing(5)
            if not entry:
                b_paste = QPushButton("📋 Pegar aquí")
                b_paste.setStyleSheet("font-size:10.5px; padding:3px 7px;")
                b_paste.setToolTip(f"Pega en {slot_label} el objeto de PoE 2 copiado con Ctrl+C.")
                b_paste.clicked.connect(
                    lambda _=False, sk=slot_key: self.on_paste_equipped_item(sk)
                    if self.on_paste_equipped_item
                    else None
                )
                btns.addWidget(b_paste)
            b_forge = QPushButton("⚒️ Forja")
            b_forge.setStyleSheet("font-size:10.5px; padding:3px 7px;")
            b_forge.clicked.connect(
                lambda _=False, sk=slot_key, ent=entry: self.on_send_slot_to_forge(sk, ent)
                if self.on_send_slot_to_forge
                else None
            )
            btns.addWidget(b_forge)
            b_mkt = QPushButton("💰 Mejorar")
            b_mkt.setStyleSheet("font-size:10.5px; padding:3px 7px;")
            b_mkt.clicked.connect(
                lambda _=False, sk=slot_key, ent=entry: self.on_search_slot_upgrade(sk, ent)
                if self.on_search_slot_upgrade
                else None
            )
            btns.addWidget(b_mkt)
            cl.addLayout(btns)

            self.paperdoll_grid.addWidget(card, idx // 2, idx % 2)

        from .item_evaluator import compute_character_global_stats
        gs = compute_character_global_stats(char, char_level=char.level) if char is not None else None
        is_cal = bool(gs is not None and gs.get("calibrated", 0.0) > 0.0)
        pen = int(round(gs.get("penalty", 0.0))) if gs is not None else 0
        extra_res = (getattr(char, "extra_resistances", None) or {}) if char is not None else {}
        res_labels_map = {
            "fire_res": "Fuego",
            "cold_res": "Frío",
            "lightning_res": "Rayo",
            "chaos_res": "Caos",
        }
        for rk, bar in self._res_bars.items():
            eff = int(round(gs[rk])) if gs is not None else 0
            bar.setValue(max(0, min(75, eff)))
            bar.setFormat(f"{eff}% / 75%")
            lbl_w = getattr(self, "_res_bar_labels", {}).get(rk)
            if lbl_w is not None:
                mode_tag = "calibrado" if is_cal else "real est."
                lbl_w.setText(
                    f"<span style='color:#cfc6b6;font-size:10.5px;font-weight:700;'>"
                    f"{res_labels_map[rk]} ({mode_tag})</span>"
                )
            if gs is not None:
                raw_v = int(round(gs.get(f"raw_{rk}", 0.0)))
                ex_v = int(extra_res.get(rk, 0) or 0)
                pen_txt = f"{pen}%" if rk != "chaos_res" else "0%"
                bar.setToolTip(
                    f"Equipo bruto: {raw_v:+d}% · Penalización Nv.{char.level}: {pen_txt} · "
                    f"Campaña/Árbol/Joyas: {ex_v:+d}% → Real: {eff}%"
                )

        if hasattr(self, "lbl_global_caps_bar") and char is not None and gs is not None:
            def _rc(val: float, lbl: str) -> str:
                v = int(round(val))
                col = "#4ade80" if v >= 75 else ("#fbbf24" if v >= 45 else "#f87171")
                return f"{lbl} <b style='color:{col};'>{v}%</b>"
            cal_badge = (
                " <span style='color:#4ade80;'>✅ Calibrado</span>"
                if is_cal
                else " <span style='color:#9c9488;'>(usa '⚙️ Calibrar Res.' para sumar campaña/árbol)</span>"
            )
            self.lbl_global_caps_bar.setText(
                f"🌐 <b>Real Nv.{char.level}</b> (penal. {pen}%):  "
                f"{_rc(gs['fire_res'], '🔥 Fuego')} · {_rc(gs['cold_res'], '❄️ Frío')} · "
                f"{_rc(gs['lightning_res'], '⚡ Rayo')} · <b style='color:#c084fc;'>☠️ Caos {int(round(gs['chaos_res']))}%</b>"
                f"{cal_badge}"
                f"   |   💪 STR <b>+{int(round(gs['strength']))}</b> · "
                f"🏹 DEX <b>+{int(round(gs['dexterity']))}</b> · "
                f"🧠 INT <b>+{int(round(gs['intelligence']))}</b> · "
                f"✨ Spirit <b>+{int(round(gs['spirit']))}</b>{self._spirit_inline_suffix(char)}"
            )

        if hasattr(self, "lbl_free_upgrades_strip"):
            if free_upgrades:
                fu_txt = " · ".join(_esc(fu["message"]) for fu in free_upgrades[:4])
                more = f" (+{len(free_upgrades) - 4} más)" if len(free_upgrades) > 4 else ""
                self.lbl_free_upgrades_strip.setText(f"⚡ <b>Mejoras GRATIS detectadas:</b> {fu_txt}{more}")
                self.lbl_free_upgrades_strip.show()
            else:
                self.lbl_free_upgrades_strip.hide()

        if scored:
            weak_slot, weak_sc = min(scored, key=lambda x: x[1])
            self.lbl_gear_headline.setText(
                f"🛡️ <b>Equipo de {_esc(char.name if char else '')} ({len(scored)}/10 ranuras):</b> "
                f"Vida del equipo: <b style='color:#4ade80;'>+{totals['life']}</b> · "
                f"Spirit: <b style='color:#93c5fd;'>+{totals['spirit']}</b> · "
                f"Punto más débil: <b style='color:#fbbf24;'>{_esc(weak_slot)} ({weak_sc:.0f}/100)</b>"
            )
        else:
            self.lbl_gear_headline.setText(
                "🛡️ <b>Equipo fijado:</b> todavía no fijaste piezas. Pulsa <b>🎯 Escanear Mi Equipo (Ctrl+C)</b> y copia cada pieza en PoE 2."
            )
        self.paperdoll_grid.activate()
        self.paperdoll_container.adjustSize()
        self.paperdoll_container.update()

    def _calibrate_resistances_dialog(self) -> None:
        char = self._last_char
        if char is None:
            return
        from .item_evaluator import compute_character_global_stats
        gs = compute_character_global_stats(char, char_level=char.level)
        pen = int(round(gs.get("penalty", 0.0)))

        dlg = QDialog(self)
        dlg.setWindowTitle(f"Calibrar Resistencias — {char.name}")
        dlg.setMinimumWidth(380)
        vlay = QVBoxLayout(dlg)
        vlay.setContentsMargins(16, 14, 16, 14)
        vlay.setSpacing(10)

        hint = QLabel(
            "Abre tu hoja de personaje en PoE 2 (tecla <b>C</b>) e ingresa tus 4 resistencias actuales.<br>"
            "<span style='color:#a9a192;font-size:11px;'>La app guardará automáticamente la diferencia "
            "(bonos de campaña, árbol de pasivas y joyas) y actualizará las barras y alertas al cambiar equipo.</span>"
        )
        hint.setWordWrap(True)
        hint.setTextFormat(Qt.TextFormat.RichText)
        vlay.addWidget(hint)

        form = QFormLayout()
        form.setSpacing(8)
        spins: dict[str, QSpinBox] = {}
        for rk, lbl_txt in (
            ("fire_res", "🔥 Fuego (%)"),
            ("cold_res", "❄️ Frío (%)"),
            ("lightning_res", "⚡ Rayo (%)"),
            ("chaos_res", "☠️ Caos (%)"),
        ):
            sp = QSpinBox()
            sp.setRange(-60, 200)
            sp.setSuffix(" %")
            sp.setValue(int(round(gs.get(rk, 0.0))))
            spins[rk] = sp
            form.addRow(lbl_txt, sp)
        vlay.addLayout(form)

        brow = QHBoxLayout()
        btn_reset = QPushButton("Resetear a 0")
        btn_save = QPushButton("Guardar calibración")
        btn_save.setObjectName("PrimaryBtn")
        btn_cancel = QPushButton("Cancelar")

        def _apply(reset: bool = False) -> None:
            if reset:
                char.extra_resistances = {}
            else:
                new_extra: dict[str, int] = {}
                for rk, sp in spins.items():
                    raw_eq = float(gs.get(f"raw_{rk}", 0.0))
                    base_no_extra = raw_eq + (pen if rk != "chaos_res" else 0)
                    diff = int(sp.value() - round(base_no_extra))
                    if diff != 0:
                        new_extra[rk] = diff
                char.extra_resistances = new_extra
            if self.on_character_state_changed is not None:
                self.on_character_state_changed()
            self.refresh(char, self._last_build, self._last_progress)
            if self.on_copy_feedback is not None:
                self.on_copy_feedback(
                    "Resistencias reseteadas a cálculo automático."
                    if reset
                    else "✅ Resistencias calibradas con PoE 2."
                )
            dlg.accept()

        btn_reset.clicked.connect(lambda: _apply(reset=True))
        btn_save.clicked.connect(lambda: _apply(reset=False))
        btn_cancel.clicked.connect(dlg.reject)
        brow.addWidget(btn_reset)
        brow.addStretch(1)
        brow.addWidget(btn_cancel)
        brow.addWidget(btn_save)
        vlay.addLayout(brow)
        dlg.exec()

    def _record_quick_drop(self, label: str, equiv_ex: float) -> None:
        self.session_tracker.record_loot_drop(label, equiv_ex)
        try:
            from .storage import save_session_history
            save_session_history(self.session_tracker.to_dict())
        except Exception:
            pass
        self._refresh_session()

    def _refresh_session(self) -> None:
        sm = self.session_tracker.get_summary()
        self.lbl_sess_maps.setText(str(sm["maps_completed"]))
        self.lbl_sess_avg.setText(_fmt_duration(sm["avg_map_sec"]) if sm["maps_completed"] else "-")
        self.lbl_sess_rate.setText(f"{sm['maps_per_hour']:.1f}/h")
        if hasattr(self, "lbl_sess_ex_hr"):
            self.lbl_sess_ex_hr.setText(f"{sm['exalted_per_hour']:.1f}")
        if hasattr(self, "lbl_sess_div_hr"):
            self.lbl_sess_div_hr.setText(f"{sm['divine_per_hour']:.2f}")
        self.lbl_sess_deaths.setText(str(sm["deaths"]))
        self.lbl_sess_sales.setText(f"{sm['sales_count']} (~{sm['sales_total_ex']:.0f} Ex)")
        alvl_txt = f" (Nv.Área {sm['current_area_level']})" if sm["current_area_level"] else ""
        self.lbl_sess_zone.setText(
            f"📍 Zona actual: <b>{_esc(sm['current_zone'] or '—')}</b>{alvl_txt} · "
            f"Tiempo sesión: {_fmt_duration(sm['elapsed_sec'])}"
        )

        runs = list(reversed(self.session_tracker.runs[-40:]))
        self.tbl_runs.setRowCount(len(runs))
        for r, run in enumerate(runs):
            self.tbl_runs.setItem(r, 0, QTableWidgetItem(run.timestamp[-8:]))
            self.tbl_runs.setItem(r, 1, QTableWidgetItem(run.zone))
            self.tbl_runs.setItem(r, 2, QTableWidgetItem(str(run.area_level or "-")))
            self.tbl_runs.setItem(r, 3, QTableWidgetItem(_fmt_duration(run.duration_sec)))

        if hasattr(self, "prg_sess_hourly") and hasattr(self, "spn_sess_goal_ex"):
            goal_ex = max(1, int(self.spn_sess_goal_ex.value()))
            cur_ex_hr = float(sm.get("exalted_per_hour", 0.0) or 0.0)
            pct = min(100, int(round((cur_ex_hr / goal_ex) * 100.0)))
            self.prg_sess_hourly.setValue(pct)
            self.prg_sess_hourly.setFormat(f"{cur_ex_hr:.1f} / {goal_ex} Ex/h ({pct}%)")

        sales_all = self.session_tracker.sales
        sales_slice_start = max(0, len(sales_all) - 40)
        sales = list(reversed(list(enumerate(sales_all[sales_slice_start:], start=sales_slice_start))))
        self.tbl_sales.setRowCount(len(sales))
        for r, (real_idx, sale) in enumerate(sales):
            self.tbl_sales.setItem(r, 0, QTableWidgetItem(sale.timestamp[-8:]))
            self.tbl_sales.setItem(r, 1, QTableWidgetItem(sale.buyer))
            self.tbl_sales.setItem(r, 2, QTableWidgetItem(sale.item))
            self.tbl_sales.setItem(r, 3, QTableWidgetItem(sale.price_label))
            btn_rm = QPushButton("✕")
            btn_rm.setFixedSize(24, 20)
            btn_rm.setToolTip("Quitar este drop/venta de la sesión")
            btn_rm.setStyleSheet("font-size:10px; padding:0px; font-weight:800;")
            btn_rm.clicked.connect(lambda _=False, ri=real_idx: self._remove_session_sale(ri))
            self.tbl_sales.setCellWidget(r, 4, btn_rm)

    def _remove_session_sale(self, real_index: int) -> None:
        self.session_tracker.remove_sale_at(real_index)
        try:
            from .storage import save_session_history
            save_session_history(self.session_tracker.to_dict())
        except Exception:
            pass
        self._refresh_session()

    def _undo_last_session_sale(self) -> None:
        removed = self.session_tracker.undo_last_sale()
        if removed is not None:
            try:
                from .storage import save_session_history
                save_session_history(self.session_tracker.to_dict())
            except Exception:
                pass
            self._refresh_session()

    # ------------------------------------------------------------------
    # SUB-PESTAÑA: ✨ SPIRIT & ATLAS (Calculadora + Checklist por PJ)
    # ------------------------------------------------------------------
    def _spirit_inline_suffix(self, char: Optional[CharacterState]) -> str:
        if char is None or not (char.active_spirit_buffs or []):
            return ""
        sb = compute_spirit_budget(char)
        col = "#4ade80" if sb["ok"] else "#f87171"
        return f" · <b style='color:{col};'>Auras {sb['reserved_spirit']}/{sb['total_spirit']}</b>"

    def _build_spirit_atlas_tab(self) -> QWidget:
        page = QWidget()
        root = QHBoxLayout(page)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(10)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)

        # Panel Izquierdo: Calculadora de Spirit
        grp_sp = QGroupBox("✨ Calculadora de Spirit (Auras / Buffs)")
        sp_lay = QVBoxLayout(grp_sp)
        sp_lay.setSpacing(8)
        self.lbl_spirit_summary = QLabel("Selecciona un personaje para calcular tu Spirit.")
        self.lbl_spirit_summary.setWordWrap(True)
        self.lbl_spirit_summary.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_spirit_summary.setStyleSheet(
            "background:#141724; border:1px solid #353c52; border-radius:7px; padding:8px 10px; font-size:11.5px;"
        )
        sp_lay.addWidget(self.lbl_spirit_summary)

        self.prg_spirit = QProgressBar()
        self.prg_spirit.setRange(0, 100)
        self.prg_spirit.setValue(0)
        self.prg_spirit.setFixedHeight(18)
        sp_lay.addWidget(self.prg_spirit)

        sp_scroll = QScrollArea()
        sp_scroll.setWidgetResizable(True)
        sp_scroll.setFrameShape(QFrame.Shape.NoFrame)
        sp_scroll.setStyleSheet("background:transparent;")
        sp_inner = QWidget()
        sp_grid = QGridLayout(sp_inner)
        sp_grid.setContentsMargins(2, 2, 4, 2)
        sp_grid.setSpacing(5)
        for i, buff in enumerate(POE2_SPIRIT_BUFFS):
            bid = str(buff["id"])
            cb = QCheckBox(f"{buff['name']} ({buff['cost']})")
            cb.setToolTip(f"Categoría: {buff['category']} · Reserva {buff['cost']} Spirit")
            cb.setStyleSheet("font-size:11px;")
            cb.toggled.connect(lambda _=False: self._on_spirit_buffs_changed())
            self._spirit_checks[bid] = cb
            sp_grid.addWidget(cb, i // 2, i % 2)
        sp_scroll.setWidget(sp_inner)
        sp_lay.addWidget(sp_scroll, 1)
        split.addWidget(grp_sp)

        # Panel Derecho: Checklist de Progresión de Atlas & Jefes
        grp_at = QGroupBox("🗺️ Checklist de Progresión de Atlas & Jefes")
        at_lay = QVBoxLayout(grp_at)
        at_lay.setSpacing(8)
        self.lbl_atlas_total = QLabel("<b>Total Atlas: 0 / 82 puntos</b>")
        self.lbl_atlas_total.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_atlas_total.setStyleSheet(
            "background:#141724; border:1px solid #353c52; border-radius:7px; padding:8px 10px; font-size:12px;"
        )
        at_lay.addWidget(self.lbl_atlas_total)

        self.prg_atlas_total = QProgressBar()
        self.prg_atlas_total.setRange(0, sum(int(t["max"]) for t in ATLAS_PROGRESSION_TRACKS))
        self.prg_atlas_total.setValue(0)
        self.prg_atlas_total.setFixedHeight(18)
        at_lay.addWidget(self.prg_atlas_total)

        for track in ATLAS_PROGRESSION_TRACKS:
            tid = str(track["id"])
            tmax = int(track["max"])
            tstep = int(track["step"])
            row_f = QFrame()
            row_f.setStyleSheet(".QFrame { background:#131622; border:1px solid #2e354a; border-radius:7px; }")
            rl = QVBoxLayout(row_f)
            rl.setContentsMargins(10, 7, 10, 7)
            rl.setSpacing(4)

            top = QHBoxLayout()
            lbl_t = QLabel(f"<b>{_esc(str(track['label']))}</b> <span style='color:#9ca3af;font-size:10px;'>— {_esc(str(track['hint']))}</span>")
            lbl_t.setTextFormat(Qt.TextFormat.RichText)
            lbl_t.setWordWrap(True)
            lbl_t.setStyleSheet("border:none; background:transparent;")
            top.addWidget(lbl_t, 1)

            b_dec = QPushButton(f"-{tstep}")
            b_dec.setFixedWidth(34)
            b_dec.clicked.connect(lambda _=False, k=tid, d=-tstep, mx=tmax: self._step_atlas_track(k, d, mx))
            top.addWidget(b_dec)

            spn = QSpinBox()
            spn.setRange(0, tmax)
            spn.setSuffix(f" / {tmax}")
            spn.setFixedWidth(78)
            spn.valueChanged.connect(lambda val, k=tid: self._on_atlas_track_changed(k, int(val)))
            self._atlas_spinboxes[tid] = spn
            top.addWidget(spn)

            b_inc = QPushButton(f"+{tstep}")
            b_inc.setFixedWidth(34)
            b_inc.clicked.connect(lambda _=False, k=tid, d=tstep, mx=tmax: self._step_atlas_track(k, d, mx))
            top.addWidget(b_inc)
            rl.addLayout(top)

            bar = QProgressBar()
            bar.setRange(0, tmax)
            bar.setValue(0)
            bar.setFixedHeight(10)
            bar.setTextVisible(False)
            bar.setStyleSheet("QProgressBar::chunk { background:#eab308; border-radius:4px; }")
            self._atlas_bars[tid] = bar
            rl.addWidget(bar)
            at_lay.addWidget(row_f)

        at_lay.addStretch(1)
        split.addWidget(grp_at)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 1)
        root.addWidget(split, 1)
        return page

    def _refresh_spirit_atlas(self, char: Optional[CharacterState]) -> None:
        if not hasattr(self, "lbl_spirit_summary"):
            return
        self._loading_spirit_atlas_ui = True
        try:
            active_buffs = set(char.active_spirit_buffs or []) if char else set()
            for bid, cb in self._spirit_checks.items():
                cb.setChecked(bid in active_buffs)
            self._update_spirit_budget_ui(char)

            ap = dict(char.atlas_progress or {}) if char else {}
            total_pts = 0
            total_max = 0
            for track in ATLAS_PROGRESSION_TRACKS:
                tid = str(track["id"])
                tmax = int(track["max"])
                val = max(0, min(tmax, int(ap.get(tid, 0) or 0)))
                total_pts += val
                total_max += tmax
                if tid in self._atlas_spinboxes:
                    self._atlas_spinboxes[tid].setValue(val)
                if tid in self._atlas_bars:
                    self._atlas_bars[tid].setValue(val)
            self.prg_atlas_total.setMaximum(max(1, total_max))
            self.prg_atlas_total.setValue(total_pts)
            pct = int(round((total_pts / max(1, total_max)) * 100.0))
            self.lbl_atlas_total.setText(f"<b>Total Atlas ({_esc(char.name if char else '—')}): {total_pts} / {total_max} puntos ({pct}%)</b>")
        finally:
            self._loading_spirit_atlas_ui = False

    def _update_spirit_budget_ui(self, char: Optional[CharacterState]) -> None:
        if not hasattr(self, "lbl_spirit_summary"):
            return
        selected = [bid for bid, cb in self._spirit_checks.items() if cb.isChecked()]
        sb = compute_spirit_budget(char, selected)
        tot = int(sb["total_spirit"])
        res = int(sb["reserved_spirit"])
        free = int(sb["free_spirit"])
        col = "#4ade80" if sb["ok"] else "#f87171"
        state_txt = f"Libre: <b style='color:{col};'>+{free}</b>" if sb["ok"] else f"<b style='color:#f87171;'>⚠️ Faltan {sb['deficit']} de Spirit</b>"
        self.lbl_spirit_summary.setText(
            f"Campaña: <b>{sb['campaign_spirit']}</b> + Equipo: <b>+{sb['gear_spirit']}</b> = "
            f"<b style='color:#93c5fd;'>{tot} Spirit</b> · Reservado: <b>{res}</b> · {state_txt}"
        )
        self.prg_spirit.setMaximum(max(1, tot, res))
        self.prg_spirit.setValue(res)
        self.prg_spirit.setFormat(f"{res} / {tot} Spirit")
        self.prg_spirit.setStyleSheet(
            f"QProgressBar {{ font-size:10.5px; }} QProgressBar::chunk {{ background:{'#34d399' if sb['ok'] else '#ef4444'}; border-radius:4px; }}"
        )

    def _on_spirit_buffs_changed(self) -> None:
        if self._loading_spirit_atlas_ui:
            return
        char = self._last_char
        if char is not None:
            char.active_spirit_buffs = [bid for bid, cb in self._spirit_checks.items() if cb.isChecked()]
            if self.on_character_state_changed:
                self.on_character_state_changed()
        self._update_spirit_budget_ui(char)

    def _step_atlas_track(self, track_id: str, delta: int, max_val: int) -> None:
        spn = self._atlas_spinboxes.get(track_id)
        if spn is not None:
            spn.setValue(max(0, min(max_val, spn.value() + delta)))

    def _on_atlas_track_changed(self, track_id: str, value: int) -> None:
        if self._loading_spirit_atlas_ui:
            return
        char = self._last_char
        if char is not None:
            ap = dict(char.atlas_progress or {})
            ap[track_id] = max(0, int(value))
            char.atlas_progress = ap
            if self.on_character_state_changed:
                self.on_character_state_changed()
        if track_id in self._atlas_bars:
            self._atlas_bars[track_id].setValue(value)
        total_pts = sum(spn.value() for spn in self._atlas_spinboxes.values())
        total_max = sum(int(t["max"]) for t in ATLAS_PROGRESSION_TRACKS)
        pct = int(round((total_pts / max(1, total_max)) * 100.0))
        self.prg_atlas_total.setValue(total_pts)
        self.lbl_atlas_total.setText(f"<b>Total Atlas ({_esc(char.name if char else '—')}): {total_pts} / {total_max} puntos ({pct}%)</b>")

    def _reset_session(self) -> None:
        self.session_tracker.reset()
        self._refresh_session()

    def _apply_filter_config_to_ui(self) -> None:
        self._loading_filter_ui = True
        try:
            cfg = self._filter_cfg
            idx_s = self.cmb_filter_strict.findData(cfg.strictness)
            if idx_s >= 0:
                self.cmb_filter_strict.setCurrentIndex(idx_s)
            idx_t = self.cmb_filter_theme.findData(cfg.color_theme)
            if idx_t >= 0:
                self.cmb_filter_theme.setCurrentIndex(idx_t)
            if hasattr(self, "cmb_filter_weapon"):
                idx_w = self.cmb_filter_weapon.findData(cfg.weapon_focus)
                self.cmb_filter_weapon.setCurrentIndex(idx_w if idx_w >= 0 else 0)
            if hasattr(self, "cmb_filter_defense"):
                idx_d = self.cmb_filter_defense.findData(cfg.defense_focus)
                self.cmb_filter_defense.setCurrentIndex(idx_d if idx_d >= 0 else 0)
            self.spn_filter_ilvl.setValue(cfg.min_craft_ilvl)
            self.spn_filter_ws.setValue(cfg.min_waystone_tier)
            self.spn_filter_gold.setValue(cfg.min_gold_stack)
            self.spn_filter_unid.setValue(cfg.min_unid_tier)
            if hasattr(self, "spn_filter_exc_qual"):
                self.spn_filter_exc_qual.setValue(cfg.min_exceptional_quality)
            if hasattr(self, "spn_filter_trans_area"):
                self.spn_filter_trans_area.setValue(cfg.leveling_transition_area)
            self.chk_filter_sounds.setChecked(cfg.sounds_enabled)
            self.sld_filter_vol.setValue(cfg.sound_volume)
            if hasattr(self, "lbl_filter_vol"):
                self.lbl_filter_vol.setText(f"{cfg.sound_volume}/300" if cfg.sound_volume > 0 else "Silencio")
            for fname, cb in self._filter_checks.items():
                cb.setChecked(bool(getattr(cfg, fname, True)))
            self.txt_filter_custom_show.setText(", ".join(cfg.custom_highlight_bases))
            self.txt_filter_custom_hide.setText(", ".join(cfg.custom_hide_bases))
            self._refresh_custom_rules_list()
            self._load_selected_category_style()
            self._refresh_section_order_list()
            self._update_auto_focus_hint()
        finally:
            self._loading_filter_ui = False

    def _refresh_priority_upgrades(
        self, char: Optional[CharacterState], build: Optional[BuildGuide]
    ) -> None:
        if not hasattr(self, "prio_upgrades_lay"):
            return
        _clear_layout(self.prio_upgrades_lay)
        raw_b = self.cmb_prio_budget.currentData() if hasattr(self, "cmb_prio_budget") else (10.0, "exalted")
        max_p, cur = raw_b if isinstance(raw_b, tuple) else (10.0, "exalted")
        budget_ex = int(max_p * 60) if (max_p and cur == "divine") else int(max_p or 50)
        recs = compute_priority_upgrades(char, build, budget_exalted=budget_ex, limit=3)
        if not recs:
            ok_lbl = QLabel("<span style='color:#6ee7b7;font-size:10.5px;'>✅ No se detectan cuellos de botella urgentes en tu equipo fijado.</span>")
            ok_lbl.setTextFormat(Qt.TextFormat.RichText)
            self.prio_upgrades_lay.addWidget(ok_lbl)
            return
        for rec in recs:
            row = QHBoxLayout()
            row.setSpacing(6)
            col = "#f87171" if rec.urgency >= 88 else ("#fbbf24" if rec.urgency >= 70 else "#93c5fd")
            lbl = QLabel(
                f"<b style='color:{col};font-size:10.5px;'>[{_esc(rec.slot_label)}] {_esc(rec.headline)}</b> "
                f"<span style='color:#b8b0a0;font-size:10px;'>— {_esc(rec.detail[:110])}</span>"
            )
            lbl.setWordWrap(True)
            lbl.setTextFormat(Qt.TextFormat.RichText)
            row.addWidget(lbl, 1)
            btn = QPushButton("🌐 Buscar")
            btn.setStyleSheet("font-size:10px; padding:2px 8px;")
            btn.setToolTip(f"Busca en Trade2 ({rec.attribute_query})")
            btn.clicked.connect(
                lambda _=False, sk=rec.slot_key, aq=rec.attribute_query, mp=max_p, cc=cur: (
                    self.on_search_priority_upgrade(sk, aq, mp, cc)
                    if self.on_search_priority_upgrade
                    else None
                )
            )
            row.addWidget(btn)
            self.prio_upgrades_lay.addLayout(row)

    def _append_base_pack(self, bases: list[str], label: str) -> None:
        existing = [x.strip() for x in self.txt_filter_custom_show.text().split(",") if x.strip()]
        seen = {x.lower() for x in existing}
        added = 0
        for b in bases:
            if b.lower() not in seen:
                existing.append(b)
                seen.add(b.lower())
                added += 1
        self.txt_filter_custom_show.setText(", ".join(existing))
        self._on_filter_control_changed()
        self.lbl_filter_status.setText(f"✅ Pack '{_esc(label)}': +{added} base(s) añadidas a Destacar siempre.")

    def _build_custom_rules_subtab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background:transparent;")
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(6)

        self.lst_custom_rules = QListWidget()
        self.lst_custom_rules.setMaximumHeight(120)
        self.lst_custom_rules.currentRowChanged.connect(self._on_custom_rule_selected)
        lay.addWidget(self.lst_custom_rules)

        b_row = QHBoxLayout()
        b_row.setSpacing(4)
        for text, fn in (
            ("➕ Nueva", self._add_custom_rule),
            ("⬆️", lambda: self._move_custom_rule(-1)),
            ("⬇️", lambda: self._move_custom_rule(1)),
            ("🗑️ Quitar", self._delete_custom_rule),
        ):
            b = QPushButton(text)
            b.setStyleSheet("font-size:10.5px; padding:3px 7px;")
            b.clicked.connect(fn)
            b_row.addWidget(b)
        b_row.addStretch(1)
        lay.addLayout(b_row)

        grp = QGroupBox("✏️ Editor de regla seleccionada")
        gl = QGridLayout(grp)
        gl.setHorizontalSpacing(6)
        gl.setVerticalSpacing(5)

        self.chk_cr_enabled = QCheckBox("Activa")
        self.chk_cr_enabled.setChecked(True)
        self.chk_cr_enabled.toggled.connect(self._on_custom_rule_edited)
        gl.addWidget(self.chk_cr_enabled, 0, 0)

        self.cmb_cr_action = QComboBox()
        self.cmb_cr_action.addItems(["Show", "Hide", "Minimal"])
        self.cmb_cr_action.currentIndexChanged.connect(self._on_custom_rule_edited)
        gl.addWidget(self.cmb_cr_action, 0, 1)

        gl.addWidget(QLabel("Nombre:"), 1, 0)
        self.txt_cr_name = QLineEdit()
        self.txt_cr_name.editingFinished.connect(self._on_custom_rule_edited)
        gl.addWidget(self.txt_cr_name, 1, 1, 1, 3)

        gl.addWidget(QLabel("Clase:"), 2, 0)
        self.cmb_cr_class = QComboBox()
        self.cmb_cr_class.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_cr_class.setMinimumContentsLength(12)
        for c in FILTER_ITEM_CLASSES:
            self.cmb_cr_class.addItem(c or "(Cualquiera)", c)
        self.cmb_cr_class.currentIndexChanged.connect(self._on_custom_rule_edited)
        gl.addWidget(self.cmb_cr_class, 2, 1, 1, 3)

        gl.addWidget(QLabel("BaseTypes:"), 3, 0)
        self.txt_cr_bases = QLineEdit()
        self.txt_cr_bases.setPlaceholderText("Ej.: Midnight Dirk, Ritual Dagger")
        self.txt_cr_bases.editingFinished.connect(self._on_custom_rule_edited)
        gl.addWidget(self.txt_cr_bases, 3, 1, 1, 3)

        gl.addWidget(QLabel("Rareza:"), 4, 0)
        self.cmb_cr_rar_op = QComboBox()
        self.cmb_cr_rar_op.addItems(["", ">=", "==", "<="])
        self.cmb_cr_rar_op.currentIndexChanged.connect(self._on_custom_rule_edited)
        gl.addWidget(self.cmb_cr_rar_op, 4, 1)
        self.cmb_cr_rar = QComboBox()
        self.cmb_cr_rar.addItems(["", "Normal", "Magic", "Rare", "Unique"])
        self.cmb_cr_rar.currentIndexChanged.connect(self._on_custom_rule_edited)
        gl.addWidget(self.cmb_cr_rar, 4, 2, 1, 2)

        self.spn_cr_ilvl = QSpinBox(); self.spn_cr_ilvl.setRange(0, 100); self.spn_cr_ilvl.valueChanged.connect(self._on_custom_rule_edited)
        self.spn_cr_sock = QSpinBox(); self.spn_cr_sock.setRange(0, 6); self.spn_cr_sock.valueChanged.connect(self._on_custom_rule_edited)
        self.spn_cr_qual = QSpinBox(); self.spn_cr_qual.setRange(0, 30); self.spn_cr_qual.valueChanged.connect(self._on_custom_rule_edited)
        self.spn_cr_ws = QSpinBox(); self.spn_cr_ws.setRange(0, 16); self.spn_cr_ws.valueChanged.connect(self._on_custom_rule_edited)
        self.spn_cr_stack = QSpinBox(); self.spn_cr_stack.setRange(0, 50000); self.spn_cr_stack.setSingleStep(100); self.spn_cr_stack.valueChanged.connect(self._on_custom_rule_edited)
        gl.addWidget(QLabel("iLvl ≥"), 5, 0); gl.addWidget(self.spn_cr_ilvl, 5, 1)
        gl.addWidget(QLabel("Sockets ≥"), 5, 2); gl.addWidget(self.spn_cr_sock, 5, 3)
        gl.addWidget(QLabel("Calidad ≥"), 6, 0); gl.addWidget(self.spn_cr_qual, 6, 1)
        gl.addWidget(QLabel("Waystone T ≥"), 6, 2); gl.addWidget(self.spn_cr_ws, 6, 3)
        gl.addWidget(QLabel("Stack ≥"), 7, 0); gl.addWidget(self.spn_cr_stack, 7, 1)

        gl.addWidget(QLabel("Fuente:"), 7, 2)
        self.spn_cr_font = QSpinBox(); self.spn_cr_font.setRange(18, 45); self.spn_cr_font.setValue(38); self.spn_cr_font.valueChanged.connect(self._on_custom_rule_edited)
        gl.addWidget(self.spn_cr_font, 7, 3)

        gl.addWidget(QLabel("Sonido (0–16):"), 8, 0)
        self.spn_cr_sound = QSpinBox(); self.spn_cr_sound.setRange(0, 16); self.spn_cr_sound.setValue(1); self.spn_cr_sound.valueChanged.connect(self._on_custom_rule_edited)
        gl.addWidget(self.spn_cr_sound, 8, 1)

        gl.addWidget(QLabel("Rayo:"), 8, 2)
        self.cmb_cr_beam = QComboBox()
        for bc in FILTER_BEAM_COLORS:
            self.cmb_cr_beam.addItem(bc or "(Sin rayo)", bc)
        self.cmb_cr_beam.currentIndexChanged.connect(self._on_custom_rule_edited)
        gl.addWidget(self.cmb_cr_beam, 8, 3)

        gl.addWidget(QLabel("Icono:"), 9, 0)
        self.cmb_cr_ico_col = QComboBox()
        self.cmb_cr_ico_col.addItem("(Ninguno)", "")
        for ic in FILTER_ICON_COLORS:
            self.cmb_cr_ico_col.addItem(ic, ic)
        self.cmb_cr_ico_col.currentIndexChanged.connect(self._on_custom_rule_edited)
        gl.addWidget(self.cmb_cr_ico_col, 9, 1)
        self.cmb_cr_ico_shape = QComboBox()
        self.cmb_cr_ico_shape.addItems(FILTER_ICON_SHAPES)
        self.cmb_cr_ico_shape.currentIndexChanged.connect(self._on_custom_rule_edited)
        gl.addWidget(self.cmb_cr_ico_shape, 9, 2, 1, 2)

        gl.addWidget(QLabel("AreaLevel ≥"), 10, 0)
        self.spn_cr_area_min = QSpinBox(); self.spn_cr_area_min.setRange(0, 100); self.spn_cr_area_min.valueChanged.connect(self._on_custom_rule_edited)
        gl.addWidget(self.spn_cr_area_min, 10, 1)
        gl.addWidget(QLabel("AreaLevel ≤"), 10, 2)
        self.spn_cr_area_max = QSpinBox(); self.spn_cr_area_max.setRange(0, 100); self.spn_cr_area_max.valueChanged.connect(self._on_custom_rule_edited)
        gl.addWidget(self.spn_cr_area_max, 10, 3)

        gl.addWidget(QLabel("Unid Tier ≥"), 11, 0)
        self.spn_cr_unid = QSpinBox(); self.spn_cr_unid.setRange(0, 5); self.spn_cr_unid.valueChanged.connect(self._on_custom_rule_edited)
        gl.addWidget(self.spn_cr_unid, 11, 1)
        gl.addWidget(QLabel("Corrupto:"), 11, 2)
        self.cmb_cr_corrupted = QComboBox()
        self.cmb_cr_corrupted.addItem("(Cualquiera)", "")
        self.cmb_cr_corrupted.addItem("No (False)", "False")
        self.cmb_cr_corrupted.addItem("Sí (True)", "True")
        self.cmb_cr_corrupted.currentIndexChanged.connect(self._on_custom_rule_edited)
        gl.addWidget(self.cmb_cr_corrupted, 11, 3)

        col_row = QHBoxLayout()
        self.btn_cr_txt_col = QPushButton("Texto")
        self.btn_cr_brd_col = QPushButton("Borde")
        self.btn_cr_bg_col = QPushButton("Fondo")
        self.btn_cr_txt_col.clicked.connect(lambda: self._pick_cr_color("text_hex"))
        self.btn_cr_brd_col.clicked.connect(lambda: self._pick_cr_color("border_hex"))
        self.btn_cr_bg_col.clicked.connect(lambda: self._pick_cr_color("bg_hex"))
        col_row.addWidget(self.btn_cr_txt_col)
        col_row.addWidget(self.btn_cr_brd_col)
        col_row.addWidget(self.btn_cr_bg_col)
        gl.addLayout(col_row, 12, 0, 1, 4)

        lay.addWidget(grp)
        lay.addStretch(1)
        scroll.setWidget(inner)
        return scroll

    def _refresh_custom_rules_list(self) -> None:
        if not hasattr(self, "lst_custom_rules"):
            return
        self.lst_custom_rules.blockSignals(True)
        self.lst_custom_rules.clear()
        for r in self._filter_cfg.custom_rules:
            flag = "🟢" if r.enabled else "⚪"
            self.lst_custom_rules.addItem(f"{flag} [{r.action}] {r.name}")
        if self._filter_cfg.custom_rules:
            sel = max(0, min(len(self._filter_cfg.custom_rules) - 1, self._selected_custom_rule_idx))
            self._selected_custom_rule_idx = sel
            self.lst_custom_rules.setCurrentRow(sel)
        else:
            self._selected_custom_rule_idx = -1
        self.lst_custom_rules.blockSignals(False)
        self._load_custom_rule_to_editor()

    def _on_custom_rule_selected(self, row: int) -> None:
        self._selected_custom_rule_idx = row
        self._load_custom_rule_to_editor()

    def _load_custom_rule_to_editor(self) -> None:
        if not hasattr(self, "txt_cr_name"):
            return
        idx = self._selected_custom_rule_idx
        if not (0 <= idx < len(self._filter_cfg.custom_rules)):
            return
        r = self._filter_cfg.custom_rules[idx]
        prev_loading = self._loading_filter_ui
        self._loading_filter_ui = True
        try:
            self.chk_cr_enabled.setChecked(r.enabled)
            self.cmb_cr_action.setCurrentText(r.action)
            self.txt_cr_name.setText(r.name)
            ic_i = self.cmb_cr_class.findData(r.item_class)
            self.cmb_cr_class.setCurrentIndex(ic_i if ic_i >= 0 else 0)
            self.txt_cr_bases.setText(", ".join(r.base_types))
            self.cmb_cr_rar_op.setCurrentText(r.rarity_op)
            self.cmb_cr_rar.setCurrentText(r.rarity)
            self.spn_cr_ilvl.setValue(r.min_ilvl)
            self.spn_cr_sock.setValue(r.min_sockets)
            self.spn_cr_qual.setValue(r.min_quality)
            self.spn_cr_ws.setValue(r.min_waystone_tier)
            self.spn_cr_stack.setValue(r.min_stack)
            if hasattr(self, "spn_cr_area_min"):
                self.spn_cr_area_min.setValue(r.min_area_level)
            if hasattr(self, "spn_cr_area_max"):
                self.spn_cr_area_max.setValue(r.max_area_level)
            if hasattr(self, "spn_cr_unid"):
                self.spn_cr_unid.setValue(r.min_unid_tier)
            if hasattr(self, "cmb_cr_corrupted"):
                ci = self.cmb_cr_corrupted.findData(r.corrupted_filter)
                self.cmb_cr_corrupted.setCurrentIndex(ci if ci >= 0 else 0)
            self.spn_cr_font.setValue(r.font_size)
            self.spn_cr_sound.setValue(r.sound_id)
            bi = self.cmb_cr_beam.findData(r.beam_color)
            self.cmb_cr_beam.setCurrentIndex(bi if bi >= 0 else 0)
            parts = r.minimap_icon.split()
            if len(parts) >= 2:
                self.cmb_cr_ico_col.setCurrentIndex(max(0, self.cmb_cr_ico_col.findData(parts[0])))
                self.cmb_cr_ico_shape.setCurrentText(parts[1])
            else:
                self.cmb_cr_ico_col.setCurrentIndex(0)
            self._paint_color_btn(self.btn_cr_txt_col, r.text_hex, "Texto")
            self._paint_color_btn(self.btn_cr_brd_col, r.border_hex, "Borde")
            self._paint_color_btn(self.btn_cr_bg_col, r.bg_hex, "Fondo")
        finally:
            self._loading_filter_ui = prev_loading

    def _paint_color_btn(self, btn: QPushButton, hex_val: str, label: str) -> None:
        if hex_val:
            btn.setText(f"{label} ({hex_val})")
            btn.setStyleSheet(f"border: 2px solid {hex_val}; font-size:10.5px; padding:3px 7px;")
        else:
            btn.setText(f"{label} (auto)")
            btn.setStyleSheet("font-size:10.5px; padding:3px 7px;")

    def _pick_cr_color(self, field_name: str) -> None:
        idx = self._selected_custom_rule_idx
        if not (0 <= idx < len(self._filter_cfg.custom_rules)):
            return
        r = self._filter_cfg.custom_rules[idx]
        cur = getattr(r, field_name, "") or "#ffffff"
        chosen = QColorDialog.getColor(QColor(cur), self, f"Elegir color ({field_name})")
        if not chosen.isValid():
            return
        setattr(r, field_name, chosen.name())
        self._load_custom_rule_to_editor()
        self._save_filter_config_now()
        self._regenerate_filter_preview()

    def _on_custom_rule_edited(self, *_args) -> None:
        if self._loading_filter_ui:
            return
        idx = self._selected_custom_rule_idx
        if not (0 <= idx < len(self._filter_cfg.custom_rules)):
            return
        r = self._filter_cfg.custom_rules[idx]
        r.enabled = self.chk_cr_enabled.isChecked()
        r.action = self.cmb_cr_action.currentText()
        r.name = self.txt_cr_name.text().strip() or "Regla"
        r.item_class = str(self.cmb_cr_class.currentData() or "")
        r.base_types = [x.strip() for x in self.txt_cr_bases.text().split(",") if x.strip()]
        r.rarity_op = self.cmb_cr_rar_op.currentText()
        r.rarity = self.cmb_cr_rar.currentText()
        r.min_ilvl = self.spn_cr_ilvl.value()
        r.min_sockets = self.spn_cr_sock.value()
        r.min_quality = self.spn_cr_qual.value()
        r.min_waystone_tier = self.spn_cr_ws.value()
        r.min_stack = self.spn_cr_stack.value()
        if hasattr(self, "spn_cr_area_min"):
            r.min_area_level = self.spn_cr_area_min.value()
        if hasattr(self, "spn_cr_area_max"):
            r.max_area_level = self.spn_cr_area_max.value()
        if hasattr(self, "spn_cr_unid"):
            r.min_unid_tier = self.spn_cr_unid.value()
        if hasattr(self, "cmb_cr_corrupted"):
            r.corrupted_filter = str(self.cmb_cr_corrupted.currentData() or "")
        r.font_size = self.spn_cr_font.value()
        prev_snd = r.sound_id
        r.sound_id = self.spn_cr_sound.value()
        if r.sound_id != prev_snd and r.sound_id > 0:
            self._schedule_filter_sound_preview(r.sound_id)
        r.beam_color = str(self.cmb_cr_beam.currentData() or "")
        ic = str(self.cmb_cr_ico_col.currentData() or "")
        r.minimap_icon = f"{ic} {self.cmb_cr_ico_shape.currentText()}" if ic else ""
        self.lst_custom_rules.item(idx).setText(f"{'🟢' if r.enabled else '⚪'} [{r.action}] {r.name}")
        self._save_filter_config_now()
        self._regenerate_filter_preview()

    def _add_custom_rule(self) -> None:
        self._filter_cfg.custom_rules.append(
            CustomFilterRule(name=f"Regla {len(self._filter_cfg.custom_rules) + 1}", base_types=["Midnight Dirk"])
        )
        self._selected_custom_rule_idx = len(self._filter_cfg.custom_rules) - 1
        self._refresh_custom_rules_list()
        self._save_filter_config_now()
        self._regenerate_filter_preview()

    def _delete_custom_rule(self) -> None:
        idx = self._selected_custom_rule_idx
        if not (0 <= idx < len(self._filter_cfg.custom_rules)):
            return
        self._filter_cfg.custom_rules.pop(idx)
        self._selected_custom_rule_idx = max(0, idx - 1)
        self._refresh_custom_rules_list()
        self._save_filter_config_now()
        self._regenerate_filter_preview()

    def _move_custom_rule(self, delta: int) -> None:
        idx = self._selected_custom_rule_idx
        new_i = idx + delta
        if not (0 <= idx < len(self._filter_cfg.custom_rules)) or not (0 <= new_i < len(self._filter_cfg.custom_rules)):
            return
        rules = self._filter_cfg.custom_rules
        rules[idx], rules[new_i] = rules[new_i], rules[idx]
        self._selected_custom_rule_idx = new_i
        self._refresh_custom_rules_list()
        self._save_filter_config_now()
        self._regenerate_filter_preview()

    def _build_category_styles_subtab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background:transparent;")
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(8)
        lbl_cat_intro = QLabel("Personaliza colores, tamaño, sonido, rayo e icono de cualquier categoría:")
        lbl_cat_intro.setWordWrap(True)
        lbl_cat_intro.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        lay.addWidget(lbl_cat_intro)
        self.cmb_cat_style = QComboBox()
        self.cmb_cat_style.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_cat_style.setMinimumContentsLength(14)
        for k, lbl in FILTER_CATEGORY_LABELS.items():
            self.cmb_cat_style.addItem(lbl, k)
        self.cmb_cat_style.currentIndexChanged.connect(self._load_selected_category_style)
        lay.addWidget(self.cmb_cat_style)

        grp = QGroupBox("Estilo personalizado")
        gl = QGridLayout(grp)
        self.btn_cat_txt = QPushButton("Texto")
        self.btn_cat_brd = QPushButton("Borde")
        self.btn_cat_bg = QPushButton("Fondo")
        self.btn_cat_txt.clicked.connect(lambda: self._pick_cat_color("text_hex"))
        self.btn_cat_brd.clicked.connect(lambda: self._pick_cat_color("border_hex"))
        self.btn_cat_bg.clicked.connect(lambda: self._pick_cat_color("bg_hex"))
        gl.addWidget(self.btn_cat_txt, 0, 0)
        gl.addWidget(self.btn_cat_brd, 0, 1)
        gl.addWidget(self.btn_cat_bg, 0, 2)

        gl.addWidget(QLabel("Fuente (0=def.):"), 1, 0)
        self.spn_cat_font = QSpinBox(); self.spn_cat_font.setRange(0, 45); self.spn_cat_font.valueChanged.connect(self._save_cat_style_fields)
        gl.addWidget(self.spn_cat_font, 1, 1)
        gl.addWidget(QLabel("Sonido (-1=def.):"), 2, 0)
        self.spn_cat_sound = QSpinBox(); self.spn_cat_sound.setRange(-1, 16); self.spn_cat_sound.setValue(-1); self.spn_cat_sound.valueChanged.connect(self._save_cat_style_fields)
        gl.addWidget(self.spn_cat_sound, 2, 1)
        gl.addWidget(QLabel("Rayo:"), 3, 0)
        self.cmb_cat_beam = QComboBox()
        self.cmb_cat_beam.addItem("(Tema)", None)
        for bc in FILTER_BEAM_COLORS:
            self.cmb_cat_beam.addItem(bc or "(Sin rayo)", bc)
        self.cmb_cat_beam.currentIndexChanged.connect(self._save_cat_style_fields)
        gl.addWidget(self.cmb_cat_beam, 3, 1, 1, 2)

        gl.addWidget(QLabel("Icono mapa:"), 4, 0)
        self.cmb_cat_ico_col = QComboBox()
        self.cmb_cat_ico_col.addItem("(Tema)", None)
        self.cmb_cat_ico_col.addItem("(Sin icono)", "")
        for ic in FILTER_ICON_COLORS:
            self.cmb_cat_ico_col.addItem(ic, ic)
        self.cmb_cat_ico_col.currentIndexChanged.connect(self._save_cat_style_fields)
        gl.addWidget(self.cmb_cat_ico_col, 4, 1)
        self.cmb_cat_ico_shape = QComboBox()
        self.cmb_cat_ico_shape.addItems(FILTER_ICON_SHAPES)
        self.cmb_cat_ico_shape.currentIndexChanged.connect(self._save_cat_style_fields)
        gl.addWidget(self.cmb_cat_ico_shape, 4, 2)
        lay.addWidget(grp)

        brow = QHBoxLayout()
        b_rst1 = QPushButton("↩️ Restaurar categoría")
        b_rst1.clicked.connect(self._reset_current_cat_style)
        b_rst_all = QPushButton("↩️ Restaurar todo el tema")
        b_rst_all.clicked.connect(self._reset_all_cat_styles)
        brow.addWidget(b_rst1)
        brow.addWidget(b_rst_all)
        lay.addLayout(brow)

        grp_ord = QGroupBox("📊 Prioridad de Secciones (orden de arriba hacia abajo)")
        ol = QVBoxLayout(grp_ord)
        ol.setSpacing(5)
        self.lst_section_order = QListWidget()
        self.lst_section_order.setMinimumHeight(185)
        self.lst_section_order.setMaximumHeight(230)
        ol.addWidget(self.lst_section_order)
        orow = QHBoxLayout()
        b_up = QPushButton("⬆️ Subir")
        b_up.setStyleSheet("font-size:10.5px; padding:3px 8px;")
        b_up.clicked.connect(lambda: self._move_section_order(-1))
        b_dn = QPushButton("⬇️ Bajar")
        b_dn.setStyleSheet("font-size:10.5px; padding:3px 8px;")
        b_dn.clicked.connect(lambda: self._move_section_order(1))
        b_rst_ord = QPushButton("↩️ Orden recomendado")
        b_rst_ord.setStyleSheet("font-size:10.5px; padding:3px 8px;")
        b_rst_ord.clicked.connect(self._reset_section_order)
        orow.addWidget(b_up)
        orow.addWidget(b_dn)
        orow.addStretch(1)
        orow.addWidget(b_rst_ord)
        ol.addLayout(orow)
        lay.addWidget(grp_ord)

        lay.addStretch(1)
        scroll.setWidget(page)
        return scroll

    def _refresh_section_order_list(self) -> None:
        if not hasattr(self, "lst_section_order"):
            return
        cur_row = self.lst_section_order.currentRow()
        self.lst_section_order.clear()
        order = _normalize_section_order(self._filter_cfg.section_order)
        self._filter_cfg.section_order = order
        for i, k in enumerate(order, 1):
            self.lst_section_order.addItem(f"{i}. {FILTER_SECTION_LABELS.get(k, k)}")
        if 0 <= cur_row < len(order):
            self.lst_section_order.setCurrentRow(cur_row)
        elif order:
            self.lst_section_order.setCurrentRow(0)

    def _move_section_order(self, delta: int) -> None:
        if not hasattr(self, "lst_section_order"):
            return
        idx = self.lst_section_order.currentRow()
        order = _normalize_section_order(self._filter_cfg.section_order)
        new_i = idx + delta
        if not (0 <= idx < len(order)) or not (0 <= new_i < len(order)):
            return
        order[idx], order[new_i] = order[new_i], order[idx]
        self._filter_cfg.section_order = order
        self._refresh_section_order_list()
        self.lst_section_order.setCurrentRow(new_i)
        self._save_filter_config_now()
        self._regenerate_filter_preview()

    def _reset_section_order(self) -> None:
        self._filter_cfg.section_order = list(FILTER_SECTION_ORDER_DEFAULT)
        self._refresh_section_order_list()
        self._save_filter_config_now()
        self._regenerate_filter_preview()

    def _update_auto_focus_hint(self) -> None:
        if not hasattr(self, "lbl_filter_auto_focus"):
            return
        _wk, w_lbl, _dk, d_lbl = infer_build_focus_summary(self._last_build)
        self.lbl_filter_auto_focus.setText(
            f"Auto detectó de tu build: {w_lbl} · {d_lbl}"
        )
        self._refresh_weapon_base_chips()

    def _effective_filter_weapon_key(self) -> str:
        wf = str(self._filter_cfg.weapon_focus or "auto")
        if wf != "auto":
            return wf
        wk, _w_lbl, _dk, _d_lbl = infer_build_focus_summary(self._last_build)
        return wk

    def _refresh_weapon_base_chips(self, force: bool = False) -> None:
        if not hasattr(self, "_wep_bases_wrap"):
            return
        eff_wep = self._effective_filter_weapon_key()
        options = WEAPON_SELECTABLE_BASES.get(eff_wep, [])
        if not options:
            self._wep_bases_wrap.setVisible(False)
            self._wep_bases_rendered_key = eff_wep
            return
        self._wep_bases_wrap.setVisible(True)
        if force or self._wep_bases_rendered_key != eff_wep:
            _clear_layout(self._wep_bases_grid)
            self._wep_base_checks.clear()
            for i, bname in enumerate(options):
                cb = QCheckBox(bname)
                cb.setStyleSheet("font-size:10px;")
                cb.toggled.connect(self._on_weapon_base_chip_toggled)
                self._wep_base_checks[bname] = cb
                self._wep_bases_grid.addWidget(cb, i // 2, i % 2)
            self._wep_bases_rendered_key = eff_wep
        defaults = WEAPON_TOP_CRAFT_BASES.get(eff_wep, [])
        selected = set(self._filter_cfg.selected_weapon_bases) if self._filter_cfg.selected_weapon_bases else set(defaults)
        prev = self._loading_filter_ui
        self._loading_filter_ui = True
        try:
            for bname, cb in self._wep_base_checks.items():
                cb.setChecked(bname in selected)
        finally:
            self._loading_filter_ui = prev

    def _on_weapon_base_chip_toggled(self, *_args) -> None:
        if self._loading_filter_ui:
            return
        picked = [b for b, cb in self._wep_base_checks.items() if cb.isChecked()]
        self._filter_cfg.selected_weapon_bases = picked
        self._save_filter_config_now()
        self._regenerate_filter_preview()

    def _reset_weapon_base_selection(self) -> None:
        self._filter_cfg.selected_weapon_bases = []
        self._refresh_weapon_base_chips(force=False)
        self._save_filter_config_now()
        self._regenerate_filter_preview()

    def _load_selected_category_style(self, *_args) -> None:
        if not hasattr(self, "cmb_cat_style"):
            return
        cat_k = str(self.cmb_cat_style.currentData() or "tier_s")
        ov = self._filter_cfg.category_overrides.get(cat_k, {})
        theme = FILTER_THEMES.get(self._filter_cfg.color_theme, FILTER_THEMES["poe2_classic"])
        bt, bb, bbg, _beam, _ico = theme[cat_k]
        prev = self._loading_filter_ui
        self._loading_filter_ui = True
        try:
            self._paint_color_btn(self.btn_cat_txt, str(ov.get("text_hex") or ""), f"Texto {_rgba_to_hex(bt)}")
            self._paint_color_btn(self.btn_cat_brd, str(ov.get("border_hex") or ""), f"Borde {_rgba_to_hex(bb)}")
            self._paint_color_btn(self.btn_cat_bg, str(ov.get("bg_hex") or ""), f"Fondo {_rgba_to_hex(bbg)}")
            self.spn_cat_font.setValue(int(ov.get("font_size") or 0))
            self.spn_cat_sound.setValue(int(ov.get("sound_id", -1)))
            if "beam_color" in ov:
                bi = self.cmb_cat_beam.findData(ov["beam_color"])
                self.cmb_cat_beam.setCurrentIndex(bi if bi >= 0 else 0)
            else:
                self.cmb_cat_beam.setCurrentIndex(0)
            if hasattr(self, "cmb_cat_ico_col"):
                if "minimap_icon" in ov:
                    mv = str(ov["minimap_icon"] or "").strip()
                    if not mv:
                        self.cmb_cat_ico_col.setCurrentIndex(1)
                    else:
                        parts = mv.split()
                        ci = self.cmb_cat_ico_col.findData(parts[0])
                        self.cmb_cat_ico_col.setCurrentIndex(ci if ci >= 0 else 0)
                        if len(parts) >= 2:
                            self.cmb_cat_ico_shape.setCurrentText(parts[1])
                else:
                    self.cmb_cat_ico_col.setCurrentIndex(0)
        finally:
            self._loading_filter_ui = prev

    def _pick_cat_color(self, field_name: str) -> None:
        cat_k = str(self.cmb_cat_style.currentData() or "tier_s")
        ov = self._filter_cfg.category_overrides.setdefault(cat_k, {})
        chosen = QColorDialog.getColor(QColor(str(ov.get(field_name) or "#ffd57a")), self, "Elegir color de categoría")
        if not chosen.isValid():
            return
        ov[field_name] = chosen.name()
        self._load_selected_category_style()
        self._save_filter_config_now()
        self._regenerate_filter_preview()

    def _save_cat_style_fields(self, *_args) -> None:
        if self._loading_filter_ui:
            return
        cat_k = str(self.cmb_cat_style.currentData() or "tier_s")
        ov = self._filter_cfg.category_overrides.setdefault(cat_k, {})
        f_v = self.spn_cat_font.value()
        if f_v >= 18:
            ov["font_size"] = f_v
        else:
            ov.pop("font_size", None)
        prev_s_v = ov.get("sound_id", -1)
        s_v = self.spn_cat_sound.value()
        if s_v >= 0:
            ov["sound_id"] = s_v
            if s_v != prev_s_v and s_v > 0:
                self._schedule_filter_sound_preview(s_v)
        else:
            ov.pop("sound_id", None)
        beam_v = self.cmb_cat_beam.currentData()
        if beam_v is not None:
            ov["beam_color"] = beam_v
        else:
            ov.pop("beam_color", None)
        if hasattr(self, "cmb_cat_ico_col"):
            ico_v = self.cmb_cat_ico_col.currentData()
            if ico_v is None:
                ov.pop("minimap_icon", None)
            elif ico_v == "":
                ov["minimap_icon"] = ""
            else:
                ov["minimap_icon"] = f"{ico_v} {self.cmb_cat_ico_shape.currentText()}"
        if not ov:
            self._filter_cfg.category_overrides.pop(cat_k, None)
        self._save_filter_config_now()
        self._regenerate_filter_preview()

    def _reset_current_cat_style(self) -> None:
        cat_k = str(self.cmb_cat_style.currentData() or "tier_s")
        self._filter_cfg.category_overrides.pop(cat_k, None)
        self._load_selected_category_style()
        self._save_filter_config_now()
        self._regenerate_filter_preview()

    def _reset_all_cat_styles(self) -> None:
        self._filter_cfg.category_overrides.clear()
        self._load_selected_category_style()
        self._save_filter_config_now()
        self._regenerate_filter_preview()

    def _build_drop_simulator_subtab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background:transparent;")
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)
        lbl_sim_intro = QLabel("Simula un drop real para comprobar si tu filtro actual lo muestra o lo oculta:")
        lbl_sim_intro.setWordWrap(True)
        lbl_sim_intro.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        lay.addWidget(lbl_sim_intro)
        gl = QGridLayout()
        self.txt_sim_base = QLineEdit("Midnight Dirk")
        self.cmb_sim_class = QComboBox()
        self.cmb_sim_class.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_sim_class.setMinimumContentsLength(10)
        for c in FILTER_ITEM_CLASSES:
            self.cmb_sim_class.addItem(c or "(Auto)", c)
        self.cmb_sim_class.setCurrentIndex(max(0, self.cmb_sim_class.findData("Daggers")))
        self.cmb_sim_rar = QComboBox()
        self.cmb_sim_rar.addItems(["Normal", "Magic", "Rare", "Unique"])
        self.cmb_sim_rar.setCurrentText("Rare")
        self.spn_sim_ilvl = QSpinBox(); self.spn_sim_ilvl.setRange(1, 100); self.spn_sim_ilvl.setValue(78)
        self.spn_sim_area = QSpinBox(); self.spn_sim_area.setRange(1, 100); self.spn_sim_area.setValue(79)
        self.spn_sim_droplvl = QSpinBox(); self.spn_sim_droplvl.setRange(0, 100); self.spn_sim_droplvl.setValue(65)
        self.spn_sim_sock = QSpinBox(); self.spn_sim_sock.setRange(0, 6)
        self.spn_sim_qual = QSpinBox(); self.spn_sim_qual.setRange(0, 30)
        self.spn_sim_ws = QSpinBox(); self.spn_sim_ws.setRange(0, 16)
        self.spn_sim_stack = QSpinBox(); self.spn_sim_stack.setRange(1, 50000); self.spn_sim_stack.setValue(1)
        self.spn_sim_unid = QSpinBox(); self.spn_sim_unid.setRange(0, 5)
        self.spn_sim_gem = QSpinBox(); self.spn_sim_gem.setRange(0, 20)
        self.spn_sim_w = QSpinBox(); self.spn_sim_w.setRange(1, 2); self.spn_sim_w.setValue(1)
        self.spn_sim_h = QSpinBox(); self.spn_sim_h.setRange(1, 4); self.spn_sim_h.setValue(2)
        self.chk_sim_corr = QCheckBox("Corrupto")

        gl.addWidget(QLabel("BaseType:"), 0, 0); gl.addWidget(self.txt_sim_base, 0, 1, 1, 3)
        gl.addWidget(QLabel("Clase:"), 1, 0); gl.addWidget(self.cmb_sim_class, 1, 1)
        gl.addWidget(QLabel("Rareza:"), 1, 2); gl.addWidget(self.cmb_sim_rar, 1, 3)
        gl.addWidget(QLabel("iLvl:"), 2, 0); gl.addWidget(self.spn_sim_ilvl, 2, 1)
        gl.addWidget(QLabel("AreaLevel:"), 2, 2); gl.addWidget(self.spn_sim_area, 2, 3)
        gl.addWidget(QLabel("DropLevel:"), 3, 0); gl.addWidget(self.spn_sim_droplvl, 3, 1)
        gl.addWidget(QLabel("Unid Tier:"), 3, 2); gl.addWidget(self.spn_sim_unid, 3, 3)
        gl.addWidget(QLabel("Sockets:"), 4, 0); gl.addWidget(self.spn_sim_sock, 4, 1)
        gl.addWidget(QLabel("Calidad %:"), 4, 2); gl.addWidget(self.spn_sim_qual, 4, 3)
        gl.addWidget(QLabel("Waystone T:"), 5, 0); gl.addWidget(self.spn_sim_ws, 5, 1)
        gl.addWidget(QLabel("GemLevel:"), 5, 2); gl.addWidget(self.spn_sim_gem, 5, 3)
        gl.addWidget(QLabel("Stack:"), 6, 0); gl.addWidget(self.spn_sim_stack, 6, 1)
        gl.addWidget(self.chk_sim_corr, 6, 2, 1, 2)
        gl.addWidget(QLabel("Ancho (W):"), 7, 0); gl.addWidget(self.spn_sim_w, 7, 1)
        gl.addWidget(QLabel("Alto (H):"), 7, 2); gl.addWidget(self.spn_sim_h, 7, 3)
        lay.addLayout(gl)

        btn_run = QPushButton("🧪 Probar Drop en el Filtro")
        btn_run.setObjectName("PrimaryBtn")
        btn_run.clicked.connect(self._run_drop_simulator)
        lay.addWidget(btn_run)

        self.lbl_sim_result = QLabel("Pulsa 'Probar Drop' para ver el resultado.")
        self.lbl_sim_result.setWordWrap(True)
        self.lbl_sim_result.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_sim_result.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_sim_result.setStyleSheet(
            "background:#0c0d12; border:1px solid #352f24; border-radius:8px; padding:12px; color:#d6cfc2;"
        )
        lay.addWidget(self.lbl_sim_result)
        lay.addStretch(1)
        scroll.setWidget(page)
        return scroll

    def _run_drop_simulator(self) -> None:
        sim = simulate_drop_in_filter(
            self.txt_filter_preview.toPlainText(),
            item_class=str(self.cmb_sim_class.currentData() or ""),
            base_type=self.txt_sim_base.text().strip(),
            rarity=self.cmb_sim_rar.currentText(),
            ilvl=self.spn_sim_ilvl.value(),
            area_level=self.spn_sim_area.value(),
            drop_level=self.spn_sim_droplvl.value(),
            gem_level=self.spn_sim_gem.value(),
            waystone_tier=self.spn_sim_ws.value(),
            stack_size=self.spn_sim_stack.value(),
            sockets=self.spn_sim_sock.value(),
            quality=self.spn_sim_qual.value(),
            unid_tier=self.spn_sim_unid.value(),
            width=self.spn_sim_w.value(),
            height=self.spn_sim_h.value(),
            corrupted=self.chk_sim_corr.isChecked(),
        )
        tr, tg, tb, _ = sim["text_rgb"]
        br, bg_, bb, _ = sim["border_rgb"]
        bgr, bgg, bgb, _ = sim["bg_rgb"]
        badge = "✅ SE MUESTRA" if sim["action"] != "Hide" else "🚫 OCULTO"
        extras = []
        if sim["beam"]:
            extras.append(f"Beam {sim['beam']}")
        if sim["icon"]:
            extras.append(f"Icon {sim['icon']}")
        if sim["sound"]:
            extras.append(f"Sound {sim['sound']}")
        self.lbl_sim_result.setText(
            f"<b style='font-size:13px;color:{'#4ade80' if sim['action'] != 'Hide' else '#f87171'};'>{badge}</b><br>"
            f"<span style='color:#93c5fd;font-size:11px;'>Regla: {_esc(sim['rule_comment'])}</span><br><br>"
            f"<div style='display:inline-block;padding:6px 14px;background:rgb({bgr},{bgg},{bgb});"
            f"border:2px solid rgb({br},{bg_},{bb});color:rgb({tr},{tg},{tb});font-weight:700;font-size:15px;'>"
            f"{_esc(self.txt_sim_base.text().strip() or 'Drop')}</div><br>"
            f"<span style='color:#cfc6b6;font-size:10.5px;'>{' · '.join(extras) or 'Sin efecto/sonido'}</span>"
        )

    def _read_filter_config_from_ui(self) -> None:
        cfg = self._filter_cfg
        cfg.strictness = str(self.cmb_filter_strict.currentData() or "balanced")
        cfg.color_theme = str(self.cmb_filter_theme.currentData() or "poe2_classic")
        if hasattr(self, "cmb_filter_weapon"):
            cfg.weapon_focus = str(self.cmb_filter_weapon.currentData() or "auto")
        if hasattr(self, "cmb_filter_defense"):
            cfg.defense_focus = str(self.cmb_filter_defense.currentData() or "auto")
        cfg.min_craft_ilvl = self.spn_filter_ilvl.value()
        cfg.min_waystone_tier = self.spn_filter_ws.value()
        cfg.min_gold_stack = self.spn_filter_gold.value()
        cfg.min_unid_tier = self.spn_filter_unid.value()
        if hasattr(self, "spn_filter_exc_qual"):
            cfg.min_exceptional_quality = self.spn_filter_exc_qual.value()
        if hasattr(self, "spn_filter_trans_area"):
            cfg.leveling_transition_area = self.spn_filter_trans_area.value()
        cfg.sounds_enabled = self.chk_filter_sounds.isChecked()
        cfg.sound_volume = self.sld_filter_vol.value()
        for fname, cb in self._filter_checks.items():
            setattr(cfg, fname, cb.isChecked())
        cfg.custom_highlight_bases = [x.strip() for x in self.txt_filter_custom_show.text().split(",") if x.strip()]
        cfg.custom_hide_bases = [x.strip() for x in self.txt_filter_custom_hide.text().split(",") if x.strip()]

    def _on_filter_preset_changed(self, _idx: int = 0) -> None:
        if self._loading_filter_ui:
            return
        preset = str(self.cmb_filter_strict.currentData() or "balanced")
        self._filter_cfg.apply_preset(preset)
        self._apply_filter_config_to_ui()
        self._save_filter_config_now()
        self._regenerate_filter_preview()

    def _schedule_filter_sound_preview(self, sound_id: int = 1) -> None:
        if self._loading_filter_ui:
            return
        vol = self.sld_filter_vol.value() if hasattr(self, "sld_filter_vol") else int(self._filter_cfg.sound_volume)
        if not self.chk_filter_sounds.isChecked() or vol <= 0:
            return
        self._pending_filter_sound_id = max(1, min(16, int(sound_id or 1)))
        self._filter_sound_preview_timer.start()

    def _play_pending_filter_sound(self) -> None:
        vol = self.sld_filter_vol.value() if hasattr(self, "sld_filter_vol") else int(self._filter_cfg.sound_volume)
        if vol <= 0 or not self.chk_filter_sounds.isChecked():
            return
        play_sample_sound(vol / 300.0, sound_id=self._pending_filter_sound_id, kind="filter")

    def _play_test_filter_sound(self) -> None:
        vol = self.sld_filter_vol.value() if hasattr(self, "sld_filter_vol") else int(self._filter_cfg.sound_volume)
        if vol <= 0:
            self.lbl_filter_status.setText("🔇 Volumen en 0/300 (silencio).")
            return
        play_sample_sound(vol / 300.0, sound_id=1, kind="filter")

    def _on_filter_sounds_toggled(self, checked: bool) -> None:
        if self._loading_filter_ui:
            return
        self._on_filter_control_changed()
        if checked and self.sld_filter_vol.value() > 0:
            self._schedule_filter_sound_preview(sound_id=1)

    def _on_filter_vol_changed(self, value: int) -> None:
        if hasattr(self, "lbl_filter_vol"):
            self.lbl_filter_vol.setText(f"{value}/300" if value > 0 else "Silencio")
        if self._loading_filter_ui:
            return
        self._on_filter_control_changed()
        if value > 0 and self.chk_filter_sounds.isChecked():
            self._schedule_filter_sound_preview(sound_id=1)

    def _schedule_filter_save_and_preview(self) -> None:
        if hasattr(self, "_filter_save_timer"):
            self._filter_save_timer.start()
        else:
            self._flush_filter_preview_and_save()

    def _save_filter_config_now(self) -> None:
        save_filter_config(self._filter_cfg.to_dict(), character_name=self._active_filter_char)

    def _flush_filter_preview_and_save(self) -> None:
        self._save_filter_config_now()
        self._regenerate_filter_preview()

    def flush_pending_filter_save(self) -> None:
        if hasattr(self, "_filter_save_timer") and self._filter_save_timer.isActive():
            self._filter_save_timer.stop()
            save_filter_config(self._filter_cfg.to_dict(), character_name=self._active_filter_char)

    def _on_filter_control_changed(self, *_args) -> None:
        if self._loading_filter_ui:
            return
        self._read_filter_config_from_ui()
        if hasattr(self, "_load_selected_category_style"):
            self._load_selected_category_style()
        self._schedule_filter_save_and_preview()

    def _filter_check_all(self) -> None:
        self._loading_filter_ui = True
        try:
            for fname, cb in self._filter_checks.items():
                val = fname not in ("hide_normal_magic_junk", "hide_low_runes_endgame")
                cb.setChecked(val)
                setattr(self._filter_cfg, fname, val)
        finally:
            self._loading_filter_ui = False
        self._save_filter_config_now()
        self._regenerate_filter_preview()

    def _import_extra_filter_rules(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Importar reglas extra desde otro .filter", str(detect_poe2_filter_dir()), "PoE 2 Filter (*.filter);;Todos (*.*)"
        )
        if not path:
            return
        try:
            raw = Path(path).read_text(encoding="utf-8", errors="ignore")
            raw, cleaned_notes = sanitize_legacy_poe2_filter_text(raw)
            ok, warns, cnt = validate_poe2_filter_text(raw)
            self._filter_cfg.extra_raw_rules = raw.strip()[:25000]
            self._save_filter_config_now()
            self._regenerate_filter_preview()
            clean_msg = f" (Limpiado: {', '.join(cleaned_notes)})" if cleaned_notes else ""
            self.lbl_filter_status.setText(
                f"✅ Importadas {cnt} reglas desde <code>{_esc(Path(path).name)}</code>"
                + clean_msg
                + (f" ({len(warns)} avisos)." if not ok else ".")
            )
        except OSError as exc:
            QMessageBox.warning(self, "Importar .filter", f"No se pudo leer el archivo:\n{exc}")

    def _clear_extra_filter_rules(self) -> None:
        self._filter_cfg.extra_raw_rules = ""
        self._save_filter_config_now()
        self._regenerate_filter_preview()
        self.lbl_filter_status.setText("🗑️ Reglas extra eliminadas.")

    def _regenerate_filter_preview(self) -> None:
        self._update_auto_focus_hint()
        txt = generate_poe2_loot_filter(self._last_build, config=self._filter_cfg)
        self.txt_filter_preview.setPlainText(txt)
        ok, warns, count = validate_poe2_filter_text(txt)
        if ok:
            self.lbl_filter_validation.setText(
                f"✅ Sintaxis PoE 2 válida · <b>{count}</b> reglas activas"
                + (f" · <span style='color:#93c5fd;'>Extras importados</span>" if self._filter_cfg.extra_raw_rules.strip() else "")
            )
            self.lbl_filter_validation.setStyleSheet("color:#6ee7b7; font-size:11px; font-weight:700;")
        else:
            self.lbl_filter_validation.setText(
                f"⚠️ {len(warns)} aviso(s) de sintaxis ({count} reglas): {_esc(warns[0])}"
            )
            self.lbl_filter_validation.setStyleSheet("color:#fbbf24; font-size:11px; font-weight:700;")
        self._render_visual_filter_samples()

    def _render_visual_filter_samples(self) -> None:
        if not hasattr(self, "filter_vis_lay"):
            return
        _clear_layout(self.filter_vis_lay)
        samples = get_filter_preview_samples(self._filter_cfg, self._last_build)
        for sp in samples:
            row = QHBoxLayout()
            row.setSpacing(8)
            cat = QLabel(f"<span style='color:#9e9688;font-size:10.5px;'>{_esc(sp['category'])}</span>")
            cat.setFixedWidth(122)
            cat.setStyleSheet("border: none; background: transparent;")
            cat.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(cat)

            plate = QFrame()
            if sp["visible"]:
                tr, tg, tb, ta = sp["text_rgb"]
                br, bg_, bb, ba = sp["border_rgb"]
                bgr, bgg, bgb, bga = sp["bg_rgb"]
                fpx = max(11, min(19, int(round(sp["font_size"] * 0.42))))
                plate.setStyleSheet(
                    f".QFrame {{ background: rgba({bgr},{bgg},{bgb},{bga}); "
                    f"border: 1.5px solid rgba({br},{bg_},{bb},{ba}); border-radius: 3px; }}"
                )
                pl = QHBoxLayout(plate)
                pl.setContentsMargins(10, 4, 10, 4)
                pl.setSpacing(6)
                txt_lbl = QLabel(sp["label"])
                txt_lbl.setStyleSheet(
                    f"color: rgba({tr},{tg},{tb},{ta}); font-size:{fpx}px; font-weight:700; border:none; background:transparent;"
                )
                pl.addWidget(txt_lbl)
                row.addWidget(plate)

                if sp["beam"]:
                    ml = QLabel(f"<span style='color:#cfc6b6;font-size:10px;'>Beam {_esc(sp['beam'])}</span>")
                    ml.setStyleSheet("border: none; background: transparent;")
                    row.addWidget(ml)
                if sp["sound"]:
                    sid = int(sp.get("sound_id", 1) or 1)
                    btn_snd = QPushButton("🔊")
                    btn_snd.setFixedSize(26, 22)
                    btn_snd.setToolTip(f"Escuchar alerta de ejemplo (Sound {sid})")
                    btn_snd.setStyleSheet("font-size:10.5px; padding:0px;")
                    btn_snd.clicked.connect(
                        lambda _=False, s_id=sid: play_sample_sound(
                            max(0.0, self._filter_cfg.sound_volume / 300.0),
                            sound_id=s_id,
                            kind="filter",
                        )
                    )
                    row.addWidget(btn_snd)
            else:
                plate.setStyleSheet(
                    ".QFrame { background: rgba(18,18,22,140); border: 1px dashed #3b3740; border-radius: 3px; }"
                )
                pl = QHBoxLayout(plate)
                pl.setContentsMargins(10, 3, 10, 3)
                txt_lbl = QLabel(f"<s style='color:#6b7280;'>{_esc(sp['label'])}</s> <span style='color:#ef4444;font-size:10px;'>[OCULTO]</span>")
                txt_lbl.setStyleSheet("border:none; background:transparent; font-size:11px;")
                pl.addWidget(txt_lbl)
                row.addWidget(plate)
            row.addStretch(1)
            self.filter_vis_lay.addLayout(row)
        self.filter_vis_lay.addStretch(1)

    def _default_filter_path(self) -> Path:
        target_dir = detect_poe2_filter_dir()
        bname = (self._last_build.title if self._last_build else "Build")[:24]
        safe = "".join(c for c in bname if c.isalnum() or c in ("-", "_")).strip() or "Build"
        return target_dir / f"PoE2Companion_{safe}.filter"

    def _confirm_filter_valid(self, filter_text: str) -> bool:
        ok, warns, _cnt = validate_poe2_filter_text(filter_text)
        if ok:
            return True
        sample = "\n".join(f"• {w}" for w in warns[:3])
        if len(warns) > 3:
            sample += f"\n• ... y {len(warns) - 3} aviso(s) más."
        ans = QMessageBox.question(
            self,
            "Avisos de sintaxis del filtro",
            f"El filtro tiene avisos que podrían impedir que PoE 2 lo cargue:\n\n{sample}\n\n¿Guardar igualmente?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return ans == QMessageBox.StandardButton.Yes

    def _install_filter_one_click(self) -> None:
        self.flush_pending_filter_save()
        self._regenerate_filter_preview()
        txt = self.txt_filter_preview.toPlainText()
        if not self._confirm_filter_valid(txt):
            return
        dest = self._default_filter_path()
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(txt, encoding="utf-8")
            self.lbl_filter_status.setText(
                f"✅ <b>Instalado en PoE 2:</b> <code>{_esc(str(dest))}</code> — En PoE 2: Opciones → Juego → Recargar filtro."
            )
        except OSError as exc:
            QMessageBox.warning(self, "Instalar filtro", f"No se pudo guardar en {dest}:\n{exc}")

    def _open_poe2_filter_dir(self) -> None:
        d = detect_poe2_filter_dir()
        d.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(d))
        except Exception:
            self.lbl_filter_status.setText(f"Carpeta: <code>{_esc(str(d))}</code>")

    def _copy_filter_text(self) -> None:
        self.flush_pending_filter_save()
        self._regenerate_filter_preview()
        if QApplication.instance():
            QApplication.clipboard().setText(self.txt_filter_preview.toPlainText())
        self.lbl_filter_status.setText("✅ Filtro copiado al portapapeles.")

    def _save_filter_file(self) -> None:
        self.flush_pending_filter_save()
        self._regenerate_filter_preview()
        txt = self.txt_filter_preview.toPlainText()
        if not self._confirm_filter_valid(txt):
            return
        default_path = self._default_filter_path()
        default_path.parent.mkdir(parents=True, exist_ok=True)
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Guardar filtro de loot para Path of Exile 2",
            str(default_path),
            "PoE 2 Loot Filter (*.filter)",
        )
        if not path:
            return
        Path(path).write_text(txt, encoding="utf-8")
        self.lbl_filter_status.setText(f"✅ Guardado en: <code>{_esc(path)}</code> (actívalo en Opciones → Juego en PoE 2).")
