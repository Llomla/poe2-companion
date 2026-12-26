"""Puentes Qt para publicar resultados de hilos daemon en el hilo de la UI."""
from __future__ import annotations

from PySide6.QtCore import QObject, Signal


class CatalogLoaderBridge(QObject):
    finished = Signal(list, list)
    failed = Signal(str)


class MarketSearchBridge(QObject):
    finished = Signal(object, bool, bool)  # (TradeSearchResult, from_hotkey, append_eval)
    failed = Signal(str, bool)


class WatchlistBatchBridge(QObject):
    item_checked = Signal(str, str, str, object)  # (query, price_badge, tooltip_detail, trade_result_or_none)
    finished = Signal(str)


class PobImportBridge(QObject):
    finished = Signal(object, str)  # (BuildGuide, summary)
    failed = Signal(str)


class UpdateCheckBridge(QObject):
    finished = Signal(object)  # UpdateCheckResult


class UpdateInstallBridge(QObject):
    progress = Signal(int, str)  # (percent, message)
    ready = Signal(str, str)     # (script_path, source_dir)
    failed = Signal(str)
