"""
Gestor centralizado de recursos gráficos e iconos oficiales de Path of Exile 2:
1. Hojas de sprites WebP del Árbol Pasivo 1.0 (skills.webp, frame.webp, group-background.webp,
   background-druid.webp, background-shadow.webp, etc.) para renderizar el árbol real del juego,
   retratos de Clase/Ascendencia e iconos de cada Notable/Keystone.
2. Índice y caché en disco de iconos 4K de Gemas de Habilidad, Gemas de Soporte e Ítems Únicos
   (data/icon_index.json + data/assets/icons/), con descarga asíncrona sin bloquear la interfaz
   y emblemas ARPG vectoriales de respaldo inmediato.
"""
from __future__ import annotations

import collections
import gzip
import hashlib
import html as html_lib
import json
import re
import threading
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QImageReader,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)

from .storage import DATA_DIR, ensure_data_dir
from .tree_data import TREE_ASSETS_BASE_URL, TREE_ASSETS_FALLBACK_URLS, TREE_SPRITES_DIR, PassiveTreeGraph

ICONS_CACHE_DIR = DATA_DIR / "assets" / "icons"
ICON_INDEX_FILE = DATA_DIR / "icon_index.json"

CORE_TREE_SHEETS = [
    "group-background.webp",
    "frame.webp",
    "skills.webp",
    "mastery-effect-active.webp",
    "background-druid.webp",
    "background-shadow.webp",
    "background-witch.webp",
    "background-warrior.webp",
    "background-ranger.webp",
    "background-monk.webp",
    "background-mercenary.webp",
    "background-sorceress.webp",
    "background-huntress.webp",
    "background-duelist.webp",
]

HEADERS_GZIP = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0",
    "Accept-Encoding": "gzip",
}

# Alias comunes de guías de Mobalytics hacia nombres actuales de gemas en PoE 2 1.0
GEM_NAME_ALIASES: dict[str, list[str]] = {
    "cooldown recovery": ["ingenuity", "cooldown recovery"],
    "melee physical damage": ["heavy swing", "melee physical damage", "brutality"],
    "faster attacks": ["martial tempo", "rapid attacks"],
    "rapid attacks": ["rapid attacks", "martial tempo"],
    "faster projectiles": ["acceleration", "faster projectiles"],
    "critical damage": ["inevitable critical", "supercritical", "critical"],
    "fire penetration": ["fire penetration", "fire mastery"],
    "cold penetration": ["cold penetration", "cold exposure", "cold mastery"],
    "elemental focus": ["controlled destruction", "elemental focus"],
    "shockwave totem": ["shockwave totem", "ancestral warrior totem"],
    "bloodstalker": ["bloodstalker", "first blood"],
}


def _fetch_bytes(url: str, timeout: int = 18) -> bytes:
    req = urllib.request.Request(url, headers=HEADERS_GZIP)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        if resp.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
        return raw


def clean_candidate_names(raw_label: str) -> list[str]:
    """
    Convierte etiquetas como 'Maul (Generador de Rage)' o 'Rapid Attacks / Martial Tempo'
    en una lista limpia de nombres candidatos en inglés: ['Maul'] o ['Rapid Attacks', 'Martial Tempo'].
    """
    if not raw_label:
        return []
    # Quitar notas entre paréntesis o corchetes
    s = re.sub(r"\([^)]*\)", "", raw_label)
    s = re.sub(r"\[[^\]]*\]", "", s)
    if ":" in s:
        s = s.split(":", -1)[-1] if s.lower().startswith("ascend") else s.split(":", 1)[0]

    parts = re.split(r"[/+|]|->", s)
    out: list[str] = []
    for p in parts:
        c = p.strip(" \t\r\n•-*—")
        if len(c) >= 3:
            out.append(c)
            low = c.lower()
            if low in GEM_NAME_ALIASES:
                for al in GEM_NAME_ALIASES[low]:
                    if al not in [x.lower() for x in out]:
                        out.append(al)
    return out


class IconManager(QObject):
    """Gestor de sprites del árbol e iconos 4K con señales Qt cuando terminan descargas en 2do plano."""

    assets_updated = Signal()
    tree_sprites_updated = Signal()

    _MAX_CROPPED_CACHE = 512
    _MAX_ICON_CACHE = 512

    def __init__(self, tree_graph: PassiveTreeGraph) -> None:
        super().__init__()
        self.tree_graph = tree_graph
        ensure_data_dir()
        TREE_SPRITES_DIR.mkdir(parents=True, exist_ok=True)
        ICONS_CACHE_DIR.mkdir(parents=True, exist_ok=True)

        self._sheet_pixmaps: dict[str, QPixmap] = {}
        self._cropped_cache: collections.OrderedDict[str, QPixmap] = collections.OrderedDict()
        self._icon_pixmaps: collections.OrderedDict[str, QPixmap] = collections.OrderedDict()

        # Índices: nombre_lower -> {"url": ..., "color": ...}
        self.skills_index: dict[str, dict[str, str]] = {}
        self.supports_index: dict[str, dict[str, str]] = {}
        self.uniques_index: dict[str, str] = {}
        self.currency_index: dict[str, str] = {}
        self.bases_index: dict[str, str] = {}

        self._pending_urls: set[str] = set()
        self._lock = threading.Lock()
        self._executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="poe2_icons")

        self._load_local_index()

    # --------------------------------------------------------------------------
    # 1. CARGA Y DESCARGA DE SPRITES DEL ÁRBOL E ÍNDICE DE GEMAS/ÚNICOS
    # --------------------------------------------------------------------------
    def _load_local_index(self) -> None:
        if ICON_INDEX_FILE.is_file():
            try:
                data = json.loads(ICON_INDEX_FILE.read_text(encoding="utf-8"))
                self.skills_index = dict(data.get("skills") or {})
                self.supports_index = dict(data.get("supports") or {})
                self.uniques_index = dict(data.get("uniques") or {})
                self.currency_index = dict(data.get("currency") or {})
                self.bases_index = dict(data.get("bases") or {})
            except Exception:
                pass

    def _save_local_index(self) -> None:
        try:
            ICON_INDEX_FILE.write_text(
                json.dumps(
                    {
                        "skills": self.skills_index,
                        "supports": self.supports_index,
                        "uniques": self.uniques_index,
                        "currency": self.currency_index,
                        "bases": self.bases_index,
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
        except Exception:
            pass

    def register_trade_item_icon(self, item_name: str, icon_url: str) -> None:
        if not item_name or not icon_url:
            return
        key = item_name.strip().lower()
        if key and icon_url.startswith("http"):
            with self._lock:
                if key not in self.uniques_index:
                    self.uniques_index[key] = icon_url

    def start_background_asset_sync(self) -> None:
        """Descarga en segundo plano las hojas WebP faltantes del árbol y construye icon_index.json si falta."""
        if getattr(self, "_shutting_down", False):
            return
        self._executor.submit(self._sync_worker)

    def _lru_get(self, cache: collections.OrderedDict[str, QPixmap], key: str) -> Optional[QPixmap]:
        pm = cache.get(key)
        if pm is not None:
            cache.move_to_end(key)
        return pm

    def _lru_put(self, cache: collections.OrderedDict[str, QPixmap], key: str, pm: QPixmap, max_size: int) -> None:
        cache[key] = pm
        cache.move_to_end(key)
        while len(cache) > max_size:
            cache.popitem(last=False)

    def _sync_worker(self) -> None:
        changed = False
        tree_changed = False

        # A. Hojas WebP oficiales del Árbol Pasivo 1.0 (repo propio + fallback PoB2)
        for sheet in CORE_TREE_SHEETS:
            if getattr(self, "_shutting_down", False):
                return
            dest = TREE_SPRITES_DIR / sheet
            if not dest.is_file() or dest.stat().st_size < 100:
                for base_url in TREE_ASSETS_FALLBACK_URLS:
                    try:
                        raw = _fetch_bytes(f"{base_url.rstrip('/')}/{sheet}", timeout=22)
                        if len(raw) > 100:
                            tmp = dest.with_suffix(dest.suffix + ".tmp")
                            tmp.write_bytes(raw)
                            tmp.replace(dest)
                            changed = True
                            tree_changed = True
                            break
                    except Exception:
                        continue

        if tree_changed and not getattr(self, "_shutting_down", False):
            # Emitir enseguida para que el hilo GUI limpie cachés de QPixmap y repinte sin esperar a PoE2DB
            self.tree_sprites_updated.emit()

        # B. Índice de iconos 4K de Gemas Activas, Soportes y Únicos desde PoE2DB
        if not self.skills_index or not self.supports_index or not self.uniques_index:
            changed |= self._scrape_poe2db_icon_catalog()

        # C. Índice de iconos oficiales de Currency/Crafteo y Bases de equipo desde PoE2DB
        if not self.currency_index or not self.bases_index or "waystone (tier 15)" not in self.bases_index:
            changed |= self._scrape_poe2db_crafting_and_bases()

        if not getattr(self, "_shutting_down", False) and changed:
            self.assets_updated.emit()

    def clear_tree_pixmap_caches(self) -> None:
        """Debe invocarse únicamente en el hilo GUI de Qt."""
        self._sheet_pixmaps.clear()
        self._cropped_cache.clear()

    def shutdown(self) -> None:
        self._shutting_down = True
        try:
            self._executor.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass

    def _scrape_poe2db_icon_catalog(self) -> bool:
        updated = False
        re_img = re.compile(r'src=["\'](https://cdn\.poe2db\.tw/image/[^"\']+\.webp)["\']', re.IGNORECASE)
        re_cap = re.compile(r'<figcaption[^>]*>\s*<a[^>]*class=["\']([^"\']*)["\'][^>]*>([^<]+)</a>', re.IGNORECASE)

        for url, target_dict in (
            ("https://poe2db.tw/us/Skill_Gems", self.skills_index),
            ("https://poe2db.tw/us/Support_Gems", self.supports_index),
        ):
            try:
                txt = _fetch_bytes(url, timeout=20).decode("utf-8", errors="ignore")
                # Escaneo lineal por bloques pequeños sin backtracking cuadrático
                pos = 0
                while True:
                    m_img = re_img.search(txt, pos)
                    if not m_img:
                        break
                    window = txt[m_img.end() : m_img.end() + 450]
                    m_cap = re_cap.search(window)
                    if m_cap:
                        img_url = m_img.group(1)
                        cls_attr = m_cap.group(1)
                        name = html_lib.unescape(m_cap.group(2)).strip()
                        if name:
                            color = (
                                "red"
                                if "gem_red" in cls_attr
                                else ("green" if "gem_green" in cls_attr else ("blue" if "gem_blue" in cls_attr else "gold"))
                            )
                            target_dict[name.lower()] = {"url": img_url, "color": color}
                            base_no_roman = re.sub(r"\s+(?:I|II|III|IV|V)$", "", name, flags=re.IGNORECASE).strip()
                            if base_no_roman.lower() not in target_dict:
                                target_dict[base_no_roman.lower()] = {"url": img_url, "color": color}
                    pos = m_img.end()
                updated = True
            except Exception:
                pass

        re_uname = re.compile(r'<span\s+class=["\']uniqueName["\']>([^<]+)</span>', re.IGNORECASE)
        try:
            utxt = _fetch_bytes("https://poe2db.tw/us/Unique_item", timeout=20).decode("utf-8", errors="ignore")
            pos = 0
            while True:
                m_img = re_img.search(utxt, pos)
                if not m_img:
                    break
                window = utxt[m_img.end() : m_img.end() + 650]
                m_un = re_uname.search(window)
                if m_un:
                    uname = html_lib.unescape(m_un.group(1)).strip()
                    if uname:
                        self.uniques_index[uname.lower()] = m_img.group(1)
                pos = m_img.end()
            updated = True
        except Exception:
            pass

        if updated:
            self._save_local_index()
        return updated

    def _scrape_poe2db_crafting_and_bases(self) -> bool:
        """Indexa URLs oficiales .webp de currency/omens/esencias/runas y bases de armas/armaduras."""
        updated = False
        re_inside = re.compile(
            r'<a[^>]*class=["\'][^"\']*(?:item_currency|whiteitem|SoulCore)[^"\']*["\'][^>]*>'
            r'\s*<img[^>]+src=["\'](https://cdn\.poe2db\.tw/image/Art/2DItems/[^"\']+\.webp)["\'][^>]*>'
            r'\s*([^<]{2,80})</a>',
            re.IGNORECASE,
        )
        re_img = re.compile(
            r'src=["\'](https://cdn\.poe2db\.tw/image/Art/2DItems/[^"\']+\.webp)["\']',
            re.IGNORECASE,
        )
        re_sib_a = re.compile(
            r'<a[^>]*class=["\'][^"\']*(?:item_currency|whiteitem|SoulCore)[^"\']*["\'][^>]*>([^<]{2,80})</a>',
            re.IGNORECASE,
        )

        # 1. Currency, Esencias, Omens, Runas, Soul Cores, Catalysts, Emociones
        for url in (
            "https://poe2db.tw/us/Stackable_Currency",
            "https://poe2db.tw/us/Essence",
            "https://poe2db.tw/us/Omen",
            "https://poe2db.tw/us/Rune",
            "https://poe2db.tw/us/Soul_Core",
        ):
            try:
                txt = _fetch_bytes(url, timeout=20).decode("utf-8", errors="ignore")
                page_hits = 0
                for m in re_inside.finditer(txt):
                    nm = html_lib.unescape(m.group(2)).strip().lower()
                    if nm and nm not in self.currency_index:
                        self.currency_index[nm] = m.group(1)
                        page_hits += 1
                pos = 0
                while True:
                    m_img = re_img.search(txt, pos)
                    if not m_img:
                        break
                    img_url = m_img.group(1)
                    pos = m_img.end()
                    if "/uniques/" in img_url.lower():
                        continue
                    win = txt[pos : pos + 900]
                    ma = re_sib_a.search(win)
                    if ma:
                        nm = html_lib.unescape(ma.group(1)).strip().lower()
                        if nm and nm not in self.currency_index:
                            self.currency_index[nm] = img_url
                            page_hits += 1
                if page_hits > 0:
                    updated = True
            except Exception:
                pass

        # 2. Bases de Armas, Armaduras, Joyería y Waystones (sin únicos ni currency)
        for url in (
            "https://poe2db.tw/us/Daggers",
            "https://poe2db.tw/us/Two_Hand_Maces",
            "https://poe2db.tw/us/Bows",
            "https://poe2db.tw/us/Wands",
            "https://poe2db.tw/us/Sceptres",
            "https://poe2db.tw/us/Body_Armours",
            "https://poe2db.tw/us/Boots",
            "https://poe2db.tw/us/Helmets",
            "https://poe2db.tw/us/Rings",
            "https://poe2db.tw/us/Amulets",
            "https://poe2db.tw/us/Waystones",
        ):
            try:
                txt = _fetch_bytes(url, timeout=20).decode("utf-8", errors="ignore")
                page_hits = 0
                pos = 0
                while True:
                    m_img = re_img.search(txt, pos)
                    if not m_img:
                        break
                    img_url = m_img.group(1)
                    pos = m_img.end()
                    low_url = img_url.lower()
                    if "/uniques/" in low_url or "/currency/" in low_url or "omen" in low_url:
                        continue
                    win = txt[pos : pos + 900]
                    ma = re_sib_a.search(win)
                    if ma:
                        nm = html_lib.unescape(ma.group(1)).strip().lower()
                        if nm and nm not in self.bases_index:
                            self.bases_index[nm] = img_url
                            page_hits += 1
                if page_hits > 0:
                    updated = True
            except Exception:
                pass

        if updated:
            self._save_local_index()
        return updated

    # --------------------------------------------------------------------------
    # 2. ACCESO A SPRITES DEL ÁRBOL PASIVO (FONDOS, MARCOS, RETRATOS E ICONOS)
    # --------------------------------------------------------------------------
    def get_sheet_pixmap(self, sheet_name: str) -> Optional[QPixmap]:
        if sheet_name in self._sheet_pixmaps:
            return self._sheet_pixmaps[sheet_name]
        path = TREE_SPRITES_DIR / sheet_name
        if not path.is_file():
            return None
        pm = QPixmap(str(path))
        if pm.isNull():
            return None
        self._sheet_pixmaps[sheet_name] = pm
        return pm

    def get_tree_sprite(
        self,
        sheet_name: str,
        sprite_key: str,
        target_size: Optional[tuple[int, int]] = None,
        circular_mask: bool = False,
        cache_sheet: bool = True,
    ) -> Optional[QPixmap]:
        cache_key = f"{sheet_name}|{sprite_key}|{target_size}|{circular_mask}"
        cached = self._lru_get(self._cropped_cache, cache_key)
        if cached is not None:
            return cached

        self.tree_graph.ensure_loaded()
        coords_map = self.tree_graph.sprite_coords.get(sheet_name) or {}
        rect = coords_map.get(sprite_key)
        if not rect:
            return None

        x, y, w, h = rect
        cropped: Optional[QPixmap] = None
        if sheet_name in self._sheet_pixmaps:
            cropped = self._sheet_pixmaps[sheet_name].copy(QRect(x, y, w, h))
        elif not cache_sheet and sheet_name.startswith("background-"):
            path = TREE_SPRITES_DIR / sheet_name
            if not path.is_file():
                return None
            # Evita retener una hoja WebP de 34-51 MB en RAM solo para recortar un medallón de 44x44.
            reader = QImageReader(str(path))
            reader.setClipRect(QRect(x, y, w, h))
            img = reader.read()
            if not img.isNull():
                cropped = QPixmap.fromImage(img)
            else:
                tmp_pm = QPixmap(str(path))
                if not tmp_pm.isNull():
                    cropped = tmp_pm.copy(QRect(x, y, w, h))
        else:
            sheet_pm = self.get_sheet_pixmap(sheet_name)
            if sheet_pm is not None:
                cropped = sheet_pm.copy(QRect(x, y, w, h))

        if cropped is None or cropped.isNull():
            return None

        if target_size is not None:
            cropped = cropped.scaled(
                target_size[0],
                target_size[1],
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )

        if circular_mask:
            cropped = _apply_circular_frame(cropped)

        self._lru_put(self._cropped_cache, cache_key, cropped, self._MAX_CROPPED_CACHE)
        return cropped

    def find_class_or_ascendancy_portrait(
        self, class_name: str = "", ascendancy: str = "", size: int = 40
    ) -> Optional[QPixmap]:
        """Recorta el medallón oficial de Ascendencia o Clase (ej. Shaman o Assassin) sin retener la hoja completa."""
        from .mobalytics_importer import canonical_ascendancy_name

        self.tree_graph.ensure_loaded()
        asc_low = canonical_ascendancy_name(ascendancy).strip().lower()
        raw_asc_low = (ascendancy or "").strip().lower()
        cls_low = (class_name or "").strip().lower()

        sprite_id = ""
        # Primera pasada: buscar coincidencia exacta de Ascendencia en todo el catálogo
        if asc_low or raw_asc_low:
            for cl in self.tree_graph.classes_visual:
                for asc in cl.get("ascendancies") or []:
                    a_nm = asc.get("name", "").lower()
                    a_id = asc.get("id", "").lower()
                    if a_nm in (asc_low, raw_asc_low) or a_id in (asc_low, raw_asc_low):
                        sprite_id = asc.get("img", "")
                        break
                if sprite_id:
                    break
        # Fallback: retrato de la clase base si no hubo coincidencia de Ascendencia
        if not sprite_id and cls_low:
            for cl in self.tree_graph.classes_visual:
                if cl.get("name", "").lower() == cls_low:
                    sprite_id = cl.get("img", "")
                    if sprite_id:
                        break

        if not sprite_id:
            return None

        for sheet_name, entries in self.tree_graph.sprite_coords.items():
            if sheet_name.startswith("background-") and sprite_id in entries:
                return self.get_tree_sprite(
                    sheet_name,
                    sprite_id,
                    target_size=(size, size),
                    circular_mask=True,
                    cache_sheet=False,
                )
        return None

    def get_passive_node_pixmap(self, label_or_name: str, size: int = 28) -> QPixmap:
        """Obtiene el icono oficial de un Notable/Keystone/Ascendencia directamente desde skills.webp."""
        self.tree_graph.ensure_loaded()
        candidates = clean_candidate_names(label_or_name)
        candidates.insert(0, label_or_name.strip())

        matched_node = None
        for cand in candidates:
            clow = cand.lower()
            if clow in self.tree_graph.by_name_lower:
                nlist = self.tree_graph.by_name_lower[clow]
                matched_node = next((n for n in nlist if n.is_notable or n.is_keystone or n.ascendancy_name), nlist[0])
                break
            # Búsqueda embebida en frases (ej. "Ascendencia 1: First Blood")
            for nm, nlist in self.tree_graph.by_name_lower.items():
                if len(nm) >= 5 and nm in clow and any(n.is_notable or n.is_keystone or n.ascendancy_name for n in nlist):
                    matched_node = next((n for n in nlist if n.is_notable or n.is_keystone or n.ascendancy_name), nlist[0])
                    break
            if matched_node:
                break

        if matched_node and matched_node.icon:
            sp = self.get_tree_sprite("skills.webp", matched_node.icon, target_size=(size, size), circular_mask=True)
            if sp is not None:
                return sp

        return _make_fallback_badge(label_or_name, size=size, palette="passive")

    # --------------------------------------------------------------------------
    # 3. ICONOS 4K DE HABILIDADES, GEMAS DE SOPORTE E ÍTEMS ÚNICOS
    # --------------------------------------------------------------------------
    def get_skill_pixmap(self, skill_label: str, size: int = 38) -> QPixmap:
        info = self._lookup_in_gem_dict(skill_label, self.skills_index)
        if not info:
            # Algunas habilidades de Ascendencia (ej. Bloodstalker -> First Blood) tienen icono en el árbol pasivo
            try:
                self.tree_graph.ensure_loaded()
            except Exception:
                pass
            for cand in clean_candidate_names(skill_label):
                if cand.lower() in self.tree_graph.by_name_lower:
                    return self.get_passive_node_pixmap(cand, size=size)
            info = self._lookup_in_gem_dict(skill_label, self.supports_index)

        if info and info.get("url"):
            pm = self._get_or_queue_url_pixmap(info["url"], size=size, rounded=True)
            if pm is not None:
                return pm
            return _make_fallback_badge(skill_label, size=size, palette=info.get("color", "gold"))

        return _make_fallback_badge(skill_label, size=size, palette="gold")

    def get_support_pixmap(self, support_label: str, size: int = 24) -> QPixmap:
        info = self._lookup_in_gem_dict(support_label, self.supports_index)
        if not info:
            info = self._lookup_in_gem_dict(support_label, self.skills_index)

        if info and info.get("url"):
            pm = self._get_or_queue_url_pixmap(info["url"], size=size, rounded=True)
            if pm is not None:
                return pm
            return _make_fallback_badge(support_label, size=size, palette=info.get("color", "cyan"))

        return _make_fallback_badge(support_label, size=size, palette="cyan")

    def get_unique_pixmap(self, unique_name: str, size: int = 32, direct_url: str = "") -> QPixmap:
        url = direct_url
        if not url and unique_name:
            ulow = unique_name.strip().lower()
            if "—" in ulow:
                ulow = ulow.split("—", 1)[0].strip()
            with self._lock:
                url = self.uniques_index.get(ulow, "")
                u_snap = list(self.uniques_index.items()) if (not url and ulow) else []
            if not url and u_snap:
                for k, v in u_snap:
                    if ulow == k or (len(ulow) >= 5 and ulow in k):
                        url = v
                        break

        if url:
            pm = self._get_or_queue_url_pixmap(url, size=size, rounded=False)
            if pm is not None:
                return pm

        return _make_fallback_badge(unique_name or "U", size=size, palette="unique")

    def get_crafting_material_pixmap(self, name_en: str, size: int = 34) -> Optional[QPixmap]:
        """Devuelve el icono oficial de PoE 2 de un orbe, esencia, omen, runa, catalyst o emoción."""
        if not name_en or not self.currency_index:
            return None
        key = name_en.strip().lower()
        candidates = [key]
        # Alias entre nombres clásicos y nombres 1.0 de PoE 2
        if key.startswith("distilled "):
            emo = key.replace("distilled ", "", 1)
            candidates.extend([
                f"diluted liquid {emo}",
                f"liquid {emo}",
                f"concentrated liquid {emo}",
                f"potent liquid {emo}",
            ])
        url = ""
        with self._lock:
            for cand in candidates:
                if cand in self.currency_index:
                    url = self.currency_index[cand]
                    break
            c_snap = list(self.currency_index.items()) if (not url and key and len(key) >= 6) else []
        if not url and c_snap:
            for k, v in c_snap:
                if key == k or key in k:
                    url = v
                    break
        if not url:
            return None
        return self._get_or_queue_url_pixmap(url, size=size, rounded=False)

    def get_base_item_pixmap(
        self,
        base_name: str,
        item_class: str = "",
        max_w: int = 110,
        max_h: int = 128,
    ) -> Optional[QPixmap]:
        """Devuelve el arte oficial de una base de arma/armadura/joya respetando su aspecto."""
        if not self.bases_index:
            return None
        raw = (base_name or "").strip().lower()
        stripped = re.sub(r"^(?:expert|advanced|superior|exceptional)\s+", "", raw).strip()
        candidates = [raw, stripped]
        # Respaldo por palabra clave de la base o clase (ej. "dagger", "maul", "bow", "wand", "robe", "cuirass", "boots", "hood", "ring", "amulet")
        cls_keywords = {
            "dagger": ["obsidian dagger", "ritual dagger", "moon dagger", "glass shank", "dagger"],
            "two hand mace": ["forge maul", "oak greathammer", "maul", "greathammer"],
            "bow": ["recurve bow", "warden bow", "shortbow", "bow"],
            "wand": ["attuned wand", "siphoning wand", "bone wand", "wand"],
            "sceptre": ["omen sceptre", "lupine sceptre", "stoic sceptre", "sceptre"],
            "body armour": ["robe", "cuirass", "plate", "mantle"],
            "boots": ["boots", "greaves"],
            "helmet": ["hood", "greathelm", "helm", "crown"],
            "ring": ["ruby ring", "iron ring", "ring"],
            "amulet": ["solar amulet", "amber amulet", "azure amulet", "amulet"],
            "waystone": ["waystone (tier 15)", "waystone (tier 1)", "waystone"],
        }
        url = ""
        with self._lock:
            for cand in candidates:
                if cand and cand in self.bases_index:
                    url = self.bases_index[cand]
                    break
            b_snap = list(self.bases_index.items()) if not url else []
        if not url and b_snap:
            for cand in candidates:
                if not cand:
                    continue
                last_word = cand.split()[-1]
                for k, v in b_snap:
                    if last_word and len(last_word) >= 3 and last_word in k:
                        url = v
                        break
                if url:
                    break
        if not url and item_class and b_snap:
            with self._lock:
                b_map = dict(self.bases_index)
            for kw in cls_keywords.get(item_class.strip().lower(), []):
                if kw in b_map:
                    url = b_map[kw]
                    break
                for k, v in b_snap:
                    if kw in k:
                        url = v
                        break
                if url:
                    break
        if not url:
            return None
        return self._get_or_queue_url_pixmap_fit(url, max_w=max_w, max_h=max_h)

    def _get_or_queue_url_pixmap_fit(
        self, url: str, max_w: int, max_h: int
    ) -> Optional[QPixmap]:
        cache_key = f"fit|{url}|{max_w}x{max_h}"
        cached = self._lru_get(self._icon_pixmaps, cache_key)
        if cached is not None:
            return cached

        url_hash = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]
        ext = ".png" if url.lower().endswith(".png") else ".webp"
        file_path = ICONS_CACHE_DIR / f"{url_hash}{ext}"

        if file_path.is_file() and file_path.stat().st_size > 60:
            pm = QPixmap(str(file_path))
            if not pm.isNull():
                scaled = pm.scaled(
                    max_w,
                    max_h,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                self._lru_put(self._icon_pixmaps, cache_key, scaled, self._MAX_ICON_CACHE)
                return scaled

        with self._lock:
            if url not in self._pending_urls:
                self._pending_urls.add(url)
                self._executor.submit(self._download_single_icon, url, file_path)
        return None

    def _lookup_in_gem_dict(
        self, raw_label: str, index_dict: dict[str, dict[str, str]]
    ) -> Optional[dict[str, str]]:
        if not index_dict:
            return None
        candidates = clean_candidate_names(raw_label)
        with self._lock:
            for cand in candidates:
                cl = cand.lower()
                if cl in index_dict:
                    return index_dict[cl]
            snap = list(index_dict.items())
        for cand in candidates:
            cl = cand.lower()
            if len(cl) >= 4:
                for k, val in snap:
                    if cl in k or k in cl:
                        return val
        return None

    def _get_or_queue_url_pixmap(
        self, url: str, size: int, rounded: bool = True
    ) -> Optional[QPixmap]:
        cache_key = f"{url}|{size}|{rounded}"
        cached = self._lru_get(self._icon_pixmaps, cache_key)
        if cached is not None:
            return cached

        url_hash = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]
        ext = ".png" if url.lower().endswith(".png") else ".webp"
        file_path = ICONS_CACHE_DIR / f"{url_hash}{ext}"

        if file_path.is_file() and file_path.stat().st_size > 60:
            pm = QPixmap(str(file_path))
            if not pm.isNull():
                scaled = pm.scaled(
                    size,
                    size,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                if rounded:
                    scaled = _apply_rounded_gem_frame(scaled, size)
                self._lru_put(self._icon_pixmaps, cache_key, scaled, self._MAX_ICON_CACHE)
                return scaled

        # Encolar descarga asíncrona
        with self._lock:
            if url not in self._pending_urls:
                self._pending_urls.add(url)
                self._executor.submit(self._download_single_icon, url, file_path)
        return None

    def _download_single_icon(self, url: str, dest: Path) -> None:
        try:
            if getattr(self, "_shutting_down", False):
                return
            raw = _fetch_bytes(url, timeout=15)
            if len(raw) > 60:
                tmp = dest.with_suffix(dest.suffix + ".tmp")
                tmp.write_bytes(raw)
                tmp.replace(dest)
                if not getattr(self, "_shutting_down", False):
                    self.assets_updated.emit()
        except Exception:
            pass
        finally:
            with self._lock:
                self._pending_urls.discard(url)


# ==============================================================================
# UTILIDADES GRÁFICAS (MÁSCARAS CIRCULARES, MARCOS Y EMBLEMAS ARPG DE RESPALDO)
# ==============================================================================
def _apply_circular_frame(src: QPixmap) -> QPixmap:
    w, h = src.width(), src.height()
    out = QPixmap(w, h)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addEllipse(QRectF(1, 1, w - 2, h - 2))
    p.setClipPath(path)
    p.drawPixmap(0, 0, src)
    p.setClipping(False)
    p.setPen(QPen(QColor("#c89b3c"), 1.6))
    p.drawEllipse(QRectF(1, 1, w - 2, h - 2))
    p.end()
    return out


def _apply_rounded_gem_frame(src: QPixmap, size: int) -> QPixmap:
    out = QPixmap(size, size)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    rect = QRectF(1, 1, size - 2, size - 2)
    path = QPainterPath()
    path.addRoundedRect(rect, 6, 6)
    p.setClipPath(path)
    p.fillRect(QRectF(0, 0, size, size), QColor("#121118"))
    x_off = (size - src.width()) // 2
    y_off = (size - src.height()) // 2
    p.drawPixmap(x_off, y_off, src)
    p.setClipping(False)
    p.setPen(QPen(QColor("#b98d42"), 1.4))
    p.drawRoundedRect(rect, 6, 6)
    p.end()
    return out


_FALLBACK_BADGE_CACHE: collections.OrderedDict[tuple[str, int, str], QPixmap] = collections.OrderedDict()


def _make_fallback_badge(label: str, size: int = 32, palette: str = "gold") -> QPixmap:
    """Dibuja un emblema de gema/nodo facetado estilo ARPG (cacheado por inicial/tamaño/paleta)."""
    cands = clean_candidate_names(label)
    word = cands[0] if cands else (label or "?")
    initials = ("".join(w[0].upper() for w in word.split()[:2] if w) or "?")[:2]
    bkey = (initials, size, palette)
    cached = _FALLBACK_BADGE_CACHE.get(bkey)
    if cached is not None:
        _FALLBACK_BADGE_CACHE.move_to_end(bkey)
        return cached

    colors = {
        "red": ("#7f1d1d", "#ef4444", "#fca5a5"),
        "green": ("#14532d", "#22c55e", "#86efac"),
        "blue": ("#1e3a8a", "#3b82f6", "#93c5fd"),
        "cyan": ("#164e63", "#06b6d4", "#a5f3fc"),
        "passive": ("#1f3a24", "#59b369", "#bbf7d0"),
        "unique": ("#4a1d09", "#d96b27", "#fdba74"),
        "gold": ("#3b2a10", "#c89b3c", "#fde68a"),
    }
    dark_c, mid_c, rim_c = colors.get(palette, colors["gold"])

    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    grad = QRadialGradient(QPointF(size * 0.38, size * 0.32), size * 0.62)
    grad.setColorAt(0.0, QColor(rim_c))
    grad.setColorAt(0.45, QColor(mid_c))
    grad.setColorAt(1.0, QColor(dark_c))

    rect = QRectF(1.5, 1.5, size - 3, size - 3)
    p.setBrush(QBrush(grad))
    p.setPen(QPen(QColor(rim_c), 1.4))
    if palette == "passive":
        p.drawEllipse(rect)
    else:
        p.drawRoundedRect(rect, 6, 6)

    fnt = QFont("Segoe UI", max(7, int(size * 0.34)), QFont.Weight.Bold)
    p.setFont(fnt)
    p.setPen(QColor("#fffbeb"))
    p.drawText(rect, Qt.AlignmentFlag.AlignCenter, initials)
    p.end()
    _FALLBACK_BADGE_CACHE[bkey] = pm
    _FALLBACK_BADGE_CACHE.move_to_end(bkey)
    while len(_FALLBACK_BADGE_CACHE) > 256:
        _FALLBACK_BADGE_CACHE.popitem(last=False)
    return pm
