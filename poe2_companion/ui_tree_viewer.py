"""
Visor interactivo 1:1 del Árbol de Habilidades Pasivas Oficial 1.0 de Path of Exile 2 (estilo Mobalytics):
- Geometría exacta 1:1 de PoE 2 / PathOfBuilding-PoE2 (GetNodeTargetSize + BuildConnector):
  * Radios exactos en unidades del árbol: Normal (icono 37 / marco 54), Notable (54 / 80),
    Keystone (82 / 120), Jewel Socket (76), Ascendencia Normal (37 / 80), Ascendencia Notable (54 / 100).
  * Trazado exacto de los 3.230 arcos curvos por órbita (orbit != 0 y misma órbita de grupo) y rectas reales,
    sin círculos fantasma de 360° ni radios al nodo interno ClassStart ("TEMP" oculto como en Mobalytics).
  * Todos los 4.981 nodos visibles (incluidos menores y atributos '+') muestran su icono oficial de skills.webp
    y su marco oficial de frame.webp pre-compuestos en caché de alta resolución (QRectF sub-píxel, 60 FPS).
  * Marcas de agua oficiales en el centro de cada clúster (mastery-effect-active.webp, 435 emblemas) que se
    iluminan suavemente cuando asignas nodos en ese grupo.
"""
from __future__ import annotations

import re

import math
from html import escape as _esc
from typing import Callable, Optional

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QIcon,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QShortcut,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from .icon_manager import IconManager
from .mobalytics_importer import canonical_ascendancy_name
from .models import BuildGuide, BuildStage, CharacterState
from .tree_data import PassiveNode, PassiveTreeGraph
from .ui_text_utils import _clear_layout

# Escala limpia 0.25: coordenadas de escena amplias y nítidas sin redondeos enteros
COORD_SCALE = 0.25


def _node_exact_radii(node: PassiveNode) -> tuple[float, float]:
    """
    Devuelve (icon_half_scene, frame_half_scene) siguiendo exactamente GetNodeTargetSize
    de PathOfBuilding-PoE2 (donde width es el semi-lado en unidades del árbol).
    """
    if node.is_ascendancy_start:
        return (24.0 * COORD_SCALE, 48.0 * COORD_SCALE)
    if node.is_jewel:
        return (76.0 * COORD_SCALE, 76.0 * COORD_SCALE)
    if node.is_keystone:
        return (82.0 * COORD_SCALE, 120.0 * COORD_SCALE)
    if node.ascendancy_name:
        if node.is_notable:
            return (54.0 * COORD_SCALE, 100.0 * COORD_SCALE)
        return (37.0 * COORD_SCALE, 80.0 * COORD_SCALE)
    if node.is_notable:
        return (54.0 * COORD_SCALE, 80.0 * COORD_SCALE)
    return (37.0 * COORD_SCALE, 54.0 * COORD_SCALE)


def _node_frame_sprite_name(node: PassiveNode, visual_state: str) -> str:
    """Devuelve el nombre exacto del sprite en frame.webp según tipo de nodo y estado."""
    if node.is_ascendancy_start:
        return "AscendancyMiddle"

    is_active = visual_state in ("alloc", "alloc_teal", "target_done", "target_done_teal", "ws1_alloc", "ws2_alloc")
    can_alloc = visual_state in ("step", "target", "search", "ws1", "ws2")

    ov_alloc, ov_path, ov_unalloc = node.custom_overlay
    if ov_unalloc:
        if is_active and ov_alloc:
            return ov_alloc
        if can_alloc and ov_path:
            return ov_path
        return ov_unalloc

    if node.ascendancy_name:
        if node.is_notable:
            return (
                "AscendancyFrameNotableAllocated"
                if is_active
                else ("AscendancyFrameNotableCanAllocate" if can_alloc else "AscendancyFrameNotableUnallocated")
            )
        return (
            "AscendancyFrameNormalAllocated"
            if is_active
            else ("AscendancyFrameNormalCanAllocate" if can_alloc else "AscendancyFrameNormalUnallocated")
        )
    if node.is_keystone:
        return (
            "KeystoneFrameAllocated"
            if is_active
            else ("KeystoneFrameCanAllocate" if can_alloc else "KeystoneFrameUnallocated")
        )
    if node.is_notable:
        return (
            "NotableFrameAllocated"
            if is_active
            else ("NotableFrameCanAllocate" if can_alloc else "NotableFrameUnallocated")
        )
    if node.is_jewel:
        return (
            "JewelFrameAllocated"
            if is_active
            else ("JewelFrameCanAllocate" if can_alloc else "JewelFrameUnallocated")
        )
    return (
        "PSSkillFrameActive"
        if is_active
        else ("PSSkillFrameHighlighted" if can_alloc else "PSSkillFrame")
    )


def _append_connector(
    path: QPainterPath,
    n1: PassiveNode,
    n2: PassiveNode,
    conn_orbit: int,
    orbit_radii: list[float],
    shift_x: float = 0.0,
    shift_y: float = 0.0,
) -> None:
    """
    Replica exacta de PassiveTreeClass:BuildConnector (PoE 2 / Mobalytics):
    - Ignora conexiones hacia nodos internos ClassStart.
    - Soporta traslación (shift_x, shift_y) para dibujar la Ascendencia activa en el medallón central (0, 0).
    - Si conn_orbit != 0, traza el arco circular menor con centro desplazado según el signo de conn_orbit.
    - Si conn_orbit == 0 pero ambos nodos comparten grupo y órbita (> 0), traza el arco sobre el centro del grupo.
    - En cualquier otro caso, traza segmento recto de centro a centro.
    """
    if n1.classes_start or n2.classes_start:
        return
    x1 = n1.x + shift_x
    y1 = n1.y + shift_y
    x2 = n2.x + shift_x
    y2 = n2.y + shift_y
    dx = x2 - x1
    dy = y2 - y1
    dist_sq = dx * dx + dy * dy
    if dist_sq <= 0.01 or dist_sq > (2500.0 * 2500.0):
        return
    dist = math.sqrt(dist_sq)

    # Caso A: Arco explícito entre nodos (conn_orbit != 0)
    if conn_orbit != 0:
        orb_idx = abs(conn_orbit)
        if orb_idx < len(orbit_radii):
            r = orbit_radii[orb_idx]
            if r > 0.0 and dist < r * 2.0:
                perp = math.sqrt(max(0.0, r * r - dist_sq * 0.25)) * (1.0 if conn_orbit > 0 else -1.0)
                cx = x1 + dx * 0.5 + perp * (dy / dist)
                cy = y1 + dy * 0.5 - perp * (dx / dist)
                deg1 = math.degrees(math.atan2(-(y1 - cy), x1 - cx))
                deg2 = math.degrees(math.atan2(-(y2 - cy), x2 - cx))
                sweep = (deg2 - deg1 + 180.0) % 360.0 - 180.0
                if abs(sweep) < 179.8:
                    rs = r * COORD_SCALE
                    rect = QRectF(cx * COORD_SCALE - rs, cy * COORD_SCALE - rs, rs * 2.0, rs * 2.0)
                    path.arcMoveTo(rect, deg1)
                    path.arcTo(rect, deg1, sweep)
                    return

    # Caso B: Misma órbita dentro del mismo grupo con conn_orbit == 0
    if (
        conn_orbit == 0
        and n1.group_id > 0
        and n1.group_id == n2.group_id
        and n1.orbit == n2.orbit
        and 0 < n1.orbit < len(orbit_radii)
    ):
        r = orbit_radii[n1.orbit]
        if r > 0.0 and dist < r * 2.0:
            cx = n1.group_x + shift_x
            cy = n1.group_y + shift_y
            deg1 = math.degrees(math.atan2(-(y1 - cy), x1 - cx))
            deg2 = math.degrees(math.atan2(-(y2 - cy), x2 - cx))
            sweep = (deg2 - deg1 + 180.0) % 360.0 - 180.0
            if abs(sweep) < 179.8:
                rs = r * COORD_SCALE
                rect = QRectF(cx * COORD_SCALE - rs, cy * COORD_SCALE - rs, rs * 2.0, rs * 2.0)
                path.arcMoveTo(rect, deg1)
                path.arcTo(rect, deg1, sweep)
                return

    # Caso C: Conexión recta
    path.moveTo(x1 * COORD_SCALE, y1 * COORD_SCALE)
    path.lineTo(x2 * COORD_SCALE, y2 * COORD_SCALE)


class _NodePixmapComposer:
    """
    Pre-compone y cachea (icono skills.webp + marco frame.webp + atenuación) en alta definición
    para que los 4.981 nodos del árbol se dibujen con 1 solo drawPixmap(QRectF) a 60 FPS.
    """

    def __init__(self, icon_mgr: IconManager) -> None:
        self.icon_mgr = icon_mgr
        self._cache: dict[tuple[str, str, bool, int, float], QPixmap] = {}

    def clear(self) -> None:
        self._cache.clear()

    def get_composited(
        self,
        node: PassiveNode,
        visual_state: str,
        hovered: bool = False,
    ) -> Optional[QPixmap]:
        icon_half, frame_half = _node_exact_radii(node)
        if frame_half <= 0:
            return None

        frame_key = _node_frame_sprite_name(node, "alloc" if hovered and visual_state == "idle" else visual_state)
        dimmed = (visual_state == "idle") and not hovered
        icon_key = "" if (node.is_jewel or node.is_ascendancy_start) else node.icon

        # Resolución de textura nítida según jerarquía del nodo
        if node.is_keystone:
            px_dim = 128
        elif node.is_notable or node.ascendancy_name or node.is_jewel:
            px_dim = 96
        else:
            px_dim = 64

        ratio = round(icon_half / frame_half, 3)
        cache_key = (icon_key, frame_key, dimmed, px_dim, ratio)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        out = QPixmap(px_dim, px_dim)
        out.fill(Qt.GlobalColor.transparent)
        p = QPainter(out)
        p.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )

        center = px_dim * 0.5
        icon_r_px = center * ratio

        # 1. Disco interior opaco + icono recortado en círculo exacto (evita que las líneas se transparenten)
        if not node.is_ascendancy_start:
            disc_r = icon_r_px * (0.86 if node.is_jewel else 0.96)
            disc_rect = QRectF(center - disc_r, center - disc_r, disc_r * 2.0, disc_r * 2.0)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(QColor("#08080c")))
            p.drawEllipse(disc_rect)

            if icon_key:
                ic_sz = max(20, int(round(icon_r_px * 2.0)))
                icon_pm = self.icon_mgr.get_tree_sprite(
                    "skills.webp", icon_key, target_size=(ic_sz, ic_sz), circular_mask=False
                )
                if icon_pm is not None and not icon_pm.isNull():
                    p.save()
                    clip = QPainterPath()
                    clip.addEllipse(disc_rect)
                    p.setClipPath(clip)
                    p.drawPixmap(
                        disc_rect,
                        icon_pm,
                        QRectF(0, 0, icon_pm.width(), icon_pm.height()),
                    )
                    if dimmed:
                        # Misma atenuación halfGray de PoB2/Mobalytics para nodos no asignados
                        p.fillRect(disc_rect, QColor(6, 6, 10, 118))
                    p.restore()

        # 2. Marco oficial de PoE 2 encima
        frame_pm = self.icon_mgr.get_tree_sprite(
            "frame.webp", frame_key, target_size=(px_dim, px_dim), circular_mask=False
        )
        if frame_pm is not None and not frame_pm.isNull():
            p.save()
            if dimmed and not node.is_notable and not node.is_keystone:
                p.setOpacity(0.82)
            elif dimmed:
                p.setOpacity(0.90)
            p.drawPixmap(
                QRectF(0, 0, px_dim, px_dim),
                frame_pm,
                QRectF(0, 0, frame_pm.width(), frame_pm.height()),
            )
            p.restore()
        else:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor("#7d6239" if dimmed else "#facc15"), 2.2))
            p.drawEllipse(QRectF(3, 3, px_dim - 6, px_dim - 6))

        p.end()
        self._cache[cache_key] = out
        return out


class _InteractiveTreeCanvas(QGraphicsView):
    def __init__(self, scene: QGraphicsScene, parent: Optional[QWidget] = None) -> None:
        super().__init__(scene, parent)
        self.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.TextAntialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.MinimalViewportUpdate)
        self.setCacheMode(QGraphicsView.CacheModeFlag.CacheBackground)
        self.setOptimizationFlags(
            QGraphicsView.OptimizationFlag.DontAdjustForAntialiasing
            | QGraphicsView.OptimizationFlag.DontSavePainterState
        )
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setBackgroundBrush(QBrush(QColor("#050509")))
        self.setFrameShape(QFrame.Shape.NoFrame)

    def wheelEvent(self, event: QWheelEvent) -> None:
        angle = event.angleDelta().y()
        if angle == 0:
            return
        cur_scale = self.transform().m11()
        if angle > 0 and cur_scale < 3.6:
            self.scale(1.22, 1.22)
        elif angle < 0 and cur_scale > 0.055:
            self.scale(1.0 / 1.22, 1.0 / 1.22)


class _RichPassiveNodeItem(QGraphicsItem):
    """Nodo interactivo 1:1 con dibujo sub-píxel QRectF desde _NodePixmapComposer."""

    def __init__(
        self,
        node: PassiveNode,
        composer: _NodePixmapComposer,
        on_toggle_target: Callable[[PassiveNode], None],
        on_select: Optional[Callable[[PassiveNode], None]] = None,
    ) -> None:
        super().__init__()
        self.node = node
        self.composer = composer
        self.on_toggle_target = on_toggle_target
        self.on_select = on_select

        self.icon_half, self.frame_half = _node_exact_radii(node)
        self.radius = self.frame_half

        self.setPos(node.x * COORD_SCALE, node.y * COORD_SCALE)
        self.setAcceptHoverEvents(True)

        self.visual_state: str = "idle"
        self._hovered: bool = False
        self._tooltip_status: str = "No asignado"
        self._tooltip_dirty: bool = True

    def boundingRect(self) -> QRectF:
        pad = 6.0
        r = self.frame_half + pad
        return QRectF(-r, -r, r * 2.0, r * 2.0)

    def _ensure_tooltip(self) -> None:
        if not self._tooltip_dirty:
            return
        nd = self.node
        kind_txt = (
            f"Ascendencia ({nd.ascendancy_name})"
            if nd.ascendancy_name
            else (
                "Keystone"
                if nd.is_keystone
                else (
                    "Notable"
                    if nd.is_notable
                    else ("Engarce de Joya" if nd.is_jewel else ("Atributo" if nd.is_attribute else "Nodo Menor"))
                )
            )
        )
        stats_txt = "\n".join(f"• {s}" for s in nd.stats) if nd.stats else "(Nodo de conexión)"
        self.setToolTip(
            f"{nd.name or 'Nodo'} [{kind_txt}]\n"
            f"Estado: {self._tooltip_status}\n"
            f"------------------\n{stats_txt}"
        )
        self._tooltip_dirty = False

    def hoverEnterEvent(self, event) -> None:
        self._ensure_tooltip()
        self._hovered = True
        self.update()
        super().hoverEnterEvent(event)

    def hoverLeaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().hoverLeaveEvent(event)

    def paint(self, painter: QPainter, option, widget=None) -> None:
        fh = self.frame_half
        st = self.visual_state

        # Halos sutiles y ajustados al borde real del marco (sin invadir nodos vecinos)
        if st in ("alloc", "target_done"):
            halo_r = fh + 2.2
            painter.setBrush(QBrush(QColor(34, 197, 94, 72)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QRectF(-halo_r, -halo_r, halo_r * 2.0, halo_r * 2.0))
        elif st in ("alloc_teal", "target_done_teal"):
            halo_r = fh + 2.2
            painter.setBrush(QBrush(QColor(45, 212, 191, 82)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QRectF(-halo_r, -halo_r, halo_r * 2.0, halo_r * 2.0))
        elif st in ("ws1", "ws1_alloc"):
            halo_r = fh + 3.4
            painter.setBrush(QBrush(QColor(239, 68, 68, 135 if st == "ws1_alloc" else 102)))
            painter.setPen(QPen(QColor("#f87171"), 2.0))
            painter.drawEllipse(QRectF(-halo_r, -halo_r, halo_r * 2.0, halo_r * 2.0))
        elif st in ("ws2", "ws2_alloc"):
            halo_r = fh + 3.4
            painter.setBrush(QBrush(QColor(34, 197, 94, 135 if st == "ws2_alloc" else 102)))
            painter.setPen(QPen(QColor("#4ade80"), 2.0))
            painter.drawEllipse(QRectF(-halo_r, -halo_r, halo_r * 2.0, halo_r * 2.0))
        elif st == "target":
            halo_r = fh + 3.4
            painter.setBrush(QBrush(QColor(245, 158, 11, 88)))
            painter.setPen(QPen(QColor(253, 224, 71, 210), 1.6))
            painter.drawEllipse(QRectF(-halo_r, -halo_r, halo_r * 2.0, halo_r * 2.0))
        elif st == "step":
            halo_r = fh + 1.8
            painter.setBrush(QBrush(QColor(250, 204, 21, 62)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QRectF(-halo_r, -halo_r, halo_r * 2.0, halo_r * 2.0))
        elif st == "search":
            halo_r = fh + 4.5
            painter.setBrush(QBrush(QColor(56, 189, 248, 95)))
            painter.setPen(QPen(QColor("#38bdf8"), 2.2))
            painter.drawEllipse(QRectF(-halo_r, -halo_r, halo_r * 2.0, halo_r * 2.0))

        pm = self.composer.get_composited(self.node, st, hovered=self._hovered)
        if pm is not None and not pm.isNull():
            target_rect = QRectF(-fh, -fh, fh * 2.0, fh * 2.0)
            painter.drawPixmap(
                target_rect,
                pm,
                QRectF(0.0, 0.0, float(pm.width()), float(pm.height())),
            )

        if self._hovered:
            hr = fh + 1.5
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(255, 248, 220, 180), 1.3))
            painter.drawEllipse(QRectF(-hr, -hr, hr * 2.0, hr * 2.0))

    def mousePressEvent(self, event) -> None:
        if self.on_select is not None:
            self.on_select(self.node)
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if self.node.name and (
            self.node.is_notable or self.node.is_keystone or self.node.ascendancy_name
        ):
            self.on_toggle_target(self.node)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class PassiveTreeViewerWidget(QWidget):
    def __init__(
        self,
        tree_graph: PassiveTreeGraph,
        icon_mgr: IconManager,
        on_toggle_stage_passive: Callable[[str], None],
        on_manual_toggle_node: Optional[Callable[[int, bool], None]] = None,
        on_rescan_log: Optional[Callable[[], None]] = None,
        on_toggle_trace_mode: Optional[Callable[[bool], None]] = None,
        on_set_node_weapon_set: Optional[Callable[[int, int], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.tree_graph = tree_graph
        self.icon_mgr = icon_mgr
        self.composer = _NodePixmapComposer(icon_mgr)
        self.on_toggle_stage_passive = on_toggle_stage_passive
        self.on_manual_toggle_node = on_manual_toggle_node
        self.on_rescan_log = on_rescan_log
        self.on_toggle_trace_mode = on_toggle_trace_mode
        self.on_set_node_weapon_set = on_set_node_weapon_set

        self._base_built: bool = False
        self._show_ascendancies: bool = False
        self._show_step_numbers: bool = True
        self._show_full_build_tree: bool = False

        self._center_art_items: list[QGraphicsItem] = []
        self._asc_art_items: list[tuple[str, QGraphicsItem]] = []
        self._outer_asc_edge_items: dict[str, QGraphicsPathItem] = {}
        self._center_asc_shadow_item: Optional[QGraphicsPathItem] = None
        self._center_asc_edge_item: Optional[QGraphicsPathItem] = None
        self._watermark_items: list[tuple[int, bool, QGraphicsPixmapItem]] = []
        self._node_items: dict[int, _RichPassiveNodeItem] = {}
        self._active_center_asc_low: str = ""
        self._active_center_shift: tuple[float, float] = (0.0, 0.0)

        # Fases/QOL
        self._phase_mode: str = "current"  # current|up_to_current|stage_only|up_to_stage|full
        self._phase_stage_index: int = 0
        self._step_chunk_limit: int = 0
        self._full_stage_path: list[int] = []

        self._alloc_glow_item: Optional[QGraphicsPathItem] = None
        self._alloc_edge_item: Optional[QGraphicsPathItem] = None
        self._path_glow_item: Optional[QGraphicsPathItem] = None
        self._path_edge_item: Optional[QGraphicsPathItem] = None
        self._ws1_glow_item: Optional[QGraphicsPathItem] = None
        self._ws1_edge_item: Optional[QGraphicsPathItem] = None
        self._ws2_glow_item: Optional[QGraphicsPathItem] = None
        self._ws2_edge_item: Optional[QGraphicsPathItem] = None
        self._step_badges: list[QGraphicsItem] = []

        self._weapon_set_view: str = "all"  # all | set1 | set2 | base
        self._last_char: Optional[CharacterState] = None
        self._last_build: Optional[BuildGuide] = None
        self._last_stage: Optional[BuildStage] = None
        self._last_allocated: set[int] = set()
        self._last_passives_missing: bool = False
        self._last_path: list[int] = []
        self._last_asc_path: list[int] = []
        self._last_targets: set[int] = set()
        self._last_asc_targets: list[int] = []
        self._last_ws1_targets: set[int] = set()
        self._last_ws2_targets: set[int] = set()
        self._last_ws1_path: list[int] = []
        self._last_ws2_path: list[int] = []
        self._last_cls_name: str = ""
        self._last_asc_name: str = ""
        self._search_matches: set[int] = set()
        self._selected_node_id: Optional[int] = None
        self._did_initial_focus: bool = False
        self._pending_sprite_rebuild: bool = False
        self._outer_asc_art_loaded: bool = False
        self._pending_search_text: str = ""

        self._sprite_rebuild_timer = QTimer(self)
        self._sprite_rebuild_timer.setSingleShot(True)
        self._sprite_rebuild_timer.setInterval(250)
        self._sprite_rebuild_timer.timeout.connect(self._flush_sprites_rebuild)

        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(150)
        self._search_timer.timeout.connect(self._apply_search_filter)

        if hasattr(self.icon_mgr, "tree_sprites_updated"):
            self.icon_mgr.tree_sprites_updated.connect(self._on_sprites_downloaded)
        else:
            self.icon_mgr.assets_updated.connect(self._on_sprites_downloaded)
        self._build_ui()

    def reset_initial_focus(self) -> None:
        """Permite volver a centrar el árbol al cambiar de build o personaje."""
        self._did_initial_focus = False

    def disconnect_signals(self) -> None:
        try:
            if hasattr(self.icon_mgr, "tree_sprites_updated"):
                self.icon_mgr.tree_sprites_updated.disconnect(self._on_sprites_downloaded)
            else:
                self.icon_mgr.assets_updated.disconnect(self._on_sprites_downloaded)
        except Exception:
            pass

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._pending_sprite_rebuild and self._base_built:
            self._pending_sprite_rebuild = False
            self._flush_sprites_rebuild()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        bar = QFrame()
        bar.setObjectName("Card")
        b_lay = QHBoxLayout(bar)
        b_lay.setContentsMargins(10, 7, 10, 7)
        b_lay.setSpacing(7)

        b_lay.addWidget(QLabel("Buscar:"))
        self.txt_search = QLineEdit()
        self.txt_search.setPlaceholderText("Nodo o stat (ej: crit, cold, jewel, spell...)")
        self.txt_search.textChanged.connect(self._on_search_changed)
        self.txt_search.returnPressed.connect(self._focus_first_search_match)
        b_lay.addWidget(self.txt_search, 1)

        btn_find = QPushButton("Ir")
        btn_find.clicked.connect(self._focus_first_search_match)
        b_lay.addWidget(btn_find)

        btn_focus_next = QPushButton("Siguiente paso")
        btn_focus_next.setObjectName("PrimaryBtn")
        btn_focus_next.setToolTip("Centra el próximo nodo de tu ruta (atajo: N)")
        btn_focus_next.clicked.connect(self.center_on_next_step)
        b_lay.addWidget(btn_focus_next)

        btn_focus_me = QPushButton("Mi árbol")
        btn_focus_me.setToolTip("Centra en los nodos asignados detectados")
        btn_focus_me.clicked.connect(self.center_on_allocated)
        b_lay.addWidget(btn_focus_me)

        self.btn_mark_alloc = QPushButton("Marcar/Desmarcar")
        self.btn_mark_alloc.setToolTip("Clic en un nodo del mapa y luego este botón para marcarlo/desmarcarlo manualmente (solo IDs reales).")
        self.btn_mark_alloc.clicked.connect(self._toggle_manual_alloc_selected)
        b_lay.addWidget(self.btn_mark_alloc)

        self.btn_cycle_weapon_set = QPushButton("⚔️ Set 1/2")
        self.btn_cycle_weapon_set.setToolTip(
            "Clic en un nodo del mapa y luego aquí para alternar su conjunto: Base -> 🔴 Arma 1 (Rojo) -> 🟢 Arma 2 (Verde)"
        )
        self.btn_cycle_weapon_set.clicked.connect(self._cycle_selected_weapon_set)
        b_lay.addWidget(self.btn_cycle_weapon_set)

        self.btn_toggle_numbers = QPushButton("Números")
        self.btn_toggle_numbers.setCheckable(True)
        self.btn_toggle_numbers.setChecked(True)
        self.btn_toggle_numbers.setToolTip("Mostrar/ocultar números de orden sobre la ruta")
        self.btn_toggle_numbers.toggled.connect(self._on_toggle_step_numbers)
        b_lay.addWidget(self.btn_toggle_numbers)

        self.btn_toggle_asc = QPushButton("Otras Asc.")
        self.btn_toggle_asc.setCheckable(True)
        self.btn_toggle_asc.setChecked(False)
        self.btn_toggle_asc.setToolTip("Mostrar/ocultar otras ascendencias")
        self.btn_toggle_asc.toggled.connect(self._on_toggle_ascendancies)
        b_lay.addWidget(self.btn_toggle_asc)

        self.btn_trace_mode = QPushButton("👁️ Calco")
        self.btn_trace_mode.setCheckable(True)
        self.btn_trace_mode.setToolTip(
            "Modo Calco (~48% opacidad): deja ver el árbol real de PoE 2 debajo de la ruta dorada para copiar nodos 1:1 (F8 para Click-Through)"
        )
        self.btn_trace_mode.toggled.connect(self._on_trace_mode_toggled)
        b_lay.addWidget(self.btn_trace_mode)

        btn_rescan = QPushButton("Releer log")
        btn_rescan.setToolTip("Relee Client.txt para detectar pasivas ya asignadas (si el monitoreo en vivo se inició tarde).")
        btn_rescan.clicked.connect(self._on_rescan_log_clicked)
        b_lay.addWidget(btn_rescan)

        root.addWidget(bar)

        # Barra visual de etapas/partes en orden cronológico + selector de tramo de pasos
        phase_strip = QFrame()
        phase_strip.setObjectName("Card")
        ps_lay = QHBoxLayout(phase_strip)
        ps_lay.setContentsMargins(10, 6, 10, 6)
        ps_lay.setSpacing(6)

        lbl_parts = QLabel("<b style='color:#d6c7ab;font-size:11px;'>PARTES:</b>")
        ps_lay.addWidget(lbl_parts)

        self.tree_stage_pills_wrap = QWidget()
        self.tree_stage_pills_lay = QHBoxLayout(self.tree_stage_pills_wrap)
        self.tree_stage_pills_lay.setContentsMargins(0, 0, 0, 0)
        self.tree_stage_pills_lay.setSpacing(5)
        ps_lay.addWidget(self.tree_stage_pills_wrap, 1)

        ps_lay.addWidget(QLabel("<span style='color:#bfb5a4;font-size:11px;'>Ver tramo:</span>"))
        self.cmb_step_chunk = QComboBox()
        self.cmb_step_chunk.setToolTip("Limita cuántos pasos dorados se resaltan a la vez en el mapa para avanzar por partes.")
        self.cmb_step_chunk.addItem("Todos", 0)
        self.cmb_step_chunk.addItem("Próximos 5", 5)
        self.cmb_step_chunk.addItem("Próximos 10", 10)
        self.cmb_step_chunk.addItem("Próximos 15", 15)
        self.cmb_step_chunk.addItem("Próximos 25", 25)
        self.cmb_step_chunk.currentIndexChanged.connect(self._on_step_chunk_changed)
        ps_lay.addWidget(self.cmb_step_chunk)

        ps_lay.addWidget(QLabel("<span style='color:#bfb5a4;font-size:11px;'>Conjunto:</span>"))
        self.cmb_weapon_set_view = QComboBox()
        self.cmb_weapon_set_view.setToolTip(
            "Filtra los Puntos de Conjunto de Arma: Arma 1 en Rojo, Arma 2 en Verde o Solo Base compartida."
        )
        self.cmb_weapon_set_view.addItem("Todos (1+2)", "all")
        self.cmb_weapon_set_view.addItem("🔴 Base + Arma 1", "set1")
        self.cmb_weapon_set_view.addItem("🟢 Base + Arma 2", "set2")
        self.cmb_weapon_set_view.addItem("⚪ Solo Base", "base")
        self.cmb_weapon_set_view.currentIndexChanged.connect(self._on_weapon_set_view_changed)
        ps_lay.addWidget(self.cmb_weapon_set_view)

        root.addWidget(phase_strip)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        self.scene = QGraphicsScene(self)
        self.scene.setBspTreeDepth(10)
        self.canvas = _InteractiveTreeCanvas(self.scene)
        self.canvas.setBackgroundBrush(QBrush(QColor("#0a0a0d")))
        self.canvas.setFrameShape(QFrame.Shape.NoFrame)
        splitter.addWidget(self.canvas)

        side = QFrame()
        side.setObjectName("Card")
        side.setMinimumWidth(270)
        side.setMaximumWidth(340)
        s_lay = QVBoxLayout(side)
        s_lay.setContentsMargins(10, 10, 10, 10)
        s_lay.setSpacing(7)

        self.lbl_summary = QLabel("<b>árbol por fases</b>")
        self.lbl_summary.setWordWrap(True)
        s_lay.addWidget(self.lbl_summary)

        self.cmb_phase_mode = QComboBox()
        self.cmb_phase_mode.addItem("Solo etapa/parte actual (recomendado)", "current")
        self.cmb_phase_mode.addItem("Hasta etapa actual (por nivel)", "up_to_current")
        self.cmb_phase_mode.addItem("Solo fase/acto elegido", "stage_only")
        self.cmb_phase_mode.addItem("Hasta fase/acto elegido (por nivel)", "up_to_stage")
        self.cmb_phase_mode.addItem("Build completa", "full")
        self.cmb_phase_mode.currentIndexChanged.connect(self._on_phase_mode_changed)
        s_lay.addWidget(self.cmb_phase_mode)

        self.cmb_phase_stage = QComboBox()
        self.cmb_phase_stage.setToolTip("Elige la fase/acto objetivo (ej. Acto 4, Acto 5). Muestra ruta hasta esa fase o solo esa fase.")
        self.cmb_phase_stage.currentIndexChanged.connect(self._on_phase_stage_changed)
        self.cmb_phase_stage.setVisible(False)
        s_lay.addWidget(self.cmb_phase_stage)

        self.tree_progress = QProgressBar()
        self.tree_progress.setObjectName("TreeProgress")
        self.tree_progress.setFixedHeight(16)
        self.tree_progress.setFormat("%v/%m")
        s_lay.addWidget(self.tree_progress)

        self.lbl_phase_detail = QLabel("")
        self.lbl_phase_detail.setWordWrap(True)
        self.lbl_phase_detail.setStyleSheet("color:#d8d2c8; font-size:11px;")
        s_lay.addWidget(self.lbl_phase_detail)

        self.lbl_tree_status = QLabel("")
        self.lbl_tree_status.setWordWrap(True)
        self.lbl_tree_status.setStyleSheet("color:#b8b1a4; font-size:10px;")
        s_lay.addWidget(self.lbl_tree_status)

        self.next_step_card = QFrame()
        self.next_step_card.setObjectName("NextStepCard")
        nc_lay = QVBoxLayout(self.next_step_card)
        nc_lay.setContentsMargins(9, 7, 9, 7)
        nc_lay.setSpacing(4)
        self.lbl_next_step_title = QLabel("Siguiente paso")
        self.lbl_next_step_title.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_next_step_title.setWordWrap(True)
        nc_lay.addWidget(self.lbl_next_step_title)
        self.lbl_next_step_detail = QLabel("")
        self.lbl_next_step_detail.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_next_step_detail.setWordWrap(True)
        nc_lay.addWidget(self.lbl_next_step_detail)
        s_lay.addWidget(self.next_step_card)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        btn_center_next = QPushButton("Ver siguiente")
        btn_center_next.setObjectName("PrimaryBtn")
        btn_center_next.clicked.connect(self.center_on_next_step)
        btn_row.addWidget(btn_center_next, 1)
        btn_rescan2 = QPushButton("Releer log")
        btn_rescan2.setToolTip("Relee Client.txt completo para detectar pasivas ya asignadas.")
        btn_rescan2.clicked.connect(self._on_rescan_log_clicked)
        btn_row.addWidget(btn_rescan2)
        s_lay.addLayout(btn_row)

        self.lst_steps = QListWidget()
        self.lst_steps.itemClicked.connect(self._on_step_item_clicked)
        s_lay.addWidget(self.lst_steps, 1)

        splitter.addWidget(side)
        splitter.setStretchFactor(0, 5)
        splitter.setStretchFactor(1, 1)
        root.addWidget(splitter, 1)

        # Atajos de teclado (QOL) — confinados al Árbol Pasivo para no robar teclas al escribir en otras pestañas
        for key, cb in (("N", self._shortcut_next_step), ("B", self._shortcut_toggle_full_build), ("F", self._fit_overview)):
            sc = QShortcut(QKeySequence(key), self)
            sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(cb)
        self.lbl_tree_status.setToolTip("Atajos: <b>N</b> siguiente · <b>B</b> build completa · <b>F</b> vista completa.")

    def _on_sprites_downloaded(self) -> None:
        if not self._base_built:
            return
        if not self.isVisible():
            self._pending_sprite_rebuild = True
            return
        self._sprite_rebuild_timer.start()

    def _flush_sprites_rebuild(self) -> None:
        if not self._base_built:
            return
        self._pending_sprite_rebuild = False
        if hasattr(self.icon_mgr, "clear_tree_pixmap_caches"):
            self.icon_mgr.clear_tree_pixmap_caches()
        self.composer.clear()
        self._outer_asc_art_loaded = False
        self._rebuild_background_artwork()
        self._rebuild_cluster_watermarks()
        self._redraw_highlights(self._last_asc_targets)
        self.canvas.viewport().update()

    def _on_toggle_step_numbers(self, checked: bool) -> None:
        self._show_step_numbers = checked
        self._redraw_highlights(self._last_asc_targets)

    @staticmethod
    def _ordered_stage_entries(stages: list[BuildStage]) -> list[tuple[int, BuildStage]]:
        """Devuelve [(indice_original, stage), ...] ordenados cronológicamente por nivel."""
        return sorted(
            enumerate(stages),
            key=lambda pair: (int(pair[1].min_level), int(pair[1].max_level), pair[0]),
        )

    @staticmethod
    def _stage_has_explicit_ids(stage: Optional[BuildStage]) -> bool:
        if stage is None:
            return False
        return any("Nodos Árbol IDs" in str(ln) for ln in (getattr(stage, "passives", []) or []))

    def _rebuild_stage_pills(self, stages: list[BuildStage], cur_idx: int) -> None:
        if not hasattr(self, "tree_stage_pills_lay"):
            return
        _clear_layout(self.tree_stage_pills_lay)
        if not stages:
            self.tree_stage_pills_lay.addWidget(QLabel("<i>Sin etapas</i>"))
            self.tree_stage_pills_lay.addStretch(1)
            return

        mode = self._phase_mode
        active_orig_idx = cur_idx if mode in ("current", "up_to_current") else self._phase_stage_index
        for orig_idx, st in self._ordered_stage_entries(stages):
            short_name = re.sub(r"\s*\([^)]*\)\s*", "", str(st.name or "")).strip()
            if len(short_name) > 22:
                short_name = short_name[:21] + "…"
            txt = f"{short_name} ({st.min_level}-{st.max_level})" if short_name else f"Nv {st.min_level}-{st.max_level}"
            is_active = (mode != "full") and (orig_idx == active_orig_idx)
            btn = QPushButton(txt.replace("&", "&&"))
            btn.setObjectName("StagePillActive" if is_active else "StagePill")
            btn.setToolTip(f"{st.name} (Nv {st.min_level}-{st.max_level}) — Clic para ver solo esta parte del árbol")
            btn.clicked.connect(lambda _=False, idx=orig_idx: self._on_tree_pill_clicked(idx))
            self.tree_stage_pills_lay.addWidget(btn)

        btn_all = QPushButton("🌟 Completa")
        btn_all.setObjectName("StagePillActive" if mode == "full" else "StagePill")
        btn_all.setToolTip("Ver todos los nodos de todas las etapas combinados")
        btn_all.clicked.connect(lambda _=False: self._on_tree_pill_clicked(-1))
        self.tree_stage_pills_lay.addWidget(btn_all)
        self.tree_stage_pills_lay.addStretch(1)

    def _on_tree_pill_clicked(self, orig_idx: int) -> None:
        if orig_idx < 0:
            self._phase_mode = "full"
            self._show_full_build_tree = True
            target_mode = "full"
        else:
            self._phase_mode = "stage_only"
            self._phase_stage_index = orig_idx
            self._show_full_build_tree = False
            target_mode = "stage_only"
        if hasattr(self, "cmb_phase_mode"):
            pos = self.cmb_phase_mode.findData(target_mode)
            if pos >= 0:
                self.cmb_phase_mode.blockSignals(True)
                self.cmb_phase_mode.setCurrentIndex(pos)
                self.cmb_phase_mode.blockSignals(False)
        self._sync_phase_controls()
        if self._last_char is not None:
            self.refresh_tree_state(self._last_char, self._last_build, self._last_stage)

    def _on_step_chunk_changed(self, _idx: int = 0) -> None:
        try:
            self._step_chunk_limit = int(self.cmb_step_chunk.currentData() or 0)
        except Exception:
            self._step_chunk_limit = 0
        if self._last_char is not None:
            self.refresh_tree_state(self._last_char, self._last_build, self._last_stage)

    def _sync_phase_controls(self) -> None:
        # Actualiza selector de fases segun la build/etapa actual.
        if not hasattr(self, "cmb_phase_stage"):
            return
        self.cmb_phase_stage.blockSignals(True)
        self.cmb_phase_stage.clear()
        stages = list(self._last_build.stages) if self._last_build and self._last_build.stages else []
        cur_idx = 0
        if self._last_build and self._last_stage:
            for i, st in enumerate(stages):
                if st.id == self._last_stage.id:
                    cur_idx = i
                    break
        ordered = self._ordered_stage_entries(stages)
        for rank, (orig_idx, st) in enumerate(ordered, start=1):
            label = f"{rank}. {st.name} (Nv {st.min_level}-{st.max_level})"
            self.cmb_phase_stage.addItem(label, orig_idx)
        if stages:
            if self._phase_stage_index < 0 or self._phase_stage_index >= len(stages):
                self._phase_stage_index = cur_idx
            if self._phase_mode in ("up_to_current", "current"):
                self._phase_stage_index = cur_idx
            sel_pos = self.cmb_phase_stage.findData(self._phase_stage_index)
            self.cmb_phase_stage.setCurrentIndex(sel_pos if sel_pos >= 0 else 0)
        self.cmb_phase_stage.blockSignals(False)
        show_stage = self._phase_mode in ("stage_only", "up_to_stage")
        self.cmb_phase_stage.setVisible(show_stage)
        self._rebuild_stage_pills(stages, cur_idx)

    def _on_phase_mode_changed(self, _idx: int = 0) -> None:
        mode = str(self.cmb_phase_mode.currentData() or "current")
        self._phase_mode = mode
        self._show_full_build_tree = (mode == "full")
        self._sync_phase_controls()
        if self._last_char is not None:
            self.refresh_tree_state(self._last_char, self._last_build, self._last_stage)

    def _on_phase_stage_changed(self, _idx: int = 0) -> None:
        try:
            data = self.cmb_phase_stage.currentData()
            self._phase_stage_index = int(data) if data is not None else max(0, self.cmb_phase_stage.currentIndex())
        except Exception:
            self._phase_stage_index = max(0, self.cmb_phase_stage.currentIndex())
        if self._last_char is not None:
            self.refresh_tree_state(self._last_char, self._last_build, self._last_stage)

    def _on_trace_mode_toggled(self, checked: bool) -> None:
        if self.on_toggle_trace_mode is not None:
            self.on_toggle_trace_mode(bool(checked))

    def set_trace_mode_active(self, active: bool) -> None:
        if hasattr(self, "btn_trace_mode"):
            self.btn_trace_mode.blockSignals(True)
            self.btn_trace_mode.setChecked(bool(active))
            self.btn_trace_mode.blockSignals(False)

    def _on_rescan_log_clicked(self) -> None:
        if self.on_rescan_log is not None:
            try:
                self.on_rescan_log()
                self.lbl_tree_status.setText(self.lbl_tree_status.text() + " | Log releído.")
            except Exception:
                pass


    def _on_toggle_ascendancies(self, checked: bool) -> None:
        self._show_ascendancies = checked
        if checked and self._base_built and not self._outer_asc_art_loaded:
            self._rebuild_background_artwork()
        self._apply_ascendancy_visibility()
        if checked:
            self.fit_overview(include_ascendancies=True)

    def _sync_active_center_ascendancy(self) -> None:
        """
        Traslada dinámicamente los nodos y conectores de la Ascendencia activa del personaje/build
        al medallón central (0, 0), exactamente como PoE 2 en el juego y Mobalytics.
        """
        asc_meta = self.tree_graph.get_ascendancy_meta(self._last_asc_name)
        if asc_meta is None:
            # Si solo tenemos clase base pero Client.txt ya registró algún punto de Ascendencia, detectarla
            for aid in self._last_allocated:
                nd = self.tree_graph.nodes.get(aid)
                if nd and nd.ascendancy_name:
                    asc_meta = self.tree_graph.get_ascendancy_meta(nd.ascendancy_name)
                    if asc_meta is not None:
                        break
        if asc_meta is None and self._last_cls_name:
            # Respaldo: primera Ascendencia oficial de la clase activa
            cls_low = self._last_cls_name.strip().lower()
            for cl in self.tree_graph.classes_visual:
                if str(cl.get("name", "")).lower() == cls_low:
                    ascs = cl.get("ascendancies") or []
                    if ascs:
                        asc_meta = self.tree_graph.get_ascendancy_meta(str(ascs[0].get("name", "")))
                    break

        new_asc_low = str(asc_meta.get("name", "")).lower() if asc_meta else ""
        shift_x = -float(asc_meta.get("x", 0.0)) if asc_meta else 0.0
        shift_y = -float(asc_meta.get("y", 0.0)) if asc_meta else 0.0

        self._active_center_asc_low = new_asc_low
        self._active_center_shift = (shift_x, shift_y)

        # Actualizar posiciones de los nodos de Ascendencia: la activa va al centro (0, 0), las otras a sus islas externas
        for item in self._node_items.values():
            nd = item.node
            if not nd.ascendancy_name:
                continue
            if nd.ascendancy_name.lower() == new_asc_low:
                item.setPos((nd.x + shift_x) * COORD_SCALE, (nd.y + shift_y) * COORD_SCALE)
            else:
                item.setPos(nd.x * COORD_SCALE, nd.y * COORD_SCALE)

        # Reconstruir las aristas base de la Ascendencia activa en el medallón central (0, 0)
        center_asc_path = QPainterPath()
        if new_asc_low:
            orbit_radii = self.tree_graph.orbit_radii
            for s_id, d_id, conn_orb in self.tree_graph.connectors:
                n1 = self.tree_graph.nodes.get(s_id)
                n2 = self.tree_graph.nodes.get(d_id)
                if not n1 or not n2:
                    continue
                if n1.ascendancy_name.lower() == new_asc_low and n2.ascendancy_name.lower() == new_asc_low:
                    _append_connector(
                        center_asc_path, n1, n2, conn_orb, orbit_radii, shift_x=shift_x, shift_y=shift_y
                    )

        if self._center_asc_shadow_item is not None:
            self._center_asc_shadow_item.setPath(center_asc_path)
        if self._center_asc_edge_item is not None:
            self._center_asc_edge_item.setPath(center_asc_path)

        self._apply_ascendancy_visibility()

    def _apply_ascendancy_visibility(self) -> None:
        vis_outer = self._show_ascendancies
        active_low = self._active_center_asc_low

        for asc_low, it in self._asc_art_items:
            it.setVisible(vis_outer and asc_low != active_low)
        for asc_low, edge_it in self._outer_asc_edge_items.items():
            edge_it.setVisible(vis_outer and asc_low != active_low)
        for _gid, is_asc_wm, wm_item in self._watermark_items:
            if is_asc_wm:
                wm_item.setVisible(vis_outer)
        for item in self._node_items.values():
            asc_nm = item.node.ascendancy_name
            if asc_nm:
                if asc_nm.lower() == active_low:
                    item.setVisible(True)
                else:
                    item.setVisible(vis_outer)

    def _ensure_scene_initialized(self) -> None:
        if self._base_built:
            return
        self.tree_graph.ensure_loaded()

        # 1. Trazar conexiones del árbol principal en celdas espaciales (para culling BSP rápido)
        cell_size = 600.0
        main_edge_cells: dict[tuple[int, int], QPainterPath] = {}
        asc_paths_by_name: dict[str, QPainterPath] = {}
        orbit_radii = self.tree_graph.orbit_radii

        for s_id, d_id, conn_orb in self.tree_graph.connectors:
            n1 = self.tree_graph.nodes.get(s_id)
            n2 = self.tree_graph.nodes.get(d_id)
            if not n1 or not n2:
                continue
            if n1.classes_start or n2.classes_start:
                continue
            asc_nm = (n1.ascendancy_name or n2.ascendancy_name).lower()
            if asc_nm:
                target_path = asc_paths_by_name.setdefault(asc_nm, QPainterPath())
            else:
                cell_key = (
                    int((n1.x * COORD_SCALE) // cell_size),
                    int((n1.y * COORD_SCALE) // cell_size),
                )
                target_path = main_edge_cells.setdefault(cell_key, QPainterPath())
            _append_connector(target_path, n1, n2, conn_orb, orbit_radii)

        main_edge_pen = QPen(
            QColor(102, 83, 53, 180),
            3.4,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        for cell_path in main_edge_cells.values():
            main_bg_item = QGraphicsPathItem(cell_path)
            main_bg_item.setPen(main_edge_pen)
            main_bg_item.setZValue(1)
            self.scene.addItem(main_bg_item)

        self._outer_asc_edge_items.clear()
        for asc_low, apath in asc_paths_by_name.items():
            asc_bg_item = QGraphicsPathItem(apath)
            asc_bg_item.setPen(
                QPen(
                    QColor(112, 90, 58, 185),
                    3.4,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                )
            )
            asc_bg_item.setZValue(1)
            self.scene.addItem(asc_bg_item)
            self._outer_asc_edge_items[asc_low] = asc_bg_item

        # Aristas de la Ascendencia activa trasladadas al medallón central (con borde oscuro para contraste sobre el arte)
        self._center_asc_shadow_item = QGraphicsPathItem()
        self._center_asc_shadow_item.setPen(
            QPen(
                QColor(6, 6, 10, 205),
                8.2,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
        )
        self._center_asc_shadow_item.setZValue(1.4)
        self.scene.addItem(self._center_asc_shadow_item)

        self._center_asc_edge_item = QGraphicsPathItem()
        self._center_asc_edge_item.setPen(
            QPen(
                QColor(156, 128, 82, 225),
                3.8,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
        )
        self._center_asc_edge_item.setZValue(1.6)
        self.scene.addItem(self._center_asc_edge_item)

        # 2. Capas luminosas para pasivas ya asignadas (Verde) y ruta de la build (Dorado Mobalytics)
        self._alloc_glow_item = QGraphicsPathItem()
        self._alloc_glow_item.setPen(
            QPen(
                QColor(34, 197, 94, 95),
                15.0,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
        )
        self._alloc_glow_item.setZValue(3)
        self.scene.addItem(self._alloc_glow_item)

        self._alloc_edge_item = QGraphicsPathItem()
        self._alloc_edge_item.setPen(
            QPen(
                QColor("#4ade80"),
                6.0,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
        )
        self._alloc_edge_item.setZValue(4)
        self.scene.addItem(self._alloc_edge_item)

        self._path_glow_item = QGraphicsPathItem()
        self._path_glow_item.setPen(
            QPen(
                QColor(251, 191, 36, 105),
                16.0,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
        )
        self._path_glow_item.setZValue(5)
        self.scene.addItem(self._path_glow_item)

        self._path_edge_item = QGraphicsPathItem()
        self._path_edge_item.setPen(
            QPen(
                QColor("#fde047"),
                6.4,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
        )
        self._path_edge_item.setZValue(6)
        self.scene.addItem(self._path_edge_item)

        # Capas para Conjuntos de Arma 1 (Rojo) y Arma 2 (Verde)
        self._ws1_glow_item = QGraphicsPathItem()
        self._ws1_glow_item.setPen(
            QPen(QColor(239, 68, 68, 115), 16.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        )
        self._ws1_glow_item.setZValue(7)
        self.scene.addItem(self._ws1_glow_item)

        self._ws1_edge_item = QGraphicsPathItem()
        self._ws1_edge_item.setPen(
            QPen(QColor("#ef4444"), 6.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        )
        self._ws1_edge_item.setZValue(8)
        self.scene.addItem(self._ws1_edge_item)

        self._ws2_glow_item = QGraphicsPathItem()
        self._ws2_glow_item.setPen(
            QPen(QColor(34, 197, 94, 115), 16.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        )
        self._ws2_glow_item.setZValue(7)
        self.scene.addItem(self._ws2_glow_item)

        self._ws2_edge_item = QGraphicsPathItem()
        self._ws2_edge_item.setPen(
            QPen(QColor("#22c55e"), 6.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        )
        self._ws2_edge_item.setZValue(8)
        self.scene.addItem(self._ws2_edge_item)

        # 3. Nodos interactivos 1:1 (ocultando ClassStart "TEMP" y sockets/anoints proxy desconectados como voices_jewel_slot)
        for nid, nd in self.tree_graph.nodes.items():
            if nd.classes_start:
                continue
            if not nd.ascendancy_name and len(nd.neighbors) == 0:
                continue
            item = _RichPassiveNodeItem(
                nd,
                self.composer,
                on_toggle_target=self._handle_node_double_click,
                on_select=self._select_node,
            )
            self.scene.addItem(item)
            self._node_items[nid] = item

        self._rebuild_cluster_watermarks()
        self._rebuild_background_artwork()
        self._apply_ascendancy_visibility()
        self._base_built = True

    def _rebuild_cluster_watermarks(self) -> None:
        """Dibuja las 435 ilustraciones centrales de clústeres desde mastery-effect-active.webp."""
        for _gid, _is_asc, wm in self._watermark_items:
            self.scene.removeItem(wm)
        self._watermark_items.clear()

        # En GetNodeTargetSize, OnlyImage tiene semi-lado 380 -> diámetro 760 u del árbol
        wm_diam_scene = 760.0 * COORD_SCALE
        wm_px = int(round(wm_diam_scene))

        for oi in self.tree_graph.only_images:
            img_key = str(oi.get("img", ""))
            if not img_key:
                continue
            pm = self.icon_mgr.get_tree_sprite(
                "mastery-effect-active.webp",
                img_key,
                target_size=(wm_px, wm_px),
                circular_mask=False,
            )
            if pm is None or pm.isNull():
                continue

            ox = float(oi.get("x", 0.0))
            oy = float(oi.get("y", 0.0))
            is_asc_wm = bool(oi.get("asc", False)) or (ox * ox + oy * oy > 13200.0 * 13200.0)
            gid = int(oi.get("g", 0))

            p_item = QGraphicsPixmapItem(pm)
            p_item.setPos(ox * COORD_SCALE - pm.width() * 0.5, oy * COORD_SCALE - pm.height() * 0.5)
            p_item.setOpacity(0.16)
            p_item.setZValue(-2.5)
            if is_asc_wm:
                p_item.setVisible(self._show_ascendancies)
            self.scene.addItem(p_item)
            self._watermark_items.append((gid, is_asc_wm, p_item))

    def _rebuild_background_artwork(self) -> None:
        """
        Dibuja la rueda central y los medallones de Ascendencia con el tamaño real 2x de DrawAsset en PoE 2.
        """
        for old in self._center_art_items:
            self.scene.removeItem(old)
        self._center_art_items.clear()

        for _asc_low, old in self._asc_art_items:
            self.scene.removeItem(old)
        self._asc_art_items.clear()

        self._update_center_artwork()

        # Lazy loading: las 10 hojas WebP exteriores de Ascendencia pesan ~360 MB en RAM sin comprimir.
        # Solo se decodifican si el usuario activa la vista de Ascendencias.
        if not self._show_ascendancies:
            self._outer_asc_art_loaded = False
            return
        self._outer_asc_art_loaded = True

        asc_font = QFont("Segoe UI", 22, QFont.Weight.Bold)
        for cl in self.tree_graph.classes_visual:
            for asc in cl.get("ascendancies") or []:
                ax = float(asc.get("x", 0.0))
                ay = float(asc.get("y", 0.0))
                if abs(ax) < 100 and abs(ay) < 100:
                    continue
                asc_low = str(asc.get("name", "")).lower()
                aw = int(round(float(asc.get("w", 1500.0)) * 2.0 * COORD_SCALE))
                ah = int(round(float(asc.get("h", 1500.0)) * 2.0 * COORD_SCALE))
                img_key = asc.get("img", "")

                pm = None
                for sh_name, entries in self.tree_graph.sprite_coords.items():
                    if sh_name.startswith("background-") and img_key in entries:
                        pm = self.icon_mgr.get_tree_sprite(
                            sh_name, img_key, target_size=(aw, ah), circular_mask=True
                        )
                        break

                cx, cy = ax * COORD_SCALE, ay * COORD_SCALE
                if pm is not None:
                    p_item = QGraphicsPixmapItem(pm)
                    p_item.setPos(cx - pm.width() * 0.5, cy - pm.height() * 0.5)
                    p_item.setOpacity(0.85)
                    p_item.setZValue(-5)
                    p_item.setVisible(self._show_ascendancies and asc_low != self._active_center_asc_low)
                    self.scene.addItem(p_item)
                    self._asc_art_items.append((asc_low, p_item))

                albl = QGraphicsSimpleTextItem(str(asc.get("name", "")).upper())
                albl.setFont(asc_font)
                albl.setBrush(QBrush(QColor("#f0c879")))
                br = albl.boundingRect()
                albl.setPos(cx - br.width() * 0.5, cy + ah * 0.5 + 10)
                albl.setZValue(-3)
                albl.setVisible(self._show_ascendancies and asc_low != self._active_center_asc_low)
                self.scene.addItem(albl)
                self._asc_art_items.append((asc_low, albl))

    def _update_center_artwork(self) -> None:
        for old in self._center_art_items:
            self.scene.removeItem(old)
        self._center_art_items.clear()

        # 1. Retrato central de Clase/Ascendencia (semi-lado 1500 -> diámetro 3000 u, exposición equilibrada para leer sus nodos encima)
        portrait_sz = int(round(3000.0 * COORD_SCALE))
        pm = self.icon_mgr.find_class_or_ascendancy_portrait(
            class_name=self._last_cls_name, ascendancy=self._last_asc_name, size=portrait_sz
        )
        if pm is not None:
            p_item = QGraphicsPixmapItem(pm)
            p_item.setPos(-pm.width() * 0.5, -pm.height() * 0.5)
            p_item.setOpacity(0.68)
            p_item.setZValue(-4.5)
            self.scene.addItem(p_item)
            self._center_art_items.append(p_item)

        # 2. Haz dorado direccional BGTreeActive rotado hacia el nodo inicial de tu clase (diámetro 4000 u)
        wheel_sz = int(round(4000.0 * COORD_SCALE))
        start_id = self.tree_graph.get_class_start_id(self._last_cls_name, self._last_asc_name)
        active_pm = self.icon_mgr.get_tree_sprite(
            "group-background.webp", "BGTreeActive", target_size=(wheel_sz, wheel_sz)
        )
        if active_pm is not None and start_id is not None and start_id in self.tree_graph.nodes:
            snd = self.tree_graph.nodes[start_id]
            angle_deg = math.degrees((math.pi / 2.0) + math.atan2(snd.y, snd.x))
            a_item = QGraphicsPixmapItem(active_pm)
            a_item.setPos(-active_pm.width() * 0.5, -active_pm.height() * 0.5)
            a_item.setTransformOriginPoint(active_pm.width() * 0.5, active_pm.height() * 0.5)
            a_item.setRotation(angle_deg)
            a_item.setZValue(-4.2)
            self.scene.addItem(a_item)
            self._center_art_items.append(a_item)

        # 3. Marco circular exterior oficial BGTree (diámetro 4000 u)
        bg_tree_pm = self.icon_mgr.get_tree_sprite(
            "group-background.webp", "BGTree", target_size=(wheel_sz, wheel_sz)
        )
        if bg_tree_pm is not None:
            c_item = QGraphicsPixmapItem(bg_tree_pm)
            c_item.setPos(-bg_tree_pm.width() * 0.5, -bg_tree_pm.height() * 0.5)
            c_item.setZValue(-4.0)
            self.scene.addItem(c_item)
            self._center_art_items.append(c_item)

    def _handle_node_double_click(self, node: PassiveNode) -> None:
        if node.name:
            self.on_toggle_stage_passive(node.name)

    def _append_pair_connector(
        self,
        path: QPainterPath,
        id_a: int,
        id_b: int,
        shift_x: float = 0.0,
        shift_y: float = 0.0,
    ) -> None:
        pair = (id_a, id_b) if id_a < id_b else (id_b, id_a)
        conn_tup = self.tree_graph.connector_by_pair.get(pair)
        if conn_tup is not None:
            s_id, d_id, conn_orb = conn_tup
            n1 = self.tree_graph.nodes.get(s_id)
            n2 = self.tree_graph.nodes.get(d_id)
            if n1 and n2:
                _append_connector(
                    path, n1, n2, conn_orb, self.tree_graph.orbit_radii, shift_x=shift_x, shift_y=shift_y
                )
        else:
            n1 = self.tree_graph.nodes.get(id_a)
            n2 = self.tree_graph.nodes.get(id_b)
            if n1 and n2:
                _append_connector(
                    path, n1, n2, 0, self.tree_graph.orbit_radii, shift_x=shift_x, shift_y=shift_y
                )

    def refresh_tree_state(
        self,
        char: CharacterState,
        build: Optional[BuildGuide],
        stage: Optional[BuildStage],
    ) -> list[str]:
        self._last_char = char
        self._last_build = build
        self._last_stage = stage

        self._last_cls_name = build.class_name if build else ""
        self._last_asc_name = canonical_ascendancy_name(
            build.ascendancy if build and build.ascendancy else char.class_or_ascendancy
        )

        self._ensure_scene_initialized()
        self._update_center_artwork()

        allocated = self.tree_graph.resolve_allocated_from_client_log(
            char.allocated_passives,
            class_name=self._last_cls_name,
            ascendancy=self._last_asc_name,
        )
        # Ajuste manual (cuando Client.txt no refleja la realidad). Solo IDs reales.
        try:
            manual_add = {int(x) for x in (char.manual_allocated_passive_ids or [])}
            manual_sub = {int(x) for x in (char.manual_unallocated_passive_ids or [])}
        except Exception:
            manual_add, manual_sub = set(), set()
        allocated = (allocated | manual_add) - manual_sub

        self._last_allocated = allocated
        self._sync_active_center_ascendancy()
        if self._active_center_asc_low and not self._last_asc_name:
            self._last_asc_name = self._active_center_asc_low
            self._update_center_artwork()

        # --- Fases (QOL): mostrar objetivos por etapa/acto o acumulado ---
        prev_build_id = getattr(self, "_last_build_id_for_mode", "")
        cur_build_id = str(build.id) if build is not None else ""
        if cur_build_id != prev_build_id:
            self._last_build_id_for_mode = cur_build_id
            if getattr(self, "_phase_mode", "current") == "stage_only":
                self._phase_mode = "current"
                if hasattr(self, "cmb_phase_mode"):
                    self.cmb_phase_mode.blockSignals(True)
                    idx_cur = self.cmb_phase_mode.findData("current")
                    if idx_cur >= 0:
                        self.cmb_phase_mode.setCurrentIndex(idx_cur)
                    self.cmb_phase_mode.blockSignals(False)
        stages = list(build.stages) if build and build.stages else []
        cur_idx = 0
        if stages and stage:
            for i, st in enumerate(stages):
                if st.id == stage.id:
                    cur_idx = i
                    break
        if hasattr(self, "cmb_phase_mode"):
            self._sync_phase_controls()
            self._phase_mode = str(self.cmb_phase_mode.currentData() or self._phase_mode or "current")
        mode = getattr(self, "_phase_mode", "current")
        sel_idx = getattr(self, "_phase_stage_index", cur_idx)
        if stages:
            sel_idx = min(max(sel_idx, 0), len(stages) - 1)
        else:
            sel_idx = 0
        self._phase_stage_index = sel_idx
        self._show_full_build_tree = (mode == "full")

        def _stage_passives(st: BuildStage) -> list[str]:
            return list(getattr(st, "passives", []) or [])

        def _collect_up_to_stage_by_level(target_st: BuildStage) -> tuple[list[str], str]:
            # Si la etapa ya trae IDs explícitos de árbol (snapshot completo de variante
            # Mobalytics/PoB2), mostrar solo esa etapa evita mezclar nodos endgame/respecced.
            if self._stage_has_explicit_ids(target_st):
                return _stage_passives(target_st), "Árbol propio de esta variante (sin mezclar otras)"
            target_key = (int(target_st.min_level), int(target_st.max_level))
            ordered = self._ordered_stage_entries(stages)
            chosen: list[BuildStage] = [
                st for _oi, st in ordered if (int(st.min_level), int(st.max_level)) <= target_key
            ]
            if target_st not in chosen:
                chosen.append(target_st)
            acc: list[str] = []
            for st_c in chosen:
                acc.extend(_stage_passives(st_c))
            return acc, f"Acumulado por nivel ({len(chosen)} etapa(s))"

        passives_lines: list[str] = []
        stage_ws1_raw: list[int] = []
        stage_ws2_raw: list[int] = []
        phase_label = "Sin etapa"
        phase_detail = ""
        if stages:
            if mode == "full":
                for st in stages:
                    passives_lines.extend(_stage_passives(st))
                    stage_ws1_raw.extend(list(getattr(st, "weapon_set1_nodes", []) or []))
                    stage_ws2_raw.extend(list(getattr(st, "weapon_set2_nodes", []) or []))
                phase_label = "Build completa"
                phase_detail = f"Todas las etapas ({len(stages)})"
            elif mode == "current":
                st_cur = stage or stages[cur_idx]
                passives_lines = _stage_passives(st_cur)
                stage_ws1_raw = list(getattr(st_cur, "weapon_set1_nodes", []) or [])
                stage_ws2_raw = list(getattr(st_cur, "weapon_set2_nodes", []) or [])
                phase_label = f"Etapa actual: {st_cur.name}"
                phase_detail = "Solo esta parte"
            elif mode == "stage_only":
                st_sel = stages[sel_idx]
                passives_lines = _stage_passives(st_sel)
                stage_ws1_raw = list(getattr(st_sel, "weapon_set1_nodes", []) or [])
                stage_ws2_raw = list(getattr(st_sel, "weapon_set2_nodes", []) or [])
                phase_label = f"Etapa: {st_sel.name}"
                phase_detail = "Solo esta parte"
            elif mode == "up_to_stage":
                st_sel = stages[sel_idx]
                passives_lines, phase_detail = _collect_up_to_stage_by_level(st_sel)
                stage_ws1_raw = list(getattr(st_sel, "weapon_set1_nodes", []) or [])
                stage_ws2_raw = list(getattr(st_sel, "weapon_set2_nodes", []) or [])
                phase_label = f"Hasta: {st_sel.name}"
            else:  # up_to_current
                st_cur = stage or stages[cur_idx]
                passives_lines, phase_detail = _collect_up_to_stage_by_level(st_cur)
                stage_ws1_raw = list(getattr(st_cur, "weapon_set1_nodes", []) or [])
                stage_ws2_raw = list(getattr(st_cur, "weapon_set2_nodes", []) or [])
                phase_label = f"Hasta etapa actual: {st_cur.name}"
        else:
            passives_lines = list(stage.passives) if stage else []
            if stage:
                stage_ws1_raw = list(getattr(stage, "weapon_set1_nodes", []) or [])
                stage_ws2_raw = list(getattr(stage, "weapon_set2_nodes", []) or [])
                phase_label = f"Etapa: {stage.name}"

        self._last_passives_missing = not any(str(ln).strip() for ln in passives_lines) and not stage_ws1_raw and not stage_ws2_raw

        ws1_ids, ws2_ids = self.tree_graph.extract_weapon_set_nodes_from_stage(
            passives_lines,
            stage_set1=stage_ws1_raw,
            stage_set2=stage_ws2_raw,
        )
        ws1_set = set(ws1_ids)
        ws2_set = set(ws2_ids)
        ws_all_set = ws1_set | ws2_set

        main_targets, asc_targets = self.tree_graph.extract_target_nodes_from_stage(
            passives_lines,
            anchor_ids=allocated,
            ascendancy=self._active_center_asc_low or self._last_asc_name,
        )
        base_main_targets = [tid for tid in main_targets if tid not in ws_all_set]

        full_next_path = self.tree_graph.compute_next_steps_path(
            allocated_ids=allocated - ws_all_set,
            target_ids=base_main_targets,
            class_name=self._last_cls_name,
            ascendancy=self._last_asc_name,
        )
        base_anchor = (allocated | set(full_next_path)) - ws_all_set
        ws1_path = self.tree_graph.compute_weapon_set_path(
            base_anchor_ids=base_anchor,
            set_target_ids=ws1_ids,
            forbidden_other_set_ids=ws2_set,
            class_name=self._last_cls_name,
            ascendancy=self._last_asc_name,
        )
        ws2_path = self.tree_graph.compute_weapon_set_path(
            base_anchor_ids=base_anchor,
            set_target_ids=ws2_ids,
            forbidden_other_set_ids=ws1_set,
            class_name=self._last_cls_name,
            ascendancy=self._last_asc_name,
        )
        asc_next_path = self.tree_graph.compute_ascendancy_path(
            allocated_ids=allocated,
            asc_target_ids=asc_targets,
            ascendancy=self._active_center_asc_low or self._last_asc_name,
        )

        self._full_stage_path = full_next_path
        chunk_lim = int(getattr(self, "_step_chunk_limit", 0) or 0)
        next_path = full_next_path[:chunk_lim] if (chunk_lim > 0 and len(full_next_path) > chunk_lim) else full_next_path
        self._last_path = next_path
        self._last_asc_path = asc_next_path
        self._last_targets = set(base_main_targets) | set(asc_targets)
        self._last_asc_targets = asc_targets
        self._last_ws1_targets = ws1_set
        self._last_ws2_targets = ws2_set
        self._last_ws1_path = ws1_path
        self._last_ws2_path = ws2_path
        self._last_phase_label = phase_label
        self._update_next_step_card()

        # Estado honesto del arbol (sin inventar).
        total_targets = len(self._last_targets)
        done = len(self._last_targets.intersection(self._last_allocated))
        imported_ids = set()
        for ln in passives_lines:
            if "Nodos" in str(ln) and "IDs" in str(ln):
                imported_ids.update(int(x) for x in re.findall(r"\b\d{3,6}\b", str(ln)))
        real_imported = [n for n in imported_ids if n in self.tree_graph.nodes]
        missing = max(0, total_targets - done)
        chunk_note = (
            f"<br><span style='color:#fde047;'>Mostrando primeros <b>{len(next_path)}</b> de <b>{len(full_next_path)}</b> pasos</span>"
            if chunk_lim > 0 and len(full_next_path) > len(next_path)
            else ""
        )
        if hasattr(self, "lbl_phase_detail"):
            self.lbl_phase_detail.setText(
                "<b>" + _esc(phase_label) + "</b>"
                + (" <span style='color:#a7f3d0;'>(" + _esc(phase_detail) + ")</span>" if phase_detail else "")
                + "<br>Completado: <b>" + str(done) + "/" + str(total_targets) + "</b>"
                + " · Faltan: <b>" + str(missing) + "</b>"
                + chunk_note
            )
        if hasattr(self, "lbl_tree_status"):
            parts = []
            if len(self._last_allocated) <= 1 and len(getattr(char, "allocated_passives", []) or []) == 0:
                parts.append("<span style='color:#fbbf24;'>Sin pasivas detectadas: pulsa <b>Releer log</b> o marca manual.</span>")
            elif not real_imported and total_targets == 0:
                parts.append("<span style='color:#fbbf24;'>Esta fase no trae IDs de árbol (ruta incompleta).</span>")
            self.lbl_tree_status.setText(" ".join(parts))
            self.lbl_tree_status.setVisible(bool(parts))

        self._redraw_highlights(asc_targets)

        if not self._did_initial_focus:
            self._did_initial_focus = True
            self.canvas.resetTransform()
            self.canvas.scale(0.55, 0.55)
            self.center_on_allocated()

        preview_steps: list[str] = []
        for idx, nid in enumerate(next_path[:6], start=1):
            nd = self.tree_graph.nodes[nid]
            tag = " ⭐" if (nd.is_notable or nd.is_keystone) else ""
            preview_steps.append(str(idx) + ". " + (nd.name or "Nodo") + tag)
        return preview_steps
    def _can_handle_tree_shortcut(self) -> bool:
        if not self.isVisible():
            return False
        fw = QApplication.focusWidget()
        if isinstance(fw, (QLineEdit, QPlainTextEdit, QComboBox, QSpinBox)):
            return False
        return not self.txt_search.hasFocus()

    def _shortcut_next_step(self) -> None:
        if not self._can_handle_tree_shortcut():
            return
        self.center_on_next_step()

    def _shortcut_toggle_full_build(self) -> None:
        if not self._can_handle_tree_shortcut():
            return
        # alterna entre "etapa actual" y "build completa"
        if hasattr(self, "cmb_phase_mode"):
            cur = str(self.cmb_phase_mode.currentData() or "")
            target_mode = "current" if cur == "full" else "full"
            pos = self.cmb_phase_mode.findData(target_mode)
            if pos >= 0:
                self.cmb_phase_mode.setCurrentIndex(pos)
            return
        if hasattr(self, "btn_full_build"):
            self.btn_full_build.setChecked(not self.btn_full_build.isChecked())

    def _update_next_step_card(self) -> None:
        total = len(self._last_targets)
        completed = len(self._last_targets.intersection(self._last_allocated))
        self.tree_progress.setMaximum(max(total, 1))
        self.tree_progress.setValue(completed if total else 0)
        self.tree_progress.setFormat(
            f"Objetivos completados: %v / {total}" if total else "Sin objetivos importados"
        )

        if self._last_path:
            nid = self._last_path[0]
            nd = self.tree_graph.nodes.get(nid)
            name = nd.name if nd and nd.name else "Nodo sin nombre"
            star = " ⭐" if nd and (nd.is_notable or nd.is_keystone) else ""
            stat = f"<br><span style='color:#b8b1a4;font-size:10px;'>{_esc((nd.stats[0] if nd and nd.stats else '')[:64])}</span>"
            self.lbl_next_step_title.setText(
                f"👉 <b style='color:#fde047;'>AHORA:</b> {_esc(name)}{star}"
            )
            self.lbl_next_step_detail.setText(
                f"Paso 1 de {len(self._last_path)} · clic en 'Ver en el mapa'{stat}"
            )
            return

        if self._last_asc_path:
            nid = self._last_asc_path[0]
            nd = self.tree_graph.nodes.get(nid)
            name = nd.name if nd and nd.name else "Nodo de ascendencia"
            self.lbl_next_step_title.setText(f"👑 <b style='color:#f59e0b;'>AHORA:</b> {_esc(name)}")
            self.lbl_next_step_detail.setText(
                f"Siguiente punto de ascendencia ({len(self._last_asc_path)} pasos)"
            )
            return

        if self._last_passives_missing:
            self.lbl_next_step_title.setText(
                "<b style='color:#fbbf24;'>⚠️ Sin nodos de pasiva en esta etapa</b>"
            )
            self.lbl_next_step_detail.setText(
                "Pega una build de PoB o añade Notables en el editor para generar la ruta."
            )
            return

        self.lbl_next_step_title.setText("<b style='color:#86efac;'>✅ Ruta completada</b>")
        self.lbl_next_step_detail.setText(
            "Pulsa '🌟 Build Completa' para planear las siguientes etapas."
        )

    def _redraw_highlights(self, asc_targets: list[int]) -> None:
        path_index_map = {nid: idx + 1 for idx, nid in enumerate(self._last_path)}
        asc_path_set = set(self._last_asc_path)
        active_asc_low = self._active_center_asc_low
        shift_x, shift_y = self._active_center_shift

        for b in self._step_badges:
            self.scene.removeItem(b)
        self._step_badges.clear()

        # Iluminar marcas de agua de los clústeres donde el jugador o la ruta tienen puntos
        active_groups: set[int] = set()
        for aid in self._last_allocated:
            and_node = self.tree_graph.nodes.get(aid)
            if and_node and and_node.group_id and not and_node.classes_start:
                active_groups.add(and_node.group_id)
        for gid, _is_asc_wm, wm_item in self._watermark_items:
            wm_item.setOpacity(0.42 if gid in active_groups else 0.16)

        ws_view = self._weapon_set_view
        show_ws1 = ws_view in ("all", "set1")
        show_ws2 = ws_view in ("all", "set2")
        ws1_nodes = (self._last_ws1_targets | set(self._last_ws1_path)) if show_ws1 else set()
        ws2_nodes = (self._last_ws2_targets | set(self._last_ws2_path)) if show_ws2 else set()
        has_any_ws = bool(ws1_nodes or ws2_nodes)

        # Ajustar color de la base asignada: Turquesa si hay Conjuntos de Arma visibles (para no confundir con Verde Arma 2)
        if self._alloc_glow_item:
            self._alloc_glow_item.setPen(
                QPen(QColor(45, 212, 191, 95) if has_any_ws else QColor(34, 197, 94, 95), 15.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            )
        if self._alloc_edge_item:
            self._alloc_edge_item.setPen(
                QPen(QColor("#2dd4bf") if has_any_ws else QColor("#4ade80"), 6.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            )

        badge_font = QFont("Segoe UI", 11, QFont.Weight.Black)

        for nid, item in self._node_items.items():
            nd = item.node
            is_alloc = nid in self._last_allocated
            is_target = nid in self._last_targets
            is_ws1 = nid in ws1_nodes
            is_ws2 = nid in ws2_nodes
            step_num = path_index_map.get(nid)
            is_search = nid in self._search_matches

            if is_search:
                new_state = "search"
                new_z = 26
            elif is_ws1:
                new_state = "ws1_alloc" if is_alloc else "ws1"
                new_z = 25
            elif is_ws2:
                new_state = "ws2_alloc" if is_alloc else "ws2"
                new_z = 25
            elif is_alloc and is_target:
                new_state = "target_done_teal" if has_any_ws else "target_done"
                new_z = 23
            elif is_alloc:
                new_state = "alloc_teal" if has_any_ws else "alloc"
                new_z = 19
            elif is_target:
                new_state = "target"
                new_z = 24
            elif step_num is not None or nid in asc_path_set:
                new_state = "step"
                new_z = 21
            else:
                new_state = "idle"
                new_z = (
                    16 if (nd.ascendancy_name and nd.ascendancy_name.lower() == active_asc_low) else (12 if (nd.is_notable or nd.is_keystone) else 10)
                )

            if item.visual_state != new_state:
                item.visual_state = new_state
                item.update()
            if item.zValue() != new_z:
                item.setZValue(new_z)

            status_txt = "No asignado"
            if is_ws1:
                status_txt = "🔴 CONJUNTO ARMA 1 (ROJO)" + (" · YA ASIGNADO" if is_alloc else " · PLANIFICADO")
            elif is_ws2:
                status_txt = "🟢 CONJUNTO ARMA 2 (VERDE)" + (" · YA ASIGNADO" if is_alloc else " · PLANIFICADO")
            elif is_alloc:
                status_txt = "✅ YA ASIGNADO (Detectado en Client.txt)"
            elif step_num is not None:
                status_txt = f"🧭 PASO #{step_num} RECOMENDADO"
            elif nid in asc_path_set:
                status_txt = "👑 RUTA DE ASCENDENCIA RECOMENDADA"
            elif is_target:
                status_txt = "⭐ OBJETIVO DE ESTA ETAPA"

            if item._tooltip_status != status_txt:
                item._tooltip_status = status_txt
                item._tooltip_dirty = True

            if self._show_step_numbers and (is_ws1 or is_ws2):
                cx = item.pos().x() + item.frame_half * 0.72
                cy = item.pos().y() - item.frame_half * 0.82
                r_pill = 9.5
                pill = QGraphicsEllipseItem(cx - r_pill, cy - r_pill, r_pill * 2, r_pill * 2)
                pill.setBrush(QBrush(QColor("#b91c1c" if is_ws1 else "#15803d")))
                pill.setPen(QPen(QColor("#fecaca" if is_ws1 else "#bbf7d0"), 1.6))
                pill.setZValue(31)
                self.scene.addItem(pill)
                self._step_badges.append(pill)

                lbl = QGraphicsSimpleTextItem("1" if is_ws1 else "2")
                lbl.setFont(badge_font)
                lbl.setBrush(QBrush(QColor("#ffffff")))
                br = lbl.boundingRect()
                lbl.setPos(cx - br.width() * 0.5, cy - br.height() * 0.5)
                lbl.setZValue(32)
                self.scene.addItem(lbl)
                self._step_badges.append(lbl)
            elif self._show_step_numbers and step_num is not None and step_num <= 18:
                cx = item.pos().x() + item.frame_half * 0.72
                cy = item.pos().y() - item.frame_half * 0.82
                r_pill = 10.5
                pill = QGraphicsEllipseItem(cx - r_pill, cy - r_pill, r_pill * 2, r_pill * 2)
                pill.setBrush(QBrush(QColor("#b45309")))
                pill.setPen(QPen(QColor("#fef08a"), 1.6))
                pill.setZValue(31)
                self.scene.addItem(pill)
                self._step_badges.append(pill)

                lbl = QGraphicsSimpleTextItem(str(step_num))
                lbl.setFont(badge_font)
                lbl.setBrush(QBrush(QColor("#ffffff")))
                br = lbl.boundingRect()
                lbl.setPos(cx - br.width() * 0.5, cy - br.height() * 0.5)
                lbl.setZValue(32)
                self.scene.addItem(lbl)
                self._step_badges.append(lbl)

        # 1. Aristas verdes curvas/rectas exactas (árbol principal + Ascendencia activa en el medallón central)
        alloc_path = QPainterPath()
        for nid in self._last_allocated:
            nd = self.tree_graph.nodes.get(nid)
            if not nd or nd.classes_start:
                continue
            is_center_asc = bool(nd.ascendancy_name) and nd.ascendancy_name.lower() == active_asc_low
            if nd.ascendancy_name and not is_center_asc and not self._show_ascendancies:
                continue
            sx = shift_x if is_center_asc else 0.0
            sy = shift_y if is_center_asc else 0.0
            for nb in nd.neighbors:
                if nb in self._last_allocated and nid < nb:
                    nb_nd = self.tree_graph.nodes.get(nb)
                    if nb_nd and not nb_nd.classes_start:
                        self._append_pair_connector(alloc_path, nid, nb, shift_x=sx, shift_y=sy)
        if self._alloc_glow_item:
            self._alloc_glow_item.setPath(alloc_path)
        if self._alloc_edge_item:
            self._alloc_edge_item.setPath(alloc_path)

        # 2. Aristas doradas curvas/rectas exactas (camino principal + camino de Ascendencia en el medallón central)
        gold_path = QPainterPath()
        active_chain = {
            nid
            for nid in (self._last_allocated | set(self._last_path))
            if nid in self.tree_graph.nodes
            and not self.tree_graph.nodes[nid].ascendancy_name
            and not self.tree_graph.nodes[nid].classes_start
        }
        path_set = set(self._last_path)
        for nid in self._last_path:
            nd = self.tree_graph.nodes.get(nid)
            if not nd or nd.classes_start:
                continue
            for nb in nd.neighbors:
                if nb in active_chain and (
                    nb in self._last_allocated or (nb in path_set and nid < nb)
                ):
                    nb_nd = self.tree_graph.nodes.get(nb)
                    if nb_nd and not nb_nd.classes_start:
                        self._append_pair_connector(gold_path, nid, nb)

        if active_asc_low and self._last_asc_path:
            asc_start_id = self.tree_graph.get_ascendancy_start_id(active_asc_low)
            asc_alloc_and_start = {
                nid
                for nid in self._last_allocated
                if nid in self.tree_graph.nodes
                and self.tree_graph.nodes[nid].ascendancy_name.lower() == active_asc_low
            }
            if asc_start_id is not None:
                asc_alloc_and_start.add(asc_start_id)
            asc_active_chain = asc_alloc_and_start | asc_path_set
            for nid in self._last_asc_path:
                nd = self.tree_graph.nodes.get(nid)
                if not nd:
                    continue
                for nb in nd.neighbors:
                    if nb in asc_active_chain and (
                        nb in asc_alloc_and_start or (nb in asc_path_set and nid < nb)
                    ):
                        self._append_pair_connector(
                            gold_path, nid, nb, shift_x=shift_x, shift_y=shift_y
                        )

        if self._path_glow_item:
            self._path_glow_item.setPath(gold_path)
        if self._path_edge_item:
            self._path_edge_item.setPath(gold_path)

        # 2b. Aristas rojas (Arma 1) y verdes (Arma 2) conectadas al ancla base compartida
        base_anchor_edges = (self._last_allocated | set(self._last_path) | set(self._full_stage_path)) - (self._last_ws1_targets | self._last_ws2_targets)
        ws1_edge_path = QPainterPath()
        for nid in ws1_nodes:
            nd = self.tree_graph.nodes.get(nid)
            if not nd or nd.classes_start:
                continue
            for nb in nd.neighbors:
                if (nb in ws1_nodes and nid < nb) or (nb in base_anchor_edges and not self.tree_graph.nodes[nb].ascendancy_name):
                    self._append_pair_connector(ws1_edge_path, nid, nb)
        if self._ws1_glow_item:
            self._ws1_glow_item.setPath(ws1_edge_path)
        if self._ws1_edge_item:
            self._ws1_edge_item.setPath(ws1_edge_path)

        ws2_edge_path = QPainterPath()
        for nid in ws2_nodes:
            nd = self.tree_graph.nodes.get(nid)
            if not nd or nd.classes_start:
                continue
            for nb in nd.neighbors:
                if (nb in ws2_nodes and nid < nb) or (nb in base_anchor_edges and not self.tree_graph.nodes[nb].ascendancy_name):
                    self._append_pair_connector(ws2_edge_path, nid, nb)
        if self._ws2_glow_item:
            self._ws2_glow_item.setPath(ws2_edge_path)
        if self._ws2_edge_item:
            self._ws2_edge_item.setPath(ws2_edge_path)

        # 3. Panel lateral paso a paso con iconos oficiales
        visible_alloc_cnt = sum(
            1
            for nid in self._last_allocated
            if nid in self.tree_graph.nodes
            and not self.tree_graph.nodes[nid].classes_start
            and not self.tree_graph.nodes[nid].is_ascendancy_start
        )
        mode_tag = getattr(self, "_last_phase_label", "") or (
            "Build Completa" if self._show_full_build_tree else "Etapa Actual"
        )
        ws1_cnt = len(self._last_ws1_targets)
        ws2_cnt = len(self._last_ws2_targets)
        ws_summary_line = (
            f"<br><span style='color:#f87171;'>🔴 Arma 1: {ws1_cnt}/24</span> · "
            f"<span style='color:#4ade80;'>🟢 Arma 2: {ws2_cnt}/24</span>"
            if (ws1_cnt or ws2_cnt)
            else ""
        )
        self.lst_steps.clear()
        self.lbl_summary.setText(
            f"<b>🧭 Camino Punto por Punto ({mode_tag})</b><br>"
            f"<span style='color:{'#2dd4bf' if has_any_ws else '#4ade80'};'>Asignados: {visible_alloc_cnt}</span> • "
            f"<span style='color:#fde047;'>Siguientes pasos: {len(self._last_path)}</span>"
            + ws_summary_line
        )

        if show_ws1 and self._last_ws1_targets:
            hdr_ws1 = QListWidgetItem(f"🔴 CONJUNTO ARMA 1 (ROJO — {ws1_cnt}/24):")
            hdr_ws1.setForeground(QColor("#f87171"))
            self.lst_steps.addItem(hdr_ws1)
            for wid in sorted(self._last_ws1_targets):
                nd = self.tree_graph.nodes.get(wid)
                if not nd:
                    continue
                star = " ⭐" if (nd.is_notable or nd.is_keystone) else ""
                pm = self.icon_mgr.get_passive_node_pixmap(nd.name, size=24)
                it = QListWidgetItem(QIcon(pm), f"{'✅ ' if wid in self._last_allocated else '🔴 '}{nd.name or f'Nodo {wid}'}{star}")
                it.setData(Qt.ItemDataRole.UserRole, wid)
                it.setForeground(QColor("#fca5a5"))
                self.lst_steps.addItem(it)

        if show_ws2 and self._last_ws2_targets:
            hdr_ws2 = QListWidgetItem(f"🟢 CONJUNTO ARMA 2 (VERDE — {ws2_cnt}/24):")
            hdr_ws2.setForeground(QColor("#4ade80"))
            self.lst_steps.addItem(hdr_ws2)
            for wid in sorted(self._last_ws2_targets):
                nd = self.tree_graph.nodes.get(wid)
                if not nd:
                    continue
                star = " ⭐" if (nd.is_notable or nd.is_keystone) else ""
                pm = self.icon_mgr.get_passive_node_pixmap(nd.name, size=24)
                it = QListWidgetItem(QIcon(pm), f"{'✅ ' if wid in self._last_allocated else '🟢 '}{nd.name or f'Nodo {wid}'}{star}")
                it.setData(Qt.ItemDataRole.UserRole, wid)
                it.setForeground(QColor("#86efac"))
                self.lst_steps.addItem(it)

        if asc_targets or self._last_asc_path:
            hdr_it = QListWidgetItem("👑 RUTA DE ASCENDENCIA (CENTRO):")
            hdr_it.setForeground(QColor("#f59e0b"))
            self.lst_steps.addItem(hdr_it)
            for aid in asc_targets:
                if aid in self._last_allocated:
                    nd = self.tree_graph.nodes[aid]
                    stat0 = f"\n   {nd.stats[0][:52]}" if nd.stats else ""
                    pm = self.icon_mgr.get_passive_node_pixmap(nd.name, size=28)
                    it = QListWidgetItem(QIcon(pm), f"✅ {nd.name} ({nd.ascendancy_name}){stat0}")
                    it.setData(Qt.ItemDataRole.UserRole, aid)
                    it.setForeground(QColor("#86efac"))
                    self.lst_steps.addItem(it)
            for a_idx, aid in enumerate(self._last_asc_path, start=1):
                nd = self.tree_graph.nodes[aid]
                star = " ⭐" if (nd.is_notable or nd.is_keystone) else ""
                stat0 = f"\n   {nd.stats[0][:52]}" if nd.stats else ""
                pm = self.icon_mgr.get_passive_node_pixmap(nd.name, size=26)
                it = QListWidgetItem(QIcon(pm), f"Asc. {a_idx}: {nd.name}{star}{stat0}")
                it.setData(Qt.ItemDataRole.UserRole, aid)
                if nd.is_notable or nd.is_keystone:
                    it.setForeground(QColor("#ffbe6b"))
                self.lst_steps.addItem(it)

        if self._last_path:
            hdr2 = QListWidgetItem("🧭 RUTA EN EL ÁRBOL PRINCIPAL:")
            hdr2.setForeground(QColor("#fde047"))
            self.lst_steps.addItem(hdr2)
            for idx, nid in enumerate(self._last_path, start=1):
                nd = self.tree_graph.nodes[nid]
                star = " ⭐" if (nd.is_notable or nd.is_keystone) else ""
                stat_hint = f"\n   {nd.stats[0][:55]}" if nd.stats else ""
                pm = self.icon_mgr.get_passive_node_pixmap(nd.name, size=26)
                prefix = "👉 PASO 1 (SIGUIENTE): " if idx == 1 else f"Paso {idx}: "
                it = QListWidgetItem(QIcon(pm), f"{prefix}{nd.name}{star}{stat_hint}")
                it.setData(Qt.ItemDataRole.UserRole, nid)
                if idx == 1:
                    it.setForeground(QColor("#fde047"))
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
                elif nd.is_notable or nd.is_keystone:
                    it.setForeground(QColor("#ffbe6b"))
                self.lst_steps.addItem(it)
        elif self._last_passives_missing:
            self.lst_steps.addItem(
                "⚠️ Esta etapa no trae nodos de pasiva reconocibles.\n\n"
                "Pega una build de Path of Building o añade nombres de Notables/Keystones "
                "en el editor para ver el camino paso a paso en este mapa."
            )
        elif not asc_targets:
            self.lst_steps.addItem(
                "¡Todos los Notables reconocidos de esta etapa están conectados!\n\n"
                "Pulsa '🌟 Build Completa' arriba para ver toda la ruta hasta Endgame, "
                "o haz doble clic en cualquier Notable del mapa para añadirlo."
            )

    def _on_search_changed(self, text: str) -> None:
        self._pending_search_text = text
        self._search_timer.start()

    def _apply_search_filter(self) -> None:
        q = self._pending_search_text.strip().lower()
        self._search_matches.clear()
        if len(q) >= 3:
            for nid, item in self._node_items.items():
                nd = item.node
                if q in nd.name.lower() or any(q in s.lower() for s in nd.stats):
                    self._search_matches.add(nid)
                    if len(self._search_matches) >= 60:
                        break
        self._redraw_highlights(self._last_asc_targets)

    def _focus_first_search_match(self) -> None:
        if not self._search_matches:
            return
        ordered = sorted(
            self._search_matches,
            key=lambda i: (
                not (
                    self.tree_graph.nodes[i].ascendancy_name
                    and self.tree_graph.nodes[i].ascendancy_name.lower() == self._active_center_asc_low
                ),
                not self.tree_graph.nodes[i].is_notable
                and not self.tree_graph.nodes[i].is_keystone,
            ),
        )
        nd = self.tree_graph.nodes.get(ordered[0])
        if (
            nd
            and nd.ascendancy_name
            and nd.ascendancy_name.lower() != self._active_center_asc_low
            and not self._show_ascendancies
        ):
            self.btn_toggle_asc.setChecked(True)
        self.center_on_node(ordered[0])

    def _select_node(self, node: PassiveNode) -> None:
        self._selected_node_id = node.node_id
        name = node.name or f"Nodo {node.node_id}"
        self.lbl_summary.setToolTip(f"Nodo seleccionado: {name} (ID {node.node_id})")

    def _on_weapon_set_view_changed(self, _idx: int = 0) -> None:
        if not hasattr(self, "cmb_weapon_set_view"):
            return
        self._weapon_set_view = str(self.cmb_weapon_set_view.currentData() or "all")
        self._redraw_highlights(self._last_asc_targets)

    def _cycle_selected_weapon_set(self) -> None:
        nid = self._selected_node_id
        if nid is None or nid not in self.tree_graph.nodes:
            self.lbl_summary.setToolTip("Haz clic en un nodo del mapa y luego pulsa '⚔️ Set 1/2'.")
            return
        nd = self.tree_graph.nodes[nid]
        if nd.ascendancy_name or nd.classes_start:
            self.lbl_summary.setToolTip("Los puntos de Conjunto de Arma solo aplican al árbol principal.")
            return
        cur_set = 1 if nid in self._last_ws1_targets else (2 if nid in self._last_ws2_targets else 0)
        next_set = (cur_set + 1) % 3  # 0 -> 1 -> 2 -> 0
        if self.on_set_node_weapon_set is not None:
            self.on_set_node_weapon_set(nid, next_set)
            return
        if self._last_stage is not None:
            s1 = [int(x) for x in (self._last_stage.weapon_set1_nodes or []) if int(x) != nid]
            s2 = [int(x) for x in (self._last_stage.weapon_set2_nodes or []) if int(x) != nid]
            if next_set == 1:
                s1.append(nid)
            elif next_set == 2:
                s2.append(nid)
            self._last_stage.weapon_set1_nodes = s1
            self._last_stage.weapon_set2_nodes = s2
        if self._last_char is not None:
            self.refresh_tree_state(self._last_char, self._last_build, self._last_stage)

    def _toggle_manual_alloc_selected(self) -> None:
        nid = self._selected_node_id
        if nid is None or self._last_char is None:
            self.lbl_summary.setToolTip("Selecciona un nodo en el mapa (clic) para marcarlo manualmente.")
            return
        if nid not in self.tree_graph.nodes:
            return
        is_alloc = nid in self._last_allocated
        if self.on_manual_toggle_node is not None:
            self.on_manual_toggle_node(nid, not is_alloc)
            return
        # Fallback local
        if is_alloc:
            if nid not in self._last_char.manual_unallocated_passive_ids:
                self._last_char.manual_unallocated_passive_ids.append(nid)
            if nid in self._last_char.manual_allocated_passive_ids:
                self._last_char.manual_allocated_passive_ids.remove(nid)
        else:
            if nid not in self._last_char.manual_allocated_passive_ids:
                self._last_char.manual_allocated_passive_ids.append(nid)
            if nid in self._last_char.manual_unallocated_passive_ids:
                self._last_char.manual_unallocated_passive_ids.remove(nid)
        self.refresh_tree_state(self._last_char, self._last_build, self._last_stage)

    def _on_step_item_clicked(self, item: QListWidgetItem) -> None:
        nid = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(nid, int):
            self._selected_node_id = nid
            nd = self.tree_graph.nodes.get(nid)
            if (
                nd
                and nd.ascendancy_name
                and nd.ascendancy_name.lower() != self._active_center_asc_low
                and not self._show_ascendancies
            ):
                self.btn_toggle_asc.setChecked(True)
            self.center_on_node(nid)

    def center_on_node(self, nid: int) -> None:
        if not self._base_built:
            self._ensure_scene_initialized()
        nd = self.tree_graph.nodes.get(nid)
        if nd:
            if (
                nd.ascendancy_name
                and nd.ascendancy_name.lower() != self._active_center_asc_low
                and not self._show_ascendancies
            ):
                self.btn_toggle_asc.setChecked(True)
            self._select_node(nd)
        item = self._node_items.get(nid)
        if item is not None:
            if self.canvas.transform().m11() < 0.45:
                self.canvas.resetTransform()
                self.canvas.scale(0.70, 0.70)
            self.canvas.centerOn(item.pos())
            return
        if nd:
            self.canvas.centerOn(QPointF(nd.x * COORD_SCALE, nd.y * COORD_SCALE))

    def center_on_allocated(self) -> None:
        pts = [
            (
                self.tree_graph.nodes[nid].x * COORD_SCALE,
                self.tree_graph.nodes[nid].y * COORD_SCALE,
            )
            for nid in self._last_allocated
            if nid in self.tree_graph.nodes
            and not self.tree_graph.nodes[nid].ascendancy_name
            and not self.tree_graph.nodes[nid].classes_start
        ]
        if not pts:
            start_id = self.tree_graph.get_class_start_id(self._last_cls_name, self._last_asc_name)
            if start_id is not None and start_id in self.tree_graph.nodes:
                st_nd = self.tree_graph.nodes[start_id]
                pts = [(st_nd.x * COORD_SCALE, st_nd.y * COORD_SCALE)]
        if pts:
            if self.canvas.transform().m11() < 0.30:
                self.canvas.resetTransform()
                self.canvas.scale(0.55, 0.55)
            avg_x = sum(p[0] for p in pts) / len(pts)
            avg_y = sum(p[1] for p in pts) / len(pts)
            self.canvas.centerOn(QPointF(avg_x, avg_y))

    def center_on_next_step(self) -> None:
        if self._last_path:
            self.center_on_node(self._last_path[0])
        elif self._last_asc_path:
            self.center_on_node(self._last_asc_path[0])
        else:
            self.center_on_allocated()

    def fit_overview(self, include_ascendancies: Optional[bool] = None) -> None:
        inc_asc = self._show_ascendancies if include_ascendancies is None else bool(include_ascendancies)
        bound = 19000.0 if inc_asc else 13800.0
        main_rect = QRectF(
            -bound * COORD_SCALE,
            -bound * COORD_SCALE,
            (bound * 2.0) * COORD_SCALE,
            (bound * 2.0) * COORD_SCALE,
        )
        self.canvas.fitInView(main_rect, Qt.AspectRatioMode.KeepAspectRatio)

    def _fit_overview(self) -> None:
        if not self._can_handle_tree_shortcut():
            return
        self.fit_overview()
