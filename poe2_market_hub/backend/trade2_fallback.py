"""Zero-dependency httpx fallback for international PoE2 Trade2 live price checks.

Used automatically when `poe2brain` is not installed in the current Python environment.
"""

from __future__ import annotations

import os
import statistics
import urllib.parse
from dataclasses import dataclass, field
from typing import Any

import httpx

_API_BASE = "https://www.pathofexile.com/api/trade2"
_WEB_BASE = "https://www.pathofexile.com/trade2/search/poe2"
_USER_AGENT = "OAuth poe2-market-hub/1.0 (contact: local-user)"
_LOCAL_PROXY_CANDIDATE = "http://127.0.0.1:7897"

_CURRENCY_ALIASES: dict[str, str] = {
    "exalted": "exalted", "exalt": "exalted", "ex": "exalted", "e": "exalted",
    "divine": "divine", "div": "divine", "d": "divine",
    "chaos": "chaos", "c": "chaos",
    "alch": "alchemy", "alchemy": "alchemy",
    "regal": "regal", "vaal": "vaal", "annul": "annul",
    "mirror": "mirror", "chance": "chance",
}


@dataclass
class SearchResult:
    id: str | None
    result: list[str]
    total: int
    trade_url: str


@dataclass
class ParsedListing:
    price_amount: float
    price_currency: str
    price_exalted: float
    item_level: int | None = None
    fee: int | None = None
    account: str = ""


@dataclass
class PriceSummary:
    listings: list[ParsedListing]
    min_exalted: float | None
    median_exalted: float | None
    min_divine: float | None
    median_divine: float | None
    total_matches: int
    trade_url: str | None


@dataclass
class ReferenceRates:
    divine_exalted: float
    chaos_exalted: float
    rates_in_exalted: dict[str, float] = field(default_factory=dict)


def _headers() -> dict[str, str]:
    hdrs = {
        "User-Agent": _USER_AGENT,
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    sess = (os.environ.get("POB2_POESESSID") or "").strip()
    if sess:
        hdrs["Cookie"] = f"POESESSID={sess}"
    return hdrs


def _proxy_candidates() -> list[str | None]:
    env_proxy = (
        os.environ.get("POE2_PROXY")
        or os.environ.get("HTTPS_PROXY")
        or os.environ.get("https_proxy")
        or os.environ.get("HTTP_PROXY")
        or os.environ.get("http_proxy")
        or ""
    ).strip()
    cands: list[str | None] = []
    if env_proxy:
        cands.append(env_proxy)
    if _LOCAL_PROXY_CANDIDATE not in cands:
        cands.append(_LOCAL_PROXY_CANDIDATE)
    cands.append(None)  # system/direct fallback
    return cands


class FallbackTrade2Client:
    """Async httpx client implementing Trade2Client's asearch/afetch/parse_listings."""

    def __init__(self, timeout: float = 15.0) -> None:
        self._timeout = float(timeout)
        self._working_proxy: str | None = None
        self._proxy_probed = False

    async def _request(self, method: str, url: str, *, json_body: Any = None) -> httpx.Response:
        order = [self._working_proxy] if self._proxy_probed else []
        for cand in _proxy_candidates():
            if cand not in order:
                order.append(cand)

        last_exc: Exception | None = None
        for proxy in order:
            for attempt in range(2):
                try:
                    kwargs: dict[str, Any] = {"timeout": self._timeout, "follow_redirects": True}
                    if proxy:
                        kwargs["proxy"] = proxy
                    async with httpx.AsyncClient(**kwargs) as client:
                        resp = await client.request(method, url, json=json_body, headers=_headers())
                    self._working_proxy = proxy
                    self._proxy_probed = True
                    resp.raise_for_status()
                    return resp
                except httpx.HTTPStatusError:
                    raise
                except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ProxyError, httpx.ReadTimeout, httpx.RemoteProtocolError) as exc:
                    last_exc = exc
                    if attempt == 0 and proxy == self._working_proxy:
                        continue
                    break
        if last_exc is not None:
            raise last_exc
        raise RuntimeError("No available transport for Trade2 API request")

    async def asearch(self, query_global: dict[str, Any], *, league: str) -> SearchResult:
        enc_league = urllib.parse.quote(league)
        url = f"{_API_BASE}/search/poe2/{enc_league}"
        resp = await self._request("POST", url, json_body=query_global)
        data = resp.json()
        qid = data.get("id")
        result_ids = [str(x) for x in (data.get("result") or []) if x]
        total = int(data.get("total") or 0)
        trade_url = f"{_WEB_BASE}/{enc_league}/{qid}" if qid else f"{_WEB_BASE}/{enc_league}"
        return SearchResult(id=qid, result=result_ids, total=total, trade_url=trade_url)

    async def afetch(
        self,
        ids: list[str],
        *,
        query_id: str | None = None,
        max_items: int = 8,
        browser_url: str | None = None,
    ) -> list[dict[str, Any]]:
        chunk = [str(x) for x in ids[: max(1, min(10, int(max_items)))] if x]
        if not chunk:
            return []
        url = f"{_API_BASE}/fetch/{','.join(chunk)}"
        if query_id:
            url += f"?query={urllib.parse.quote(str(query_id))}"
        resp = await self._request("GET", url)
        data = resp.json()
        return [x for x in (data.get("result") or []) if isinstance(x, dict)]

    @staticmethod
    def parse_listings(
        raw_entries: list[dict[str, Any]],
        *,
        league: str = "",
        currency_rates: dict[str, float] | None = None,
    ) -> list[ParsedListing]:
        rates = dict(currency_rates or {"exalted": 1.0, "chaos": 16.0, "divine": 354.0})
        out: list[ParsedListing] = []
        for entry in raw_entries:
            listing = entry.get("listing") if isinstance(entry.get("listing"), dict) else {}
            price = listing.get("price") if isinstance(listing.get("price"), dict) else {}
            raw_amt = price.get("amount")
            raw_cur = str(price.get("currency") or "").strip().lower()
            if raw_amt is None or not raw_cur:
                continue
            try:
                amt = float(raw_amt)
            except (TypeError, ValueError):
                continue
            if amt <= 0:
                continue
            norm_cur = _CURRENCY_ALIASES.get(raw_cur, raw_cur)
            rate = float(rates.get(norm_cur) or rates.get(raw_cur) or (1.0 if norm_cur == "exalted" else 0.0))
            if rate <= 0:
                continue
            item = entry.get("item") if isinstance(entry.get("item"), dict) else {}
            acc = listing.get("account") if isinstance(listing.get("account"), dict) else {}
            out.append(
                ParsedListing(
                    price_amount=amt,
                    price_currency=norm_cur,
                    price_exalted=amt * rate,
                    item_level=item.get("ilvl") if isinstance(item.get("ilvl"), int) else None,
                    fee=listing.get("fee") if isinstance(listing.get("fee"), int) else None,
                    account=str(acc.get("name") or ""),
                )
            )
        return out


def fallback_summarize_price_check(
    listings: list[ParsedListing],
    *,
    league: str = "",
    query_id: str | None = None,
    trade_url: str | None = None,
    total_matches: int = 0,
    divine_exalted: float = 354.0,
) -> PriceSummary:
    ordered = sorted(listings, key=lambda x: x.price_exalted)
    deduped: list[ParsedListing] = []
    seen_acc: set[str] = set()
    for item in ordered:
        if item.account and item.account in seen_acc:
            continue
        if item.account:
            seen_acc.add(item.account)
        deduped.append(item)
    if not deduped:
        deduped = ordered
    prices = [x.price_exalted for x in deduped]
    min_ex = prices[0] if prices else None
    med_ex = statistics.median(prices) if prices else None
    min_div = (min_ex / divine_exalted) if (min_ex is not None and divine_exalted > 0) else None
    med_div = (med_ex / divine_exalted) if (med_ex is not None and divine_exalted > 0) else None
    return PriceSummary(
        listings=deduped,
        min_exalted=min_ex,
        median_exalted=med_ex,
        min_divine=min_div,
        median_divine=med_div,
        total_matches=total_matches,
        trade_url=trade_url,
    )


class FallbackEconomyService:
    """Lightweight poe2scout reference currency rate fetcher with safe defaults."""

    def get_reference_rates(self, league: str) -> ReferenceRates:
        div_ex, chaos_ex = 354.0, 16.0
        rates: dict[str, float] = {"exalted": 1.0, "chaos": chaos_ex, "divine": div_ex}
        url = f"https://poe2scout.com/api/items/currency/currency?league={urllib.parse.quote(league)}&page=1&perPage=25"
        for proxy in _proxy_candidates():
            try:
                kwargs: dict[str, Any] = {"timeout": 6.0, "follow_redirects": True}
                if proxy:
                    kwargs["proxy"] = proxy
                with httpx.Client(**kwargs) as client:
                    r = client.get(url, headers={"User-Agent": _USER_AGENT, "Accept": "application/json"})
                if r.status_code != 200:
                    continue
                items = (r.json() or {}).get("items") or []
                for it in items:
                    api_id = str(it.get("apiId") or "").strip().lower()
                    val = it.get("currentPrice")
                    if api_id and isinstance(val, (int, float)) and val > 0:
                        rates[api_id] = float(val)
                if rates.get("divine", 0) > 0:
                    div_ex = rates["divine"]
                if rates.get("chaos", 0) > 0:
                    chaos_ex = rates["chaos"]
                break
            except Exception:
                continue
        return ReferenceRates(divine_exalted=div_ex, chaos_exalted=chaos_ex, rates_in_exalted=rates)
