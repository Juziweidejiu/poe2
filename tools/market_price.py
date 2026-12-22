#!/usr/bin/env python3
"""PoE2 live market price & Trade2 listing helper (zero third-party dependencies).

Uses only public read-only endpoints (no POESESSID or cookies required):
  - poe.ninja PoE2 exchange API (Currency, SoulCores, Runes, Idols, UncutGems, LineageSupportGems)
  - Official pathofexile.com/api/trade2 public search & fetch (status=securable)

Usage:
  python tools/market_price.py rates [--league "Conquerors of Wraeclast"]
  python tools/market_price.py price "Uul-Netol" [--type all|Currency|Runes|SoulCores|Idols|UncutGems|LineageSupportGems]
  python tools/market_price.py search-url "<trade2_search_url>" [--limit 5]
  python tools/market_price.py search-weapon --category weapon.twosword --min-pdps 750 [--max-div 40] [--melee-lv 4] [--limit 5]
"""

from __future__ import annotations

import argparse
import base64
import gzip
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

USER_AGENT = "PoE2-Toolkit-MarketPrice/1.0 (read-only public market helper)"
NINJA_EXCHANGE_URL = "https://poe.ninja/poe2/api/economy/exchange/current/overview"
TRADE2_LEAGUES_URL = "https://www.pathofexile.com/api/trade2/data/leagues"
TRADE2_SEARCH_URL = "https://www.pathofexile.com/api/trade2/search/poe2/{league}"
TRADE2_FETCH_URL = "https://www.pathofexile.com/api/trade2/fetch/{ids}?query={qid}&realm=poe2"

EXCHANGE_TYPES = (
    "Currency",
    "Runes",
    "SoulCores",
    "Idols",
    "UncutGems",
    "LineageSupportGems",
)

# Common +level of all Melee Skills explicit/fractured/desecrated stat IDs in Trade2
STAT_MELEE_LEVEL = (
    "explicit.stat_9187492",
    "fractured.stat_9187492",
    "desecrated.stat_9187492",
)


def _http_json(url: str, payload: dict[str, Any] | None = None, timeout: int = 15) -> Any:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    data = None
    method = "GET"
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
        method = "POST"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"HTTP {exc.code} from {url}: {body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error contacting {url}: {exc.reason}") from exc


def detect_league(explicit_league: str | None) -> str:
    if explicit_league:
        return explicit_league.strip()
    data = _http_json(TRADE2_LEAGUES_URL)
    leagues = [item["id"] for item in data.get("result", []) if item.get("id")]
    # Pick first non-HC, non-Standard challenge league
    for lg in leagues:
        if lg not in ("Standard", "Hardcore") and not lg.startswith("HC "):
            return lg
    return leagues[0] if leagues else "Standard"


def fetch_ninja_overview(league: str, category: str) -> dict[str, Any]:
    q = urllib.parse.urlencode({"league": league, "type": category})
    return _http_json(f"{NINJA_EXCHANGE_URL}?{q}")


def get_exchange_rates(league: str) -> dict[str, float]:
    data = fetch_ninja_overview(league, "Currency")
    by_id = {ln["id"]: ln for ln in data.get("lines", [])}
    ex_rate = 0.0
    chaos_rate = 0.0
    if "exalted" in by_id:
        pv = by_id["exalted"].get("primaryValue") or 0.0
        ex_rate = (1.0 / pv) if pv > 0 else float(by_id["exalted"].get("maxVolumeRate") or 0.0)
    if "chaos" in by_id:
        pv = by_id["chaos"].get("primaryValue") or 0.0
        chaos_rate = (1.0 / pv) if pv > 0 else float(by_id["chaos"].get("maxVolumeRate") or 0.0)
    return {
        "div_to_ex": round(ex_rate, 2),
        "div_to_chaos": round(chaos_rate, 2),
        "chaos_to_ex": round(ex_rate / chaos_rate, 2) if chaos_rate > 0 else 0.0,
    }


def _fmt_price(div_val: float, rates: dict[str, float]) -> str:
    if div_val >= 1.0:
        return f"{div_val:.2f} D"
    ex_val = div_val * rates["div_to_ex"] if rates["div_to_ex"] > 0 else 0.0
    c_val = div_val * rates["div_to_chaos"] if rates["div_to_chaos"] > 0 else 0.0
    if c_val >= 1.0:
        return f"{c_val:.1f} C ({ex_val:.0f} E)"
    return f"{ex_val:.1f} E"


def _cmd_rates(args: argparse.Namespace) -> None:
    league = detect_league(args.league)
    data = fetch_ninja_overview(league, "Currency")
    rates = get_exchange_rates(league)
    items_map = {it["id"]: it.get("name", it["id"]) for it in data.get("items", [])}
    lines = sorted(data.get("lines", []), key=lambda x: x.get("volumePrimaryValue") or 0, reverse=True)

    result = {
        "league": league,
        "rates": rates,
        "top_currencies": [
            {
                "id": ln["id"],
                "name": items_map.get(ln["id"], ln["id"]),
                "div_value": ln.get("primaryValue"),
                "price_display": _fmt_price(float(ln.get("primaryValue") or 0), rates),
                "volume_div": ln.get("volumePrimaryValue"),
            }
            for ln in lines[: args.top]
        ],
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    print(f"League: {league}")
    print(
        f"Rates : 1 Divine = {rates['div_to_ex']} Exalted = {rates['div_to_chaos']} Chaos "
        f"(1 Chaos ≈ {rates['chaos_to_ex']} Exalted)"
    )
    print("-" * 64)
    for row in result["top_currencies"]:
        print(f"  {row['name']:<32} {row['price_display']:>20}  vol={row['volume_div']}")


def _cmd_price(args: argparse.Namespace) -> None:
    league = detect_league(args.league)
    rates = get_exchange_rates(league)
    cats = EXCHANGE_TYPES if args.type == "all" else (args.type,)
    kw = args.keyword.strip().lower()

    hits: list[dict[str, Any]] = []
    for cat in cats:
        data = fetch_ninja_overview(league, cat)
        items_map = {it["id"]: it.get("name", it["id"]) for it in data.get("items", [])}
        for ln in data.get("lines", []):
            name = items_map.get(ln["id"], ln["id"])
            if kw in name.lower() or kw in ln["id"].lower():
                pv = float(ln.get("primaryValue") or 0.0)
                hits.append({
                    "category": cat,
                    "name": name,
                    "div_value": round(pv, 4),
                    "price_display": _fmt_price(pv, rates),
                    "volume_div": ln.get("volumePrimaryValue"),
                })

    hits.sort(key=lambda x: x["div_value"], reverse=True)
    if args.json:
        print(json.dumps({"league": league, "rates": rates, "matches": hits}, ensure_ascii=False, indent=2))
        return

    print(f"League: {league} | 1 D = {rates['div_to_ex']} E = {rates['div_to_chaos']} C")
    if not hits:
        print(f"No matches for '{args.keyword}' across {', '.join(cats)}.")
        return
    for h in hits[: args.limit]:
        print(f"  [{h['category']:<18}] {h['name']:<38} {h['price_display']:>18}")


def decode_trade2_url(url_or_json: str) -> dict[str, Any]:
    s = url_or_json.strip()
    if s.startswith("{"):
        parsed = json.loads(s)
        return parsed if "query" in parsed else {"query": parsed, "sort": {"price": "asc"}}
    b64 = s.rstrip("/").rsplit("/", 1)[-1].replace("-", "+").replace("_", "/")
    b64 += "=" * ((-len(b64)) % 4)
    inner = json.loads(gzip.decompress(base64.b64decode(b64)).decode("utf-8"))
    return inner if "query" in inner else {"query": inner, "sort": {"price": "asc"}}


def run_trade2_search(league: str, query_body: dict[str, Any], limit: int = 5) -> dict[str, Any]:
    url = TRADE2_SEARCH_URL.format(league=urllib.parse.quote(league))
    res = _http_json(url, payload=query_body)
    ids = res.get("result", [])[:limit]
    total = res.get("total", 0)
    if not ids:
        return {"league": league, "total": total, "listings": []}

    furl = TRADE2_FETCH_URL.format(ids=",".join(ids), qid=res["id"])
    fetched = _http_json(furl)
    listings: list[dict[str, Any]] = []
    for entry in fetched.get("result", []):
        it = entry.get("item", {})
        pr = entry.get("listing", {}).get("price", {})
        ext = it.get("extended", {})
        listings.append({
            "price": f"{pr.get('amount')} {pr.get('currency')}",
            "name": it.get("name", ""),
            "baseType": it.get("baseType", ""),
            "ilvl": it.get("ilvl"),
            "corrupted": bool(it.get("corrupted")),
            "sockets": len(it.get("sockets") or []),
            "pdps": ext.get("pdps"),
            "dps": ext.get("dps"),
            "explicitMods": it.get("explicitMods") or [],
            "fracturedMods": it.get("fracturedMods") or [],
            "enchantMods": it.get("enchantMods") or [],
            "runeMods": it.get("runeMods") or [],
        })
    return {"league": league, "total": total, "search_id": res["id"], "listings": listings}


def _clean_mod(mod: Any) -> str:
    import re
    if isinstance(mod, dict):
        text = str(mod.get("description") or "")
    else:
        text = str(mod)
    # Convert PoE2 markup like [Physical|Physical] or [Attack] to plain text
    text = re.sub(r"\[[^|\]]*\|([^\]]+)\]", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]", r"\1", text)
    return text.strip()


def _print_listings(res: dict[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return
    print(f"League: {res['league']} | Total securable listings: {res['total']}")
    for idx, it in enumerate(res["listings"], 1):
        dps_str = f"pDPS={it['pdps']}" if it.get("pdps") else (f"DPS={it['dps']}" if it.get("dps") else "")
        corr = " [CORR]" if it["corrupted"] else ""
        print(f"\n  #{idx} {it['price']} | {it['name']} ({it['baseType']}) | {it['sockets']}S{corr} {dps_str}")
        for grp in ("fracturedMods", "explicitMods", "runeMods"):
            for mod in it.get(grp) or []:
                clean = _clean_mod(mod)
                if clean:
                    print(f"      - {clean}")


def _cmd_search_url(args: argparse.Namespace) -> None:
    league = detect_league(args.league)
    qbody = decode_trade2_url(args.source)
    res = run_trade2_search(league, qbody, limit=args.limit)
    _print_listings(res, args.json)


def _cmd_search_weapon(args: argparse.Namespace) -> None:
    league = detect_league(args.league)
    filters: dict[str, Any] = {
        "type_filters": {"filters": {"category": {"option": args.category}}},
        "equipment_filters": {"filters": {"pdps": {"min": args.min_pdps}}},
    }
    if args.max_div is not None:
        filters["trade_filters"] = {"filters": {"price": {"max": args.max_div, "option": "divine"}}}

    inner: dict[str, Any] = {"status": {"option": "securable"}, "filters": filters}
    if args.melee_lv is not None:
        inner["stats"] = [{
            "type": "count",
            "value": {"min": 1},
            "filters": [{"id": sid, "value": {"min": args.melee_lv}} for sid in STAT_MELEE_LEVEL],
        }]

    qbody = {"query": inner, "sort": {"price": "asc"}}
    res = run_trade2_search(league, qbody, limit=args.limit)
    _print_listings(res, args.json)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")

    p = argparse.ArgumentParser(description="PoE2 live market price & Trade2 listing helper")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_rates = sub.add_parser("rates", help="Show live exchange rates and top currencies from poe.ninja")
    p_rates.add_argument("--league", help="Override active league name")
    p_rates.add_argument("--top", type=int, default=15)
    p_rates.add_argument("--json", action="store_true")
    p_rates.set_defaults(func=_cmd_rates)

    p_price = sub.add_parser("price", help="Search live prices across poe.ninja PoE2 exchange categories")
    p_price.add_argument("keyword", help="Substring keyword (English item/rune/soul core/gem name)")
    p_price.add_argument("--type", default="all", choices=("all",) + EXCHANGE_TYPES)
    p_price.add_argument("--league", help="Override active league name")
    p_price.add_argument("--limit", type=int, default=20)
    p_price.add_argument("--json", action="store_true")
    p_price.set_defaults(func=_cmd_price)

    p_url = sub.add_parser("search-url", help="Fetch live securable listings from a Trade2 search URL or query JSON")
    p_url.add_argument("source", help="PoE2 trade2 search URL or raw query JSON")
    p_url.add_argument("--league", help="Override active league name")
    p_url.add_argument("--limit", type=int, default=5)
    p_url.add_argument("--json", action="store_true")
    p_url.set_defaults(func=_cmd_search_url)

    p_wp = sub.add_parser("search-weapon", help="Quickly fetch lowest securable weapon listings from Trade2")
    p_wp.add_argument("--category", default="weapon.twosword", help="Trade2 category (default: weapon.twosword)")
    p_wp.add_argument("--min-pdps", type=int, required=True)
    p_wp.add_argument("--melee-lv", type=int, help="Minimum +level of all Melee Skills")
    p_wp.add_argument("--max-div", type=float, help="Maximum price in Divine Orbs")
    p_wp.add_argument("--league", help="Override active league name")
    p_wp.add_argument("--limit", type=int, default=5)
    p_wp.add_argument("--json", action="store_true")
    p_wp.set_defaults(func=_cmd_search_weapon)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
