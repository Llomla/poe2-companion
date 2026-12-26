"""Pestaña Guía de Build (3 columnas) y controles de etapa/campaña."""
from __future__ import annotations
import ctypes
import hashlib
import json
import os
import re
import sys
import tempfile
import threading
import time
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Optional
from PySide6.QtCore import QObject, QPoint, QProcess, QRect, QSize, QStringListModel, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QCursor, QGuiApplication, QIcon, QKeySequence, QMouseEvent, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QCompleter,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QSplitter,
    QStyle,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)
from .campaign_data import CAMPAIGN_ZONE_TIPS, find_pending_campaign_bonuses_for_zone, get_zone_tip
from .gear_advisor import get_gear_check_advice
from .hotkeys import (
    EQUIP_KEY_OPTIONS,
    FULL_APP_KEY_OPTIONS,
    HOTKEY_ID_CLICK_THROUGH,
    HOTKEY_ID_EQUIP_REGISTER,
    HOTKEY_ID_PRICE_CHECK,
    HOTKEY_ID_TOGGLE_FULL_APP,
    HOTKEY_ID_TOGGLE_OVERLAY,
    PALETTE_KEY_OPTIONS,
    PRICE_CHECK_KEY_OPTIONS,
    WinHotkeyFilter,
    focus_poe2_window,
    force_window_topmost,
    format_hotkey_conflict_status,
    get_foreground_window_title,
    is_poe2_foreground,
    send_ctrl_c_to_active_window,
)
from .icon_manager import IconManager, clean_candidate_names
from .item_evaluator import (
    EQUIPMENT_SLOT_LABELS,
    DetailedItem,
    ItemEvaluationReport,
    detect_high_value_mods,
    equip_item_in_character_slot,
    format_build_damage_types,
    infer_build_damage_types,
    infer_equipment_slot_family,
    evaluate_item_across_builds,
    make_item_fingerprint,
    parse_detailed_clipboard_item,
    parse_ocr_tooltip_item,
    reevaluate_character_equipped_items,
    score_item_for_build,
    serialize_equipped_item,
    detailed_item_from_serialized,
)
from .log_watcher import (
    ClientLogTailer,
    LogEvent,
    filter_unallocated_passives,
    scan_recent_history,
    scan_log_for_passive_allocations,
)
from .progression_advisor import (
    compute_app_health_items,
    get_level_up_milestone_toast,
    get_next_level_alerts,
)
from .mobalytics_importer import (
    build_from_webview_capture,
    canonical_ascendancy_name,
    export_pob2_code,
    looks_like_pob_code,
    parse_pob2_code,
    parse_clipboard_build,
    summarize_capture_quality,
)
from .models import BuildGuide, BuildStage, CharacterState, SkillGroup
from .sound_fx import play_sample_sound
from .storage import (
    DATA_DIR,
    ensure_data_dir,
    export_personal_backup_zip,
    import_personal_backup_zip,
    load_builds,
    load_characters,
    load_session_history,
    load_settings,
    save_builds,
    save_characters,
    save_session_history,
    save_settings,
)
from .tooltip_ocr_watcher import PassiveTooltipOcrWatcher
from .runtime_checks import (
    WEBVIEW2_DOWNLOAD_URL,
    check_webview2_runtime,
    format_runtime_checks_report,
    run_runtime_checks,
)
from .trade_api import (
    Poe2TradeClient,
    SpecialMarketItem,
    TradeSearchResult,
    UniqueCatalogItem,
    parse_poe2_clipboard_item,
    parse_special_or_misc_clipboard_item,
)
from .tree_data import PassiveTreeGraph
from .ui_bridges import CatalogLoaderBridge, MarketSearchBridge, WatchlistBatchBridge
from .ui_common_widgets import (
    CampaignChecklistDialog,
    _ClickablePassiveCard,
    make_metric_card as _make_metric_card,
)
from .ui_overlay import (
    InGameOverlayWindow,
    PriceCheckToastPopup,
    TradeWhisperPopup,
    UpgradeAlertPopup,
    snap_rect_to_screen_edges,
)
from .ui_text_utils import (
    _clear_layout,
    _find_matching_quest_choice_for_zone,
    _html,
    _is_poe2_process_running,
    _split_title_and_subtitle,
    decode_skill_line,
    encode_skill_group,
)
from .loot_filter_gen import decode_portable_build_code, detect_poe2_filter_dir, encode_portable_build_code
from .phase_progress import PhaseProgressReport, compute_phase_progress, normalize_gem_key
from .session_tracker import SessionTracker, is_town_or_hideout
from .uniques_db import format_drop_short, format_drop_tooltip, get_unique_db
from .ui_build_paperdoll import BuildGearPaperdollWidget
from .ui_character_hub import CharacterHubWidget
from .ui_crafting_tab import CraftingSimulatorWidget
from .ui_ingame_widgets import (
    CommandPaletteDialog,
    InAppSnackbar,
    PhaseToastPopup,
    QuickSetupWizardDialog,
    WaystoneAlertPopup,
)
from .ingame_tools import PaletteEntry, analyze_clipboard_waystone, is_waystone_clipboard_text
from .ui_tree_viewer import PassiveTreeViewerWidget
TAB_GUIDE = 0
TAB_TREE = 1
TAB_MARKET = 2
TAB_CRAFTING = 3
TAB_CHARACTER = 4
TAB_BUILDS = 5
TAB_SETTINGS = 6


class DashboardTabMixin:
    """Pestaña Guía de Build (3 columnas) y controles de etapa/campaña."""

    def _create_dashboard_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)

        # Búsqueda global (F): encuentra gemas, nodos, únicos o notas en la build activa.
        search_row = QHBoxLayout()
        self.txt_global_search = QLineEdit()
        self.txt_global_search.setPlaceholderText("Buscar en la build activa: gema, nodo, único, nota...")
        self.txt_global_search.returnPressed.connect(self._run_global_build_search)
        search_row.addWidget(self.txt_global_search, 1)
        btn_gs = QPushButton("Buscar")
        btn_gs.clicked.connect(self._run_global_build_search)
        search_row.addWidget(btn_gs)
        lay.addLayout(search_row)

        # Franja compacta de estado rápido / salud de la app
        self.health_strip_frame = QFrame()
        self.health_strip_frame.setObjectName("Card")
        hs_outer = QHBoxLayout(self.health_strip_frame)
        hs_outer.setContentsMargins(10, 5, 10, 5)
        hs_outer.setSpacing(6)
        self.health_strip_lay = QHBoxLayout()
        self.health_strip_lay.setSpacing(6)
        hs_outer.addLayout(self.health_strip_lay, 1)
        btn_open_wiz = QPushButton("🚀 Asistente")
        btn_open_wiz.setStyleSheet("font-size:10.5px; padding:2px 8px;")
        btn_open_wiz.clicked.connect(self._open_quick_setup_wizard)
        hs_outer.addWidget(btn_open_wiz)
        lay.addWidget(self.health_strip_frame)

        # 1. Alerta condicional de Bono Permanente (oculta cuando la zona no tiene premio pendiente = cero ruido)
        self.zone_bonus_banner = QFrame()
        self.zone_bonus_banner.setObjectName("ZoneBonusBanner")
        zb_lay = QHBoxLayout(self.zone_bonus_banner)
        zb_lay.setContentsMargins(14, 9, 14, 9)
        zb_lay.setSpacing(12)

        self.lbl_dash_bonus = QLabel("")
        self.lbl_dash_bonus.setWordWrap(True)
        self.lbl_dash_bonus.setTextFormat(Qt.TextFormat.RichText)
        zb_lay.addWidget(self.lbl_dash_bonus, 1)

        self.btn_dash_mark_bonus = QPushButton("✓ Ya lo reclamé")
        self.btn_dash_mark_bonus.setObjectName("SuccessBtn")
        self.btn_dash_mark_bonus.clicked.connect(self._mark_current_zone_from_dash)
        zb_lay.addWidget(self.btn_dash_mark_bonus)
        self.zone_bonus_banner.hide()
        lay.addWidget(self.zone_bonus_banner)

        # 1b. Resumen ejecutivo: el jugador ve "qué hacer ahora" sin abrir ninguna pestaña.
        self.quick_card = QFrame()
        self.quick_card.setObjectName("QuickSummaryCard")
        q_lay = QVBoxLayout(self.quick_card)
        q_lay.setContentsMargins(14, 9, 14, 9)
        q_lay.setSpacing(7)

        q_hdr = QHBoxLayout()
        q_hdr.addWidget(QLabel("<b style='color:#ffd98a;font-size:13px;'>⚡ TU BUILD EN 30 SEGUNDOS</b>"))
        q_hdr.addStretch(1)
        q_hint = QLabel("Lo imprescindible para seguir jugando · elige una pestaña abajo para profundizar")
        q_hint.setStyleSheet("color: #9c9488; font-size: 11px;")
        q_hdr.addWidget(q_hint)
        q_lay.addLayout(q_hdr)

        q_grid = QGridLayout()
        q_grid.setHorizontalSpacing(10)
        q_grid.setVerticalSpacing(6)
        self.lbl_quick_now = QLabel("🎯 <b>Ahora:</b> —")
        self.lbl_quick_combo = QLabel("🔥 <b>Combo:</b> —")
        self.lbl_quick_gems = QLabel("💎 <b>Gemas:</b> —")
        self.lbl_quick_gear = QLabel("🛡️ <b>Equipo:</b> —")
        for qlbl in (self.lbl_quick_now, self.lbl_quick_combo, self.lbl_quick_gems, self.lbl_quick_gear):
            qlbl.setObjectName("QuickBlock")
            qlbl.setTextFormat(Qt.TextFormat.RichText)
            qlbl.setWordWrap(True)
        q_grid.addWidget(self.lbl_quick_now, 0, 0)
        q_grid.addWidget(self.lbl_quick_combo, 0, 1)
        q_grid.addWidget(self.lbl_quick_gems, 1, 0)
        q_grid.addWidget(self.lbl_quick_gear, 1, 1)
        q_lay.addLayout(q_grid)
        lay.addWidget(self.quick_card)

        # 2. Línea de Tiempo Visual de Etapas (Píldoras clicables + botón Checklist Campaña)
        timeline_bar = QFrame()
        timeline_bar.setObjectName("Card")
        tb_lay = QHBoxLayout(timeline_bar)
        tb_lay.setContentsMargins(12, 8, 12, 8)
        tb_lay.setSpacing(8)

        lbl_et = QLabel("<b style='color:#d6c7ab;font-size:12px;'>ETAPA:</b>")
        tb_lay.addWidget(lbl_et)

        self.stage_pills_wrap = QWidget()
        self.stage_pills_lay = QHBoxLayout(self.stage_pills_wrap)
        self.stage_pills_lay.setContentsMargins(0, 0, 0, 0)
        self.stage_pills_lay.setSpacing(6)
        tb_lay.addWidget(self.stage_pills_wrap, 1)

        self.btn_auto_stage = QPushButton("🔄 Auto por Nivel")
        self.btn_auto_stage.setCheckable(True)
        self.btn_auto_stage.setToolTip("Seleccionar automáticamente la etapa que corresponde a tu nivel actual")
        self.btn_auto_stage.clicked.connect(self._reset_stage_auto)
        tb_lay.addWidget(self.btn_auto_stage)

        self.btn_all_bonuses = QPushButton(f"📜 Campaña (0/{len(CAMPAIGN_ZONE_TIPS)})")
        self.btn_all_bonuses.setToolTip(
            f"Checklist de los {len(CAMPAIGN_ZONE_TIPS)} bonos permanentes de campaña "
            "(puntos pasivos, spirit, resistencias y utilidad)"
        )
        self.btn_all_bonuses.clicked.connect(self._open_campaign_checklist)
        tb_lay.addWidget(self.btn_all_bonuses)

        lay.addWidget(timeline_bar)

        self.guide_tabs = QTabWidget()
        self.guide_tabs.setObjectName("GuideTabs")
        self.guide_tabs.setToolTip("Cada pestaña responde a una necesidad distinta: árbol, gemas, equipo, combos, decisiones o mecánicas.")

        def _make_section_tab(
            title: str,
            subtitle: str,
            container: QWidget,
            color: str,
            action_button: Optional[QPushButton] = None,
        ) -> QWidget:
            """Envuelve una sección con título, propósito y scroll propio."""
            tab = QWidget()
            tab_lay = QVBoxLayout(tab)
            tab_lay.setContentsMargins(12, 10, 12, 10)
            tab_lay.setSpacing(7)
            hdr = QLabel(
                f"<b style='color:{color};font-size:13px;'>{title}</b>"
                f"<br><span style='color:#a9a192;font-size:11px;'>{subtitle}</span>"
            )
            hdr.setTextFormat(Qt.TextFormat.RichText)
            hdr.setWordWrap(True)
            tab_lay.addWidget(hdr)
            if action_button is not None:
                action_row = QHBoxLayout()
                action_row.addStretch(1)
                action_row.addWidget(action_button)
                tab_lay.addLayout(action_row)
            scr = QScrollArea()
            scr.setWidgetResizable(True)
            scr.setFrameShape(QFrame.Shape.NoFrame)
            scr.setStyleSheet("background: transparent;")
            scr.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scr.setWidget(container)
            tab_lay.addWidget(scr, 1)
            return tab

        # --- PESTAÑA: QUÉ SUBIR EN EL ÁRBOL ---
        self.passives_cards_container = QWidget()
        self.passives_cards_lay = QVBoxLayout(self.passives_cards_container)
        self.passives_cards_lay.setContentsMargins(0, 0, 4, 0)
        self.passives_cards_lay.setSpacing(6)
        btn_goto_tree = QPushButton("🗺️ Abrir Mapa 1:1")
        btn_goto_tree.setObjectName("PrimaryBtn")
        btn_goto_tree.clicked.connect(lambda: self.tabs.setCurrentIndex(TAB_TREE))
        self.guide_tabs.addTab(
            _make_section_tab(
                "🧭 Árbol de Pasivas",
                "Los próximos nodos exactos y las metas de esta etapa. Clic en un nodo para verlo en el mapa 1:1.",
                self.passives_cards_container,
                "#ffd98a",
                btn_goto_tree,
            ),
            "🧭 Árbol",
        )

        # --- PESTAÑA: GEMAS Y SOPORTES ---
        self.skills_cards_container = QWidget()
        self.skills_cards_lay = QVBoxLayout(self.skills_cards_container)
        self.skills_cards_lay.setContentsMargins(0, 0, 4, 0)
        self.skills_cards_lay.setSpacing(8)
        self.guide_tabs.addTab(
            _make_section_tab(
                "💎 Gemas y Soportes",
                "Qué habilidad usar y con qué soportes. Las alternativas aparecen en el tooltip de cada gema.",
                self.skills_cards_container,
                "#7ee0ec",
            ),
            "💎 Gemas",
        )

        # --- PESTAÑA: EQUIPO Y ÚNICOS ---
        self.gear_cards_container = QWidget()
        self.gear_cards_lay = QVBoxLayout(self.gear_cards_container)
        self.gear_cards_lay.setContentsMargins(0, 0, 4, 0)
        self.gear_cards_lay.setSpacing(7)
        self.build_paperdoll = BuildGearPaperdollWidget(
            icon_mgr=self.icon_mgr,
            compact=False,
            show_stage_bar=True,
            on_select_stage=self._select_stage_by_id,
            on_search_slot=self._search_recommended_slot_in_market,
            on_open_slot_in_forge=self._open_forge_from_paperdoll,
            on_craft_perfect_slot=self._open_slot_in_perfect_crafter,
            on_paste_my_slot=lambda sk: self._register_clipboard_as_equipped(
                preferred_slot_key=sk, from_paperdoll=True
            ),
            on_open_unique_guide=self._open_unique_hunting_guide,
        )
        gear_tab_wrap = QWidget()
        gtw_lay = QVBoxLayout(gear_tab_wrap)
        gtw_lay.setContentsMargins(0, 0, 0, 0)
        gtw_lay.setSpacing(10)
        gtw_lay.addWidget(self.build_paperdoll)
        gtw_lay.addWidget(self.gear_cards_container)
        btn_goto_mkt = QPushButton("💰 Ir al Tasador F9")
        btn_goto_mkt.clicked.connect(lambda: self.tabs.setCurrentIndex(TAB_MARKET))
        self.guide_tabs.addTab(
            _make_section_tab(
                "🛡️ Equipo y Únicos",
                "Qué stats priorizar y qué únicos buscar. Clic en un único para tasarlo por atributos en el mercado.",
                gear_tab_wrap,
                "#ffad66",
                btn_goto_mkt,
            ),
            "🛡️ Equipo",
        )

        # --- PESTAÑA: CÓMO SE JUEGA ---
        self.combo_cards_wrap = QWidget()
        self.combo_cards_lay = QVBoxLayout(self.combo_cards_wrap)
        self.combo_cards_lay.setContentsMargins(0, 0, 4, 0)
        self.combo_cards_lay.setSpacing(8)
        self.guide_tabs.addTab(
            _make_section_tab(
                "🔥 Cómo se Juega",
                "Rotación y combos, paso a paso. Úsala cuando ya tienes las gemas y quieres maximizar el daño.",
                self.combo_cards_wrap,
                "#fbbf24",
            ),
            "🔥 Cómo jugar",
        )

        # --- PESTAÑA: DECISIONES PERMANENTES ---
        self.quests_cards_wrap = QWidget()
        self.quests_cards_lay = QVBoxLayout(self.quests_cards_wrap)
        self.quests_cards_lay.setContentsMargins(0, 0, 4, 0)
        self.quests_cards_lay.setSpacing(8)
        self.guide_tabs.addTab(
            _make_section_tab(
                "🏆 Decisiones Permanentes",
                "Qué elegir en recompensas de campaña y en qué orden coger los puntos de ascendencia.",
                self.quests_cards_wrap,
                "#86efac",
            ),
            "🏆 Decisiones",
        )

        # --- PESTAÑA: MECÁNICAS Y NOTAS ---
        self.mechs_cards_wrap = QWidget()
        self.mechs_cards_lay = QVBoxLayout(self.mechs_cards_wrap)
        self.mechs_cards_lay.setContentsMargins(0, 0, 4, 0)
        self.mechs_cards_lay.setSpacing(8)
        self.guide_tabs.addTab(
            _make_section_tab(
                "🧠 Mecánicas Clave",
                "El funcionamiento interno de la build y las notas completas. Para cuando quieres entender el porqué.",
                self.mechs_cards_wrap,
                "#93c5fd",
            ),
            "🧠 Mecánicas",
        )

        # --- PESTAÑA: QUÉ RECOGER / LOOT ACCIONABLE ---
        self.loot_cards_wrap = QWidget()
        self.loot_cards_lay = QVBoxLayout(self.loot_cards_wrap)
        self.loot_cards_lay.setContentsMargins(0, 0, 4, 0)
        self.loot_cards_lay.setSpacing(7)
        self.guide_tabs.addTab(
            _make_section_tab(
                "🎒 Qué Recoger",
                "Bases, únicos y atributos que le sirven a TU build en esta etapa. Texto local, sin automatizar el juego.",
                self.loot_cards_wrap,
                "#a7f3d0",
            ),
            "🎒 Recoger",
        )

        lay.addWidget(self.guide_tabs, 1)
        return page


    def _populate_dashboard(
        self,
        char: CharacterState,
        build: Optional[BuildGuide],
        stage: Optional[BuildStage],
        zone_tip,
        next_tree_steps: list[str],
        gear_advice: str,
        zone_quest_choice: str = "",
    ) -> None:
        # 1. Bono Permanente de Zona (solo aparece cuando hay algo que reclamar en la zona actual)
        total_tips = len(CAMPAIGN_ZONE_TIPS)
        done_low = {x.lower() for x in char.completed_bonuses}
        done_count = sum(1 for k in CAMPAIGN_ZONE_TIPS.values() if k.zone_name.lower() in done_low)
        self.btn_all_bonuses.setText(f"📜 Bonos Campaña ({done_count}/{total_tips})")

        if zone_tip and zone_tip.zone_name.lower() not in done_low:
            choice_extra = (
                f"<br><b style='color:#fde047;'>👉 QUÉ ELEGIR EN TU BUILD: {_html(zone_quest_choice)}</b>"
                if zone_quest_choice
                else ""
            )
            self.lbl_dash_bonus.setText(
                f"<b style='color:#9be98c;font-size:13px;'>🌟 ¡RECOMPENSA PERMANENTE EN {_html(zone_tip.zone_name.upper())}!</b><br>"
                f"<b style='color:#fff7d6;'>{_html(zone_tip.reward_summary)}</b> — "
                f"<span style='color:#d6ecd0;'>{_html(zone_tip.how_to_get)}</span>{choice_extra}"
            )
            self.zone_bonus_banner.show()
        else:
            self.zone_bonus_banner.hide()

        # 2. Píldoras de Línea de Tiempo de Etapas
        _clear_layout(self.stage_pills_lay)
        _clear_layout(self.passives_cards_lay)
        _clear_layout(self.skills_cards_lay)
        _clear_layout(self.gear_cards_lay)
        if hasattr(self, "loot_cards_lay"):
            _clear_layout(self.loot_cards_lay)
        _clear_layout(self.combo_cards_lay)
        _clear_layout(self.quests_cards_lay)
        _clear_layout(self.mechs_cards_lay)

        if not build or not stage:
            self.stage_pills_lay.addWidget(QLabel("<i>Importa o selecciona una build en '📚 Mis Builds'</i>"))
            self.btn_auto_stage.setChecked(True)
            self.lbl_quick_now.setText("🎯 <b>Ahora:</b> —")
            self.lbl_quick_combo.setText("🔥 <b>Combo:</b> —")
            self.lbl_quick_gems.setText("💎 <b>Gemas:</b> —")
            self.lbl_quick_gear.setText("🛡️ <b>Equipo:</b> —")
            return

        self.btn_auto_stage.blockSignals(True)
        self.btn_auto_stage.setChecked(build.active_stage_override is None)
        self.btn_auto_stage.blockSignals(False)

        # Resumen siempre visible: cuatro respuestas rápidas antes de abrir ninguna pestaña.
        if next_tree_steps:
            now_step = re.sub(r"^\d+\.\s*", "", next_tree_steps[0]).replace("⭐", "").strip()
            now_html = f"<b>{_html(now_step)}</b>"
        elif stage.passives:
            now_html = "<b>Árbol al día</b> en esta etapa"
        else:
            now_html = "<i>Sin pasivas importadas</i>"
        first_combo = (
            build.combo_rotation[0]
            if build.combo_rotation
            else (f"Usa {stage.skills[0].main_skill}" if stage.skills else "Revisa la pestaña 🔥 Cómo jugar")
        )
        main_gems = ", ".join(
            re.sub(r"\s*[|/].*$", "", sg.main_skill).strip() for sg in stage.skills[:2]
        ) or "Sin gemas en esta etapa"
        first_gear = (
            gear_advice.split("  •  ")[0]
            if gear_advice
            else (stage.gear_notes[0] if stage.gear_notes else "Prioriza vida y resistencias")
        )
        self.lbl_quick_now.setText(f"🎯 <b>Ahora:</b> {now_html}")
        self.lbl_quick_combo.setText(f"🔥 <b>Combo:</b> {_html(first_combo[:95])}")
        self.lbl_quick_gems.setText(f"💎 <b>Gemas:</b> {_html(main_gems)}")
        self.lbl_quick_gear.setText(f"🛡️ <b>Equipo:</b> {_html(first_gear[:95])}")

        for idx_st, st_item in enumerate(build.stages, start=1):
            is_cur = st_item.id == stage.id
            clean_st_title, _ = _split_title_and_subtitle(st_item.name)
            if len(clean_st_title) > 30:
                clean_st_title = clean_st_title[:29] + "…"
            prefix = "🎯 " if is_cur else f"{idx_st}. "
            pill_txt = f"{prefix}{clean_st_title} (Nv.{st_item.min_level}-{st_item.max_level})"
            pill_btn = QPushButton(pill_txt.replace("&", "&&"))
            pill_btn.setObjectName("StagePillActive" if is_cur else "StagePill")
            pill_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            pill_btn.setToolTip(f"{st_item.name} — Clic para ver esta etapa")
            pill_btn.clicked.connect(lambda _=False, sid=st_item.id: self._select_stage_by_id(sid))
            self.stage_pills_lay.addWidget(pill_btn)
        self.stage_pills_lay.addStretch(1)

        # ======================================================================
        # COLUMNA 1: QUÉ SUBIR EN EL ÁRBOL (PASOS CLICABLES + METAS LIMPIAS)
        # ======================================================================
        if next_tree_steps:
            sub_hdr = QLabel(
                "<span style='color:#c9bea9;font-size:11px;font-weight:700;'>PRÓXIMOS PUNTOS EXACTOS (CLIC PARA VER EN MAPA):</span>"
            )
            self.passives_cards_lay.addWidget(sub_hdr)

            for s_idx, raw_step in enumerate(next_tree_steps[:5]):
                clean_nm = re.sub(r"^\d+\.\s*", "", raw_step).replace("⭐", "").strip()
                is_star = "⭐" in raw_step
                step_card = _ClickablePassiveCard(
                    clean_nm,
                    on_click=self._focus_passive_node_by_label,
                    object_name="StepCardFirst" if s_idx == 0 else "StepCardNext",
                )
                sl = QHBoxLayout(step_card)
                sl.setContentsMargins(9, 6, 9, 6)
                sl.setSpacing(9)

                num_badge = QLabel(str(s_idx + 1))
                num_badge.setFixedSize(22, 22)
                num_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
                num_badge.setStyleSheet(
                    "background-color: #d9821e; color: #fff; border-radius: 11px; font-weight: 800; font-size: 11px;"
                    if s_idx == 0
                    else "background-color: #2b2d3c; color: #dcd4c4; border-radius: 11px; font-weight: 700; font-size: 11px;"
                )
                sl.addWidget(num_badge)

                ic_lbl = QLabel()
                ic_lbl.setFixedSize(28, 28)
                ic_lbl.setPixmap(self.icon_mgr.get_passive_node_pixmap(clean_nm, size=28))
                sl.addWidget(ic_lbl)

                txt_col = QVBoxLayout()
                txt_col.setContentsMargins(0, 0, 0, 0)
                txt_col.setSpacing(1)
                nm_col = "#fde047" if (s_idx == 0 or is_star) else "#f2ece0"
                tag_html = " <span style='color:#fbbf24;font-size:11px;'>⭐ Notable</span>" if is_star else ""
                nm_lbl = QLabel(f"<b style='color:{nm_col};font-size:12px;'>{_html(clean_nm)}</b>{tag_html}")
                nm_lbl.setTextFormat(Qt.TextFormat.RichText)
                txt_col.addWidget(nm_lbl)

                # Mostrar 1ra estadística real del nodo si la conocemos
                nd_match = next(iter(self.tree_graph.by_name_lower.get(clean_nm.lower(), [])), None)
                if nd_match and nd_match.stats:
                    st_txt = nd_match.stats[0]
                    if len(st_txt) > 60:
                        st_txt = st_txt[:58].rstrip() + "…"
                    st_lbl = QLabel(_html(st_txt))
                    st_lbl.setWordWrap(True)
                    st_lbl.setToolTip("\n".join(nd_match.stats))
                    st_lbl.setStyleSheet("color: #a9a295; font-size: 11px;")
                    txt_col.addWidget(st_lbl)
                sl.addLayout(txt_col, 1)
                self.passives_cards_lay.addWidget(step_card)
        elif not stage.passives:
            warn_lbl = QLabel(
                "<span style='color:#fbbf24;font-size:11px;'>"
                "⚠️ Esta etapa no trae nodos de pasiva: pega una build de Path of Building "
                "o añade nombres en el editor para ver el paso a paso en el mapa 1:1.</span>"
            )
            warn_lbl.setWordWrap(True)
            self.passives_cards_lay.addWidget(warn_lbl)
        else:
            done_lbl = QLabel(
                "<span style='color:#86efac;font-size:11px;'>"
                "✅ Todos los nodos reconocidos de esta etapa están asignados.</span>"
            )
            self.passives_cards_lay.addWidget(done_lbl)

        # Notables clave de la etapa (separando notas largas de texto para que no ensucien la lista de nodos)
        alloc_names = {p.get("name", "").lower() for p in char.allocated_passives if p.get("name")}
        clean_notables: list[str] = []
        extra_passive_tips: list[str] = []
        for p in stage.passives:
            if len(p) <= 46 and ":" not in p:
                clean_notables.append(p)
            else:
                extra_passive_tips.append(p)

        if clean_notables:
            goals_hdr = QLabel(
                "<span style='color:#a8a090;font-size:11px;font-weight:700;margin-top:4px;'>METAS NOTABLES DE ESTA ETAPA:</span>"
            )
            self.passives_cards_lay.addWidget(goals_hdr)

            for p in clean_notables:
                matched = any(an and len(an) >= 4 and an in p.lower() for an in alloc_names)
                p_card = _ClickablePassiveCard(
                    p,
                    on_click=self._focus_passive_node_by_label,
                    object_name="PassiveRowDone" if matched else "PassiveRowCard",
                )
                pc_lay = QHBoxLayout(p_card)
                pc_lay.setContentsMargins(8, 5, 8, 5)
                pc_lay.setSpacing(8)

                p_ic = QLabel()
                p_ic.setFixedSize(24, 24)
                p_ic.setPixmap(self.icon_mgr.get_passive_node_pixmap(p, size=24))
                pc_lay.addWidget(p_ic)

                col = "#86efac" if matched else "#e8e0d2"
                status_chip = "✅ Listo" if matched else "🎯 Meta"
                chip_col = "#4ade80" if matched else "#d4a143"
                p_txt = QLabel(f"<span style='color:{col};font-weight:600;font-size:12px;'>{_html(p)}</span>")
                p_txt.setWordWrap(True)
                pc_lay.addWidget(p_txt, 1)

                st_tag = QLabel(status_chip)
                st_tag.setStyleSheet(f"color: {chip_col}; font-size: 11px; font-weight: 700;")
                pc_lay.addWidget(st_tag)
                self.passives_cards_lay.addWidget(p_card)

        self.passives_cards_lay.addStretch(1)

        # ======================================================================
        # COLUMNA 2: HABILIDADES Y GEMAS DE SOPORTE (TARJETAS VISUALES MOBALYTICS)
        # ======================================================================
        if stage.skills:
            for sg in stage.skills:
                clean_sk, sk_role = _split_title_and_subtitle(sg.main_skill)
                sk_card = QFrame()
                sk_card.setObjectName("SkillSocketCard")
                sc_lay = QVBoxLayout(sk_card)
                sc_lay.setContentsMargins(10, 9, 10, 9)
                sc_lay.setSpacing(7)

                top_sk = QHBoxLayout()
                top_sk.setSpacing(10)
                sk_icon = QLabel()
                sk_icon.setFixedSize(40, 40)
                sk_icon.setPixmap(self.icon_mgr.get_skill_pixmap(clean_sk, size=40))
                top_sk.addWidget(sk_icon)

                sk_titles = QVBoxLayout()
                sk_titles.setContentsMargins(0, 0, 0, 0)
                sk_titles.setSpacing(1)
                lbl_main_sk = QLabel(f"<b style='color:#ffd98a;font-size:13px;'>{_html(clean_sk)}</b>")
                lbl_main_sk.setWordWrap(True)
                sk_titles.addWidget(lbl_main_sk)

                if sk_role:
                    lbl_role = QLabel(_html(sk_role))
                    lbl_role.setStyleSheet("color: #c9a76b; font-size: 11px; font-weight: 600;")
                    lbl_role.setWordWrap(True)
                    sk_titles.addWidget(lbl_role)
                top_sk.addLayout(sk_titles, 1)
                sc_lay.addLayout(top_sk)

                # Cuadrícula de 2 columnas para Soportes (nunca se aplastan ni cortan horizontalmente)
                if sg.supports:
                    sup_grid = QGridLayout()
                    sup_grid.setContentsMargins(0, 0, 0, 0)
                    sup_grid.setHorizontalSpacing(6)
                    sup_grid.setVerticalSpacing(5)
                    for idx_sp, sp in enumerate(sg.supports[:6]):
                        pill = QFrame()
                        pill.setObjectName("SupportPill")
                        pl_lay = QHBoxLayout(pill)
                        pl_lay.setContentsMargins(6, 3, 8, 3)
                        pl_lay.setSpacing(5)

                        sp_ic = QLabel()
                        sp_ic.setFixedSize(18, 18)
                        sp_ic.setPixmap(self.icon_mgr.get_support_pixmap(sp, size=18))
                        pl_lay.addWidget(sp_ic)

                        sp_short = sp.split("/")[0].strip()
                        sp_lbl = QLabel(_html(sp_short))
                        sp_lbl.setStyleSheet("color: #a5eef5; font-size: 11px; font-weight: 600;")
                        if "/" in sp:
                            pill.setToolTip(f"Alternativas: {sp}")
                        pl_lay.addWidget(sp_lbl, 1)
                        sup_grid.addWidget(pill, idx_sp // 2, idx_sp % 2)
                    sc_lay.addLayout(sup_grid)

                if sg.notes:
                    n_lbl = QLabel(_html(sg.notes))
                    n_lbl.setWordWrap(True)
                    n_lbl.setStyleSheet("color: #aea697; font-size: 11px;")
                    sc_lay.addWidget(n_lbl)

                self.skills_cards_lay.addWidget(sk_card)
        else:
            self.skills_cards_lay.addWidget(
                QLabel("<span style='color:#9c9488;'>Sin gemas configuradas en esta etapa.</span>")
            )
        self.skills_cards_lay.addStretch(1)

        if hasattr(self, "build_paperdoll"):
            self.build_paperdoll.update_state(char, build, stage)

        # ======================================================================
        # COLUMNA 3: ÍTEMS ÚNICOS CLICABLES + PRIORIDADES CORTAS DE EQUIPO
        # ======================================================================
        uniques_to_show = stage.unique_items or build.all_unique_items()
        if uniques_to_show:
            u_hdr = QLabel(
                "<span style='color:#e3a066;font-size:11px;font-weight:700;'>ÚNICOS CLAVE (CLIC PARA VER PRECIO):</span>"
            )
            self.gear_cards_lay.addWidget(u_hdr)

            u_grid = QGridLayout()
            u_grid.setContentsMargins(0, 0, 0, 2)
            u_grid.setSpacing(6)
            udb = get_unique_db()
            for idx_u, uname in enumerate(uniques_to_show[:6]):
                uinfo = udb.lookup(uname)
                u_card = QFrame()
                ub_col = "#d99b38" if (uinfo and uinfo.boss_exclusive) else "#9a5628"
                u_card.setStyleSheet(
                    f".QFrame {{ background:#1b1512; border:1px solid {ub_col}; border-radius:7px; }}"
                )
                tip_txt = format_drop_tooltip(uinfo) if uinfo else f"Consultar precio actual de '{uname}' en el Mercado oficial"
                u_card.setToolTip(tip_txt + "\n\n(Clic en el nombre para ver precio en Mercado)")
                ul = QVBoxLayout(u_card)
                ul.setContentsMargins(6, 5, 6, 5)
                ul.setSpacing(2)
                ubtn = QPushButton(f" {uname}".replace("&", "&&"))
                ubtn.setObjectName("UniqueTagBtn")
                ubtn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
                ubtn.setIcon(QIcon(self.icon_mgr.get_unique_pixmap(uname, size=24)))
                ubtn.setIconSize(QSize(24, 24))
                ubtn.setToolTip(tip_txt)
                ubtn.clicked.connect(lambda _=False, n=uname: self._search_market_from_overlay("unique", n, open_tab=True))
                ul.addWidget(ubtn)
                if uinfo:
                    d_col = "#fde68a" if uinfo.boss_exclusive else "#7ee0ec"
                    d_lbl = QLabel(f"<span style='color:{d_col};font-size:10px;'>{_html(format_drop_short(uinfo))}</span>")
                    d_lbl.setWordWrap(True)
                    d_lbl.setStyleSheet("border:none; background:transparent;")
                    ul.addWidget(d_lbl)
                btn_how = QPushButton("🎯 Cómo sacar")
                btn_how.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
                btn_how.setStyleSheet(
                    "QPushButton { background:#231b12; color:#fde68a; border:1px solid #6b4c24; border-radius:4px; font-size:10px; padding:2px 6px; }"
                    "QPushButton:hover { background:#332617; }"
                )
                btn_how.clicked.connect(lambda _=False, n=uname: self._open_unique_hunting_guide(n))
                ul.addWidget(btn_how)
                u_grid.addWidget(u_card, idx_u // 2, idx_u % 2)
            self.gear_cards_lay.addLayout(u_grid)

        # Prioridades claras de equipo (máximo 4 tarjetas cortas con icono)
        gear_bullets: list[tuple[str, str]] = []
        if gear_advice:
            for part in gear_advice.split("  •  ")[:2]:
                if part.strip():
                    gear_bullets.append(("🛡️", part.strip()))
        for gn in stage.gear_notes[:3]:
            low_g = gn.lower()
            ic_em = "👢" if ("boot" in low_g or "bota" in low_g or "movement" in low_g) else (
                "⚔️" if ("arma" in low_g or "daga" in low_g or "dps" in low_g or "physical" in low_g) else "🛡️"
            )
            gear_bullets.append((ic_em, gn))

        if gear_bullets:
            g_hdr = QLabel(
                "<span style='color:#c9bea9;font-size:11px;font-weight:700;margin-top:4px;'>QUÉ PRIORIZAR EN TU EQUIPO:</span>"
            )
            self.gear_cards_lay.addWidget(g_hdr)

            for em, txt_g in gear_bullets[:4]:
                g_card = QFrame()
                g_card.setObjectName("GearTipCard")
                gl = QHBoxLayout(g_card)
                gl.setContentsMargins(9, 6, 9, 6)
                gl.setSpacing(8)
                em_l = QLabel(em)
                em_l.setStyleSheet("font-size: 14px;")
                gl.addWidget(em_l, alignment=Qt.AlignmentFlag.AlignTop)
                tx_l = QLabel(_html(txt_g))
                tx_l.setWordWrap(True)
                tx_l.setStyleSheet("color: #e8e1d3; font-size: 12px;")
                gl.addWidget(tx_l, 1)
                self.gear_cards_lay.addWidget(g_card)

        # Tip rápido de gameplay / nota de campaña (compacto al pie de la columna 3)
        tip_lines = []
        if stage.gameplay_notes:
            tip_lines.append(stage.gameplay_notes)
        for ep in extra_passive_tips[:1]:
            tip_lines.append(ep)
        if tip_lines:
            tip_card = QFrame()
            tip_card.setObjectName("Card")
            tl_lay = QVBoxLayout(tip_card)
            tl_lay.setContentsMargins(10, 8, 10, 8)
            tl_lay.setSpacing(3)
            tl_hdr = QLabel("<b style='color:#f0c978;font-size:11px;'>💡 CONSEJO DE ESTA ETAPA</b>")
            tl_lay.addWidget(tl_hdr)
            tl_body = QLabel(_html("\n".join(tip_lines)))
            tl_body.setWordWrap(True)
            tl_body.setStyleSheet("color: #bfb7a7; font-size: 11px;")
            tl_lay.addWidget(tl_body)
            self.gear_cards_lay.addWidget(tip_card)

        self.gear_cards_lay.addStretch(1)

        # --- PESTAÑA DE RECOGIDA (D): objetivos accionables por etapa ---
        if hasattr(self, "loot_cards_lay"):
            def loot_card(title: str, body: str, color: str = "#e8e1d3") -> QFrame:
                card = QFrame(); card.setObjectName("Card")
                ll = QVBoxLayout(card); ll.setContentsMargins(10,8,10,8); ll.setSpacing(4)
                h = QLabel(title); h.setWordWrap(True); ll.addWidget(h)
                b = QLabel(body); b.setWordWrap(True); b.setTextFormat(Qt.TextFormat.RichText)
                b.setStyleSheet(f"color:{color}; font-size:12px;"); ll.addWidget(b)
                return card

            uniques = list(stage.unique_items or [])
            if uniques:
                rows = "".join(f"<li><b>{_html(u)}</b></li>" for u in uniques[:10])
                self.loot_cards_lay.addWidget(loot_card("<b style='color:#f59e0b;'>únicos/bases a buscar</b>", f"<ul style='margin:0 0 0 14px;'>{rows}</ul>"))

            notes = list(stage.gear_notes or [])
            if notes:
                rows = "".join(f"<li>{_html(n)}</li>" for n in notes[:12])
                self.loot_cards_lay.addWidget(loot_card("<b style='color:#93c5fd;'>Equipo y stats objetivo</b>", f"<ul style='margin:0 0 0 14px;'>{rows}</ul>"))

            gem_lines = []
            for sg in (stage.skills or [])[:8]:
                main = _html(getattr(sg,'main_skill','') or 'Gema')
                supports = [str(x) for x in (getattr(sg,'supports',[]) or []) if str(x).strip()]
                supp = _html(', '.join(supports[:5])) if supports else "<i style='color:#a8a29e;'>sin soportes listados</i>"
                note = str(getattr(sg,'notes','') or '').strip()
                note_html = f"<br><span style='color:#c7d2fe;'>Nota: {_html(note[:140])}</span>" if note else ""
                gem_lines.append(f"<li><b style='color:#fde68a;'>{main}</b><br><span style='color:#d6ecd0;'>Soportes: {supp}</span>{note_html}</li>")
            if gem_lines:
                self.loot_cards_lay.addWidget(loot_card("<b style='color:#86efac;'>Gemas / enlaces de esta etapa</b>", f"<ul style='margin:0 0 0 14px;'>{''.join(gem_lines)}</ul>"))

            prefs = self._market_preferred_attributes_label_list()[:10]
            if prefs:
                self.loot_cards_lay.addWidget(loot_card("<b style='color:#7dd3fc;'>Atributos a priorizar (mercado/mejora)</b>", _html(', '.join(prefs)) + "<br><span style='color:#a8a29e;'>Usa esto en Tasador/Mercado o en el popup 'Copiar búsqueda'.</span>"))

            if build:
                try:
                    alerts = get_next_level_alerts(char, build, limit=3)
                except Exception:
                    alerts = []
                if alerts:
                    rows = "".join(f"<li>{_html(str(a))}</li>" for a in alerts)
                    self.loot_cards_lay.addWidget(loot_card("<b style='color:#fca5a5;'>Próximos hitos</b>", f"<ul style='margin:0 0 0 14px;'>{rows}</ul>"))

            self.loot_cards_lay.addWidget(QLabel("<i style='color:#bfb7a7;font-size:11px;'>No se lee ni se toca el inventario del juego; lista orientativa derivada de tu build/import.</i>"))
            self.loot_cards_lay.addStretch(1)

        # ======================================================================
        # SUB-VISTA PROFUNDA: COMBO / ROTACIÓN + MISIONES / ASCENDENCIA + MECÁNICAS
        # ======================================================================
        combos_list = build.combo_rotation or [
            f"Usa {sg.main_skill} enlazado con {', '.join(sg.supports[:3]) or 'tus soportes principales'}."
            for sg in stage.skills[:3]
        ]
        for idx_cb, cb_txt in enumerate(combos_list, start=1):
            c_card = QFrame()
            c_card.setObjectName("StepCardFirst" if idx_cb == 1 else "SkillSocketCard")
            cl = QHBoxLayout(c_card)
            cl.setContentsMargins(10, 8, 10, 8)
            cl.setSpacing(9)
            b_num = QLabel(str(idx_cb))
            b_num.setFixedSize(22, 22)
            b_num.setAlignment(Qt.AlignmentFlag.AlignCenter)
            b_num.setStyleSheet(
                "background-color: #d9821e; color: #fff; border-radius: 11px; font-weight: 800; font-size: 11px;"
            )
            cl.addWidget(b_num, alignment=Qt.AlignmentFlag.AlignTop)
            c_lbl = QLabel(cb_txt)
            c_lbl.setTextFormat(Qt.TextFormat.PlainText)
            c_lbl.setWordWrap(True)
            c_lbl.setStyleSheet("color: #f2ece0; font-size: 12px;")
            cl.addWidget(c_lbl, 1)
            self.combo_cards_lay.addWidget(c_card)
        self.combo_cards_lay.addStretch(1)

        if build.quest_choices:
            q_sub = QLabel(
                "<span style='color:#86efac;font-size:11px;font-weight:700;'>DECISIONES DE RECOMPENSA EN CAMPAÑA:</span>"
            )
            self.quests_cards_lay.addWidget(q_sub)
            for q_txt in build.quest_choices:
                q_card = QFrame()
                q_card.setObjectName("PassiveRowDone")
                ql = QVBoxLayout(q_card)
                ql.setContentsMargins(10, 7, 10, 7)
                ql_lbl = QLabel(q_txt)
                ql_lbl.setTextFormat(Qt.TextFormat.PlainText)
                ql_lbl.setWordWrap(True)
                ql_lbl.setStyleSheet("color: #e8f5e9; font-size: 12px;")
                ql.addWidget(ql_lbl)
                self.quests_cards_lay.addWidget(q_card)

        if build.ascendancy_order:
            a_sub = QLabel(
                "<span style='color:#f59e0b;font-size:11px;font-weight:700;margin-top:6px;'>ORDEN DE PUNTOS DE ASCENDENCIA (1° → 4°):</span>"
            )
            self.quests_cards_lay.addWidget(a_sub)
            for a_txt in build.ascendancy_order:
                a_card = QFrame()
                a_card.setObjectName("StepCardNext")
                al = QVBoxLayout(a_card)
                al.setContentsMargins(10, 7, 10, 7)
                al_lbl = QLabel(a_txt)
                al_lbl.setTextFormat(Qt.TextFormat.PlainText)
                al_lbl.setWordWrap(True)
                al_lbl.setStyleSheet("color: #fde68a; font-size: 12px;")
                al.addWidget(al_lbl)
                self.quests_cards_lay.addWidget(a_card)
        self.quests_cards_lay.addStretch(1)

        mechs_all = list(build.key_mechanics)
        if stage.gameplay_notes and stage.gameplay_notes not in mechs_all:
            mechs_all.append(f"[{stage.name}] {stage.gameplay_notes}")
        for m_txt in mechs_all:
            m_card = QFrame()
            m_card.setObjectName("GearTipCard")
            ml = QVBoxLayout(m_card)
            ml.setContentsMargins(10, 8, 10, 8)
            ml_lbl = QLabel(m_txt)
            ml_lbl.setTextFormat(Qt.TextFormat.PlainText)
            ml_lbl.setWordWrap(True)
            ml_lbl.setStyleSheet("color: #e2e8f0; font-size: 12px;")
            ml.addWidget(ml_lbl)
            self.mechs_cards_lay.addWidget(m_card)
        self.mechs_cards_lay.addStretch(1)


    def _focus_passive_node_by_label(self, raw_label: str) -> None:
        """Abre la pestaña del Árbol Pasivo 1:1 y enfoca el nodo correspondiente al texto clicado."""
        clean_nm = re.sub(r"^\d+\.\s*", "", (raw_label or "")).replace("⭐", "").strip()
        cands = clean_candidate_names(clean_nm)
        cands.insert(0, clean_nm)

        self.tabs.setCurrentIndex(TAB_TREE)
        for cand in cands:
            cl = cand.lower()
            if cl in self.tree_graph.by_name_lower:
                nlist = self.tree_graph.by_name_lower[cl]
                best = next(
                    (n for n in nlist if n.is_notable or n.is_keystone or n.ascendancy_name),
                    nlist[0],
                )
                self.tree_viewer.center_on_node(best.node_id)
                return
        self.tree_viewer.center_on_next_step()


    def _select_stage_by_id(self, stage_id: str) -> None:
        build = self._get_active_build()
        if build:
            build.active_stage_override = stage_id
            save_builds(self.builds)
            self._refresh_all_views()


    def _step_active_stage(self, delta: int) -> None:
        build = self._get_active_build()
        if not build or not build.stages:
            return
        char = self._get_active_char()
        cur = build.get_recommended_stage(char.level, char.current_zone, char.current_act)
        ids = [s.id for s in build.stages]
        cur_idx = ids.index(cur.id) if cur and cur.id in ids else 0
        new_idx = max(0, min(len(ids) - 1, cur_idx + delta))
        build.active_stage_override = ids[new_idx]
        save_builds(self.builds)
        self._refresh_all_views()


    def _reset_stage_auto(self) -> None:
        build = self._get_active_build()
        if build:
            build.active_stage_override = None
            save_builds(self.builds)
            self._refresh_all_views()


    def _mark_current_zone_from_dash(self) -> None:
        char = self._get_active_char()
        tip = get_zone_tip(char.current_zone)
        if tip:
            self._mark_zone_bonus_completed(tip.zone_name)
            key = f"zone:{tip.zone_name.lower()}"
            if key not in char.campaign_completed_keys:
                char.campaign_completed_keys.append(key)
                save_characters(self.characters)


    def _mark_zone_bonus_completed(self, zone_name: str) -> None:
        char = self._get_active_char()
        if zone_name.lower() not in [x.lower() for x in char.completed_bonuses]:
            char.completed_bonuses.append(zone_name)
            key = f"zone:{zone_name.lower()}"
            if key not in char.campaign_completed_keys:
                char.campaign_completed_keys.append(key)
            save_characters(self.characters)
            self._refresh_all_views()


    def _open_campaign_checklist(self) -> None:
        dlg = CampaignChecklistDialog(
            self,
            self._get_active_char(),
            on_changed=lambda: (save_characters(self.characters), self._refresh_all_views()),
        )
        dlg.exec()
