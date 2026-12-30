"""Pestaña Opciones, atajos, opacidad, backups y diagnóstico."""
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
    HIDEOUT_KEY_OPTIONS,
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
    create_desktop_shortcut,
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
from . import __version__
from .storage import BASE_DIR
from .ui_bridges import (
    CatalogLoaderBridge,
    MarketSearchBridge,
    UpdateCheckBridge,
    UpdateInstallBridge,
    WatchlistBatchBridge,
)
from .update_checker import (
    DEFAULT_UPDATE_REPO,
    UpdateCheckResult,
    check_for_updates,
    download_and_prepare_update,
    launch_update_installer,
)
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


class SettingsTabMixin:
    """Pestaña Opciones, atajos, opacidad, backups y diagnóstico."""

    def _create_settings_tab(self) -> QWidget:
        outer_page = QWidget()
        outer_lay = QVBoxLayout(outer_page)
        outer_lay.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background: transparent;")
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(12)

        grp_app = QGroupBox("Segundo Plano, Bandeja del Sistema y Cierre")
        ga_lay = QVBoxLayout(grp_app)
        self.chk_min_to_tray = QCheckBox(
            "Al pulsar la cruz (✕) de la ventana, pasar a 2do plano en la bandeja del sistema "
            "(mantiene activos el Overlay y F7 / F8 / F9; usa '⏻ Apagar App' para cerrar por completo)"
        )
        self.chk_min_to_tray.setChecked(bool(self.settings.get("minimize_to_tray_on_close", True)))
        self.chk_min_to_tray.toggled.connect(self._on_min_to_tray_toggled)
        ga_lay.addWidget(self.chk_min_to_tray)

        self.chk_auto_close = QCheckBox(
            "Apagar PoE 2 Companion automáticamente cuando cierres Path of Exile 2"
        )
        self.chk_auto_close.setChecked(bool(self.settings.get("auto_close_with_poe2", False)))
        self.chk_auto_close.toggled.connect(self._on_auto_close_toggled)
        ga_lay.addWidget(self.chk_auto_close)

        self.chk_auto_switch = QCheckBox(
            "Cambiar automáticamente de Build cuando Client.txt detecte que estás jugando con otro personaje"
        )
        self.chk_auto_switch.setChecked(bool(self.settings.get("auto_switch_build_by_character", True)))
        self.chk_auto_switch.toggled.connect(self._on_auto_switch_toggled)
        ga_lay.addWidget(self.chk_auto_switch)

        self.chk_auto_hover_ocr = QCheckBox(
            "👁️ Detectar mejoras de equipo automáticamente SIN TOCAR TECLAS al pasar el ratón en PoE 2 "
            "(OCR visual pasivo de Windows 10/11 — 100% legal, solo avisa si supera tu equipo registrado con F10)"
        )
        self.chk_auto_hover_ocr.setChecked(bool(self.settings.get("auto_hover_ocr", True)))
        self.chk_auto_hover_ocr.toggled.connect(self._on_auto_hover_ocr_toggled)
        ga_lay.addWidget(self.chk_auto_hover_ocr)

        self.chk_progression_toasts = QCheckBox(
            "🔔 Mostrar avisos discretos (sin robar foco) al cambiar de fase, entrar a zona con bono o llevar arma rezagada"
        )
        self.chk_progression_toasts.setChecked(bool(self.settings.get("show_progression_toasts", True)))
        self.chk_progression_toasts.toggled.connect(self._on_progression_toasts_toggled)
        ga_lay.addWidget(self.chk_progression_toasts)

        diag_row = QHBoxLayout()
        self.btn_runtime_diag = QPushButton("🩺 Diagnóstico del sistema")
        self.btn_runtime_diag.clicked.connect(self._show_runtime_diagnostics)
        diag_row.addWidget(self.btn_runtime_diag)
        self.btn_export_profile = QPushButton("📤 Exportar perfil (sin datos personales)")
        self.btn_export_profile.clicked.connect(self._export_safe_profile)
        diag_row.addWidget(self.btn_export_profile)
        diag_row.addWidget(QLabel("Comprueba WebView2/OCR/atajos/log y exporta build sin rutas ni historial personal."))
        diag_row.addStretch(1)
        ga_lay.addLayout(diag_row)

        self.txt_build_damage_override = QLineEdit(
            str(self.settings.get("build_damage_override", "") or "")
        )
        self.txt_build_damage_override.setPlaceholderText(
            "Ej.: fuego, rayo (vacío = detectar automáticamente)"
        )
        self.txt_build_damage_override.setToolTip(
            "Fija manualmente el daño buscado por la build. Útil en builds híbridas o cuando el auto-cálculo falla."
        )
        self.txt_build_damage_override.editingFinished.connect(self._on_build_damage_override_changed)
        dmg_form = QFormLayout()
        dmg_form.addRow("🎯 Daño buscado (override):", self.txt_build_damage_override)
        ga_lay.addLayout(dmg_form)
        lay.addWidget(grp_app)

        grp_log = QGroupBox("Conexión con Path of Exile 2 (Archivo Client.txt - 100% Legal)")
        gl_lay = QVBoxLayout(grp_log)
        p_row = QHBoxLayout()
        self.txt_client_path = QLineEdit(self.settings.get("client_txt_path", ""))
        p_row.addWidget(self.txt_client_path, 1)

        btn_browse = QPushButton("📂 Examinar...")
        btn_browse.clicked.connect(self._browse_client_txt)
        p_row.addWidget(btn_browse)

        btn_rescan = QPushButton("🔄 Re-escanear Personajes")
        btn_rescan.setObjectName("PrimaryBtn")
        btn_rescan.clicked.connect(self._apply_client_txt_path)
        p_row.addWidget(btn_rescan)
        gl_lay.addLayout(p_row)

        ign_row = QHBoxLayout()
        self.lbl_client_status = QLabel("")
        ign_row.addWidget(self.lbl_client_status, 1)
        btn_clear_ign = QPushButton("🧹 Limpiar personajes ignorados")
        btn_clear_ign.setToolTip("Permite volver a detectar desde Client.txt personajes que eliminaste antes.")
        btn_clear_ign.clicked.connect(self._clear_ignored_characters)
        ign_row.addWidget(btn_clear_ign)
        gl_lay.addLayout(ign_row)

        sz_row = QHBoxLayout()
        self.lbl_client_size = QLabel("📄 Client.txt: calculando...")
        self.lbl_client_size.setStyleSheet("color:#93c5fd; font-size:11px;")
        sz_row.addWidget(self.lbl_client_size, 1)
        self.btn_clean_client_txt = QPushButton("🧹 Limpiar al cerrar PoE 2")
        self.btn_clean_client_txt.setToolTip(
            "Si Client.txt crece demasiado (>200 MB), programa su recorte automático conservando los últimos 8 MB cuando cierres Path of Exile 2."
        )
        self.btn_clean_client_txt.clicked.connect(lambda: self._prompt_or_schedule_client_txt_cleanup(manual=True))
        sz_row.addWidget(self.btn_clean_client_txt)
        gl_lay.addLayout(sz_row)
        lay.addWidget(grp_log)

        grp_ov = QGroupBox("Overlay Completo (Encima del Juego sin Alt-Tab) y Atajos")
        ov_lay = QFormLayout(grp_ov)

        self.chk_app_overlay_topmost = QCheckBox(
            "📌 Mantener la App Completa siempre encima de PoE 2 (Modo Overlay sin bordes — sin Alt-Tab)"
        )
        self.chk_app_overlay_topmost.setChecked(bool(self.settings.get("app_overlay_always_on_top", True)))
        self.chk_app_overlay_topmost.toggled.connect(self._on_app_overlay_topmost_toggled)
        ov_lay.addRow(self.chk_app_overlay_topmost)

        self.chk_start_minimized_overlay = QCheckBox(
            "🚀 Arrancar directo en el Mini-HUD encima del juego (ocultar ventana grande al inicio)"
        )
        self.chk_start_minimized_overlay.setChecked(bool(self.settings.get("start_minimized_to_overlay", False)))
        self.chk_start_minimized_overlay.toggled.connect(self._on_start_minimized_overlay_toggled)
        ov_lay.addRow(self.chk_start_minimized_overlay)

        self.cmb_app_overlay_mode = QComboBox()
        self.cmb_app_overlay_mode.addItem("◱ Expandido Flotante", "floating")
        self.cmb_app_overlay_mode.addItem("⛶ Pantalla Completa Superpuesta", "fullscreen")
        idx_am = self.cmb_app_overlay_mode.findData(self._app_display_mode)
        if idx_am >= 0:
            self.cmb_app_overlay_mode.setCurrentIndex(idx_am)
        self.cmb_app_overlay_mode.currentIndexChanged.connect(self._on_app_overlay_mode_combo_changed)
        ov_lay.addRow("Tamaño al abrir la App Superpuesta:", self.cmb_app_overlay_mode)

        app_op_row = QHBoxLayout()
        self.sld_app_opacity = QSlider(Qt.Orientation.Horizontal)
        self.sld_app_opacity.setRange(72, 100)
        self.sld_app_opacity.setValue(int(round(self._app_overlay_opacity * 100)))
        self.sld_app_opacity.setToolTip(
            "100% desactiva la transparencia por software de Windows (WS_EX_LAYERED) para máximos FPS en PoE 2 y en la app."
        )
        self.sld_app_opacity.valueChanged.connect(self._on_app_opacity_changed)
        app_op_row.addWidget(self.sld_app_opacity, 1)
        init_op_pct = self.sld_app_opacity.value()
        self.lbl_app_opacity_val = QLabel(
            "100% (Máx. FPS)" if init_op_pct >= 100 else f"{init_op_pct}% (transparencia)"
        )
        app_op_row.addWidget(self.lbl_app_opacity_val)
        ov_lay.addRow("Opacidad de la App Completa:", app_op_row)

        self.btn_max_perf = QPushButton(
            "⚡ Activar Modo Rendimiento Máximo (100% opaco + sin capturas OCR)"
        )
        self.btn_max_perf.setToolTip(
            "Fija la App Completa al 100% opaca (sin composición por CPU) y desactiva las capturas OCR pasivas; F9/F10/Ctrl+C siguen funcionando."
        )
        self.btn_max_perf.clicked.connect(self._apply_max_performance_mode)
        ov_lay.addRow("Rendimiento / FPS:", self.btn_max_perf)

        fa_hk_row = QHBoxLayout()
        self.cmb_full_app_hotkey = QComboBox()
        for k_opt in FULL_APP_KEY_OPTIONS.keys():
            self.cmb_full_app_hotkey.addItem(k_opt, k_opt)
        self.cmb_full_app_hotkey.addItem("Desactivado", "Desactivado")
        cur_fa_hk = str(self.settings.get("full_app_hotkey", "Alt+P") or "Alt+P")
        idx_fa_hk = self.cmb_full_app_hotkey.findData(cur_fa_hk)
        if idx_fa_hk >= 0:
            self.cmb_full_app_hotkey.setCurrentIndex(idx_fa_hk)
        self.cmb_full_app_hotkey.currentIndexChanged.connect(self._on_full_app_hotkey_changed)
        fa_hk_row.addWidget(self.cmb_full_app_hotkey)
        fa_hk_row.addWidget(QLabel("← Abre/oculta la App Completa encima de PoE 2 (Esc vuelve al juego)"))
        fa_hk_row.addStretch(1)
        ov_lay.addRow("Tecla App Completa (sin tabular):", fa_hk_row)

        op_row = QHBoxLayout()
        self.sld_opacity = QSlider(Qt.Orientation.Horizontal)
        self.sld_opacity.setRange(45, 100)
        self.sld_opacity.setValue(int(float(self.settings.get("overlay_opacity", 0.90)) * 100))
        self.sld_opacity.valueChanged.connect(self._on_opacity_changed)
        op_row.addWidget(self.sld_opacity, 1)
        self.lbl_opacity_val = QLabel(f"{self.sld_opacity.value()}%")
        op_row.addWidget(self.lbl_opacity_val)
        ov_lay.addRow("Opacidad del Mini-HUD:", op_row)

        btn_reset_pos = QPushButton("🎯 Centrar / Resetear todas las ventanas (App + Mini-HUD)")
        btn_reset_pos.clicked.connect(self._reset_all_window_geometries)
        ov_lay.addRow("Posición:", btn_reset_pos)

        self.chk_overlay_auto_hide_blur = QCheckBox(
            "🌙 Auto-ocultar Mini-HUD cuando PoE 2 y la app pierden foco (ej. Discord / navegador)"
        )
        self.chk_overlay_auto_hide_blur.setChecked(bool(self.settings.get("overlay_auto_hide_on_blur", False)))
        self.chk_overlay_auto_hide_blur.toggled.connect(self._on_overlay_auto_hide_blur_toggled)
        ov_lay.addRow(self.chk_overlay_auto_hide_blur)

        hk_row = QHBoxLayout()
        self.cmb_price_hotkey = QComboBox()
        for k_opt in PRICE_CHECK_KEY_OPTIONS.keys():
            self.cmb_price_hotkey.addItem(k_opt, k_opt)
        cur_hk = str(self.settings.get("price_check_hotkey", "F9") or "F9")
        idx_hk = self.cmb_price_hotkey.findData(cur_hk)
        if idx_hk >= 0:
            self.cmb_price_hotkey.setCurrentIndex(idx_hk)
        self.cmb_price_hotkey.currentTextChanged.connect(self._on_price_hotkey_changed)
        hk_row.addWidget(self.cmb_price_hotkey)
        hk_row.addWidget(QLabel("← Pon el ratón sobre cualquier ítem en PoE 2 y pulsa esta tecla"))
        hk_row.addStretch(1)
        ov_lay.addRow("Tecla Evaluador 1-Clic:", hk_row)

        eq_hk_row = QHBoxLayout()
        self.cmb_equip_hotkey = QComboBox()
        for k_opt in EQUIP_KEY_OPTIONS.keys():
            self.cmb_equip_hotkey.addItem(k_opt, k_opt)
        cur_eq_hk = str(self.settings.get("equip_register_hotkey", "F10") or "F10")
        idx_eq_hk = self.cmb_equip_hotkey.findData(cur_eq_hk)
        if idx_eq_hk >= 0:
            self.cmb_equip_hotkey.setCurrentIndex(idx_eq_hk)
        self.cmb_equip_hotkey.currentTextChanged.connect(self._on_equip_hotkey_changed)
        eq_hk_row.addWidget(self.cmb_equip_hotkey)
        eq_hk_row.addWidget(QLabel("← Fija la pieza equipada bajo el ratón (también puedes usar '🎯 Escanear Mi Equipo')"))
        eq_hk_row.addStretch(1)
        ov_lay.addRow("Tecla Fijar Equipo:", eq_hk_row)

        ho_hk_row = QHBoxLayout()
        self.cmb_hideout_hotkey = QComboBox()
        for k_opt in HIDEOUT_KEY_OPTIONS.keys():
            self.cmb_hideout_hotkey.addItem(k_opt, k_opt)
        cur_ho_hk = str(self.settings.get("hideout_hotkey", "F5") or "F5")
        idx_ho_hk = self.cmb_hideout_hotkey.findData(cur_ho_hk)
        if idx_ho_hk >= 0:
            self.cmb_hideout_hotkey.setCurrentIndex(idx_ho_hk)
        self.cmb_hideout_hotkey.currentTextChanged.connect(self._on_hideout_hotkey_changed)
        ho_hk_row.addWidget(self.cmb_hideout_hotkey)
        ho_hk_row.addWidget(QLabel("← Envía /hideout en 1 tecla solo cuando PoE 2 está abierto (100% ToS)"))
        ho_hk_row.addStretch(1)
        ov_lay.addRow("Atajo /hideout:", ho_hk_row)

        pal_hk_row = QHBoxLayout()
        self.cmb_palette_hotkey = QComboBox()
        for k_opt in PALETTE_KEY_OPTIONS:
            self.cmb_palette_hotkey.addItem(k_opt, k_opt)
        cur_pal_hk = str(self.settings.get("palette_hotkey", "Ctrl+K") or "Ctrl+K")
        idx_pal_hk = self.cmb_palette_hotkey.findData(cur_pal_hk)
        if idx_pal_hk >= 0:
            self.cmb_palette_hotkey.setCurrentIndex(idx_pal_hk)
        self.cmb_palette_hotkey.currentIndexChanged.connect(self._on_palette_hotkey_changed)
        pal_hk_row.addWidget(self.cmb_palette_hotkey)
        pal_hk_row.addWidget(QLabel("← Abre el Buscador Universal dentro de la app"))
        pal_hk_row.addStretch(1)
        ov_lay.addRow("Tecla Buscador Universal:", pal_hk_row)

        self.lbl_hotkey_conflicts = QLabel("✅ Comprobando atajos...")
        self.lbl_hotkey_conflicts.setWordWrap(True)
        self.lbl_hotkey_conflicts.setStyleSheet(
            "color:#86efac; background:#0d291b; border:1px solid #166534; "
            "border-radius:6px; padding:4px 8px; font-size:11px; font-weight:600;"
        )
        ov_lay.addRow("Estado de atajos:", self.lbl_hotkey_conflicts)
        lay.addWidget(grp_ov)

        grp_tr = QGroupBox("API Oficial de Mercado de PoE 2")
        tr_lay = QFormLayout(grp_tr)
        poe_row = QHBoxLayout()
        self.txt_poesessid = QLineEdit(self.settings.get("poesessid", ""))
        self.txt_poesessid.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_poesessid.setPlaceholderText(
            "Opcional — Se guarda cifrado para este usuario de Windows; no se requiere para tasar objetos"
        )
        poe_row.addWidget(self.txt_poesessid, 1)
        btn_save_sess = QPushButton("Guardar")
        btn_save_sess.clicked.connect(self._save_poesessid)
        poe_row.addWidget(btn_save_sess)
        tr_lay.addRow("POESESSID (Opcional):", poe_row)

        btn_refresh_cat = QPushButton("🔄 Actualizar Ligas y Catálogo desde pathofexile.com")
        btn_refresh_cat.clicked.connect(lambda: self._start_catalog_load(force_refresh=True))
        tr_lay.addRow("Catálogo:", btn_refresh_cat)
        lay.addWidget(grp_tr)

        grp_ov_sec = QGroupBox("🧩 Bloques visibles en Overlay (F7) y Alertas")
        os_lay = QGridLayout(grp_ov_sec)
        cur_secs = dict(self.settings.get("overlay_sections") or {})
        self._overlay_section_checks: dict[str, QCheckBox] = {}
        for i, (sk, lbl) in enumerate((
            ("stage_bar", "Barra de Fase (◀ Etapa ▶)"),
            ("next_passive", "Línea 'Ahora (Prioridades)'"),
            ("tabs_body", "Pestañas (Prioridades / Equipo / Gemas)"),
            ("farming_strip", "Barra compacta de Farmeo"),
        )):
            cb = QCheckBox(lbl)
            cb.setChecked(bool(cur_secs.get(sk, True)))
            cb.toggled.connect(self._on_overlay_sections_changed)
            self._overlay_section_checks[sk] = cb
            os_lay.addWidget(cb, i // 2, i % 2)
        self.chk_trade_whisper_sound = QCheckBox("🔔 Sonido al recibir susurro de compra (Trade)")
        self.chk_trade_whisper_sound.setChecked(bool(self.settings.get("trade_whisper_sound", True)))
        self.chk_trade_whisper_sound.toggled.connect(self._on_trade_whisper_sound_toggled)
        os_lay.addWidget(self.chk_trade_whisper_sound, 2, 0, 1, 2)

        app_snd_row = QHBoxLayout()
        app_snd_row.setSpacing(8)
        app_snd_row.addWidget(QLabel("🔊 Volumen alertas App:"))
        init_app_vol = max(0, min(100, int(self.settings.get("app_sound_volume", 75) or 0)))
        self.sld_app_sound_vol = QSlider(Qt.Orientation.Horizontal)
        self.sld_app_sound_vol.setRange(0, 100)
        self.sld_app_sound_vol.setValue(init_app_vol)
        self.lbl_app_sound_vol = QLabel(f"{init_app_vol}%" if init_app_vol > 0 else "Silencio")
        self.lbl_app_sound_vol.setMinimumWidth(52)
        self.btn_test_app_sound = QPushButton("▶ Probar")
        self.btn_test_app_sound.setToolTip("Reproduce el sonido de alerta al volumen actual")
        self.btn_test_app_sound.clicked.connect(self._play_test_app_sound)
        self._app_sound_preview_timer = QTimer(self)
        self._app_sound_preview_timer.setSingleShot(True)
        self._app_sound_preview_timer.setInterval(140)
        self._app_sound_preview_timer.timeout.connect(
            lambda: self._play_app_sound("whisper")
        )
        self.sld_app_sound_vol.valueChanged.connect(self._on_app_sound_vol_changed)
        app_snd_row.addWidget(self.sld_app_sound_vol, 1)
        app_snd_row.addWidget(self.lbl_app_sound_vol)
        app_snd_row.addWidget(self.btn_test_app_sound)
        os_lay.addLayout(app_snd_row, 3, 0, 1, 2)
        lay.addWidget(grp_ov_sec)

        grp_bk = QGroupBox("📦 Backup Personal y Asistente de Inicio")
        bk_lay = QHBoxLayout(grp_bk)
        btn_bk_exp = QPushButton("📦 Exportar Backup (.zip)")
        btn_bk_exp.setToolTip("Guarda builds, personajes, filtro personalizado e historial (sin POESESSID).")
        btn_bk_exp.clicked.connect(self._export_personal_backup_dialog)
        bk_lay.addWidget(btn_bk_exp)
        btn_bk_imp = QPushButton("📥 Restaurar Backup (.zip)")
        btn_bk_imp.clicked.connect(self._import_personal_backup_dialog)
        bk_lay.addWidget(btn_bk_imp)
        btn_bk_wiz = QPushButton("🚀 Abrir Asistente (3 pasos)")
        btn_bk_wiz.clicked.connect(self._open_quick_setup_wizard)
        bk_lay.addWidget(btn_bk_wiz)
        btn_shortcut = QPushButton("📌 Crear acceso directo en Escritorio")
        btn_shortcut.setToolTip("Crea un acceso directo .lnk de PoE 2 Companion en tu Escritorio de Windows.")
        btn_shortcut.clicked.connect(self._create_desktop_shortcut_clicked)
        bk_lay.addWidget(btn_shortcut)
        bk_lay.addStretch(1)
        lay.addWidget(grp_bk)

        grp_upd = QGroupBox(f"🚀 Actualizaciones de la App (versión actual: v{__version__})")
        upd_lay = QFormLayout(grp_upd)
        upd_row = QHBoxLayout()
        self.txt_update_feed_url = QLineEdit(str(self.settings.get("update_feed_url", DEFAULT_UPDATE_REPO) or DEFAULT_UPDATE_REPO))
        self.txt_update_feed_url.setPlaceholderText("GitHub 'usuario/repo' o URL de JSON de releases")
        self.txt_update_feed_url.editingFinished.connect(self._save_update_feed_url)
        upd_row.addWidget(self.txt_update_feed_url, 1)
        self.btn_check_updates = QPushButton("🔄 Buscar actualizaciones")
        self.btn_check_updates.clicked.connect(self._check_updates_async)
        upd_row.addWidget(self.btn_check_updates)
        upd_lay.addRow("Fuente:", upd_row)

        self.chk_auto_check_updates = QCheckBox("Comprobar actualizaciones automáticamente al iniciar")
        self.chk_auto_check_updates.setChecked(bool(self.settings.get("auto_check_updates", True)))
        self.chk_auto_check_updates.toggled.connect(self._on_auto_check_updates_toggled)
        upd_lay.addRow("", self.chk_auto_check_updates)

        upd_st_row = QHBoxLayout()
        self.lbl_update_status = QLabel("Sin comprobar en esta sesión.")
        self.lbl_update_status.setWordWrap(True)
        self.lbl_update_status.setStyleSheet("color:#a9a192; font-size:11px;")
        upd_st_row.addWidget(self.lbl_update_status, 1)
        self.btn_install_update_now = QPushButton("⚡ Actualizar y reiniciar ahora")
        self.btn_install_update_now.setObjectName("SuccessBtn")
        self.btn_install_update_now.hide()
        self.btn_install_update_now.clicked.connect(self._start_auto_update_install)
        upd_st_row.addWidget(self.btn_install_update_now)
        self.btn_open_update_download = QPushButton("🌐 Ver en GitHub")
        self.btn_open_update_download.hide()
        self.btn_open_update_download.clicked.connect(
            lambda: open_safe_url(self._last_update_download_url) if getattr(self, "_last_update_download_url", "") else None
        )
        upd_st_row.addWidget(self.btn_open_update_download)
        upd_lay.addRow("Estado:", upd_st_row)

        self.lbl_update_notes = QLabel("")
        self.lbl_update_notes.setWordWrap(True)
        self.lbl_update_notes.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_update_notes.setStyleSheet(
            "background:#131622; border:1px solid #2e354a; border-radius:6px; padding:7px 10px; "
            "color:#d6cfc2; font-size:11px;"
        )
        self.lbl_update_notes.hide()
        upd_lay.addRow("Novedades:", self.lbl_update_notes)

        self.prg_update_download = QProgressBar()
        self.prg_update_download.setRange(0, 100)
        self.prg_update_download.setValue(0)
        self.prg_update_download.setFixedHeight(16)
        self.prg_update_download.hide()
        upd_lay.addRow("", self.prg_update_download)
        lay.addWidget(grp_upd)

        lay.addStretch(1)
        scroll.setWidget(page)
        outer_lay.addWidget(scroll)
        return outer_page


    def _export_safe_profile(self) -> None:
        """Exporta build/ajustes de UI sin datos personales (sin rutas, log, historial de chat, precios)."""
        from PySide6.QtWidgets import QFileDialog
        import json, time
        build = self._get_active_build()
        if not build:
            QMessageBox.information(self, "Exportar perfil", "No hay build activa para exportar.")
            return
        safe_name = "".join(c for c in (build.title or "build")[:24] if c.isalnum() or c in (" ", "-", "_")).strip().replace(" ", "_")
        path, _ = QFileDialog.getSaveFileName(self, "Exportar perfil seguro", f"poe2_profile_{safe_name}.json", "JSON (*.json)")
        if not path:
            return
        payload = {
            "format": "poe2-companion-profile-v1",
            "exported_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "app_version": "2.0.0",
            "build": build.to_dict(),
            "ui_preferences": {
                "overlay_opacity": self.settings.get("overlay_opacity", 0.9),
                "overlay_locked": self.settings.get("overlay_locked", False),
                "overlay_show_gear": self.settings.get("overlay_show_gear", True),
                "overlay_show_alerts": self.settings.get("overlay_show_alerts", True),
                "auto_stage_by_level": self.settings.get("auto_stage_by_level", True),
            },
            "note": "Sin settings.json, sin rutas de Client.txt, sin chat/log, sin precios/cache personal.",
        }
        Path(path).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        self.statusBar().showMessage(f"Perfil exportado (sin datos personales): {path}", 8000)


    def _refresh_hotkeys_status_message(self, registered: Optional[list[str]] = None) -> None:
        labels = registered if registered is not None else list(getattr(self.hotkey_filter, "registered_labels", []))
        issues = list(getattr(self.hotkey_filter, "registration_issues", []))
        msg = f"Atajos activos: {', '.join(labels) or 'Ninguno'}"
        if issues:
            msg += " | ⚠️ No disponibles: " + ", ".join(issues)
        ocr_state = "ON" if bool(self.settings.get("auto_hover_ocr", True)) and getattr(self.ocr_watcher, "enabled", False) else "OFF"
        if getattr(self.ocr_watcher, "is_available", None) is False:
            ocr_state = "NO DISPONIBLE"
        msg += f"  •  Auto-Mejoras OCR: {ocr_state}"
        eq_lbl = str(self.settings.get("equip_register_hotkey", "F10") or "F10")
        msg += f"  •  {eq_lbl} o Escaneo Ctrl+C fija tu equipo  •  Esc / F7 oculta y vuelve a la misma pestaña | '⏻ Apagar' cierra todo"
        self.statusBar().showMessage(msg)
        self._update_status_bar_hotkeys()
        self._update_hotkey_conflict_badge()


    def _on_ocr_availability_changed(self, ok: bool, reason: str = "") -> None:
        # Slot llamado desde hilo worker (señal Qt) y también al probe manual.
        if hasattr(self, "ocr_watcher"):
            self.ocr_watcher.apply_availability_result(ok, reason)
        if not ok:
            self.settings["auto_hover_ocr"] = False
            save_settings(self.settings)
            if hasattr(self, "chk_auto_hover_ocr"):
                self.chk_auto_hover_ocr.blockSignals(True)
                self.chk_auto_hover_ocr.setChecked(False)
                self.chk_auto_hover_ocr.setEnabled(False)
                self.chk_auto_hover_ocr.setToolTip(reason or "OCR pasivo no disponible en este equipo.")
                self.chk_auto_hover_ocr.blockSignals(False)
            self.statusBar().showMessage(
                "⚠️ OCR pasivo desactivado: "
                + (reason or "Windows OCR no disponible")
                + " | F9/F10 por portapapeles siguen funcionando."
            )
            return
        # Disponible: si el usuario ya lo tenía activado, mantenerlo.
        if hasattr(self, "chk_auto_hover_ocr"):
            self.chk_auto_hover_ocr.setEnabled(True)
            self.chk_auto_hover_ocr.setToolTip(
                "OCR visual pasivo de Windows 10/11. Si no está disponible, usa F9/F10 manuales."
            )
        self._refresh_hotkeys_status_message()


    def _on_price_hotkey_changed(self, new_key: str) -> None:
        if not new_key:
            return
        self.settings["price_check_hotkey"] = new_key
        save_settings(self.settings)
        eq_key = str(self.settings.get("equip_register_hotkey", "F10") or "F10")
        fa_key = str(self.settings.get("full_app_hotkey", "Alt+P") or "Alt+P")
        ho_key = str(self.settings.get("hideout_hotkey", "F5") or "F5")
        registered = self.hotkey_filter.register_defaults(
            price_key_label=new_key, equip_key_label=eq_key, full_app_key_label=fa_key, hideout_key_label=ho_key
        )
        issues = list(getattr(self.hotkey_filter, "registration_issues", []))
        self._refresh_hotkeys_status_message(registered)
        if issues:
            QMessageBox.warning(
                self,
                "Atajos no disponibles",
                "Algunos atajos no se pudieron registrar (otra app los está usando):\n\n- "
                + "\n- ".join(issues)
                + "\n\nPuedes cambiar las teclas en Ajustes o usar '🎯 Escanear Mi Equipo (Ctrl+C)'.",
            )


    def _on_equip_hotkey_changed(self, new_key: str) -> None:
        if not new_key or new_key not in EQUIP_KEY_OPTIONS:
            return
        self.settings["equip_register_hotkey"] = new_key
        save_settings(self.settings)
        p_key = str(self.settings.get("price_check_hotkey", "F9") or "F9")
        fa_key = str(self.settings.get("full_app_hotkey", "Alt+P") or "Alt+P")
        ho_key = str(self.settings.get("hideout_hotkey", "F5") or "F5")
        registered = self.hotkey_filter.register_defaults(
            price_key_label=p_key, equip_key_label=new_key, full_app_key_label=fa_key, hideout_key_label=ho_key
        )
        issues = list(getattr(self.hotkey_filter, "registration_issues", []))
        self._refresh_hotkeys_status_message(registered)
        if issues:
            QMessageBox.warning(
                self,
                "Atajos no disponibles",
                "Algunos atajos no se pudieron registrar (otra app los está usando):\n\n- "
                + "\n- ".join(issues)
                + "\n\nTambién puedes usar '🎯 Escanear Mi Equipo (Ctrl+C)' sin necesidad de atajos.",
            )


    def _on_opacity_changed(self, val: int) -> None:
        self.lbl_opacity_val.setText(f"{val}%")
        op = round(val / 100.0, 2)
        self.overlay.setWindowOpacity(op)
        if hasattr(self.overlay, "sld_mini_opacity"):
            self.overlay.sld_mini_opacity.blockSignals(True)
            self.overlay.sld_mini_opacity.setValue(
                max(self.overlay.sld_mini_opacity.minimum(), min(self.overlay.sld_mini_opacity.maximum(), int(val)))
            )
            self.overlay.sld_mini_opacity.blockSignals(False)
        self.settings["overlay_opacity"] = op
        self._schedule_save_settings()


    def _on_palette_hotkey_changed(self, idx: int) -> None:
        if self._updating_ui_programmatically or idx < 0:
            return
        new_key = str(self.cmb_palette_hotkey.itemData(idx) or "Ctrl+K")
        self.settings["palette_hotkey"] = new_key
        save_settings(self.settings)
        if hasattr(self, "sc_palette"):
            self.sc_palette.setKey(
                QKeySequence() if new_key.lower() == "desactivado" else QKeySequence(new_key)
            )
        self._update_status_bar_hotkeys()
        self._update_hotkey_conflict_badge()
        self.show_snackbar(
            f"🔎 Buscador Universal actualizado a: {new_key}", kind="info", duration_ms=3000
        )


    def _apply_overlay_blur_auto_hide(self, relevant_focus: bool) -> None:
        """Oculta/restaura el Mini-HUD por pérdida de foco sin tocar settings['overlay_visible']."""
        if not bool(self.settings.get("overlay_auto_hide_on_blur", False)):
            if getattr(self, "_overlay_hidden_by_blur", False):
                self._overlay_hidden_by_blur = False
                if (
                    self.settings.get("overlay_visible", True)
                    and not getattr(self, "_overlay_hidden_for_fullscreen", False)
                    and not (self.isVisible() and not self.isMinimized())
                ):
                    self.overlay.show()
            return
        if not relevant_focus:
            if self.overlay.isVisible():
                self.overlay.hide()
                self._overlay_hidden_by_blur = True
        else:
            if getattr(self, "_overlay_hidden_by_blur", False):
                self._overlay_hidden_by_blur = False
                if (
                    self.settings.get("overlay_visible", True)
                    and not getattr(self, "_overlay_hidden_for_fullscreen", False)
                    and not (self.isVisible() and not self.isMinimized())
                ):
                    self.overlay.show()


    def _on_overlay_auto_hide_blur_toggled(self, checked: bool) -> None:
        enabled = bool(checked)
        self.settings["overlay_auto_hide_on_blur"] = enabled
        save_settings(self.settings)
        if hasattr(self, "chk_overlay_auto_hide_blur"):
            self.chk_overlay_auto_hide_blur.blockSignals(True)
            self.chk_overlay_auto_hide_blur.setChecked(enabled)
            self.chk_overlay_auto_hide_blur.blockSignals(False)
        if hasattr(self.overlay, "set_auto_hide_blur_checked"):
            self.overlay.set_auto_hide_blur_checked(enabled)
        if not enabled:
            self._apply_overlay_blur_auto_hide(True)
        self.show_snackbar(
            "🌙 Auto-ocultar Mini-HUD activado (se esconde fuera de PoE 2)."
            if enabled
            else "🌙 Auto-ocultar Mini-HUD desactivado.",
            kind="info",
            duration_ms=3000,
        )


    def _reset_all_window_geometries(self) -> None:
        """Centra MainWindow y devuelve el Mini-HUD a (30, 80) en el monitor principal."""
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            w = min(1240, max(920, avail.width() - 40))
            h = min(800, max(600, avail.height() - 40))
            x = avail.x() + max(0, (avail.width() - w) // 2)
            y = avail.y() + max(0, (avail.height() - h) // 2)
            rect = QRect(x, y, w, h)
            self._floating_geometry = QRect(rect)
            self._normal_geometry = QRect(rect)
            self.settings["app_floating_rect"] = [x, y, w, h]
            self.settings["app_normal_rect"] = [x, y, w, h]
            if not self.isMaximized() and self._app_display_mode != "fullscreen":
                self.setGeometry(rect)
        self.settings["overlay_locked"] = False
        self.settings["overlay_width"] = 0
        self.settings["overlay_height"] = 0
        self.settings["overlay_x"] = 30
        self.settings["overlay_y"] = 80
        for pkey, attr in (
            ("upgrade_popup_pos", "upgrade_popup"),
            ("waystone_popup_pos", "waystone_popup"),
            ("price_toast_pos", "price_toast_popup"),
            ("whisper_popup_pos", "trade_whisper_popup"),
        ):
            self.settings[pkey] = []
            pop = getattr(self, attr, None)
            if pop is not None and hasattr(pop, "set_saved_position"):
                pop.set_saved_position(None)
        self._overlay_hidden_by_blur = False
        save_settings(self.settings)
        if hasattr(self.overlay, "set_position_locked"):
            self.overlay.set_position_locked(False)
        self.overlay.move(30, 80)
        if not (self.isVisible() and not self.isMinimized()):
            self.overlay.show()
        self._on_overlay_moved(30, 80)
        self._sync_header_toggle_buttons()
        self.show_snackbar(
            "🎯 Ventanas centradas y restablecidas en el monitor principal.",
            kind="success",
            duration_ms=3400,
        )


    def _save_current_mode_geometry(self) -> None:
        if self.isMaximized() or self.isMinimized():
            return
        if self.width() < 900 or self.height() < 580:
            return
        geo = QRect(self.geometry())
        if self._overlay_app_mode:
            if self._app_display_mode == "floating":
                self._floating_geometry = geo
                self.settings["app_floating_rect"] = [geo.x(), geo.y(), geo.width(), geo.height()]
        else:
            self._normal_geometry = geo
            self.settings["app_normal_rect"] = [geo.x(), geo.y(), geo.width(), geo.height()]


    def _on_league_changed(self, text: str) -> None:
        if text:
            self.settings["selected_league"] = text
            save_settings(self.settings)
            if hasattr(self, "_watchlist_prices"):
                self._watchlist_prices.clear()
            if hasattr(self, "_watchlist_notified_deals"):
                self._watchlist_notified_deals.clear()
            if hasattr(self, "_rebuild_watchlist_pills"):
                self._rebuild_watchlist_pills()
            if hasattr(self, "_update_currency_converter"):
                self._update_currency_converter()
            if hasattr(self, "_sync_header_toggle_buttons"):
                self._sync_header_toggle_buttons()


    def _on_auto_switch_toggled(self, checked: bool) -> None:
        self.settings["auto_switch_build_by_character"] = checked
        save_settings(self.settings)


    def _collect_runtime_checks(self):
        settings = dict(self.settings)
        settings["_data_dir"] = str(DATA_DIR)
        return run_runtime_checks(settings=settings, hotkey_filter=self.hotkey_filter, ocr_watcher=self.ocr_watcher)


    def _on_hideout_hotkey_changed(self, new_key: str) -> None:
        if not new_key or new_key not in HIDEOUT_KEY_OPTIONS:
            return
        self.settings["hideout_hotkey"] = new_key
        save_settings(self.settings)
        self._reregister_hotkeys()

    def _reregister_hotkeys(self) -> None:
        pkey = str(self.settings.get("price_check_hotkey", "F9") or "F9")
        ekey = str(self.settings.get("equip_register_hotkey", "F10") or "F10")
        fakey = str(self.settings.get("full_app_hotkey", "Alt+P") or "Alt+P")
        hokey = str(self.settings.get("hideout_hotkey", "F5") or "F5")
        registered = self.hotkey_filter.register_defaults(
            price_key_label=pkey, equip_key_label=ekey, full_app_key_label=fakey, hideout_key_label=hokey
        )
        self._refresh_hotkeys_status_message(registered)
        issues = list(getattr(self.hotkey_filter, "registration_issues", []))
        if issues:
            QMessageBox.warning(
                self,
                "Atajos no disponibles",
                "No se pudieron registrar:\n\n- " + "\n- ".join(issues),
            )
        else:
            self.statusBar().showMessage("✅ Atajos re-registrados: " + ", ".join(registered), 5000)


    def _on_build_damage_override_changed(self) -> None:
        value = self.txt_build_damage_override.text().strip()
        self.settings["build_damage_override"] = value
        save_settings(self.settings)
        self._rescore_equipped_for_active_build()
        char = self._get_active_char()
        self._refresh_equipped_gear_summary_bar(char)
        self.statusBar().showMessage(
            "🎯 Daño buscado actualizado y equipo re-puntuado: " + (value or "detección automática"), 5000
        )


    def _damage_types_for_current_build(self, build: Optional[BuildGuide]) -> dict[str, float]:
        override = str(self.settings.get("build_damage_override", "") or "").strip().lower()
        if not override or build is None:
            return infer_build_damage_types(build) if build else {}
        mapping: dict[str, float] = {}
        for label, key in (
            ("físico", "physical"), ("fisico", "physical"), ("physical", "physical"),
            ("fuego", "fire"), ("fire", "fire"),
            ("frío", "cold"), ("frio", "cold"), ("cold", "cold"),
            ("rayo", "lightning"), ("lightning", "lightning"),
            ("caos", "chaos"), ("chaos", "chaos"),
        ):
            if label in override:
                mapping[key] = 1.0
        return mapping or {"custom": 1.0}


    def _show_runtime_diagnostics(self) -> None:
        checks = self._collect_runtime_checks()
        lines: list[str] = []
        has_webview_issue = False
        for chk in checks:
            icon = "✅" if chk.ok else "❌"
            lines.append(f"{icon} {chk.summary}")
            if chk.detail:
                lines.append(f"   - {chk.detail}")
            if chk.fix_url:
                lines.append(f"   - Solución: {chk.fix_url}")
            if (not chk.ok) and chk.id == "webview2":
                has_webview_issue = True

        # E: frescura/estado de datos locales (sin red obligatoria, sin contenido personal)
        try:
            from .storage import DATA_DIR, load_catalog_cache
            import time as _t

            lines.append(f"📁 Datos locales (ruta): {DATA_DIR}")
            for name in ("builds.json", "builds.json.bak", "characters.json", "settings.json"):
                fp = Path(DATA_DIR) / name
                if fp.exists():
                    st = fp.stat()
                    age_m = max(0.0, (_t.time() - st.st_mtime) / 60.0)
                    lines.append(f"   - {name}: {st.st_size} bytes · modificado hace {age_m:.0f} min")
                else:
                    lines.append(f"   - {name}: no existe")

            cache = load_catalog_cache() or {}
            ts = float(cache.get("timestamp") or 0)
            leagues = len(cache.get("leagues") or [])
            uniques = len(cache.get("uniques") or [])
            stats_n = len((cache.get("stat_ids") or {}))
            if ts:
                age_h = max(0.0, (_t.time() - ts) / 3600.0)
                lines.append(f"📦 Catálogo Trade local: {uniques} únicos, {leagues} ligas, {stats_n} stats (edad {age_h:.1f}h).")
            else:
                lines.append("📦 Catálogo Trade local: sin caché todavía (se descarga al usar Mercado/Tasador).")
        except Exception:
            lines.append("📦 Catálogo Trade local: no se pudo leer.")
        from .tree_data import TREE_JSON_CACHE
        lines.append(f"🌳 Árbol local: {TREE_JSON_CACHE.name} (GGG v1.0, mapeo por ID real).")
        try:
            b = self._get_active_build()
            if b:
                lines.append(f"🧩 Build activa: fuente={getattr(b,'import_source','') or 'n/d'} · sync={getattr(b,'last_synced_at','') or 'n/d'} · url={'sí' if b.source_url else 'no'} · fingerprint={'sí' if getattr(b,'source_fingerprint','') else 'no'}")
        except Exception:
            pass

        box = QMessageBox(self)
        box.setWindowTitle("Diagnóstico de PoE 2 Companion")
        box.setIcon(QMessageBox.Icon.Information)
        box.setText("Comprobación rápida del entorno en este equipo.")
        box.setInformativeText("\n".join(lines)[:4000])
        copy_btn = box.addButton("Copiar reporte", QMessageBox.ButtonRole.ActionRole)
        rereg_btn = box.addButton("Re-registrar atajos", QMessageBox.ButtonRole.ActionRole)
        webview_btn = None
        if has_webview_issue:
            webview_btn = box.addButton("Descargar WebView2", QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Ok)
        box.exec()
        clicked = box.clickedButton()
        if clicked == copy_btn:
            QApplication.clipboard().setText(format_runtime_checks_report(checks))
            self.statusBar().showMessage("📋 Diagnóstico copiado al portapapeles.", 5000)
        elif clicked == rereg_btn:
            self._reregister_hotkeys()
        elif webview_btn is not None and clicked == webview_btn:
            open_safe_url(WEBVIEW2_DOWNLOAD_URL)


    def _on_auto_close_toggled(self, checked: bool) -> None:
        self.settings["auto_close_with_poe2"] = checked
        save_settings(self.settings)


    def _on_min_to_tray_toggled(self, checked: bool) -> None:
        self.settings["minimize_to_tray_on_close"] = checked
        save_settings(self.settings)


    def _on_auto_hover_ocr_toggled(self, checked: bool) -> None:
        if checked and getattr(self.ocr_watcher, "is_available", None) is False:
            reason = getattr(self.ocr_watcher, "unavailable_reason", "") or "Windows OCR no disponible en este equipo."
            self.chk_auto_hover_ocr.blockSignals(True)
            self.chk_auto_hover_ocr.setChecked(False)
            self.chk_auto_hover_ocr.blockSignals(False)
            self.settings["auto_hover_ocr"] = False
            save_settings(self.settings)
            QMessageBox.information(
                self,
                "OCR pasivo no disponible",
                "No se pudo activar el OCR pasivo en este equipo.\n\n"
                f"Motivo: {reason}\n\n"
                "Puedes seguir usando F9/F10 copiando el objeto al portapapeles o con el botón manual.",
            )
            self._refresh_hotkeys_status_message()
            return
        self.settings["auto_hover_ocr"] = checked
        self.ocr_watcher.set_enabled(checked)
        save_settings(self.settings)
        self._refresh_hotkeys_status_message()


    def _on_app_overlay_topmost_toggled(self, checked: bool) -> None:
        self._save_current_mode_geometry()
        self._overlay_app_mode = bool(checked)
        self.settings["app_overlay_always_on_top"] = self._overlay_app_mode
        save_settings(self.settings)
        if hasattr(self, "chk_app_overlay_topmost"):
            self.chk_app_overlay_topmost.blockSignals(True)
            self.chk_app_overlay_topmost.setChecked(self._overlay_app_mode)
            self.chk_app_overlay_topmost.blockSignals(False)
        self._apply_app_overlay_presentation(show_now=self.isVisible())


    def _on_app_overlay_mode_combo_changed(self, idx: int) -> None:
        if self._updating_ui_programmatically or idx < 0:
            return
        mode = str(self.cmb_app_overlay_mode.itemData(idx) or "floating")
        self.set_app_display_mode(mode, show_now=self.isVisible())


    def _on_app_opacity_changed(self, val: int) -> None:
        self.lbl_app_opacity_val.setText(
            "100% (Máx. FPS)" if val >= 100 else f"{val}% (transparencia)"
        )
        op = max(0.72, min(1.0, round(val / 100.0, 2)))
        self._app_overlay_opacity = op
        self.settings["app_overlay_opacity"] = op
        self._schedule_save_settings()
        for sld_name in ("sld_app_opacity", "sld_hdr_opacity"):
            sld = getattr(self, sld_name, None)
            if sld is not None and sld.value() != val:
                sld.blockSignals(True)
                sld.setValue(val)
                sld.blockSignals(False)
        base_op = 1.0 if op >= 0.995 else op
        if self._overlay_app_mode or getattr(self, "_tree_trace_mode", False):
            self.setWindowOpacity(0.48 if getattr(self, "_tree_trace_mode", False) else base_op)


    def _apply_max_performance_mode(self) -> None:
        self._app_overlay_opacity = 1.0
        self.settings["app_overlay_opacity"] = 1.0
        self.settings["auto_hover_ocr"] = False
        self.settings["perf_opacity_migrated_v1"] = True
        save_settings(self.settings)
        for sld_name in ("sld_app_opacity", "sld_hdr_opacity"):
            sld = getattr(self, sld_name, None)
            if sld is not None:
                sld.blockSignals(True)
                sld.setValue(100)
                sld.blockSignals(False)
        if hasattr(self, "lbl_app_opacity_val"):
            self.lbl_app_opacity_val.setText("100% (Máx. FPS)")
        if hasattr(self, "chk_auto_hover_ocr"):
            self.chk_auto_hover_ocr.blockSignals(True)
            self.chk_auto_hover_ocr.setChecked(False)
            self.chk_auto_hover_ocr.blockSignals(False)
        self.ocr_watcher.set_enabled(False)
        if self._overlay_app_mode:
            self.setWindowOpacity(1.0)
        self._refresh_hotkeys_status_message()
        self.statusBar().showMessage(
            "⚡ Modo Rendimiento Máximo activo: App 100% opaca (sin WS_EX_LAYERED) y capturas OCR desactivadas (F9/F10/Ctrl+C activos).",
            8000,
        )


    def _on_full_app_hotkey_changed(self, idx: int) -> None:
        if self._updating_ui_programmatically or idx < 0:
            return
        new_key = str(self.cmb_full_app_hotkey.itemData(idx) or "Alt+P")
        self.settings["full_app_hotkey"] = new_key
        save_settings(self.settings)
        self._reregister_hotkeys()


    def _on_progression_toasts_toggled(self, checked: bool) -> None:
        self.settings["show_progression_toasts"] = bool(checked)
        save_settings(self.settings)


    def _on_start_minimized_overlay_toggled(self, checked: bool) -> None:
        self.settings["start_minimized_to_overlay"] = bool(checked)
        save_settings(self.settings)


    def _browse_client_txt(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Seleccionar Client.txt de Path of Exile 2",
            self.txt_client_path.text(),
            "Client Log (Client.txt);;Text Files (*.txt)",
        )
        if path:
            self.txt_client_path.setText(path)
            self._apply_client_txt_path()


    def _apply_client_txt_path(self) -> None:
        path = self.txt_client_path.text().strip()
        self.settings["client_txt_path"] = path
        save_settings(self.settings)
        self._merge_client_txt_history()
        self.log_tailer.set_filepath(path)
        self._refresh_all_views()


    def _save_poesessid(self) -> None:
        val = self.txt_poesessid.text().strip()
        self.settings["poesessid"] = val
        self.trade_client.set_poesessid(val)
        save_settings(self.settings)

        if val and not self.settings.get("poesessid_protected"):
            self.statusBar().showMessage(
                "⚠️ POESESSID aplicado solo en esta sesión: este equipo no permite almacenamiento cifrado."
            )
        else:
            self.statusBar().showMessage(
                "✅ POESESSID guardado cifrado para este usuario de Windows."
                if val
                else "✅ POESESSID eliminado."
            )

    def _save_update_feed_url(self) -> None:
        if not hasattr(self, "txt_update_feed_url"):
            return
        self.settings["update_feed_url"] = self.txt_update_feed_url.text().strip() or DEFAULT_UPDATE_REPO
        save_settings(self.settings)

    def _on_auto_check_updates_toggled(self, checked: bool) -> None:
        self.settings["auto_check_updates"] = bool(checked)
        save_settings(self.settings)

    def _maybe_auto_check_updates(self, silent: bool = True) -> None:
        if self._shutting_down or not bool(self.settings.get("auto_check_updates", True)):
            return
        feed = str(self.settings.get("update_feed_url", DEFAULT_UPDATE_REPO) or "").strip()
        if not feed:
            return
        self._check_updates_async(silent=silent)

    def _check_updates_async(self, silent: bool = False) -> None:
        if not silent:
            self._save_update_feed_url()
        feed = str(self.settings.get("update_feed_url", DEFAULT_UPDATE_REPO) or DEFAULT_UPDATE_REPO).strip()
        if not silent:
            if hasattr(self, "btn_check_updates"):
                self.btn_check_updates.setEnabled(False)
            if hasattr(self, "lbl_update_status"):
                self.lbl_update_status.setText("⏳ Comprobando actualizaciones...")
                self.lbl_update_status.setStyleSheet("color:#fde68a; font-size:11px;")

        bridge = UpdateCheckBridge(self)
        bridge.finished.connect(lambda res, s=silent: self._on_update_check_done(res, silent=s))
        bridge.finished.connect(lambda *_: self._cleanup_bridge(bridge))
        self._active_bridges.append(bridge)

        def _worker() -> None:
            res = check_for_updates(feed, current_version=__version__)
            if not self._shutting_down:
                bridge.finished.emit(res)

        threading.Thread(target=_worker, daemon=True, name="poe2_update_check").start()

    def _on_update_check_done(self, res: UpdateCheckResult, silent: bool = False) -> None:
        if hasattr(self, "btn_check_updates"):
            self.btn_check_updates.setEnabled(True)
        if not res.ok:
            if not silent and hasattr(self, "lbl_update_status"):
                self.lbl_update_status.setText(f"⚠️ {res.error}")
                self.lbl_update_status.setStyleSheet("color:#fbbf24; font-size:11px;")
                self.btn_open_update_download.hide()
                if hasattr(self, "btn_install_update_now"):
                    self.btn_install_update_now.hide()
            return
        self._last_update_result = res
        if res.has_update:
            self._last_update_download_url = res.release_url or res.download_url
            if hasattr(self, "lbl_update_status"):
                self.lbl_update_status.setText(
                    f"🎉 ¡Nueva versión disponible: <b>v{_html(res.latest_version)}</b>! (Actual: v{__version__})"
                )
                self.lbl_update_status.setStyleSheet("color:#86efac; font-size:11.5px;")
            if hasattr(self, "btn_install_update_now"):
                self.btn_install_update_now.setVisible(bool(res.download_url))
            if hasattr(self, "btn_open_update_download"):
                self.btn_open_update_download.setVisible(bool(self._last_update_download_url))
            if hasattr(self, "lbl_update_notes"):
                if res.release_notes:
                    self.lbl_update_notes.setText(res.release_notes)
                    self.lbl_update_notes.show()
                else:
                    self.lbl_update_notes.hide()
            if hasattr(self, "update_available_banner"):
                self.lbl_update_banner_msg.setText(
                    f"🎉 Nueva versión v{res.latest_version} disponible (actual: v{__version__}). Se conserva intacta tu carpeta data/."
                )
                self.update_available_banner.show()
        else:
            if hasattr(self, "lbl_update_status"):
                self.lbl_update_status.setText(f"✅ Estás al día (v{__version__}).")
                self.lbl_update_status.setStyleSheet("color:#86efac; font-size:11px;")
            if hasattr(self, "lbl_update_notes"):
                self.lbl_update_notes.hide()
            if hasattr(self, "btn_install_update_now"):
                self.btn_install_update_now.hide()
            if hasattr(self, "btn_open_update_download"):
                self.btn_open_update_download.hide()
            if hasattr(self, "update_available_banner"):
                self.update_available_banner.hide()

    def _create_desktop_shortcut_clicked(self) -> None:
        if getattr(self, "_shortcut_busy", False):
            return
        if getattr(sys, "frozen", False):
            target = Path(sys.executable)
            icon_cand = BASE_DIR / "app_icon.ico"
        else:
            dist_exe = BASE_DIR / "dist" / "PoE2Companion" / "PoE2Companion.exe"
            target = dist_exe if dist_exe.is_file() else (BASE_DIR / "run.py")
            icon_cand = BASE_DIR / "poe2_companion" / "app_icon.ico"
        icon_arg = icon_cand if icon_cand.is_file() else None
        self._shortcut_busy = True
        self.statusBar().showMessage("⏳ Creando acceso directo en el Escritorio...", 4000)

        def _worker() -> None:
            err_msg = ""
            lnk_str = ""
            try:
                lnk_path = create_desktop_shortcut(target_path=target, icon_path=icon_arg)
                lnk_str = str(lnk_path)
            except Exception as exc:
                err_msg = str(exc)
            QTimer.singleShot(
                0,
                self,
                lambda lp=lnk_str, em=err_msg: self._on_desktop_shortcut_done(lp, em),
            )

        threading.Thread(target=_worker, daemon=True, name="poe2_shortcut").start()

    def _on_desktop_shortcut_done(self, lnk_path: str, err_msg: str) -> None:
        self._shortcut_busy = False
        if err_msg:
            QMessageBox.warning(self, "No se pudo crear el acceso directo", err_msg)
            return
        self.statusBar().showMessage(f"📌 Acceso directo creado: {lnk_path}", 8000)
        QMessageBox.information(
            self,
            "Acceso directo creado",
            f"Se creó el acceso directo en tu Escritorio:\n{lnk_path}",
        )

    def _show_update_release_notes(self) -> None:
        res: Optional[UpdateCheckResult] = getattr(self, "_last_update_result", None)
        if res is None:
            return
        notes = (res.release_notes or "").strip() or "Esta versión no incluye notas detalladas."
        QMessageBox.information(
            self,
            f"Novedades — v{res.latest_version}",
            f"Actual: v{__version__} → Nueva: v{res.latest_version}\n\n{notes}\n\nTu carpeta data/ se conservará intacta.",
        )

    def _start_auto_update_install(self) -> None:
        res: Optional[UpdateCheckResult] = getattr(self, "_last_update_result", None)
        if res is None or not res.has_update or not res.download_url:
            self._check_updates_async(silent=False)
            return
        if not getattr(sys, "frozen", False):
            url = res.release_url or res.download_url
            if url:
                open_safe_url(url)
            QMessageBox.information(
                self,
                "Actualización en modo código fuente",
                "Estás ejecutando desde Python fuente. El instalador en 1 clic aplica al .exe compilado; "
                "se abrió la página del release en GitHub.",
            )
            return

        if res.release_notes:
            ans = QMessageBox.question(
                self,
                f"Actualizar a v{res.latest_version}",
                f"Nueva versión v{res.latest_version} (actual: v{__version__})\n\n"
                f"{res.release_notes}\n\n"
                "Tu carpeta data/ se conservará intacta.\n¿Descargar, instalar y reiniciar ahora?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return

        if hasattr(self, "btn_install_update_now"):
            self.btn_install_update_now.setEnabled(False)
        if hasattr(self, "btn_update_banner_go"):
            self.btn_update_banner_go.setEnabled(False)
        if hasattr(self, "prg_update_download"):
            self.prg_update_download.setValue(0)
            self.prg_update_download.show()
        if hasattr(self, "lbl_update_status"):
            self.lbl_update_status.setText("⏳ Descargando actualización...")
            self.lbl_update_status.setStyleSheet("color:#fde68a; font-size:11px;")

        bridge = UpdateInstallBridge(self)
        bridge.progress.connect(self._on_update_install_progress)
        bridge.ready.connect(self._on_update_install_ready)
        bridge.failed.connect(self._on_update_install_failed)
        bridge.ready.connect(lambda *_: self._cleanup_bridge(bridge))
        bridge.failed.connect(lambda *_: self._cleanup_bridge(bridge))
        self._active_bridges.append(bridge)

        def _worker() -> None:
            try:
                script_path, source_dir = download_and_prepare_update(
                    res,
                    install_dir=BASE_DIR,
                    progress_cb=lambda pct, msg: bridge.progress.emit(pct, msg) if not self._shutting_down else None,
                )
                if not self._shutting_down:
                    bridge.ready.emit(str(script_path), str(source_dir))
            except Exception as exc:
                if not self._shutting_down:
                    bridge.failed.emit(str(exc))

        threading.Thread(target=_worker, daemon=True, name="poe2_update_install").start()

    def _on_update_install_progress(self, pct: int, msg: str) -> None:
        clamped = max(0, min(100, int(pct)))
        if hasattr(self, "prg_update_download"):
            self.prg_update_download.setValue(clamped)
        if hasattr(self, "lbl_update_status"):
            self.lbl_update_status.setText(f"⏳ {msg} ({clamped}%)")
        if hasattr(self, "btn_update_banner_go"):
            self.btn_update_banner_go.setText(f"⏳ {clamped}%")
        self.statusBar().showMessage(f"⬇️ {msg} ({clamped}%)", 0)

    def _on_update_install_ready(self, script_path: str, source_dir: str) -> None:
        try:
            launch_update_installer(
                Path(script_path),
                Path(source_dir),
                BASE_DIR,
                os.getpid(),
            )
            self.shutdown_application()
        except Exception as exc:
            self._on_update_install_failed(f"No se pudo lanzar el instalador: {exc}")

    def _on_update_install_failed(self, err: str) -> None:
        if hasattr(self, "btn_install_update_now"):
            self.btn_install_update_now.setEnabled(True)
        if hasattr(self, "btn_update_banner_go"):
            self.btn_update_banner_go.setEnabled(True)
            self.btn_update_banner_go.setText("⚡ Actualizar y reiniciar")
        if hasattr(self, "prg_update_download"):
            self.prg_update_download.hide()
        if hasattr(self, "lbl_update_status"):
            self.lbl_update_status.setText(f"❌ Error actualizando: {err}")
            self.lbl_update_status.setStyleSheet("color:#fca5a5; font-size:11px;")
        QMessageBox.warning(
            self,
            "Error en actualización automática",
            f"No se pudo instalar la actualización:\n{err}\n\nDetalles guardados en: data\\update.log",
        )
