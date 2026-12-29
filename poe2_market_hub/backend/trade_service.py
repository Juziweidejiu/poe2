"""Rate-limited international PoE2 Trade2 live pricing service and dynamic query builder."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from typing import Any

import httpx

from .models import LEAGUE_GLOBAL, build_trade_url, format_price_value

TABLET_USES_STAT_ID = "pseudo.pseudo_number_of_uses_remaining"
DELIRIUM_STAT_ID = "enchant.stat_1715784068"
_DEFAULT_DIVINE_EX = 354.0
_DEFAULT_CHAOS_EX = 16.0
_RATES_TTL_SEC = 600.0


def _num(val: Any) -> int | float | None:
    if val is None or val == "":
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return int(f) if f.is_integer() else round(f, 4)


def _rng(lo: Any = None, hi: Any = None) -> dict[str, int | float] | None:
    a, b = _num(lo), _num(hi)
    out = {k: v for k, v in (("min", a), ("max", b)) if v is not None}
    return out or None


def _build_stat_filters(stats: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in stats if isinstance(stats, list) else []:
        if not isinstance(item, dict):
            continue
        sid = str(item.get("stat_id") or item.get("id") or "").strip()
        if not sid:
            continue
        entry: dict[str, Any] = {"id": sid}
        if val := _rng(item.get("min"), item.get("max")):
            entry["value"] = val
        out.append(entry)
    return out


def _apply_corrupted(filters: dict[str, Any], corrupted: Any) -> None:
    if corrupted is None:
        return
    raw = ("true" if corrupted else "false") if isinstance(corrupted, bool) else str(corrupted).strip().lower()
    opt = "true" if raw in ("yes", "true", "1") else ("false" if raw in ("no", "false", "0") else "")
    if opt:
        filters.setdefault("misc_filters", {}).setdefault("filters", {})["corrupted"] = {"option": opt}


def build_dynamic_query(category: str, params: dict[str, Any]) -> dict[str, Any]:
    """Build a valid international PoE2 Trade2 search payload for the given category."""
    cat = (category or "").strip().lower()
    p = params if isinstance(params, dict) else {}
    status_opt = str(p.get("status_option") or "securable").strip() or "securable"
    query: dict[str, Any] = {"status": {"option": status_opt}, "stats": [], "filters": {}}
    filters = query["filters"]
    and_filters = _build_stat_filters(p.get("stats"))

    if cat == "tablet":
        base_en = str(p.get("base_en") or p.get("base_type") or "").strip()
        if base_en:
            query["type"] = base_en
        tf = filters.setdefault("type_filters", {}).setdefault("filters", {})
        tf["category"] = {"option": "map.tablet"}
        tf["rarity"] = {"option": "nonunique"}
        uses = _num(p["uses"] if "uses" in p else 10)
        if uses is not None and uses > 0:
            and_filters.insert(0, {"id": TABLET_USES_STAT_ID, "value": {"min": int(uses)}})
        indexed = p["indexed"] if "indexed" in p else "12hours"
        if indexed:
            filters.setdefault("trade_filters", {}).setdefault("filters", {})["indexed"] = {"option": str(indexed)}
        query["stats"] = [{"type": "and", "filters": and_filters}]

    elif cat == "waystone":
        filters.setdefault("type_filters", {}).setdefault("filters", {})["category"] = {"option": "map.waystone"}
        mf = filters.setdefault("map_filters", {}).setdefault("filters", {})
        for key, lo_k, hi_k in (
            ("map_tier", "min_tier", "max_tier"), ("map_magic_monsters", "min_eff", None),
            ("map_rare_monsters", "min_mon_rarity", None), ("map_iir", "min_iir", None),
            ("map_packsize", "min_packsize", None), ("map_bonus", "min_bonus", None),
            ("map_revives", "min_revives", None), ("map_gold", "min_gold", None),
            ("map_experience", "min_exp", None),
        ):
            r = _rng(p.get(lo_k), p.get(hi_k) if hi_k else None)
            if r:
                mf[key] = r
        if not mf:
            filters.pop("map_filters", None)
        _apply_corrupted(filters, p.get("corrupted"))
        delirium = _num(p.get("delirium_min"))
        if delirium is not None and delirium > 0:
            and_filters.append({"id": DELIRIUM_STAT_ID, "value": {"min": delirium}})
        groups: list[dict[str, Any]] = [{"type": "and", "filters": and_filters}]
        excludes = [str(s).strip() for s in (p.get("exclude_stats") or []) if str(s).strip()]
        if excludes:
            groups.append({"type": "not", "filters": [{"id": s} for s in excludes]})
        query["stats"] = groups

    elif cat == "base":
        base_type = str(p.get("base_type") or p.get("base_en") or "").strip()
        if base_type:
            query["type"] = base_type
        tf = filters.setdefault("type_filters", {}).setdefault("filters", {})
        rarity = str(p.get("rarity") or "").strip().lower()
        if rarity in ("normal", "magic", "nonunique", "rare", "unique"):
            tf["rarity"] = {"option": rarity}
        if r := _rng(p.get("min_ilvl"), p.get("max_ilvl")):
            tf["ilvl"] = r
        if r := _rng(p.get("min_quality"), p.get("max_quality")):
            tf["quality"] = r
        if not tf:
            filters.pop("type_filters", None)
        if r := _rng(p.get("min_sockets"), None):
            filters.setdefault("equipment_filters", {}).setdefault("filters", {})["total_augment_sockets"] = r
        _apply_corrupted(filters, p.get("corrupted"))
        query["stats"] = [{"type": "and", "filters": and_filters}]

    elif cat == "jewel":
        base_type = str(p.get("base_type") or p.get("base_en") or "").strip()
        if base_type:
            query["type"] = base_type
        filters.setdefault("type_filters", {}).setdefault("filters", {})["category"] = {"option": "jewel"}
        if str(p.get("mode") or "and").strip().lower() == "count" and and_filters:
            min_cnt = max(1, int(_num(p.get("min_count")) or 1))
            query["stats"] = [{"type": "count", "filters": and_filters, "value": {"min": min_cnt}}]
        else:
            query["stats"] = [{"type": "and", "filters": and_filters}]
    else:
        raise ValueError(f"Unsupported dynamic query category: {category!r}")

    if p.get("indexed") and cat != "tablet":
        filters.setdefault("trade_filters", {}).setdefault("filters", {})["indexed"] = {"option": str(p["indexed"])}
    if p.get("collapse", True):
        filters.setdefault("trade_filters", {}).setdefault("filters", {})["collapse"] = {"option": "true"}
    return {"query": query, "sort": {"price": "asc"}}


def _parse_iso_utc(raw: Any) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _is_rate_limit_error(exc: BaseException) -> bool:
    if type(exc).__name__ == "TradeRateLimited":
        return True
    if isinstance(exc, httpx.HTTPStatusError) and exc.response is not None and exc.response.status_code == 429:
        return True
    msg = str(exc).lower()
    return "429" in msg or "rate limit" in msg or "too many requests" in msg


def _format_summary_price(price_ex: float | None, price_div: float | None, ref: Any | None, chaos_ex: float) -> str:
    if price_ex is None or price_ex <= 0:
        return "-"
    if price_div is not None and price_div >= 1.0:
        return format_price_value(round(price_div, 2), "divine")
    cur = str(getattr(ref, "price_currency", "") or "").strip().lower()
    if cur in ("chaos", "c") and chaos_ex > 0:
        return format_price_value(round(price_ex / chaos_ex, 1), "chaos")
    if cur in ("exalted", "exalt", "ex", "e"):
        return format_price_value(round(price_ex, 1), "exalted")
    if cur and getattr(ref, "price_amount", None):
        return format_price_value(float(ref.price_amount), cur)
    return format_price_value(round(price_ex, 1), "exalted")


class LivePriceService:
    """Rate-limited international PoE2 Trade2 live price checker backed by PriceCacheStore."""

    build_dynamic_query = staticmethod(build_dynamic_query)

    def __init__(
        self, cache_store: Any, min_interval_sec: float = 3.2, cache_ttl_sec: int = 1800,
        *, client: Any | None = None, economy: Any | None = None,
    ) -> None:
        self.cache_store = cache_store
        self.min_interval_sec = float(min_interval_sec)
        self.cache_ttl_sec = int(cache_ttl_sec)
        self._client, self._economy = client, economy
        self._lock = asyncio.Lock()
        self._last_request_ts = 0.0
        self._busy = False
        self._rates_cache: dict[str, tuple[float, float, float, dict[str, float]]] = {}

    def _get_client(self) -> Any:
        if self._client is None:
            try:
                from poe2brain.trade.trade2_client import Trade2Client
                self._client = Trade2Client()
            except ImportError:
                from .trade2_fallback import FallbackTrade2Client
                self._client = FallbackTrade2Client()
        return self._client

    def _get_rates(self, league: str) -> tuple[float, float, dict[str, float]]:
        now = time.monotonic()
        if (cached := self._rates_cache.get(league)) and (now - cached[0]) < _RATES_TTL_SEC:
            return cached[1], cached[2], cached[3]
        div_ex, chaos_ex = _DEFAULT_DIVINE_EX, _DEFAULT_CHAOS_EX
        rates_map: dict[str, float] = {"exalted": 1.0, "chaos": chaos_ex, "divine": div_ex}
        try:
            if self._economy is None:
                try:
                    from poe2brain.trade.trade2_client import EconomyService
                    self._economy = EconomyService()
                except ImportError:
                    from .trade2_fallback import FallbackEconomyService
                    self._economy = FallbackEconomyService()
            ref = self._economy.get_reference_rates(league)
            if ref and getattr(ref, "divine_exalted", 0) > 0:
                div_ex = float(ref.divine_exalted)
            if ref and getattr(ref, "chaos_exalted", 0) > 0:
                chaos_ex = float(ref.chaos_exalted)
            if ref and isinstance(getattr(ref, "rates_in_exalted", None), dict):
                rates_map = dict(ref.rates_in_exalted)
        except Exception:
            pass
        self._rates_cache[league] = (now, div_ex, chaos_ex, rates_map)
        return div_ex, chaos_ex, rates_map

    def status_info(self) -> dict[str, Any]:
        rem = max(0.0, self.min_interval_sec - (time.monotonic() - self._last_request_ts)) if self._last_request_ts > 0 else 0.0
        return {"min_interval_sec": self.min_interval_sec, "cache_ttl_sec": self.cache_ttl_sec, "busy": self._busy, "cooldown_remaining": round(rem, 3)}

    def _get_fresh_cache(self, cache_key: str) -> dict[str, Any] | None:
        cached = self.cache_store.get(cache_key)
        if not isinstance(cached, dict) or cached.get("status") != "ok":
            return None
        ts = _parse_iso_utc(cached.get("updated_at"))
        if ts is not None and (datetime.now(timezone.utc) - ts).total_seconds() <= self.cache_ttl_sec:
            return {**cached, "from_cache": True}
        return None

    def _save(self, cache_key: str, payload: dict[str, Any]) -> dict[str, Any]:
        stored = self.cache_store.set(cache_key, payload)
        out = dict(stored) if isinstance(stored, dict) else dict(payload)
        out["from_cache"] = False
        return out

    @staticmethod
    def _empty_payload(status: str, trade_url: str | None, *, total: int = 0, error: str | None = None) -> dict[str, Any]:
        return {
            "status": status, "low_text": "-", "mid_text": "-",
            "min_exalted": None, "median_exalted": None, "min_divine": None, "median_divine": None,
            "total_matches": total, "sample_count": 0, "samples": [],
            "trade_url": trade_url, "updated_at": datetime.now(timezone.utc).isoformat(),
            "from_cache": False, "error": error,
        }

    async def refresh_price(
        self, cache_key: str, query_global: dict[str, Any],
        *, force: bool = False, league: str = LEAGUE_GLOBAL, fetch_limit: int = 8,
    ) -> dict[str, Any]:
        if not force and (hit := self._get_fresh_cache(cache_key)) is not None:
            return hit

        fallback_url = build_trade_url(query_global, "global", league)
        async with self._lock:
            if not force and (hit := self._get_fresh_cache(cache_key)) is not None:
                return hit
            if self._last_request_ts > 0 and (wait := self.min_interval_sec - (time.monotonic() - self._last_request_ts)) > 0:
                await asyncio.sleep(wait)

            self._busy = True
            try:
                client = self._get_client()
                search_resp = await client.asearch(query_global, league=league)
                trade_url = getattr(search_resp, "trade_url", None) or fallback_url
                result_ids = list(getattr(search_resp, "result", None) or [])
                total = int(getattr(search_resp, "total", 0) or 0)
                if total == 0 or not result_ids:
                    return self._save(cache_key, self._empty_payload("empty", trade_url, total=total))

                limit = max(1, int(fetch_limit))
                raw_entries = await client.afetch(
                    result_ids[:limit], query_id=getattr(search_resp, "id", None),
                    max_items=limit, browser_url=trade_url,
                )
                div_ex, chaos_ex, rates_map = self._get_rates(league)
                listings = client.parse_listings(raw_entries, league=league, currency_rates=rates_map)
                valid = sorted([x for x in listings if getattr(x, "price_exalted", 0) > 0], key=lambda x: x.price_exalted)
                if not valid:
                    return self._save(cache_key, self._empty_payload("empty", trade_url, total=total))

                try:
                    from poe2brain.trade.trade2_client import summarize_price_check
                except ImportError:
                    from .trade2_fallback import fallback_summarize_price_check as summarize_price_check
                summary = summarize_price_check(
                    valid, league=league, query_id=getattr(search_resp, "id", None),
                    trade_url=trade_url, total_matches=total, divine_exalted=div_ex,
                )
                deduped = sorted(list(summary.listings or valid), key=lambda x: x.price_exalted)
                min_ex = summary.min_exalted if summary.min_exalted is not None else deduped[0].price_exalted
                med_ex = summary.median_exalted if summary.median_exalted is not None else deduped[len(deduped) // 2].price_exalted
                min_div = summary.min_divine if summary.min_divine is not None else (min_ex / div_ex if div_ex > 0 else None)
                med_div = summary.median_divine if summary.median_divine is not None else (med_ex / div_ex if div_ex > 0 else None)
                samples = [{"price": format_price_value(x.price_amount, x.price_currency), "ilvl": x.item_level, "gold_fee": x.fee} for x in deduped[:5]]
                payload: dict[str, Any] = {
                    "status": "ok",
                    "low_text": _format_summary_price(min_ex, min_div, deduped[0], chaos_ex),
                    "mid_text": _format_summary_price(med_ex, med_div, deduped[len(deduped) // 2], chaos_ex),
                    "min_exalted": round(float(min_ex), 2) if min_ex is not None else None,
                    "median_exalted": round(float(med_ex), 2) if med_ex is not None else None,
                    "min_divine": round(float(min_div), 2) if min_div is not None else None,
                    "median_divine": round(float(med_div), 2) if med_div is not None else None,
                    "total_matches": int(summary.total_matches or total),
                    "sample_count": len(deduped),
                    "samples": samples,
                    "trade_url": summary.trade_url or trade_url,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                    "from_cache": False,
                    "error": None,
                }
                return self._save(cache_key, payload)
            except Exception as exc:
                if _is_rate_limit_error(exc):
                    return self._empty_payload("rate_limited", fallback_url, error="触发国际服 Trade2 限流 (HTTP 429)，请稍等数秒后再试")
                return self._empty_payload("error", fallback_url, error=f"{type(exc).__name__}: {exc}")
            finally:
                self._last_request_ts = time.monotonic()
                self._busy = False
