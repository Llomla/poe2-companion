"""Pestaña Mis Builds, editor, importador Mobalytics/PoB2 y captura WebView."""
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
import urllib.parse
import webbrowser
from .app_security import open_safe_url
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
    import_pob2_from_input,
    looks_like_external_build_url,
    looks_like_maxroll_url,
    looks_like_pob_code,
    looks_like_pobbin_url,
    looks_like_poeninja_build_url,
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
from .ui_bridges import CatalogLoaderBridge, MarketSearchBridge, PobImportBridge, WatchlistBatchBridge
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


class BuildsTabMixin:
    """Pestaña Mis Builds, editor, importador Mobalytics/PoB2 y captura WebView."""

    def _create_builds_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)

        imp_card = QFrame()
        imp_card.setObjectName("Card")
        i_lay = QHBoxLayout(imp_card)
        i_lay.setContentsMargins(12, 9, 12, 9)
        i_lay.setSpacing(8)

        self.txt_mobalytics_url = QLineEdit()
        self.txt_mobalytics_url.setPlaceholderText(
            "Pega link de Mobalytics, pobb.in, Maxroll, poe.ninja o código PoB 2"
        )
        i_lay.addWidget(self.txt_mobalytics_url, 1)

        self.btn_open_mobalytics = QPushButton("⚡ Importar desde Mobalytics (1 Clic)")
        self.btn_open_mobalytics.setObjectName("PrimaryBtn")
        self.btn_open_mobalytics.clicked.connect(lambda _checked=False: self._launch_mobalytics_webview_capture())
        i_lay.addWidget(self.btn_open_mobalytics)

        btn_import_pob = QPushButton("📦 pobb.in / Maxroll / Ninja")
        btn_import_pob.setToolTip("Importa una build desde pobb.in, Maxroll, poe.ninja, pastebin o código base64 de PoB 2")
        btn_import_pob.clicked.connect(self._import_pobbin_from_input_box)
        i_lay.addWidget(btn_import_pob)

        btn_paste_build = QPushButton("📋 Pegar PoB 2 / Texto Web")
        btn_paste_build.clicked.connect(self._import_build_from_clipboard)
        i_lay.addWidget(btn_paste_build)

        btn_pob_file = QPushButton("📂 Abrir archivo PoB 2")
        btn_pob_file.clicked.connect(self._import_pob2_from_file)
        i_lay.addWidget(btn_pob_file)

        lay.addWidget(imp_card)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        left_w = QWidget()
        l_lay = QVBoxLayout(left_w)
        l_lay.setContentsMargins(0, 0, 6, 0)
        l_lay.addWidget(QLabel("<b>Builds Guardadas:</b>"))

        self.lst_builds = QListWidget()
        self.lst_builds.setIconSize(QSize(34, 34))
        self.lst_builds.currentRowChanged.connect(self._on_build_list_selected)
        l_lay.addWidget(self.lst_builds, 1)

        l_btns = QHBoxLayout()
        btn_new_build = QPushButton("➕ Nueva")
        btn_new_build.clicked.connect(self._create_blank_build)
        l_btns.addWidget(btn_new_build)

        btn_use_build = QPushButton("🎯 Activar")
        btn_use_build.setObjectName("SuccessBtn")
        btn_use_build.clicked.connect(self._set_selected_build_active)
        l_btns.addWidget(btn_use_build)

        btn_del_build = QPushButton("🗑️")
        btn_del_build.setObjectName("DangerBtn")
        btn_del_build.setFixedWidth(36)
        btn_del_build.clicked.connect(self._delete_selected_build)
        l_btns.addWidget(btn_del_build)
        l_lay.addLayout(l_btns)
        splitter.addWidget(left_w)

        right_w = QWidget()
        r_lay = QVBoxLayout(right_w)
        r_lay.setContentsMargins(6, 0, 0, 0)
        r_lay.setSpacing(8)

        meta_grp = QGroupBox("Datos de la Build y Personaje Vinculado")
        m_grid = QGridLayout(meta_grp)
        m_grid.addWidget(QLabel("Título:"), 0, 0)
        self.ed_build_title = QLineEdit()
        m_grid.addWidget(self.ed_build_title, 0, 1, 1, 3)

        m_grid.addWidget(QLabel("Clase:"), 1, 0)
        self.ed_build_class = QLineEdit()
        m_grid.addWidget(self.ed_build_class, 1, 1)

        m_grid.addWidget(QLabel("Ascendencia:"), 1, 2)
        self.ed_build_asc = QLineEdit()
        m_grid.addWidget(self.ed_build_asc, 1, 3)

        m_grid.addWidget(QLabel("Personaje:"), 2, 0)
        self.ed_build_char = QComboBox()
        self.ed_build_char.setEditable(True)
        m_grid.addWidget(self.ed_build_char, 2, 1)

        m_grid.addWidget(QLabel("URL Fuente:"), 2, 2)
        self.ed_build_url = QLineEdit()
        m_grid.addWidget(self.ed_build_url, 2, 3)

        m_grid.addWidget(QLabel("Autor:"), 3, 0)
        self.ed_build_author = QLineEdit()
        self.ed_build_author.setPlaceholderText("Autor de la build (si se importó)")
        m_grid.addWidget(self.ed_build_author, 3, 1)
        m_grid.addWidget(QLabel("Creada:"), 3, 2)
        self.lbl_build_created = QLabel("-")
        m_grid.addWidget(self.lbl_build_created, 3, 3)

        m_grid.addWidget(QLabel("Origen / Sync:"), 4, 0)
        self.lbl_build_sync_meta = QLabel("-")
        self.lbl_build_sync_meta.setStyleSheet("color:#bfb5a4; font-size:11px;")
        m_grid.addWidget(self.lbl_build_sync_meta, 4, 1, 1, 3)

        self.ed_build_mechanics = QPlainTextEdit()
        self.ed_build_mechanics.setMaximumHeight(58)
        self.ed_build_mechanics.setPlaceholderText(
            "1 línea por mecánica clave (ej: Rage permanente, Jagged Ground, Totem detonando...)"
        )
        m_grid.addWidget(QLabel("Mecánicas Clave:"), 5, 0)
        m_grid.addWidget(self.ed_build_mechanics, 5, 1, 1, 3)
        r_lay.addWidget(meta_grp)

        stages_grp = QGroupBox("Etapas de Progresión")
        st_split = QHBoxLayout(stages_grp)

        st_left = QVBoxLayout()
        self.lst_stages = QListWidget()
        self.lst_stages.setMaximumWidth(230)
        self.lst_stages.currentRowChanged.connect(self._on_stage_list_selected)
        st_left.addWidget(self.lst_stages, 1)

        st_l_btns = QHBoxLayout()
        btn_add_stage = QPushButton("➕ Etapa")
        btn_add_stage.clicked.connect(self._add_stage_to_editing_build)
        st_l_btns.addWidget(btn_add_stage)

        btn_del_stage = QPushButton("🗑️ Quitar")
        btn_del_stage.clicked.connect(self._remove_stage_from_editing_build)
        st_l_btns.addWidget(btn_del_stage)
        st_left.addLayout(st_l_btns)
        st_split.addLayout(st_left)

        st_form_wrap = QWidget()
        st_form = QFormLayout(st_form_wrap)
        st_form.setContentsMargins(6, 0, 0, 0)

        st_top_row = QHBoxLayout()
        self.ed_stage_name = QLineEdit()
        st_top_row.addWidget(self.ed_stage_name, 1)
        st_top_row.addWidget(QLabel("Nv:"))
        self.ed_stage_min = QSpinBox()
        self.ed_stage_min.setRange(1, 100)
        st_top_row.addWidget(self.ed_stage_min)
        st_top_row.addWidget(QLabel("–"))
        self.ed_stage_max = QSpinBox()
        self.ed_stage_max.setRange(1, 100)
        st_top_row.addWidget(self.ed_stage_max)
        st_form.addRow("Etapa:", st_top_row)

        self.ed_stage_zones = QLineEdit()
        st_form.addRow("Actos / Zonas:", self.ed_stage_zones)

        self.ed_stage_passives = QPlainTextEdit()
        self.ed_stage_passives.setMaximumHeight(82)
        st_form.addRow("Notables / Pasivas:", self.ed_stage_passives)

        self.ed_stage_skills = QPlainTextEdit()
        self.ed_stage_skills.setMaximumHeight(82)
        st_form.addRow("Gemas y Soportes:", self.ed_stage_skills)
        self.ed_stage_skills.setPlaceholderText(
            "Habilidad: soporte1, soporte2 // NOTAS: texto libre (se conserva al guardar)"
        )

        self.ed_stage_uniques = QLineEdit()
        st_form.addRow("Únicos (inglés):", self.ed_stage_uniques)

        self.ed_stage_gear = QPlainTextEdit()
        self.ed_stage_gear.setMaximumHeight(68)
        st_form.addRow("Equipo / Stats:", self.ed_stage_gear)

        self.ed_stage_notes = QPlainTextEdit()
        self.ed_stage_notes.setMaximumHeight(64)
        st_form.addRow("Notas Gameplay:", self.ed_stage_notes)

        self.ed_build_combo = QPlainTextEdit()
        self.ed_build_combo.setMaximumHeight(58)
        self.ed_build_combo.setPlaceholderText("1 línea por combo (ej: Limpieza: Roar -> Rampage | Jefes: Totem -> Maul -> Slam)")
        st_form.addRow("Combo / Rotación (build):", self.ed_build_combo)

        self.ed_build_quests = QPlainTextEdit()
        self.ed_build_quests.setMaximumHeight(58)
        self.ed_build_quests.setPlaceholderText("Qué elegir en Venom Crypts, Valley of the Titans, Orden de Ascendencia...")
        st_form.addRow("Misiones / Ascend. (build):", self.ed_build_quests)

        st_split.addWidget(st_form_wrap, 1)
        r_lay.addWidget(stages_grp, 1)

        save_row = QHBoxLayout()
        btn_open_src = QPushButton("🌐 Abrir URL")
        btn_open_src.clicked.connect(self._open_editing_build_url)
        save_row.addWidget(btn_open_src)

        btn_sync_src = QPushButton("⚡ Re-sincronizar desde Mobalytics")
        btn_sync_src.clicked.connect(self._capture_from_editing_build_url)
        save_row.addWidget(btn_sync_src)

        btn_export_pob = QPushButton("📤 Exportar PoB2")
        btn_export_pob.setToolTip("Copia un código PoB2 (árbol/gemas/notas) al portapapeles")
        btn_export_pob.clicked.connect(self._export_editing_build_pob)
        save_row.addWidget(btn_export_pob)

        btn_import_pob_file = QPushButton("📥 Importar PoB2 archivo")
        btn_import_pob_file.clicked.connect(self._import_pob2_from_file)
        save_row.addWidget(btn_import_pob_file)

        btn_share_code = QPushButton("🔗 Compartir Build")
        btn_share_code.setToolTip("Copia un código portable POE2B1:... (sin datos personales) para pasárselo a un amigo.")
        btn_share_code.clicked.connect(self._share_editing_build_code)
        save_row.addWidget(btn_share_code)
        save_row.addStretch(1)

        self.lbl_editor_autosave = QLabel("✓ Auto-guardado activo")
        self.lbl_editor_autosave.setStyleSheet("color:#6ee7b7; font-size:11px; font-weight:700;")
        save_row.addWidget(self.lbl_editor_autosave)

        btn_save_build = QPushButton("💾 Guardar Cambios")
        btn_save_build.setObjectName("PrimaryBtn")
        btn_save_build.clicked.connect(self._save_current_editing_build)
        save_row.addWidget(btn_save_build)
        r_lay.addLayout(save_row)

        # Auto-guardado automático (debounce 1s) para no perder cambios ni olvidar Guardar
        for w_line in (
            self.ed_build_title,
            self.ed_build_class,
            self.ed_build_asc,
            self.ed_build_url,
            self.ed_build_author,
            self.ed_stage_name,
            self.ed_stage_zones,
            self.ed_stage_uniques,
        ):
            w_line.textChanged.connect(lambda _t="": self._schedule_editor_autosave())
        self.ed_build_char.currentTextChanged.connect(lambda _t="": self._schedule_editor_autosave())
        self.ed_stage_min.valueChanged.connect(lambda _v=0: self._schedule_editor_autosave())
        self.ed_stage_max.valueChanged.connect(lambda _v=0: self._schedule_editor_autosave())
        for w_txt in (
            self.ed_build_mechanics,
            self.ed_stage_passives,
            self.ed_stage_skills,
            self.ed_stage_gear,
            self.ed_stage_notes,
            self.ed_build_combo,
            self.ed_build_quests,
        ):
            w_txt.textChanged.connect(self._schedule_editor_autosave)

        right_scroll = QScrollArea()
        right_scroll.setWidgetResizable(True)
        right_scroll.setFrameShape(QFrame.Shape.NoFrame)
        right_scroll.setStyleSheet("background: transparent;")
        right_scroll.setWidget(right_w)
        splitter.addWidget(right_scroll)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)
        lay.addWidget(splitter, 1)
        return page


    def _refresh_builds_list_widget(self) -> None:
        current_id = self._editing_build.id if self._editing_build else self.settings.get("active_build_id", "")
        self.lst_builds.blockSignals(True)
        self.lst_builds.clear()
        sel_row = 0
        active_bid = self.settings.get("active_build_id", "")
        for idx, b in enumerate(self.builds):
            prefix = "🎯 " if b.id == active_bid else ""
            sub = " / ".join(x for x in (b.class_name, b.ascendancy) if x)
            char_tag = f" → {b.assigned_character}" if b.assigned_character else ""
            label = f"{prefix}{b.title}\n   {sub or 'Clase libre'}{char_tag} ({len(b.stages)} etapas)"
            it = QListWidgetItem(label)
            pm = self.icon_mgr.find_class_or_ascendancy_portrait(b.class_name, b.ascendancy, size=34)
            if pm is not None and not pm.isNull():
                it.setIcon(QIcon(pm))
            it.setData(Qt.ItemDataRole.UserRole, b.id)
            self.lst_builds.addItem(it)
            if b.id == current_id:
                sel_row = idx
        self.lst_builds.blockSignals(False)

        if self.builds:
            self.lst_builds.setCurrentRow(sel_row)
            self._load_build_into_editor(self.builds[sel_row])


    def _on_build_list_selected(self, row: int) -> None:
        if 0 <= row < len(self.builds):
            # Preservar cambios en memoria al cambiar de build en la lista.
            # (No persistimos a disco aqu? para no pisar sin querer; el botón Guardar Cambios persiste.)
            if self._editing_build and self._editor_loaded_build_id == self._editing_build.id:
                # Solo flush si estamos cambiando a otra build distinta.
                cur_row_build = self._editing_build
                if row < len(self.builds) and self.builds[row].id != cur_row_build.id:
                    self._flush_build_editor_to_memory()
            self._load_build_into_editor(self.builds[row])


    def _load_build_into_editor(self, build: BuildGuide) -> None:
        prev_upd = self._updating_ui_programmatically
        self._updating_ui_programmatically = True
        try:
            self._editing_build = build
            self._editor_loaded_build_id = build.id
            self.ed_build_title.setText(build.title)
            self.ed_build_class.setText(build.class_name)
            self.ed_build_asc.setText(build.ascendancy)
            self.ed_build_url.setText(build.source_url)
            self.ed_build_author.setText(build.author)
            self.lbl_build_created.setText(build.created_at or "-")
            self.lbl_build_sync_meta.setText(
                f"{build.import_source or 'manual'} | sync: {build.last_synced_at or 'nunca'} | "
                f"tree: 1.0 (v3) | fp: {build.source_fingerprint or '-'}"
            )
            self.ed_build_mechanics.setPlainText("\n".join(build.key_mechanics))
            self.ed_build_combo.setPlainText("\n".join(build.combo_rotation))
            q_and_a = list(build.quest_choices) + [f"[Ascendencia] {a}" for a in build.ascendancy_order]
            self.ed_build_quests.setPlainText("\n".join(q_and_a))

            self.ed_build_char.clear()
            self.ed_build_char.addItem("")
            for cname in self.characters.keys():
                self.ed_build_char.addItem(cname)
            self.ed_build_char.setCurrentText(build.assigned_character)

            self.lst_stages.blockSignals(True)
            self.lst_stages.clear()
            for st in build.stages:
                self.lst_stages.addItem(f"{st.name} (Nv.{st.min_level}-{st.max_level})")
            self.lst_stages.blockSignals(False)
            if build.stages:
                self.lst_stages.setCurrentRow(0)
                self._load_stage_into_editor(build.stages[0])
        finally:
            self._updating_ui_programmatically = prev_upd


    def _on_stage_list_selected(self, row: int) -> None:
        if not self._editing_build:
            return
        self._flush_stage_editor_to_memory()
        if 0 <= row < len(self._editing_build.stages):
            self._load_stage_into_editor(self._editing_build.stages[row])


    def _load_stage_into_editor(self, st: BuildStage) -> None:
        prev_upd = self._updating_ui_programmatically
        self._updating_ui_programmatically = True
        try:
            self._editing_stage = st
            self.ed_stage_name.setText(st.name)
            self.ed_stage_min.setValue(st.min_level)
            self.ed_stage_max.setValue(st.max_level)
            self.ed_stage_zones.setText(", ".join(st.act_or_zones))
            self.ed_stage_passives.setPlainText("\n".join(st.passives))
            self.ed_stage_skills.setPlainText("\n".join(encode_skill_group(sg) for sg in st.skills))
            self.ed_stage_uniques.setText(", ".join(st.unique_items))
            self.ed_stage_gear.setPlainText("\n".join(st.gear_notes))
            self.ed_stage_notes.setPlainText(st.gameplay_notes)
        finally:
            self._updating_ui_programmatically = prev_upd


    def _flush_stage_editor_to_memory(self) -> None:
        if not self._editing_stage:
            return
        st = self._editing_stage
        st.name = self.ed_stage_name.text().strip() or "Etapa"
        st.min_level = min(self.ed_stage_min.value(), self.ed_stage_max.value())
        st.max_level = max(self.ed_stage_min.value(), self.ed_stage_max.value())
        st.act_or_zones = [x.strip() for x in self.ed_stage_zones.text().split(",") if x.strip()]
        st.passives = [
            ln.strip(" •-*")
            for ln in self.ed_stage_passives.toPlainText().splitlines()
            if ln.strip(" •-*")
        ]
        skills: list[SkillGroup] = []
        for ln in self.ed_stage_skills.toPlainText().splitlines():
            decoded = decode_skill_line(ln)
            if decoded is not None:
                skills.append(decoded)
        st.skills = skills
        st.unique_items = [x.strip() for x in self.ed_stage_uniques.text().split(",") if x.strip()]
        st.gear_notes = [
            ln.strip(" •-*")
            for ln in self.ed_stage_gear.toPlainText().splitlines()
            if ln.strip(" •-*")
        ]
        st.gameplay_notes = self.ed_stage_notes.toPlainText().strip()


    def _flush_build_editor_to_memory(self) -> bool:
        """Vuelca el editor a la build en memoria antes de cualquier recarga de vistas.

        Sin este paso, un cambio de nivel/zona/pasiva recargaba el editor y descartaba
        silenciosamente lo que el usuario estaba escribiendo.
        """
        if (
            not self._editing_build
            or not hasattr(self, "ed_build_title")
            or self._editor_loaded_build_id != self._editing_build.id
        ):
            return False

        self._flush_stage_editor_to_memory()
        b = self._editing_build
        b.title = self.ed_build_title.text().strip() or "Build sin título"
        b.author = self.ed_build_author.text().strip()
        b.class_name = self.ed_build_class.text().strip()
        b.ascendancy = canonical_ascendancy_name(self.ed_build_asc.text().strip())
        b.assigned_character = self.ed_build_char.currentText().strip()
        b.source_url = self.ed_build_url.text().strip()
        b.key_mechanics = [
            ln.strip(" •-*")
            for ln in self.ed_build_mechanics.toPlainText().splitlines()
            if ln.strip(" •-*")
        ]
        b.combo_rotation = [
            ln.strip(" •-*")
            for ln in self.ed_build_combo.toPlainText().splitlines()
            if ln.strip(" •-*")
        ]
        q_new: list[str] = []
        a_new: list[str] = []
        for ln in self.ed_build_quests.toPlainText().splitlines():
            c_ln = ln.strip(" •-*")
            if not c_ln:
                continue
            if c_ln.lower().startswith("[ascendencia]"):
                a_new.append(c_ln.split("]", 1)[1].strip())
            else:
                q_new.append(c_ln)
        b.quest_choices = q_new
        b.ascendancy_order = a_new
        return True


    def _schedule_editor_autosave(self) -> None:
        if self._updating_ui_programmatically or not self._editing_build:
            return
        if hasattr(self, "lbl_editor_autosave"):
            self.lbl_editor_autosave.setText("⏳ Guardando…")
            self.lbl_editor_autosave.setStyleSheet("color:#fde68a; font-size:11px; font-weight:700;")
        self._editor_autosave_timer.start()


    def _autosave_build_editor(self) -> None:
        if self._shutting_down or not self._editing_build:
            return
        if self._flush_build_editor_to_memory():
            save_builds(self.builds)
            if hasattr(self, "_dirty_tabs"):
                self._dirty_tabs.update({TAB_GUIDE, TAB_TREE, TAB_MARKET, TAB_CRAFTING, TAB_CHARACTER})
            if hasattr(self, "_refresh_all_views") and hasattr(self, "overlay"):
                try:
                    char = self._get_active_char()
                    build = self._get_active_build()
                    stage = build.get_recommended_stage(char.level, char.current_zone, char.current_act) if build else None
                    if build and stage:
                        self.overlay.update_state(char, build, stage, getattr(self, "_last_tree_preview", []))
                except Exception:
                    pass
            if hasattr(self, "lbl_editor_autosave"):
                self.lbl_editor_autosave.setText("✓ Auto-guardado")
                self.lbl_editor_autosave.setStyleSheet("color:#6ee7b7; font-size:11px; font-weight:700;")


    def _maybe_detect_clipboard_build(self, raw_txt: str) -> None:
        txt = (raw_txt or "").strip()
        if len(txt) < 12 or txt in self._dismissed_clip_build_fps:
            return
        if re.match(r"^https?://(?:www\.)?mobalytics\.gg/poe-2/(?:profile/[^/]+/)?builds/[^\s]+", txt, re.I):
            self._pending_clip_build_text = txt
            self._pending_clip_build_kind = "mobalytics"
            self.lbl_clip_build_msg.setText(f"🔗 Link de Mobalytics detectado: {txt[:64]}…")
            self.clip_build_banner.show()
        elif looks_like_pobbin_url(txt):
            self._pending_clip_build_text = txt
            self._pending_clip_build_kind = "pobbin"
            self.lbl_clip_build_msg.setText(f"📦 Link de pobb.in / PoB 2 detectado: {txt[:64]}…")
            self.clip_build_banner.show()
        elif txt.startswith("POE2B1:") or looks_like_pob_code(txt):
            self._pending_clip_build_text = txt
            self._pending_clip_build_kind = "code"
            self.lbl_clip_build_msg.setText("📦 Código de Build (POE2B1 / PoB 2) detectado en tu portapapeles.")
            self.clip_build_banner.show()


    def _import_detected_clipboard_build(self) -> None:
        txt = self._pending_clip_build_text
        kind = self._pending_clip_build_kind
        self.clip_build_banner.hide()
        if not txt:
            return
        self._dismissed_clip_build_fps.add(txt)
        self.tabs.setCurrentIndex(TAB_BUILDS)
        if kind == "mobalytics":
            self.txt_mobalytics_url.setText(txt)
            self._launch_mobalytics_webview_capture()
        elif kind == "pobbin":
            self.txt_mobalytics_url.setText(txt)
            self._import_pobbin_or_code_async(txt)
        else:
            if QApplication.instance():
                QApplication.clipboard().setText(txt)
            self._import_build_from_clipboard()

    def _import_pobbin_from_input_box(self) -> None:
        raw = (self.txt_mobalytics_url.text() or "").strip()
        if not raw and QApplication.instance():
            clip = (QApplication.clipboard().text() or "").strip()
            if looks_like_external_build_url(clip) or looks_like_pob_code(clip) or clip.startswith("<PathOfBuilding"):
                raw = clip
                self.txt_mobalytics_url.setText(clip)
        if not raw:
            QMessageBox.information(
                self,
                "Importar pobb.in / Maxroll / poe.ninja",
                "Pega un enlace de pobb.in, Maxroll (maxroll.gg/poe2/...), poe.ninja (poe.ninja/poe2/builds/...) "
                "o un código base64 de Path of Building 2 en la barra superior.",
            )
            return
        if not (looks_like_external_build_url(raw) or looks_like_pob_code(raw) or raw.startswith("<PathOfBuilding")):
            QMessageBox.warning(
                self,
                "Formato no reconocido",
                "Ese texto no parece un link de pobb.in / Maxroll / poe.ninja / pastebin ni un código PoB 2 válido.",
            )
            return
        self._import_pobbin_or_code_async(raw)

    def _import_pobbin_or_code_async(self, text_or_url: str) -> None:
        bridge = PobImportBridge(self)
        bridge.finished.connect(lambda g, s: self._register_imported_build(g, summary=s))
        bridge.failed.connect(
            lambda err: QMessageBox.warning(self, "Error importando build externa", err)
        )
        bridge.finished.connect(lambda *_: self._cleanup_bridge(bridge))
        bridge.failed.connect(lambda *_: self._cleanup_bridge(bridge))
        self._active_bridges.append(bridge)
        if looks_like_maxroll_url(text_or_url):
            src_lbl = "Maxroll"
        elif looks_like_poeninja_build_url(text_or_url):
            src_lbl = "poe.ninja"
        elif looks_like_pobbin_url(text_or_url):
            src_lbl = "pobb.in"
        else:
            src_lbl = "PoB 2"
        self.statusBar().showMessage(f"⏳ Descargando e importando build de {src_lbl}...", 8000)

        def _worker() -> None:
            try:
                guide = import_pob2_from_input(text_or_url)
                summary = f"Importado desde {src_lbl}"
                if not self._shutting_down:
                    bridge.finished.emit(guide, summary)
            except Exception as exc:
                if not self._shutting_down:
                    bridge.failed.emit(f"No se pudo importar la build:\n{exc}")

        threading.Thread(target=_worker, daemon=True, name="poe2_pobbin_import").start()


    def _dismiss_clipboard_build_banner(self) -> None:
        if self._pending_clip_build_text:
            self._dismissed_clip_build_fps.add(self._pending_clip_build_text)
        self.clip_build_banner.hide()


    def _save_current_editing_build(self) -> None:
        if not self._editing_build:
            return
        self._flush_build_editor_to_memory()
        b = self._editing_build
        if not any(x.id == b.id for x in self.builds):
            self.builds.append(b)
        if not any(x.id == self.settings.get("active_build_id") for x in self.builds):
            self.settings["active_build_id"] = b.id
        save_builds(self.builds)
        save_settings(self.settings)
        self._refresh_all_views()
        self.statusBar().showMessage(f"Build '{b.title}' guardada.")


    def _add_stage_to_editing_build(self) -> None:
        if not self._editing_build:
            return
        self._flush_stage_editor_to_memory()
        new_st = BuildStage(name=f"Etapa {len(self._editing_build.stages) + 1}", min_level=1, max_level=100)
        self._editing_build.stages.append(new_st)
        self.lst_stages.addItem(f"{new_st.name} (Nv.1-100)")
        self.lst_stages.setCurrentRow(len(self._editing_build.stages) - 1)


    def _remove_stage_from_editing_build(self) -> None:
        if not self._editing_build or len(self._editing_build.stages) <= 1:
            QMessageBox.information(self, "Etapas", "Cada build debe conservar al menos 1 etapa.")
            return
        row = self.lst_stages.currentRow()
        if 0 <= row < len(self._editing_build.stages):
            self._flush_build_editor_to_memory()
            self._editing_stage = None
            self._editing_build.stages.pop(row)
            save_builds(self.builds)
            self._load_build_into_editor(self._editing_build)
            self._refresh_all_views()


    def _create_blank_build(self) -> None:
        if self._editing_build is not None:
            self._flush_build_editor_to_memory()
        char = self._get_active_char()
        nb = BuildGuide(
            title="Nueva Build Personalizada",
            ascendancy=char.class_or_ascendancy,
            stages=[
                BuildStage(name="Campaña (1-45)", min_level=1, max_level=45),
                BuildStage(name="Endgame (46-100)", min_level=46, max_level=100),
            ],
        )
        self.builds.append(nb)
        self.settings["active_build_id"] = nb.id
        save_builds(self.builds)
        save_settings(self.settings)
        self._editing_build = nb
        self._editor_loaded_build_id = None
        self._refresh_all_views()


    def _set_selected_build_active(self) -> None:
        row = self.lst_builds.currentRow()
        if 0 <= row < len(self.builds):
            self.settings["active_build_id"] = self.builds[row].id
            save_settings(self.settings)
            if hasattr(self, "tree_viewer"):
                self.tree_viewer.reset_initial_focus()
            if hasattr(self, "_rescore_equipped_for_active_build"):
                self._rescore_equipped_for_active_build()
            self._refresh_all_views()
            self.tabs.setCurrentIndex(TAB_GUIDE)


    def _delete_selected_build(self) -> None:
        if len(self.builds) <= 1:
            QMessageBox.information(self, "Mis Builds", "Debes conservar al menos una build en la lista.")
            return
        row = self.lst_builds.currentRow()
        if 0 <= row < len(self.builds):
            b = self.builds[row]
            if QMessageBox.question(self, "Eliminar Build", f"¿Eliminar '{b.title}'?") == QMessageBox.StandardButton.Yes:
                deleted_id = b.id
                was_active = (self.settings.get("active_build_id") == deleted_id)
                was_editing = bool(self._editing_build and self._editing_build.id == deleted_id)
                self.builds.pop(row)
                if was_editing:
                    self._editing_build = None
                    self._editing_stage = None
                    self._editor_loaded_build_id = None
                # Mantener build activa si sigue existiendo; si se borr? la activa, elegir la más cercana.
                if was_active or not any(x.id == self.settings.get("active_build_id") for x in self.builds):
                    next_row = min(max(row, 0), len(self.builds) - 1)
                    self.settings["active_build_id"] = self.builds[next_row].id
                save_builds(self.builds)
                save_settings(self.settings)
                if hasattr(self, "tree_viewer"):
                    self.tree_viewer.reset_initial_focus()
                if hasattr(self, "_rescore_equipped_for_active_build"):
                    self._rescore_equipped_for_active_build()
                self._refresh_all_views()


    def _open_editing_build_url(self) -> None:
        url = self.ed_build_url.text().strip()
        if url:
            open_safe_url(url)


    def _capture_from_editing_build_url(self) -> None:
        url = self.ed_build_url.text().strip()
        if url:
            self.txt_mobalytics_url.setText(url)
        target_id = self._editing_build.id if self._editing_build is not None else None
        self._launch_mobalytics_webview_capture(target_build_id=target_id)


    def _export_editing_build_pob(self) -> None:
        if not self._editing_build:
            return
        self._flush_build_editor_to_memory()
        try:
            code = export_pob2_code(self._editing_build)
        except Exception as exc:
            QMessageBox.warning(self, "Exportar PoB2", f"No se pudo exportar la build:\n{exc}")
            return
        QApplication.clipboard().setText(code)
        self.show_snackbar("📤 Código PoB2 copiado al portapapeles (etapas, gemas y notas).", kind="success", duration_ms=4200)


    def _import_pob2_from_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Importar código PoB2",
            str(Path.home()),
            "PoB / Texto (*.txt *.xml *.pob);;Todos (*.*)",
        )
        if not path:
            return
        try:
            content = Path(path).read_text(encoding="utf-8", errors="ignore").strip()
            if not content:
                raise ValueError("El archivo está vacío.")
            guide = parse_pob2_code(content) if looks_like_pob_code(content) or "<PathOfBuilding" in content else parse_clipboard_build(content)
            guide.import_source = guide.import_source or "pob"
            self._register_imported_build(guide, summary="Importado desde archivo PoB2")
        except Exception as exc:
            QMessageBox.warning(self, "Importar PoB2", f"No se pudo importar el archivo:\n{exc}")


    def _capture_log(self, message: str) -> None:
        if not self._capture_log_path:
            return
        try:
            self._capture_log_path.parent.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().isoformat(timespec="seconds")
            with self._capture_log_path.open("a", encoding="utf-8") as handle:
                handle.write(f"{stamp} UI: {message}\n")
        except OSError:
            pass


    def _read_capture_stream(self, stream: str) -> None:
        if self._capture_proc is None:
            return
        data = (
            self._capture_proc.readAllStandardError()
            if stream == "stderr"
            else self._capture_proc.readAllStandardOutput()
        )
        text = bytes(data).decode("utf-8", errors="replace").strip()
        if text:
            self._capture_log(f"{stream}: {text[:4000]}")


    def _stop_capture_timers(self) -> None:
        for timer in (self._capture_timeout_timer, self._capture_kill_timer):
            if timer is not None and timer.isActive():
                timer.stop()
        self._capture_timeout_timer = None
        self._capture_kill_timer = None


    def _reset_capture_button(self) -> None:
        self.btn_open_mobalytics.setEnabled(True)
        self.btn_open_mobalytics.setText("⚡ Importar desde Mobalytics (1 Clic)")
        self._stop_capture_timers()
        self._capture_proc = None
        if self._temp_topmost_suspended:
            self._temp_topmost_suspended = False
            if self._suspended_was_fullscreen:
                self._app_display_mode = "fullscreen"
                self._suspended_was_fullscreen = False
            self._apply_app_overlay_presentation(show_now=self.isVisible())


    def _on_capture_timeout(self) -> None:
        proc = self._capture_proc
        if proc is None or proc.state() == QProcess.ProcessState.NotRunning:
            return
        self._capture_log("timeout: terminando subproceso de captura")
        self.statusBar().showMessage("⏳ La captura tardó demasiado; cerrando la ventana de Mobalytics...")
        proc.terminate()
        self._capture_kill_timer = QTimer(self)
        self._capture_kill_timer.setSingleShot(True)
        self._capture_kill_timer.setInterval(3000)
        self._capture_kill_timer.timeout.connect(self._force_kill_capture)
        self._capture_kill_timer.start()


    def _force_kill_capture(self) -> None:
        proc = self._capture_proc
        if proc is not None and proc.state() != QProcess.ProcessState.NotRunning:
            self._capture_log("timeout: kill() de emergencia")
            proc.kill()


    def _archive_failed_capture(self, raw_text: str, suffix: str) -> Optional[Path]:
        try:
            ensure_data_dir()
            logs_dir = DATA_DIR / "logs"
            logs_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            dest = logs_dir / f"mobalytics_import_{stamp}_{suffix}.json"
            dest.write_text(raw_text or "", encoding="utf-8")
            self._capture_log(f"artefacto de diagnóstico guardado en {dest}")
            return dest
        except OSError:
            return None


    @staticmethod
    def _describe_capture(payload: dict, known_uniques_available: bool) -> str:
        q = summarize_capture_quality(payload)
        pasivas = f"{q['passives']} pasivas"
        if q["tree_summary"] and not q["passives"]:
            pasivas += " (solo resumen del árbol; sin nodos para el mapa 1:1)"
        elif q["tree_summary"]:
            pasivas += f" (+{q['tree_summary']} resumen(es) de árbol)"
        text = (
            f"{q['stages']} etapa(s), {q['skills']} grupo(s) de gemas, "
            f"{pasivas}, {q['gear']} notas de equipo, "
            f"{q['evidence']} entidades de evidencia"
        )
        if q["warnings"]:
            text += " • AVISO: " + "; ".join(q["warnings"])
        if q["info"]:
            text += " • " + q["info"]
        if not known_uniques_available:
            text += " • catálogo de únicos no cargado: no se detectaron únicos"
        return text


    def _launch_mobalytics_webview_capture(self, target_build_id: Optional[str] = None) -> None:
        eff_target_id = target_build_id.strip() if isinstance(target_build_id, str) and target_build_id.strip() else None
        typed = (self.txt_mobalytics_url.text() or "").strip()
        if typed and (looks_like_external_build_url(typed) or looks_like_pob_code(typed) or typed.startswith("<PathOfBuilding")):
            self._import_pobbin_or_code_async(typed)
            return
        if self._capture_proc is not None and self._capture_proc.state() != QProcess.ProcessState.NotRunning:
            QMessageBox.information(self, "Mobalytics", "La ventana de captura de Mobalytics ya está abierta.")
            return

        webview_check = check_webview2_runtime()
        if not webview_check.ok:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle("Falta WebView2 Runtime")
            box.setText(webview_check.summary)
            box.setInformativeText(
                (webview_check.detail or "")
                + "\n\nPuedes instalar WebView2 y volver a intentar. El resto de la app sigue funcionando."
            )
            open_btn = box.addButton("Descargar WebView2", QMessageBox.ButtonRole.AcceptRole)
            box.addButton(QMessageBox.StandardButton.Close)
            box.exec()
            if box.clickedButton() == open_btn and webview_check.fix_url:
                open_safe_url(webview_check.fix_url)
            return

        url = self.txt_mobalytics_url.text().strip() or "https://mobalytics.gg/poe-2/builds"
        ensure_data_dir()
        logs_dir = DATA_DIR / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        self._capture_log_path = logs_dir / f"mobalytics_import_{stamp}.log"

        fd, temp_path = tempfile.mkstemp(prefix="poe2_moba_", suffix=".json")
        os.close(fd)
        self._capture_temp_file = temp_path
        self._capture_target_build_id = eff_target_id
        self._capture_log(f"lanzando captura: {url}")

        proc = QProcess(self)
        work_dir = (
            str(Path(sys.executable).resolve().parent)
            if getattr(sys, "frozen", False)
            else str(Path(__file__).resolve().parent.parent)
        )
        proc.setWorkingDirectory(work_dir)
        proc.finished.connect(self._on_mobalytics_capture_finished)
        proc.errorOccurred.connect(self._on_mobalytics_capture_error)
        proc.readyReadStandardOutput.connect(lambda: self._read_capture_stream("stdout"))
        proc.readyReadStandardError.connect(lambda: self._read_capture_stream("stderr"))
        self._capture_proc = proc

        self.btn_open_mobalytics.setEnabled(False)
        self.btn_open_mobalytics.setText("⏳ Ventana abierta...")
        # Bajar temporalmente Topmost para que la ventana de Mobalytics quede visible encima.
        if self._overlay_app_mode and not self._temp_topmost_suspended:
            self._temp_topmost_suspended = True
            self._suspended_was_fullscreen = (self._app_display_mode == "fullscreen")
            if self._suspended_was_fullscreen:
                self._app_display_mode = "floating"
            self._apply_app_overlay_presentation(show_now=self.isVisible())
            try:
                force_window_topmost(int(self.winId()), False)
            except Exception:
                pass
        args = ["--mobalytics-capture", url, temp_path, str(self._capture_log_path)] if getattr(sys, "frozen", False) else [
            "-m",
            "poe2_companion.webview_capture",
            url,
            temp_path,
            str(self._capture_log_path),
        ]
        proc.start(sys.executable, args)

        self._capture_timeout_timer = QTimer(self)
        self._capture_timeout_timer.setSingleShot(True)
        self._capture_timeout_timer.setInterval(10 * 60 * 1000)
        self._capture_timeout_timer.timeout.connect(self._on_capture_timeout)
        self._capture_timeout_timer.start()
        self.statusBar().showMessage(
            f"⏳ Captura de Mobalytics abierta. Si se queda esperando Cloudflare/login, "
            f"resuélvelo en la ventana; detalles: {self._capture_log_path}"
        )


    def _on_mobalytics_capture_error(self, error: QProcess.ProcessError) -> None:
        self._capture_log(f"error de QProcess al iniciar captura: {error}")
        self._capture_target_build_id = None
        self._reset_capture_button()
        temp_path = self._capture_temp_file
        self._capture_temp_file = None
        if temp_path and os.path.isfile(temp_path):
            try:
                Path(temp_path).unlink(missing_ok=True)
            except OSError:
                pass
        QMessageBox.warning(
            self,
            "Error al iniciar captura de Mobalytics",
            f"No se pudo lanzar el subproceso de captura (error={error}).\n"
            f"Log: {self._capture_log_path or 'sin log'}",
        )

    def _on_mobalytics_capture_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        status_value = getattr(exit_status, "value", exit_status)
        status_name = getattr(exit_status, "name", "")
        self._capture_log(
            f"subproceso finalizado: exit={exit_code}, status={status_value}, nombre={status_name}"
        )
        self._reset_capture_button()
        target_id = getattr(self, "_capture_target_build_id", None)
        self._capture_target_build_id = None

        temp_path = self._capture_temp_file
        self._capture_temp_file = None
        raw_txt = ""
        if temp_path and os.path.isfile(temp_path):
            try:
                raw_txt = Path(temp_path).read_text(encoding="utf-8").strip()
            except OSError as exc:
                self._capture_log(f"no se pudo leer el JSON de captura: {exc}")

        payload: dict = {}
        if raw_txt:
            try:
                payload = json.loads(raw_txt)
            except json.JSONDecodeError as exc:
                payload = {"status": "error", "reason": f"JSON de captura inválido: {exc}"}

        status = str(payload.get("status") or ("empty" if not raw_txt else "ok"))
        reason = str(payload.get("reason") or "")
        page_state = str(payload.get("page_state") or "desconocido")
        stages = payload.get("captured_stages") or []
        log_ref = self._capture_log_path or "sin log"

        if not raw_txt or status in {"error", "empty"} or not stages:
            detail = reason or "No se recibió ninguna etapa de la ventana de captura."
            archived = self._archive_failed_capture(raw_txt, "fallido")
            extra = f"\n\nEtapas: 0\nEstado de página: {page_state}\nLog: {log_ref}"
            if archived:
                extra += f"\nCaptura conservada: {archived}"
            QMessageBox.warning(
                self,
                "Captura de Mobalytics no completada",
                f"{detail}{extra}\n\n"
                "Revisa si hubo Cloudflare/login, si la URL es una build y si pulsaste "
                "'✅ Guardar y Cerrar' en la barra amarilla.",
            )
            if temp_path:
                try:
                    os.remove(temp_path)
                except OSError:
                    pass
            return

        if status == "partial":
            answer = QMessageBox.question(
                self,
                "Borrador parcial de Mobalytics",
                f"{reason}\n\nSe capturaron {len(stages)} etapa(s) antes del cierre. "
                "¿Quieres importarlas de todos modos?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                self._archive_failed_capture(raw_txt, "borrador_descartado")
                if temp_path:
                    try:
                        os.remove(temp_path)
                    except OSError:
                        pass
                return

        quality = summarize_capture_quality(payload)
        if not quality["complete"]:
            detail_lines = "\n".join(f"• {w}" for w in quality["warnings"]) or "• sin detalles"
            answer = QMessageBox.question(
                self,
                "Captura incompleta de Mobalytics",
                "La ventana guardó la captura, pero faltan datos jugables:\n\n"
                + detail_lines
                + f"\n\n{quality['stages']} etapa(s), {quality['skills']} grupo(s) de gemas, "
                + f"{quality['gear']} notas de equipo.\n"
                + "¿Quieres importarla de todos modos como borrador editable?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                self._archive_failed_capture(raw_txt, "incompleto_descartado")
                if temp_path:
                    try:
                        os.remove(temp_path)
                    except OSError:
                        pass
                return

        try:
            known_set = {u.name for u in self.trade_client.uniques}
            summary = self._describe_capture(payload, bool(known_set))
            self._capture_log(f"importando captura: {summary}")
            guide = build_from_webview_capture(payload, known_uniques=known_set)
            self._register_imported_build(guide, summary=summary, target_build_id=target_id)
        except Exception as exc:
            self._archive_failed_capture(raw_txt, "error_importacion")
            QMessageBox.warning(self, "Error al importar captura", f"No se pudo procesar la captura:\n{exc}\n\nLog: {log_ref}")
        finally:
            if temp_path:
                try:
                    os.remove(temp_path)
                except OSError:
                    pass


    def _import_build_from_clipboard(self) -> None:
        clip = QApplication.clipboard().text()
        if not clip or len(clip.strip()) < 15:
            QMessageBox.information(
                self,
                "Importar desde Portapapeles",
                "1. Abre tu build en Mobalytics en tu navegador.\n"
                "2. Pulsa Ctrl+A y Ctrl+C (o copia un código de Path of Building 2).\n"
                "3. Vuelve aquí y pulsa este botón.",
            )
            return
        try:
            stripped = clip.strip()
            if looks_like_pobbin_url(stripped):
                self.txt_mobalytics_url.setText(stripped)
                self._import_pobbin_or_code_async(stripped)
                return
            if stripped.startswith("POE2B1:") or stripped.startswith("{"):
                guide = decode_portable_build_code(stripped)
                self._register_imported_build(guide)
                return
            known_set = {u.name for u in self.trade_client.uniques}
            url_hint = self.txt_mobalytics_url.text().strip()
            guide = parse_clipboard_build(clip, source_url=url_hint, known_uniques=known_set)
            self._register_imported_build(guide)
        except Exception as e:
            QMessageBox.warning(self, "Error al importar", f"No se pudo interpretar el contenido copiado:\n{e}")


    @staticmethod
    def _build_fingerprint(guide: BuildGuide) -> str:
        payload = {
            "title": guide.title,
            "asc": guide.ascendancy,
            "class": guide.class_name,
            "stages": [
                {
                    "name": st.name,
                    "lvl": [st.min_level, st.max_level],
                    "skills": [s.main_skill for s in st.skills],
                    "passives": [ln for ln in st.passives if "Nodos Árbol IDs" in ln],
                    "gear": len(st.gear_notes),
                }
                for st in guide.stages
            ],
        }
        raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


    @staticmethod
    def _diff_build_guides(existing: BuildGuide, incoming: BuildGuide) -> list[str]:
        changes: list[str] = []
        if (existing.title or "") != (incoming.title or "") and incoming.title:
            changes.append(f"Título: '{existing.title}' → '{incoming.title}'")
        old_asc = canonical_ascendancy_name(existing.ascendancy)
        new_asc = canonical_ascendancy_name(incoming.ascendancy)
        if old_asc != new_asc and new_asc:
            changes.append(f"Ascendencia: {old_asc or '(vacía)'} → {new_asc}")
        if len(existing.stages) != len(incoming.stages):
            changes.append(f"Etapas: {len(existing.stages)} → {len(incoming.stages)}")
        old_sk = sum(len(st.skills) for st in existing.stages)
        new_sk = sum(len(st.skills) for st in incoming.stages)
        if old_sk != new_sk:
            changes.append(f"Grupos de gemas: {old_sk} → {new_sk}")
        old_nodes = sum(len(re.findall(r"\b\d{3,6}\b", " ".join(st.passives))) for st in existing.stages)
        new_nodes = sum(len(re.findall(r"\b\d{3,6}\b", " ".join(st.passives))) for st in incoming.stages)
        if old_nodes != new_nodes:
            changes.append(f"Nodos de árbol detectados: {old_nodes} → {new_nodes}")
        old_gear = sum(len(st.gear_notes) for st in existing.stages)
        new_gear = sum(len(st.gear_notes) for st in incoming.stages)
        if old_gear != new_gear:
            changes.append(f"Notas de equipo: {old_gear} → {new_gear}")
        if not changes:
            changes.append("Sin cambios estructurales detectados (se actualizará metadato/fuente).")
        return changes


    @staticmethod
    def _apply_imported_build(existing: BuildGuide, guide: BuildGuide, replace: bool) -> None:
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        if replace:
            # La recaptura trae los nodos reales del passiveTree; solo conserva los
            # anteriores si una etapa nueva viniera sin nodos (builds antiguas/PoB manual).
            previous_by_name = {
                st.name.strip().lower(): st for st in existing.stages if st.name.strip()
            }
            for new_stage in guide.stages:
                old_stage = previous_by_name.get(new_stage.name.strip().lower())
                if old_stage is None:
                    continue
                if not new_stage.passives and old_stage.passives:
                    new_stage.passives = list(old_stage.passives)
                if not new_stage.weapon_set1_nodes and old_stage.weapon_set1_nodes:
                    new_stage.weapon_set1_nodes = list(old_stage.weapon_set1_nodes)
                if not new_stage.weapon_set2_nodes and old_stage.weapon_set2_nodes:
                    new_stage.weapon_set2_nodes = list(old_stage.weapon_set2_nodes)
                # conserva notas manuales si la nueva viene vacía
                if not new_stage.gameplay_notes and old_stage.gameplay_notes:
                    new_stage.gameplay_notes = old_stage.gameplay_notes
            existing.title = guide.title or existing.title
            existing.class_name = guide.class_name or existing.class_name
            existing.ascendancy = canonical_ascendancy_name(guide.ascendancy) or existing.ascendancy
            existing.author = guide.author or existing.author
            existing.source_url = guide.source_url or existing.source_url
            existing.stages = guide.stages
            for field in ("combo_rotation", "quest_choices", "ascendancy_order", "key_mechanics"):
                new_value = getattr(guide, field)
                if new_value:
                    setattr(existing, field, new_value)
            existing.import_source = guide.import_source or existing.import_source or "mobalytics"
            existing.last_synced_at = now
            existing.source_fingerprint = BuildsTabMixin._build_fingerprint(existing)
            return

        # Fusión conservadora: no se pierden etapas curatoras por una recaptura parcial.
        known_names = {st.name.strip().lower() for st in existing.stages if st.name.strip()}
        for stage in guide.stages:
            key = stage.name.strip().lower()
            if key and key not in known_names:
                existing.stages.append(stage)
                known_names.add(key)
        for field in ("title", "class_name", "ascendancy", "author", "source_url"):
            new_value = getattr(guide, field)
            if new_value and not getattr(existing, field):
                setattr(existing, field, new_value)
        for field in ("combo_rotation", "quest_choices", "ascendancy_order", "key_mechanics"):
            new_value = getattr(guide, field)
            if new_value and not getattr(existing, field):
                setattr(existing, field, new_value)
        existing.import_source = guide.import_source or existing.import_source
        existing.last_synced_at = now
        existing.source_fingerprint = BuildsTabMixin._build_fingerprint(existing)


    @staticmethod
    def _canonical_build_url(url: str) -> str:
        raw = str(url or "").strip()
        if not raw:
            return ""
        try:
            parsed = urllib.parse.urlparse(raw if "://" in raw else f"https://{raw}")
        except Exception:
            return ""
        host = (parsed.hostname or "").strip().lower().removeprefix("www.")
        path = (parsed.path or "").strip().rstrip("/").lower()
        if not host or path in ("", "/builds", "/poe-2/builds", "/poe2/builds"):
            return ""
        return f"{host}{path}"


    @staticmethod
    def _canonical_build_title(title: str) -> str:
        norm = re.sub(r"\s+", " ", str(title or "").replace("\xa0", " ")).strip().lower()
        if norm in ("", "build importada de mobalytics", "build importada", "nueva build"):
            return ""
        return norm


    def _find_existing_build_match(
        self, guide: BuildGuide, target_build_id: str = ""
    ) -> Optional[BuildGuide]:
        tid = (target_build_id or "").strip()
        if tid:
            for b in self.builds:
                if b.id == tid:
                    return b
        norm_url = self._canonical_build_url(guide.source_url)
        if norm_url:
            for b in self.builds:
                if self._canonical_build_url(b.source_url) == norm_url:
                    return b
        norm_title = self._canonical_build_title(guide.title)
        if norm_title:
            for b in self.builds:
                if self._canonical_build_title(b.title) == norm_title:
                    return b
        return None


    def _register_imported_build(
        self,
        guide: BuildGuide,
        summary: str = "",
        target_build_id: Optional[str] = None,
    ) -> None:
        existing_match = self._find_existing_build_match(guide, target_build_id=target_build_id or "")

        if existing_match is not None:
            changes = self._diff_build_guides(existing_match, guide)
            msg = QMessageBox(self)
            msg.setWindowTitle("Build existente detectada")
            msg.setText(
                f"Ya existe esta build guardada:\n\n{existing_match.title}\n\n"
                f"Datos capturados ahora: {summary or f'{len(guide.stages)} etapa(s)'}\n\n"
                "Cambios detectados:\n- " + "\n- ".join(changes[:12]) + "\n\n"
                "¿Cómo quieres continuar?\n\n"
                "• Reemplazar etapas: actualiza gemas, equipo, nodos del árbol y ascendencia.\n"
                "• Fusionar sin borrar: solo añade etapas nuevas; conserva la build anterior."
            )
            btn_replace = msg.addButton("Reemplazar etapas", QMessageBox.ButtonRole.AcceptRole)
            btn_merge = msg.addButton("Fusionar sin borrar", QMessageBox.ButtonRole.ActionRole)
            btn_cancel = msg.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
            msg.exec()
            clicked = msg.clickedButton()
            if clicked is btn_cancel or clicked is None:
                self.statusBar().showMessage("Importación cancelada; la build existente no se tocó.")
                return
            self._apply_imported_build(existing_match, guide, replace=clicked is btn_replace)
            target_build = existing_match
        else:
            char = self._get_active_char()
            if char.name != "Exiliado" and not any(
                b.assigned_character.lower() == char.name.lower() for b in self.builds
            ):
                guide.assigned_character = char.name
            guide.import_source = guide.import_source or "mobalytics"
            guide.last_synced_at = datetime.now().strftime("%Y-%m-%d %H:%M")
            guide.source_fingerprint = self._build_fingerprint(guide)
            self.builds.append(guide)
            target_build = guide

        self.settings["active_build_id"] = target_build.id
        save_builds(self.builds)
        save_settings(self.settings)
        self._editing_build = target_build
        # El editor todavía muestra la build anterior; no volcar su contenido encima.
        self._editor_loaded_build_id = None
        self._refresh_all_views()
        detail = f" · {summary}" if summary else ""
        self.show_snackbar(
            f"✅ Build '{target_build.title}' lista ({len(target_build.stages)} etapas){detail}",
            kind="success",
            duration_ms=4200,
        )


    def _share_editing_build_code(self) -> None:
        build = self._editing_build or self._get_active_build()
        if build is None:
            return
        self._flush_build_editor_to_memory()
        code = encode_portable_build_code(build)
        if QApplication.instance():
            QApplication.clipboard().setText(code)
        self.show_snackbar(
            f"📤 Código portable de '{build.title}' copiado ({len(code)} car.). Compártelo en 'Mis Builds'.",
            kind="success",
            duration_ms=4200,
        )
