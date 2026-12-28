"""Core constants, trade URL builders, query normalization, and price helpers."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any
from urllib.parse import quote

LEAGUE_GLOBAL = "Conquerors of Wraeclast"
LEAGUE_CN = "瓦尔克拉斯征服者"
CATEGORIES = ("tablet", "waystone", "base", "jewel")
CATEGORY_LABELS = {
    "tablet": "石板",
    "waystone": "异界地图",
    "base": "装备底材",
    "jewel": "珠宝",
}
HUB_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = HUB_ROOT / "data"

_CURRENCY_SUFFIX = {
    "divine": "D",
    "div": "D",
    "d": "D",
    "exalted": "E",
    "exalt": "E",
    "ex": "E",
    "e": "E",
    "chaos": "C",
    "c": "C",
    "alchemy": "Alch",
    "alch": "Alch",
    "regal": "Regal",
    "mirror": "Mir",
}


def build_trade_url(
    query_obj: dict[str, Any] | None,
    realm: str = "global",
    league: str | None = None,
) -> str | None:
    """Build a PoE2 trade search URL from a query dict for global or CN realm."""
    if not query_obj:
        return None

    if isinstance(query_obj.get("query"), dict):
        payload = dict(query_obj)
        if not payload.get("sort"):
            payload["sort"] = {"price": "asc"}
    else:
        payload = {"query": query_obj, "sort": {"price": "asc"}}

    if realm == "cn":
        host = "https://poe.game.qq.com"
        target_league = league or LEAGUE_CN
    else:
        host = "https://www.pathofexile.com"
        target_league = league or LEAGUE_GLOBAL

    encoded_league = quote(target_league, safe="")
    raw_json = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    encoded_query = quote(raw_json, safe="")
    return f"{host}/trade2/search/poe2/{encoded_league}?q={encoded_query}"


def normalize_query_for_realm(
    query_obj: dict[str, Any],
    *,
    status_option: str = "securable",
    indexed: str | None = None,
    collapse: bool = True,
) -> dict[str, Any]:
    """Deep-copy a query object and enforce status, indexed, and collapse filters."""
    cloned = copy.deepcopy(query_obj)
    if isinstance(cloned.get("query"), dict):
        result = cloned
        inner = result["query"]
        if not result.get("sort"):
            result["sort"] = {"price": "asc"}
    else:
        inner = cloned
        result = {"query": inner, "sort": {"price": "asc"}}

    status = inner.get("status")
    if not isinstance(status, dict):
        status = {}
        inner["status"] = status
    status["option"] = status_option

    if indexed is not None or collapse:
        filters = inner.setdefault("filters", {})
        trade_filters = filters.setdefault("trade_filters", {})
        tf_inner = trade_filters.setdefault("filters", {})
        if indexed is not None:
            tf_inner["indexed"] = {"option": indexed}
        if collapse:
            tf_inner["collapse"] = {"option": "true"}

    return result


def format_price_value(amount: float | None, currency: str = "divine") -> str:
    """Format a numeric price amount with compact currency suffix (e.g. 40D, 120E, 65C)."""
    if amount is None:
        return "-"
    num = float(amount)
    if num.is_integer():
        num_str = str(int(round(num)))
    else:
        num_str = f"{num:.2f}".rstrip("0").rstrip(".")

    key = (currency or "").strip().lower()
    suffix = _CURRENCY_SUFFIX.get(key)
    if suffix is None:
        suffix = key[:1].upper() if key else ""
    return f"{num_str}{suffix}"


def _positive_float(container: Any, key: str) -> float | None:
    if not isinstance(container, dict):
        return None
    val = container.get(key)
    if val is None:
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    return num if num > 0 else None


def entry_sort_value(entry: dict[str, Any], sort_by: str) -> float:
    """Compute unified numeric sort key for an entry under the specified sort mode."""
    snap_global = entry.get("snapshot_global")
    snap_cn = entry.get("snapshot_cn")
    live_global = entry.get("live_global")

    if sort_by in ("global_desc", "global_asc"):
        val = _positive_float(snap_global, "value_c")
        if val is not None:
            return val
        min_div = _positive_float(live_global, "min_divine")
        if min_div is not None:
            return min_div * 25.0
        min_ex = _positive_float(live_global, "min_exalted")
        if min_ex is not None:
            return min_ex / 14.0
        return -1.0

    if sort_by == "live_desc":
        min_ex = _positive_float(live_global, "min_exalted")
        return min_ex if min_ex is not None else -1.0

    if sort_by == "cn_desc":
        val_cn = _positive_float(snap_cn, "value_c")
        return val_cn if val_cn is not None else -1.0

    return -1.0
