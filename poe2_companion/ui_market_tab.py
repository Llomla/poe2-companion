"""Pestaña Tasador, Mercado, Watchlist e Inventario escaneado."""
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
import unicodedata
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Any, Optional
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
    format_affix_summary_badge,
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
from .app_security import open_safe_url
from .trade_api import (
    DEFAULT_EXALTED_RATES,
    DEFAULT_TRADE_STATUS_OPTION,
    TRADE_STATUS_OPTIONS,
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


def _norm_item_lookup_key(text: str) -> str:
    """Normaliza un nombre de ítem (sin acentos, apóstrofes ni dobles espacios) para matching tolerante."""
    raw = str(text or "").strip()
    if not raw:
        return ""
    raw = unicodedata.normalize("NFKD", raw)
    raw = "".join(ch for ch in raw if not unicodedata.combining(ch))
    raw = raw.lower().replace("’", "'").replace("'", "").replace("—", " ").replace("–", " ")
    raw = re.sub(r"[^a-z0-9\s]", " ", raw)
    return re.sub(r"\s+", " ", raw).strip()


def _normalize_wl_currency(currency: str) -> str:
    cur = str(currency or "").strip().lower()
    if cur.startswith("div"):
        return "divine"
    if cur.startswith("ch"):
        return "chaos"
    return "exalted"


def parse_watchlist_budget(raw: Any) -> tuple[float, str]:
    """Lee un tope de Watchlist retrocompatible (int legacy = Exalted o dict {amount, currency})."""
    if isinstance(raw, dict):
        try:
            amt = float(raw.get("amount", 0) or 0)
        except (TypeError, ValueError):
            amt = 0.0
        if amt <= 0:
            return (0.0, "exalted")
        return (amt, _normalize_wl_currency(str(raw.get("currency") or "exalted")))
    try:
        amt = float(raw or 0)
    except (TypeError, ValueError):
        return (0.0, "exalted")
    if amt <= 0:
        return (0.0, "exalted")
    return (amt, "exalted")


def format_watchlist_budget_short(amount: float, currency: str) -> str:
    """Formatea un tope corto para píldoras (ej. '20Ch', '50Ex', '2Div')."""
    if amount <= 0:
        return ""
    val_txt = str(int(amount)) if float(amount).is_integer() else f"{amount:.1f}"
    cur = _normalize_wl_currency(currency)
    suffix = "Div" if cur == "divine" else ("Ch" if cur == "chaos" else "Ex")
    return f"{val_txt}{suffix}"


def _format_wl_currency_label(currency: str) -> str:
    cur = _normalize_wl_currency(currency)
    if cur == "divine":
        return "Divine"
    if cur == "chaos":
        return "Chaos"
    return "Exalted"


def evaluate_watchlist_budget_hit(
    price_label: str,
    budget_amount: float,
    budget_currency: str,
    rates: Optional[dict[str, float]] = None,
) -> bool:
    """Devuelve True si el precio listado es <= al tope configurado (exacto en misma moneda o vía tasas)."""
    if budget_amount <= 0:
        return False
    s = str(price_label or "").strip().lower()
    if not s or s in ("0 ofertas", "429", "error"):
        return False
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*([a-z]+)", s)
    if not m:
        return False
    try:
        listing_val = float(m.group(1).replace(",", "."))
    except ValueError:
        return False
    if listing_val <= 0:
        return False
    listing_cur_raw = m.group(2)
    if listing_cur_raw.startswith("div"):
        listing_cur = "divine"
    elif listing_cur_raw.startswith("ch"):
        listing_cur = "chaos"
    elif listing_cur_raw.startswith("ex"):
        listing_cur = "exalted"
    else:
        return False
    target_cur = _normalize_wl_currency(budget_currency)
    if listing_cur == target_cur:
        return listing_val <= float(budget_amount)
    eff_rates: dict[str, float] = dict(DEFAULT_EXALTED_RATES)
    if isinstance(rates, dict):
        for rk, rv in rates.items():
            try:
                fval = float(rv)
                if fval > 0:
                    eff_rates[str(rk).lower()] = fval
            except (TypeError, ValueError):
                continue
    listing_ex = listing_val * max(0.01, float(eff_rates.get(listing_cur, 1.0) or 1.0))
    budget_ex = float(budget_amount) * max(0.01, float(eff_rates.get(target_cur, 1.0) or 1.0))
    return listing_ex <= budget_ex


class MarketTabMixin:
    """Pestaña Tasador, Mercado, Watchlist e Inventario escaneado."""

    def _append_market_attr_chip(self, token: str) -> None:
        if not token:
            self.txt_market_search.clear()
            return
        cur = (self.txt_market_search.text() or "").strip()
        key = token.split(">=")[0].strip().lower()
        parts = [p for p in cur.split() if p.strip()]
        if any(p.lower().startswith(key + ">=") for p in parts):
            return
        parts.append(token)
        self.txt_market_search.setText(" ".join(parts))
        self.txt_market_search.setFocus()


    def _create_market_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(9)

        # 1. Cabecera Hero de Búsqueda por Atributos + Chips rápidos
        search_card = QFrame()
        search_card.setObjectName("MarketHeroCard")
        s_lay = QVBoxLayout(search_card)
        s_lay.setContentsMargins(14, 10, 14, 10)
        s_lay.setSpacing(7)

        # Fila 0: Buscador directo por Nombre / Único con autocompletado instantáneo
        row0 = QHBoxLayout()
        row0.setSpacing(8)
        row0.addWidget(QLabel("<b style='color:#ff9b4e;font-size:13px;'>🟠 Objeto / Único:</b>"))

        self.txt_item_name_search = QLineEdit()
        self.txt_item_name_search.setMinimumHeight(34)
        self.txt_item_name_search.setPlaceholderText(
            "Empieza a escribir el nombre (ej. Belmund's Bane, Lavianga's Spirits, Mageblood)..."
        )
        self.txt_item_name_search.setToolTip(
            "Busca un objeto único por su nombre con sugerencias automáticas (catálogo oficial + base local).\n"
            "Elige una sugerencia o pulsa Enter; luego puedes pulsar '⭐ Guardar en Watchlist' para vigilar su precio."
        )
        self.txt_item_name_search.returnPressed.connect(self._run_item_name_market_search)
        row0.addWidget(self.txt_item_name_search, 1)

        self._unique_display_to_name: dict[str, str] = {}
        self._unique_norm_to_name: dict[str, str] = {}
        self.item_name_completer_model = QStringListModel([])
        self.item_name_completer = QCompleter(self.item_name_completer_model, self)
        self.item_name_completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.item_name_completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.item_name_completer.setMaxVisibleItems(16)
        try:
            popup = self.item_name_completer.popup()
            if popup is not None:
                popup.setStyleSheet(
                    "QListView { background-color: #1b1713; color: #f5efe4; border: 1px solid #8a6a3e; "
                    "font-size: 12px; padding: 2px; }"
                    "QListView::item { padding: 4px 8px; }"
                    "QListView::item:selected { background-color: #4a3520; color: #fde68a; }"
                )
        except Exception:
            pass
        self.item_name_completer.activated.connect(self._on_item_name_suggestion_picked)
        self.txt_item_name_search.setCompleter(self.item_name_completer)

        self.btn_item_name_search = QPushButton("🔎 Buscar Objeto")
        self.btn_item_name_search.setObjectName("PrimaryBtn")
        self.btn_item_name_search.setMinimumHeight(34)
        self.btn_item_name_search.setToolTip("Consulta el precio actual en Trade2 para el objeto elegido.")
        self.btn_item_name_search.clicked.connect(self._run_item_name_market_search)
        row0.addWidget(self.btn_item_name_search)

        self.btn_wl_from_build = QPushButton("📌 De mi Build")
        self.btn_wl_from_build.setObjectName("AttrChipBtn")
        self.btn_wl_from_build.setMinimumHeight(34)
        self.btn_wl_from_build.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_wl_from_build.setToolTip(
            "Elige rápidamente un Único de tu build activa para buscarlo o agregar todos los faltantes a la Watchlist."
        )
        self.btn_wl_from_build.clicked.connect(self._show_build_uniques_menu)
        row0.addWidget(self.btn_wl_from_build)
        s_lay.addLayout(row0)
        self._refresh_item_name_completer([])

        row1 = QHBoxLayout()
        row1.setSpacing(8)
        row1.addWidget(QLabel("<b style='color:#ffbe6b;font-size:13px;'>🧬 Atributos:</b>"))

        self.txt_market_search = QLineEdit()
        self.txt_market_search.setMinimumHeight(34)
        self.txt_market_search.setPlaceholderText(
            "Ej.: spirit>=20 spell_gems>=2 all_attr>=10  (sin nombre/base: busca como el mercado de PoE)"
        )
        self.txt_market_search.setToolTip(
            "Busca por ATRIBUTOS, no por nombre del objeto. Un mismo atributo puede aparecer en varias clases.\n"
            "Atajos: spell/spell_gems, spirit/espíritu, all_attr/atributos, int/fuerza/destreza, life/vida, mana, cast, crit, res."
        )
        self.txt_market_search.returnPressed.connect(self._run_manual_market_search)
        row1.addWidget(self.txt_market_search, 1)

        self.completer_model = QStringListModel([])
        self.unique_completer = QCompleter(self.completer_model, self)
        self.unique_completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.unique_completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.unique_completer.setMaxVisibleItems(16)
        self.txt_market_search.setCompleter(self.unique_completer)

        self.btn_market_search = QPushButton("🔍 Buscar por Atributos")
        self.btn_market_search.setObjectName("PrimaryBtn")
        self.btn_market_search.setMinimumHeight(34)
        self.btn_market_search.clicked.connect(self._run_manual_market_search)
        row1.addWidget(self.btn_market_search)

        self.btn_clipboard_check = QPushButton("🧪 Evaluar Portapapeles (o pulsa F9 en PoE 2)")
        self.btn_clipboard_check.setObjectName("SuccessBtn")
        self.btn_clipboard_check.setMinimumHeight(34)
        self.btn_clipboard_check.setToolTip(
            "Dentro de PoE 2 solo pon el ratón encima del objeto y pulsa F9 (sin Ctrl+C manual)."
        )
        self.btn_clipboard_check.clicked.connect(lambda: self.evaluate_and_price_clipboard(from_hotkey=False))
        row1.addWidget(self.btn_clipboard_check)
        s_lay.addLayout(row1)

        # Fila de chips rápidos de atributos (1 clic para añadir filtros comunes)
        chip_row = QHBoxLayout()
        chip_row.setSpacing(5)
        lbl_quick = QLabel("<span style='color:#9c9488;font-size:11px;font-weight:700;'>Rápidos:</span>")
        chip_row.addWidget(lbl_quick)
        for chip_label, chip_token in (
            ("+Spirit", "spirit>=20"),
            ("+Spell Gems", "spell_gems>=2"),
            ("+Melee Gems", "melee_gems>=2"),
            ("+Vida", "life>=60"),
            ("+All Attr", "all_attr>=10"),
            ("+Vel. Mov.", "move_speed>=20"),
            ("+Crítico", "crit>=15"),
            ("+Res. Ele.", "res>=30"),
        ):
            cb = QPushButton(chip_label)
            cb.setObjectName("AttrChipBtn")
            cb.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            cb.setToolTip(f"Añadir filtro '{chip_token}'")
            cb.clicked.connect(lambda _=False, tok=chip_token: self._append_market_attr_chip(tok))
            chip_row.addWidget(cb)
        btn_clr_chips = QPushButton("✕ Limpiar")
        btn_clr_chips.setObjectName("AttrChipBtn")
        btn_clr_chips.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_clr_chips.clicked.connect(lambda: self._append_market_attr_chip(""))
        chip_row.addWidget(btn_clr_chips)
        chip_row.addStretch(1)
        s_lay.addLayout(chip_row)

        row2 = QHBoxLayout()
        row2.setSpacing(8)
        row2.addWidget(QLabel("<span style='color:#bfb5a4;font-size:12px;'>Liga:</span>"))
        self.cmb_league = QComboBox()
        self.cmb_league.addItems(self.trade_client.leagues)
        idx_lg = self.cmb_league.findText(self.settings.get("selected_league", "Conquerors of Wraeclast"))
        if idx_lg >= 0:
            self.cmb_league.setCurrentIndex(idx_lg)
        self.cmb_league.currentTextChanged.connect(self._on_league_changed)
        row2.addWidget(self.cmb_league)

        row2.addWidget(QLabel("<span style='color:#bfb5a4;font-size:12px;'>Vendedor:</span>"))
        self.cmb_online = QComboBox()
        for _lbl, _val in TRADE_STATUS_OPTIONS:
            self.cmb_online.addItem(_lbl, _val)
        _saved_online = str(self.settings.get("trade_online_option", DEFAULT_TRADE_STATUS_OPTION) or DEFAULT_TRADE_STATUS_OPTION)
        _idx_on = self.cmb_online.findData(_saved_online)
        self.cmb_online.setCurrentIndex(_idx_on if _idx_on >= 0 else 0)
        self.cmb_online.currentIndexChanged.connect(self._on_online_option_changed)
        row2.addWidget(self.cmb_online)

        row2.addWidget(QLabel("<span style='color:#bfb5a4;font-size:12px;'>Corrupción:</span>"))
        self.cmb_corrupted = QComboBox()
        self.cmb_corrupted.addItem("Todos", "any")
        self.cmb_corrupted.addItem("Solo Limpios", "false")
        self.cmb_corrupted.addItem("Solo Corruptos", "true")
        row2.addWidget(self.cmb_corrupted)

        self.lbl_catalog_status = QLabel("Cargando catálogo...")
        self.lbl_catalog_status.setStyleSheet("color: #9e9688; font-size: 11px;")
        row2.addWidget(self.lbl_catalog_status, 1)

        self.btn_copy_market_query = QPushButton("📋 Copiar búsqueda")
        self.btn_copy_market_query.setEnabled(False)
        self.btn_copy_market_query.setToolTip("Copia la query de atributos usada en la última búsqueda")
        self.btn_copy_market_query.clicked.connect(self._copy_last_market_query)
        row2.addWidget(self.btn_copy_market_query)

        self.btn_open_trade_web = QPushButton("🌐 Ver en Web Oficial")
        self.btn_open_trade_web.setEnabled(False)
        self.btn_open_trade_web.clicked.connect(self._open_last_trade_url)
        row2.addWidget(self.btn_open_trade_web)
        s_lay.addLayout(row2)

        # Fila 3: Watchlist de mejoras guardadas + Mini-conversor de divisas en vivo
        row3 = QHBoxLayout()
        row3.setSpacing(6)
        btn_save_wl = QPushButton("⭐ Guardar en Watchlist")
        btn_save_wl.setObjectName("AttrChipBtn")
        btn_save_wl.setToolTip("Guarda la búsqueda actual para revisarla rápido en 1 clic.")
        btn_save_wl.clicked.connect(self._add_current_market_to_watchlist)
        row3.addWidget(btn_save_wl)

        self.btn_check_wl = QPushButton("🔄 Revisar")
        self.btn_check_wl.setObjectName("AttrChipBtn")
        self.btn_check_wl.setToolTip("Revisa en segundo plano el precio mínimo de todas tus búsquedas guardadas.")
        self.btn_check_wl.clicked.connect(self._check_all_watchlist_queries)
        row3.addWidget(self.btn_check_wl)

        row3.addWidget(QLabel("<span style='color:#9c9488;font-size:10.5px;'>Tope:</span>"))
        self.spn_wl_budget = QSpinBox()
        self.spn_wl_budget.setRange(0, 99999)
        self.spn_wl_budget.setSpecialValueText("Sin tope")
        self.spn_wl_budget.setSuffix("")
        self.spn_wl_budget.setFixedWidth(78)
        self.spn_wl_budget.setToolTip("Presupuesto máximo al guardar en Watchlist (0 = sin alerta).")
        row3.addWidget(self.spn_wl_budget)

        self.cmb_wl_currency = QComboBox()
        self.cmb_wl_currency.addItem("Ex", "exalted")
        self.cmb_wl_currency.addItem("Chaos", "chaos")
        self.cmb_wl_currency.addItem("Div", "divine")
        self.cmb_wl_currency.setFixedWidth(64)
        self.cmb_wl_currency.setToolTip("Moneda del tope de alerta (Chaos, Exalted o Divine).")
        row3.addWidget(self.cmb_wl_currency)

        self.chk_wl_auto = QCheckBox("🔔 Auto")
        self.chk_wl_auto.setToolTip("Revisa la Watchlist en segundo plano y avisa si aparece una oferta por debajo del tope.")
        self.chk_wl_auto.setChecked(bool(self.settings.get("watchlist_auto_poll", False)))
        self.chk_wl_auto.toggled.connect(self._on_watchlist_auto_poll_changed)
        row3.addWidget(self.chk_wl_auto)

        self.cmb_wl_interval = QComboBox()
        self.cmb_wl_interval.addItem("2 min", 2)
        self.cmb_wl_interval.addItem("5 min", 5)
        self.cmb_wl_interval.addItem("10 min", 10)
        self.cmb_wl_interval.addItem("15 min", 15)
        cur_wl_min = int(self.settings.get("watchlist_poll_minutes", 5) or 5)
        idx_wl_m = self.cmb_wl_interval.findData(cur_wl_min)
        if idx_wl_m >= 0:
            self.cmb_wl_interval.setCurrentIndex(idx_wl_m)
        self.cmb_wl_interval.setFixedWidth(68)
        self.cmb_wl_interval.currentIndexChanged.connect(lambda _=0: self._on_watchlist_auto_poll_changed(self.chk_wl_auto.isChecked()))
        row3.addWidget(self.cmb_wl_interval)

        self._watchlist_notified_deals: set[tuple[str, str]] = set()
        self._watchlist_poll_timer = QTimer(self)
        self._watchlist_poll_timer.timeout.connect(lambda: self._check_all_watchlist_queries(from_auto_poll=True))
        self._sync_watchlist_poll_timer()

        self.watchlist_pills_lay = QHBoxLayout()
        self.watchlist_pills_lay.setSpacing(4)
        row3.addLayout(self.watchlist_pills_lay, 1)

        row3.addWidget(QLabel("<span style='color:#9c9488;font-size:11px;'>💱</span>"))
        self.spn_conv_amount = QSpinBox()
        self.spn_conv_amount.setRange(1, 9999)
        self.spn_conv_amount.setValue(1)
        self.spn_conv_amount.setFixedWidth(64)
        self.spn_conv_amount.valueChanged.connect(lambda _=0: self._update_currency_converter())
        row3.addWidget(self.spn_conv_amount)

        self.cmb_conv_from = QComboBox()
        self.cmb_conv_from.addItem("Divine", "divine")
        self.cmb_conv_from.addItem("Chaos", "chaos")
        self.cmb_conv_from.addItem("Exalted", "exalted")
        self.cmb_conv_from.setFixedWidth(86)
        self.cmb_conv_from.currentIndexChanged.connect(lambda _=0: self._update_currency_converter())
        row3.addWidget(self.cmb_conv_from)

        self.lbl_conv_result = QLabel("≈ 120 Ex")
        self.lbl_conv_result.setStyleSheet("color:#6ee7b7; font-size:11px; font-weight:700;")
        row3.addWidget(self.lbl_conv_result)
        s_lay.addLayout(row3)
        self._rebuild_watchlist_pills()
        self._update_currency_converter()
        lay.addWidget(search_card)

        # 2. Fila compacta de 2 columnas: Tasador Exprés (izquierda) + Equipo Base (derecha)
        top_split_row = QHBoxLayout()
        top_split_row.setSpacing(9)

        # Tasador exprés: F9 evalúa el objeto bajo el cursor; F10 fija equipo.
        self.eval_frame = QFrame()
        self.eval_frame.setObjectName("Card")
        ev_lay = QVBoxLayout(self.eval_frame)
        ev_lay.setContentsMargins(12, 8, 12, 8)
        ev_lay.setSpacing(6)

        eval_top = QHBoxLayout()
        eval_top.setSpacing(8)
        self.lbl_eval_item_icon = QLabel()
        self.lbl_eval_item_icon.setFixedSize(40, 40)
        self.lbl_eval_item_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_eval_item_icon.hide()
        eval_top.addWidget(self.lbl_eval_item_icon)

        ev_text_col = QVBoxLayout()
        ev_text_col.setSpacing(3)
        self.lbl_eval_report = QLabel(
            "⚡ <b>Tasador exprés (F9):</b> evalúa el objeto bajo el cursor, sin Ctrl+C manual."
        )
        self.lbl_eval_report.setWordWrap(True)
        self.lbl_eval_report.setTextFormat(Qt.TextFormat.RichText)
        ev_text_col.addWidget(self.lbl_eval_report)

        self.prg_eval_score = QProgressBar()
        self.prg_eval_score.setRange(0, 100)
        self.prg_eval_score.setMaximumWidth(200)
        self.prg_eval_score.hide()
        ev_text_col.addWidget(self.prg_eval_score)
        eval_top.addLayout(ev_text_col, 1)

        btn_save_eq = QPushButton("📌 Fijar como Equipado (F10)")
        btn_save_eq.setToolTip("Guarda el objeto copiado como tu pieza equipada actual en esa ranura")
        btn_save_eq.clicked.connect(self._register_clipboard_as_equipped)
        eval_top.addWidget(btn_save_eq)
        ev_lay.addLayout(eval_top)

        inv_toggle_row = QHBoxLayout()
        self.chk_inventory_scan_mode = QCheckBox("📦 Modo lote inventario (F10)")
        self.chk_inventory_scan_mode.setToolTip(
            "Actívalo solo para guardar tu inventario: abre PoE 2, pasa el ratón por cada objeto y pulsa F10.\n"
            "Desactívalo antes de evaluar drops con F9."
        )
        self.chk_inventory_scan_mode.setChecked(bool(self.settings.get("inventory_scan_mode", False)))
        self.chk_inventory_scan_mode.toggled.connect(self._on_inventory_scan_mode_toggled)
        inv_toggle_row.addWidget(self.chk_inventory_scan_mode)
        self.lbl_inventory_scan_count = QLabel("")
        inv_toggle_row.addWidget(self.lbl_inventory_scan_count, 1)
        ev_lay.addLayout(inv_toggle_row)
        top_split_row.addWidget(self.eval_frame, 3)

        eq_bar = QFrame()
        eq_bar.setObjectName("Card")
        eq_lay = QHBoxLayout(eq_bar)
        eq_lay.setContentsMargins(12, 8, 12, 8)
        eq_lay.setSpacing(8)
        self.lbl_equipped_summary = QLabel("🛡️ <b>Equipo Base Registrado:</b> Ninguna pieza aún (pon el ratón sobre tu equipo en PoE 2 y pulsa <b>F10</b>).")
        self.lbl_equipped_summary.setWordWrap(True)
        self.lbl_equipped_summary.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_equipped_summary.setStyleSheet("font-size: 11px; color: #cfc6b6;")
        eq_lay.addWidget(self.lbl_equipped_summary, 1)

        btn_clear_eq = QPushButton("Limpiar Equipo")
        btn_clear_eq.clicked.connect(self._clear_character_equipped_gear_confirmed)
        eq_lay.addWidget(btn_clear_eq)
        top_split_row.addWidget(eq_bar, 2)
        lay.addLayout(top_split_row)

        # Panel de inventario por lotes (colapsado por defecto)
        self.inv_panel = QFrame()
        self.inv_panel.setObjectName("GearTipCard")
        inv_lay = QVBoxLayout(self.inv_panel)
        inv_lay.setContentsMargins(10, 8, 10, 8)
        inv_lay.setSpacing(6)

        inv_filter_row = QHBoxLayout()
        inv_filter_row.addWidget(QLabel("Filtrar ranura:"))
        self.cmb_inventory_slot_filter = QComboBox()
        self.cmb_inventory_slot_filter.addItem("Todas", "")
        for k, lbl in EQUIPMENT_SLOT_LABELS.items():
            self.cmb_inventory_slot_filter.addItem(lbl, k)
        self.cmb_inventory_slot_filter.currentIndexChanged.connect(lambda _=0: self._refresh_inventory_scan_table())
        inv_filter_row.addWidget(self.cmb_inventory_slot_filter)
        self.lbl_inventory_summary = QLabel("")
        self.lbl_inventory_summary.setStyleSheet("color:#cbd5e1; font-size:11px;")
        inv_filter_row.addWidget(self.lbl_inventory_summary, 1)
        inv_lay.addLayout(inv_filter_row)

        self.tbl_inventory_scan = QTableWidget(0, 6)
        self.tbl_inventory_scan.setHorizontalHeaderLabels(["Ranura", "Objeto", "Base", "Score", "DPS/Def", "Huella"])
        self.tbl_inventory_scan.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tbl_inventory_scan.verticalHeader().setVisible(False)
        self.tbl_inventory_scan.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tbl_inventory_scan.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl_inventory_scan.setMaximumHeight(110)
        self.tbl_inventory_scan.itemDoubleClicked.connect(self._show_selected_inventory_item_details)
        inv_lay.addWidget(self.tbl_inventory_scan)

        inv_actions = QHBoxLayout()
        self.btn_inv_set_equipped = QPushButton("⬆️ Fijar seleccionado como EQUIPADO")
        self.btn_inv_set_equipped.clicked.connect(self._set_selected_inventory_as_equipped)
        inv_actions.addWidget(self.btn_inv_set_equipped)
        self.btn_inv_delete = QPushButton("🗑️ Quitar seleccionado")
        self.btn_inv_delete.clicked.connect(self._delete_selected_inventory_item)
        inv_actions.addWidget(self.btn_inv_delete)
        self.btn_clear_inventory_scan = QPushButton("🧹 Limpiar inventario")
        self.btn_clear_inventory_scan.clicked.connect(self._clear_scanned_inventory)
        inv_actions.addWidget(self.btn_clear_inventory_scan)
        inv_actions.addStretch(1)
        inv_lay.addLayout(inv_actions)

        self.inv_panel.setVisible(False)
        lay.addWidget(self.inv_panel)

        # 3. KPIs + aviso de divisas / price-fixers
        sum_row = QHBoxLayout()
        sum_row.setSpacing(10)
        self.lbl_sum_min = _make_metric_card(sum_row, "Mínimo Listado", "-", "MetricCard", "#ffd57a")
        self.lbl_sum_median = _make_metric_card(sum_row, "Precio Real Estable (Mediana)", "-", "MetricCardGreen", "#6ee7b7")
        self.lbl_sum_total = _make_metric_card(sum_row, "Unidades en Venta", "-", "MetricCardBlue", "#93c5fd")
        lay.addLayout(sum_row)

        self.lbl_fixer_and_rates = QLabel("")
        self.lbl_fixer_and_rates.setWordWrap(True)
        self.lbl_fixer_and_rates.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_fixer_and_rates.setStyleSheet(
            "background-color: #151621; border: 1px solid #3c3326; border-radius: 8px; padding: 6px 12px; font-size: 11px;"
        )
        self.lbl_fixer_and_rates.hide()
        lay.addWidget(self.lbl_fixer_and_rates)

        # 4. Resultados en Splitter Horizontal: Tabla (izquierda) + Inspector estilo PoE 2 (derecha)
        mkt_split = QSplitter(Qt.Orientation.Horizontal)
        mkt_split.setChildrenCollapsible(False)

        self.tbl_market = QTableWidget(0, 8)
        self.tbl_market.setObjectName("MarketTable")
        self.tbl_market.setIconSize(QSize(24, 24))
        self.tbl_market.setAlternatingRowColors(True)
        self.tbl_market.setShowGrid(False)
        self.tbl_market.verticalHeader().setVisible(False)
        self.tbl_market.verticalHeader().setDefaultSectionSize(34)
        self.tbl_market.setHorizontalHeaderLabels(
            ["Precio", "Equiv. (Ex)", "Objeto", "Base", "iLvl", "Estado", "Publicado", "Estadísticas / Rolls"]
        )
        for col in range(7):
            self.tbl_market.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_market.horizontalHeader().setSectionResizeMode(7, QHeaderView.ResizeMode.Stretch)
        self.tbl_market.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tbl_market.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl_market.itemSelectionChanged.connect(self._on_market_row_selected)
        mkt_split.addWidget(self.tbl_market)

        inspector_card = QFrame()
        inspector_card.setObjectName("ItemInspectorCard")
        inspector_card.setMinimumWidth(290)
        inspector_card.setMaximumWidth(420)
        ins_lay = QVBoxLayout(inspector_card)
        ins_lay.setContentsMargins(12, 10, 12, 10)
        ins_lay.setSpacing(6)
        ins_hdr = QLabel("<b style='color:#e8c274;font-size:12px;'>🔍 INSPECTOR DE OBJETO</b>")
        ins_lay.addWidget(ins_hdr)

        ins_scroll = QScrollArea()
        ins_scroll.setWidgetResizable(True)
        ins_scroll.setFrameShape(QFrame.Shape.NoFrame)
        ins_scroll.setStyleSheet("background: transparent;")
        self.lbl_item_mods_detail = QLabel(
            "<span style='color:#9e9688;'>Haz clic en cualquier fila para inspeccionar todos los modificadores del objeto como en PoE 2.</span>"
        )
        self.lbl_item_mods_detail.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_item_mods_detail.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.lbl_item_mods_detail.setWordWrap(True)
        self.lbl_item_mods_detail.setStyleSheet("background: transparent; color: #dcd4c6; font-size: 12px;")
        ins_scroll.setWidget(self.lbl_item_mods_detail)
        ins_lay.addWidget(ins_scroll, 1)

        mkt_split.addWidget(inspector_card)
        mkt_split.setStretchFactor(0, 7)
        mkt_split.setStretchFactor(1, 3)
        lay.addWidget(mkt_split, 1)

        from .ui_unique_guide import UniqueHuntingGuideWidget
        wrapper = QWidget()
        w_lay = QVBoxLayout(wrapper)
        w_lay.setContentsMargins(0, 0, 0, 0)
        w_lay.setSpacing(0)
        self.market_sub_tabs = QTabWidget()
        self.market_sub_tabs.setObjectName("GuideTabs")
        self.market_sub_tabs.addTab(page, "💰 Tasador && Watchlist")
        self.unique_hunting_guide = UniqueHuntingGuideWidget(
            get_active_build=lambda: self._get_active_build() if hasattr(self, "_get_active_build") else None,
            get_active_char=lambda: self._get_active_char() if hasattr(self, "_get_active_char") else None,
            icon_mgr=getattr(self, "icon_mgr", None),
            on_search_unique=lambda u: self._search_market_from_overlay("unique", u, open_tab=True),
            on_add_watchlist=self._add_unique_to_watchlist,
            is_in_watchlist=self._is_unique_in_watchlist,
            on_open_watchlist_for_item=self._open_watchlist_for_unique,
            get_unique_price_ex=self._get_cached_unique_price_ex,
        )
        self.market_sub_tabs.addTab(self.unique_hunting_guide, "🎯 Guía de Únicos")
        self.market_sub_tabs.currentChanged.connect(
            lambda idx: self.unique_hunting_guide.refresh_lists()
            if idx == 1 and hasattr(self, "unique_hunting_guide")
            else None
        )
        w_lay.addWidget(self.market_sub_tabs, 1)
        return wrapper


    def _is_unique_in_watchlist(self, unique_name: str) -> bool:
        target = _norm_item_lookup_key(unique_name)
        if not target:
            return False
        for raw in list(self.settings.get("market_watchlist") or []):
            s = str(raw or "").strip()
            if s.lower().startswith("unique:"):
                s = s.split(":", 1)[1].strip()
            if _norm_item_lookup_key(s) == target:
                return True
        return False


    def _open_watchlist_for_unique(self, unique_name: str) -> None:
        nm = (unique_name or "").strip()
        if not nm:
            return
        if hasattr(self, "tabs"):
            self.tabs.setCurrentIndex(TAB_MARKET)
        if hasattr(self, "market_sub_tabs"):
            self.market_sub_tabs.setCurrentIndex(0)
        if hasattr(self, "txt_item_name_search"):
            self.txt_item_name_search.setText(nm)
        if hasattr(self, "spn_wl_budget"):
            self.spn_wl_budget.setFocus()
            self.spn_wl_budget.selectAll()
        msg = f"⭐ Elige el tope + moneda para '{nm}' y pulsa '⭐ Guardar en Watchlist'."
        self.statusBar().showMessage(msg, 8000)
        if hasattr(self, "snackbar") and self.snackbar is not None:
            self.snackbar.show_message(msg, "info")


    def _on_online_option_changed(self, _idx: int = -1) -> None:
        val = str(self.cmb_online.currentData() or DEFAULT_TRADE_STATUS_OPTION).strip()
        self.settings["trade_online_option"] = val
        save_settings(self.settings)
        pop = getattr(self, "upgrade_popup", None)
        cmb_pop = getattr(pop, "cmb_mod_online", None) if pop is not None else None
        if cmb_pop is not None:
            pi = cmb_pop.findData(val)
            if pi >= 0:
                cmb_pop.blockSignals(True)
                cmb_pop.setCurrentIndex(pi)
                cmb_pop.blockSignals(False)

    def _start_catalog_load(self, force_refresh: bool = False) -> None:
        self.lbl_catalog_status.setText("⏳ Cargando catálogo oficial...")
        bridge = CatalogLoaderBridge(self)
        bridge.finished.connect(self._on_catalog_loaded)
        bridge.failed.connect(self._on_catalog_failed)
        bridge.finished.connect(lambda *_: self._cleanup_bridge(bridge))
        bridge.failed.connect(lambda *_: self._cleanup_bridge(bridge))
        self._active_bridges.append(bridge)

        def task() -> None:
            try:
                leagues, uniques = self.trade_client.load_or_fetch_catalog(force_refresh=force_refresh)
                if not self._shutting_down:
                    bridge.finished.emit(leagues, uniques)
            except Exception as e:
                if not self._shutting_down:
                    bridge.failed.emit(str(e))

        threading.Thread(target=task, daemon=True).start()


    def _on_catalog_loaded(self, leagues: list[str], uniques: list[UniqueCatalogItem]) -> None:
        saved_lg = self.settings.get("selected_league", "Conquerors of Wraeclast")
        self.cmb_league.blockSignals(True)
        self.cmb_league.clear()
        self.cmb_league.addItems(leagues)
        idx = self.cmb_league.findText(saved_lg)
        if idx >= 0:
            self.cmb_league.setCurrentIndex(idx)
        else:
            self.settings["selected_league"] = self.cmb_league.currentText()
        self.cmb_league.blockSignals(False)

        attr_suggestions = [
            "spirit>=20", "spell_gems>=2", "all_attr>=10", "int>=30", "str>=30", "dex>=30",
            "life>=70", "mana>=50", "cast>=10", "crit>=20", "res>=35", "chaos>=20",
            "melee_gems>=2", "proj_gems>=2", "minion_gems>=2", "attack_speed>=10",
        ]
        self.completer_model.setStringList(attr_suggestions)
        self._refresh_item_name_completer(uniques)
        self.lbl_catalog_status.setText(
            f"✅ {len(uniques)} únicos + {len(self.trade_client.stat_ids)} stats activos"
        )


    def _on_catalog_failed(self, err: str) -> None:
        self.lbl_catalog_status.setText(f"⚠️ Catálogo offline: {err[:70]}")


    def _refresh_item_name_completer(self, uniques: list[UniqueCatalogItem]) -> None:
        if not hasattr(self, "item_name_completer_model"):
            return
        display_to_name: dict[str, str] = {}
        norm_to_name: dict[str, str] = {}
        seen_names: set[str] = set()

        def _add_entry(name: str, base_type: str) -> None:
            nm = str(name or "").strip()
            bt = str(base_type or "").strip()
            if not nm:
                return
            nk = _norm_item_lookup_key(nm)
            if not nk or nk in seen_names:
                return
            seen_names.add(nk)
            disp = f"{nm} — {bt}" if bt else nm
            display_to_name[disp] = nm
            display_to_name[disp.lower()] = nm
            norm_to_name[nk] = nm

        for u in uniques or []:
            _add_entry(getattr(u, "name", ""), getattr(u, "base_type", ""))
        try:
            for info in get_unique_db().all_uniques():
                _add_entry(info.name, info.base_type)
        except Exception:
            pass

        self._unique_display_to_name = display_to_name
        self._unique_norm_to_name = norm_to_name
        labels = sorted(
            {k for k in display_to_name.keys() if k != k.lower() or not any(ch.isalpha() for ch in k)},
            key=str.lower,
        )
        self.item_name_completer_model.setStringList(labels)


    def _resolve_known_unique_name(self, raw_text: str) -> str:
        raw = str(raw_text or "").strip()
        if not raw:
            return ""
        if raw.lower().startswith("unique:"):
            raw = raw.split(":", 1)[1].strip()
        disp_map = getattr(self, "_unique_display_to_name", {}) or {}
        if raw in disp_map:
            return disp_map[raw]
        if raw.lower() in disp_map:
            return disp_map[raw.lower()]
        cleaned = raw.split(" — ", 1)[0].split(" - ", 1)[0].strip()
        if cleaned in disp_map:
            return disp_map[cleaned]
        norm_key = _norm_item_lookup_key(cleaned)
        norm_map = getattr(self, "_unique_norm_to_name", {}) or {}
        if norm_key and norm_key in norm_map:
            return norm_map[norm_key]
        try:
            hit = get_unique_db().lookup(cleaned)
            if hit is not None and hit.name:
                return hit.name
        except Exception:
            pass
        return ""


    def _on_item_name_suggestion_picked(self, selected_text: str) -> None:
        resolved = self._resolve_known_unique_name(selected_text) or str(selected_text or "").split(" — ", 1)[0].strip()
        if not resolved:
            return

        def _apply() -> None:
            if hasattr(self, "txt_item_name_search"):
                self.txt_item_name_search.setText(resolved)
                self._execute_market_search(item_name=resolved, from_hotkey=False, append_eval=False)

        QTimer.singleShot(0, _apply)


    def _run_item_name_market_search(self) -> None:
        if not hasattr(self, "txt_item_name_search"):
            return
        raw = self.txt_item_name_search.text().strip()
        if not raw:
            self.statusBar().showMessage("Escribe el nombre de un objeto único (ej. Belmund's Bane) para buscarlo.", 5000)
            return
        resolved = self._resolve_known_unique_name(raw) or raw.split(" — ", 1)[0].strip()
        self.txt_item_name_search.setText(resolved)
        self._execute_market_search(item_name=resolved, from_hotkey=False, append_eval=False)


    def _collect_active_build_uniques(self) -> tuple[list[str], list[str]]:
        """Devuelve (faltantes, ya_conseguidos) para la build y personaje activos."""
        build = self._get_active_build() if hasattr(self, "_get_active_build") else None
        if build is None:
            return ([], [])
        char = self._get_active_char() if hasattr(self, "_get_active_char") else None
        owned_norms = {_norm_item_lookup_key(x) for x in (getattr(char, "owned_uniques", None) or []) if x}
        all_names: list[str] = []
        seen: set[str] = set()
        for nm in build.all_unique_items():
            nk = _norm_item_lookup_key(nm)
            if nk and nk not in seen:
                seen.add(nk)
                all_names.append(nm.strip())
        for st in build.stages:
            for g in (getattr(st, "recommended_gear", None) or {}).values():
                if isinstance(g, dict) and str(g.get("rarity", "")).lower().startswith("uniq"):
                    nm = str(g.get("name") or "").strip()
                    nk = _norm_item_lookup_key(nm)
                    if nk and nk not in seen:
                        seen.add(nk)
                        all_names.append(nm)
        missing = [nm for nm in all_names if _norm_item_lookup_key(nm) not in owned_norms]
        owned = [nm for nm in all_names if _norm_item_lookup_key(nm) in owned_norms]
        return (missing, owned)


    def _show_build_uniques_menu(self) -> None:
        missing, owned = self._collect_active_build_uniques()
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background-color: #1b1713; color: #f5efe4; border: 1px solid #8a6a3e; padding: 4px; }"
            "QMenu::item { padding: 5px 14px; border-radius: 4px; }"
            "QMenu::item:selected { background-color: #4a3520; color: #fde68a; }"
        )
        if not missing and not owned:
            act_empty = menu.addAction("La build activa no tiene únicos registrados")
            act_empty.setEnabled(False)
        else:
            def _pick(nm: str) -> None:
                self.txt_item_name_search.setText(nm)
                self._execute_market_search(item_name=nm, from_hotkey=False, append_eval=False)

            for nm in missing:
                act = menu.addAction(f"🟠 {nm} (falta)")
                act.triggered.connect(lambda _=False, n=nm: _pick(n))
            if missing and owned:
                menu.addSeparator()
            for nm in owned:
                act = menu.addAction(f"✅ {nm} (ya lo tienes)")
                act.triggered.connect(lambda _=False, n=nm: _pick(n))
            if missing:
                menu.addSeparator()
                act_all = menu.addAction("⭐ Vigilar los que faltan (hasta 8)")

                def _watch_all_missing() -> None:
                    wl = list(self.settings.get("market_watchlist") or [])
                    added = 0
                    for nm in missing:
                        entry = f"unique:{nm}"
                        if entry not in wl and nm not in wl and len(wl) < 8:
                            wl.append(entry)
                            added += 1
                    self.settings["market_watchlist"] = wl[:8]
                    save_settings(self.settings)
                    self._rebuild_watchlist_pills()
                    self.statusBar().showMessage(
                        f"⭐ Agregados {added} único(s) faltante(s) de tu build a la Watchlist.", 6000
                    )

                act_all.triggered.connect(_watch_all_missing)

        btn = getattr(self, "btn_wl_from_build", None)
        pos = btn.mapToGlobal(btn.rect().bottomLeft()) if btn is not None else QCursor.pos()
        menu.exec(pos)


    def _add_current_market_to_watchlist(self) -> None:
        raw_name = self.txt_item_name_search.text().strip() if hasattr(self, "txt_item_name_search") else ""
        if raw_name:
            resolved = self._resolve_known_unique_name(raw_name) or raw_name.split(" — ", 1)[0].strip()
            q = f"unique:{resolved}"
            disp_lbl = resolved
        else:
            raw_attr = (self.txt_market_search.text() or "").strip()
            if not raw_attr:
                self.statusBar().showMessage(
                    "Escribe primero un objeto arriba o unos atributos para guardarlos en Watchlist.", 5000
                )
                return
            has_op = any(op in raw_attr for op in (">=", "<=", ">", "<"))
            resolved_attr = "" if has_op else self._resolve_known_unique_name(raw_attr)
            if resolved_attr:
                q = f"unique:{resolved_attr}"
                disp_lbl = resolved_attr
            else:
                q = raw_attr
                disp_lbl = raw_attr.split(":", 1)[1].strip() if raw_attr.lower().startswith("unique:") else raw_attr
        wl = list(self.settings.get("market_watchlist") or [])
        budget = int(self.spn_wl_budget.value()) if hasattr(self, "spn_wl_budget") else 0
        curr = str(self.cmb_wl_currency.currentData() or "exalted") if hasattr(self, "cmb_wl_currency") else "exalted"
        budgets = dict(self.settings.get("watchlist_budgets") or {})
        if budget > 0:
            budgets[q] = {"amount": budget, "currency": curr}
        else:
            budgets.pop(q, None)
        self.settings["watchlist_budgets"] = budgets
        if q not in wl:
            wl.append(q)
            self.settings["market_watchlist"] = wl[:8]
        save_settings(self.settings)
        self._rebuild_watchlist_pills()
        extra = f" (alerta ≤ {budget} {_format_wl_currency_label(curr)})" if budget > 0 else ""
        self.statusBar().showMessage(f"⭐ Vigilando en Watchlist: {disp_lbl}{extra}", 6000)

    def _on_watchlist_auto_poll_changed(self, checked: bool) -> None:
        self.settings["watchlist_auto_poll"] = bool(checked)
        mins = int(self.cmb_wl_interval.currentData() or 5) if hasattr(self, "cmb_wl_interval") else 5
        self.settings["watchlist_poll_minutes"] = mins
        save_settings(self.settings)
        self._sync_watchlist_poll_timer()

    def _sync_watchlist_poll_timer(self) -> None:
        if not hasattr(self, "_watchlist_poll_timer"):
            return
        enabled = bool(self.settings.get("watchlist_auto_poll", False))
        mins = max(2, int(self.settings.get("watchlist_poll_minutes", 5) or 5))
        if enabled:
            self._watchlist_poll_timer.start(mins * 60 * 1000)
        else:
            self._watchlist_poll_timer.stop()


    def _remove_watchlist_item(self, query: str) -> None:
        wl = [x for x in (self.settings.get("market_watchlist") or []) if x != query]
        self.settings["market_watchlist"] = wl
        budgets = dict(self.settings.get("watchlist_budgets") or {})
        budgets.pop(query, None)
        self.settings["watchlist_budgets"] = budgets
        self._watchlist_prices.pop(query, None)
        save_settings(self.settings)
        self._rebuild_watchlist_pills()


    def _run_watchlist_query(self, query: str) -> None:
        raw = (query or "").strip()
        if raw.lower().startswith("unique:"):
            unm = raw.split(":", 1)[1].strip()
            if hasattr(self, "txt_item_name_search"):
                self.txt_item_name_search.setText(unm)
            else:
                self.txt_market_search.setText(unm)
            self._execute_market_search(item_name=unm, from_hotkey=False, append_eval=False)
            return
        self.txt_market_search.setText(raw)
        self._run_manual_market_search()


    def _check_all_watchlist_queries(self, from_auto_poll: bool = False) -> None:
        if self._watchlist_checking:
            return
        wl = list(self.settings.get("market_watchlist") or [])[:8]
        if not wl:
            if not from_auto_poll:
                self.statusBar().showMessage("Guarda primero alguna búsqueda en la Watchlist para revisarla.", 4000)
            return
        league = self.settings.get("selected_league", "Conquerors of Wraeclast")
        online_opt = str(self.cmb_online.currentData() or DEFAULT_TRADE_STATUS_OPTION) if hasattr(self, "cmb_online") else DEFAULT_TRADE_STATUS_OPTION
        self._watchlist_checking = True
        self._rebuild_watchlist_pills()
        self.statusBar().showMessage(f"🔄 Revisando {len(wl)} búsqueda(s) de la Watchlist en segundo plano...", 6000)

        def _worker() -> None:
            checked = 0
            ok_count = 0
            try:
                for idx, q in enumerate(wl):
                    if self._shutting_down:
                        break
                    if idx > 0:
                        # Pausa suave (~1.5s) para respetar los límites de la API oficial de Trade
                        for _ in range(15):
                            if self._shutting_down:
                                return
                            time.sleep(0.1)
                    checked += 1
                    res_obj: Optional[TradeSearchResult] = None
                    try:
                        if q.lower().startswith("unique:"):
                            unm = q.split(":", 1)[1].strip()
                            try:
                                res = self.trade_client.search_unique_market(
                                    item_name=unm,
                                    league=league,
                                    online_option=online_opt,
                                    max_fetch=5,
                                    allow_instant_cache=False,
                                )
                            except Exception:
                                res = self.trade_client.search_unique_market(
                                    item_name=unm,
                                    league=league,
                                    online_option=online_opt,
                                    max_fetch=5,
                                    allow_instant_cache=True,
                                )
                        else:
                            res = self.trade_client.search_by_attributes(
                                query_text=q,
                                league=league,
                                online_option=online_opt,
                                rarity_option="any",
                                max_fetch=5,
                            )
                        res_obj = res
                        if res.listings:
                            badge = res.listings[0].price_label
                            med = res.median_price_label or "-"
                            detail = f"Mín: {badge} · Mediana: {med} · {res.total_found} ofertas"
                        else:
                            badge = "0 ofertas"
                            detail = "Sin ofertas activas para estos atributos"
                        ok_count += 1
                    except Exception as exc:
                        err_txt = str(exc)
                        badge = "429" if "429" in err_txt else "Error"
                        detail = f"No se pudo revisar: {err_txt[:140]}"
                    if not self._shutting_down:
                        self._watchlist_bridge.item_checked.emit(q, badge, detail, res_obj)
            finally:
                if not self._shutting_down:
                    self._watchlist_bridge.finished.emit(
                        f"✅ Watchlist revisada ({ok_count}/{checked} búsquedas con respuesta)."
                    )

        threading.Thread(target=_worker, daemon=True, name="poe2_watchlist_batch").start()


    def _on_watchlist_item_checked(
        self, query: str, badge: str, detail: str, result_obj: Any = None
    ) -> None:
        self._watchlist_prices[query] = (badge, detail)
        self._rebuild_watchlist_pills()
        budgets = dict(self.settings.get("watchlist_budgets") or {})
        b_amt, b_cur = parse_watchlist_budget(budgets.get(query))
        league = self.settings.get("selected_league", "Conquerors of Wraeclast")
        rates = self.trade_client.get_cached_rates(league)
        if b_amt > 0 and evaluate_watchlist_budget_hit(badge, b_amt, b_cur, rates=rates):
            deal_key = (query, badge)
            if not hasattr(self, "_watchlist_notified_deals"):
                self._watchlist_notified_deals = set()
            if deal_key not in self._watchlist_notified_deals:
                self._watchlist_notified_deals.add(deal_key)
                disp_q = query.split(":", 1)[1].strip() if query.lower().startswith("unique:") else query
                b_short = format_watchlist_budget_short(b_amt, b_cur)
                alert_msg = f"⭐ ¡Oferta Watchlist! {disp_q[:36]} a {badge} (≤ {b_short})"
                self.statusBar().showMessage(alert_msg, 12000)
                if hasattr(self, "snackbar") and self.snackbar is not None:
                    self.snackbar.show_message(alert_msg, "success")
                if hasattr(self, "phase_toast") and self.phase_toast is not None:
                    try:
                        self.phase_toast.show_toast("⭐ Oferta Watchlist", alert_msg, duration_ms=9000)
                    except Exception:
                        pass
                if (
                    isinstance(result_obj, TradeSearchResult)
                    and result_obj.listings
                    and getattr(self, "price_toast_popup", None) is not None
                    and (time.monotonic() - float(getattr(self, "_last_f9_ts", 0.0) or 0.0)) > 8.0
                ):
                    try:
                        self.price_toast_popup.show_trade_result(
                            result_obj,
                            append_to_eval=False,
                            avoid_widget=getattr(self, "upgrade_popup", None),
                        )
                    except Exception:
                        pass
                if hasattr(self, "_play_app_sound"):
                    try:
                        self._play_app_sound("whisper")
                    except Exception:
                        pass


    def _on_watchlist_batch_finished(self, summary: str) -> None:
        self._watchlist_checking = False
        self._rebuild_watchlist_pills()
        self.statusBar().showMessage(summary, 7000)


    def _rebuild_watchlist_pills(self) -> None:
        if not hasattr(self, "watchlist_pills_lay"):
            return
        _clear_layout(self.watchlist_pills_lay)
        wl = list(self.settings.get("market_watchlist") or [])
        if hasattr(self, "btn_check_wl"):
            self.btn_check_wl.setEnabled(bool(wl) and not self._watchlist_checking)
            self.btn_check_wl.setText("⏳ Revisando..." if self._watchlist_checking else "🔄 Revisar")
        if not wl:
            lbl = QLabel("<span style='color:#6b7280;font-size:10.5px;'>Sin búsquedas guardadas</span>")
            self.watchlist_pills_lay.addWidget(lbl)
        budgets = dict(self.settings.get("watchlist_budgets") or {})
        for q in wl[:8]:
            is_u = q.lower().startswith("unique:")
            disp_q = q.split(":", 1)[1].strip() if is_u else q
            short = disp_q if len(disp_q) <= 22 else disp_q[:21] + "…"
            b_amt, b_cur = parse_watchlist_budget(budgets.get(q))
            b_short = format_watchlist_budget_short(b_amt, b_cur)
            b_tag = f" ≤{b_short}" if b_short else ""
            ico = "🟠" if is_u else "🔎"
            price_info = self._watchlist_prices.get(q)
            if price_info:
                badge, detail = price_info
                btn_txt = f"{ico} {short}{b_tag} · {badge}"
                tip = f"Buscar: {disp_q}\n{detail}"
            else:
                btn_txt = f"{ico} {short}{b_tag}"
                tip = f"Buscar: {disp_q}" + (
                    f"\nAlerta si baja de {b_short}" if b_short else ""
                )
            btn = QPushButton(btn_txt)
            btn.setObjectName("AttrChipBtn")
            btn.setToolTip(tip)
            btn.clicked.connect(lambda _=False, qry=q: self._run_watchlist_query(qry))
            self.watchlist_pills_lay.addWidget(btn)
            btn_x = QPushButton("×")
            btn_x.setObjectName("AttrChipBtn")
            btn_x.setFixedWidth(24)
            btn_x.setStyleSheet("padding: 2px 0px; font-size: 13px; font-weight: 800;")
            btn_x.setToolTip("Quitar de Watchlist")
            btn_x.clicked.connect(lambda _=False, qry=q: self._remove_watchlist_item(qry))
            self.watchlist_pills_lay.addWidget(btn_x)
        self.watchlist_pills_lay.addStretch(1)


    def _update_currency_converter(self) -> None:
        if not hasattr(self, "spn_conv_amount"):
            return
        amt = float(self.spn_conv_amount.value())
        curr = str(self.cmb_conv_from.currentData() or "divine")
        league = self.settings.get("selected_league", "Conquerors of Wraeclast")
        rates = self.trade_client.get_cached_rates(league) or {"divine": 120.0, "chaos": 5.0, "exalted": 1.0}
        div_ex = max(0.1, float(rates.get("divine", 120.0) or 120.0))
        ch_ex = max(0.1, float(rates.get("chaos", 5.0) or 5.0))
        if curr == "divine":
            ex = amt * div_ex
            self.lbl_conv_result.setText(f"≈ {ex:.0f} Ex · {ex / ch_ex:.0f} Ch")
        elif curr == "chaos":
            ex = amt * ch_ex
            self.lbl_conv_result.setText(f"≈ {ex:.1f} Ex · {ex / div_ex:.2f} Div")
        else:
            self.lbl_conv_result.setText(f"≈ {amt / div_ex:.2f} Div · {amt / ch_ex:.1f} Ch")


    def _compare_crafted_item_in_market(self, query: str, summary: str) -> None:
        self.tabs.setCurrentIndex(TAB_MARKET)
        self.txt_market_search.setText(query)
        self.statusBar().showMessage(f"⚖️ {summary} → comparando en Mercado con: {query}", 9000)
        self._run_manual_market_search()


    def _run_manual_market_search(self) -> None:
        q = self.txt_market_search.text().strip()
        if not q:
            return
        has_op = any(op in q for op in (">=", "<=", ">", "<"))
        resolved = "" if has_op else self._resolve_known_unique_name(q)
        if resolved:
            if hasattr(self, "txt_item_name_search"):
                self.txt_item_name_search.setText(resolved)
            self._execute_market_search(item_name=resolved, from_hotkey=False, append_eval=False)
            return
        self._execute_market_search(attribute_query=q, from_hotkey=False)


    def _sync_inventory_scan_overlay_state(self) -> None:
        active = bool(self.settings.get("inventory_scan_mode", False))
        count = 0
        try:
            char = self._get_active_char()
            count = len(getattr(char, "inventory_items", []) or [])
        except Exception:
            count = 0
        if hasattr(self, "overlay") and hasattr(self.overlay, "set_inventory_scan_mode"):
            self.overlay.set_inventory_scan_mode(active, count)


    def _overlay_price_panel_visible(self) -> bool:
        ov = getattr(self, "overlay", None)
        if ov is None or not ov.isVisible():
            return False
        body = getattr(ov, "body_widget", None)
        return bool(body.isVisible()) if body is not None else True


    def _notify_price_message(self, message: str, force_floating: bool = False) -> None:
        if hasattr(self, "overlay") and self.overlay is not None:
            self.overlay.show_price_message(message)
        pt = getattr(self, "price_toast_popup", None)
        if pt is not None and (force_floating or not self._overlay_price_panel_visible()):
            pt.show_message(message, avoid_widget=getattr(self, "upgrade_popup", None))


    def _notify_price_result(
        self, res: TradeSearchResult, append_eval: bool = False, from_hotkey: bool = False
    ) -> None:
        ov = getattr(self, "overlay", None)
        if ov is not None and (from_hotkey or ov.isVisible()):
            ov.show_price_toast(res, append_to_eval=append_eval)
        up = getattr(self, "upgrade_popup", None)
        pt = getattr(self, "price_toast_popup", None)
        up_vis = bool(up is not None and up.isVisible())
        if append_eval and up_vis:
            up.append_market_price_line(res)
            if pt is not None and pt.isVisible():
                pt.hide()
            return
        if from_hotkey and not self._overlay_price_panel_visible() and pt is not None:
            pt.show_trade_result(res, append_to_eval=append_eval, avoid_widget=up)


    def _price_check_waystone_tier(self, tier: int) -> None:
        if tier <= 0:
            return
        sp = SpecialMarketItem(
            kind="waystone",
            name="",
            base_type=f"Waystone (Tier {tier})",
            item_class="Waystones",
            waystone_tier=tier,
        )
        self.txt_market_search.setText(sp.display_label)
        self._notify_price_message(f"🔎 Tasando {sp.display_label} en Trade2...", force_floating=True)
        self._execute_market_search(special_item=sp, from_hotkey=True, append_eval=False)


    def evaluate_and_price_clipboard(self, from_hotkey: bool = False) -> None:
        clip = QApplication.clipboard().text()
        if is_waystone_clipboard_text(clip):
            ws_rep = analyze_clipboard_waystone(clip, self._get_active_build())
            if ws_rep is not None:
                self.waystone_popup.show_report(ws_rep)
                self.statusBar().showMessage(
                    f"🗺️ Waystone T{ws_rep.tier}: {ws_rep.verdict} (Riesgo {ws_rep.danger_score})", 7000
                )
                return

        # 1. Ítems especiales / misceláneos (Djinn Barya, Inscribed Ultimatum, Uncut Gems, Logbooks, Omens, Currency, etc.)
        special_item = parse_special_or_misc_clipboard_item(
            clip, known_uniques=self.trade_client.uniques_by_lower
        )
        if special_item is not None and special_item.kind != "unique":
            lbl = special_item.display_label
            self.txt_market_search.setText(lbl)
            self._notify_price_message(
                f"🔎 Tasando {lbl} en Trade2...",
                force_floating=(from_hotkey and not self._overlay_price_panel_visible()),
            )
            self._execute_market_search(
                special_item=special_item, from_hotkey=from_hotkey, append_eval=False
            )
            return

        detailed = parse_detailed_clipboard_item(clip)

        if detailed is not None:
            char = self._get_active_char()
            active_build = self._get_active_build()
            dmg_override = self._damage_types_for_current_build(active_build)
            report = evaluate_item_across_builds(
                detailed,
                active_build=active_build,
                all_builds=self.builds,
                char_level=char.level,
                active_char=char,
                damage_types_override=dmg_override,
            )
            self._render_evaluation_report_in_tab(report)
            self.overlay.show_item_evaluation_preview(report)
            if report.slot_comparison is not None:
                extra = ""
                if report.best_alt_fit:
                    bf = report.best_alt_fit
                    who = bf.character_name or bf.build_title[:22]
                    extra = f"<b style='color:#38bdf8;'>💡 También sirve a {_html(who)} ({bf.tier})</b>"
                vs_prev = None
                fam_cmp = infer_equipment_slot_family(detailed)
                prev_map = getattr(self, "_last_f9_item_by_family", None)
                if fam_cmp and isinstance(prev_map, dict):
                    prev_it = prev_map.get(fam_cmp)
                    if prev_it is not None and make_item_fingerprint(prev_it) != make_item_fingerprint(detailed):
                        from .item_evaluator import compare_two_items_for_build
                        vs_prev = compare_two_items_for_build(
                            prev_it, detailed, active_build, char.level,
                            damage_types_override=dmg_override,
                        )
                    prev_map[fam_cmp] = detailed
                self.upgrade_popup.show_comparison(
                    detailed, report.slot_comparison, extra_html=extra, vs_prev_comp=vs_prev
                )
            elif from_hotkey and not self._overlay_price_panel_visible():
                self.price_toast_popup.show_eval_preview(report)

            is_unique = detailed.rarity.lower() in ("unique", "único", "unico")
            fam = infer_equipment_slot_family(detailed)
            if is_unique:
                is_unid_unique = bool(
                    detailed.unidentified
                    and (not detailed.name or detailed.name.strip().lower() == (detailed.base_type or "").strip().lower())
                )
                u_sp = SpecialMarketItem(
                    kind="unique",
                    name="" if is_unid_unique else (detailed.name or detailed.base_type),
                    base_type=detailed.base_type,
                    item_class=detailed.item_class,
                    rarity="Unique",
                    unidentified=detailed.unidentified,
                    corrupted=detailed.corrupted,
                )
                self.txt_market_search.setText(
                    f"[Base Única] {detailed.base_type}" if is_unid_unique else (detailed.name or detailed.base_type)
                )
                self._execute_market_search(
                    special_item=u_sp, slot_family=fam, from_hotkey=from_hotkey, append_eval=True
                )
            elif detailed.unidentified:
                self._notify_price_message(
                    f"🔒 {detailed.base_type or detailed.name} está sin identificar. "
                    "Identifícalo primero en PoE 2 antes de tasarlo con F9.",
                    force_floating=(from_hotkey and not self._overlay_price_panel_visible()),
                )
                return
            else:
                self.txt_market_search.setText(f"[Raro] {detailed.name or detailed.base_type}")
                self._execute_market_search(
                    rare_item=detailed, slot_family=fam, from_hotkey=from_hotkey, append_eval=True
                )
            return

        if special_item is not None and special_item.kind == "unique":
            self.txt_market_search.setText(special_item.display_label)
            self._notify_price_message(
                f"🔎 Tasando {special_item.display_label} en Trade2...",
                force_floating=(from_hotkey and not self._overlay_price_panel_visible()),
            )
            self._execute_market_search(
                special_item=special_item, from_hotkey=from_hotkey, append_eval=False
            )
            return

        parsed_simple = parse_poe2_clipboard_item(clip, known_uniques=self.trade_client.uniques_by_lower)
        if parsed_simple:
            tname = parsed_simple.name or parsed_simple.base_type
            self.txt_market_search.setText(tname)
            sp_fb = SpecialMarketItem(
                kind="unique" if parsed_simple.rarity.lower().startswith("uniq") else "currency_or_misc",
                name=parsed_simple.name if parsed_simple.rarity.lower().startswith("uniq") else "",
                base_type=parsed_simple.base_type or tname,
                rarity=parsed_simple.rarity,
                ilvl=parsed_simple.ilvl,
                corrupted=parsed_simple.corrupted,
                unidentified=parsed_simple.unidentified,
            )
            self._notify_price_message(
                f"🔎 Tasando {tname} en Trade2...",
                force_floating=(from_hotkey and not self._overlay_price_panel_visible()),
            )
            self._execute_market_search(
                special_item=sp_fb, from_hotkey=from_hotkey, append_eval=False
            )
            return

        msg = "Pon el cursor sobre cualquier objeto dentro de PoE 2 y pulsa F9."
        if from_hotkey:
            self._notify_price_message(msg, force_floating=True)
        else:
            QMessageBox.information(self, "Evaluar y Tasar Objeto", msg)


    def _render_evaluation_report_in_tab(self, report: ItemEvaluationReport) -> None:
        it = report.item
        if it.rarity.lower().startswith("uniq"):
            self.lbl_eval_item_icon.setPixmap(self.icon_mgr.get_unique_pixmap(it.name or it.base_type, size=44))
        else:
            self.lbl_eval_item_icon.setPixmap(self.icon_mgr.get_unique_pixmap(it.base_type, size=44))
        self.lbl_eval_item_icon.show()

        r_color = "#ff9b4e" if it.rarity.lower().startswith("uniq") else "#fde047"
        if it.name and it.base_type and it.name.strip().lower() != it.base_type.strip().lower():
            title_html = f"{_html(it.name)} — {_html(it.base_type)}"
        else:
            title_html = _html(it.base_type or it.name) + (" (Sin identificar)" if it.unidentified else "")
        lines: list[str] = [
            f"<b style='color:{r_color};font-size:14px;'>{title_html}</b> "
            f"<span style='color:#a8a092;'>[{_html(it.rarity)} • iLvl {it.ilvl or '?'}]</span>"
        ]
        if report.active_fit:
            af = report.active_fit
            sc_col = "#4ade80" if af.score >= 66 else ("#fde047" if af.score >= 48 else "#f87171")
            lines.append(
                f"🎯 <b>Build activa ({_html(af.build_title)}):</b> "
                f"<b style='color:{sc_col};font-size:14px;'>{af.tier} ({af.score}/100)</b>"
            )
            self.prg_eval_score.setValue(af.score)
            self.prg_eval_score.setFormat(f"Afinidad: {af.score}%")
            self.prg_eval_score.show()
            if af.damage_types:
                lines.append(
                    "🎯 <span style='color:#c9bea9;'>Daño buscado por la build:</span> "
                    f"<b style='color:#93c5fd;'>{_html(format_build_damage_types(af.damage_types))}</b>"
                )
            if af.pros:
                lines.append(
                    "<span style='color:#d4ebd0;'>" + "  •  ".join(_html(p) for p in af.pros[:4]) + "</span>"
                )
        else:
            self.prg_eval_score.hide()

        if report.best_alt_fit:
            bf = report.best_alt_fit
            who = f"{bf.character_name} — {bf.build_title}" if bf.character_name else bf.build_title
            lines.append(
                f"<b style='color:#38bdf8;'>💡 Guárdalo para {_html(who)}: {bf.tier} ({bf.score}/100)</b>"
            )

        lines.append(f"<span style='color:#fcd34d;'>{_html(report.market_reason)}</span>")
        affix_badge = format_affix_summary_badge(it)
        if affix_badge:
            lines.append(f"<b style='color:#7dd3fc;'>{_html(affix_badge)}</b>")
        hv_mods = detect_high_value_mods(it) if not it.rarity.lower().startswith("uniq") else []
        if hv_mods:
            lines.append(
                "<b style='color:#fde68a;'>" + "  •  ".join(_html(m) for m in hv_mods) + "</b>"
            )
        if report.slot_comparison is not None:
            sc = report.slot_comparison
            if getattr(sc, "global_alerts", None):
                for ga in sc.global_alerts[:4]:
                    lines.append(f"<b style='color:#fca5a5;'>{_html(ga)}</b>")
            if sc.build_damage_types:
                lines.append(
                    "🎯 <span style='color:#c9bea9;'>Daño buscado (comparación):</span> "
                    f"<b style='color:#93c5fd;'>{_html(format_build_damage_types(sc.build_damage_types))}</b>"
                )
            if sc.reasons:
                col = "#86efac" if sc.is_upgrade else "#fcd34d"
                prefix = "✅ Por qué:" if sc.is_upgrade else "⚠️ Por qué:"
                lines.append(
                    f"<span style='color:{col};'><b>{prefix}</b> "
                    + " ".join(_html(r) for r in sc.reasons[:3])
                    + "</span>"
                )
        self._last_eval_report = report
        self.lbl_eval_report.setText("<br>".join(lines))


    def _market_preferred_attributes(self) -> list[str]:
        """Atributos priorizados por la build activa (o por el override manual de daño)."""
        build = self._get_active_build()
        override = str((self.settings.get("build_damage_override", "") or "")).strip().lower()
        if "spell" in override or "hechiz" in override:
            return ["spell_gems", "spirit", "intelligence", "cast_speed", "crit_bonus"]
        if "minion" in override or "esbirro" in override:
            return ["minion_gems", "spirit", "intelligence"]
        if "melee" in override or "cuerpo" in override:
            return ["melee_gems", "strength", "attack_speed", "crit_bonus"]
        if not build:
            return ["spell_gems", "spirit", "all_attr"]
        try:
            from .item_evaluator import infer_build_archetype
            arch = infer_build_archetype(build)
        except Exception:
            arch = ""
        if arch == "spell_caster":
            return ["spell_gems", "spirit", "intelligence", "cast_speed", "crit_bonus"]
        if arch == "minion_caster":
            return ["minion_gems", "spirit", "intelligence"]
        if arch == "bear_melee_armour":
            return ["melee_gems", "strength", "total_life", "crit_bonus"]
        if arch == "assassin_crit_cold_dagger":
            return ["melee_gems", "crit_bonus", "dexterity", "attack_speed"]
        if arch == "ranged_attack":
            return ["proj_gems", "dexterity", "attack_speed", "crit_bonus"]
        if arch == "monk_quarterstaff":
            return ["melee_gems", "dexterity", "attack_speed", "crit_bonus"]
        return ["all_attr", "spirit", "total_life"]


    def _market_preferred_attributes_label_list(self) -> list[str]:
        """Etiquetas ES legibles de los atributos priorizados (para listas)."""
        labels = {
            "spell_gems": "+Niveles de hechizos",
            "melee_gems": "+Niveles de cuerpo a cuerpo",
            "proj_gems": "+Niveles de proyectiles",
            "minion_gems": "+Niveles de esbirros",
            "spirit": "Spirit",
            "all_attr": "Todos los atributos",
            "strength": "Fuerza",
            "dexterity": "Dexteridad",
            "intelligence": "Inteligencia",
            "total_life": "Vida total",
            "cast_speed": "Velocidad de lanzamiento",
            "attack_speed": "Velocidad de ataque",
            "crit_bonus": "Bonificación de crítico",
        }
        return [labels.get(k, k) for k in self._market_preferred_attributes()]


    def _market_preferred_attributes_label(self) -> str:
        override = str((self.settings.get("build_damage_override", "") or "")).strip()
        attrs = self._market_preferred_attributes()
        label = " · ".join(attrs[:5])
        return (
            f"🎯 Atributos priorizados por la build: <b style='color:#93c5fd;'>{_html(label)}</b>"
            + (f" (override: {_html(override)})" if override else "")
        )


    def _recheck_rare_item_with_custom_mods(
        self,
        item: DetailedItem,
        selected_keys: list[str],
        min_roll_ratio: float,
        min_ilvl: int = 0,
        corrupted_filter: str = "any",
        online_override: str = "",
    ) -> None:
        fam = infer_equipment_slot_family(item)
        self.txt_market_search.setText(f"[Raro · Mods] {item.name or item.base_type}")
        self._execute_market_search(
            rare_item=item,
            slot_family=fam,
            from_hotkey=True,
            append_eval=True,
            selected_stat_keys=selected_keys,
            min_roll_ratio=min_roll_ratio,
            min_ilvl=min_ilvl,
            corrupted_override=corrupted_filter,
            online_override=online_override,
        )


    def _execute_market_search(
        self,
        item_name: str = "",
        base_type_only: str = "",
        rare_item: Optional[DetailedItem] = None,
        attribute_query: str = "",
        slot_family: str = "",
        from_hotkey: bool = False,
        append_eval: bool = False,
        special_item: Optional[SpecialMarketItem] = None,
        max_price_amount: Optional[float] = None,
        max_price_currency: str = "exalted",
        selected_stat_keys: Optional[list[str]] = None,
        min_roll_ratio: Optional[float] = None,
        min_ilvl: int = 0,
        corrupted_override: str = "",
        online_override: str = "",
    ) -> None:
        league = self.cmb_league.currentText() or "Conquerors of Wraeclast"
        online_opt = (online_override or str(self.cmb_online.currentData() or DEFAULT_TRADE_STATUS_OPTION)).strip()
        corrupted_opt = (corrupted_override or str(self.cmb_corrupted.currentData() or "any")).strip()

        if not from_hotkey and hasattr(self, "market_sub_tabs"):
            self.market_sub_tabs.setCurrentIndex(0)
        self.btn_market_search.setEnabled(False)
        self.btn_market_search.setText("⏳ Buscando...")
        if hasattr(self, "btn_item_name_search"):
            self.btn_item_name_search.setEnabled(False)
        target_lbl = (
            special_item.display_label
            if special_item is not None
            else (attribute_query or (rare_item.base_type if rare_item else (item_name or base_type_only)))
        )
        self.last_market_query = attribute_query or (
            ", ".join(self._market_preferred_attributes()[:6]) if rare_item is not None else ""
        ) or target_lbl
        if hasattr(self, "btn_copy_market_query"):
            self.btn_copy_market_query.setEnabled(bool(self.last_market_query))
        self.statusBar().showMessage(f"Consultando PoE 2 Trade para '{target_lbl}' ({league})...")

        bridge = MarketSearchBridge(self)
        bridge.finished.connect(self._on_market_search_done)
        bridge.failed.connect(self._on_market_search_failed)
        bridge.finished.connect(lambda *_: self._cleanup_bridge(bridge))
        bridge.failed.connect(lambda *_: self._cleanup_bridge(bridge))
        self._active_bridges.append(bridge)

        def task() -> None:
            try:
                if special_item is not None:
                    try:
                        res = self.trade_client.search_special_item_market(
                            special=special_item,
                            league=league,
                            online_option=online_opt,
                            corrupted_filter=corrupted_opt,
                            allow_instant_cache=False,
                        )
                    except Exception:
                        res = self.trade_client.search_special_item_market(
                            special=special_item,
                            league=league,
                            online_option=online_opt,
                            corrupted_filter=corrupted_opt,
                            allow_instant_cache=True,
                        )
                elif attribute_query:
                    # El mercado de PoE busca por atributos, no por nombre/base del objeto.
                    res = self.trade_client.search_by_attributes(
                        query_text=attribute_query,
                        league=league,
                        online_option=online_opt,
                        rarity_option="any",
                        slot_family=slot_family,
                        max_price_amount=max_price_amount,
                        max_price_currency=max_price_currency,
                    )
                elif rare_item is not None:
                    res = self.trade_client.search_rare_item_market(
                        item=rare_item,
                        league=league,
                        online_option=online_opt,
                        preferred_attributes=self._market_preferred_attributes(),
                        slot_family=infer_equipment_slot_family(rare_item),
                        selected_stat_keys=selected_stat_keys,
                        min_roll_ratio=min_roll_ratio,
                        min_ilvl=min_ilvl,
                        corrupted_filter=corrupted_opt,
                    )
                elif item_name or base_type_only:
                    # Botones de únicos (Paperdoll, Overlay, Chuleta de jefes)
                    sp_u = SpecialMarketItem(
                        kind="unique",
                        name=item_name,
                        base_type=base_type_only,
                        rarity="Unique",
                        unidentified=bool(base_type_only and not item_name),
                    )
                    try:
                        res = self.trade_client.search_special_item_market(
                            special=sp_u,
                            league=league,
                            online_option=online_opt,
                            corrupted_filter=corrupted_opt,
                            allow_instant_cache=False,
                        )
                    except Exception:
                        res = self.trade_client.search_special_item_market(
                            special=sp_u,
                            league=league,
                            online_option=online_opt,
                            corrupted_filter=corrupted_opt,
                            allow_instant_cache=True,
                        )
                else:
                    raise ValueError("Escribe al menos un atributo válido (ej.: spirit>=20 spell_gems>=2 all_attr>=10).")
                if not self._shutting_down:
                    bridge.finished.emit(res, from_hotkey, append_eval)
            except Exception as e:
                if not self._shutting_down:
                    bridge.failed.emit(str(e), from_hotkey)

        threading.Thread(target=task, daemon=True).start()


    def _on_market_search_done(
        self, res: TradeSearchResult, from_hotkey: bool, append_eval: bool
    ) -> None:
        self.btn_market_search.setEnabled(True)
        self.btn_market_search.setText("🔍 Buscar por Atributos")
        if hasattr(self, "btn_item_name_search"):
            self.btn_item_name_search.setEnabled(True)
        self.last_trade_result = res
        self.btn_open_trade_web.setEnabled(bool(res.trade_url))
        self._update_currency_converter()

        self.lbl_sum_min.setText(res.min_price_label)
        self.lbl_sum_median.setText(res.median_price_label)
        self.lbl_sum_total.setText(f"{res.total_found:,} listados")

        banner_parts: list[str] = []
        # Atributos priorizados por build/override en el mercado por atributos.
        banner_parts.append(self._market_preferred_attributes_label())
        # Contexto de evaluación (daño buscado / por qué) también en Mercado.
        rep = getattr(self, "_last_eval_report", None)
        if append_eval and rep is not None:
            af = getattr(rep, "active_fit", None)
            if af is not None and getattr(af, "damage_types", None):
                banner_parts.append(
                    "🎯 Daño buscado por la build: <b style='color:#93c5fd;'>"
                    + _html(format_build_damage_types(af.damage_types))
                    + "</b>"
                )
            sc = getattr(rep, "slot_comparison", None)
            if sc is not None and getattr(sc, "reasons", None):
                col = '#86efac' if sc.is_upgrade else '#fcd34d'
                prefix = '✅' if sc.is_upgrade else '⚠️'
                banner_parts.append(
                    f"<span style='color:{col};'><b>{prefix} Por qué:</b> "
                    + _html(' '.join(sc.reasons[:3]))
                    + "</span>"
                )
        if res.exchange_rate_note:
            banner_parts.append(f"<span style='color:#d4c9b4;'>{_html(res.exchange_rate_note)}</span>")
        if res.applied_filters_summary:
            banner_parts.append(
                f"<span style='color:#93c5fd;'>🔎 Filtros: {_html(res.applied_filters_summary)}</span>"
            )
        if res.price_fixer_warning:
            banner_parts.append(f"<b style='color:#ff7b7b;'>{_html(res.price_fixer_warning)}</b>")
        if banner_parts:
            self.lbl_fixer_and_rates.setText("<br>".join(banner_parts))
            self.lbl_fixer_and_rates.show()
        else:
            self.lbl_fixer_and_rates.hide()

        self.tbl_market.setRowCount(len(res.listings))
        for r, item in enumerate(res.listings):
            if item.icon_url:
                self.icon_mgr.register_trade_item_icon(item.name or res.item_query, item.icon_url)
            status_tags = []
            if item.is_price_fix_suspect:
                status_tags.append("⚠️ Price-Fix")
            status_tags.append("CORRUPTO" if item.corrupted else "Limpio")
            if item.unidentified:
                status_tags.append("Sin Ident.")

            equiv_txt = f"~{item.equiv_exalted} Ex" if item.equiv_exalted > 0 else "-"
            mods_preview = " | ".join((item.implicit_mods + item.explicit_mods)[:3])
            cells = [
                item.price_label,
                equiv_txt,
                item.name or res.item_query,
                item.type_line,
                str(item.ilvl) if item.ilvl else "-",
                ", ".join(status_tags),
                item.indexed_ago,
                mods_preview,
            ]
            for c, val in enumerate(cells):
                tw = QTableWidgetItem(val)
                if c == 2:
                    pm_it = self.icon_mgr.get_unique_pixmap(
                        item.name or res.item_query, size=24, direct_url=item.icon_url
                    )
                    tw.setIcon(QIcon(pm_it))
                if item.is_price_fix_suspect:
                    tw.setForeground(QColor("#ff7b7b"))
                elif c == 0:
                    tw.setForeground(QColor("#fde047"))
                elif c == 5 and item.corrupted:
                    tw.setForeground(QColor("#f87171"))
                self.tbl_market.setItem(r, c, tw)

        if res.listings:
            self.tbl_market.selectRow(0)
        else:
            self.lbl_item_mods_detail.setText("No se encontraron unidades en venta con los filtros actuales.")

        self.statusBar().showMessage(
            f"✅ {res.item_query} → Real: {res.median_price_label} | Mín: {res.min_price_label} ({res.total_found} en venta)"
        )
        if (
            from_hotkey
            and bool(self.settings.get("auto_log_f9_loot_to_session", False))
            and float(getattr(res, "estimated_exalted", 0.0) or 0.0) > 0
            and hasattr(self, "_record_f9_loot_drop")
        ):
            stack_n = max(1, int(getattr(res, "stack_size", 1) or 1))
            sig = (res.item_query, stack_n)
            now_m = time.monotonic()
            last_sig, last_ts = getattr(self, "_last_f9_auto_loot", (None, 0.0))
            if sig != last_sig or (now_m - last_ts) >= 5.0:
                self._last_f9_auto_loot = (sig, now_m)
                lbl_l = f"{res.item_query}" + (f" (×{stack_n})" if stack_n > 1 else "")
                self._record_f9_loot_drop(lbl_l, round(float(res.estimated_exalted) * stack_n, 2))
        self._notify_price_result(res, append_eval=append_eval, from_hotkey=from_hotkey)


    def _on_market_search_failed(self, err: str, from_hotkey: bool) -> None:
        self.btn_market_search.setEnabled(True)
        self.btn_market_search.setText("🔍 Buscar por Atributos")
        if hasattr(self, "btn_item_name_search"):
            self.btn_item_name_search.setEnabled(True)
        self.statusBar().showMessage(f"❌ Error en búsqueda de mercado: {err}")
        if from_hotkey:
            self._notify_price_message(err, force_floating=True)
        else:
            QMessageBox.warning(self, "Error en PoE 2 Trade API", err)


    def _on_market_row_selected(self) -> None:
        if not self.last_trade_result:
            return
        row = self.tbl_market.currentRow()
        if 0 <= row < len(self.last_trade_result.listings):
            it = self.last_trade_result.listings[row]
            fix_badge = (
                "<span style='background:#4c1d1d;color:#ff9b9b;border:1px solid #b91c1c;"
                "border-radius:4px;padding:1px 6px;font-size:10px;font-weight:700;'>⚠️ PRICE-FIX</span> "
                if it.is_price_fix_suspect
                else ""
            )
            cor_badge = (
                "<span style='background:#451212;color:#fca5a5;border:1px solid #ef4444;"
                "border-radius:4px;padding:1px 6px;font-size:10px;font-weight:700;'>CORRUPTO</span>"
                if it.corrupted
                else "<span style='background:#102b1c;color:#86efac;border:1px solid #22c55e;"
                "border-radius:4px;padding:1px 6px;font-size:10px;font-weight:700;'>Limpio</span>"
            )
            imp_html = "".join(
                f"<div style='color:#88b8ff;margin:2px 0;'>◆ {_html(m)}</div>" for m in it.implicit_mods
            )
            exp_html = "".join(
                f"<div style='color:#e5e7eb;margin:2px 0;'>• {_html(m)}</div>" for m in it.explicit_mods
            )
            sep = "<hr style='border:none;border-top:1px solid #3c3020;margin:7px 0;'>"
            body = ""
            if imp_html:
                body += f"<div style='font-size:10px;color:#93c5fd;font-weight:700;margin-bottom:2px;'>IMPLÍCITOS</div>{imp_html}{sep}"
            if exp_html:
                body += f"<div style='font-size:10px;color:#d6c7ab;font-weight:700;margin-bottom:2px;'>MODIFICADORES</div>{exp_html}"
            if not body:
                body = "<i style='color:#9ca3af;'>Sin modificadores explícitos</i>"

            ilvl_txt = f" · iLvl <b>{it.ilvl}</b>" if it.ilvl else ""
            card_html = (
                f"<div style='text-align:center;background:#1d1712;border:1px solid #7d5e2f;"
                f"border-radius:7px;padding:7px 8px;margin-bottom:6px;'>"
                f"<div style='color:#ffad66;font-size:14px;font-weight:800;'>{_html(it.name or self.last_trade_result.item_query)}</div>"
                f"<div style='color:#bfb5a4;font-size:11px;'>{_html(it.type_line)}{ilvl_txt}</div>"
                f"</div>"
                f"<div style='margin:4px 0 6px 0;'>{cor_badge} {fix_badge}</div>"
                f"<div style='background:#151822;border:1px solid #32394a;border-radius:6px;padding:5px 8px;margin-bottom:6px;'>"
                f"<span style='color:#9ca3af;font-size:11px;'>Precio:</span> "
                f"<b style='color:#fde047;font-size:14px;'>{_html(it.price_label)}</b> "
                f"<span style='color:#86efac;font-size:11px;'>(~{it.equiv_exalted} Ex)</span>"
                f"</div>"
                f"{body}"
                f"{sep}"
                f"<div style='color:#9ca3af;font-size:11px;'>Vendedor: <b style='color:#e5e0d5;'>{_html(it.seller_account)}</b><br>"
                f"Publicado: {_html(it.indexed_ago)}</div>"
            )
            self.lbl_item_mods_detail.setText(card_html)


    def _copy_last_market_query(self) -> None:
        q = (self.last_market_query or "").strip()
        if not q:
            return
        QApplication.clipboard().setText(q)
        self.statusBar().showMessage(f"📋 Query copiada: {q[:90]}", 6000)


    def _suggested_market_query_for_item(self, item: DetailedItem) -> str:
        # Preferimos atributos explícitos del objeto; si no hay, caemos a los de la build.
        attrs = self._market_preferred_attributes()[:6]
        parts: list[str] = []
        sx = getattr(item, "stats_extracted", {}) or {}
        mapping = [
            ("spirit", "spirit"),
            ("life", "life"),
            ("strength", "strength"),
            ("dexterity", "dexterity"),
            ("intelligence", "intelligence"),
            ("all_attr", "all_attr"),
            ("spell_gem_levels", "spell_gems"),
            ("melee_gem_levels", "melee_gems"),
            ("proj_gem_levels", "proj_gems"),
            ("minion_gem_levels", "minion_gems"),
            ("crit_bonus", "crit_bonus"),
            ("attack_speed", "attack_speed"),
            ("cast_speed", "cast_speed"),
            ("move_speed", "move_speed"),
            ("total_ele_res", "ele_res"),
            ("chaos_res", "chaos_res"),
            ("mana", "mana"),
        ]
        for key, alias in mapping:
            val = float(sx.get(key, 0.0) or 0.0)
            if val <= 0:
                continue
            thr = int(val * 0.7) if val >= 10 else int(val)
            if thr <= 0:
                continue
            parts.append(f"{alias}>={thr}")
            if len(parts) >= 5:
                break
        if not parts:
            parts = [f"{a}>=1" for a in attrs[:4]] or ["total_life>=40"]
        seen=set(); out=[]
        for part in parts:
            k=part.split(">=")[0]
            if k in seen:
                continue
            seen.add(k); out.append(part)
        return " ".join(out[:6])


    def _copy_upgrade_market_query(self, item: DetailedItem) -> None:
        q = self._suggested_market_query_for_item(item)
        self.last_market_query = q
        self.txt_market_search.setText(q)
        QApplication.clipboard().setText(q)
        self.statusBar().showMessage(f"Búsqueda de mejora copiada: {q}", 7000)


    def _search_upgrade_market_from_popup(self, item: DetailedItem) -> None:
        q = self._suggested_market_query_for_item(item)
        self.last_market_query = q
        self.txt_market_search.setText(q)
        fam = infer_equipment_slot_family(item)
        self._execute_market_search(attribute_query=q, slot_family=fam, from_hotkey=False, append_eval=True)


    def _open_last_trade_url(self) -> None:
        if self.last_trade_result and self.last_trade_result.trade_url:
            open_safe_url(self.last_trade_result.trade_url)


    def _run_global_build_search(self) -> None:
        """Búsqueda global local en la build activa (gemas, nodos, equipo, notas)."""
        q = (getattr(self, "txt_global_search", None).text().strip().lower() if hasattr(self, "txt_global_search") else "")
        if not q:
            return
        build = self._get_active_build()
        if not build:
            self.statusBar().showMessage("No hay build activa para buscar.", 5000)
            return
        hits: list[str] = []
        def add(kind: str, where: str, text: str) -> None:
            t = str(text or "").strip()
            if t and q in t.lower():
                hits.append(f"[{kind}] {where}: {t[:140]}")

        for field in ("combo_rotation", "quest_choices", "ascendancy_order", "key_mechanics"):
            for v in getattr(build, field, []) or []:
                add(field, "Build", v)
        for st in build.stages:
            for sg in st.skills:
                add("gema", st.name, sg.main_skill)
                for sup in sg.supports:
                    add("soporte", f"{st.name} / {sg.main_skill}", sup)
                add("nota-gema", f"{st.name} / {sg.main_skill}", sg.notes)
            for ln in st.passives:
                add("pasiva", st.name, ln)
            for g in st.gear_notes:
                add("equipo", st.name, g)
            for u in st.unique_items:
                add("único", st.name, u)
            add("nota", st.name, st.gameplay_notes)

        if not hits:
            QMessageBox.information(self, "Buscar en build", f"No encontré '{q}' en la build activa.")
            return
        # Mostrar top resultados y saltar a la pestaña más relevante.
        text = "\n".join(hits[:40])
        if len(hits) > 40:
            text += f"\n... ({len(hits)-40} más)"
        box = QMessageBox(self)
        box.setWindowTitle(f"Resultados en build ({min(len(hits),40)}/{len(hits)})")
        box.setText(f"Encontré {len(hits)} coincidencia(s) para: {q}")
        box.setDetailedText(text)
        box.exec()
        # Navegación heurística.
        first = hits[0].lower()
        if "[gema]" in first or "[soporte]" in first:
            self.guide_tabs.setCurrentIndex(1)
        elif "[pasiva]" in first:
            self.guide_tabs.setCurrentIndex(0); self.tabs.setCurrentIndex(TAB_GUIDE)
        elif "[equipo]" in first or "[único]" in first:
            self.guide_tabs.setCurrentIndex(2)
        elif "[nota]" in first:
            self.guide_tabs.setCurrentIndex(5)


    def _cleanup_bridge(self, bridge: QObject) -> None:
        if bridge in self._active_bridges:
            self._active_bridges.remove(bridge)
        bridge.deleteLater()


    def _on_inventory_scan_mode_toggled(self, checked: bool) -> None:
        if checked:
            confirm = QMessageBox.question(
                self,
                "Modo lote inventario",
                "Mientras esté activo, Ctrl+C/F10 en PoE 2 GUARDARÁ objetos en el inventario escaneado (no evaluará como drop).\n\n"
                "Flujo: activa -> abre inventario -> pasa el ratón y pulsa F10/Ctrl+C por cada objeto -> desactiva -> usa F9 para comparar drops.\n\n¿Activar modo lote inventario?",
            )
            if confirm != QMessageBox.StandardButton.Yes:
                self.chk_inventory_scan_mode.blockSignals(True)
                self.chk_inventory_scan_mode.setChecked(False)
                self.chk_inventory_scan_mode.blockSignals(False)
                return
        if checked and self._equip_scan_mode:
            self._equip_scan_mode = False
            if hasattr(self, "character_hub"):
                self.character_hub.set_equip_scan_active(False)
        self.settings["inventory_scan_mode"] = bool(checked)
        save_settings(self.settings)
        self._update_inventory_scan_label()
        self._sync_inventory_scan_overlay_state()
        if checked:
            self.statusBar().showMessage(
                "📦 Modo inventario activo: F10/Ctrl+C guardan objetos. Desactívalo antes de evaluar drops con F9.",
                10000,
            )
        else:
            self.statusBar().showMessage("Modo lote inventario desactivado. F9 vuelve a evaluar drops normalmente.", 5000)


    def _update_inventory_scan_label(self) -> None:
        char = self._get_active_char() if hasattr(self, "characters") else None
        items = list(getattr(char, "inventory_items", []) or []) if char else []
        n = len(items)
        if hasattr(self, "lbl_inventory_scan_count"):
            self.lbl_inventory_scan_count.setText(f"📦 Inventario escaneado: {n} objeto(s) (guardado por personaje)")
        if hasattr(self, "inv_panel"):
            show_inv = bool(self.settings.get("inventory_scan_mode", False)) or n > 0
            self.inv_panel.setVisible(show_inv)
        self._refresh_inventory_scan_table(char)


    def _refresh_inventory_scan_table(self, char: Optional[CharacterState] = None) -> None:
        if not hasattr(self, "tbl_inventory_scan"):
            return
        char = char or self._get_active_char()
        items = list(getattr(char, "inventory_items", []) or [])
        slot_filter = ""
        if hasattr(self, "cmb_inventory_slot_filter"):
            slot_filter = str(self.cmb_inventory_slot_filter.currentData() or "")
        if slot_filter:
            items = [x for x in items if str(x.get("slot_family") or "") == slot_filter]

        # resumen: mejor por ranura (según score guardado)
        best_by_slot: dict[str, dict] = {}
        for x in list(getattr(char, "inventory_items", []) or []):
            fam = str(x.get("slot_family") or "")
            if not fam:
                continue
            if fam not in best_by_slot or float(x.get("score", 0.0) or 0.0) > float(best_by_slot[fam].get("score", 0.0) or 0.0):
                best_by_slot[fam] = x
        if hasattr(self, "lbl_inventory_summary"):
            parts = []
            for fam, lbl in EQUIPMENT_SLOT_LABELS.items():
                b = best_by_slot.get(fam)
                if b:
                    nm = str(b.get("name") or b.get("base_type") or "?")
                    parts.append(f"{lbl}: {nm} ({float(b.get('score',0.0) or 0.0):.0f})")
            self.lbl_inventory_summary.setText(("Mejor por ranura: " + " · ".join(parts[:6]) + (" · ..." if len(parts) > 6 else "")) if parts else "Sin inventario escaneado aún.")

        self.tbl_inventory_scan.setRowCount(len(items))
        for row, entry in enumerate(items):
            slot = str(entry.get("slot_label") or entry.get("slot_family") or "?")
            name = str(entry.get("name") or entry.get("base_type") or "?")
            base = str(entry.get("base_type") or "")
            score = float(entry.get("score", 0.0) or 0.0)
            dps = float(entry.get("total_dps", 0.0) or 0.0)
            armour = float(entry.get("armour", 0.0) or 0.0)
            ev = float(entry.get("evasion", 0.0) or 0.0)
            es = float(entry.get("energy_shield", 0.0) or 0.0)
            if dps > 0:
                stat = f"DPS {dps:.1f}"
            else:
                parts = []
                if armour: parts.append(f"A{int(armour)}")
                if ev: parts.append(f"E{int(ev)}")
                if es: parts.append(f"ES{int(es)}")
                stat = "/".join(parts) or "-"
            fp = str(entry.get("fingerprint") or "")
            vals = [slot, name, base, f"{score:.1f}", stat, fp[:10]]
            for col, val in enumerate(vals):
                it = QTableWidgetItem(val)
                if col == 5:
                    it.setData(Qt.ItemDataRole.UserRole, fp)
                self.tbl_inventory_scan.setItem(row, col, it)
        self.tbl_inventory_scan.resizeRowsToContents()


    def _selected_inventory_fingerprint(self) -> str:
        if not hasattr(self, "tbl_inventory_scan"):
            return ""
        row = self.tbl_inventory_scan.currentRow()
        if row < 0:
            return ""
        it = self.tbl_inventory_scan.item(row, 5)
        if it is None:
            return ""
        return str(it.data(Qt.ItemDataRole.UserRole) or it.text() or "")


    def _delete_selected_inventory_item(self) -> None:
        char = self._get_active_char()
        fp = self._selected_inventory_fingerprint()
        if not fp:
            return
        before = len(char.inventory_items)
        char.inventory_items = [x for x in char.inventory_items if str(x.get("fingerprint") or "") != fp]
        if len(char.inventory_items) == before:
            return
        save_characters(self.characters)
        self._update_inventory_scan_label()
        self._sync_inventory_scan_overlay_state()
        self.statusBar().showMessage("🗑️ Objeto eliminado del inventario escaneado.", 4000)


    def _show_selected_inventory_item_details(self, *_args) -> None:
        char = self._get_active_char()
        fp = self._selected_inventory_fingerprint()
        if not fp:
            return
        entry = next((x for x in char.inventory_items if str(x.get("fingerprint") or "") == fp), None)
        if not entry:
            return
        name = str(entry.get("name") or entry.get("base_type") or "Objeto")
        base = str(entry.get("base_type") or "")
        slot = str(entry.get("slot_label") or entry.get("slot_family") or "?")
        score = float(entry.get("score", 0.0) or 0.0)
        lines = [f"Ranura: {slot}", f"Score guardado: {score:.2f}", ""]
        stats = entry.get("stats") or {}
        if isinstance(stats, dict) and stats:
            for k, v in list(stats.items())[:14]:
                lines.append(f"- {k}: {v}")
        else:
            lines.append("(Sin stats detalladas guardadas; vuelve a escanear el objeto para más detalle.)")
        QMessageBox.information(self, f"{name} ({base})", "\n".join(lines))


    def _set_selected_inventory_as_equipped(self) -> None:
        char = self._get_active_char()
        fp = self._selected_inventory_fingerprint()
        if not fp:
            return
        entry = next((x for x in char.inventory_items if str(x.get("fingerprint") or "") == fp), None)
        if not entry:
            return
        item = detailed_item_from_serialized(entry)
        score_val = float(entry.get("score", 50.0) or 50.0)
        slot_lbl = equip_item_in_character_slot(char, item, score_val)
        if not slot_lbl:
            self.statusBar().showMessage("No se pudo fijar ese objeto como equipado.", 4000)
            return
        save_characters(self.characters)
        self._refresh_equipped_gear_summary_bar(char)
        self._update_inventory_scan_label()
        self.statusBar().showMessage(f"✅ Fijado como equipado desde inventario: {item.name or item.base_type} ({slot_lbl})", 6000)


    def _clear_scanned_inventory(self) -> None:
        char = self._get_active_char()
        if not char.inventory_items:
            self.statusBar().showMessage("No hay inventario escaneado que limpiar.", 4000)
            return
        if QMessageBox.question(self, "Limpiar inventario escaneado", "¿Eliminar todos los objetos escaneados de este personaje?") != QMessageBox.StandardButton.Yes:
            return
        char.inventory_items = []
        save_characters(self.characters)
        self._update_inventory_scan_label()
        self.statusBar().showMessage("🧹 Inventario escaneado limpiado.", 5000)


    def _add_item_to_scanned_inventory(self, detailed: DetailedItem, score_val: float) -> tuple[str, bool]:
        """Guarda/actualiza un item en inventario escaneado. Devuelve (slot_label, was_new)."""
        char = self._get_active_char()
        family = infer_equipment_slot_family(detailed)
        if not family:
            return ("", False)
        entry = serialize_equipped_item(detailed, score_val)
        entry["slot_family"] = family
        entry["slot_label"] = EQUIPMENT_SLOT_LABELS.get(family, family)
        fp = str(entry.get("fingerprint") or "")
        # Reemplazar si ya existe el mismo objeto; si no, añadir.
        was_new = True
        for i, existing in enumerate(char.inventory_items):
            if isinstance(existing, dict) and str(existing.get("fingerprint") or "") == fp and fp:
                char.inventory_items[i] = entry
                was_new = False
                break
        if was_new:
            char.inventory_items.append(entry)
            # Límite de seguridad
            if len(char.inventory_items) > 300:
                char.inventory_items = char.inventory_items[-300:]
        save_characters(self.characters)
        self._update_inventory_scan_label()
        self._sync_inventory_scan_overlay_state()
        return (str(entry.get("slot_label") or family), was_new)
