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
from .app_security import open_safe_url, rotate_and_prune_logs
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
    HOTKEY_ID_HIDEOUT,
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
    send_poe2_chat_command,
)
from .icon_manager import IconManager, clean_candidate_names
from .item_evaluator import (
    EQUIPMENT_SLOT_LABELS,
    DetailedItem,
    ItemEvaluationReport,
    compare_two_items_for_build,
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
    CLIENT_TXT_WARN_MB,
    ClientLogTailer,
    LogEvent,
    filter_unallocated_passives,
    get_client_txt_size_mb,
    scan_recent_history,
    scan_log_for_passive_allocations,
    trim_client_txt_safely,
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


class _DraggableHeaderBar(QFrame):
    """Barra de cabecera que permite arrastrar el Overlay Completo flotante y alternar pantalla completa."""

    def __init__(self, window: "MainWindow", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._window = window
        self._drag_offset: Optional[QPoint] = None

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._window._overlay_app_mode
            and self._window._app_display_mode == "floating"
        ):
            self._drag_offset = (
                event.globalPosition().toPoint() - self._window.frameGeometry().topLeft()
            )
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            target_pos = event.globalPosition().toPoint() - self._drag_offset
            screen = QGuiApplication.screenAt(event.globalPosition().toPoint()) or QGuiApplication.primaryScreen()
            if screen is not None:
                target_pos = snap_rect_to_screen_edges(
                    QRect(target_pos, self._window.size()), screen.availableGeometry(), threshold=16
                )
            self._window.move(target_pos)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None:
            self._drag_offset = None
            if self._window._app_display_mode == "floating":
                geo = QRect(self._window.geometry())
                self._window._floating_geometry = geo
                self._window.settings["app_floating_rect"] = [geo.x(), geo.y(), geo.width(), geo.height()]
                save_settings(self._window.settings)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._window._overlay_app_mode:
            target = "floating" if self._window._app_display_mode == "fullscreen" else "fullscreen"
            self._window.set_app_display_mode(target)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


# ==============================================================================
# VENTANA PRINCIPAL DE POE 2 COMPANION
# ==============================================================================
from .ui_builds_tab import BuildsTabMixin
from .ui_dashboard_tab import DashboardTabMixin
from .ui_market_tab import MarketTabMixin
from .ui_settings_tab import SettingsTabMixin


class MainWindow(QMainWindow, DashboardTabMixin, MarketTabMixin, BuildsTabMixin, SettingsTabMixin):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("PoE 2 Companion")
        self.resize(1280, 840)
        self.setMouseTracking(True)

        self.settings = load_settings()
        self._overlay_app_mode: bool = bool(self.settings.get("app_overlay_always_on_top", True))
        raw_app_mode = str(self.settings.get("app_overlay_mode", "floating") or "floating").lower()
        self._app_display_mode: str = raw_app_mode if raw_app_mode in ("floating", "fullscreen") else "floating"
        self._app_overlay_opacity: float = max(
            0.72, min(1.0, float(self.settings.get("app_overlay_opacity", 1.0)))
        )
        self._floating_geometry: Optional[QRect] = None
        saved_rect = self.settings.get("app_floating_rect")
        if isinstance(saved_rect, list) and len(saved_rect) == 4:
            try:
                rx, ry, rw, rh = (int(v) for v in saved_rect)
                if rw >= 900 and rh >= 580:
                    self._floating_geometry = QRect(rx, ry, rw, rh)
            except (TypeError, ValueError):
                pass
        self._normal_geometry: Optional[QRect] = None
        saved_norm_rect = self.settings.get("app_normal_rect")
        if isinstance(saved_norm_rect, list) and len(saved_norm_rect) == 4:
            try:
                nx, ny, nw, nh = (int(v) for v in saved_norm_rect)
                if nw >= 900 and nh >= 580:
                    self._normal_geometry = QRect(nx, ny, nw, nh)
            except (TypeError, ValueError):
                pass
        self._edge_resize_dir: str = ""
        self._resize_start_pos: Optional[QPoint] = None
        self._resize_start_geo: Optional[QRect] = None
        self._f7_last_sub_tabs: dict[int, int] = {}
        self._overlay_hidden_for_fullscreen: bool = False
        self._overlay_hidden_by_blur: bool = False
        self._pending_auto_shutdown: bool = False
        self._temp_topmost_suspended: bool = False
        self._suspended_was_fullscreen: bool = False
        self._f7_restore_main_window: bool = False
        self._f7_last_tab_index: int = TAB_GUIDE
        self._main_click_through: bool = False
        self._dirty_tabs: set[int] = set()
        self._pending_refresh_ctx: Optional[dict] = None
        self._last_next_tree_steps: list[str] = []
        self._last_relevant_focus: Optional[bool] = None
        self._proc_check_busy: bool = False
        self._tree_trace_mode: bool = False
        self._last_notified_stage_id: str = ""
        self._last_notified_zone_bonus: str = ""
        self._last_lagging_weapon_area_lvl: int = 0
        self._last_ws_clip_fp: str = ""
        self.statusBar().setSizeGripEnabled(True)
        self.characters: dict[str, CharacterState] = load_characters()
        self._merge_client_txt_history()

        active_char_name = self.settings.get("active_character", "")
        if not active_char_name or active_char_name not in self.characters:
            active_char_name = next(iter(self.characters.keys()))
            self.settings["active_character"] = active_char_name

        first_char = self.characters[active_char_name]
        self.builds: list[BuildGuide] = load_builds(
            default_char=first_char.name if first_char.name != "Exiliado" else "",
            default_asc=first_char.class_or_ascendancy,
            known_char_names=set(self.characters.keys()),
        )

        self._maybe_auto_switch_build(first_char)
        active_bid = self.settings.get("active_build_id", "")
        if not any(b.id == active_bid for b in self.builds):
            self.settings["active_build_id"] = self.builds[0].id

        self.tree_graph = PassiveTreeGraph()
        self.icon_mgr = IconManager(self.tree_graph)
        self.trade_client = Poe2TradeClient(poesessid=self.settings.get("poesessid", ""))
        self.session_tracker = SessionTracker()
        self.session_tracker.load_from_dict(load_session_history())
        self.last_trade_result: Optional[TradeSearchResult] = None
        self.last_market_query: str = ""
        self._last_progress: Optional[PhaseProgressReport] = None
        self._dismissed_clip_build_fps: set[str] = set()
        self._pending_clip_build_text: str = ""
        self._pending_clip_build_kind: str = ""
        self._editor_autosave_timer = QTimer(self)
        self._editor_autosave_timer.setSingleShot(True)
        self._editor_autosave_timer.setInterval(1000)
        self._editor_autosave_timer.timeout.connect(self._autosave_build_editor)
        self._watchlist_prices: dict[str, tuple[str, str]] = {}
        self._watchlist_checking: bool = False
        self._watchlist_bridge = WatchlistBatchBridge()
        self._watchlist_bridge.item_checked.connect(self._on_watchlist_item_checked)
        self._watchlist_bridge.finished.connect(self._on_watchlist_batch_finished)

        self._icon_refresh_timer = QTimer(self)
        self._icon_refresh_timer.setSingleShot(True)
        self._icon_refresh_timer.setInterval(260)
        self._icon_refresh_timer.timeout.connect(self._refresh_all_views)
        self.icon_mgr.assets_updated.connect(self._schedule_icon_refresh)
        QTimer.singleShot(150, lambda: self.icon_mgr.start_background_asset_sync() if not self._shutting_down else None)

        self._save_settings_timer = QTimer(self)
        self._save_settings_timer.setSingleShot(True)
        self._save_settings_timer.setInterval(300)
        self._save_settings_timer.timeout.connect(lambda: save_settings(self.settings))
        self._save_chars_timer = QTimer(self)
        self._save_chars_timer.setSingleShot(True)
        self._save_chars_timer.setInterval(300)
        self._save_chars_timer.timeout.connect(lambda: save_characters(self.characters))
        self._last_strip_sig: tuple = ()
        self._notified_zone_bonus_keys: set[str] = set()
        self._log_batch_dirty: bool = False
        self._log_batch_active: bool = False

        self._active_bridges: list[QObject] = []
        self._capture_proc: Optional[QProcess] = None
        self._capture_temp_file: Optional[str] = None
        self._capture_target_build_id: Optional[str] = None
        self._capture_log_path: Optional[Path] = None
        self._capture_timeout_timer: Optional[QTimer] = None
        self._capture_kill_timer: Optional[QTimer] = None
        self._editing_build: Optional[BuildGuide] = None
        self._editor_loaded_build_id: Optional[str] = None
        self._editing_stage: Optional[BuildStage] = None
        self._updating_ui_programmatically: bool = False
        self._known_party_members: set[str] = set()
        self._hover_capture_busy: bool = False
        self._hover_capture_mode: str = "eval"  # "eval" (F9) o "equip" (F10)
        self._equip_scan_mode: bool = False
        self._equip_scan_session_slots: set[str] = set()
        self._equip_scan_idle_ticks: int = 0
        self._equip_scan_idle_since: float = 0.0
        self._inventory_scan_idle_since: float = 0.0
        self._inventory_scan_warned_no_inv: bool = False
        self._saved_pre_capture_clip: str = ""
        self._hover_poll_attempts: int = 0
        self._hover_fallback_stage: int = 0
        self._shutting_down: bool = False
        self._saw_poe2_running: bool = False
        self._proc_check_ticks: int = 0
        self._shown_tray_hint: bool = False
        self._ignored_item_fps: set[str] = set()
        self._last_auto_clip_fp: str = ""
        self._last_f9_ts: float = 0.0
        self._last_f9_item_by_family: dict[str, DetailedItem] = {}
        self._rescan_log_busy: bool = False
        self._client_cleanup_busy: bool = False

        # Tarjeta flotante independiente de ¡MEJORA +X%! — CAMBIAR
        self.upgrade_popup = UpgradeAlertPopup(
            on_confirm_equip=self._on_confirm_equip_from_popup,
            on_ignore_item=self._on_ignore_item_from_popup,
            on_copy_search=self._copy_upgrade_market_query,
            on_search_market=self._search_upgrade_market_from_popup,
            on_open_trade=open_safe_url,
            on_recheck_custom_mods=self._recheck_rare_item_with_custom_mods,
            on_position_changed=lambda x, y: self._save_popup_pos("upgrade_popup_pos", x, y),
        )
        self.waystone_popup = WaystoneAlertPopup(
            on_copy_feedback=lambda msg: self.statusBar().showMessage(msg, 6000),
            on_price_check=self._price_check_waystone_tier,
            on_position_changed=lambda x, y: self._save_popup_pos("waystone_popup_pos", x, y),
        )
        self.price_toast_popup = PriceCheckToastPopup(
            on_open_trade=open_safe_url,
            on_add_to_session=self._record_f9_loot_drop,
            on_position_changed=lambda x, y: self._save_popup_pos("price_toast_pos", x, y),
        )
        self.trade_whisper_popup = TradeWhisperPopup(
            on_copy_feedback=lambda msg: self.statusBar().showMessage(msg, 5000),
            on_position_changed=lambda x, y: self._save_popup_pos("whisper_popup_pos", x, y),
        )
        self._apply_saved_popup_positions()
        self.phase_toast = PhaseToastPopup()

        # Mini-HUD Overlay flotante (3 modos: Compacto / Normal / Panel Grande In-Game)
        self.overlay = InGameOverlayWindow(
            on_step_stage=self._step_active_stage,
            on_auto_stage=self._reset_stage_auto,
            on_mark_bonus_done=self._mark_zone_bonus_completed,
            on_position_changed=self._on_overlay_moved,
            on_hide_overlay=self._hide_mini_overlay_only,
            on_quit_app=self.shutdown_application,
            on_open_main_window=self._open_main_at_tab,
            icon_mgr=self.icon_mgr,
            on_toggle_equip_scan=self._on_equip_scan_mode_toggled,
            on_paste_equipped_item=lambda sk="": self._register_clipboard_as_equipped(
                preferred_slot_key=sk, from_paperdoll=True
            ),
            on_remove_equipped_slot=self._remove_character_equipped_slot,
            on_toggle_gem_owned=self._on_toggle_gem_owned,
            on_toggle_unique_owned=self._on_toggle_unique_owned,
            on_search_market_from_overlay=self._search_market_from_overlay,
            on_open_last_trade_url=self._open_last_trade_url,
            on_select_stage=self._select_stage_by_id,
            on_open_full_app=self._open_full_app_from_overlay,
            on_open_trade_queue=self._open_trade_queue_in_app,
            on_opacity_changed=self._on_overlay_opacity_float_changed,
            on_lock_changed=self._on_overlay_lock_changed,
            on_hover_fade_changed=self._on_overlay_hover_fade_changed,
            on_size_changed=self._on_overlay_size_changed,
            on_auto_hide_blur_toggled=self._on_overlay_auto_hide_blur_toggled,
            on_reset_all_windows=self._reset_all_window_geometries,
            on_open_slot_in_forge=self._open_forge_from_paperdoll,
            on_craft_perfect_slot=self._open_slot_in_perfect_crafter,
            on_open_unique_guide=self._open_unique_hunting_guide,
            on_preset_changed=self._on_overlay_preset_changed,
        )
        ov_op = float(self.settings.get("overlay_opacity", 0.90))
        self.overlay.setWindowOpacity(ov_op)
        if hasattr(self.overlay, "sld_mini_opacity"):
            self.overlay.sld_mini_opacity.blockSignals(True)
            self.overlay.sld_mini_opacity.setValue(int(round(ov_op * 100)))
            self.overlay.sld_mini_opacity.blockSignals(False)
        if hasattr(self.overlay, "set_position_locked"):
            self.overlay.set_position_locked(bool(self.settings.get("overlay_locked", False)))
        if hasattr(self.overlay, "set_hover_fade_enabled"):
            self.overlay.set_hover_fade_enabled(bool(self.settings.get("overlay_hover_fade", True)))
        if hasattr(self.overlay, "set_auto_hide_blur_checked"):
            self.overlay.set_auto_hide_blur_checked(bool(self.settings.get("overlay_auto_hide_on_blur", False)))
        ov_w = int(self.settings.get("overlay_width", 0) or 0)
        ov_h = int(self.settings.get("overlay_height", 0) or 0)
        if 455 <= ov_w <= 515 and 120 <= ov_h <= 520:
            self.overlay.resize(ov_w, ov_h)
        elif ov_w > 515 or ov_h > 520:
            # Auto-saneo de tamaños expandidos guardados por el bug previo de resizeEvent
            self.settings["overlay_width"] = 0
            self.settings["overlay_height"] = 0
            save_settings(self.settings)
        self.overlay.move(
            int(self.settings.get("overlay_x", 30)),
            int(self.settings.get("overlay_y", 80)),
        )
        if hasattr(self.overlay, "clamp_to_visible_screens"):
            self.overlay.clamp_to_visible_screens()
        if hasattr(self.overlay, "apply_section_visibility"):
            self.overlay.apply_section_visibility(dict(self.settings.get("overlay_sections") or {}))
        saved_preset = str(self.settings.get("overlay_preset") or "").strip().lower()
        if saved_preset in ("campaign", "farming", "trade") and hasattr(self.overlay, "apply_overlay_preset"):
            self.overlay.apply_overlay_preset(saved_preset, emit_callback=False)

        self._build_ui()
        self._build_pro_status_bar()
        self._setup_system_tray()

        if self.settings.get("start_minimized_to_overlay", False) and self.settings.get("overlay_visible", True):
            self.overlay.show()
        if self.settings.get("overlay_click_through", False):
            self.overlay.set_click_through(True)
        self._sync_header_toggle_buttons()

        # Atajos globales F7 / F8 / Alt+P (App Completa) / F9 (Evaluar) / F10 (Registrar Equipado)
        self.hotkey_filter = WinHotkeyFilter(
            {
                HOTKEY_ID_TOGGLE_OVERLAY: self.toggle_overlay_visibility,
                HOTKEY_ID_CLICK_THROUGH: self.toggle_overlay_click_through,
                HOTKEY_ID_TOGGLE_FULL_APP: self.toggle_full_app_overlay,
                HOTKEY_ID_PRICE_CHECK: self.trigger_one_button_hover_eval,
                HOTKEY_ID_EQUIP_REGISTER: self.trigger_equip_slot_hotkey,
                HOTKEY_ID_HIDEOUT: self.trigger_hideout_hotkey,
            }
        )
        app = QApplication.instance()
        if app is not None:
            app.installNativeEventFilter(self.hotkey_filter)
            app.clipboard().dataChanged.connect(self._on_passive_clipboard_changed)
        pkey = str(self.settings.get("price_check_hotkey", "F9") or "F9")
        ekey = str(self.settings.get("equip_register_hotkey", "F10") or "F10")
        fakey = str(self.settings.get("full_app_hotkey", "Alt+P") or "Alt+P")
        hokey = str(self.settings.get("hideout_hotkey", "F5") or "F5")
        registered = self.hotkey_filter.register_defaults(
            price_key_label=pkey,
            equip_key_label=ekey,
            full_app_key_label=fakey,
            hideout_key_label=hokey,
        )

        # Detector visual pasivo sin teclas (OCR nativo Windows 10/11 sobre tooltips en PoE 2)
        self.ocr_watcher = PassiveTooltipOcrWatcher(
            self,
            should_pause=lambda: (
                self.isVisible()
                or self._equip_scan_mode
                or bool(self.settings.get("inventory_scan_mode", False))
                or (getattr(self, "price_toast_popup", None) is not None and self.price_toast_popup.isVisible())
                or ((time.monotonic() - float(getattr(self, "_last_f9_ts", 0.0))) < 6.0)
            ),
        )
        self.ocr_watcher.tooltip_lines_ready.connect(self._on_passive_ocr_tooltip_lines)
        self.ocr_watcher.availability_changed.connect(self._on_ocr_availability_changed)
        self.ocr_watcher.set_enabled(bool(self.settings.get("auto_hover_ocr", True)))
        self.ocr_watcher.start()
        self._refresh_hotkeys_status_message(registered)

        # Monitor en tiempo real de Client.txt + foco contextual
        self.log_tailer = ClientLogTailer(
            self.settings.get("client_txt_path", ""),
            on_event=self._on_live_log_event,
        )
        self.log_timer = QTimer(self)
        self.log_timer.setInterval(450)
        self.log_timer.timeout.connect(self._on_periodic_tick)
        self.log_timer.start()

        self._refresh_all_views(force_all=False)
        self.snackbar = InAppSnackbar(self)
        pal_key = str(self.settings.get("palette_hotkey", "Ctrl+K") or "Ctrl+K")
        pal_seq = QKeySequence() if pal_key.lower() == "desactivado" else QKeySequence(pal_key)
        self.sc_palette = QShortcut(pal_seq, self)
        self.sc_palette.activated.connect(self.open_command_palette)
        self._update_status_bar_hotkeys()
        self._update_hotkey_conflict_badge()
        QTimer.singleShot(180, lambda: self._start_catalog_load(force_refresh=False) if not self._shutting_down else None)
        QTimer.singleShot(4500, lambda: self._maybe_auto_check_updates(silent=True))
        QTimer.singleShot(7000, self._check_large_client_txt_on_startup)
        QTimer.singleShot(9000, self._run_background_log_maintenance)

    # --------------------------------------------------------------------------
    # HISTORIAL Y EVENTOS DE CLIENT.TXT
    # --------------------------------------------------------------------------
    @staticmethod
    def _merge_allocated_passives(
        current: list[dict[str, str]], scanned: list[dict[str, str]]
    ) -> list[dict[str, str]]:
        """Conserva el historial real del personaje al reescanear Client.txt."""
        merged: list[dict[str, str]] = []
        seen: set[str] = set()
        for entry in list(current or []) + list(scanned or []):
            if not isinstance(entry, dict):
                continue
            key = str(entry.get("id") or entry.get("name") or "").strip().lower()
            if key and key in seen:
                continue
            if key:
                seen.add(key)
            merged.append(entry)
        return merged[-250:]

    def _ignored_characters_low(self) -> set[str]:
        return {
            str(x).strip().lower()
            for x in (self.settings.get("ignored_characters") or [])
            if str(x).strip()
        }

    def _merge_client_txt_history(self) -> None:
        path = self.settings.get("client_txt_path", "")
        ignored_low = self._ignored_characters_low()
        scanned, last_active, unallocated_keys = scan_recent_history(path, ignored_characters=ignored_low)
        for cname, st in scanned.items():
            if cname.lower() in ignored_low:
                continue
            if cname in self.characters:
                existing = self.characters[cname]
                existing.level = max(existing.level, st.level)
                existing.class_or_ascendancy = st.class_or_ascendancy or existing.class_or_ascendancy
                existing.current_zone = st.current_zone or existing.current_zone
                existing.current_act = st.current_act or existing.current_act
                existing.area_level = st.area_level or existing.area_level
                # Una baja ocurrida con la app cerrada debe ganar sobre el historial
                # guardado; el resto del historial se conserva tal cual.
                existing.allocated_passives = filter_unallocated_passives(
                    existing.allocated_passives, unallocated_keys
                )
                if st.allocated_passives:
                    existing.allocated_passives = self._merge_allocated_passives(
                        existing.allocated_passives, st.allocated_passives
                    )
            else:
                self.characters[cname] = st

        if last_active and last_active in self.characters and last_active.lower() not in ignored_low:
            self.settings["active_character"] = last_active

        if not self.characters:
            self.characters["Exiliado"] = CharacterState(
                name="Exiliado",
                class_or_ascendancy="",
                level=1,
                current_zone="Clearfell Encampment",
                current_act="Act 1",
            )
        save_characters(self.characters)

    def _get_active_char(self) -> CharacterState:
        cname = self.settings.get("active_character", "")
        if cname in self.characters:
            return self.characters[cname]
        first = next(iter(self.characters.values()))
        self.settings["active_character"] = first.name
        return first

    def _get_active_build(self) -> Optional[BuildGuide]:
        bid = self.settings.get("active_build_id", "")
        for b in self.builds:
            if b.id == bid:
                return b
        return self.builds[0] if self.builds else None

    def _on_live_log_event(self, ev: LogEvent) -> None:
        if ev.kind == "other_player":
            self._known_party_members.add(ev.data["character"].lower())
            return

        if ev.kind == "game_closed":
            if self.settings.get("auto_close_with_poe2", False):
                self.shutdown_application()
            return

        if ev.kind == "trade_whisper":
            buyer_name = str(ev.data.get("buyer") or "").strip()
            if buyer_name:
                self._known_party_members.add(buyer_name.lower())
            rates = self.trade_client.get_cached_rates(self.settings.get("selected_league", ""))
            self.session_tracker.on_trade_whisper(ev.data, log_timestamp=ev.timestamp, rates=rates)
            eq_val = self.session_tracker.sales[-1].equiv_exalted if self.session_tracker.sales else 0.0
            save_session_history(self.session_tracker.to_dict())
            if hasattr(self, "character_hub"):
                self.character_hub.add_trade_whisper(ev.data, timestamp=ev.timestamp, equiv_exalted=eq_val)
                self.character_hub.refresh_view(self._get_active_char(), self._get_active_build(), phase_progress=self._last_progress)
            if self.overlay.isVisible() and self.overlay.view_mode != "compact":
                self.overlay.show_trade_whisper_toast(ev.data)
            elif hasattr(self, "trade_whisper_popup") and self.trade_whisper_popup is not None:
                self.trade_whisper_popup.add_whisper(ev.data)
            if self.settings.get("trade_whisper_sound", True):
                self._play_app_sound("whisper")
            self._refresh_farming_strip()
            self.statusBar().showMessage(
                f"🔔 Venta: {ev.data.get('buyer')} quiere comprar '{ev.data.get('item')}' por {ev.data.get('price')}"
            )
            return

        if ev.kind == "player_death":
            dead_name = str(ev.data.get("character", "") or "").strip()
            dead_low = dead_name.lower()
            ignored_low = self._ignored_characters_low() if hasattr(self, "_ignored_characters_low") else set()
            if dead_low and (
                dead_low in self._known_party_members
                or dead_low in ignored_low
                or (dead_name not in self.characters and len(self.characters) > 0 and "Exiliado" not in self.characters)
            ):
                return
            self.session_tracker.on_death(dead_name)
            save_session_history(self.session_tracker.to_dict())
            if hasattr(self, "character_hub"):
                self.character_hub.refresh_view(self._get_active_char(), self._get_active_build(), phase_progress=self._last_progress)
            self.statusBar().showMessage(f"💀 Muerte registrada en la sesión ({self.session_tracker.deaths}).")
            return

        char = self._get_active_char()
        changed = False

        if ev.kind == "level_up":
            cname = ev.data["character"]
            is_linked = any(
                b.assigned_character and b.assigned_character.strip().lower() == cname.lower()
                for b in self.builds
            )
            ignored_low = self._ignored_characters_low() if hasattr(self, "_ignored_characters_low") else set()
            if cname.lower() in ignored_low:
                return
            if cname.lower() in self._known_party_members and not is_linked:
                return
            # Evitar auto-importar desconocidos que suben de nivel en ciudad/refugio
            if (
                cname not in self.characters
                and not is_linked
                and self.characters
                and is_town_or_hideout(char.current_zone)
            ):
                return

            asc = ev.data["ascendancy"]
            lvl = ev.data["level"]
            if cname not in self.characters:
                self.characters[cname] = CharacterState(
                    name=cname,
                    class_or_ascendancy=asc,
                    level=lvl,
                    current_zone=char.current_zone,
                    current_act=char.current_act,
                )
            else:
                self.characters[cname].level = lvl
                if asc:
                    self.characters[cname].class_or_ascendancy = asc

            self.settings["active_character"] = cname
            char = self.characters[cname]
            self._maybe_auto_switch_build(char)
            self.statusBar().showMessage(f"🎉 ¡{cname} ({asc}) subió a Nivel {lvl}!")
            if self.settings.get("show_progression_toasts", True):
                bld_now = self._get_active_build()
                toast_pair = get_level_up_milestone_toast(
                    char, bld_now, prev_stage_id=self._last_notified_stage_id
                )
                if bld_now is not None:
                    st_now = bld_now.get_recommended_stage(char.level, char.current_zone, char.current_act)
                    if st_now:
                        self._last_notified_stage_id = st_now.id
                if toast_pair is not None:
                    self.phase_toast.show_toast(
                        toast_pair[0],
                        toast_pair[1],
                        accent="#4ade80",
                        duration_ms=8000,
                    )
            changed = True

        elif ev.kind == "zone_change":
            char.current_zone = ev.data["zone"]
            self.session_tracker.on_zone_change(
                char.current_zone, area_level=char.area_level, log_timestamp=ev.timestamp
            )
            save_session_history(self.session_tracker.to_dict())
            tip = get_zone_tip(char.current_zone)
            if tip:
                char.current_act = tip.act
                done_low = {x.lower() for x in (char.completed_bonuses or [])}
                if (
                    self.settings.get("show_progression_toasts", True)
                    and tip.zone_name.lower() not in done_low
                    and tip.zone_name != self._last_notified_zone_bonus
                ):
                    self._last_notified_zone_bonus = tip.zone_name
                    self.phase_toast.show_toast(
                        f"🌟 Bono en {tip.zone_name}",
                        f"{tip.reward_summary} — pulsa F7 para detalles.",
                        accent="#86efac",
                    )
            if self.settings.get("show_progression_toasts", True):
                pending_bonuses = find_pending_campaign_bonuses_for_zone(
                    char.current_zone, set(char.campaign_completed_keys or [])
                )
                for pb in pending_bonuses:
                    pk = pb["key"]
                    if pk not in self._notified_zone_bonus_keys:
                        self._notified_zone_bonus_keys.add(pk)
                        self.phase_toast.show_toast(
                            f"🌟 Recompensa permanente en {pb['zone']}",
                            f"{pb['reward_summary']} — {pb['how_to_get'][:90]}",
                            accent="#4ade80",
                        )
                        break
            self.statusBar().showMessage(f"📍 Zona actual: {char.current_zone}")
            changed = True

        elif ev.kind == "act_change":
            char.current_act = ev.data["act"]
            changed = True

        elif ev.kind == "area_level":
            char.area_level = ev.data["area_level"]
            self.session_tracker.on_area_level(char.area_level)
            if ev.data.get("act"):
                char.current_act = ev.data["act"]
            if self.settings.get("show_progression_toasts", True) and char.area_level >= 15:
                wep = (char.equipped_items or {}).get("weapon")
                w_lvl = int((wep or {}).get("ilvl") or (wep or {}).get("req_level") or 0)
                if (
                    wep
                    and w_lvl > 0
                    and (char.area_level - w_lvl) >= 15
                    and (char.area_level - self._last_lagging_weapon_area_lvl) >= 10
                ):
                    self._last_lagging_weapon_area_lvl = char.area_level
                    self.phase_toast.show_toast(
                        "⚔️ Revisa tu Arma",
                        f"Área Nv.{char.area_level} vs arma iLvl {w_lvl}. Pulsa F7 → Mercado o Forja.",
                        accent="#fbbf24",
                    )
            changed = True

        elif ev.kind in {"passive_allocated", "passive_unallocated"}:
            entry = {
                "id": str(ev.data.get("id", "")).strip(),
                "name": str(ev.data.get("name", "")).strip(),
                "time": ev.timestamp,
            }
            key = entry["id"].lower() or entry["name"].lower()
            if key:
                char.allocated_passives = [
                    e for e in (char.allocated_passives or [])
                    if (str(e.get("id", "")).strip().lower() or str(e.get("name", "")).strip().lower()) != key
                ]
            if ev.kind == "passive_allocated":
                char.allocated_passives.append(entry)
                self.statusBar().showMessage(f"🌳 Nodo pasivo asignado: {ev.data.get('name', '')}")
            else:
                self.statusBar().showMessage(f"↩️ Nodo pasivo desasignado: {ev.data.get('name', '')}")
            char.allocated_passives = (char.allocated_passives or [])[-500:]
            changed = True

        if changed:
            if getattr(self, "_log_batch_active", False):
                self._log_batch_dirty = True
            else:
                self._schedule_save_characters()
                self._schedule_save_settings()
                self._refresh_all_views()

    def _maybe_auto_switch_build(self, char: CharacterState) -> None:
        if not self.settings.get("auto_switch_build_by_character", True):
            return
        for b in self.builds:
            if b.assigned_character and b.assigned_character.strip().lower() == char.name.lower():
                self.settings["active_build_id"] = b.id
                return
        if char.class_or_ascendancy:
            asc_l = char.class_or_ascendancy.lower()
            for b in self.builds:
                if b.ascendancy and b.ascendancy.lower() == asc_l and not b.assigned_character:
                    self.settings["active_build_id"] = b.id
                    return

    # --------------------------------------------------------------------------
    # CABECERA SUPERIOR LIMPIA + 5 PESTAÑAS BIEN ORGANIZADAS
    # --------------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QWidget(self)
        root.setObjectName("MainRoot")
        self.setCentralWidget(root)

        main_lay = QVBoxLayout(root)
        main_lay.setContentsMargins(14, 10, 14, 10)
        main_lay.setSpacing(10)

        # Cabecera Hero: Retrato + Ubicación en vivo + Selectores limpios + Modos Overlay + Apagado
        hdr = _DraggableHeaderBar(self)
        hdr.setObjectName("HeaderBar")
        hdr.setStyleSheet(
            "QFrame#HeaderBar QPushButton { padding: 5px 9px; font-size: 12px; }"
            "QFrame#HeaderBar QComboBox { padding: 4px 6px; font-size: 12px; }"
        )
        hdr_lay = QHBoxLayout(hdr)
        hdr_lay.setContentsMargins(10, 7, 10, 7)
        hdr_lay.setSpacing(6)

        self.lbl_header_portrait = QLabel()
        self.lbl_header_portrait.setFixedSize(44, 44)
        hdr_lay.addWidget(self.lbl_header_portrait)

        brand_col = QVBoxLayout()
        brand_col.setContentsMargins(0, 0, 0, 0)
        brand_col.setSpacing(1)
        lbl_logo = QLabel("<b style='color:#ffd98a;font-size:15px;'>⚔️ PoE 2 Companion</b>")
        brand_col.addWidget(lbl_logo)
        self.lbl_header_zone = QLabel("📍 Esperando zona...")
        self.lbl_header_zone.setStyleSheet("color: #b5ad9e; font-size: 11px;")
        brand_col.addWidget(self.lbl_header_zone)
        hdr_lay.addLayout(brand_col)

        hdr_lay.addSpacing(8)

        # Selector compacto de Personaje + Nivel
        char_box = QHBoxLayout()
        char_box.setSpacing(6)
        lbl_pj = QLabel("👤")
        lbl_pj.setToolTip("Personaje activo")
        char_box.addWidget(lbl_pj)

        self.cmb_character = QComboBox()
        self.cmb_character.setMinimumWidth(135)
        self.cmb_character.currentIndexChanged.connect(self._on_character_combo_changed)
        char_box.addWidget(self.cmb_character)

        self.spn_char_level = QSpinBox()
        self.spn_char_level.setRange(1, 100)
        self.spn_char_level.setPrefix("Nv. ")
        self.spn_char_level.setToolTip("Nivel actual del personaje")
        self.spn_char_level.valueChanged.connect(self._on_manual_level_changed)
        char_box.addWidget(self.spn_char_level)

        self.btn_char_menu = QPushButton("⋮")
        self.btn_char_menu.setFixedSize(26, 28)
        self.btn_char_menu.setStyleSheet(
            "QPushButton { padding: 0px; font-size: 14px; font-weight: 800; } "
            "QPushButton::menu-indicator { image: none; width: 0px; }"
        )
        self.btn_char_menu.setToolTip("Gestionar personajes (Añadir / Eliminar)")
        char_menu = QMenu(self)
        act_add_char = char_menu.addAction("➕ Añadir personaje")
        act_add_char.triggered.connect(self._prompt_new_character)
        self.btn_del_char = QPushButton("🗑️ Eliminar personaje")
        self.btn_del_char.setToolTip("Eliminar personaje seleccionado e ignorarlo de Client.txt")
        self.btn_del_char.clicked.connect(lambda: (char_menu.close(), self._delete_active_character()))
        del_act = QWidgetAction(char_menu)
        del_act.setDefaultWidget(self.btn_del_char)
        char_menu.addAction(del_act)
        self.btn_char_menu.setMenu(char_menu)
        char_box.addWidget(self.btn_char_menu)
        hdr_lay.addLayout(char_box)

        # Selector limpio de Build Activa
        build_box = QHBoxLayout()
        build_box.setSpacing(6)
        lbl_bd = QLabel("📚")
        lbl_bd.setToolTip("Build activa")
        build_box.addWidget(lbl_bd)

        self.cmb_active_build = QComboBox()
        self.cmb_active_build.setMinimumWidth(190)
        self.cmb_active_build.currentIndexChanged.connect(self._on_active_build_combo_changed)
        build_box.addWidget(self.cmb_active_build, 1)
        hdr_lay.addLayout(build_box, 1)

        # Cabecera profesional minimalista: 🔎 | [Mini | Ventana | Full] | 📌 | ⋯ | ✕
        self.btn_command_palette = QPushButton("🔎")
        self.btn_command_palette.setFixedSize(30, 30)
        self.btn_command_palette.setStyleSheet("padding: 0px; font-size: 13px;")
        self.btn_command_palette.setToolTip(
            "Buscador Universal In-Game (Ctrl+K): nodos, únicos, gemas, zonas y comandos"
        )
        self.btn_command_palette.clicked.connect(self.open_command_palette)
        hdr_lay.addWidget(self.btn_command_palette)

        mode_seg = QFrame()
        mode_seg.setObjectName("ModeSegmented")
        ms_lay = QHBoxLayout(mode_seg)
        ms_lay.setContentsMargins(2, 2, 2, 2)
        ms_lay.setSpacing(2)
        self.btn_mode_mini = QPushButton("Mini")
        self.btn_mode_mini.setToolTip("Volver al Mini-HUD encima de PoE 2")
        self.btn_mode_mini.clicked.connect(self.return_to_game_overlay)
        ms_lay.addWidget(self.btn_mode_mini)

        self.btn_mode_floating = QPushButton("Ventana")
        self.btn_mode_floating.setCheckable(True)
        self.btn_mode_floating.setToolTip("Modo Ventana Ajustable (arrastra cabecera o bordes para redimensionar)")
        self.btn_mode_floating.clicked.connect(lambda: self.set_app_display_mode("floating"))
        ms_lay.addWidget(self.btn_mode_floating)

        self.btn_mode_fullscreen = QPushButton("Full")
        self.btn_mode_fullscreen.setCheckable(True)
        self.btn_mode_fullscreen.setToolTip("Modo Pantalla Completa Superpuesta encima del juego")
        self.btn_mode_fullscreen.clicked.connect(lambda: self.set_app_display_mode("fullscreen"))
        ms_lay.addWidget(self.btn_mode_fullscreen)
        hdr_lay.addWidget(mode_seg)

        self.btn_pin_topmost = QPushButton("📌")
        self.btn_pin_topmost.setCheckable(True)
        self.btn_pin_topmost.setChecked(self._overlay_app_mode)
        self.btn_pin_topmost.setFixedSize(30, 30)
        self.btn_pin_topmost.setStyleSheet("padding: 0px; font-size: 13px;")
        self.btn_pin_topmost.setToolTip(
            "Encendido = Overlay encima de PoE 2 · Apagado = Ventana normal de Windows"
        )
        self.btn_pin_topmost.clicked.connect(self._on_app_overlay_topmost_toggled)
        hdr_lay.addWidget(self.btn_pin_topmost)

        self.btn_header_more = QPushButton("⋯")
        self.btn_header_more.setFixedSize(30, 30)
        self.btn_header_more.setStyleSheet(
            "QPushButton { padding: 0px; font-size: 15px; font-weight: 800; } "
            "QPushButton::menu-indicator { image: none; width: 0px; }"
        )
        self.btn_header_more.setToolTip("Más opciones: Click-Through (F8), F7, Opacidad, Escaneo, Asistente y Apagar")
        hdr_menu = QMenu(self)
        self.act_hdr_ghost = hdr_menu.addAction("👻 Click-Through / Fantasma (F8)")
        self.act_hdr_ghost.setCheckable(True)
        self.act_hdr_ghost.triggered.connect(self.toggle_overlay_click_through)
        act_hdr_f7 = hdr_menu.addAction("👁️ Ocultar / Mostrar (F7)")
        act_hdr_f7.triggered.connect(self.toggle_overlay_visibility)
        hdr_op_wrap = QWidget()
        hdr_op_lay = QHBoxLayout(hdr_op_wrap)
        hdr_op_lay.setContentsMargins(10, 4, 10, 4)
        hdr_op_lay.setSpacing(6)
        hdr_op_lay.addWidget(QLabel("<span style='font-size:11px;color:#d6cfc2;'>Opacidad App:</span>"))
        self.sld_hdr_opacity = QSlider(Qt.Orientation.Horizontal)
        self.sld_hdr_opacity.setRange(72, 100)
        self.sld_hdr_opacity.setValue(int(round(self._app_overlay_opacity * 100)))
        self.sld_hdr_opacity.setFixedWidth(96)
        self.sld_hdr_opacity.valueChanged.connect(self._on_app_opacity_changed)
        hdr_op_lay.addWidget(self.sld_hdr_opacity)
        hdr_op_act = QWidgetAction(hdr_menu)
        hdr_op_act.setDefaultWidget(hdr_op_wrap)
        hdr_menu.addAction(hdr_op_act)
        act_hdr_scan = hdr_menu.addAction("🎯 Escanear Mi Equipo (Ctrl+C)")
        act_hdr_scan.triggered.connect(lambda: self._on_equip_scan_mode_toggled(not self._equip_scan_mode))
        act_hdr_wiz = hdr_menu.addAction("🚀 Asistente Rápido (3 pasos)")
        act_hdr_wiz.triggered.connect(self._open_quick_setup_wizard)
        act_hdr_reset_wins = hdr_menu.addAction("🎯 Centrar / Resetear ventanas")
        act_hdr_reset_wins.triggered.connect(self._reset_all_window_geometries)
        hdr_menu.addSeparator()
        act_hdr_quit = hdr_menu.addAction("⏻ Apagar PoE 2 Companion")
        act_hdr_quit.triggered.connect(self.shutdown_application)
        self.btn_header_more.setMenu(hdr_menu)
        hdr_lay.addWidget(self.btn_header_more)

        self.btn_header_hide = QPushButton("✕")
        self.btn_header_hide.setFixedSize(30, 30)
        self.btn_header_hide.setStyleSheet("padding: 0px; font-size: 13px; font-weight: 800;")
        self.btn_header_hide.setToolTip("Ocultar ventana y volver a PoE 2 (recuerda tu pestaña y sub-pestaña)")
        self.btn_header_hide.clicked.connect(self._hide_full_app_remembering_tab)
        hdr_lay.addWidget(self.btn_header_hide)

        # Botones ocultos de compatibilidad para sincronizaciones internas y tests
        self.btn_toggle_overlay = QPushButton("👁️ F7", hdr)
        self.btn_toggle_overlay.setCheckable(True)
        self.btn_toggle_overlay.clicked.connect(self.toggle_overlay_visibility)
        self.btn_toggle_overlay.hide()
        self.btn_toggle_ghost = QPushButton("👻 F8", hdr)
        self.btn_toggle_ghost.setCheckable(True)
        self.btn_toggle_ghost.clicked.connect(self.toggle_overlay_click_through)
        self.btn_toggle_ghost.hide()
        self.btn_shutdown = QPushButton("⏻ Apagar", hdr)
        self.btn_shutdown.clicked.connect(self.shutdown_application)
        self.btn_shutdown.hide()

        main_lay.addWidget(hdr)

        # Banner automático de build detectada en portapapeles (1 clic para importar)
        self.clip_build_banner = QFrame()
        self.clip_build_banner.setStyleSheet(
            ".QFrame { background:#11232d; border:1px solid #38bdf8; border-radius:7px; }"
        )
        cb_lay = QHBoxLayout(self.clip_build_banner)
        cb_lay.setContentsMargins(12, 6, 12, 6)
        cb_lay.setSpacing(8)
        self.lbl_clip_build_msg = QLabel("🔗 Build detectada en tu portapapeles.")
        self.lbl_clip_build_msg.setStyleSheet("color:#bae6fd; font-size:12px; font-weight:700; border:none;")
        cb_lay.addWidget(self.lbl_clip_build_msg, 1)
        btn_clip_imp = QPushButton("⚡ Importar ahora")
        btn_clip_imp.setObjectName("PrimaryBtn")
        btn_clip_imp.clicked.connect(self._import_detected_clipboard_build)
        cb_lay.addWidget(btn_clip_imp)
        btn_clip_x = QPushButton("✕")
        btn_clip_x.setFixedWidth(26)
        btn_clip_x.clicked.connect(self._dismiss_clipboard_build_banner)
        cb_lay.addWidget(btn_clip_x)
        self.clip_build_banner.hide()
        main_lay.addWidget(self.clip_build_banner)

        # Banner automático de nueva versión disponible en GitHub (1 clic para actualizar)
        self.update_available_banner = QFrame()
        self.update_available_banner.setStyleSheet(
            ".QFrame { background:#0f261b; border:1px solid #34d399; border-radius:7px; }"
        )
        ub_lay = QHBoxLayout(self.update_available_banner)
        ub_lay.setContentsMargins(12, 6, 12, 6)
        ub_lay.setSpacing(8)
        self.lbl_update_banner_msg = QLabel("🎉 Nueva versión disponible.")
        self.lbl_update_banner_msg.setStyleSheet("color:#a7f3d0; font-size:12px; font-weight:700; border:none;")
        ub_lay.addWidget(self.lbl_update_banner_msg, 1)
        self.btn_update_banner_notes = QPushButton("📋 Novedades")
        self.btn_update_banner_notes.clicked.connect(self._show_update_release_notes)
        ub_lay.addWidget(self.btn_update_banner_notes)
        self.btn_update_banner_go = QPushButton("⚡ Actualizar y reiniciar")
        self.btn_update_banner_go.setObjectName("SuccessBtn")
        self.btn_update_banner_go.clicked.connect(self._start_auto_update_install)
        ub_lay.addWidget(self.btn_update_banner_go)
        btn_upd_x = QPushButton("✕")
        btn_upd_x.setFixedWidth(26)
        btn_upd_x.clicked.connect(self.update_available_banner.hide)
        ub_lay.addWidget(btn_upd_x)
        self.update_available_banner.hide()
        main_lay.addWidget(self.update_available_banner)

        # Pestañas ordenadas por flujo natural de juego
        self.tabs = QTabWidget()
        self.tabs.addTab(self._create_dashboard_tab(), "🧭 Guía Paso a Paso")

        self.tree_viewer = PassiveTreeViewerWidget(
            tree_graph=self.tree_graph,
            icon_mgr=self.icon_mgr,
            on_toggle_stage_passive=self._toggle_stage_passive_from_tree,
            on_manual_toggle_node=self._toggle_manual_tree_node,
            on_rescan_log=self._rescan_passives_from_log,
            on_toggle_trace_mode=self._on_tree_trace_mode_toggled,
            on_set_node_weapon_set=self._set_stage_node_weapon_set,
        )
        self.tabs.addTab(self.tree_viewer, "🌳 Árbol Pasivo 1:1")
        self.tabs.addTab(self._create_market_tab(), "💰 Tasador && Mercado (F9)")
        self.crafting_tab = CraftingSimulatorWidget(
            get_active_build=self._get_active_build,
            get_active_char=self._get_active_char,
            icon_mgr=self.icon_mgr,
            on_compare_in_market=self._compare_crafted_item_in_market,
            get_damage_override=lambda: self._damage_types_for_current_build(self._get_active_build()),
            on_search_unique=lambda u: self._search_market_from_overlay("unique", u, open_tab=True),
            on_add_watchlist=self._add_unique_to_watchlist,
            get_unique_price_ex=self._get_cached_unique_price_ex,
        )
        self.tabs.addTab(self.crafting_tab, "⚒️ Crafteo && Reforjas")
        self.character_hub = CharacterHubWidget(
            session_tracker=self.session_tracker,
            icon_mgr=self.icon_mgr,
            on_send_slot_to_forge=self._open_forge_from_paperdoll,
            on_search_slot_upgrade=self._search_upgrade_from_paperdoll,
            on_toggle_equip_scan=self._on_equip_scan_mode_toggled,
            on_paste_equipped_item=lambda sk="": self._register_clipboard_as_equipped(
                preferred_slot_key=sk, from_paperdoll=True
            ),
            on_remove_equipped_slot=self._remove_character_equipped_slot,
            on_clear_all_equipped=self._clear_character_equipped_gear_confirmed,
            on_reevaluate_equipped=self._reevaluate_character_equipped_gear,
            on_search_priority_upgrade=self._search_priority_upgrade_in_trade,
            on_search_unique=lambda uname: self._search_market_from_overlay("unique", uname, open_tab=True),
            on_toggle_unique_owned=self._on_toggle_unique_owned,
            tree_graph=self.tree_graph,
            on_focus_tree_node=self._focus_passive_node_by_label,
            on_copy_feedback=lambda msg: self.statusBar().showMessage(msg, 6000),
            on_toggle_auto_f9_loot=self._on_toggle_auto_f9_loot,
            on_character_state_changed=lambda: save_characters(self.characters),
            on_open_watchlist=self._open_market_watchlist_focus,
        )
        if hasattr(self.character_hub, "chk_auto_log_f9_loot"):
            self.character_hub.chk_auto_log_f9_loot.blockSignals(True)
            self.character_hub.chk_auto_log_f9_loot.setChecked(
                bool(self.settings.get("auto_log_f9_loot_to_session", False))
            )
            self.character_hub.chk_auto_log_f9_loot.blockSignals(False)
        self.tabs.addTab(self.character_hub, "👤 Personaje && Sesión")
        self.tabs.addTab(self._create_builds_tab(), "📚 Mis Builds")
        self.tabs.addTab(self._create_settings_tab(), "⚙️ Ajustes")
        self.tabs.currentChanged.connect(self._on_main_tab_changed)
        main_lay.addWidget(self.tabs, 1)

    # --- PESTAÑA 1: GUÍA PASO A PASO (DISEÑO VISUAL LIMPIO EN 3 COLUMNAS) ---

    # --- PESTAÑA 3: MERCADO POE 2 & EVALUADOR DE RAROS/ÚNICOS (F9) ---


    # --- PESTAÑA 4: MIS BUILDS (MOBALYTICS & MULTI-PERSONAJE) ---

    # --- PESTAÑA 5: CONFIGURACIÓN Y COMPORTAMIENTO DE BANDEJA ---

    # --------------------------------------------------------------------------
    # REFRESCO SINCRONIZADO (GUÍA 3 COLUMNAS + ÁRBOL 1:1 + MINI-HUD OVERLAY)
    # --------------------------------------------------------------------------
    def _schedule_icon_refresh(self) -> None:
        if not self._shutting_down and not self._icon_refresh_timer.isActive():
            self._icon_refresh_timer.start()

    def _build_pro_status_bar(self) -> None:
        sb = self.statusBar()
        self.btn_sb_client = QPushButton("● PoE 2")
        self.btn_sb_client.setFlat(True)
        self.btn_sb_client.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_sb_client.setToolTip(
            "Clic para ver Diagnóstico rápido (Client.txt, OCR, Trade API y Atajos)"
        )
        self.btn_sb_client.setStyleSheet(
            "QPushButton { background:transparent; border:none; color:#9ca3af; font-size:10.5px; font-weight:700; padding:0px 8px; }"
            "QPushButton:hover { color:#f8fafc; text-decoration:underline; }"
        )
        self.btn_sb_client.clicked.connect(self._show_runtime_diagnostics)
        self.lbl_sb_client = self.btn_sb_client  # Alias de compatibilidad
        self.lbl_sb_league = QLabel("")
        self.lbl_sb_league.setStyleSheet("color:#d6cfc2; font-size:10.5px; padding:0px 8px;")
        self.lbl_sb_mode = QLabel("📌 Overlay")
        self.lbl_sb_mode.setStyleSheet("color:#ffd98a; font-size:10.5px; font-weight:700; padding:0px 8px;")
        self.lbl_sb_hotkeys = QLabel("F7 Ocultar · F8 Fantasma · F9 Tasar · Ctrl+K Buscar")
        self.lbl_sb_hotkeys.setStyleSheet("color:#8c8478; font-size:10.5px; padding:0px 8px;")
        for w in (self.btn_sb_client, self.lbl_sb_league, self.lbl_sb_mode, self.lbl_sb_hotkeys):
            sb.addPermanentWidget(w)

    def _update_status_bar_hotkeys(self) -> None:
        if not hasattr(self, "lbl_sb_hotkeys"):
            return
        pk = str(self.settings.get("price_check_hotkey", "F9") or "F9")
        pal = str(self.settings.get("palette_hotkey", "Ctrl+K") or "Ctrl+K")
        pal_part = f" · {pal} Buscar" if pal.lower() != "desactivado" else ""
        self.lbl_sb_hotkeys.setText(f"F7 Ocultar · F8 Fantasma · {pk} Tasar{pal_part}")

    def _update_hotkey_conflict_badge(self) -> None:
        lbl = getattr(self, "lbl_hotkey_conflicts", None)
        if lbl is None:
            return
        registered = list(getattr(getattr(self, "hotkey_filter", None), "registered_labels", []))
        issues = list(getattr(getattr(self, "hotkey_filter", None), "registration_issues", []))
        pal_key = str(self.settings.get("palette_hotkey", "Ctrl+K") or "Ctrl+K")
        has_conflict, text = format_hotkey_conflict_status(registered, issues, palette_key=pal_key)
        lbl.setText(text)
        if has_conflict:
            lbl.setStyleSheet(
                "color:#fde68a; background:#3b2307; border:1px solid #d97706; "
                "border-radius:6px; padding:4px 8px; font-size:11px; font-weight:600;"
            )
        else:
            lbl.setStyleSheet(
                "color:#86efac; background:#0d291b; border:1px solid #166534; "
                "border-radius:6px; padding:4px 8px; font-size:11px; font-weight:600;"
            )

    def show_snackbar(self, message: str, kind: str = "success", duration_ms: int = 3200) -> None:
        sb_w = getattr(self, "snackbar", None)
        if sb_w is not None:
            sb_w.show_message(message, kind=kind, duration_ms=duration_ms)
        try:
            self.statusBar().showMessage(message, duration_ms)
        except Exception:
            pass

    def _sync_header_toggle_buttons(self) -> None:
        self.btn_toggle_overlay.blockSignals(True)
        self.btn_toggle_overlay.setChecked(self.overlay.isVisible())
        self.btn_toggle_overlay.blockSignals(False)

        self.btn_toggle_ghost.blockSignals(True)
        self.btn_toggle_ghost.setChecked(self.overlay.is_click_through())
        self.btn_toggle_ghost.blockSignals(False)

        if hasattr(self, "act_hdr_ghost"):
            self.act_hdr_ghost.blockSignals(True)
            self.act_hdr_ghost.setChecked(
                self._main_click_through if (self._overlay_app_mode and self.isVisible()) else self.overlay.is_click_through()
            )
            self.act_hdr_ghost.blockSignals(False)
        if hasattr(self, "btn_pin_topmost"):
            self.btn_pin_topmost.blockSignals(True)
            self.btn_pin_topmost.setChecked(self._overlay_app_mode)
            self.btn_pin_topmost.setText("📌" if self._overlay_app_mode else "🪟")
            self.btn_pin_topmost.blockSignals(False)
        if hasattr(self, "lbl_sb_mode"):
            self.lbl_sb_mode.setText("📌 Overlay" if self._overlay_app_mode else "🪟 Ventana")
        if hasattr(self, "lbl_sb_league"):
            self.lbl_sb_league.setText(str(self.settings.get("selected_league") or ""))
        if hasattr(self, "btn_sb_client"):
            cp = str(self.settings.get("client_txt_path") or "")
            ok_c = bool(cp and os.path.isfile(cp))
            col = "#4ade80" if ok_c else "#f87171"
            self.btn_sb_client.setText("● PoE 2" if ok_c else "○ PoE 2")
            self.btn_sb_client.setStyleSheet(
                f"QPushButton {{ background:transparent; border:none; color:{col}; font-size:10.5px; font-weight:700; padding:0px 8px; }}"
                "QPushButton:hover { color:#f8fafc; text-decoration:underline; }"
            )

        if hasattr(self, "btn_mode_floating"):
            self.btn_mode_floating.blockSignals(True)
            self.btn_mode_floating.setChecked(
                self._overlay_app_mode and self._app_display_mode == "floating"
            )
            self.btn_mode_floating.blockSignals(False)
        if hasattr(self, "btn_mode_fullscreen"):
            self.btn_mode_fullscreen.blockSignals(True)
            self.btn_mode_fullscreen.setChecked(
                self._overlay_app_mode and self._app_display_mode == "fullscreen"
            )
            self.btn_mode_fullscreen.blockSignals(False)

    def _rescore_equipped_for_active_build(self) -> None:
        """Recalcula afinidad de la base F10 con la build/personaje activo."""
        char = self._get_active_char()
        build = self._get_active_build()
        if not build or not char.equipped_items:
            return
        changed = False
        for sk, entry in list(char.equipped_items.items()):
            stats = dict(entry.get("stats") or {})
            for key, val in dict(entry.get("damage_stats") or {}).items():
                stats[key] = val
            dmg = float(entry.get("total_dps", 0.0) or 0.0)
            if dmg <= 0:
                for key in ("phys_dps", "ele_dps"):
                    dmg += float(entry.get(key, 0.0) or 0.0)
            item = DetailedItem(
                item_class=str(entry.get("item_class") or ""),
                trade_category="",
                rarity=str(entry.get("rarity") or "Rare"),
                name=str(entry.get("name") or ""),
                base_type=str(entry.get("base_type") or ""),
                armour=int(float(entry.get("armour", 0.0) or 0.0)),
                evasion=int(float(entry.get("evasion", 0.0) or 0.0)),
                energy_shield=int(float(entry.get("energy_shield", 0.0) or 0.0)),
                phys_dps=float(entry.get("phys_dps", 0.0) or 0.0),
                ele_dps=float(entry.get("ele_dps", 0.0) or 0.0),
                total_dps=dmg,
                aps=float(entry.get("aps", 0.0) or 0.0),
                weapon_crit=float(entry.get("weapon_crit", 0.0) or 0.0),
                stats_extracted=stats,
            )
            fit = score_item_for_build(
                item,
                build,
                char.level,
                damage_types_override=self._damage_types_for_current_build(build),
            )
            new_score = fit.score_float or float(fit.score)
            if abs(float(entry.get("score", 0.0) or 0.0) - new_score) >= 0.1:
                entry["score"] = round(new_score, 1)
                changed = True
        if changed:
            save_characters(self.characters)
            self.statusBar().showMessage("🔄 Equipo fijado re-puntuado con la build activa.", 6000)

    def _refresh_all_views(self, force_all: bool = False) -> None:
        # Preserva lo que el usuario estaba editando antes de que las vistas vuelvan
        # a cargar el editor desde memoria.
        if self._flush_build_editor_to_memory():
            self.statusBar().showMessage(
                "✏️ Cambios del editor conservados en memoria; pulsa 💾 Guardar Cambios para persistirlos."
            )
        self._updating_ui_programmatically = True
        try:
            char = self._get_active_char()
            build = self._get_active_build()

            cls_n = build.class_name if build else ""
            asc_n = build.ascendancy if build and build.ascendancy else char.class_or_ascendancy
            hdr_pm = self.icon_mgr.find_class_or_ascendancy_portrait(cls_n, asc_n, size=44)
            if hdr_pm is not None and not hdr_pm.isNull():
                self.lbl_header_portrait.setPixmap(hdr_pm)
                self.lbl_header_portrait.show()
            else:
                self.lbl_header_portrait.hide()

            act_str = f" • {char.current_act}" if char.current_act else ""
            alvl_str = f" (Nv.Área {char.area_level})" if char.area_level else ""
            self.lbl_header_zone.setText(
                f"📍 {char.current_zone or 'En espera de zona en PoE 2'}{act_str}{alvl_str}"
            )

            self.cmb_character.clear()
            for cname, st in self.characters.items():
                asc = f" ({st.class_or_ascendancy})" if st.class_or_ascendancy else ""
                self.cmb_character.addItem(f"{cname}{asc}", cname)
            idx_c = self.cmb_character.findData(char.name)
            if idx_c >= 0:
                self.cmb_character.setCurrentIndex(idx_c)
            self.spn_char_level.setValue(char.level)

            self.cmb_active_build.clear()
            for b in self.builds:
                tag = f" ({b.assigned_character})" if b.assigned_character else ""
                self.cmb_active_build.addItem(f"{b.title}{tag}", b.id)
            if build:
                idx_b = self.cmb_active_build.findData(build.id)
                if idx_b >= 0:
                    self.cmb_active_build.setCurrentIndex(idx_b)

            cpath = self.settings.get("client_txt_path", "")
            if cpath and os.path.isfile(cpath):
                self.lbl_client_status.setText(f"<span style='color:#7ee787;'>✅ Conectado: {cpath}</span>")
            else:
                self.lbl_client_status.setText(
                    "<span style='color:#ff8080;'>⚠️ Client.txt no encontrado. Selecciónalo con 'Examinar...'.</span>"
                )
            self._refresh_health_strip(char, build)

            zone_tip = get_zone_tip(char.current_zone)
            stage = (
                build.get_recommended_stage(char.level, char.current_zone, char.current_act)
                if build
                else None
            )

            gear_advice = get_gear_check_advice(char, build)
            zone_quest_choice = _find_matching_quest_choice_for_zone(char.current_zone, build)

            # El F7 se ordena por prioridad: atributos buscados → equipo → habilidades.
            # El árbol vive en su ventana 1:1, así que no se envía al mini-menú.
            build_attributes = self._market_preferred_attributes()
            dmg_map = dict(infer_build_damage_types(build) if build else {})
            damage_override = str(
                (self.settings.get("build_damage_override", "") if self.settings else "") or ""
            ).strip()
            damage_summary = damage_override or (
                format_build_damage_types(dmg_map) if dmg_map else ""
            )
            phase_progress = compute_phase_progress(char, build, stage, tree_graph=self.tree_graph)
            self._last_progress = phase_progress

            # El Mini-HUD siempre se mantiene al día en vivo.
            self.overlay.update_overlay(
                char,
                build,
                stage,
                zone_tip,
                gear_advice=gear_advice,
                zone_quest_choice=zone_quest_choice,
                build_attributes=build_attributes,
                damage_summary=damage_summary,
                level_alerts=get_next_level_alerts(char, build),
                phase_progress=phase_progress,
            )
            self._sync_header_toggle_buttons()

            self._pending_refresh_ctx = {
                "char": char,
                "build": build,
                "stage": stage,
                "zone_tip": zone_tip,
                "gear_advice": gear_advice,
                "zone_quest_choice": zone_quest_choice,
                "phase_progress": phase_progress,
            }

            main_visible = self.isVisible() and not self.isMinimized()
            cur_tab = self.tabs.currentIndex() if hasattr(self, "tabs") else -1

            if force_all or (main_visible and cur_tab in (TAB_GUIDE, TAB_TREE)):
                self._last_next_tree_steps = self.tree_viewer.refresh_tree_state(char, build, stage)
                self._dirty_tabs.discard(TAB_TREE)
            else:
                self._dirty_tabs.add(TAB_TREE)

            if force_all or (main_visible and cur_tab == TAB_GUIDE):
                self._populate_dashboard(
                    char, build, stage, zone_tip, self._last_next_tree_steps, gear_advice, zone_quest_choice
                )
                self._dirty_tabs.discard(TAB_GUIDE)
            else:
                self._dirty_tabs.add(TAB_GUIDE)

            if force_all or (main_visible and cur_tab == TAB_MARKET):
                self._refresh_equipped_gear_summary_bar(char, refresh_hub=False)
                self._update_inventory_scan_label()
                self._dirty_tabs.discard(TAB_MARKET)
            else:
                self._dirty_tabs.add(TAB_MARKET)
            self._sync_inventory_scan_overlay_state()

            if force_all or (main_visible and cur_tab == TAB_BUILDS):
                self._refresh_builds_list_widget()
                self._dirty_tabs.discard(TAB_BUILDS)
            else:
                self._dirty_tabs.add(TAB_BUILDS)

            if hasattr(self, "crafting_tab"):
                if force_all or (main_visible and cur_tab == TAB_CRAFTING):
                    self.crafting_tab.refresh_build_context()
                    self._dirty_tabs.discard(TAB_CRAFTING)
                else:
                    self._dirty_tabs.add(TAB_CRAFTING)

            if hasattr(self, "character_hub"):
                if force_all or (main_visible and cur_tab == TAB_CHARACTER):
                    self.character_hub.refresh_view(char, build, phase_progress=phase_progress)
                    self._dirty_tabs.discard(TAB_CHARACTER)
                else:
                    self._dirty_tabs.add(TAB_CHARACTER)
        finally:
            self._updating_ui_programmatically = False

    def _flush_dirty_tab(self, tab_idx: int) -> None:
        if tab_idx not in self._dirty_tabs or not self._pending_refresh_ctx:
            return
        ctx = self._pending_refresh_ctx
        char = ctx["char"]
        build = ctx["build"]
        stage = ctx["stage"]
        zone_tip = ctx["zone_tip"]
        gear_advice = ctx["gear_advice"]
        zone_quest_choice = ctx["zone_quest_choice"]
        phase_progress = ctx["phase_progress"]

        self._updating_ui_programmatically = True
        try:
            if tab_idx == TAB_TREE:
                self._last_next_tree_steps = self.tree_viewer.refresh_tree_state(char, build, stage)
                self._dirty_tabs.discard(TAB_TREE)
            elif tab_idx == TAB_GUIDE:
                if TAB_TREE in self._dirty_tabs:
                    self._last_next_tree_steps = self.tree_viewer.refresh_tree_state(char, build, stage)
                    self._dirty_tabs.discard(TAB_TREE)
                self._populate_dashboard(
                    char, build, stage, zone_tip, self._last_next_tree_steps, gear_advice, zone_quest_choice
                )
                self._dirty_tabs.discard(TAB_GUIDE)
            elif tab_idx == TAB_MARKET:
                self._refresh_equipped_gear_summary_bar(char)
                self._update_inventory_scan_label()
                self._dirty_tabs.discard(TAB_MARKET)
            elif tab_idx == TAB_CRAFTING and hasattr(self, "crafting_tab"):
                self.crafting_tab.refresh_build_context()
                self._dirty_tabs.discard(TAB_CRAFTING)
            elif tab_idx == TAB_CHARACTER and hasattr(self, "character_hub"):
                self.character_hub.refresh_view(char, build, phase_progress=phase_progress)
                self._dirty_tabs.discard(TAB_CHARACTER)
            elif tab_idx == TAB_BUILDS:
                self._refresh_builds_list_widget()
                self._dirty_tabs.discard(TAB_BUILDS)
        finally:
            self._updating_ui_programmatically = False


    def _refresh_equipped_gear_summary_bar(
        self, char: CharacterState, refresh_hub: bool = True
    ) -> None:
        build = self._get_active_build()
        dmg_map = dict(self._damage_types_for_current_build(build) if build else {})
        override = str(
            (self.settings.get("build_damage_override", "") if self.settings else "")
            or ""
        ).strip()
        dmg_txt = format_build_damage_types(dmg_map) if dmg_map else ""
        dmg_label = "Daño buscado (manual)" if override else "Daño buscado"
        dmg_value = _html(dmg_txt) if (dmg_txt and "custom" not in dmg_map) else _html(override)
        dmg_html = (
            f" <span style='color:#93c5fd;'> • 🎯 {dmg_label}: {dmg_value}</span>"
            if dmg_value else ""
        )
        if not char.equipped_items:
            self.lbl_equipped_summary.setText(
                f"🛡️ <b>Equipo de {_html(char.name)}:</b> Sin piezas fijadas aún — usa <b>Personaje &amp; Sesión → 🎯 Escanear Mi Equipo (Ctrl+C)</b> o pulsa <b>F10</b>.{dmg_html}"
            )
            if refresh_hub and hasattr(self, "character_hub"):
                self.character_hub.refresh_view(char, build)
            return
        parts: list[str] = []
        for sk, slbl in EQUIPMENT_SLOT_LABELS.items():
            entry = char.equipped_items.get(sk)
            if entry:
                sc = float(entry.get("score", 0.0))
                nm = str(entry.get("name") or entry.get("base_type") or "?")[:20]
                parts.append(f"<span style='color:#e2bc72;'>{slbl.title()}:</span> <b>{_html(nm)}</b> <span style='color:#86efac;'>({sc:.0f})</span>")
        self.lbl_equipped_summary.setText(
            f"🛡️ <b>Equipo de {_html(char.name)} ({len(parts)}/10):</b> "
            + "  •  ".join(parts) + dmg_html
        )
        if refresh_hub and hasattr(self, "character_hub"):
            self.character_hub.refresh_view(char, build)


    def _toggle_manual_tree_node(self, node_id: int, should_allocate: bool) -> None:
        """Marca/desmarca manualmente un nodo asignado (sin inventar nodos; solo IDs reales)."""
        char = self._get_active_char()
        if not char or char.name == "Exiliado":
            self.statusBar().showMessage("Selecciona un personaje para guardar el estado manual del árbol.", 5000)
            return
        add = list(getattr(char, "manual_allocated_passive_ids", []) or [])
        sub = list(getattr(char, "manual_unallocated_passive_ids", []) or [])
        if should_allocate:
            if node_id not in add:
                add.append(int(node_id))
            sub = [x for x in sub if int(x) != int(node_id)]
            msg = f"✅ Nodo {node_id} marcado como asignado (manual)."
        else:
            if node_id not in sub:
                sub.append(int(node_id))
            add = [x for x in add if int(x) != int(node_id)]
            msg = f"✅ Nodo {node_id} desmarcado (manual)."
        char.manual_allocated_passive_ids = add[-500:]
        char.manual_unallocated_passive_ids = sub[-500:]
        save_characters(self.characters)
        self._refresh_all_views()
        self.statusBar().showMessage(msg, 5000)

    def _apply_rescanned_passives(self, entries: list[dict[str, str]]) -> None:
        if not entries:
            self.statusBar().showMessage("No se encontraron líneas de pasivas en Client.txt.")
            return
        char = self._get_active_char()
        # scan_log_for_passive_allocations devuelve el estado FINAL: reemplazamos el
        # historial detectado por el del log en vez de solo añadir (evita 'resucitar' bajas).
        char.allocated_passives = [
            {
                "id": str(e.get("id", "")).strip(),
                "name": str(e.get("name", "")).strip(),
                "time": str(e.get("time", "")).strip(),
            }
            for e in entries
        ][-800:]
        save_characters(self.characters)
        save_settings(self.settings)
        self._refresh_all_views()
        self.statusBar().showMessage(
            f"Log releído: {len(entries)} pasivas asignadas aplicadas a {char.name}.", 8000
        )

    def _rescan_passives_from_log(self) -> None:
        path = str(self.settings.get("client_txt_path", "") or "").strip()
        if not path:
            self.statusBar().showMessage("No hay Client.txt configurado para releer.")
            return
        if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            try:
                entries = scan_log_for_passive_allocations(path)
            except Exception:
                entries = []
            self._apply_rescanned_passives(entries)
            return
        if getattr(self, "_rescan_log_busy", False):
            return
        self._rescan_log_busy = True
        self.statusBar().showMessage("⏳ Releyendo pasivas desde Client.txt en segundo plano...", 4000)

        def _worker() -> None:
            try:
                entries = scan_log_for_passive_allocations(path)
            except Exception:
                entries = []
            QTimer.singleShot(
                0,
                self,
                lambda res=entries: (setattr(self, "_rescan_log_busy", False), self._apply_rescanned_passives(res)),
            )

        threading.Thread(target=_worker, daemon=True, name="poe2_rescan_log").start()

    def _set_stage_node_weapon_set(self, node_id: int, weapon_set: int) -> None:
        """Etiqueta un nodo del árbol principal como Base (0), Arma 1 Rojo (1) o Arma 2 Verde (2)."""
        build = self._get_active_build()
        if not build:
            return
        char = self._get_active_char()
        stage = build.get_recommended_stage(char.level, char.current_zone, char.current_act)
        if not stage:
            return
        nid = int(node_id)
        s1 = [int(x) for x in (stage.weapon_set1_nodes or []) if int(x) != nid]
        s2 = [int(x) for x in (stage.weapon_set2_nodes or []) if int(x) != nid]
        if weapon_set == 1:
            s1.append(nid)
            msg = f"🔴 Nodo {nid} asignado a Conjunto de Arma 1 (Rojo)."
        elif weapon_set == 2:
            s2.append(nid)
            msg = f"🟢 Nodo {nid} asignado a Conjunto de Arma 2 (Verde)."
        else:
            msg = f"⚪ Nodo {nid} devuelto al árbol Base."
        stage.weapon_set1_nodes = s1[:200]
        stage.weapon_set2_nodes = s2[:200]
        save_builds(self.builds)
        self._refresh_all_views()
        self.statusBar().showMessage(msg, 4500)

    def _toggle_stage_passive_from_tree(self, notable_name: str) -> None:
        build = self._get_active_build()
        if not build:
            return
        char = self._get_active_char()
        stage = build.get_recommended_stage(char.level, char.current_zone, char.current_act)
        if not stage:
            return
        low_map = {p.lower(): p for p in stage.passives}
        nl = notable_name.lower()
        if nl in low_map:
            stage.passives.remove(low_map[nl])
            self.statusBar().showMessage(f"🗑️ Quitado '{notable_name}' de '{stage.name}'")
        else:
            stage.passives.append(notable_name)
            self.statusBar().showMessage(f"⭐ Añadido '{notable_name}' como objetivo de '{stage.name}'")
        save_builds(self.builds)
        self._refresh_all_views()

    # --------------------------------------------------------------------------
    # GESTIÓN DE BUILDS E IMPORTACIÓN DE MOBALYTICS
    # --------------------------------------------------------------------------


    def _on_toggle_gem_owned(self, gem_key: str, owned: bool) -> None:
        char = self._get_active_char()
        nk = normalize_gem_key(gem_key)
        if not nk:
            return
        cur = [normalize_gem_key(g) for g in (char.owned_gems or []) if normalize_gem_key(g)]
        if owned and nk not in cur:
            cur.append(nk)
        elif not owned and nk in cur:
            cur = [g for g in cur if g != nk]
        char.owned_gems = cur
        save_characters(self.characters)
        self._refresh_all_views()

    def _on_toggle_unique_owned(self, unique_name: str, owned: bool) -> None:
        char = self._get_active_char()
        un = (unique_name or "").strip()
        ul = un.lower()
        if not ul:
            return
        cur = [u.strip() for u in (char.owned_uniques or []) if u.strip()]
        if owned and not any(u.lower() == ul for u in cur):
            cur.append(un)
        elif not owned:
            cur = [u for u in cur if u.lower() != ul]
        char.owned_uniques = cur
        save_characters(self.characters)
        self._refresh_all_views()

    def _search_recommended_slot_in_market(self, slot_key: str, rec: dict) -> None:
        rarity = str(rec.get("rarity") or "Rare").lower()
        if rarity.startswith("uniq") and rec.get("name"):
            self._search_market_from_overlay("unique", str(rec["name"]), open_tab=True)
        else:
            attrs = self._market_preferred_attributes()
            q = " ".join(f"{a}>=1" for a in attrs[:2]) if attrs else "life>=50 res>=20"
            self._search_market_from_overlay("attributes", q, open_tab=True)

    def _search_market_from_overlay(self, mode: str, query: str, open_tab: bool = False) -> None:
        q = (query or "").strip()
        if not q:
            return
        if open_tab:
            self._open_main_at_tab(TAB_MARKET)
        self.txt_market_search.setText(q)
        if mode == "misc":
            from .trade_api import SpecialMarketItem
            spec = SpecialMarketItem(kind="currency_or_misc", name=q, base_type=q, rarity="Currency")
            self._execute_market_search(special_item=spec, from_hotkey=not open_tab, append_eval=False)
        elif mode == "unique":
            # Si proviene de Estrategias de Atlas y no existe en UniqueDB, buscar como misceláneo/currency sin rarity=unique
            udb = get_unique_db()
            if udb.lookup(q) is None and any(
                k in q.lower()
                for k in (
                    "orb", "stone", "essence", "omen", "waystone", "fragment", "splinter",
                    "logbook", "audience", "barya", "ultimatum", "simulacrum", "tablet", "catalyst",
                    "distilled", "emotion", "rune", "soul core", "mirror", "shard", "scroll",
                )
            ):
                from .trade_api import SpecialMarketItem
                spec = SpecialMarketItem(kind="currency_or_misc", name=q, base_type=q, rarity="Currency")
                self._execute_market_search(special_item=spec, from_hotkey=not open_tab, append_eval=False)
            else:
                if hasattr(self, "txt_item_name_search"):
                    self.txt_item_name_search.setText(q)
                self._execute_market_search(item_name=q, from_hotkey=not open_tab, append_eval=False)
        else:
            self._execute_market_search(attribute_query=q, from_hotkey=not open_tab, append_eval=False)

    def _open_market_watchlist_focus(self) -> None:
        self._open_main_at_tab(TAB_MARKET)
        if hasattr(self, "market_sub_tabs"):
            self.market_sub_tabs.setCurrentIndex(0)
        if hasattr(self, "txt_item_name_search"):
            self.txt_item_name_search.setFocus()
            self.txt_item_name_search.selectAll()
        self.statusBar().showMessage(
            "🟠 Escribe el nombre del objeto único (o pulsa '📌 De mi Build') y dale a '⭐ Guardar en Watchlist'.",
            7000,
        )

    def _format_equip_scan_checklist(self, char: CharacterState) -> str:
        short_names = {
            "weapon": "Arma", "offhand": "Mano2", "helmet": "Casco", "chest": "Pecho",
            "gloves": "Guantes", "boots": "Botas", "amulet": "Amuleto",
            "ring1": "Anillo1", "ring2": "Anillo2", "belt": "Cinturón",
        }
        eq = dict(char.equipped_items or {})
        parts = []
        for sk, lbl in short_names.items():
            if sk in eq:
                parts.append(f"<span style='color:#4ade80;'>✅ {lbl}</span>")
            else:
                parts.append(f"<span style='color:#9ca3af;'>⬜ {lbl}</span>")
        return " · ".join(parts)


    # --------------------------------------------------------------------------
    # EVALUADOR MULTI-BUILD + MERCADO (F9)
    # --------------------------------------------------------------------------


    def _open_forge_from_paperdoll(self, slot_key: str, entry: Optional[dict] = None) -> None:
        self._open_main_at_tab(TAB_CRAFTING)
        self.crafting_tab.load_slot_or_equipped(slot_key, entry)

    def _open_slot_in_perfect_crafter(self, slot_key: str, rec: dict) -> None:
        self._open_main_at_tab(TAB_CRAFTING)
        if hasattr(self, "crafting_tab"):
            self.crafting_tab.load_perfect_item_from_entry(slot_key, rec)

    def _open_unique_hunting_guide(self, unique_name: str) -> None:
        self._open_main_at_tab(TAB_MARKET)
        if hasattr(self, "market_sub_tabs"):
            self.market_sub_tabs.setCurrentIndex(1)
        if hasattr(self, "unique_hunting_guide"):
            self.unique_hunting_guide.open_unique_hunting_guide(unique_name)

    def _get_cached_unique_price_ex(self, unique_name: str) -> Optional[float]:
        try:
            lg = str(self.settings.get("selected_league") or "Standard")
            q = self.trade_client.economy_cache.lookup_instant_unique_price(
                unique_name, lg, allow_fetch=False
            )
            if q is not None and q.exalted_value > 0:
                return float(q.exalted_value)
        except Exception:
            pass
        return None

    def _add_unique_to_watchlist(self, unique_name: str) -> tuple[bool, str]:
        nm = (unique_name or "").strip()
        if not nm:
            return (False, "Nombre de objeto inválido.")
        entry = f"unique:{nm}"
        wl = list(self.settings.get("market_watchlist") or [])
        if hasattr(self, "_is_unique_in_watchlist") and self._is_unique_in_watchlist(nm):
            msg = f"'{nm}' ya está en tu Watchlist (Mercado → Tasador & Watchlist)."
            self.statusBar().showMessage(f"✅ {msg}", 6000)
            if hasattr(self, "snackbar") and self.snackbar is not None:
                self.snackbar.show_message(f"✅ {msg}", "info")
            return (True, "Ya estaba en tu Watchlist.")
        if len(wl) >= 8:
            msg = "Watchlist llena (8/8). Quita algún ítem en Mercado → Tasador & Watchlist."
            self.statusBar().showMessage(f"⚠️ {msg}", 8000)
            if hasattr(self, "snackbar") and self.snackbar is not None:
                self.snackbar.show_message(f"⚠️ {msg}", "warning")
            return (False, msg)
        wl.append(entry)
        self.settings["market_watchlist"] = wl[:8]
        save_settings(self.settings)
        if hasattr(self, "_rebuild_watchlist_pills"):
            self._rebuild_watchlist_pills()
        msg = f"'{nm}' añadido a tu Watchlist (Mercado → Tasador & Watchlist)."
        self.statusBar().showMessage(f"⭐ {msg}", 7000)
        if hasattr(self, "snackbar") and self.snackbar is not None:
            self.snackbar.show_message(f"⭐ {msg}", "success")
        return (True, "Añadido a tu Watchlist.")

    def _on_overlay_preset_changed(self, preset: str) -> None:
        self.settings["overlay_preset"] = str(preset or "campaign")
        save_settings(self.settings)
        lbl = {
            "campaign": "Campaña (guía completa)",
            "farming": "Farmeo (barra 1-línea)",
            "trade": "Alijo / Trade (solo F9 y susurros)",
        }.get(preset, preset)
        msg = f"🎚️ Preset de Overlay: {lbl}"
        self.statusBar().showMessage(msg, 5000)
        if hasattr(self, "snackbar") and self.snackbar is not None:
            self.snackbar.show_message(msg, "info")

    def _search_upgrade_from_paperdoll(self, slot_key: str, entry: Optional[dict]) -> None:
        self.tabs.setCurrentIndex(TAB_MARKET)
        attrs = self._market_preferred_attributes()
        st = (entry.get("stats") or {}) if entry else {}
        if slot_key == "boots":
            query = "move_speed>=25 life>=60 res>=30"
        elif slot_key == "amulet":
            query = "spirit>=25 life>=50"
        elif entry and float(st.get("spell_gem_levels", st.get("level_spell", 0)) or 0) > 0:
            query = "spell_gems>=2 cast>=15"
        elif entry and slot_key in ("weapon", "offhand") and float(entry.get("phys_dps", 0) or 0) >= 50:
            query = "melee_gems>=1 attack_speed>=12 crit_bonus>=15"
        elif attrs:
            query = " ".join(f"{a}>=1" for a in attrs[:3])
        else:
            query = "life>=60 res>=30"
        self.txt_market_search.setText(query)
        fam = "ring" if slot_key in ("ring1", "ring2") else slot_key
        self._execute_market_search(attribute_query=query, slot_family=fam, from_hotkey=False)


    def _schedule_save_settings(self) -> None:
        if hasattr(self, "_save_settings_timer"):
            self._save_settings_timer.start()
        else:
            save_settings(self.settings)

    def _schedule_save_characters(self) -> None:
        if hasattr(self, "_save_chars_timer"):
            self._save_chars_timer.start()
        else:
            save_characters(self.characters)

    def _on_periodic_tick(self) -> None:
        if self._shutting_down:
            return
        if getattr(self, "_pending_auto_shutdown", False):
            self._pending_auto_shutdown = False
            self.shutdown_application()
            return
        self._log_batch_active = True
        self._log_batch_dirty = False
        try:
            self.log_tailer.poll()
        finally:
            self._log_batch_active = False
        if self._log_batch_dirty:
            self._log_batch_dirty = False
            self._schedule_save_characters()
            self._schedule_save_settings()
            self._refresh_all_views()
        fg = get_foreground_window_title()
        poe_focused = is_poe2_foreground(fg)
        app_inst = QApplication.instance()
        qt_active = bool(app_inst is not None and app_inst.activeWindow() is not None)
        relevant_focus = poe_focused or ("poe 2 companion" in fg.lower()) or qt_active
        if relevant_focus != self._last_relevant_focus:
            self._last_relevant_focus = relevant_focus
            self.hotkey_filter.set_price_hotkey_enabled(relevant_focus)
            self._apply_overlay_blur_auto_hide(relevant_focus)

        scan_active = bool(self._equip_scan_mode or self.settings.get("inventory_scan_mode", False))
        want_interval = 450 if (relevant_focus or scan_active) else 1500
        if self.log_timer.interval() != want_interval:
            self.log_timer.setInterval(want_interval)

        now_mono = time.monotonic()
        # Seguridad UX: no dejar el modo escaneo de equipo ni lote inventario activos por accidente.
        if self._equip_scan_mode and not relevant_focus:
            if not self._equip_scan_idle_since:
                self._equip_scan_idle_since = now_mono
            elif (now_mono - self._equip_scan_idle_since) >= 300.0:  # 5 minutos
                self._on_equip_scan_mode_toggled(False)
                self.statusBar().showMessage("🛡️ Escaneo de Mi Equipo desactivado automáticamente (sin actividad).", 7000)
                self._equip_scan_idle_since = 0.0
        else:
            self._equip_scan_idle_since = 0.0

        if bool(self.settings.get("inventory_scan_mode", False)) and not relevant_focus:
            if not self._inventory_scan_idle_since:
                self._inventory_scan_idle_since = now_mono
            elif (now_mono - self._inventory_scan_idle_since) >= 60.0:  # 1 minuto
                self.settings["inventory_scan_mode"] = False
                save_settings(self.settings)
                if hasattr(self, "chk_inventory_scan_mode"):
                    self.chk_inventory_scan_mode.blockSignals(True)
                    self.chk_inventory_scan_mode.setChecked(False)
                    self.chk_inventory_scan_mode.blockSignals(False)
                self._sync_inventory_scan_overlay_state()
                self.statusBar().showMessage("📦 Modo lote inventario desactivado automáticamente (PoE2/ventana no activa).", 7000)
                self._inventory_scan_idle_since = 0.0
        else:
            self._inventory_scan_idle_since = 0.0

        need_proc_poll = bool(
            self.settings.get("auto_close_with_poe2", False)
            or self.settings.get("pending_client_txt_cleanup", False)
        )
        if need_proc_poll:
            self._proc_check_ticks += 1
            if self._proc_check_ticks >= 14 and not self._proc_check_busy:
                self._proc_check_ticks = 0
                self._check_poe2_running_async()

        if self.overlay.isVisible() and self.overlay.view_mode == "strip":
            self._refresh_farming_strip()

    def _check_poe2_running_async(self) -> None:
        self._proc_check_busy = True

        def _worker() -> None:
            try:
                poe_alive = _is_poe2_process_running()
                if poe_alive:
                    self._saw_poe2_running = True
                else:
                    if self.settings.get("pending_client_txt_cleanup", False) and not getattr(self, "_client_cleanup_busy", False):
                        QTimer.singleShot(0, self, self._execute_scheduled_client_txt_cleanup_async)
                        return
                    if self._saw_poe2_running and self.settings.get("auto_close_with_poe2", False) and not self._shutting_down:
                        self._pending_auto_shutdown = True
            finally:
                self._proc_check_busy = False

        threading.Thread(target=_worker, daemon=True).start()

    def _apply_saved_popup_positions(self) -> None:
        for _pkey, _popup in (
            ("upgrade_popup_pos", getattr(self, "upgrade_popup", None)),
            ("waystone_popup_pos", getattr(self, "waystone_popup", None)),
            ("price_toast_pos", getattr(self, "price_toast_popup", None)),
            ("whisper_popup_pos", getattr(self, "trade_whisper_popup", None)),
        ):
            if _popup is None or not hasattr(_popup, "set_saved_position"):
                continue
            _raw_pos = self.settings.get(_pkey)
            if isinstance(_raw_pos, (list, tuple)) and len(_raw_pos) == 2:
                try:
                    _popup.set_saved_position((int(_raw_pos[0]), int(_raw_pos[1])))
                except (TypeError, ValueError):
                    _popup.set_saved_position(None)
            else:
                _popup.set_saved_position(None)

    def _refresh_client_txt_size_label(self) -> None:
        if not hasattr(self, "lbl_client_size"):
            return
        path = str(self.settings.get("client_txt_path", "") or "").strip()
        sz = get_client_txt_size_mb(path)
        pending = bool(self.settings.get("pending_client_txt_cleanup", False))
        if hasattr(self, "btn_clean_client_txt"):
            self.btn_clean_client_txt.setText(
                "🧹 Cancelar limpieza" if pending else "🧹 Limpiar al cerrar PoE 2"
            )
            self.btn_clean_client_txt.setEnabled(bool(path) and (sz > 10.0 or pending))
        if not path or sz <= 0.0:
            self.lbl_client_size.setText("📄 Client.txt: no detectado")
            self.lbl_client_size.setStyleSheet("color:#9ca3af; font-size:11px;")
        elif pending:
            self.lbl_client_size.setText(
                f"🧹 Client.txt: {sz:.1f} MB — limpieza programada automáticamente al cerrar PoE 2."
            )
            self.lbl_client_size.setStyleSheet("color:#fde68a; font-size:11px; font-weight:700;")
        elif sz >= CLIENT_TXT_WARN_MB:
            self.lbl_client_size.setText(
                f"⚠️ Client.txt muy grande ({sz:.1f} MB). Recomendado optimizarlo al cerrar PoE 2."
            )
            self.lbl_client_size.setStyleSheet("color:#fca5a5; font-size:11px; font-weight:700;")
        else:
            self.lbl_client_size.setText(f"📄 Tamaño de Client.txt: {sz:.1f} MB")
            self.lbl_client_size.setStyleSheet("color:#93c5fd; font-size:11px;")

    def _check_large_client_txt_on_startup(self) -> None:
        if self._shutting_down:
            return
        self._refresh_client_txt_size_label()
        path = str(self.settings.get("client_txt_path", "") or "").strip()
        if not path:
            return
        if self.settings.get("pending_client_txt_cleanup", False):
            if not _is_poe2_process_running():
                self._execute_scheduled_client_txt_cleanup_async()
            return
        sz = get_client_txt_size_mb(path)
        if sz < CLIENT_TXT_WARN_MB:
            return
        today = datetime.now().strftime("%Y-%m-%d")
        if str(self.settings.get("client_txt_warn_dismissed_date") or "") == today:
            return
        self._prompt_or_schedule_client_txt_cleanup(manual=False)

    def _prompt_or_schedule_client_txt_cleanup(self, manual: bool = False) -> None:
        path = str(self.settings.get("client_txt_path", "") or "").strip()
        if not path or not os.path.isfile(path):
            if manual:
                QMessageBox.information(self, "Client.txt", "No hay un archivo Client.txt válido configurado.")
            return
        if manual and self.settings.get("pending_client_txt_cleanup", False):
            self.settings["pending_client_txt_cleanup"] = False
            save_settings(self.settings)
            self._refresh_client_txt_size_label()
            self.show_snackbar("Limpieza automática de Client.txt cancelada.", kind="info")
            return
        sz = get_client_txt_size_mb(path)
        ans = QMessageBox.question(
            self,
            "Optimizar Client.txt",
            f"Tu archivo Client.txt pesa {sz:.1f} MB.\n\n"
            "¿Quieres que PoE 2 Companion lo recorte automáticamente conservando los últimos "
            "8 MB de historial reciente en cuanto se cierre Path of Exile 2?\n"
            "(Esto acelera la lectura y libera espacio en disco sin afectar tu juego.)",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if ans == QMessageBox.StandardButton.Yes:
            self.settings["pending_client_txt_cleanup"] = True
            save_settings(self.settings)
            self._refresh_client_txt_size_label()
            if not _is_poe2_process_running():
                self._execute_scheduled_client_txt_cleanup_async()
            else:
                self.show_snackbar(
                    "🧹 Limpieza programada: se ejecutará automáticamente al cerrar PoE 2.",
                    kind="success",
                    duration_ms=5500,
                )
        elif not manual:
            self.settings["client_txt_warn_dismissed_date"] = datetime.now().strftime("%Y-%m-%d")
            save_settings(self.settings)

    def _execute_scheduled_client_txt_cleanup_async(self) -> None:
        if getattr(self, "_client_cleanup_busy", False):
            return
        path = str(self.settings.get("client_txt_path", "") or "").strip()
        if not path:
            self.settings["pending_client_txt_cleanup"] = False
            save_settings(self.settings)
            return
        self._client_cleanup_busy = True

        def _worker() -> None:
            res = trim_client_txt_safely(path, keep_tail_mb=8.0)
            QTimer.singleShot(0, self, lambda r=res, fp=path: self._on_client_txt_cleanup_done(fp, r))

        threading.Thread(target=_worker, daemon=True, name="poe2_trim_client_txt").start()

    def _on_client_txt_cleanup_done(self, filepath: str, res: dict) -> None:
        self._client_cleanup_busy = False
        if res.get("ok"):
            self.settings["pending_client_txt_cleanup"] = False
            save_settings(self.settings)
            if hasattr(self, "log_tailer"):
                self.log_tailer.set_filepath(filepath)
            msg = (
                f"✅ Client.txt optimizado al cerrar PoE 2 ({res.get('before_mb', 0):.1f} MB → {res.get('after_mb', 0):.1f} MB)."
            )
            self.statusBar().showMessage(msg, 8000)
            if hasattr(self, "snackbar") and self.snackbar is not None:
                self.snackbar.show_message(msg, "success", duration_ms=6000)
        else:
            self.statusBar().showMessage(f"⚠️ No se pudo limpiar Client.txt: {res.get('error', '')}", 7000)
        self._refresh_client_txt_size_label()
        if self._saw_poe2_running and self.settings.get("auto_close_with_poe2", False) and not self._shutting_down:
            self._pending_auto_shutdown = True

    def trigger_one_button_hover_eval(self) -> None:
        self._start_hover_auto_copy(mode="eval")

    def trigger_hideout_hotkey(self) -> None:
        """Envía /hideout a PoE 2 si está en primer plano (1 pulsación = 1 comando legal)."""
        if not is_poe2_foreground():
            return
        if not send_poe2_chat_command("/hideout"):
            if QApplication.instance():
                QApplication.clipboard().setText("/hideout")
            self.statusBar().showMessage("📋 /hideout copiado al portapapeles.", 3500)

    def _record_f9_loot_drop(self, label: str, equiv_ex: float) -> None:
        if equiv_ex <= 0:
            return
        self.session_tracker.record_loot_drop(label, float(equiv_ex))
        save_session_history(self.session_tracker.to_dict())
        self._refresh_farming_strip()
        if hasattr(self, "character_hub"):
            if hasattr(self.character_hub, "_refresh_session"):
                self.character_hub._refresh_session()
            elif hasattr(self.character_hub, "_refresh_session_tab"):
                self.character_hub._refresh_session_tab()
        self.statusBar().showMessage(f"💰 Sumado a sesión: {label} (+{equiv_ex:.1f} Ex)", 5000)

    def _on_toggle_auto_f9_loot(self, enabled: bool) -> None:
        self.settings["auto_log_f9_loot_to_session"] = bool(enabled)
        save_settings(self.settings)
        self.statusBar().showMessage(
            "💰 Auto-sumar drops F9 a Sesión ACTIVADO (modo WealthyExile)."
            if enabled
            else "💰 Auto-sumar drops F9 a Sesión desactivado.",
            4500,
        )

    def trigger_equip_slot_hotkey(self) -> None:
        """
        Tecla F10:
        - Si la tarjeta flotante '¡MEJORA +X%!' está visible en pantalla, confirma 'Equipado ahora (F10)'.
        - Si está activo "Modo lote inventario", captura el objeto bajo el cursor y lo guarda en el
          inventario escaneado (para comparar luego con F9 sin repetir F10).
        - Si no, registra la pieza como equipada (base F10) en su ranura.
        """
        if self.upgrade_popup.confirm_current_equip():
            return
        if self._equip_scan_mode:
            self._start_hover_auto_copy(mode="equip")
            return
        if bool(self.settings.get("inventory_scan_mode", False)):
            self._start_hover_auto_copy(mode="inventory")
            return
        self._start_hover_auto_copy(mode="equip")

    def _save_popup_pos(self, key: str, x: int, y: int) -> None:
        self.settings[key] = [int(x), int(y)]
        self._schedule_save_settings()

    def _start_hover_auto_copy(self, mode: str = "eval") -> None:
        if mode == "eval":
            self._last_f9_ts = time.monotonic()
            if getattr(self, "upgrade_popup", None) is not None and self.upgrade_popup.isVisible():
                self.upgrade_popup.hide()
        if self._hover_capture_busy:
            return

        fg_title = get_foreground_window_title()
        if "poe 2 companion" in fg_title.lower():
            if mode == "equip":
                self._register_clipboard_as_equipped()
            elif mode == "inventory":
                self._register_clipboard_as_inventory_item()
            else:
                self.evaluate_and_price_clipboard(from_hotkey=True)
            return

        if not is_poe2_foreground(fg_title):
            return

        self._hover_capture_busy = True
        self._hover_capture_mode = mode
        cb = QApplication.clipboard()
        self._saved_pre_capture_clip = cb.text() or ""
        cb.clear()
        self._hover_poll_attempts = 0
        self._hover_fallback_stage = 0

        QTimer.singleShot(15, self._dispatch_auto_ctrl_c)

    def _dispatch_auto_ctrl_c(self) -> None:
        try:
            # En modo evaluación (F9), usar Ctrl+Alt+C para leer Prefijos/Sufijos y Tiers exactos.
            send_ctrl_c_to_active_window(include_alt=(self._hover_capture_mode == "eval"))
        except Exception:
            pass
        QTimer.singleShot(30, self._poll_auto_copied_item)

    def _poll_auto_copied_item(self) -> None:
        cb = QApplication.clipboard()
        new_text = (cb.text() or "").strip()
        if new_text:
            mode = self._hover_capture_mode
            self._hover_capture_busy = False
            if mode == "equip":
                self._register_clipboard_as_equipped()
            elif mode == "inventory":
                self._register_clipboard_as_inventory_item()
            else:
                self.evaluate_and_price_clipboard(from_hotkey=True)
            return

        self._hover_poll_attempts += 1
        # En anillos/únicos de PoE 2, Ctrl+Alt+C puede ser interceptado por ALT INSPECT / comparación doble.
        # Si el portapapeles sigue vacío, reintentar automáticamente con Ctrl+C plano (sin Alt).
        if self._hover_poll_attempts == 4 and self._hover_fallback_stage == 0:
            self._hover_fallback_stage = 1
            try:
                send_ctrl_c_to_active_window(include_alt=False)
            except Exception:
                pass
        elif self._hover_poll_attempts == 9 and self._hover_fallback_stage == 1:
            self._hover_fallback_stage = 2
            try:
                send_ctrl_c_to_active_window(include_alt=False)
            except Exception:
                pass
        if self._hover_poll_attempts < 14:
            QTimer.singleShot(30, self._poll_auto_copied_item)
            return

        self._hover_capture_busy = False
        if self._saved_pre_capture_clip:
            cb.setText(self._saved_pre_capture_clip)
        if self._hover_capture_mode == "inventory":
            key_hint = "F10 (modo inventario)"
        elif self._hover_capture_mode == "equip":
            key_hint = "F10"
        else:
            key_hint = str(self.settings.get("price_check_hotkey", "F9") or "F9")
        self._notify_price_message(
            f"Pon el cursor encima de un objeto en PoE 2 y pulsa {key_hint}.",
            force_floating=True,
        )

    def _on_passive_clipboard_changed(self) -> None:
        """Si el jugador pulsa Ctrl+C manualmente dentro de PoE 2, compara mejoras al instante sin pedir F9."""
        if self._shutting_down or self._hover_capture_busy:
            return
        if not is_poe2_foreground():
            self._maybe_detect_clipboard_build(QApplication.clipboard().text() or "")
            return
        txt = (QApplication.clipboard().text() or "").strip()
        if not txt or ("Rarity:" not in txt and "Rareza:" not in txt):
            return
        if is_waystone_clipboard_text(txt):
            ws_fp = hashlib.sha1(txt.encode("utf-8", errors="ignore")).hexdigest()[:12]
            if ws_fp != self._last_ws_clip_fp:
                self._last_ws_clip_fp = ws_fp
                ws_rep = analyze_clipboard_waystone(txt, self._get_active_build())
                if ws_rep is not None:
                    self.waystone_popup.show_report(ws_rep)
            return
        detailed = parse_detailed_clipboard_item(txt)
        if detailed is None or detailed.unidentified:
            return
        fp = make_item_fingerprint(detailed)
        if fp == self._last_auto_clip_fp:
            return
        # Modo Escaneo de Mi Equipo (Ctrl+C directo desde Personaje & Sesión, sin chocar con Mercado).
        if self._equip_scan_mode:
            self._last_auto_clip_fp = fp
            self._equip_item_and_notify(detailed)
            return
        if fp in self._ignored_item_fps:
            return
        # Modo lote inventario: Ctrl+C guarda el objeto en inventario (sin popup).
        if bool(self.settings.get("inventory_scan_mode", False)):
            char = self._get_active_char()
            build = self._get_active_build()
            fit_sc = evaluate_item_across_builds(
                detailed,
                build,
                self.builds,
                char.level,
                active_char=char,
                damage_types_override=self._damage_types_for_current_build(build),
            ).active_fit
            score_val = fit_sc.score_float if fit_sc else 50.0
            slot_lbl, was_new = self._add_item_to_scanned_inventory(detailed, score_val)
            if slot_lbl:
                self._last_auto_clip_fp = fp
                nm = detailed.name or detailed.base_type
                verb = "Añadido" if was_new else "Actualizado"
                msg = f"📦 {verb} en inventario ({slot_lbl}): {nm} (Score {score_val:.1f})"
                self.statusBar().showMessage(msg, 5000)
                self.overlay.show_price_message(msg)
            return
        self._last_auto_clip_fp = fp
        self._evaluate_passive_detected_item(detailed, only_show_if_upgrade=False)

    def _on_passive_ocr_tooltip_lines(self, lines: list[str]) -> None:
        """Recibe líneas leídas por Windows OCR sin pulsar ninguna tecla cuando el cursor reposa sobre un ítem."""
        if (
            self._shutting_down
            or self._hover_capture_busy
            or self._equip_scan_mode
            or bool(self.settings.get("inventory_scan_mode", False))
            or (getattr(self, "price_toast_popup", None) is not None and self.price_toast_popup.isVisible())
            or ((time.monotonic() - float(getattr(self, "_last_f9_ts", 0.0))) < 6.0)
        ):
            return
        detailed = parse_ocr_tooltip_item(lines)
        if detailed is None or detailed.unidentified:
            return
        fp = make_item_fingerprint(detailed)
        if fp in self._ignored_item_fps or fp == self._last_auto_clip_fp:
            return
        self._evaluate_passive_detected_item(detailed, only_show_if_upgrade=True)

    def _evaluate_passive_detected_item(self, detailed: DetailedItem, only_show_if_upgrade: bool = True) -> None:
        char = self._get_active_char()
        active_build = self._get_active_build()
        report = evaluate_item_across_builds(
            detailed,
            active_build=active_build,
            all_builds=self.builds,
            char_level=char.level,
            active_char=char,
            damage_types_override=self._damage_types_for_current_build(active_build),
        )
        comp = report.slot_comparison
        if comp is None:
            return
        if only_show_if_upgrade and not comp.is_upgrade:
            return

        self._last_auto_clip_fp = make_item_fingerprint(detailed)
        extra_lines: list[str] = []
        if report.best_alt_fit:
            bf = report.best_alt_fit
            who = bf.character_name or bf.build_title[:22]
            extra_lines.append(f"<b style='color:#38bdf8;'>💡 También sirve a {_html(who)} ({bf.tier})</b>")
        vs_prev = None
        fam_p = infer_equipment_slot_family(detailed)
        prev_it = self._last_f9_item_by_family.get(fam_p) if fam_p else None
        if prev_it is not None and make_item_fingerprint(prev_it) != make_item_fingerprint(detailed):
            vs_prev = compare_two_items_for_build(
                prev_it, detailed, active_build, char.level,
                damage_types_override=self._damage_types_for_current_build(active_build),
            )
        self.upgrade_popup.show_comparison(
            detailed, comp, extra_html="<br>".join(extra_lines), vs_prev_comp=vs_prev
        )

    def _register_clipboard_as_inventory_item(self) -> None:
        clip = QApplication.clipboard().text()
        detailed = parse_detailed_clipboard_item(clip)
        if detailed is None:
            self.overlay.show_price_message("Pon el ratón sobre un objeto del inventario en PoE 2 y pulsa F10 (modo inventario).")
            return
        char = self._get_active_char()
        build = self._get_active_build()
        fit_sc = (
            evaluate_item_across_builds(
                detailed,
                build,
                self.builds,
                char.level,
                active_char=char,
                damage_types_override=self._damage_types_for_current_build(build),
            ).active_fit
        )
        score_val = fit_sc.score_float if fit_sc else 50.0
        slot_lbl, was_new = self._add_item_to_scanned_inventory(detailed, score_val)
        if not slot_lbl:
            self.overlay.show_price_message(f"'{detailed.base_type}' no es una pieza equipable de personaje.")
            return
        verb = "Añadido" if was_new else "Actualizado"
        msg = f"📦 {verb} en inventario ({slot_lbl}): {detailed.name or detailed.base_type} (Score {score_val:.1f})"
        self.statusBar().showMessage(msg)
        self.overlay.show_price_message(msg)

    def _on_main_tab_changed(self, index: int) -> None:
        if index != TAB_TREE and getattr(self, "_tree_trace_mode", False):
            self._on_tree_trace_mode_toggled(False)
        was_dirty = index in self._dirty_tabs
        self._flush_dirty_tab(index)
        if index == TAB_CHARACTER and hasattr(self, "character_hub") and not was_dirty:
            self.character_hub.refresh_view(
                self._get_active_char(),
                self._get_active_build(),
                phase_progress=getattr(self, "_last_progress", None),
            )

    def _on_equip_scan_mode_toggled(self, active: bool) -> None:
        self._equip_scan_mode = bool(active)
        self._equip_scan_session_slots = set()
        self._equip_scan_idle_ticks = 0
        if self._equip_scan_mode:
            if getattr(self, "upgrade_popup", None) is not None:
                self.upgrade_popup.hide()
            if getattr(self, "price_toast_popup", None) is not None:
                self.price_toast_popup.hide()
        if self._equip_scan_mode and bool(self.settings.get("inventory_scan_mode", False)):
            self.settings["inventory_scan_mode"] = False
            save_settings(self.settings)
            if hasattr(self, "chk_inventory_scan_mode"):
                self.chk_inventory_scan_mode.blockSignals(True)
                self.chk_inventory_scan_mode.setChecked(False)
                self.chk_inventory_scan_mode.blockSignals(False)
        if hasattr(self, "character_hub"):
            self.character_hub.set_equip_scan_active(self._equip_scan_mode)
        char = self._get_active_char()
        if hasattr(self, "overlay") and hasattr(self.overlay, "set_equip_scan_mode"):
            self.overlay.set_equip_scan_mode(
                self._equip_scan_mode,
                len(char.equipped_items),
                self._format_equip_scan_checklist(char) if self._equip_scan_mode else "",
            )
        if self._equip_scan_mode:
            self._last_auto_clip_fp = ""
            self.statusBar().showMessage(
                "🛡️ Escaneo de Mi Equipo ACTIVO: en PoE 2 pasa el ratón por cada pieza equipada y pulsa Ctrl+C.",
                10000,
            )
        else:
            self.statusBar().showMessage("Escaneo de Mi Equipo finalizado.", 4000)

    def _equip_item_and_notify(
        self, detailed: DetailedItem, preferred_slot_key: str = ""
    ) -> str:
        char = self._get_active_char()
        build = self._get_active_build()
        fit_sc = (
            evaluate_item_across_builds(
                detailed,
                build,
                self.builds,
                char.level,
                active_char=char,
                damage_types_override=self._damage_types_for_current_build(build),
            ).active_fit
        )
        score_val = fit_sc.score_float if fit_sc else 50.0
        slot_lbl = equip_item_in_character_slot(
            char, detailed, score_val, preferred_slot_key=preferred_slot_key
        )
        if not slot_lbl:
            msg = f"'{detailed.base_type}' no es una pieza equipable de personaje."
            self.statusBar().showMessage(msg, 5000)
            self.overlay.show_price_message(msg)
            return ""
        save_characters(self.characters)
        self._refresh_equipped_gear_summary_bar(char)
        if self._equip_scan_mode:
            if hasattr(self, "_play_app_sound"):
                self._play_app_sound("equip")
            if not hasattr(self, "_equip_scan_session_slots"):
                self._equip_scan_session_slots = set()
            self._equip_scan_session_slots.add(slot_lbl)
            scanned_n = len(self._equip_scan_session_slots)
            if scanned_n >= 10:
                self._on_equip_scan_mode_toggled(False)
                done_msg = "🎉 ¡Equipo completo 10/10 guardado! Escaneo finalizado automáticamente."
                self.statusBar().showMessage(done_msg, 8000)
                self.overlay.show_price_message(done_msg)
                if getattr(self, "phase_toast", None) is not None:
                    self.phase_toast.show_toast(
                        "🎉 ¡Equipo 10/10 actualizado!",
                        "Escaneo finalizado automáticamente. Ya puedes volver a usar F9.",
                        accent="#4ade80",
                        duration_ms=4000,
                    )
                return slot_lbl
            if hasattr(self, "overlay") and hasattr(self.overlay, "set_equip_scan_mode"):
                self.overlay.set_equip_scan_mode(
                    True, scanned_n, self._format_equip_scan_checklist(char)
                )
            msg = (
                f"✅ [{scanned_n}/10] Fijado en {slot_lbl}: "
                f"{detailed.name or detailed.base_type} (Score {score_val:.1f})"
            )
            self.statusBar().showMessage(msg, 6000)
            self.overlay.show_price_message(msg)
            if getattr(self, "phase_toast", None) is not None:
                self.phase_toast.show_toast(
                    f"✅ [{scanned_n}/10] {slot_lbl} actualizado",
                    f"{detailed.name or detailed.base_type} (Score {score_val:.1f})",
                    accent="#34d399",
                    duration_ms=2400,
                )
            return slot_lbl
        msg = (
            f"✅ [{len(char.equipped_items)}/10] Fijado en {slot_lbl}: "
            f"{detailed.name or detailed.base_type} (Score {score_val:.1f})"
        )
        self.statusBar().showMessage(msg, 6000)
        self.overlay.show_price_message(msg)
        return slot_lbl

    def _register_clipboard_as_equipped(
        self, preferred_slot_key: str = "", from_paperdoll: bool = False
    ) -> None:
        # Si el modo inventario está activo (y no se llamó desde Mi Equipo), F10 guarda en inventario.
        if (not from_paperdoll and not self._equip_scan_mode) and bool(self.settings.get("inventory_scan_mode", False)):
            self._register_clipboard_as_inventory_item()
            return
        clip = QApplication.clipboard().text()
        detailed = parse_detailed_clipboard_item(clip)
        if detailed is None:
            eq_lbl = str(self.settings.get("equip_register_hotkey", "F10") or "F10")
            if from_paperdoll:
                QMessageBox.information(
                    self,
                    "No hay objeto copiado",
                    "El portapapeles no contiene un objeto válido de Path of Exile 2.\n\n"
                    "• Opción fácil: activa '🎯 Escanear Mi Equipo (Ctrl+C)', abre tu inventario (I) en PoE 2 y pulsa Ctrl+C sobre cada pieza equipada.\n"
                    f"• O apunta la pieza en PoE 2 y pulsa Ctrl+C (o {eq_lbl}) y vuelve a pulsar 'Pegar'.",
                )
            else:
                self.overlay.show_price_message(
                    f"Pon el ratón sobre tu pieza equipada en PoE 2 y pulsa {eq_lbl} (o activa Escaneo Ctrl+C en Mi Equipo)."
                )
            return
        self._equip_item_and_notify(detailed, preferred_slot_key=preferred_slot_key)

    def _remove_character_equipped_slot(self, slot_key: str) -> None:
        char = self._get_active_char()
        if slot_key in char.equipped_items:
            char.equipped_items.pop(slot_key, None)
            save_characters(self.characters)
            self._refresh_equipped_gear_summary_bar(char)
            if self._equip_scan_mode and hasattr(self, "overlay") and hasattr(self.overlay, "set_equip_scan_mode"):
                self.overlay.set_equip_scan_mode(
                    True, len(char.equipped_items), self._format_equip_scan_checklist(char)
                )
            lbl = EQUIPMENT_SLOT_LABELS.get(slot_key, slot_key.upper())
            self.statusBar().showMessage(f"🗑️ Quitada pieza de {lbl}.", 4000)

    def _clear_character_equipped_gear_confirmed(self) -> None:
        char = self._get_active_char()
        if not char.equipped_items:
            return
        if QMessageBox.question(
            self,
            "Limpiar equipo fijado",
            f"¿Quitar las {len(char.equipped_items)} piezas fijadas de {char.name}?",
        ) == QMessageBox.StandardButton.Yes:
            self._clear_character_equipped_gear()

    def _on_confirm_equip_from_popup(self, item: DetailedItem, score: float, slot_key: str) -> None:
        if getattr(item, "from_ocr", False) and (not item.name or item.name.strip().isdigit()):
            msg = "Usa F10 / Ctrl+C sobre el objeto en PoE 2 para fijarlo con exactitud."
            self.statusBar().showMessage(msg, 6000)
            self.overlay.show_price_message(msg)
            return
        char = self._get_active_char()
        slot_lbl = equip_item_in_character_slot(char, item, score, preferred_slot_key=slot_key)
        save_characters(self.characters)
        self._refresh_equipped_gear_summary_bar(char)
        msg = f"✅ Equipado registrado en {slot_lbl}: {item.name or item.base_type} (Score {score:.1f})"
        self.statusBar().showMessage(msg)
        self.overlay.show_price_message(msg)

    def _on_ignore_item_from_popup(self, item: DetailedItem) -> None:
        self._ignored_item_fps.add(make_item_fingerprint(item))

    def _clear_character_equipped_gear(self) -> None:
        char = self._get_active_char()
        char.equipped_items.clear()
        save_characters(self.characters)
        self._refresh_equipped_gear_summary_bar(char)
        if self._equip_scan_mode and hasattr(self, "overlay") and hasattr(self.overlay, "set_equip_scan_mode"):
            self.overlay.set_equip_scan_mode(
                True, 0, self._format_equip_scan_checklist(char)
            )
        self.statusBar().showMessage(f"🗑️ Equipo registrado de {char.name} reiniciado.")

    def _reevaluate_character_equipped_gear(self) -> None:
        char = self._get_active_char()
        build = self._get_active_build()
        dmg_ov = self._damage_types_for_current_build(build) if build is not None else None
        updated, notes = reevaluate_character_equipped_items(
            char,
            build,
            damage_types_override=dmg_ov,
            remove_exact_duplicates=True,
        )
        save_characters(self.characters)
        self._refresh_equipped_gear_summary_bar(char)
        if hasattr(self, "character_hub"):
            self.character_hub.refresh_view(char, build)
        summary = f"🔄 Equipo de {char.name} re-evaluado ({updated} ranuras)."
        if notes:
            summary += " " + " ".join(notes)
        self.statusBar().showMessage(summary, 7000)

    def _search_priority_upgrade_in_trade(
        self,
        slot_key: str,
        attr_query: str,
        max_price: Optional[float],
        currency: str,
    ) -> None:
        self.tabs.setCurrentIndex(TAB_MARKET)
        if hasattr(self, "txt_market_search"):
            self.txt_market_search.setText(attr_query)
        self._execute_market_search(
            attribute_query=attr_query,
            slot_family=slot_key,
            max_price_amount=max_price,
            max_price_currency=currency,
        )

    def _refresh_health_strip(self, char: Optional[CharacterState], build: Optional[BuildGuide]) -> None:
        if not hasattr(self, "health_strip_lay"):
            return
        _clear_layout(self.health_strip_lay)
        items = compute_app_health_items(char, build, self.settings, filter_dir=detect_poe2_filter_dir())
        if not items:
            lbl_ok = QLabel("<span style='color:#6ee7b7;font-size:11px;font-weight:700;'>✅ Todo en orden: Client.txt, build, equipo y filtro listos.</span>")
            lbl_ok.setTextFormat(Qt.TextFormat.RichText)
            self.health_strip_lay.addWidget(lbl_ok)
            self.health_strip_lay.addStretch(1)
            return
        for it in items:
            lbl = QLabel(f"<span style='color:#fde68a;font-size:10.5px;font-weight:700;'>{_html(it['text'])}</span>")
            lbl.setTextFormat(Qt.TextFormat.RichText)
            self.health_strip_lay.addWidget(lbl)
            btn = QPushButton(it["cta"])
            btn.setStyleSheet("font-size:10px; padding:1px 7px;")
            act = it["action"]
            if act == "wizard":
                btn.clicked.connect(self._open_quick_setup_wizard)
            elif act == "builds":
                btn.clicked.connect(lambda: self.tabs.setCurrentIndex(TAB_BUILDS))
            elif act == "gear":
                btn.clicked.connect(lambda: (self.tabs.setCurrentIndex(TAB_CHARACTER), self.character_hub.open_sub_tab(0)))
            elif act == "filter":
                btn.clicked.connect(lambda: (self.tabs.setCurrentIndex(TAB_CHARACTER), self.character_hub.open_sub_tab(2)))
            self.health_strip_lay.addWidget(btn)
        self.health_strip_lay.addStretch(1)

    def _on_overlay_sections_changed(self, *_args) -> None:
        secs = {k: cb.isChecked() for k, cb in getattr(self, "_overlay_section_checks", {}).items()}
        self.settings["overlay_sections"] = secs
        save_settings(self.settings)
        if hasattr(self.overlay, "apply_section_visibility"):
            self.overlay.apply_section_visibility(secs)

    def _play_app_sound(self, kind: str = "whisper") -> bool:
        vol = max(0, min(100, int(self.settings.get("app_sound_volume", 75) or 0)))
        if vol <= 0:
            return False
        played = play_sample_sound(vol / 100.0, kind=kind)
        if not played and QApplication.instance():
            try:
                QApplication.beep()
            except Exception:
                pass
        return played

    def _on_app_sound_vol_changed(self, value: int) -> None:
        v = max(0, min(100, int(value)))
        self.settings["app_sound_volume"] = v
        if hasattr(self, "lbl_app_sound_vol"):
            self.lbl_app_sound_vol.setText(f"{v}%" if v > 0 else "Silencio")
        self._schedule_save_settings()
        if v > 0 and hasattr(self, "_app_sound_preview_timer"):
            self._app_sound_preview_timer.start()

    def _play_test_app_sound(self) -> None:
        v = max(0, min(100, int(self.settings.get("app_sound_volume", 75) or 0)))
        if v <= 0:
            self.statusBar().showMessage("Volumen en 0% (silencio).", 3500)
            return
        self._play_app_sound("whisper")

    def _on_trade_whisper_sound_toggled(self, checked: bool) -> None:
        self.settings["trade_whisper_sound"] = bool(checked)
        save_settings(self.settings)
        if checked and int(self.settings.get("app_sound_volume", 75) or 0) > 0:
            self._play_app_sound("whisper")

    def _export_personal_backup_dialog(self) -> None:
        default_name = f"PoE2Companion_Backup_{time.strftime('%Y%m%d_%H%M')}.zip"
        path, _ = QFileDialog.getSaveFileName(
            self, "Exportar Backup Personal (.zip)", default_name, "Archivo Zip (*.zip)"
        )
        if not path:
            return
        try:
            exported = export_personal_backup_zip(path)
            self.show_snackbar(
                f"✅ Backup exportado ({len(exported)} archivos, sin POESESSID).",
                kind="success",
                duration_ms=4000,
            )
        except Exception as exc:
            QMessageBox.warning(self, "Error en Backup", f"No se pudo exportar:\n{exc}")

    def _import_personal_backup_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Restaurar Backup Personal (.zip)", "", "Archivo Zip (*.zip)"
        )
        if not path:
            return
        try:
            restored = import_personal_backup_zip(path)
            self.settings = load_settings()
            self.builds = load_builds()
            self.characters = load_characters()
            self.session_tracker = SessionTracker.from_dict(load_session_history())
            self._editing_build = None
            self._editor_loaded_build_id = None
            self._editing_stage = None
            if hasattr(self, "character_hub"):
                self.character_hub.session_tracker = self.session_tracker
                self.character_hub._active_filter_char = ""
            if hasattr(self, "log_tailer"):
                self.log_tailer.set_filepath(str(self.settings.get("client_txt_path") or ""))
            if hasattr(self, "txt_client_path"):
                self.txt_client_path.setText(str(self.settings.get("client_txt_path") or ""))
            if hasattr(self, "cmb_league"):
                lg_val = str(self.settings.get("selected_league") or "")
                idx_lg = self.cmb_league.findText(lg_val)
                if idx_lg >= 0:
                    self.cmb_league.blockSignals(True)
                    self.cmb_league.setCurrentIndex(idx_lg)
                    self.cmb_league.blockSignals(False)
            self._apply_saved_popup_positions()
            self._refresh_client_txt_size_label()
            self._refresh_all_views(force_all=True)
            self.show_snackbar(
                f"✅ Backup restaurado ({len(restored)} archivos).",
                kind="success",
                duration_ms=4000,
            )
        except Exception as exc:
            QMessageBox.warning(self, "Error restaurando Backup", f"No se pudo restaurar:\n{exc}")

    def _open_quick_setup_wizard(self) -> None:
        char = self._get_active_char()
        dlg = QuickSetupWizardDialog(
            client_txt_path=str(self.settings.get("client_txt_path") or ""),
            league=str(self.settings.get("selected_league") or "Conquerors of Wraeclast"),
            has_build=bool(self.builds),
            equipped_count=len(char.equipped_items or {}) if char else 0,
            on_detect_client=lambda: self._auto_detect_client_txt_for_wizard(),
            on_open_builds=lambda: self.tabs.setCurrentIndex(TAB_BUILDS),
            on_open_gear=lambda: (self.tabs.setCurrentIndex(TAB_CHARACTER), self.character_hub.open_sub_tab(0)),
            on_install_filter=lambda: self.character_hub._install_filter_one_click() if hasattr(self, "character_hub") else None,
            parent=self,
        )
        dlg.exec()
        self.settings["onboarding_completed"] = True
        save_settings(self.settings)
        self._refresh_all_views(force_all=False)

    def _auto_detect_client_txt_for_wizard(self) -> str:
        from .log_watcher import detect_default_client_txt

        found = detect_default_client_txt()
        if found:
            self.settings["client_txt_path"] = found
            save_settings(self.settings)
            if hasattr(self, "txt_client_path"):
                self.txt_client_path.setText(found)
            self._merge_client_txt_history()
            self.log_tailer.set_filepath(found)
        return found


    # --------------------------------------------------------------------------
    # CONTROLES DE ETAPA, PERSONAJE, BONOS Y CONFIGURACIÓN
    # --------------------------------------------------------------------------


    def _on_character_combo_changed(self, idx: int) -> None:
        if self._updating_ui_programmatically or idx < 0:
            return
        cname = self.cmb_character.itemData(idx)
        if cname and cname in self.characters:
            self.settings["active_character"] = cname
            self._maybe_auto_switch_build(self.characters[cname])
            # Seguridad: el inventario y escaneo de equipo son por personaje; no dejar activos al cambiar.
            if self._equip_scan_mode:
                self._equip_scan_mode = False
                self._equip_scan_session_slots.clear()
                if hasattr(self, "overlay"):
                    self.overlay.set_equip_scan_active(False)
            if self.settings.get("inventory_scan_mode"):
                self.settings["inventory_scan_mode"] = False
                if hasattr(self, "chk_inventory_scan_mode"):
                    self.chk_inventory_scan_mode.blockSignals(True)
                    self.chk_inventory_scan_mode.setChecked(False)
                    self.chk_inventory_scan_mode.blockSignals(False)
            save_settings(self.settings)
            self.tree_viewer.reset_initial_focus()
            self._rescore_equipped_for_active_build()
            self._refresh_all_views()

    def _on_manual_level_changed(self, val: int) -> None:
        if self._updating_ui_programmatically:
            return
        char = self._get_active_char()
        char.level = val
        self._schedule_save_characters()
        self._refresh_all_views()

    def _prompt_new_character(self) -> None:
        name, ok = QInputDialog.getText(self, "Nuevo Personaje", "Nombre exacto de tu personaje en PoE 2:")
        if not ok or not name.strip():
            return
        asc, _ = QInputDialog.getText(
            self, "Clase o Ascendencia", "Clase o Ascendencia (ej: Shaman, Assassin, Deadeye):"
        )
        cname = name.strip()
        ignored = [str(x) for x in (self.settings.get("ignored_characters") or [])]
        if any(x.strip().lower() == cname.lower() for x in ignored):
            self.settings["ignored_characters"] = [x for x in ignored if x.strip().lower() != cname.lower()]
        self.characters[cname] = CharacterState(
            name=cname, class_or_ascendancy=asc.strip(), level=1
        )
        self.settings["active_character"] = cname
        save_characters(self.characters)
        save_settings(self.settings)
        self._refresh_all_views()

    def _delete_active_character(self, skip_confirm: bool = False) -> bool:
        char = self._get_active_char()
        cname = char.name
        if not skip_confirm:
            ans = QMessageBox.question(
                self,
                "Eliminar personaje",
                f"¿Eliminar '{cname}' de la app?\n\n"
                "También se añadirá a la lista de ignorados para que Client.txt no vuelva a importarlo automáticamente.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return False
        self.characters.pop(cname, None)
        ignored = [str(x).strip().lower() for x in (self.settings.get("ignored_characters") or []) if str(x).strip()]
        if cname.lower() not in ignored:
            ignored.append(cname.lower())
        self.settings["ignored_characters"] = ignored
        if not self.characters:
            self.characters["Exiliado"] = CharacterState(
                name="Exiliado",
                class_or_ascendancy="",
                level=1,
                current_zone="Clearfell Encampment",
                current_act="Act 1",
            )
        # Elegir el personaje restante con más datos reales (equipo > pasivas > nivel)
        best = max(
            self.characters.values(),
            key=lambda c: (len(c.equipped_items or {}), len(c.allocated_passives or []), int(c.level or 1)),
        )
        self.settings["active_character"] = best.name
        if getattr(self, "_equip_scan_mode", False):
            self._equip_scan_mode = False
            if hasattr(self, "_equip_scan_session_slots"):
                self._equip_scan_session_slots.clear()
        if self.settings.get("inventory_scan_mode"):
            self.settings["inventory_scan_mode"] = False
        if hasattr(self, "_maybe_auto_switch_build"):
            self._maybe_auto_switch_build(best)
        save_characters(self.characters)
        save_settings(self.settings)
        if hasattr(self, "tree_viewer"):
            self.tree_viewer._did_initial_focus = False
        if hasattr(self, "_rescore_equipped_for_active_build"):
            self._rescore_equipped_for_active_build()
        if hasattr(self, "_refresh_all_views"):
            self._refresh_all_views()
        if hasattr(self, "statusBar"):
            self.statusBar().showMessage(
                f"🗑️ '{cname}' eliminado e ignorado del log. Activo ahora: {best.name}.", 7000
            )
        return True

    def _clear_ignored_characters(self) -> None:
        ign = list(self.settings.get("ignored_characters") or [])
        if not ign:
            self.statusBar().showMessage("No hay personajes ignorados que limpiar.", 4000)
            return
        self.settings["ignored_characters"] = []
        save_settings(self.settings)
        self.statusBar().showMessage(
            f"🧹 Limpiados {len(ign)} personaje(s) ignorados. Pulsa 'Re-escanear Personajes' si quieres volver a leer Client.txt.",
            7000,
        )

    def _on_active_build_combo_changed(self, idx: int) -> None:
        if self._updating_ui_programmatically or idx < 0:
            return
        bid = self.cmb_active_build.itemData(idx)
        if bid:
            self.settings["active_build_id"] = bid
            save_settings(self.settings)
            self._rescore_equipped_for_active_build()
            self._refresh_all_views()


    def _hide_mini_overlay_only(self) -> None:
        self.overlay.hide()
        self._f7_restore_main_window = False
        self.settings["overlay_visible"] = False
        save_settings(self.settings)
        self._sync_header_toggle_buttons()

    def _set_main_click_through(self, enabled: bool) -> None:
        self._main_click_through = bool(enabled)
        if sys.platform != "win32":
            return
        try:
            hwnd = int(self.winId())
            user32 = ctypes.windll.user32
            GWL_EXSTYLE = -20
            WS_EX_LAYERED = 0x00080000
            WS_EX_TRANSPARENT = 0x00000020
            ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            if self._main_click_through:
                ex_style |= WS_EX_LAYERED | WS_EX_TRANSPARENT
            else:
                ex_style &= ~WS_EX_TRANSPARENT
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex_style)
        except Exception:
            pass

    def _remember_current_view_state(self) -> None:
        """Guarda exactamente en qué pestaña principal y sub-pestaña estaba el usuario."""
        if not hasattr(self, "tabs"):
            return
        cur_tab = self.tabs.currentIndex()
        self._f7_last_tab_index = cur_tab
        self._f7_restore_main_window = True
        if not hasattr(self, "_f7_last_sub_tabs"):
            self._f7_last_sub_tabs = {}
        if hasattr(self, "guide_tabs"):
            self._f7_last_sub_tabs[TAB_GUIDE] = self.guide_tabs.currentIndex()
        if hasattr(self, "character_hub") and hasattr(self.character_hub, "sub_tabs"):
            self._f7_last_sub_tabs[TAB_CHARACTER] = self.character_hub.sub_tabs.currentIndex()

    def _restore_remembered_view_state(self) -> None:
        """Restaura exactamente la pestaña principal y sub-pestaña guardadas."""
        if not hasattr(self, "tabs"):
            return
        idx = getattr(self, "_f7_last_tab_index", -1)
        if 0 <= idx < self.tabs.count():
            self.tabs.setCurrentIndex(idx)
        subs = getattr(self, "_f7_last_sub_tabs", {})
        if TAB_GUIDE in subs and hasattr(self, "guide_tabs"):
            si = subs[TAB_GUIDE]
            if 0 <= si < self.guide_tabs.count():
                self.guide_tabs.setCurrentIndex(si)
        if TAB_CHARACTER in subs and hasattr(self, "character_hub") and hasattr(self.character_hub, "sub_tabs"):
            si = subs[TAB_CHARACTER]
            if 0 <= si < self.character_hub.sub_tabs.count():
                self.character_hub.sub_tabs.setCurrentIndex(si)

    def _hide_full_app_remembering_tab(self) -> None:
        """Oculta la App Completa SIN abrir el Mini-HUD pequeño, recordando pestaña y sub-pestaña."""
        if getattr(self, "_tree_trace_mode", False):
            self._on_tree_trace_mode_toggled(False)
        if getattr(self, "_main_click_through", False):
            MainWindow._set_main_click_through(self, False)
        MainWindow._remember_current_view_state(self)
        try:
            if getattr(self, "builds", None):
                self._flush_build_editor_to_memory()
        except Exception:
            pass
        self.hide()
        if hasattr(self, "overlay") and self.overlay is not None:
            self.overlay.hide()
        self._overlay_hidden_for_fullscreen = False
        if isinstance(getattr(self, "settings", None), dict):
            self.settings["overlay_visible"] = False
            save_settings(self.settings)
        if hasattr(self, "_sync_header_toggle_buttons"):
            self._sync_header_toggle_buttons()
        QTimer.singleShot(25, focus_poe2_window)

    def toggle_overlay_visibility(self) -> None:
        # Caso 1: App Completa visible (en Full, Ventana flotante o Ventana normal) -> ocultar todo y recordar pestaña.
        if self.isVisible() and not self.isMinimized():
            MainWindow._hide_full_app_remembering_tab(self)
            return

        # Caso 2: La App Completa se ocultó previamente con F7 / Esc / Alt+P / ✕ -> reabrirla exactamente igual.
        if self._f7_restore_main_window and not self.isVisible():
            self._f7_restore_main_window = False
            if hasattr(self, "overlay") and self.overlay is not None and self.overlay.isVisible():
                self.overlay.hide()
            MainWindow._restore_remembered_view_state(self)
            self._apply_app_overlay_presentation(show_now=True)
            return

        # Caso 3: Solo Mini-HUD (o modo ventana clásica).
        vis = not self.overlay.isVisible()
        self.overlay.setVisible(vis)
        self.settings["overlay_visible"] = vis
        save_settings(self.settings)
        self._sync_header_toggle_buttons()
        if not vis:
            QTimer.singleShot(25, focus_poe2_window)

    def toggle_overlay_click_through(self) -> None:
        # Si la App Completa está visible en modo overlay (ej. Modo Calco en Árbol), F8 actúa sobre ella sin abrir Mini-HUD.
        if self.isVisible() and not self.isMinimized():
            if not getattr(self, "_overlay_app_mode", False):
                if hasattr(self, "statusBar"):
                    self.statusBar().showMessage(
                        "👻 Click-Through (F8) requiere modo Overlay (📌) o Mini-HUD.", 5000
                    )
                return
            new_main = not getattr(self, "_main_click_through", False)
            MainWindow._set_main_click_through(self, new_main)
            if hasattr(self, "_sync_header_toggle_buttons"):
                self._sync_header_toggle_buttons()
            if hasattr(self, "statusBar"):
                self.statusBar().showMessage(
                    "👻 App Completa en Click-Through (los clics pasan a PoE 2). Pulsa F8 de nuevo para interactuar."
                    if new_main
                    else "🖱️ App Completa interactiva normal.",
                    6000,
                )
            return
        if not self.overlay.isVisible():
            self.overlay.show()
            self.settings["overlay_visible"] = True
        new_state = not self.overlay.is_click_through()
        self.overlay.set_click_through(new_state)
        self.settings["overlay_click_through"] = new_state
        save_settings(self.settings)
        self._sync_header_toggle_buttons()
        self.statusBar().showMessage(
            "👻 Overlay en Modo Click-Through (los clics pasan al juego)"
            if new_state
            else "🖱️ Overlay interactivo normal"
        )

    def _on_overlay_moved(self, x: int, y: int) -> None:
        self.settings["overlay_x"] = x
        self.settings["overlay_y"] = y
        save_settings(self.settings)

    def _on_overlay_opacity_float_changed(self, op: float) -> None:
        op_c = max(0.45, min(1.0, round(op, 2)))
        self.settings["overlay_opacity"] = op_c
        self._schedule_save_settings()
        pct = int(round(op_c * 100))
        if hasattr(self, "lbl_opacity_val"):
            self.lbl_opacity_val.setText(f"{pct}%")
        if hasattr(self, "sld_opacity"):
            self.sld_opacity.blockSignals(True)
            self.sld_opacity.setValue(max(self.sld_opacity.minimum(), min(self.sld_opacity.maximum(), pct)))
            self.sld_opacity.blockSignals(False)

    def _on_overlay_lock_changed(self, locked: bool) -> None:
        self.settings["overlay_locked"] = bool(locked)
        save_settings(self.settings)

    def _on_overlay_hover_fade_changed(self, enabled: bool) -> None:
        self.settings["overlay_hover_fade"] = bool(enabled)
        save_settings(self.settings)

    def _on_overlay_size_changed(self, w: int, h: int) -> None:
        if w >= 260 and h >= 120:
            self.settings["overlay_width"] = int(w)
            self.settings["overlay_height"] = int(h)
            self._schedule_save_settings()

    def _hit_test_resize_edge(self, pos: QPoint, margin: int = 7) -> str:
        if not (self._overlay_app_mode and self._app_display_mode == "floating"):
            return ""
        r = self.rect()
        dirs = ""
        if pos.y() <= margin:
            dirs += "t"
        elif pos.y() >= r.height() - margin:
            dirs += "b"
        if pos.x() <= margin:
            dirs += "l"
        elif pos.x() >= r.width() - margin:
            dirs += "r"
        return dirs

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            d = self._hit_test_resize_edge(event.position().toPoint())
            if d:
                self._edge_resize_dir = d
                self._resize_start_pos = event.globalPosition().toPoint()
                self._resize_start_geo = QRect(self.geometry())
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._edge_resize_dir and self._resize_start_pos and self._resize_start_geo and (event.buttons() & Qt.MouseButton.LeftButton):
            delta = event.globalPosition().toPoint() - self._resize_start_pos
            g = QRect(self._resize_start_geo)
            min_w, min_h = 900, 580
            if "l" in self._edge_resize_dir:
                new_left = min(g.right() - min_w, g.left() + delta.x())
                g.setLeft(new_left)
            if "r" in self._edge_resize_dir:
                g.setWidth(max(min_w, g.width() + delta.x()))
            if "t" in self._edge_resize_dir:
                new_top = min(g.bottom() - min_h, g.top() + delta.y())
                g.setTop(new_top)
            if "b" in self._edge_resize_dir:
                g.setHeight(max(min_h, g.height() + delta.y()))
            self.setGeometry(g)
            event.accept()
            return
        d = self._hit_test_resize_edge(event.position().toPoint())
        cmap = {
            "tl": Qt.CursorShape.SizeFDiagCursor, "br": Qt.CursorShape.SizeFDiagCursor,
            "tr": Qt.CursorShape.SizeBDiagCursor, "bl": Qt.CursorShape.SizeBDiagCursor,
            "l": Qt.CursorShape.SizeHorCursor, "r": Qt.CursorShape.SizeHorCursor,
            "t": Qt.CursorShape.SizeVerCursor, "b": Qt.CursorShape.SizeVerCursor,
        }
        if d in cmap:
            self.setCursor(cmap[d])
        else:
            self.unsetCursor()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._edge_resize_dir:
            self._edge_resize_dir = ""
            self._resize_start_pos = None
            self._resize_start_geo = None
            geo = QRect(self.geometry())
            self._floating_geometry = geo
            self.settings["app_floating_rect"] = [geo.x(), geo.y(), geo.width(), geo.height()]
            save_settings(self.settings)
            self.unsetCursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)


    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        sb_w = getattr(self, "snackbar", None)
        if sb_w is not None and sb_w.isVisible():
            sb_w.reposition()
        if hasattr(self, "settings") and not getattr(self, "_overlay_app_mode", True) and self.isVisible():
            self._save_current_mode_geometry()


    # --------------------------------------------------------------------------
    # BANDEJA DEL SISTEMA (SEGUNDO PLANO AL PULSAR LA CRUZ ✕) Y APAGADO TOTAL
    # --------------------------------------------------------------------------
    def _setup_system_tray(self) -> None:
        self.tray_icon: Optional[QSystemTrayIcon] = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        ico_path = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "app_icon.ico"
        if not ico_path.is_file():
            ico_path = Path(__file__).resolve().parent / "app_icon.ico"
        icon = (
            QIcon(str(ico_path))
            if ico_path.is_file()
            else self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
        )
        tray = QSystemTrayIcon(icon, self)
        tray.setToolTip("PoE 2 Companion — Clic para abrir | Clic derecho para opciones o apagar")

        menu = QMenu()
        act_full = QAction("⛶ Abrir App Completa Superpuesta (Alt+P)", self)
        act_full.triggered.connect(lambda: self._open_full_app_from_overlay(True))
        menu.addAction(act_full)

        act_back = QAction("🎮 Volver al Juego (Solo Mini-HUD)", self)
        act_back.triggered.connect(self.return_to_game_overlay)
        menu.addAction(act_back)

        menu.addSeparator()
        act_show = QAction("🪟 Abrir Guía Principal", self)
        act_show.triggered.connect(lambda: self._open_main_at_tab(TAB_GUIDE))
        menu.addAction(act_show)

        act_tree = QAction("🌳 Abrir Árbol Pasivo 1:1", self)
        act_tree.triggered.connect(lambda: self._open_main_at_tab(TAB_TREE))
        menu.addAction(act_tree)

        act_mkt = QAction("💰 Abrir Tasador & Mercado (F9)", self)
        act_mkt.triggered.connect(lambda: self._open_main_at_tab(TAB_MARKET))
        menu.addAction(act_mkt)

        act_craft = QAction("⚒️ Abrir Crafteo y Reforjas", self)
        act_craft.triggered.connect(lambda: self._open_main_at_tab(TAB_CRAFTING))
        menu.addAction(act_craft)

        act_char = QAction("👤 Abrir Personaje y Sesión", self)
        act_char.triggered.connect(lambda: self._open_main_at_tab(TAB_CHARACTER))
        menu.addAction(act_char)

        menu.addSeparator()
        act_ov = QAction("👁️ Mostrar / Ocultar Overlay (F7)", self)
        act_ov.triggered.connect(self.toggle_overlay_visibility)
        menu.addAction(act_ov)

        act_gh = QAction("👻 Modo Fantasma Click-Through (F8)", self)
        act_gh.triggered.connect(self.toggle_overlay_click_through)
        menu.addAction(act_gh)

        menu.addSeparator()
        act_quit = QAction("⏻ Apagar App por completo", self)
        act_quit.triggered.connect(self.shutdown_application)
        menu.addAction(act_quit)

        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        tray.show()
        self.tray_icon = tray

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._restore_main_window()

    def _get_target_overlay_screen(self):
        return (
            QGuiApplication.screenAt(QCursor.pos())
            or self.screen()
            or QGuiApplication.primaryScreen()
        )

    def _apply_app_overlay_presentation(self, show_now: bool = False) -> None:
        use_overlay_flags = bool(self._overlay_app_mode and not self._temp_topmost_suspended)
        target_flags = (
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            if use_overlay_flags
            else Qt.WindowType.Window
        )
        was_visible = self.isVisible()
        if self.windowFlags() != target_flags:
            self._main_click_through = False
            self.setWindowFlags(target_flags)

        cw = self.centralWidget()
        if cw is not None:
            if self._overlay_app_mode and self._app_display_mode == "floating":
                cw.setStyleSheet(
                    "QWidget#MainRoot { background-color: #0a0a0f; border: 1.5px solid #a87d34; border-radius: 10px; }"
                )
            elif self._overlay_app_mode and self._app_display_mode == "fullscreen":
                cw.setStyleSheet(
                    "QWidget#MainRoot { background-color: #0a0a0f; border: 1px solid #6b5225; }"
                )
            else:
                cw.setStyleSheet("")

        screen = self._get_target_overlay_screen()
        if self._overlay_app_mode:
            base_op = 1.0 if self._app_overlay_opacity >= 0.995 else self._app_overlay_opacity
            self.setWindowOpacity(0.48 if getattr(self, "_tree_trace_mode", False) else base_op)
            if self._app_display_mode == "fullscreen" and screen is not None:
                if (
                    self._floating_geometry is None
                    or (self.width() < screen.geometry().width() - 40 and self.height() < screen.geometry().height() - 40)
                ):
                    if self.width() >= 900 and self.height() >= 600:
                        self._floating_geometry = QRect(self.geometry())
                self.setGeometry(screen.geometry())
            elif screen is not None:
                avail = screen.availableGeometry()
                if (
                    self._floating_geometry is not None
                    and self._floating_geometry.isValid()
                    and self._floating_geometry.width() >= 900
                    and self._floating_geometry.height() >= 600
                    and avail.intersects(self._floating_geometry)
                ):
                    self.setGeometry(self._floating_geometry)
                else:
                    w = min(max(1180, int(avail.width() * 0.86)), max(960, avail.width() - 32))
                    h = min(max(740, int(avail.height() * 0.86)), max(640, avail.height() - 32))
                    x = avail.x() + max(0, (avail.width() - w) // 2)
                    y = avail.y() + max(0, (avail.height() - h) // 2)
                    self.setGeometry(x, y, w, h)
        else:
            self.setWindowOpacity(0.48 if getattr(self, "_tree_trace_mode", False) else 1.0)
            if self._normal_geometry is not None and self._normal_geometry.isValid():
                if any(s.availableGeometry().intersects(self._normal_geometry) for s in QGuiApplication.screens()):
                    self.setGeometry(self._normal_geometry)

        if show_now or was_visible:
            if hasattr(self, "overlay") and self.overlay is not None and self.overlay.isVisible():
                self.overlay.hide()
                self._overlay_hidden_for_fullscreen = True
            if self.isMinimized():
                self.showNormal()
            else:
                self.show()
            self.raise_()
            self.activateWindow()
            if use_overlay_flags:
                try:
                    force_window_topmost(int(self.winId()), True)
                except Exception:
                    pass
            if hasattr(self, "tabs"):
                self._flush_dirty_tab(self.tabs.currentIndex())
        self._sync_header_toggle_buttons()

    def _run_background_log_maintenance(self) -> None:
        if self._shutting_down:
            return
        threading.Thread(
            target=lambda: rotate_and_prune_logs(DATA_DIR),
            daemon=True,
            name="poe2_log_rotate",
        ).start()

    def bring_to_front_from_second_instance(self) -> None:
        """Restaura y enfoca la ventana existente cuando se intenta abrir una segunda copia."""
        if self._shutting_down:
            return
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self._apply_app_overlay_presentation(show_now=True)
        self.raise_()
        self.activateWindow()
        self.statusBar().showMessage("PoE 2 Companion ya estaba abierto — ventana restaurada.", 4000)

    def show_initial_window(self) -> None:
        if self.settings.get("start_minimized_to_overlay", False):
            self.hide()
            if not self.overlay.isVisible():
                self.overlay.show()
            self._sync_header_toggle_buttons()
            return
        self._apply_app_overlay_presentation(show_now=True)

    def return_to_game_overlay(self) -> None:
        """Oculta la app completa, mantiene el Mini-HUD activo y devuelve el foco a PoE 2 sin Alt-Tab."""
        if getattr(self, "_tree_trace_mode", False):
            self._on_tree_trace_mode_toggled(False)
        if getattr(self, "_main_click_through", False):
            MainWindow._set_main_click_through(self, False)
        self._f7_restore_main_window = False
        try:
            if hasattr(self, "builds") and self.builds:
                self._flush_build_editor_to_memory()
        except Exception:
            pass
        self.hide()
        if self._overlay_hidden_for_fullscreen or self.settings.get("overlay_visible", True) or not self.overlay.isVisible():
            self.settings["overlay_visible"] = True
            save_settings(self.settings)
            self.overlay.show()
            self.overlay.raise_()
        self._overlay_hidden_for_fullscreen = False
        self._sync_header_toggle_buttons()
        QTimer.singleShot(25, focus_poe2_window)

    def set_app_display_mode(self, mode: str, show_now: bool = True) -> None:
        m = (mode or "floating").strip().lower()
        if m == "minimized":
            self.return_to_game_overlay()
            return
        if m not in ("floating", "fullscreen"):
            m = "floating"
        self._f7_restore_main_window = False
        if m == "fullscreen" and not self._overlay_app_mode:
            self._overlay_app_mode = True
            self.settings["app_overlay_always_on_top"] = True
        self._app_display_mode = m
        self.settings["app_overlay_mode"] = m
        save_settings(self.settings)
        if hasattr(self, "cmb_app_overlay_mode"):
            self.cmb_app_overlay_mode.blockSignals(True)
            idx_m = self.cmb_app_overlay_mode.findData(m)
            if idx_m >= 0:
                self.cmb_app_overlay_mode.setCurrentIndex(idx_m)
            self.cmb_app_overlay_mode.blockSignals(False)
        self._apply_app_overlay_presentation(show_now=show_now)

    def toggle_full_app_overlay(self) -> None:
        if self.isVisible() and not self.isMinimized():
            MainWindow._hide_full_app_remembering_tab(self)
        else:
            if getattr(self, "_f7_restore_main_window", False):
                MainWindow._restore_remembered_view_state(self)
            self._f7_restore_main_window = False
            self._apply_app_overlay_presentation(show_now=True)

    def _open_full_app_from_overlay(self, fullscreen: bool = True) -> None:
        if getattr(self, "_f7_restore_main_window", False):
            MainWindow._restore_remembered_view_state(self)
        self._f7_restore_main_window = False
        self.set_app_display_mode("fullscreen" if fullscreen else "floating", show_now=True)


    def _refresh_farming_strip(self) -> None:
        if not hasattr(self.overlay, "update_farming_strip"):
            return
        char = self._get_active_char()
        s = self.session_tracker.get_summary()
        elapsed = int(s.get("elapsed_sec", 0))
        mins, secs = divmod(elapsed, 60)
        hrs, mins = divmod(mins, 60)
        el_str = f"{hrs:d}:{mins:02d}:{secs:02d}" if hrs else f"{mins:02d}:{secs:02d}"
        tip = get_zone_tip(char.current_zone)
        done_low = {x.lower() for x in (char.completed_bonuses or [])}
        bonus_txt = tip.reward_summary if (tip and tip.zone_name.lower() not in done_low) else ""
        pending = self.character_hub.pending_trades_count() if hasattr(self, "character_hub") else 0
        ex_hr = float(s.get("exalted_per_hour", 0.0))
        sig = (char.name, char.level, el_str, round(float(s.get("maps_per_hour", 0.0)), 1), int(s.get("deaths", 0)), bonus_txt, pending, round(ex_hr, 1))
        if sig == getattr(self, "_last_strip_sig", ()):
            return
        self._last_strip_sig = sig
        lbl_char = f"{char.name} Nv.{char.level}" + (f" · {ex_hr:.0f} Ex/h" if ex_hr >= 1.0 else "")
        self.overlay.update_farming_strip(
            char_label=lbl_char,
            elapsed_str=el_str,
            maps_per_hour=float(s.get("maps_per_hour", 0.0)),
            deaths=int(s.get("deaths", 0)),
            bonus_text=bonus_txt,
            pending_trades=pending,
        )

    def _open_trade_queue_in_app(self) -> None:
        self._open_main_at_tab(TAB_CHARACTER)
        if hasattr(self, "character_hub"):
            self.character_hub.open_sub_tab(3)

    def _on_tree_trace_mode_toggled(self, active: bool) -> None:
        self._tree_trace_mode = bool(active)
        if not self._tree_trace_mode and getattr(self, "_main_click_through", False):
            MainWindow._set_main_click_through(self, False)
        if hasattr(self, "tree_viewer"):
            self.tree_viewer.set_trace_mode_active(self._tree_trace_mode)
        base_op = 1.0 if (not self._overlay_app_mode or self._app_overlay_opacity >= 0.995) else self._app_overlay_opacity
        self.setWindowOpacity(0.48 if self._tree_trace_mode else base_op)
        self.statusBar().showMessage(
            "👁️ Modo Calco activo (48% opacidad). Pulsa F8 para Click-Through sobre tu árbol real de PoE 2."
            if self._tree_trace_mode
            else "Modo Calco desactivado (opacidad restaurada).",
            5000,
        )

    def open_command_palette(self) -> None:
        dlg = CommandPaletteDialog(
            self,
            build=self._get_active_build(),
            tree_graph=self.tree_graph,
            on_execute=self._execute_palette_entry,
        )
        geo = self.geometry()
        dlg.move(
            geo.x() + max(0, (geo.width() - dlg.width()) // 2),
            geo.y() + max(60, int(geo.height() * 0.16)),
        )
        dlg.exec()

    def _execute_palette_entry(self, entry: PaletteEntry) -> None:
        if entry.kind == "tab":
            if entry.payload.startswith("sub:"):
                sub_idx = int(entry.payload.split(":", 1)[1])
                self._open_main_at_tab(TAB_CHARACTER)
                if hasattr(self, "character_hub"):
                    self.character_hub.open_sub_tab(sub_idx)
            else:
                self._open_main_at_tab(int(entry.payload))
        elif entry.kind == "node":
            self._open_main_at_tab(TAB_TREE)
            try:
                self.tree_viewer.center_on_node(int(entry.payload))
            except Exception:
                pass
        elif entry.kind == "unique":
            self._search_market_from_overlay("unique", entry.payload, open_tab=True)
        elif entry.kind == "gem":
            self._open_main_at_tab(TAB_GUIDE)
            if hasattr(self, "guide_tabs"):
                self.guide_tabs.setCurrentIndex(1)
        elif entry.kind == "zone":
            tip = get_zone_tip(entry.payload)
            if tip:
                self.phase_toast.show_toast(
                    f"🌟 {tip.zone_name} ({tip.act})",
                    f"{tip.reward_summary} — {tip.how_to_get}",
                    accent="#86efac",
                    duration_ms=9000,
                )
        elif entry.kind == "command":
            if QApplication.instance():
                QApplication.clipboard().setText(entry.payload)
            self.statusBar().showMessage(
                f"📋 Comando copiado: {entry.payload} (Enter → Ctrl+V → Enter en PoE 2)", 6000
            )


    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            if (
                hasattr(self, "tabs")
                and self.tabs.currentIndex() == TAB_CRAFTING
                and hasattr(self, "crafting_tab")
                and self.crafting_tab.release_cursor_material_if_held()
            ):
                event.accept()
                return
            fw = self.focusWidget()
            if isinstance(fw, (QLineEdit, QPlainTextEdit)):
                fw.clearFocus()
                event.accept()
                return
            if self._overlay_app_mode:
                MainWindow._hide_full_app_remembering_tab(self)
                event.accept()
                return
        # Atajos rápidos 1-7 para cambiar de pestaña sin ratón (si no estás escribiendo).
        if event.modifiers() == Qt.KeyboardModifier.NoModifier:
            fw = self.focusWidget()
            if not isinstance(fw, (QLineEdit, QPlainTextEdit, QSpinBox, QComboBox)):
                idx = event.key() - Qt.Key.Key_1
                if 0 <= idx < self.tabs.count() and event.key() <= Qt.Key.Key_7:
                    self.tabs.setCurrentIndex(idx)
                    event.accept()
                    return
        super().keyPressEvent(event)

    def _open_main_at_tab(self, tab_idx: int) -> None:
        self._f7_restore_main_window = False
        self._restore_main_window()
        if 0 <= tab_idx < self.tabs.count():
            self.tabs.setCurrentIndex(tab_idx)

    def _restore_main_window(self) -> None:
        if getattr(self, "_f7_restore_main_window", False):
            MainWindow._restore_remembered_view_state(self)
        self._f7_restore_main_window = False
        self._apply_app_overlay_presentation(show_now=True)

    def shutdown_application(self) -> None:
        """Apaga el 100% de la aplicación (Overlay, bandeja, timers, atajos, subprocesos e hilos)."""
        if self._shutting_down:
            return
        self._shutting_down = True
        # Guardado de seguridad (evita perder cambios si el usuario olvidó Guardar).
        try:
            if hasattr(self, "builds") and self.builds:
                self._flush_build_editor_to_memory()
                save_builds(self.builds)
            if hasattr(self, "settings") and isinstance(self.settings, dict):
                self._save_current_mode_geometry()
                save_settings(self.settings)
            if hasattr(self, "session_tracker"):
                save_session_history(self.session_tracker.to_dict())
        except Exception:
            pass

        try:
            self.log_timer.stop()
            self._icon_refresh_timer.stop()
            self._editor_autosave_timer.stop()
            if hasattr(self, "_save_settings_timer"):
                self._save_settings_timer.stop()
            if hasattr(self, "_save_chars_timer"):
                self._save_chars_timer.stop()
            if hasattr(self, "character_hub"):
                self.character_hub.flush_pending_filter_save()
            if hasattr(self, "characters"):
                save_characters(self.characters)
        except Exception:
            pass

        try:
            self.icon_mgr.assets_updated.disconnect(self._schedule_icon_refresh)
        except Exception:
            pass
        try:
            if hasattr(self, "tree_viewer"):
                self.tree_viewer.disconnect_signals()
            if hasattr(self, "crafting_tab"):
                self.crafting_tab.disconnect_signals()
        except Exception:
            pass

        try:
            self.icon_mgr.shutdown()
        except Exception:
            pass

        try:
            app = QApplication.instance()
            if app is not None:
                app.removeNativeEventFilter(self.hotkey_filter)
            self.hotkey_filter.unregister_all()
        except Exception:
            pass

        try:
            if self._capture_proc is not None and self._capture_proc.state() != QProcess.ProcessState.NotRunning:
                self._capture_proc.terminate()
                self._capture_proc.waitForFinished(800)
        except Exception:
            pass

        self._active_bridges.clear()

        try:
            if getattr(self, "tray_icon", None) is not None:
                self.tray_icon.hide()
                self.tray_icon.deleteLater()
        except Exception:
            pass

        try:
            self.ocr_watcher.shutdown()
        except Exception:
            pass

        try:
            self.upgrade_popup.hide()
            self.upgrade_popup.close()
        except Exception:
            pass

        for w_pop in (
            getattr(self, "waystone_popup", None),
            getattr(self, "price_toast_popup", None),
            getattr(self, "trade_whisper_popup", None),
            getattr(self, "phase_toast", None),
        ):
            if w_pop is not None:
                try:
                    w_pop.hide()
                    w_pop.close()
                except Exception:
                    pass

        try:
            self.overlay.hide()
            self.overlay.close()
        except Exception:
            pass

        self.close()
        app = QApplication.instance()
        if app is not None:
            app.quit()


    def closeEvent(self, event) -> None:
        """
        Al darle a la cruz (✕) de la ventana principal, pasa suavemente a 2do plano en la bandeja
        del sistema manteniendo vivos el Overlay y los atajos F7/F8/F9.
        Solo cierra por completo cuando se usa '⏻ Apagar App' (self._shutting_down == True).
        """
        if self._shutting_down:
            event.accept()
            return

        if (
            self.settings.get("minimize_to_tray_on_close", True)
            and getattr(self, "tray_icon", None) is not None
            and self.tray_icon.isVisible()
        ):
            # Guardado de seguridad y memoria exacta de pestaña/sub-pestaña antes de ir a bandeja.
            MainWindow._remember_current_view_state(self)
            try:
                if hasattr(self, "builds") and self.builds:
                    self._flush_build_editor_to_memory()
                    save_builds(self.builds)
                if hasattr(self, "settings") and isinstance(self.settings, dict):
                    self._save_current_mode_geometry()
                    save_settings(self.settings)
            except Exception:
                pass
            event.ignore()
            self.hide()
            if not self._shown_tray_hint:
                self._shown_tray_hint = True
                try:
                    self.tray_icon.showMessage(
                        "PoE 2 Companion sigue en 2do plano",
                        "Overlay y atajos (F7 / F8 / F9) activos. Clic en el icono para abrir o usa '⏻ Apagar App' para salir.",
                        QSystemTrayIcon.MessageIcon.Information,
                        3200,
                    )
                except Exception:
                    pass
            return

        self.shutdown_application()
        event.accept()

