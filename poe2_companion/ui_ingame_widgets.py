"""
Widgets UI de comodidad in-game para PoE 2 Companion (tema ARPG Dark-Gold):
- CommandPaletteDialog (Ctrl+K): buscador universal de nodos, únicos, gemas, zonas, pestañas y comandos.
- WaystoneAlertPopup: tarjeta flotante de riesgo/recompensa al apuntar una Waystone (F9 / Ctrl+C).
- PhaseToastPopup: notificación discreta sin robar foco para cambios de fase, bonos de zona y equipo rezagado.
- TradeQueueWidget: cola de compradores con alijo/posición y respuestas /whisper en 1 clic.
- RegexBuilderWidget: generador visual de Regex para Waystones, vendedores y build activa.
- Poe2CheatsheetWidget: Instill/Emociones Destiladas, Trials (Sekhemas & Chaos) y Jefes Pinnacle.
"""
from __future__ import annotations

from html import escape as _esc
from typing import Any, Callable, Optional

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QCursor, QGuiApplication, QMouseEvent
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .ui_text_utils import _clear_layout
from .ingame_tools import (
    ATLAS_STRATEGY_PRESETS,
    DISTILLED_EMOTIONS_GUIDE,
    PINNACLE_BOSS_GUIDE,
    REGEX_PRESETS,
    TRIAL_CHAOS_GUIDE,
    TRIAL_SEKHEMAS_GUIDE,
    VENDOR_FILTERS,
    WAYSTONE_AVOID_MODS,
    PaletteEntry,
    WaystoneCheckReport,
    build_poe2_regex,
    search_instill_recipes,
    search_universal_palette,
)
from .models import BuildGuide, BuildStage
from .uniques_db import get_unique_db


# ==============================================================================
# 1. PALETA DE COMANDOS / BUSCADOR UNIVERSAL (Ctrl+K)
# ==============================================================================
class CommandPaletteDialog(QDialog):
    def __init__(
        self,
        parent: Optional[QWidget],
        build: Optional[BuildGuide],
        tree_graph: Optional[Any],
        on_execute: Callable[[PaletteEntry], None],
    ) -> None:
        super().__init__(parent)
        self._build = build
        self._tree_graph = tree_graph
        self._on_execute = on_execute
        self._entries: list[PaletteEntry] = []

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Dialog
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.resize(650, 460)
        self._build_ui()
        self._refresh_results("")

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        card = QFrame(self)
        card.setObjectName("PaletteRoot")
        card.setStyleSheet(
            """
            QFrame#PaletteRoot {
                background-color: #10111a;
                border: 1.5px solid #d49b3c;
                border-radius: 12px;
            }
            QLineEdit#PaletteInput {
                background-color: #171925;
                color: #fff6e0;
                border: 1px solid #6b5225;
                border-radius: 8px;
                padding: 9px 12px;
                font-size: 14px;
                font-weight: 600;
            }
            QListWidget#PaletteList {
                background-color: transparent;
                border: none;
                outline: none;
                color: #ece5d8;
                font-size: 12.5px;
            }
            QListWidget#PaletteList::item {
                padding: 7px 10px;
                border-radius: 7px;
                margin-bottom: 2px;
            }
            QListWidget#PaletteList::item:selected {
                background-color: #2f2414;
                color: #ffd98a;
                border: 1px solid #b88a3e;
            }
            """
        )
        outer.addWidget(card)

        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 10)
        lay.setSpacing(8)

        hdr = QHBoxLayout()
        lbl = QLabel("<b style='color:#ffd98a;font-size:13px;'>🔎 Buscador Universal PoE 2</b>")
        hdr.addWidget(lbl, 1)
        hint = QLabel("<span style='color:#9c9488;font-size:11px;'>↑/↓ Elegir · Enter Abrir · Esc Cerrar</span>")
        hdr.addWidget(hint)
        lay.addLayout(hdr)

        self.txt_query = QLineEdit()
        self.txt_query.setObjectName("PaletteInput")
        self.txt_query.setPlaceholderText(
            "Busca nodo del árbol, único naranja, gema, zona con bono, pestaña o /comando..."
        )
        self.txt_query.textChanged.connect(self._refresh_results)
        self.txt_query.returnPressed.connect(self._execute_selected)
        lay.addWidget(self.txt_query)

        self.lst_results = QListWidget()
        self.lst_results.setObjectName("PaletteList")
        self.lst_results.itemDoubleClicked.connect(lambda _it: self._execute_selected())
        lay.addWidget(self.lst_results, 1)

    def _refresh_results(self, text: str) -> None:
        self._entries = search_universal_palette(
            text, build=self._build, tree_graph=self._tree_graph, limit=28
        )
        self.lst_results.clear()
        for e in self._entries:
            line = f"{e.badge}  |  {e.title}"
            if e.subtitle:
                line += f"   —   {e.subtitle[:82]}"
            it = QListWidgetItem(line)
            self.lst_results.addItem(it)
        if self._entries:
            self.lst_results.setCurrentRow(0)

    def _execute_selected(self) -> None:
        row = self.lst_results.currentRow()
        if 0 <= row < len(self._entries):
            entry = self._entries[row]
            self.accept()
            self._on_execute(entry)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            cur = self.lst_results.currentRow()
            n = self.lst_results.count()
            if n > 0:
                nxt = (cur + 1) % n if event.key() == Qt.Key.Key_Down else (cur - 1) % n
                self.lst_results.setCurrentRow(nxt)
            event.accept()
            return
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
            event.accept()
            return
        super().keyPressEvent(event)


# ==============================================================================
# 2. POPUP FLOTANTE DE WAYSTONE PELIGROSA (F9 / Ctrl+C)
# ==============================================================================
class WaystoneAlertPopup(QWidget):
    def __init__(
        self,
        on_copy_feedback: Optional[Callable[[str], None]] = None,
        on_price_check: Optional[Callable[[int], None]] = None,
        on_position_changed: Optional[Callable[[int, int], None]] = None,
    ) -> None:
        super().__init__(None)
        self._on_copy_feedback = on_copy_feedback
        self._on_price_check = on_price_check
        self.on_position_changed = on_position_changed
        self._saved_pos: Optional[tuple[int, int]] = None
        self._drag_offset: Optional[QPoint] = None
        self._did_drag: bool = False
        self._hide_ms: int = 20_000
        self._last_regex = ""
        self._last_tier = 0
        self.setWindowTitle("PoE 2 Companion — Waystone")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setMinimumWidth(400)
        self.setMaximumWidth(470)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)
        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.card = QFrame(self)
        self.card.setObjectName("WsCardRoot")
        outer.addWidget(self.card)

        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(14, 11, 14, 11)
        lay.setSpacing(6)

        hdr = QHBoxLayout()
        self.lbl_verdict = QLabel("WAYSTONE")
        hdr.addWidget(self.lbl_verdict, 1)
        self.lbl_tier = QLabel("T15")
        self.lbl_tier.setStyleSheet("color:#ffd98a;font-size:12px;font-weight:800;")
        hdr.addWidget(self.lbl_tier)
        lay.addLayout(hdr)

        self.lbl_name = QLabel("")
        self.lbl_name.setWordWrap(True)
        self.lbl_name.setStyleSheet("color:#fde047;font-size:13.5px;font-weight:800;")
        lay.addWidget(self.lbl_name)

        self.lbl_rewards = QLabel("")
        self.lbl_rewards.setWordWrap(True)
        self.lbl_rewards.setStyleSheet("color:#7ee787;font-size:11.5px;font-weight:700;")
        lay.addWidget(self.lbl_rewards)

        self.lbl_body = QLabel("")
        self.lbl_body.setWordWrap(True)
        self.lbl_body.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_body.setStyleSheet("color:#ece5d8;font-size:11.5px;")
        lay.addWidget(self.lbl_body)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        self.btn_copy_rx = QPushButton("📋 Regex Anti-Peligro")
        self.btn_copy_rx.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_copy_rx.clicked.connect(self._copy_regex)
        btn_row.addWidget(self.btn_copy_rx, 1)

        self.btn_price_ws = QPushButton("💰 Tasar Tier")
        self.btn_price_ws.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_price_ws.clicked.connect(self._price_check_tier)
        btn_row.addWidget(self.btn_price_ws)

        btn_close = QPushButton("Cerrar")
        btn_close.clicked.connect(self.hide)
        btn_row.addWidget(btn_close)
        lay.addLayout(btn_row)

    def show_report(self, rep: WaystoneCheckReport) -> None:
        self._last_regex = rep.anti_danger_regex or ""
        self._last_tier = int(rep.tier or 0)
        if hasattr(self, "btn_price_ws"):
            self.btn_price_ws.setEnabled(self._on_price_check is not None and self._last_tier > 0)
            self.btn_price_ws.setText(f"💰 Tasar T{self._last_tier}" if self._last_tier > 0 else "💰 Tasar")
        col = rep.verdict_color
        icon = "✅" if rep.verdict == "SEGURA" else ("⚠️" if rep.verdict == "PRECAUCIÓN" else "☠️")
        self.card.setStyleSheet(
            f"""
            QFrame#WsCardRoot {{
                background-color: rgba(13, 15, 22, 246);
                border: 1.5px solid {col};
                border-radius: 11px;
            }}
            QLabel {{ background: transparent; }}
            """
        )
        self.lbl_verdict.setText(f"{icon} WAYSTONE {rep.verdict} (Riesgo {rep.danger_score})")
        self.lbl_verdict.setStyleSheet(f"color:{col};font-size:13.5px;font-weight:900;")
        corr_tag = " · CORRUPTA" if rep.corrupted else ""
        self.lbl_tier.setText(f"TIER {rep.tier}{corr_tag}")
        self.lbl_name.setText(rep.name)

        if rep.rewards_summary:
            self.lbl_rewards.setText("🎁 " + " · ".join(rep.rewards_summary))
            self.lbl_rewards.show()
        else:
            self.lbl_rewards.hide()

        lines: list[str] = []
        for bw in rep.build_specific_warnings:
            lines.append(f"<div style='color:#ff9b9b;font-weight:800;margin-bottom:2px;'>{_esc(bw)}</div>")
        for dm in rep.danger_mods[:4]:
            lines.append(f"<div style='color:#fca5a5;'>☠️ {_esc(dm)}</div>")
        for cm in rep.caution_mods[:4]:
            lines.append(f"<div style='color:#fde68a;'>⚠️ {_esc(cm)}</div>")
        if not lines:
            lines.append("<div style='color:#86efac;'>✅ Sin modificadores peligrosos detectados. ¡Lista para correr!</div>")
        self.lbl_body.setText("".join(lines))
        self.adjustSize()

        if self._saved_pos is not None:
            px, py = self._saved_pos
            screen = QGuiApplication.screenAt(QPoint(px + max(10, self.width() // 2), py + 20)) or QGuiApplication.primaryScreen()
            if screen is not None:
                sg = screen.availableGeometry()
                px = max(sg.left() + 8, min(px, sg.right() - max(80, self.width()) - 8))
                py = max(sg.top() + 8, min(py, sg.bottom() - max(60, self.height()) - 8))
            self.move(px, py)
        else:
            screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
            if screen is not None:
                sg = screen.availableGeometry()
                self.move(sg.right() - self.width() - 28, sg.bottom() - self.height() - 56)
        self.show()
        self.raise_()
        self._hide_ms = 20_000
        self._hide_timer.start(self._hide_ms)

    def enterEvent(self, event) -> None:
        self._hide_timer.stop()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if self.isVisible():
            self._hide_timer.start(max(5_000, int(getattr(self, "_hide_ms", 20_000))))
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

    def _copy_regex(self) -> None:
        if not self._last_regex:
            return
        if QApplication.instance():
            QApplication.clipboard().setText(self._last_regex)
        if self._on_copy_feedback:
            self._on_copy_feedback(f"📋 Regex anti-peligro copiada: {self._last_regex[:70]}")

    def _price_check_tier(self) -> None:
        if self._on_price_check and self._last_tier > 0:
            self._on_price_check(self._last_tier)


# ==============================================================================
# 3. NOTIFICACIÓN DISCRETA DE PROGRESIÓN (NO ROBA FOCO)
# ==============================================================================
class PhaseToastPopup(QWidget):
    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setMinimumWidth(340)
        self.setMaximumWidth(420)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.card = QFrame(self)
        self.card.setObjectName("PhaseToastRoot")
        outer.addWidget(self.card)

        lay = QVBoxLayout(self.card)
        lay.setContentsMargins(13, 9, 13, 9)
        lay.setSpacing(3)
        self.lbl_title = QLabel("")
        self.lbl_title.setStyleSheet("color:#ffd98a;font-size:12.5px;font-weight:800;background:transparent;")
        lay.addWidget(self.lbl_title)
        self.lbl_msg = QLabel("")
        self.lbl_msg.setWordWrap(True)
        self.lbl_msg.setStyleSheet("color:#ece5d8;font-size:11.5px;background:transparent;")
        lay.addWidget(self.lbl_msg)

    def show_toast(self, title: str, message: str, accent: str = "#d49b3c", duration_ms: int = 6500) -> None:
        self.card.setStyleSheet(
            f"QFrame#PhaseToastRoot {{ background-color: rgba(16, 17, 26, 240); "
            f"border: 1.5px solid {accent}; border-radius: 9px; }}"
        )
        self.lbl_title.setText(title)
        self.lbl_title.setStyleSheet(f"color:{accent};font-size:12.5px;font-weight:800;background:transparent;")
        self.lbl_msg.setText(message)
        self.adjustSize()
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is not None:
            sg = screen.availableGeometry()
            self.move(sg.x() + sg.width() - self.width() - 24, sg.y() + 58)
        self.show()
        self.raise_()
        self._hide_timer.start(duration_ms)


# ==============================================================================
# 4. COLA DE COMERCIO IN-GAME (Trade Helper de 1 clic)
# ==============================================================================
class TradeQueueWidget(QWidget):
    def __init__(
        self,
        on_copy_feedback: Optional[Callable[[str], None]] = None,
        on_count_changed: Optional[Callable[[int], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._on_copy_feedback = on_copy_feedback
        self._on_count_changed = on_count_changed
        self._entries: list[dict[str, Any]] = []
        self._total_exalted: float = 0.0
        self._completed_count: int = 0
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        hdr = QFrame()
        hdr.setObjectName("Card")
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(12, 8, 12, 8)
        self.lbl_summary = QLabel(
            "<b>💬 Cola de Trade:</b> 0 pendientes · 0 completadas · ~0.0 Ex en la sesión"
        )
        self.lbl_summary.setTextFormat(Qt.TextFormat.RichText)
        hl.addWidget(self.lbl_summary, 1)
        btn_clear = QPushButton("🧹 Limpiar atendidas")
        btn_clear.setToolTip("Reinicia el contador de ventas atendidas sin borrar tus susurros pendientes")
        btn_clear.clicked.connect(self._clear_completed)
        hl.addWidget(btn_clear)
        root.addWidget(hdr)

        hint = QLabel(
            "<span style='color:#a9a192;font-size:11.5px;'>Cada susurro de compra en <b>Client.txt</b> se añade aquí automáticamente con su <b>Alijo y posición</b>. "
            "Los botones copian la respuesta lista para pegar en el chat de PoE 2 (Enter → Ctrl+V → Enter).</span>"
        )
        hint.setWordWrap(True)
        root.addWidget(hint)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background:transparent;")
        inner = QWidget()
        self.list_lay = QVBoxLayout(inner)
        self.list_lay.setContentsMargins(0, 0, 4, 0)
        self.list_lay.setSpacing(7)
        scroll.setWidget(inner)
        root.addWidget(scroll, 1)
        self._rebuild_list()

    def add_whisper(self, data: dict[str, Any], timestamp: str = "", equiv_exalted: float = 0.0) -> None:
        entry = {
            "buyer": str(data.get("buyer", "") or "?").strip(),
            "item": str(data.get("item", "") or "").strip(),
            "price": str(data.get("price", "") or "").strip(),
            "tab": str(data.get("tab", "") or "").strip(),
            "left": str(data.get("left", "") or "").strip(),
            "top": str(data.get("top", "") or "").strip(),
            "time": timestamp or "",
            "equiv_ex": float(equiv_exalted or 0.0),
        }
        self._entries.insert(0, entry)
        self._entries = self._entries[:40]
        self._total_exalted += entry["equiv_ex"]
        self._rebuild_list()

    def pending_count(self) -> int:
        return len(self._entries)

    def _clear_completed(self) -> None:
        self._completed_count = 0
        self._rebuild_list()

    def _mark_done(self, idx: int) -> None:
        if 0 <= idx < len(self._entries):
            self._entries.pop(idx)
            self._completed_count += 1
            self._rebuild_list()

    def _copy_reply(self, buyer: str, tpl: str, direct_send: bool = False) -> None:
        msg = tpl.format(b=buyer)
        sent = False
        if direct_send:
            try:
                from .hotkeys import send_poe2_chat_command
                sent = bool(send_poe2_chat_command(msg))
            except Exception:
                sent = False
        if sent:
            if self._on_copy_feedback:
                self._on_copy_feedback(f"📤 Enviado a PoE 2: {msg}")
            return
        if QApplication.instance():
            QApplication.clipboard().setText(msg)
        if self._on_copy_feedback:
            self._on_copy_feedback(f"📋 Copiado: {msg}")

    def _rebuild_list(self) -> None:
        _clear_layout(self.list_lay)

        self.lbl_summary.setText(
            f"<b>💬 Cola de Trade:</b> <span style='color:#fde047;'>{len(self._entries)} pendientes</span> · "
            f"<span style='color:#86efac;'>{self._completed_count} atendidas</span> · "
            f"Estimado sesión: <b style='color:#7ee787;'>~{self._total_exalted:.1f} Ex</b>"
        )
        if self._on_count_changed:
            self._on_count_changed(len(self._entries))

        if not self._entries:
            empty = QLabel(
                "<i style='color:#9c9488;'>Aún no hay compradores pendientes. "
                "Cuando te susurren en PoE 2, aparecerán aquí aunque estés en medio de un jefe.</i>"
            )
            empty.setWordWrap(True)
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.list_lay.addWidget(empty)
            self.list_lay.addStretch(1)
            return

        for idx, e in enumerate(self._entries):
            card = QFrame()
            card.setStyleSheet(
                ".QFrame { background:#171724; border:1px solid #6b528c; border-radius:8px; }"
            )
            cl = QVBoxLayout(card)
            cl.setContentsMargins(11, 8, 11, 8)
            cl.setSpacing(5)

            loc_parts = []
            if e["tab"]:
                loc_parts.append(f"Alijo <b>'{_esc(e['tab'])}'</b>")
            if e["left"] and e["top"]:
                loc_parts.append(f"Col {e['left']}, Fila {e['top']}")
            loc_html = " · ".join(loc_parts) if loc_parts else "Sin ubicación de alijo"
            top = QLabel(
                f"<b style='color:#c4b5fd;font-size:12.5px;'>{_esc(e['buyer'])}</b> "
                f"<span style='color:#9c9488;font-size:10.5px;'>({_esc(e['time'])})</span>"
                f" — <b style='color:#fde047;'>{_esc(e['price'])}</b>"
                f"<br><span style='color:#f3ede0;'>{_esc(e['item'])}</span>"
                f" <span style='color:#93c5fd;'>| {loc_html}</span>"
            )
            top.setWordWrap(True)
            top.setTextFormat(Qt.TextFormat.RichText)
            top.setStyleSheet("border:none;")
            cl.addWidget(top)

            brow = QHBoxLayout()
            brow.setSpacing(5)
            for lbl_b, tpl, is_cmd in (
                ("⏱️ 1 min", "@{b} 1 min, in map!", False),
                ("📨 Invitar", "/invite {b}", True),
                ("🤝 Trade", "/tradewith {b}", True),
                ("🚪 Kick", "/kick {b}", True),
                ("🙏 Gracias", "@{b} ty, gl!", False),
                ("🚫 Vendido", "@{b} sorry, sold!", False),
                ("🏠 HO", "/hideout", True),
            ):
                b = QPushButton(lbl_b)
                b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
                b.setToolTip("Envía 1 comando a PoE 2 si está abierto (o copia al portapapeles).")
                b.clicked.connect(
                    lambda _=False, bu=e["buyer"], t=tpl, dc=is_cmd: self._copy_reply(bu, t, direct_send=dc)
                )
                brow.addWidget(b)
            brow.addStretch(1)
            bd = QPushButton("✓ Hecho")
            bd.setObjectName("SuccessBtn")
            bd.clicked.connect(lambda _=False, i=idx: self._mark_done(i))
            brow.addWidget(bd)
            cl.addLayout(brow)
            self.list_lay.addWidget(card)
        self.list_lay.addStretch(1)


# ==============================================================================
# 5. GENERADOR VISUAL DE REGEX POE 2
# ==============================================================================
class RegexBuilderWidget(QWidget):
    def __init__(
        self,
        on_copy_feedback: Optional[Callable[[str], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._on_copy_feedback = on_copy_feedback
        self._build: Optional[BuildGuide] = None
        self._stage: Optional[BuildStage] = None
        self._ws_checks: dict[str, QCheckBox] = {}
        self._vendor_checks: dict[str, QCheckBox] = {}
        self._build_ui()
        self._regenerate()

    def set_build_context(self, build: Optional[BuildGuide], stage: Optional[BuildStage]) -> None:
        self._build = build
        self._stage = stage
        self._regenerate()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        # Presets rápidos 1-clic
        preset_row = QHBoxLayout()
        preset_row.setSpacing(6)
        preset_row.addWidget(QLabel("<b style='color:#ffd98a;'>Presets:</b>"))
        for pr in REGEX_PRESETS:
            bp = QPushButton(pr["label"])
            bp.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            bp.clicked.connect(lambda _=False, p=pr: self._apply_preset(p))
            preset_row.addWidget(bp)
        preset_row.addStretch(1)
        root.addLayout(preset_row)

        # Selector de modo + filtros
        top_row = QHBoxLayout()
        top_row.addWidget(QLabel("Modo:"))
        self.cmb_mode = QComboBox()
        self.cmb_mode.addItem("🗺️ Waystones (Alijo)", "waystones")
        self.cmb_mode.addItem("🏪 Vendedores / Equipo", "vendor")
        self.cmb_mode.addItem("💎 Gemas y Únicos de Mi Build", "build")
        self.cmb_mode.currentIndexChanged.connect(self._on_mode_changed)
        top_row.addWidget(self.cmb_mode)

        self.spn_min_tier = QSpinBox()
        self.spn_min_tier.setRange(1, 16)
        self.spn_min_tier.setValue(15)
        self.spn_min_tier.setPrefix("Tier ≥ ")
        self.spn_min_tier.valueChanged.connect(self._regenerate)
        top_row.addWidget(self.spn_min_tier)

        self.cmb_min_drop = QComboBox()
        self.cmb_min_drop.addItem("Drop: Cualquiera", 0)
        self.cmb_min_drop.addItem("Drop ≥ 50%", 50)
        self.cmb_min_drop.addItem("Drop ≥ 100%", 100)
        self.cmb_min_drop.addItem("Drop ≥ 150%", 150)
        self.cmb_min_drop.addItem("Drop ≥ 200%", 200)
        self.cmb_min_drop.currentIndexChanged.connect(self._regenerate)
        top_row.addWidget(self.cmb_min_drop)

        self.cmb_corrupted = QComboBox()
        self.cmb_corrupted.addItem("Corruptas: Todas", "any")
        self.cmb_corrupted.addItem("Solo limpias", "clean")
        self.cmb_corrupted.addItem("Solo corruptas", "corrupted")
        self.cmb_corrupted.currentIndexChanged.connect(self._regenerate)
        top_row.addWidget(self.cmb_corrupted)
        top_row.addStretch(1)
        root.addLayout(top_row)

        # Paneles de checkboxes
        self.ws_box = QFrame()
        self.ws_box.setObjectName("Card")
        ws_grid = QGridLayout(self.ws_box)
        ws_grid.setContentsMargins(12, 10, 12, 10)
        ws_grid.setHorizontalSpacing(14)
        ws_grid.setVerticalSpacing(6)
        ws_grid.addWidget(
            QLabel("<b style='color:#fca5a5;'>EXCLUIR mods peligrosos en Waystones:</b>"), 0, 0, 1, 3
        )
        for i, (key, lbl, _rx) in enumerate(WAYSTONE_AVOID_MODS):
            cb = QCheckBox(lbl)
            cb.setChecked(key in ("no_regen", "less_rec", "max_res", "ele_weak", "temp_chains", "extra_dmg"))
            cb.toggled.connect(self._regenerate)
            self._ws_checks[key] = cb
            ws_grid.addWidget(cb, 1 + i // 3, i % 3)
        root.addWidget(self.ws_box)

        self.vendor_box = QFrame()
        self.vendor_box.setObjectName("Card")
        vd_grid = QGridLayout(self.vendor_box)
        vd_grid.setContentsMargins(12, 10, 12, 10)
        vd_grid.setHorizontalSpacing(14)
        vd_grid.setVerticalSpacing(6)
        vd_grid.addWidget(
            QLabel("<b style='color:#86efac;'>BUSCAR mods en vendedores / alijo:</b>"), 0, 0, 1, 3
        )
        for i, (key, lbl, _rx) in enumerate(VENDOR_FILTERS):
            cb = QCheckBox(lbl)
            cb.setChecked(key in ("ms_25", "life"))
            cb.toggled.connect(self._regenerate)
            self._vendor_checks[key] = cb
            vd_grid.addWidget(cb, 1 + i // 3, i % 3)
        self.vendor_box.hide()
        root.addWidget(self.vendor_box)

        custom_row = QHBoxLayout()
        custom_row.addWidget(QLabel("Términos extra (separados por coma):"))
        self.txt_custom = QLineEdit()
        self.txt_custom.setPlaceholderText("Ej.: goldrim, rarity")
        self.txt_custom.textChanged.connect(self._regenerate)
        custom_row.addWidget(self.txt_custom, 1)
        root.addLayout(custom_row)

        out_card = QFrame()
        out_card.setObjectName("Card")
        ol = QVBoxLayout(out_card)
        ol.setContentsMargins(12, 10, 12, 10)
        ol.setSpacing(6)

        oh = QHBoxLayout()
        oh.addWidget(QLabel("<b style='color:#ffd98a;'>Regex lista para pegar en PoE 2:</b>"), 1)
        self.lbl_len = QLabel("0 / 50 chars")
        oh.addWidget(self.lbl_len)
        ol.addLayout(oh)

        row_out = QHBoxLayout()
        self.txt_regex_out = QLineEdit()
        self.txt_regex_out.setStyleSheet(
            "font-family:Consolas,monospace;font-size:13px;color:#fde047;background:#12141f;padding:7px;"
        )
        row_out.addWidget(self.txt_regex_out, 1)
        btn_copy = QPushButton("📋 Copiar Regex")
        btn_copy.setObjectName("PrimaryBtn")
        btn_copy.clicked.connect(self._copy_regex)
        row_out.addWidget(btn_copy)
        ol.addLayout(row_out)

        self.lbl_warn = QLabel("")
        self.lbl_warn.setStyleSheet("color:#fbbf24;font-size:11px;")
        ol.addWidget(self.lbl_warn)
        root.addWidget(out_card)
        root.addStretch(1)

    def _on_mode_changed(self) -> None:
        mode = str(self.cmb_mode.currentData() or "waystones")
        is_ws = mode == "waystones"
        is_vd = mode == "vendor"
        self.ws_box.setVisible(is_ws)
        self.vendor_box.setVisible(is_vd)
        self.spn_min_tier.setVisible(is_ws)
        self.cmb_min_drop.setVisible(is_ws)
        self.cmb_corrupted.setVisible(is_ws)
        self._regenerate()

    def _apply_preset(self, pr: dict[str, Any]) -> None:
        idx = self.cmb_mode.findData(pr["mode"])
        if idx >= 0:
            self.cmb_mode.setCurrentIndex(idx)
        if pr["mode"] == "waystones":
            av = set(pr.get("avoid_keys", []))
            for k, cb in self._ws_checks.items():
                cb.setChecked(k in av)
            self.spn_min_tier.setValue(int(pr.get("min_tier", 15)))
            di = self.cmb_min_drop.findData(int(pr.get("min_drop_pct", 0)))
            if di >= 0:
                self.cmb_min_drop.setCurrentIndex(di)
            ci = self.cmb_corrupted.findData(str(pr.get("corrupted_mode", "any")))
            if ci >= 0:
                self.cmb_corrupted.setCurrentIndex(ci)
        elif pr["mode"] == "vendor":
            vk = set(pr.get("vendor_keys", []))
            for k, cb in self._vendor_checks.items():
                cb.setChecked(k in vk)
        self._regenerate()

    def _regenerate(self) -> None:
        mode = str(self.cmb_mode.currentData() or "waystones")
        avoid = [k for k, cb in self._ws_checks.items() if cb.isChecked()]
        vkeys = [k for k, cb in self._vendor_checks.items() if cb.isChecked()]
        res = build_poe2_regex(
            mode=mode,
            avoid_waystone_keys=avoid,
            vendor_keys=vkeys,
            min_tier=self.spn_min_tier.value(),
            min_drop_pct=int(self.cmb_min_drop.currentData() or 0),
            corrupted_mode=str(self.cmb_corrupted.currentData() or "any"),
            custom_terms=self.txt_custom.text(),
            build=self._build,
            stage=self._stage,
        )
        self.txt_regex_out.setText(res["regex"])
        ln = res["length"]
        col = "#f87171" if ln > 250 else ("#fbbf24" if ln > 50 else "#86efac")
        self.lbl_len.setText(f"<b style='color:{col};'>{ln} chars</b>")
        self.lbl_warn.setText(res["warning"])

    def _copy_regex(self) -> None:
        rx = self.txt_regex_out.text().strip()
        if not rx:
            return
        if QApplication.instance():
            QApplication.clipboard().setText(rx)
        if self._on_copy_feedback:
            self._on_copy_feedback(f"📋 Regex copiada para PoE 2 ({len(rx)} chars): {rx[:60]}")


# ==============================================================================
# 6. CHULETA RÁPIDA POE 2 (Instill / Emociones, Trials, Jefes Pinnacle)
# ==============================================================================
class Poe2CheatsheetWidget(QWidget):
    def __init__(
        self,
        tree_graph: Optional[Any] = None,
        on_focus_tree_node: Optional[Callable[[str], None]] = None,
        on_search_unique: Optional[Callable[[str], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._tree_graph = tree_graph
        self._on_focus_tree_node = on_focus_tree_node
        self._on_search_unique = on_search_unique
        self._instill_loaded: bool = False
        self._build_ui()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._instill_loaded and hasattr(self, "tbl_instill"):
            self._refresh_instill(self.txt_instill.text() if hasattr(self, "txt_instill") else "")

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        tabs = QTabWidget()
        tabs.setObjectName("GuideTabs")
        tabs.addTab(self._build_instill_tab(), "🧪 Instill / Emociones")
        tabs.addTab(self._build_trials_tab(), "🏛️ Trials (Sekhemas && Chaos)")
        tabs.addTab(self._build_bosses_tab(), "👹 Jefes Pinnacle")
        tabs.addTab(self._build_atlas_tab(), "🗺️ Atlas (Presets)")
        root.addWidget(tabs)

    def _build_instill_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(8)

        s_row = QHBoxLayout()
        s_row.addWidget(QLabel("Buscar Notable / Emoción:"))
        self.txt_instill = QLineEdit()
        self.txt_instill.setPlaceholderText("Ej.: Pure Power, Crítico, ES, Distilled Envy...")
        self.txt_instill.textChanged.connect(self._refresh_instill)
        s_row.addWidget(self.txt_instill, 1)
        lay.addLayout(s_row)

        self.tbl_instill = QTableWidget(0, 5)
        self.tbl_instill.setHorizontalHeaderLabels(["Notable", "3 Emociones Destiladas", "Tipo", "Nota / Stats", "Mapa"])
        self.tbl_instill.horizontalHeader().setStretchLastSection(False)
        self.tbl_instill.horizontalHeader().resizeSection(0, 175)
        self.tbl_instill.horizontalHeader().resizeSection(1, 320)
        self.tbl_instill.horizontalHeader().resizeSection(2, 115)
        self.tbl_instill.horizontalHeader().resizeSection(3, 280)
        self.tbl_instill.horizontalHeader().resizeSection(4, 72)
        self.tbl_instill.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        lay.addWidget(self.tbl_instill, 1)

        emo_lbl = QLabel("<b style='color:#c4b5fd;'>Orden de Tiers de Emociones Destiladas (T1 → T10):</b>")
        lay.addWidget(emo_lbl)
        emo_grid = QGridLayout()
        emo_grid.setSpacing(4)
        for i, em in enumerate(DISTILLED_EMOTIONS_GUIDE):
            lb = QLabel(
                f"<b style='color:#ffd98a;'>T{em['tier']} {em['name']}</b> "
                f"<span style='color:#a9a192;font-size:10.5px;'>— {em['use']}</span>"
            )
            lb.setTextFormat(Qt.TextFormat.RichText)
            emo_grid.addWidget(lb, i // 2, i % 2)
        lay.addLayout(emo_grid)
        return w

    def _refresh_instill(self, query: str) -> None:
        self._instill_loaded = True
        recs = search_instill_recipes(query, tree_graph=self._tree_graph)
        self.tbl_instill.setRowCount(len(recs))
        for r, rec in enumerate(recs):
            self.tbl_instill.setItem(r, 0, QTableWidgetItem(rec["notable"]))
            self.tbl_instill.setItem(r, 1, QTableWidgetItem(" + ".join(rec["emotions"])))
            self.tbl_instill.setItem(r, 2, QTableWidgetItem(rec["tag"]))
            note_txt = rec["stats"] or rec["note"]
            self.tbl_instill.setItem(r, 3, QTableWidgetItem(note_txt))
            btn = QPushButton("🗺️")
            btn.setToolTip(f"Ubicar '{rec['notable']}' en el Árbol Pasivo 1:1")
            btn.clicked.connect(
                lambda _=False, nm=rec["notable"]: self._on_focus_tree_node(nm)
                if self._on_focus_tree_node
                else None
            )
            self.tbl_instill.setCellWidget(r, 4, btn)
        self.tbl_instill.resizeRowsToContents()

    def _build_trials_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background:transparent;")
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(10)

        for guide in (TRIAL_SEKHEMAS_GUIDE, TRIAL_CHAOS_GUIDE):
            box = QFrame()
            box.setObjectName("Card")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(12, 10, 12, 10)
            bl.setSpacing(6)
            bl.addWidget(QLabel(f"<b style='color:#ffd98a;font-size:13px;'>{guide['title']}</b>"))
            cols = QHBoxLayout()
            pick_lbl = QLabel(
                "<b style='color:#86efac;'>PRIORIZAR:</b><br>" + "<br>".join(_esc(x) for x in guide["pick"])
            )
            pick_lbl.setWordWrap(True)
            pick_lbl.setTextFormat(Qt.TextFormat.RichText)
            avoid_lbl = QLabel(
                "<b style='color:#fca5a5;'>EVITAR:</b><br>" + "<br>".join(_esc(x) for x in guide["avoid"])
            )
            avoid_lbl.setWordWrap(True)
            avoid_lbl.setTextFormat(Qt.TextFormat.RichText)
            cols.addWidget(pick_lbl, 1)
            cols.addWidget(avoid_lbl, 1)
            bl.addLayout(cols)
            lay.addWidget(box)

        lay.addStretch(1)
        scroll.setWidget(inner)
        return scroll

    def _build_bosses_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background:transparent;")
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(8)

        udb = None
        try:
            udb = get_unique_db()
        except Exception:
            pass

        for info in PINNACLE_BOSS_GUIDE:
            card = QFrame()
            card.setObjectName("Card")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(12, 9, 12, 9)
            cl.setSpacing(4)
            head = QLabel(
                f"<b style='color:#ffad66;font-size:13px;'>👹 {_esc(info['boss'])}</b> "
                f"<span style='color:#93c5fd;font-size:11px;'>· Llave: {_esc(info['key'])}</span>"
            )
            head.setTextFormat(Qt.TextFormat.RichText)
            cl.addWidget(head)
            tips = QLabel(f"<span style='color:#ece5d8;font-size:11.5px;'>{_esc(info['tips'])}</span>")
            tips.setWordWrap(True)
            tips.setTextFormat(Qt.TextFormat.RichText)
            cl.addWidget(tips)

            if udb is not None:
                boss_low = info["boss"].split(",")[0].lower()
                if "simulacrum" in boss_low:
                    boss_low = "kosis"
                drops = [
                    u
                    for u in udb.all_uniques()
                    if u.boss_exclusive and boss_low in u.drop_source.lower()
                ][:6]
                if drops:
                    drow = QHBoxLayout()
                    drow.setSpacing(5)
                    drow.addWidget(QLabel("<span style='color:#d6c7ab;font-size:11px;'>Drops:</span>"))
                    for u in drops:
                        bu = QPushButton(f"🧡 {u.name}")
                        bu.setObjectName("UniqueTagBtn")
                        bu.setStyleSheet("padding: 3px 8px; font-size: 10.5px;")
                        bu.clicked.connect(
                            lambda _=False, nm=u.name: self._on_search_unique(nm)
                            if self._on_search_unique
                            else None
                        )
                        drow.addWidget(bu)
                    drow.addStretch(1)
                    cl.addLayout(drow)
            lay.addWidget(card)

        lay.addStretch(1)
        scroll.setWidget(inner)
        return scroll

    def _build_atlas_tab(self) -> QWidget:
        w = QWidget()
        root = QVBoxLayout(w)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        frow = QHBoxLayout()
        frow.addWidget(QLabel("Filtrar estrategia de Atlas:"))
        self.txt_atlas_filter = QLineEdit()
        self.txt_atlas_filter.setPlaceholderText("Ej.: Breach, Esencias, Ritual, Delirium, Boss, Waystone...")
        self.txt_atlas_filter.textChanged.connect(self._refresh_atlas_presets)
        frow.addWidget(self.txt_atlas_filter, 1)
        root.addLayout(frow)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background:transparent;")
        inner = QWidget()
        self._atlas_cards_lay = QVBoxLayout(inner)
        self._atlas_cards_lay.setContentsMargins(0, 0, 4, 0)
        self._atlas_cards_lay.setSpacing(8)
        scroll.setWidget(inner)
        root.addWidget(scroll, 1)
        self._refresh_atlas_presets("")
        return w

    def _refresh_atlas_presets(self, query: str) -> None:
        if not hasattr(self, "_atlas_cards_lay"):
            return
        _clear_layout(self._atlas_cards_lay)
        q = (query or "").strip().lower()
        for preset in ATLAS_STRATEGY_PRESETS:
            blob = " ".join([
                preset["title"],
                preset["best_for"],
                preset["essence_dowsing_tip"],
                preset["tablets_and_waystones"],
                " ".join(preset["core_atlas_nodes"]),
                " ".join(preset["mechanic_nodes"]),
                " ".join(preset["key_drops"]),
            ]).lower()
            if q and q not in blob:
                continue

            card = QFrame()
            card.setObjectName("Card")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(12, 9, 12, 9)
            cl.setSpacing(5)

            hdr = QLabel(
                f"<b style='color:#ffd98a;font-size:13px;'>🗺️ {_esc(preset['title'])}</b>  "
                f"<span style='color:#86efac;font-size:11px;'>{_esc(preset['profit_tag'])}</span>  "
                f"<span style='color:#93c5fd;font-size:10.5px;'>· Dificultad: {_esc(preset['difficulty'])}</span>"
            )
            hdr.setWordWrap(True)
            hdr.setTextFormat(Qt.TextFormat.RichText)
            cl.addWidget(hdr)

            best = QLabel(f"<span style='color:#dcd4c6;font-size:11px;'><b>Ideal para:</b> {_esc(preset['best_for'])}</span>")
            best.setWordWrap(True)
            best.setTextFormat(Qt.TextFormat.RichText)
            cl.addWidget(best)

            cols = QHBoxLayout()
            l1 = QLabel(
                "<b style='color:#93c5fd;font-size:11px;'>Nodos centrales:</b><br>"
                + "<br>".join(f"• {_esc(x)}" for x in preset["core_atlas_nodes"])
            )
            l1.setWordWrap(True)
            l1.setTextFormat(Qt.TextFormat.RichText)
            l1.setStyleSheet("font-size:10.8px; color:#e5e7eb;")
            l2 = QLabel(
                "<b style='color:#c4b5fd;font-size:11px;'>Mecánica clave:</b><br>"
                + "<br>".join(f"• {_esc(x)}" for x in preset["mechanic_nodes"])
            )
            l2.setWordWrap(True)
            l2.setTextFormat(Qt.TextFormat.RichText)
            l2.setStyleSheet("font-size:10.8px; color:#e5e7eb;")
            cols.addWidget(l1, 1)
            cols.addWidget(l2, 1)
            cl.addLayout(cols)

            tip = QLabel(
                f"<span style='color:#fde68a;font-size:10.8px;'><b>💡 Essence Dowsing:</b> {_esc(preset['essence_dowsing_tip'])}</span><br>"
                f"<span style='color:#a7f3d0;font-size:10.5px;'><b>🧾 Tablets/Waystones:</b> {_esc(preset['tablets_and_waystones'])}</span>"
            )
            tip.setWordWrap(True)
            tip.setTextFormat(Qt.TextFormat.RichText)
            cl.addWidget(tip)

            drow = QHBoxLayout()
            drow.setSpacing(5)
            drow.addWidget(QLabel("<span style='color:#d6c7ab;font-size:10.5px;'>Drops clave:</span>"))
            for drop_name in preset["key_drops"]:
                bd = QPushButton(f"🔎 {drop_name}")
                bd.setObjectName("UniqueTagBtn")
                bd.setStyleSheet("padding:2px 7px; font-size:10px;")
                bd.clicked.connect(
                    lambda _=False, nm=drop_name: self._on_search_unique(nm)
                    if self._on_search_unique
                    else None
                )
                drow.addWidget(bd)
            drow.addStretch(1)
            cl.addLayout(drow)
            self._atlas_cards_lay.addWidget(card)
        self._atlas_cards_lay.addStretch(1)


class QuickSetupWizardDialog(QDialog):
    """Asistente rápido de 3 pasos (30s) para dejar lista la app en un PC nuevo o tras actualizar."""

    def __init__(
        self,
        *,
        client_txt_path: str = "",
        league: str = "",
        has_build: bool = False,
        equipped_count: int = 0,
        on_detect_client: Optional[Callable[[], str]] = None,
        on_open_builds: Optional[Callable[[], None]] = None,
        on_open_gear: Optional[Callable[[], None]] = None,
        on_install_filter: Optional[Callable[[], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("🚀 Asistente Rápido — PoE 2 Companion")
        self.setMinimumSize(540, 340)
        self._on_detect_client = on_detect_client
        self._on_open_builds = on_open_builds
        self._on_open_gear = on_open_gear
        self._on_install_filter = on_install_filter

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        self.lbl_step_hdr = QLabel("")
        self.lbl_step_hdr.setStyleSheet("color:#ffd98a; font-size:15px; font-weight:800;")
        root.addWidget(self.lbl_step_hdr)

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        # Paso 1: PoE 2 Client.txt
        p1 = QFrame()
        p1.setObjectName("Card")
        l1 = QVBoxLayout(p1)
        l1.setContentsMargins(14, 12, 14, 12)
        l1.setSpacing(8)
        l1.addWidget(QLabel(
            "La app lee <b>Client.txt</b> en modo solo lectura para saber tu nivel, zona, susurros de Trade "
            "y qué pasivas asignas (100% seguro para ToS de GGG)."
        ))
        self.lbl_wiz_client = QLabel(
            f"Ruta detectada: <code>{_esc(client_txt_path or 'No detectada')}</code><br>"
            f"Liga activa: <b>{_esc(league or 'Conquerors of Wraeclast')}</b>"
        )
        self.lbl_wiz_client.setWordWrap(True)
        self.lbl_wiz_client.setTextFormat(Qt.TextFormat.RichText)
        l1.addWidget(self.lbl_wiz_client)
        btn_det = QPushButton("🔍 Auto-detectar Client.txt")
        btn_det.setObjectName("PrimaryBtn")
        btn_det.clicked.connect(self._handle_detect_client)
        l1.addWidget(btn_det)
        l1.addStretch(1)
        self.stack.addWidget(p1)

        # Paso 2: Build
        p2 = QFrame()
        p2.setObjectName("Card")
        l2 = QVBoxLayout(p2)
        l2.setContentsMargins(14, 12, 14, 12)
        l2.setSpacing(8)
        l2.addWidget(QLabel(
            "Conecta tu guía de <b>Mobalytics</b> (o pega un código <b>PoB2 / POE2B1</b>) "
            "para activar el árbol 1:1, las gemas por fase y el evaluador inteligente de objetos."
        ))
        st_b = "✅ Ya tienes al menos una build cargada." if has_build else "⚠️ Aún no tienes una build activa."
        l2.addWidget(QLabel(st_b))
        btn_b = QPushButton("📚 Ir a Mis Builds / Importar")
        btn_b.setObjectName("PrimaryBtn")
        btn_b.clicked.connect(lambda: (self._on_open_builds() if self._on_open_builds else None, self.accept()))
        l2.addWidget(btn_b)
        l2.addStretch(1)
        self.stack.addWidget(p2)

        # Paso 3: Mi Equipo & Filtro
        p3 = QFrame()
        p3.setObjectName("Card")
        l3 = QVBoxLayout(p3)
        l3.setContentsMargins(14, 12, 14, 12)
        l3.setSpacing(8)
        l3.addWidget(QLabel(
            "Para que <b>F9</b> y el evaluador comparen contra tu personaje real, fija tus 10 piezas "
            "con <b>Ctrl+C</b> en <i>Mi Equipo</i> e instala tu filtro personalizado en 1 clic."
        ))
        l3.addWidget(QLabel(f"Piezas fijadas actualmente: <b>{equipped_count}/10</b>"))
        b_row = QHBoxLayout()
        btn_g = QPushButton("🛡️ Escanear Mi Equipo")
        btn_g.setObjectName("PrimaryBtn")
        btn_g.clicked.connect(lambda: (self._on_open_gear() if self._on_open_gear else None, self.accept()))
        b_row.addWidget(btn_g)
        btn_f = QPushButton("⚡ Instalar Filtro en PoE 2")
        btn_f.clicked.connect(self._handle_install_filter)
        b_row.addWidget(btn_f)
        l3.addLayout(b_row)
        self.lbl_wiz_flt = QLabel("")
        self.lbl_wiz_flt.setStyleSheet("color:#6ee7b7; font-size:11px;")
        l3.addWidget(self.lbl_wiz_flt)
        l3.addStretch(1)
        self.stack.addWidget(p3)

        nav = QHBoxLayout()
        self.btn_back = QPushButton("◀ Anterior")
        self.btn_back.clicked.connect(lambda: self._go(self.stack.currentIndex() - 1))
        nav.addWidget(self.btn_back)
        nav.addStretch(1)
        self.btn_next = QPushButton("Siguiente ▶")
        self.btn_next.setObjectName("PrimaryBtn")
        self.btn_next.clicked.connect(self._on_next)
        nav.addWidget(self.btn_next)
        root.addLayout(nav)

        self._go(0)

    def _go(self, idx: int) -> None:
        idx = max(0, min(2, idx))
        self.stack.setCurrentIndex(idx)
        titles = (
            "Paso 1 de 3 — Conectar con Path of Exile 2",
            "Paso 2 de 3 — Importar tu Build",
            "Paso 3 de 3 — Fijar Equipo e Instalar Filtro",
        )
        self.lbl_step_hdr.setText(titles[idx])
        self.btn_back.setEnabled(idx > 0)
        self.btn_next.setText("✓ Finalizar" if idx == 2 else "Siguiente ▶")

    def _on_next(self) -> None:
        if self.stack.currentIndex() >= 2:
            self.accept()
        else:
            self._go(self.stack.currentIndex() + 1)

    def _handle_detect_client(self) -> None:
        if self._on_detect_client:
            path = self._on_detect_client()
            self.lbl_wiz_client.setText(
                f"Ruta detectada: <code>{_esc(path or 'No encontrada — ajústala en Ajustes')}</code>"
            )

    def _handle_install_filter(self) -> None:
        if self._on_install_filter:
            self._on_install_filter()
            self.lbl_wiz_flt.setText("✅ Filtro instalado. En PoE 2: Opciones → Juego → Recargar.")


# ==============================================================================
# 9. SNACKBAR INTERNO NO BLOQUEANTE (CONFIRMACIONES PRO SIN QMessageBox)
# ==============================================================================
class InAppSnackbar(QFrame):
    """Notificación breve y no bloqueante en la esquina inferior derecha de MainWindow."""

    _STYLE_MAP = {
        "success": ("#4ade80", "#dcfce7"),
        "info": ("#c89b3c", "#f3e6c8"),
        "warn": ("#fbbf24", "#fef3c7"),
    }

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("InAppSnackbar")
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 8, 8)
        lay.setSpacing(10)

        self.lbl_msg = QLabel("")
        self.lbl_msg.setWordWrap(True)
        self.lbl_msg.setMaximumWidth(460)
        self.lbl_msg.setStyleSheet("background: transparent; border: none; font-size: 12px; font-weight: 600;")
        lay.addWidget(self.lbl_msg, 1)

        self.btn_close = QPushButton("✕")
        self.btn_close.setFixedSize(22, 22)
        self.btn_close.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_close.setStyleSheet(
            "QPushButton { background: transparent; border: none; color: #9ca3af; font-size: 11px; font-weight: 800; padding: 0px; }"
            "QPushButton:hover { color: #f8fafc; }"
        )
        self.btn_close.clicked.connect(self.hide)
        lay.addWidget(self.btn_close)

        self._apply_kind_style("success")
        self.hide()

    def _apply_kind_style(self, kind: str) -> None:
        border_col, text_col = self._STYLE_MAP.get(kind, self._STYLE_MAP["info"])
        self.setStyleSheet(
            f"QFrame#InAppSnackbar {{ background-color: rgba(18, 21, 31, 245); "
            f"border: 1.5px solid {border_col}; border-radius: 9px; }}"
        )
        self.lbl_msg.setStyleSheet(
            f"background: transparent; border: none; color: {text_col}; font-size: 12px; font-weight: 600;"
        )

    def show_message(self, message: str, kind: str = "success", duration_ms: int = 3200) -> None:
        self._apply_kind_style(kind)
        self.lbl_msg.setText(str(message or "").strip())
        self.adjustSize()
        self.reposition()
        self.show()
        self.raise_()
        self._timer.start(max(1200, int(duration_ms)))

    def reposition(self) -> None:
        p = self.parentWidget()
        if p is None:
            return
        self.adjustSize()
        w = min(max(self.sizeHint().width(), 220), max(220, p.width() - 36))
        self.setFixedWidth(w)
        self.adjustSize()
        x = max(12, p.width() - self.width() - 18)
        y = max(12, p.height() - self.height() - 36)
        self.move(x, y)
        self.raise_()

