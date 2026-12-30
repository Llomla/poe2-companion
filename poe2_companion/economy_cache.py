"""
Caché local de economía instantánea de Path of Exile 2 (poe.ninja Exchange API).
- Evita golpear rate-limits de la API oficial de Trade2 para Currency, Esencias, Runas, Omens,
  Soul Cores, Delirium, Catalysts y Breach.
- Caché en memoria + disco (data/economy_cache.json) con TTL de 10 minutos.
- Si no hay internet o la liga aún no está indexada, degrada silenciosamente a None.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Optional

from .storage import DATA_DIR, ensure_data_dir

ECONOMY_CACHE_FILE = DATA_DIR / "economy_cache.json"
DEFAULT_TTL_SEC = 600.0
POE_NINJA_EXCHANGE_CATEGORIES: tuple[str, ...] = (
    "Currency",
    "Essences",
    "Runes",
    "Ritual",
    "Delirium",
    "SoulCores",
    "Catalysts",
    "Breach",
    "Fragments",
)
POE_NINJA_UNIQUE_CATEGORIES: tuple[str, ...] = (
    "UniqueWeapons",
    "UniqueArmours",
    "UniqueAccessories",
    "UniqueJewels",
    "UniqueFlasks",
    "UniqueCharms",
)


@dataclass
class InstantPriceQuote:
    name: str
    category: str
    exalted_value: float
    divine_value: float
    change_7d_pct: float = 0.0
    volume: float = 0.0
    source: str = "poe.ninja"
    sparkline_points: list[float] = field(default_factory=list)

    @property
    def price_label(self) -> str:
        if self.divine_value >= 1.0:
            return f"{self.divine_value:.2f} Divine"
        if self.exalted_value >= 1.0:
            return f"{self.exalted_value:.1f} Exalted"
        if self.exalted_value > 0:
            return f"{self.exalted_value:.2f} Exalted"
        return f"{self.divine_value:.3f} Divine"

    @property
    def trend_label(self) -> str:
        if abs(self.change_7d_pct) < 0.2:
            return "→ 0%"
        if self.change_7d_pct > 0:
            return f"📈 +{self.change_7d_pct:.1f}%"
        return f"📉 {self.change_7d_pct:.1f}%"


def parse_poe_ninja_exchange_payload(
    payload: dict[str, Any], category: str
) -> tuple[dict[str, float], dict[str, InstantPriceQuote]]:
    """Convierte la respuesta JSON de poe.ninja PoE 2 Exchange en (rates, {name_low: quote})."""
    core = payload.get("core") or {}
    rates_raw = core.get("rates") or {}
    div_to_ex = float(rates_raw.get("exalted") or 0.0)
    div_to_ch = float(rates_raw.get("chaos") or 0.0)
    rates: dict[str, float] = {}
    if div_to_ex > 0:
        rates = {"divine": div_to_ex, "exalted": 1.0}
        if div_to_ch > 0:
            rates["chaos"] = round(div_to_ex / div_to_ch, 3)

    names_by_id: dict[str, str] = {}
    for entry in (core.get("items") or []) + (payload.get("items") or []):
        if not isinstance(entry, dict):
            continue
        eid = str(entry.get("id") or "").strip()
        nm = str(entry.get("name") or "").strip()
        if eid and nm:
            names_by_id[eid] = nm

    quotes: dict[str, InstantPriceQuote] = {}
    eff_div_ex = div_to_ex if div_to_ex > 0 else 100.0
    for ln in payload.get("lines") or []:
        if not isinstance(ln, dict):
            continue
        eid = str(ln.get("id") or "").strip()
        nm = names_by_id.get(eid, "")
        if not nm:
            continue
        div_v = float(ln.get("primaryValue") or 0.0)
        if div_v <= 0:
            continue
        spark = ln.get("sparkline") or {}
        chg = float(spark.get("totalChange") or 0.0)
        raw_pts = spark.get("data") or []
        pts = [round(float(x), 2) for x in raw_pts if isinstance(x, (int, float))][:14]
        vol = float(ln.get("volumePrimaryValue") or 0.0)
        quotes[nm.lower()] = InstantPriceQuote(
            name=nm,
            category=category,
            exalted_value=round(div_v * eff_div_ex, 2),
            divine_value=round(div_v, 4),
            change_7d_pct=round(chg, 1),
            volume=round(vol, 1),
            source="poe.ninja",
            sparkline_points=pts,
        )
    # Garantizar Divine Orb y Exalted Orb explícitos solo cuando core.rates.exalted trae tasa real
    if div_to_ex > 0:
        quotes.setdefault(
            "divine orb",
            InstantPriceQuote(
                name="Divine Orb",
                category="Currency",
                exalted_value=round(div_to_ex, 1),
                divine_value=1.0,
            ),
        )
        quotes.setdefault(
            "exalted orb",
            InstantPriceQuote(
                name="Exalted Orb",
                category="Currency",
                exalted_value=1.0,
                divine_value=round(1.0 / div_to_ex, 4),
            ),
        )
    return rates, quotes


def parse_poe_ninja_unique_overview_payload(
    payload: dict[str, Any],
    category: str,
    fallback_div_ex: float = 100.0,
) -> tuple[dict[str, float], dict[str, InstantPriceQuote]]:
    """Convierte JSON de poe.ninja PoE 2 stash/current/item/overview en (rates, {name_low: quote})."""
    core = payload.get("core") or {}
    rates_raw = core.get("rates") or {}
    div_to_ex = float(rates_raw.get("exalted") or 0.0)
    div_to_ch = float(rates_raw.get("chaos") or 0.0)
    eff_div_ex = div_to_ex if div_to_ex > 0 else (fallback_div_ex if fallback_div_ex > 0 else 100.0)
    rates: dict[str, float] = {"divine": eff_div_ex, "exalted": 1.0}
    if eff_div_ex > 0 and div_to_ch > 0:
        rates["chaos"] = round(eff_div_ex / div_to_ch, 3)

    quotes: dict[str, InstantPriceQuote] = {}
    meta: dict[str, tuple[bool, int]] = {}
    for ln in payload.get("lines") or []:
        if not isinstance(ln, dict):
            continue
        nm = str(ln.get("name") or "").strip()
        if not nm:
            continue
        div_v = float(ln.get("primaryValue") or 0.0)
        if div_v <= 0:
            continue
        is_corr = bool(ln.get("corrupted", False))
        listings = int(ln.get("listingCount") or 0)
        spark = ln.get("sparkLine") or ln.get("sparkline") or {}
        chg = float(spark.get("totalChange") or 0.0) if isinstance(spark, dict) else 0.0
        raw_pts = spark.get("data") if isinstance(spark, dict) else []
        pts = [round(float(x), 2) for x in (raw_pts or []) if isinstance(x, (int, float))][:14]
        key = nm.lower()
        prev = meta.get(key)
        if prev is not None:
            prev_corr, prev_cnt = prev
            # Preferir siempre la versión no-corrupta; a igualdad, mayor cantidad de listados
            if (not prev_corr and is_corr) or (prev_corr == is_corr and listings <= prev_cnt):
                continue
        meta[key] = (is_corr, listings)
        quotes[key] = InstantPriceQuote(
            name=nm,
            category=category,
            exalted_value=round(div_v * eff_div_ex, 2),
            divine_value=round(div_v, 4),
            change_7d_pct=round(chg, 1),
            volume=float(listings),
            source="poe.ninja",
            sparkline_points=pts,
        )
    return rates, quotes


class Poe2EconomyCache:
    """Caché thread-safe de precios instantáneos de poe.ninja PoE 2."""

    def __init__(self, ttl_sec: float = DEFAULT_TTL_SEC) -> None:
        self.ttl_sec = float(ttl_sec)
        self._lock = threading.Lock()
        self._by_league: dict[str, dict[str, Any]] = {}
        self._load_disk()

    def _load_disk(self) -> None:
        try:
            if ECONOMY_CACHE_FILE.is_file():
                raw = json.loads(ECONOMY_CACHE_FILE.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    self._by_league = raw
        except Exception:
            self._by_league = {}

    def _save_disk(self) -> None:
        import os
        try:
            ensure_data_dir()
            with self._lock:
                payload = json.dumps(self._by_league, ensure_ascii=False)
            tmp = ECONOMY_CACHE_FILE.with_name(
                f"{ECONOMY_CACHE_FILE.name}.{os.getpid()}.{threading.get_ident()}.tmp"
            )
            tmp.write_text(payload, encoding="utf-8")
            tmp.replace(ECONOMY_CACHE_FILE)
        except Exception:
            pass

    def _league_entry(self, league: str) -> Optional[dict[str, Any]]:
        lg = (league or "Standard").strip()
        with self._lock:
            entry = self._by_league.get(lg)
            if isinstance(entry, dict):
                return entry
        return None

    def is_fresh(self, league: str, now_ts: Optional[float] = None) -> bool:
        entry = self._league_entry(league)
        if not entry:
            return False
        now = float(now_ts if now_ts is not None else time.time())
        fetched_at = float(entry.get("fetched_at") or 0.0)
        return (now - fetched_at) < self.ttl_sec and bool(entry.get("quotes") or entry.get("unique_quotes"))

    def store_quotes(
        self,
        league: str,
        rates: dict[str, float],
        quotes: dict[str, InstantPriceQuote],
        now_ts: Optional[float] = None,
        unique_quotes: Optional[dict[str, InstantPriceQuote]] = None,
    ) -> None:
        lg = (league or "Standard").strip()
        now = float(now_ts if now_ts is not None else time.time())
        def _ser(src: dict[str, InstantPriceQuote]) -> dict[str, dict[str, Any]]:
            return {
                k: {
                    "name": q.name,
                    "category": q.category,
                    "exalted_value": q.exalted_value,
                    "divine_value": q.divine_value,
                    "change_7d_pct": q.change_7d_pct,
                    "volume": q.volume,
                    "source": q.source,
                    "sparkline_points": list(q.sparkline_points or []),
                }
                for k, q in src.items()
            }
        with self._lock:
            existing = self._by_league.get(lg) or {}
            uq_data = (
                _ser(unique_quotes)
                if unique_quotes is not None
                else dict(existing.get("unique_quotes") or {})
            )
            self._by_league[lg] = {
                "fetched_at": now,
                "rates": dict(rates),
                "quotes": _ser(quotes),
                "unique_quotes": uq_data,
            }
        self._save_disk()

    def refresh_league(self, league: str, timeout: float = 5.0) -> bool:
        lg = (league or "Standard").strip()
        merged_rates: dict[str, float] = {}
        merged_quotes: dict[str, InstantPriceQuote] = {}
        merged_uniques: dict[str, InstantPriceQuote] = {}
        from .app_security import read_bounded_http_response

        for cat in POE_NINJA_EXCHANGE_CATEGORIES:
            url = (
                "https://poe.ninja/poe2/api/economy/exchange/current/overview"
                f"?league={urllib.parse.quote(lg)}&type={urllib.parse.quote(cat)}"
            )
            try:
                req = urllib.request.Request(
                    url,
                    headers={"User-Agent": "PoE2Companion/1.0", "Accept": "application/json", "Accept-Encoding": "gzip"},
                )
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    if resp.status != 200:
                        continue
                    data = json.loads(read_bounded_http_response(resp, max_bytes=15 * 1024 * 1024).decode("utf-8"))
                if not isinstance(data, dict):
                    continue
                rates, qs = parse_poe_ninja_exchange_payload(data, cat)
                if rates.get("divine") and not merged_rates.get("divine"):
                    merged_rates.update(rates)
                for qk, qv in qs.items():
                    if qk in ("divine orb", "exalted orb") and qk in merged_quotes and not rates.get("divine"):
                        continue
                    merged_quotes[qk] = qv
            except Exception:
                continue
        fallback_div = float(merged_rates.get("divine") or 100.0)
        for ucat in POE_NINJA_UNIQUE_CATEGORIES:
            url = (
                "https://poe.ninja/poe2/api/economy/stash/current/item/overview"
                f"?league={urllib.parse.quote(lg)}&type={urllib.parse.quote(ucat)}"
            )
            try:
                req = urllib.request.Request(
                    url,
                    headers={"User-Agent": "PoE2Companion/1.0", "Accept": "application/json", "Accept-Encoding": "gzip"},
                )
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    if resp.status != 200:
                        continue
                    data = json.loads(read_bounded_http_response(resp, max_bytes=15 * 1024 * 1024).decode("utf-8"))
                if not isinstance(data, dict):
                    continue
                urates, uqs = parse_poe_ninja_unique_overview_payload(data, ucat, fallback_div_ex=fallback_div)
                if urates.get("divine") and not merged_rates.get("divine"):
                    merged_rates.update(urates)
                    fallback_div = float(merged_rates.get("divine") or fallback_div)
                merged_uniques.update(uqs)
            except Exception:
                continue
        if merged_quotes or merged_uniques:
            self.store_quotes(
                lg,
                merged_rates or {"divine": 100.0, "exalted": 1.0},
                merged_quotes,
                unique_quotes=merged_uniques,
            )
            return True
        return False

    def lookup_instant_price(
        self,
        name: str,
        league: str,
        *,
        allow_fetch: bool = True,
        now_ts: Optional[float] = None,
    ) -> Optional[InstantPriceQuote]:
        key = (name or "").strip().lower()
        if not key:
            return None
        lg = (league or "Standard").strip()
        if allow_fetch and not self.is_fresh(lg, now_ts=now_ts):
            self.refresh_league(lg)
        entry = self._league_entry(lg)
        if not entry:
            return None
        quotes = entry.get("quotes") or {}
        raw = quotes.get(key)
        if not isinstance(raw, dict):
            return None
        return InstantPriceQuote(
            name=str(raw.get("name") or name),
            category=str(raw.get("category") or ""),
            exalted_value=float(raw.get("exalted_value") or 0.0),
            divine_value=float(raw.get("divine_value") or 0.0),
            change_7d_pct=float(raw.get("change_7d_pct") or 0.0),
            volume=float(raw.get("volume") or 0.0),
            source=str(raw.get("source") or "poe.ninja"),
            sparkline_points=[float(x) for x in (raw.get("sparkline_points") or []) if isinstance(x, (int, float))],
        )

    def lookup_instant_unique_price(
        self,
        name: str,
        league: str,
        *,
        allow_fetch: bool = True,
        now_ts: Optional[float] = None,
    ) -> Optional[InstantPriceQuote]:
        key = (name or "").strip().lower()
        if not key:
            return None
        lg = (league or "Standard").strip()
        if allow_fetch and not self.is_fresh(lg, now_ts=now_ts):
            self.refresh_league(lg)
        entry = self._league_entry(lg)
        if not entry:
            return None
        uquotes = entry.get("unique_quotes") or {}
        raw = uquotes.get(key)
        if not isinstance(raw, dict):
            return None
        return InstantPriceQuote(
            name=str(raw.get("name") or name),
            category=str(raw.get("category") or "Unique"),
            exalted_value=float(raw.get("exalted_value") or 0.0),
            divine_value=float(raw.get("divine_value") or 0.0),
            change_7d_pct=float(raw.get("change_7d_pct") or 0.0),
            volume=float(raw.get("volume") or 0.0),
            source=str(raw.get("source") or "poe.ninja"),
            sparkline_points=[float(x) for x in (raw.get("sparkline_points") or []) if isinstance(x, (int, float))],
        )

    def get_exchange_rates(self, league: str) -> Optional[dict[str, float]]:
        entry = self._league_entry(league)
        if not entry:
            return None
        rates = entry.get("rates")
        return dict(rates) if isinstance(rates, dict) else None
