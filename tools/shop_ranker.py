#!/usr/bin/env python3
"""PoE2 市集实时淘货 + 单会话 PoB2 Headless 批量跑分排序工具（零第三方依赖）。"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.parse
from dataclasses import asdict
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from tools.eval_item import CandidateItem, EvalResult, RedlineConfig, evaluate_candidates  # noqa: E402
from tools.item_utils import trade2_listing_to_pob  # noqa: E402
from tools.market_price import (  # noqa: E402
    TRADE2_FETCH_URL,
    TRADE2_SEARCH_URL,
    _http_json,
    decode_trade2_url,
    detect_league,
    get_exchange_rates,
)

SLOT_PRESETS: dict[str, dict[str, str]] = {
    "boots": {"category": "armour.boots", "default_slot": "Boots"},
    "gloves": {"category": "armour.gloves", "default_slot": "Gloves"},
    "helmet": {"category": "armour.helmet", "default_slot": "Helmet"},
    "body": {"category": "armour.chest", "default_slot": "Body Armour"},
    "belt": {"category": "accessory.belt", "default_slot": "Belt"},
    "amulet": {"category": "accessory.amulet", "default_slot": "Amulet"},
    "ring": {"category": "accessory.ring", "default_slot": "Ring 1"},
    "weapon": {"category": "weapon.twosword", "default_slot": "Weapon 1"},
}


def build_preset_query(
    preset: str,
    category: str | None = None,
    min_div: float | None = None,
    max_div: float | None = None,
) -> dict[str, Any]:
    cat = category or SLOT_PRESETS[preset]["category"]
    filters: dict[str, Any] = {"type_filters": {"filters": {"category": {"option": cat}}}}
    if min_div is not None or max_div is not None:
        price_f: dict[str, Any] = {"option": "divine"}
        if min_div is not None:
            price_f["min"] = min_div
        if max_div is not None:
            price_f["max"] = max_div
        filters["trade_filters"] = {"filters": {"price": price_f}}
    return {"query": {"status": {"option": "securable"}, "filters": filters}, "sort": {"price": "asc"}}


def _apply_price_overrides(
    query_body: dict[str, Any], min_div: float | None, max_div: float | None
) -> dict[str, Any]:
    if min_div is None and max_div is None:
        return query_body
    q = query_body.setdefault("query", {})
    filters = q.setdefault("filters", {})
    tf = filters.setdefault("trade_filters", {}).setdefault("filters", {})
    pf = tf.setdefault("price", {})
    pf["option"] = "divine"
    if min_div is not None:
        pf["min"] = min_div
    if max_div is not None:
        pf["max"] = max_div
    return query_body


def fetch_trade2_listings(league: str, query_body: dict[str, Any], limit: int = 10) -> dict[str, Any]:
    enc_league = urllib.parse.quote(league)
    res = _http_json(TRADE2_SEARCH_URL.format(league=enc_league), payload=query_body)
    search_id = str(res.get("id") or "")
    total = int(res.get("total") or 0)
    ids = list(res.get("result") or [])[: max(1, limit)]
    search_url = f"https://www.pathofexile.com/trade2/search/poe2/{enc_league}/{search_id}" if search_id else ""
    if not ids:
        return {"league": league, "total": total, "search_id": search_id, "search_url": search_url, "entries": []}

    entries: list[dict[str, Any]] = []
    for i in range(0, len(ids), 10):
        if i > 0:
            time.sleep(0.35)
        chunk = ids[i : i + 10]
        fetched = _http_json(TRADE2_FETCH_URL.format(ids=",".join(chunk), qid=search_id))
        entries.extend(fetched.get("result") or [])
    return {
        "league": league,
        "total": total,
        "search_id": search_id,
        "search_url": search_url,
        "entries": entries,
    }


def price_to_div(price: dict[str, Any], rates: dict[str, float]) -> tuple[float | None, str]:
    amount = price.get("amount")
    cur = str(price.get("currency") or "").strip().lower()
    if amount is None or not cur:
        return None, "无报价"
    val = float(amount)
    if cur in ("divine", "div"):
        return round(val, 4), f"{val:g} D"
    if cur in ("exalted", "exalt", "exa") and rates.get("div_to_ex", 0) > 0:
        return round(val / rates["div_to_ex"], 4), f"{val:g} E"
    if cur == "chaos" and rates.get("div_to_chaos", 0) > 0:
        return round(val / rates["div_to_chaos"], 4), f"{val:g} C"
    return None, f"{val:g} {cur}"


def score_and_sort(
    results: list[EvalResult], sort_by: str = "score", ignore_redline: bool = False
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for r in results:
        score = round(r.dps_pct * 1.0 + r.ehp_pct * 0.6 + r.iir_delta * 0.3, 2)
        denom = max(r.price_div if (r.price_div is not None and r.price_div > 0) else 0.1, 0.1)
        value = round(score / denom, 2)
        rows.append({"eval": r, "score": score, "value": value})

    def _key(row: dict[str, Any]) -> tuple[int, int, float, float]:
        r: EvalResult = row["eval"]
        metric = {
            "score": row["score"],
            "dps": r.dps_pct,
            "ehp": r.ehp_pct,
            "iir": r.iir_delta,
            "value": row["value"],
        }[sort_by]
        rl_rank = 1 if (ignore_redline or r.redline_pass) else 0
        return (1 if r.ok else 0, rl_rank, metric, row["score"])

    rows.sort(key=_key, reverse=True)
    return rows


def _print_report(
    league: str,
    slot: str,
    search_url: str,
    total_market: int,
    fetched_cnt: int,
    base: dict[str, Any],
    redline: RedlineConfig,
    rows: list[dict[str, Any]],
    total_sec: float,
) -> None:
    r, a = base["res"], base["attrs"]
    req_str = redline.min_str if redline.min_str is not None else int(a["req_str"])
    req_dex = redline.min_dex if redline.min_dex is not None else int(a["req_dex"])
    req_int = redline.min_int if redline.min_int is not None else int(a["req_int"])
    orig = base.get("orig_item") or {}
    orig_name = orig.get("name") or orig.get("base_name") or "(空)"

    print("=" * 100)
    print(f"赛季: {league} | 槽位: {slot} (原装备: {orig_name})")
    if search_url:
        print(f"直达: {search_url}")
    print(
        f"基准: DPS {base['dps']:,.0f} | EHP {base['ehp']:,.0f} | IIR {base['iir']:.1f}% | "
        f"抗性 火{r['fire']:.0f}/冰{r['cold']:.0f}/电{r['lightning']:.0f}/混{r['chaos']:.0f}"
    )
    print(
        f"属性: 力{a['str']:.0f}/{req_str} 敏{a['dex']:.0f}/{req_dex} 智{a['int']:.0f}/{req_int} | "
        f"红线: 抗性>={redline.min_res}% | 市场共 {total_market} 件, 拉取 {fetched_cnt} 件, "
        f"实算 {len(rows)} 件 | 总耗时 {total_sec:.2f}s (PoB2 {base['elapsed_sec']:.2f}s)"
    )
    print("-" * 100)
    print(f"{'#':>2} {'红线':<4} {'价格(D)':>8} {'DPS%':>8} {'EHP%':>8} {'IIR':>7} {'综合分':>8} {'性价比':>8}  物品名称")
    print("-" * 100)
    for idx, row in enumerate(rows, 1):
        ev: EvalResult = row["eval"]
        status = "PASS" if ev.redline_pass else "FAIL"
        p_str = f"{ev.price_div:.2f}" if ev.price_div is not None else (ev.price_display or "-")
        note = "" if ev.redline_pass else f"  [! {' / '.join(ev.redline_issues[:2])}]"
        title = ev.label if ev.label == ev.meta.get("base_type") else f"{ev.label} ({ev.meta.get('base_type', '')})"
        print(
            f"{idx:>2} {status:<4} {p_str:>8} {ev.dps_pct:>+7.2f}% {ev.ehp_pct:>+7.2f}% "
            f"{ev.iir_delta:>+6.1f}% {row['score']:>+8.2f} {row['value']:>+8.2f}  {title}{note}"
        )
    print("=" * 100)

    passed = [row for row in rows if row["eval"].ok and row["eval"].redline_pass]
    if not passed:
        print("提示: 当前无满足全部红线的候选装备，可放宽 --max-div / --limit 或检查抗性属性缺口。")
        return
    print("Top 3 达标交易信息:")
    for rank, row in enumerate(passed[:3], 1):
        ev = row["eval"]
        acct = ev.meta.get("account") or "未知卖家"
        whisper = ev.meta.get("whisper") or ""
        p_txt = f"{ev.price_display} ({ev.price_div:.2f}D)" if ev.price_div is not None else ev.price_display
        print(f"  [{rank}] {ev.label} | 价格: {p_txt} | 卖家: {acct} | 综合分: {row['score']:+.2f}")
        if whisper:
            print(f"      密语: {whisper}")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")

    p = argparse.ArgumentParser(description="PoE2 市集淘货 + 单次 PoB2 Headless 批量跑分排序")
    p.add_argument("build", help="PoB 分享码、XML 文件路径或分享链接")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--preset", choices=tuple(SLOT_PRESETS.keys()), help="按槽位预设搜索市集")
    src.add_argument("--url", help="自定义 Trade2 搜索链接或 JSON 查询")
    p.add_argument("--slot", help="覆盖 PoB2 装备槽位（如 Ring 2 / Weapon 1）")
    p.add_argument("--category", help="覆盖预设的 Trade2 物品分类（如 weapon.bow）")
    p.add_argument("--min-div", type=float, default=None, help="最低价格（Divine）")
    p.add_argument("--max-div", type=float, default=None, help="最高价格（Divine）")
    p.add_argument("--min-iir", type=float, default=None, help="本地预过滤最低物品稀有度(IIR)")
    p.add_argument("--limit", type=int, default=10, help="参与 PoB2 实算的候选数量（默认 10）")
    p.add_argument("--min-str", type=int, default=None, help="力量红线（默认按 PoB2 ReqStr）")
    p.add_argument("--min-dex", type=int, default=None, help="敏捷红线（默认按 PoB2 ReqDex）")
    p.add_argument("--min-int", type=int, default=None, help="智慧红线（默认按 PoB2 ReqInt）")
    p.add_argument("--min-res", type=int, default=75, help="火/冰/电抗性红线（默认 75）")
    p.add_argument("--sort", default="score", choices=("score", "dps", "ehp", "iir", "value"), help="排序维度")
    p.add_argument("--league", help="覆盖当前赛季名称")
    p.add_argument("--ignore-redline", action="store_true", help="排序时不强制把红线达标项置顶")
    p.add_argument("--json", action="store_true", help="输出结构化 JSON")
    args = p.parse_args()

    t0 = time.perf_counter()
    league = detect_league(args.league)
    try:
        rates = get_exchange_rates(league)
    except Exception:
        rates = {"div_to_ex": 0.0, "div_to_chaos": 0.0, "chaos_to_ex": 0.0}

    if args.preset:
        qbody = build_preset_query(args.preset, args.category, args.min_div, args.max_div)
    else:
        qbody = _apply_price_overrides(decode_trade2_url(args.url), args.min_div, args.max_div)

    fetch_limit = min(max(args.limit * 3, 20), 40) if args.min_iir is not None else args.limit
    market = fetch_trade2_listings(league, qbody, limit=fetch_limit)
    entries = market["entries"]
    if not entries:
        msg = f"未在赛季 '{league}' 中搜到符合条件的在售装备。"
        if args.json:
            print(json.dumps({"league": league, "search_url": market["search_url"], "total": 0, "items": [], "message": msg}, ensure_ascii=False, indent=2))
        else:
            print(msg)
        return

    candidates: list[CandidateItem] = []
    inferred_slot: str | None = None
    for idx, entry in enumerate(entries):
        parsed = trade2_listing_to_pob(entry)
        if inferred_slot is None and parsed.detected_slot:
            inferred_slot = parsed.detected_slot
        if args.min_iir is not None and parsed.item_iir < args.min_iir:
            continue
        listing = entry.get("listing") or {}
        p_div, p_disp = price_to_div(listing.get("price") or {}, rates)
        candidates.append(
            CandidateItem(
                id=str(entry.get("id") or f"item_{idx}"),
                label=parsed.name or parsed.base_type or f"Item#{idx + 1}",
                raw_pob_text=parsed.raw_pob_text,
                price_div=p_div,
                price_display=p_disp,
                meta={
                    "whisper": str(listing.get("whisper") or ""),
                    "account": str((listing.get("account") or {}).get("name") or ""),
                    "item_iir": parsed.item_iir,
                    "base_type": parsed.base_type,
                    "warnings": parsed.warnings,
                },
            )
        )
        if len(candidates) >= args.limit:
            break

    if not candidates:
        msg = f"拉取到 {len(entries)} 件装备，但无满足 --min-iir {args.min_iir} 的候选。"
        if args.json:
            print(json.dumps({"league": league, "search_url": market["search_url"], "total": market["total"], "items": [], "message": msg}, ensure_ascii=False, indent=2))
        else:
            print(msg)
        return

    slot = args.slot or (SLOT_PRESETS[args.preset]["default_slot"] if args.preset else inferred_slot)
    if not slot:
        p.error("无法自动推断装备槽位，请使用 --slot 显式指定（例如 --slot Boots）")

    redline = RedlineConfig(min_str=args.min_str, min_dex=args.min_dex, min_int=args.min_int, min_res=args.min_res)
    base_info, eval_results = evaluate_candidates(args.build, slot, candidates, redline=redline)
    ranked = score_and_sort(eval_results, sort_by=args.sort, ignore_redline=args.ignore_redline)
    total_sec = round(time.perf_counter() - t0, 3)

    if args.json:
        out = {
            "league": league,
            "slot": slot,
            "search_id": market["search_id"],
            "search_url": market["search_url"],
            "total_market": market["total"],
            "fetched": len(entries),
            "evaluated": len(ranked),
            "rates": rates,
            "base": base_info,
            "redline": asdict(redline),
            "elapsed_sec": total_sec,
            "items": [
                {"rank": i, "score": r["score"], "value": r["value"], **asdict(r["eval"])}
                for i, r in enumerate(ranked, 1)
            ],
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        _print_report(league, slot, market["search_url"], market["total"], len(entries), base_info, redline, ranked, total_sec)


if __name__ == "__main__":
    main()
