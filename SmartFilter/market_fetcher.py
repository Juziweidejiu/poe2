"""PoE2 国际服实时物价拉取引擎（poe2scout 主源 + poe.ninja 辅源 + 本地缓存）。"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import quote

import requests

from models import (
    DEFAULT_CACHE_PATH,
    CurrencyItem,
    MarketSnapshot,
    UniqueItem,
)

POE2SCOUT_BASE = "https://api.poe2scout.com"
POENINJA_BASE = "https://poe.ninja/poe2/api"

# 需要拉取的 poe2scout 通货类目（排除 uncutgems 等按等级静态处理的类目也可一并拉取用于参考）
SCOUT_CURRENCY_CATEGORIES = [
    "currency",
    "fragments",
    "runes",
    "essences",
    "ultimatum",
    "expedition",
    "ritual",
    "vaultkeys",
    "breach",
    "abyss",
    "lineagesupportgems",
    "delirium",
    "incursion",
    "idol",
    "verisium",
    "vaal",
]

SCOUT_UNIQUE_CATEGORIES = [
    "accessory",
    "armour",
    "flask",
    "jewel",
    "weapon",
    "sanctum",
    "map",
]

POENINJA_EXCHANGE_TYPES = [
    "Currency",
    "Fragments",
    "Runes",
    "SoulCores",
    "Essences",
    "Ritual",
    "Expedition",
    "Delirium",
    "Breach",
    "Abyss",
    "Idols",
]

ProgressCallback = Optional[Callable[[str], None]]


def _build_session(proxy: str, progress: ProgressCallback = None) -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": "PoE2-SmartFilter/1.0 (+https://poe2scout.com)",
            "Accept": "application/json",
        }
    )
    proxy = (proxy or "").strip()
    if proxy:
        session.proxies.update({"http": proxy, "https": proxy})
        # 快速连通性探测：若群友未开该端口代理，自动回退直连/系统代理而非直接报错
        try:
            session.get(f"{POE2SCOUT_BASE}/health/live", timeout=4)
        except (requests.exceptions.ProxyError, requests.exceptions.ConnectionError):
            session.proxies.clear()
            if progress:
                progress(f"代理 {proxy} 无法连接，已自动切换为直连/系统代理...")
    return session


def fetch_available_leagues(proxy: str = "") -> list[str]:
    """拉取当前活跃的 PoE2 国际服赛季列表。"""
    session = _build_session(proxy, progress=None)
    try:
        r = session.get(f"{POE2SCOUT_BASE}/poe2/Leagues", timeout=10)
        if r.status_code == 200:
            data = r.json()
            current = [x["Value"] for x in data if x.get("IsCurrent") and x.get("Value")]
            others = [x["Value"] for x in data if not x.get("IsCurrent") and x.get("Value")]
            if current or others:
                return current + others
    except Exception:
        pass

    try:
        r = session.get(f"{POENINJA_BASE}/data/index-state", timeout=10)
        if r.status_code == 200:
            leagues = r.json().get("economyLeagues", [])
            names = [x["name"] for x in leagues if x.get("name")]
            if names:
                return names
    except Exception:
        pass

    return ["Conquerors of Wraeclast", "Standard"]


def _fetch_scout_paginated(
    session: requests.Session,
    url: str,
    category: str,
    per_page: int = 250,
) -> list[dict]:
    items: list[dict] = []
    page = 1
    while True:
        params = {
            "category": category,
            "page": page,
            "perPage": per_page,
            "referenceCurrency": "exalted",
        }
        r = session.get(url, params=params, timeout=15)
        if r.status_code != 200:
            break
        payload = r.json()
        page_items = payload.get("Items") or []
        items.extend(page_items)
        total_pages = int(payload.get("Pages") or 1)
        if page >= total_pages or not page_items:
            break
        page += 1
    return items


def _fetch_poeninja_exchange(
    session: requests.Session, league: str
) -> tuple[dict[str, CurrencyItem], Optional[float]]:
    """从 poe.ninja 辅源拉取 Exchange 行情（补全 SoulCores 等并校验 Div:Ex 汇率）。"""
    result: dict[str, CurrencyItem] = {}
    divine_ex: Optional[float] = None

    def fetch_one(exchange_type: str) -> tuple[str, Optional[dict]]:
        try:
            r = session.get(
                f"{POENINJA_BASE}/economy/exchange/current/overview",
                params={"league": league, "type": exchange_type},
                timeout=12,
            )
            if r.status_code == 200:
                return exchange_type, r.json()
        except Exception:
            pass
        return exchange_type, None

    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(fetch_one, t) for t in POENINJA_EXCHANGE_TYPES]
        for fut in as_completed(futures):
            ex_type, data = fut.result()
            if not data:
                continue
            core_items = {
                x.get("id"): x
                for x in (data.get("core", {}).get("items") or [])
                if x.get("id")
            }
            item_meta = {
                x.get("id"): x
                for x in (data.get("items") or [])
                if x.get("id")
            }
            rates = data.get("core", {}).get("rates") or {}
            # poe.ninja exchange primaryValue is usually in primary currency (divine or exalted)
            primary_id = data.get("core", {}).get("primary") or "divine"
            ex_per_primary = 1.0
            if primary_id == "divine":
                ex_rate = rates.get("exalted")
                if ex_rate and float(ex_rate) > 0:
                    ex_per_primary = float(ex_rate)
                    divine_ex = ex_per_primary
            elif primary_id == "exalted":
                ex_per_primary = 1.0
                div_rate = rates.get("divine")
                if div_rate and float(div_rate) > 0:
                    divine_ex = 1.0 / float(div_rate)

            for line in data.get("lines") or []:
                item_id = line.get("id")
                if not item_id:
                    continue
                meta = item_meta.get(item_id) or core_items.get(item_id) or {}
                name = (meta.get("name") or "").strip()
                if not name:
                    continue
                primary_val = line.get("primaryValue")
                if primary_val is None:
                    continue
                price_ex = float(primary_val) * ex_per_primary
                result[name] = CurrencyItem(
                    name=name,
                    category=ex_type.lower(),
                    price_ex=round(price_ex, 4),
                    quantity=int(line.get("volumePrimaryValue") or 0),
                    api_id=item_id,
                    source="poe.ninja",
                )
    return result, divine_ex


def fetch_market_snapshot(
    league: str,
    proxy: str = "",
    progress: ProgressCallback = None,
    cache_path: Path = DEFAULT_CACHE_PATH,
) -> MarketSnapshot:
    """并发拉取 poe2scout 全量暗金+通货，并用 poe.ninja 补全校对。"""

    def emit(msg: str) -> None:
        if progress:
            progress(msg)

    session = _build_session(proxy, progress=progress)
    encoded_league = quote(league, safe="")

    emit(f"正在连接 poe2scout 获取 {league} 实时汇率...")
    divine_price_ex = 100.0
    try:
        r_leagues = session.get(f"{POE2SCOUT_BASE}/poe2/Leagues", timeout=12)
        if r_leagues.status_code == 200:
            for lg in r_leagues.json():
                if lg.get("Value") == league and lg.get("DivinePrice"):
                    divine_price_ex = float(lg["DivinePrice"])
                    break
    except Exception:
        pass

    # 1. 拉取 poe2scout 通货类目
    emit("正在拉取通货/符文/精华/预兆/裂片/炸坟实时物价...")
    currency_map: dict[str, CurrencyItem] = {}
    curr_url = f"{POE2SCOUT_BASE}/poe2/Leagues/{encoded_league}/Currencies/ByCategory"

    with ThreadPoolExecutor(max_workers=8) as pool:
        fut_to_cat = {
            pool.submit(_fetch_scout_paginated, session, curr_url, cat): cat
            for cat in SCOUT_CURRENCY_CATEGORIES
        }
        for fut in as_completed(fut_to_cat):
            cat = fut_to_cat[fut]
            try:
                rows = fut.result()
            except Exception:
                continue
            for row in rows:
                name = (row.get("Text") or "").strip()
                if not name:
                    continue
                price_ex = float(row.get("CurrentPrice") or 0.0)
                qty = int(row.get("CurrentQuantity") or 0)
                if name == "Divine Orb" and price_ex > 1.0:
                    divine_price_ex = price_ex
                currency_map[name] = CurrencyItem(
                    name=name,
                    category=cat,
                    price_ex=round(price_ex, 4),
                    quantity=qty,
                    api_id=str(row.get("ApiId") or ""),
                    source="poe2scout",
                )

    # 2. 拉取 poe2scout 全量暗金（含精确 base_type）
    emit("正在拉取全服暗金装备与底子映射...")
    uniques: list[UniqueItem] = []
    seen_unique_keys: set[tuple[str, str]] = set()
    uniq_url = f"{POE2SCOUT_BASE}/poe2/Leagues/{encoded_league}/Uniques/ByCategory"

    with ThreadPoolExecutor(max_workers=6) as pool:
        fut_to_cat = {
            pool.submit(_fetch_scout_paginated, session, uniq_url, cat): cat
            for cat in SCOUT_UNIQUE_CATEGORIES
        }
        for fut in as_completed(fut_to_cat):
            cat = fut_to_cat[fut]
            try:
                rows = fut.result()
            except Exception:
                continue
            for row in rows:
                name = (row.get("Name") or row.get("Text") or "").strip()
                meta = row.get("ItemMetadata") or {}
                base_type = (row.get("Type") or meta.get("base_type") or "").strip()
                if not name or not base_type:
                    continue
                key = (name, base_type)
                if key in seen_unique_keys:
                    continue
                seen_unique_keys.add(key)
                uniques.append(
                    UniqueItem(
                        name=name,
                        base_type=base_type,
                        category=cat,
                        price_ex=round(float(row.get("CurrentPrice") or 0.0), 4),
                        quantity=int(row.get("CurrentQuantity") or 0),
                        is_chanceable=bool(row.get("IsChanceable", False)),
                    )
                )

    # 3. poe.ninja 辅源补全（如 SoulCores 或 poe2scout 漏掉的通货）
    emit("正在通过 poe.ninja 校验汇率与补全通货...")
    ninja_map, ninja_div = _fetch_poeninja_exchange(session, league)
    added_from_ninja = 0
    for name, item in ninja_map.items():
        if name not in currency_map:
            currency_map[name] = item
            added_from_ninja += 1
        elif item.price_ex > 0 and (
            currency_map[name].price_ex <= 0
            or currency_map[name].category.lower() == "runes"
            or currency_map[name].quantity < 50
        ):
            # poe.ninja Exchange 对符文与低流动性条目更贴近实时成交价，避免 scout 虚高离群值
            currency_map[name].price_ex = item.price_ex
            currency_map[name].source = "poe.ninja"

    if divine_price_ex <= 1.0 and ninja_div and ninja_div > 1.0:
        divine_price_ex = ninja_div

    if not currency_map and not uniques:
        raise RuntimeError(
            f"未能从 poe2scout 或 poe.ninja 获取到 {league} 的任何数据，请检查网络或代理设置 ({proxy})。"
        )

    snapshot = MarketSnapshot(
        league=league,
        fetched_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        divine_price_ex=round(divine_price_ex, 2),
        currencies=sorted(currency_map.values(), key=lambda x: x.price_ex, reverse=True),
        uniques=sorted(uniques, key=lambda x: x.price_ex, reverse=True),
        source_summary=(
            f"poe2scout ({len(currency_map) - added_from_ninja} 通货 / {len(uniques)} 暗金)"
            f" + poe.ninja 补全 {added_from_ninja} 项"
        ),
    )

    save_market_cache(snapshot, cache_path)
    emit(f"物价拉取完成：1 Divine ≈ {snapshot.divine_price_ex:.1f} Exalted")
    return snapshot


def save_market_cache(
    snapshot: MarketSnapshot, cache_path: Path = DEFAULT_CACHE_PATH
) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(
        json.dumps(snapshot.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_market_cache(
    cache_path: Path = DEFAULT_CACHE_PATH,
) -> Optional[MarketSnapshot]:
    if not cache_path.exists():
        return None
    try:
        raw = json.loads(cache_path.read_text(encoding="utf-8"))
        return MarketSnapshot.from_dict(raw)
    except Exception:
        return None
