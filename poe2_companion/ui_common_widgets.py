"""Widgets pequeños y reutilizables extraídos de la UI principal."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .campaign_data import CAMPAIGN_MILESTONES, CAMPAIGN_ZONE_TIPS
from .models import CharacterState
from .theme import APP_STYLESHEET


class CampaignChecklistDialog(QDialog):
    def __init__(self, parent: QWidget, char: CharacterState, on_changed) -> None:
        super().__init__(parent)
        self.char = char
        self.on_changed = on_changed
        self.setWindowTitle(f"Bonos Permanentes de Campaña — {char.name}")
        self.resize(720, 560)
        self.setStyleSheet(APP_STYLESHEET)

        lay = QVBoxLayout(self)
        intro = QLabel(
            f"Marca los {len(CAMPAIGN_ZONE_TIPS)} bonos permanentes que ya completaste con este personaje "
            "(puntos pasivos, spirit, resistencias y utilidad). "
            "Tip: escribe <b>/passives</b> en el chat del juego para revisar tus puntos."
        )
        intro.setWordWrap(True)
        lay.addWidget(intro)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        content = QWidget()
        c_lay = QVBoxLayout(content)
        c_lay.setSpacing(6)

        done_low = {x.lower() for x in self.char.completed_bonuses}
        for tip in CAMPAIGN_ZONE_TIPS.values():
            row = QFrame()
            row.setObjectName("Card")
            r_lay = QVBoxLayout(row)
            r_lay.setContentsMargins(10, 7, 10, 7)
            chk = QCheckBox(f"[{tip.act}] {tip.zone_name} — {tip.reward_summary}")
            chk.setStyleSheet("font-weight: 700; color: #f0c978;")
            chk.setChecked(tip.zone_name.lower() in done_low)
            chk.toggled.connect(lambda checked, z=tip.zone_name: self._toggle(z, checked))
            r_lay.addWidget(chk)

            desc = QLabel(tip.how_to_get)
            desc.setWordWrap(True)
            desc.setStyleSheet("color: #bfb8a8; font-size: 12px; margin-left: 22px;")
            r_lay.addWidget(desc)
            c_lay.addWidget(row)

        c_lay.addStretch(1)

        # Hitos accionables por nivel/zona (checklist suplementario).
        done_keys = {x.lower() for x in getattr(self.char, "campaign_completed_keys", [])}
        milestones = QFrame()
        milestones.setObjectName("Card")
        m_lay = QVBoxLayout(milestones)
        m_lay.setContentsMargins(10, 7, 10, 7)
        m_title = QLabel("<b>🎯 Hitos de progresión</b>")
        m_title.setStyleSheet("color:#ffd57a; font-size:13px;")
        m_lay.addWidget(m_title)
        for ms in CAMPAIGN_MILESTONES:
            cm = QCheckBox(f"[{ms['act']} · Lv {ms['level']}] {ms['label']}")
            cm.setChecked(ms["key"].lower() in done_keys)
            cm.setStyleSheet("font-size:12px;")
            cm.toggled.connect(lambda checked, k=ms["key"]: self._toggle_key(k, checked))
            m_lay.addWidget(cm)
            hint = QLabel(ms["hint"])
            hint.setWordWrap(True)
            hint.setStyleSheet("color:#bfb8a8; font-size:11px; margin-left:22px;")
            m_lay.addWidget(hint)
        c_lay.addWidget(milestones)

        c_lay.addStretch(1)
        scroll.setWidget(content)
        lay.addWidget(scroll, 1)

        btn_close = QPushButton("Cerrar")
        btn_close.clicked.connect(self.accept)
        lay.addWidget(btn_close, alignment=Qt.AlignmentFlag.AlignRight)

    def _toggle(self, zone_name: str, checked: bool) -> None:
        existing_low = {x.lower(): x for x in self.char.completed_bonuses}
        zl = zone_name.lower()
        if checked and zl not in existing_low:
            self.char.completed_bonuses.append(zone_name)
        elif not checked and zl in existing_low:
            self.char.completed_bonuses.remove(existing_low[zl])
        keys = getattr(self.char, "campaign_completed_keys", [])
        key = f"zone:{zl}"
        if checked and key not in keys:
            keys.append(key)
        elif not checked and key in keys:
            keys.remove(key)
        self.on_changed()

    def _toggle_key(self, key: str, checked: bool) -> None:
        keys = getattr(self.char, "campaign_completed_keys", [])
        kl = key.lower()
        existing = next((x for x in keys if x.lower() == kl), None)
        if checked and existing is None:
            keys.append(key)
        elif not checked and existing is not None:
            keys.remove(existing)
        self.on_changed()


class _ClickablePassiveCard(QFrame):
    def __init__(self, target_name: str, on_click, object_name: str = "PassiveRowCard") -> None:
        super().__init__()
        self._target_name = target_name
        self._on_click = on_click
        self.setObjectName(object_name)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setToolTip(f"Clic para ubicar '{target_name}' en el Árbol Pasivo 1:1")

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._on_click(self._target_name)
            event.accept()
            return
        super().mousePressEvent(event)


def make_metric_card(
    parent_lay: QHBoxLayout,
    caption: str,
    value: str,
    card_object_name: str = "MetricCard",
    value_color: str = "#ffd57a",
) -> QLabel:
    card = QFrame()
    card.setObjectName(card_object_name)
    c_lay = QVBoxLayout(card)
    c_lay.setContentsMargins(14, 9, 14, 9)
    c_lay.setSpacing(2)
    t = QLabel(caption)
    t.setStyleSheet("color: #a9a193; font-size: 11px; font-weight: 600;")
    v = QLabel(value)
    v.setStyleSheet(f"color: {value_color}; font-size: 17px; font-weight: 800;")
    c_lay.addWidget(t)
    c_lay.addWidget(v)
    parent_lay.addWidget(card, 1)
    return v


def rarity_colors(rarity: str, corrupted: bool = False) -> tuple[str, str, str]:
    """Devuelve (borde_hex, fondo_hex, texto_hex) unificado para rareza de ítems."""
    if corrupted:
        return ("#dc2626", "#2c1114", "#fca5a5")
    r = (rarity or "Rare").lower()
    if r.startswith("uniq"):
        return ("#af6025", "#20140d", "#ff9b4e")
    if r.startswith("mag"):
        return ("#4f7df3", "#101b38", "#93c5fd")
    if r.startswith("rar"):
        return ("#d9a843", "#2b2110", "#fde047")
    return ("#73798c", "#191c24", "#e5e7eb")
