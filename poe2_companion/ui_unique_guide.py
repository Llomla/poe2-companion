"""Widget reutilizable: Guía de Obtención y Probabilidades de Únicos (para la pestaña Mercado)."""
from __future__ import annotations

import threading
from html import escape as _esc
from typing import Any, Callable, Optional

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from .ui_text_utils import _clear_layout
from .uniques_db import build_unique_hunting_guide, get_unique_db


class UniqueHuntingGuideWidget(QWidget):
    """Sub-pestaña '🎯 Guía de Únicos' integrada dentro de Mercado (F9)."""

    def __init__(
        self,
        get_active_build: Optional[Callable[[], Any]] = None,
        get_active_char: Optional[Callable[[], Any]] = None,
        icon_mgr: Optional[Any] = None,
        on_search_unique: Optional[Callable[[str], None]] = None,
        on_add_watchlist: Optional[Callable[[str], Any]] = None,
        is_in_watchlist: Optional[Callable[[str], bool]] = None,
        on_open_watchlist_for_item: Optional[Callable[[str], None]] = None,
        get_unique_price_ex: Optional[Callable[[str], Optional[float]]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.get_active_build = get_active_build
        self.get_active_char = get_active_char
        self.icon_mgr = icon_mgr
        self.on_search_unique = on_search_unique
        self.on_add_watchlist = on_add_watchlist
        self.is_in_watchlist = is_in_watchlist
        self.on_open_watchlist_for_item = on_open_watchlist_for_item
        self.get_unique_price_ex = get_unique_price_ex
        self._current_hunt_unique_name: str = ""
        self._hunt_lookup_busy: bool = False
        self._build_ui()

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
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

        self.refresh_lists()

    def _on_hunt_list_selection_changed(
        self, cur: Optional[QListWidgetItem], _prev: Optional[QListWidgetItem] = None
    ) -> None:
        if cur is None:
            return
        uname = str(cur.data(Qt.ItemDataRole.UserRole) or "").strip()
        if uname:
            self._render_unique_hunting_detail(uname)

    def refresh_lists(self) -> None:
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
        """Refresca las listas y muestra la ficha del único solicitado."""
        self.refresh_lists()
        if unique_name and unique_name.strip():
            self._render_unique_hunting_detail(unique_name.strip())

    def _lookup_unique_online_for_hunt(self, unique_name: str) -> None:
        if self._hunt_lookup_busy:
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

    def _apply_watchlist_btn_style(self, btn: QPushButton, in_wl: bool) -> None:
        if in_wl:
            btn.setText("✅ En Watchlist (Fijar tope)")
            btn.setStyleSheet(
                "QPushButton { background:#0f261b; color:#86efac; border:1px solid #34d399; "
                "border-radius:6px; padding:5px 10px; font-weight:700; }"
                "QPushButton:hover { background:#163827; }"
            )
            btn.setToolTip("Este único ya está en tu Watchlist. Haz clic para ir a Mercado y fijar su tope de alerta.")
        else:
            btn.setText("📌 Vigilar precio")
            btn.setStyleSheet(
                "QPushButton { background:#1f2332; color:#e2e8f0; border:1px solid #64748b; "
                "border-radius:6px; padding:5px 10px; font-weight:700; }"
                "QPushButton:hover { background:#2a3044; border-color:#f59e0b; color:#fde68a; }"
            )
            btn.setToolTip("Agrega este único a tu Watchlist automática en Mercado → Tasador && Watchlist.")

    def _handle_watchlist_click(self, unique_name: str) -> None:
        already = bool(self.is_in_watchlist(unique_name)) if self.is_in_watchlist is not None else False
        if already and self.on_open_watchlist_for_item is not None:
            self.on_open_watchlist_for_item(unique_name)
            return
        if self.on_add_watchlist is None:
            return
        res = self.on_add_watchlist(unique_name)
        if isinstance(res, tuple) and len(res) >= 2:
            ok, msg = bool(res[0]), str(res[1])
        else:
            ok, msg = True, "Añadido a la Watchlist."
        btn = getattr(self, "_btn_hunt_wl", None)
        lbl = getattr(self, "_lbl_hunt_wl_status", None)
        if ok:
            if btn is not None:
                self._apply_watchlist_btn_style(btn, True)
            if lbl is not None:
                lbl.setStyleSheet("color:#86efac; font-size:11px; font-weight:700;")
                lbl.setText(f"✅ {msg} Haz clic de nuevo para fijar el tope de precio.")
                lbl.show()
        else:
            if lbl is not None:
                lbl.setStyleSheet("color:#fca5a5; font-size:11px; font-weight:700;")
                lbl.setText(f"⚠️ {msg}")
                lbl.show()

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
        hl_outer = QVBoxLayout(hdr_card)
        hl_outer.setContentsMargins(14, 12, 14, 12)
        hl_outer.setSpacing(6)

        hl = QHBoxLayout()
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
        lbl_meta = QLabel(
            f"<span style='color:#cbc2b2;font-size:11.5px;'>{' · '.join(meta_parts) or 'Sin base registrada'}</span>"
        )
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
                "QPushButton { background:#2a2013; color:#ffd98a; border:1px solid #c89b3c; "
                "border-radius:6px; padding:5px 10px; font-weight:700; }"
                "QPushButton:hover { background:#3a2d1b; }"
            )
            btn_mkt.clicked.connect(lambda _=False, n=g["name"]: self.on_search_unique(n))
            btn_col.addWidget(btn_mkt)
        self._btn_hunt_wl: Optional[QPushButton] = None
        if self.on_add_watchlist is not None:
            in_wl = bool(self.is_in_watchlist(g["name"])) if self.is_in_watchlist is not None else False
            btn_wl = QPushButton()
            self._apply_watchlist_btn_style(btn_wl, in_wl)
            btn_wl.clicked.connect(lambda _=False, n=g["name"]: self._handle_watchlist_click(n))
            self._btn_hunt_wl = btn_wl
            btn_col.addWidget(btn_wl)
        if not g["found"]:
            btn_onl = QPushButton("🔄 Consultar poe2db online")
            btn_onl.clicked.connect(lambda _=False, n=g["name"]: self._lookup_unique_online_for_hunt(n))
            btn_col.addWidget(btn_onl)
        hl.addLayout(btn_col)
        hl_outer.addLayout(hl)

        self._lbl_hunt_wl_status = QLabel("")
        self._lbl_hunt_wl_status.setWordWrap(True)
        self._lbl_hunt_wl_status.hide()
        hl_outer.addWidget(self._lbl_hunt_wl_status)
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
            ln = QLabel(f"• {note}")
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
                lsm = QLabel(f"• {sm}")
                lsm.setWordWrap(True)
                lsm.setStyleSheet("color:#d6cfc2; font-size:11px;")
                ll2.addWidget(lsm)
        self._hunt_detail_lay.addWidget(loc_card)
        self._hunt_detail_lay.addStretch(1)
