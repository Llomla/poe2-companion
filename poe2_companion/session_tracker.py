"""
Tracker de sesión y mapas en tiempo real (100% legal, solo eventos de Client.txt):
- Tiempo por mapa / zona de combate, mapas/hora, promedio por mapa.
- Contador de muertes por sesión.
- Registro de susurros de venta (trade whispers) con valor estimado en Exalted Orbs.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Any, Optional

TOWN_OR_HIDEOUT_KEYWORDS = (
    "hideout",
    "encampment",
    "refuge",
    "caravan",
    "ziggurat",
    "kingsmarch",
    "clearfell encampment",
    "the ardura caravan",
    "town",
    "guarida",
    "campamento",
    "refugio",
    "caravana",
)


@dataclass
class ZoneRun:
    zone: str
    area_level: int
    duration_sec: float
    timestamp: str


@dataclass
class TradeSaleRecord:
    buyer: str
    item: str
    price_label: str
    equiv_exalted: float
    timestamp: str


def is_town_or_hideout(zone: str) -> bool:
    z = (zone or "").strip().lower()
    if not z:
        return True
    return any(kw in z for kw in TOWN_OR_HIDEOUT_KEYWORDS)


def _estimate_price_exalted(price_str: str, rates: Optional[dict[str, float]] = None) -> float:
    m = re.match(r"^\s*([0-9]+(?:[.,][0-9]+)?)\s+([a-zA-ZáéíóúÁÉÍÓÚñÑ' -]+)", price_str or "")
    if not m:
        return 0.0
    amt = float(m.group(1).replace(",", "."))
    curr = m.group(2).strip().lower()
    r = rates or {"divine": 100.0, "chaos": 5.0, "exalted": 1.0}
    if "divin" in curr or curr == "div":
        return amt * float(r.get("divine", 100.0))
    if "chaos" in curr or "caos" in curr:
        return amt * float(r.get("chaos", 5.0))
    if "exalt" in curr or curr in ("ex", "exa"):
        return amt
    if "regal" in curr or "regio" in curr or "real" in curr:
        return amt * 0.25
    if "alchemy" in curr or "alch" in curr or "alquimia" in curr:
        return amt * 0.35
    if "vaal" in curr:
        return amt * 0.5
    return 0.0


class SessionTracker:
    """Lleva el resumen de mapas, muertes y ventas de la sesión actual."""

    def __init__(self, start_ts: Optional[float] = None) -> None:
        self.reset(start_ts=start_ts)

    def reset(self, start_ts: Optional[float] = None) -> None:
        now = float(start_ts if start_ts is not None else time.time())
        self.session_start_ts: float = now
        self.current_zone: str = ""
        self.current_area_level: int = 0
        self.current_zone_entered_ts: float = now
        self.runs: list[ZoneRun] = []
        self.sales: list[TradeSaleRecord] = []
        self.deaths: int = 0
        self.manual_loot_exalted: float = 0.0

    def record_loot_drop(self, label: str, equiv_exalted: float, log_timestamp: str = "") -> None:
        val = max(0.0, float(equiv_exalted or 0.0))
        if val <= 0.0:
            return
        self.manual_loot_exalted = round(self.manual_loot_exalted + val, 2)
        self.sales.append(
            TradeSaleRecord(
                buyer="Drop",
                item=str(label or "Botín").strip(),
                price_label=f"+{val:.1f} Ex",
                equiv_exalted=round(val, 1),
                timestamp=log_timestamp or time.strftime("%H:%M:%S"),
            )
        )
        self.sales = self.sales[-100:]
        self.manual_loot_exalted = round(
            sum(s.equiv_exalted for s in self.sales if s.buyer == "Drop"), 2
        )

    def remove_sale_at(self, index: int) -> Optional[TradeSaleRecord]:
        if not (0 <= index < len(self.sales)):
            return None
        removed = self.sales.pop(index)
        if removed.buyer == "Drop":
            self.manual_loot_exalted = max(0.0, round(self.manual_loot_exalted - removed.equiv_exalted, 2))
        return removed

    def undo_last_sale(self) -> Optional[TradeSaleRecord]:
        if not self.sales:
            return None
        return self.remove_sale_at(len(self.sales) - 1)

    def on_area_level(self, area_level: int) -> None:
        if area_level and area_level > 0:
            self.current_area_level = int(area_level)

    def on_zone_change(
        self,
        zone: str,
        area_level: int = 0,
        log_timestamp: str = "",
        now_ts: Optional[float] = None,
    ) -> None:
        now = float(now_ts if now_ts is not None else time.time())
        new_z = (zone or "").strip()
        if not new_z or new_z.lower() == self.current_zone.lower():
            if area_level > 0:
                self.current_area_level = int(area_level)
            return

        # Cerrar zona anterior si fue una zona de combate real (>= 8 s)
        if self.current_zone and not is_town_or_hideout(self.current_zone):
            dur = max(0.0, now - self.current_zone_entered_ts)
            if dur >= 8.0:
                self.runs.append(
                    ZoneRun(
                        zone=self.current_zone,
                        area_level=self.current_area_level,
                        duration_sec=round(dur, 1),
                        timestamp=log_timestamp or time.strftime("%H:%M:%S"),
                    )
                )
                self.runs = self.runs[-120:]

        self.current_zone = new_z
        self.current_area_level = int(area_level) if area_level > 0 else 0
        self.current_zone_entered_ts = now

    def on_death(self, _character: str = "") -> None:
        self.deaths += 1

    def on_trade_whisper(
        self,
        data: dict[str, Any],
        log_timestamp: str = "",
        rates: Optional[dict[str, float]] = None,
    ) -> None:
        price = str(data.get("price", "") or "").strip()
        eq = _estimate_price_exalted(price, rates=rates)
        self.sales.append(
            TradeSaleRecord(
                buyer=str(data.get("buyer", "") or "").strip(),
                item=str(data.get("item", "") or "").strip(),
                price_label=price,
                equiv_exalted=round(eq, 1),
                timestamp=log_timestamp or time.strftime("%H:%M:%S"),
            )
        )
        self.sales = self.sales[-100:]
        self.manual_loot_exalted = round(
            sum(s.equiv_exalted for s in self.sales if s.buyer == "Drop"), 2
        )

    def get_summary(self, now_ts: Optional[float] = None, divine_to_exalted: float = 100.0) -> dict[str, Any]:
        now = float(now_ts if now_ts is not None else time.time())
        elapsed_sec = max(1.0, now - self.session_start_ts)
        maps_completed = len(self.runs)
        avg_map_sec = (
            sum(r.duration_sec for r in self.runs) / maps_completed
            if maps_completed > 0
            else 0.0
        )
        maps_per_hour = (maps_completed * 3600.0) / elapsed_sec if maps_completed > 0 else 0.0
        sales_total_ex = sum(s.equiv_exalted for s in self.sales)
        # Evitar doble conteo si record_loot_drop también añade entrada a self.sales
        total_earned_ex = sales_total_ex
        exalted_per_hour = (total_earned_ex * 3600.0) / elapsed_sec if total_earned_ex > 0 else 0.0
        div_rate = max(1.0, float(divine_to_exalted or 100.0))
        divine_per_hour = exalted_per_hour / div_rate
        exalted_per_map = (total_earned_ex / maps_completed) if maps_completed > 0 else total_earned_ex
        return {
            "elapsed_sec": elapsed_sec,
            "maps_completed": maps_completed,
            "avg_map_sec": avg_map_sec,
            "maps_per_hour": maps_per_hour,
            "deaths": self.deaths,
            "sales_count": len(self.sales),
            "sales_total_ex": round(sales_total_ex, 1),
            "manual_loot_exalted": round(self.manual_loot_exalted, 1),
            "total_earned_exalted": round(total_earned_ex, 1),
            "exalted_per_hour": round(exalted_per_hour, 1),
            "divine_per_hour": round(divine_per_hour, 2),
            "exalted_per_map": round(exalted_per_map, 1),
            "current_zone": self.current_zone,
            "current_area_level": self.current_area_level,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_start_ts": float(self.session_start_ts),
            "current_zone": self.current_zone,
            "current_area_level": int(self.current_area_level),
            "deaths": int(self.deaths),
            "manual_loot_exalted": float(self.manual_loot_exalted),
            "runs": [
                {
                    "zone": r.zone,
                    "area_level": int(r.area_level),
                    "duration_sec": float(r.duration_sec),
                    "timestamp": r.timestamp,
                }
                for r in self.runs[-120:]
            ],
            "sales": [
                {
                    "buyer": s.buyer,
                    "item": s.item,
                    "price_label": s.price_label,
                    "equiv_exalted": float(s.equiv_exalted),
                    "timestamp": s.timestamp,
                }
                for s in self.sales[-100:]
            ],
        }

    def load_from_dict(self, data: dict[str, Any], now_ts: Optional[float] = None) -> None:
        if not isinstance(data, dict):
            return
        now = float(now_ts if now_ts is not None else time.time())
        try:
            loaded_start = float(data.get("session_start_ts") or now)
        except (TypeError, ValueError):
            loaded_start = now
        # Si la sesión guardada tiene más de 6 horas, reiniciar solo el cronómetro (sin perder historial)
        if (now - loaded_start) > 21600.0 or loaded_start > now:
            self.session_start_ts = now
        else:
            self.session_start_ts = loaded_start
        self.current_zone = str(data.get("current_zone") or "")
        self.current_area_level = int(data.get("current_area_level") or 0)
        self.current_zone_entered_ts = now
        self.deaths = int(data.get("deaths") or 0)
        self.manual_loot_exalted = float(data.get("manual_loot_exalted") or 0.0)
        self.runs = [
            ZoneRun(
                zone=str(r.get("zone") or ""),
                area_level=int(r.get("area_level") or 0),
                duration_sec=float(r.get("duration_sec") or 0.0),
                timestamp=str(r.get("timestamp") or ""),
            )
            for r in (data.get("runs") or [])
            if isinstance(r, dict) and r.get("zone")
        ][-120:]
        self.sales = [
            TradeSaleRecord(
                buyer=str(s.get("buyer") or ""),
                item=str(s.get("item") or ""),
                price_label=str(s.get("price_label") or ""),
                equiv_exalted=float(s.get("equiv_exalted") or 0.0),
                timestamp=str(s.get("timestamp") or ""),
            )
            for s in (data.get("sales") or [])
            if isinstance(s, dict)
        ][-100:]

    @classmethod
    def from_dict(cls, data: dict[str, Any], now_ts: Optional[float] = None) -> "SessionTracker":
        tracker = cls(start_ts=now_ts)
        tracker.load_from_dict(data, now_ts=now_ts)
        return tracker
