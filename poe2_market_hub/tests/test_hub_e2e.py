"""Independent Red-Team E2E verification suite for PoE2 Market Hub."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from typing import Any

from starlette.testclient import TestClient

HUB_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = HUB_ROOT / "data"
OFFICIAL_STATS_PATH = Path(r"F:\workPro\poe2\poe2brain\data\ee2\trade2_official_stats.json")

if str(HUB_ROOT) not in sys.path:
    sys.path.insert(0, str(HUB_ROOT))

from backend.app import app  # noqa: E402
from backend.models import entry_sort_value  # noqa: E402


def _collect_stat_ids(obj: Any) -> set[str]:
    found: set[str] = set()
    stack: list[Any] = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            for k, v in cur.items():
                if k in ("stat_id", "id") and isinstance(v, str) and "." in v:
                    found.add(v)
                else:
                    stack.append(v)
        elif isinstance(cur, list):
            stack.extend(cur)
    return found


class TestPoE2MarketHubE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_01_catalog_counts_and_official_stat_ids(self) -> None:
        tablets = json.loads((DATA_DIR / "catalog_tablets.json").read_text(encoding="utf-8"))
        bases = json.loads((DATA_DIR / "catalog_bases.json").read_text(encoding="utf-8"))
        waystones = json.loads((DATA_DIR / "catalog_waystones.json").read_text(encoding="utf-8"))
        jewels = json.loads((DATA_DIR / "catalog_jewels.json").read_text(encoding="utf-8"))

        self.assertEqual(len(tablets), 161)
        self.assertEqual(len(bases), 124)
        self.assertGreaterEqual(len(waystones), 16)
        self.assertGreaterEqual(len(jewels), 18)

        official = json.loads(OFFICIAL_STATS_PATH.read_text(encoding="utf-8"))
        official_ids = {e["id"] for grp in official.values() for e in grp if isinstance(e, dict) and "id" in e}

        all_stat_ids: set[str] = set()
        for fname in (
            "catalog_tablets.json", "catalog_bases.json", "catalog_waystones.json", "catalog_jewels.json",
            "meta_tablets.json", "meta_bases.json", "meta_waystones.json", "meta_jewels.json",
        ):
            payload = json.loads((DATA_DIR / fname).read_text(encoding="utf-8"))
            all_stat_ids.update(_collect_stat_ids(payload))

        unknown = sorted(sid for sid in all_stat_ids if sid not in official_ids)
        self.assertEqual(unknown, [], f"Found stat_ids missing from official stats: {unknown}")

    def test_02_static_assets_and_meta(self) -> None:
        for path in (
            "/",
            "/static/styles.css",
            "/static/js/api.js",
            "/static/js/render.js",
            "/static/js/builder.js",
            "/static/js/paste.js",
            "/static/js/main.js",
        ):
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200, f"GET {path} failed: {resp.status_code}")

        meta_resp = self.client.get("/api/meta")
        self.assertEqual(meta_resp.status_code, 200)
        meta = meta_resp.json()
        self.assertEqual(meta["counts"]["tablet"], 161)
        self.assertEqual(meta["counts"]["base"], 124)
        self.assertGreaterEqual(meta["counts"]["waystone"], 16)
        self.assertGreaterEqual(meta["counts"]["jewel"], 18)
        self.assertIn("rate_limit", meta)

    def test_03_entries_filter_search_and_sort_missing_last(self) -> None:
        for cat in ("tablet", "waystone", "base", "jewel"):
            for sort_mode in ("global_desc", "global_asc", "cn_desc", "live_desc"):
                r = self.client.get("/api/entries", params={"category": cat, "sort": sort_mode})
                self.assertEqual(r.status_code, 200)
                data = r.json()
                items = data["items"]
                self.assertGreater(len(items), 0)
                if len(items) > 1:
                    first_val = entry_sort_value(items[0], sort_mode)
                    has_positive = any(entry_sort_value(it, sort_mode) > 0 for it in items)
                    if has_positive:
                        self.assertGreater(first_val, 0, f"Missing price sorted first for {cat}/{sort_mode}")

        sr = self.client.get("/api/entries", params={"category": "tablet", "q": "裂隙"})
        self.assertEqual(sr.status_code, 200)
        self.assertGreater(sr.json()["total"], 0)

        bad = self.client.get("/api/entries", params={"category": "weapon"})
        self.assertEqual(bad.status_code, 400)

    def test_04_builder_meta_and_build_link_all_categories(self) -> None:
        for cat in ("tablet", "waystone", "base", "jewel"):
            mr = self.client.get(f"/api/builder-meta/{cat}")
            self.assertEqual(mr.status_code, 200, f"builder-meta {cat} failed")
            self.assertTrue(isinstance(mr.json(), dict) and mr.json())

        self.assertEqual(self.client.get("/api/builder-meta/unknown_cat").status_code, 404)

        payloads = [
            (
                "tablet",
                {
                    "base_en": "Breach Tablet",
                    "uses": 10,
                    "stats": [{"stat_id": "explicit.stat_3793155082", "min": 30}],
                },
            ),
            (
                "waystone",
                {
                    "min_tier": 15,
                    "max_tier": 16,
                    "min_iir": 80,
                    "min_packsize": 25,
                    "min_bonus": None,
                    "min_gold": None,
                    "min_exp": None,
                    "delirium_min": 40,
                    "corrupted": "false",
                    "stats": [{"stat_id": "explicit.stat_2306002879", "min": 50}],
                    "exclude_stats": ["explicit.stat_1629357380"],
                },
            ),
            (
                "base",
                {
                    "base_type": "Ancestral Tiara",
                    "rarity": "normal",
                    "min_ilvl": 82,
                    "min_sockets": 2,
                    "min_quality": 20,
                },
            ),
            (
                "jewel",
                {
                    "base_type": "Emerald",
                    "mode": "count",
                    "min_count": 2,
                    "stats": [
                        {"stat_id": "explicit.stat_587431675", "min": 12},
                        {"stat_id": "explicit.stat_3556824919", "min": 15},
                        {"stat_id": "explicit.stat_681332047", "min": 5},
                    ],
                },
            ),
        ]

        for cat, params in payloads:
            resp = self.client.post("/api/build-link", json={"category": cat, "params": params})
            self.assertEqual(resp.status_code, 200, f"build-link failed for {cat}: {resp.text}")
            body = resp.json()
            self.assertIn("query_global", body)
            self.assertTrue(body["url_global"].startswith("https://www.pathofexile.com/trade2/search/poe2/"))
            self.assertTrue(body["url_cn"].startswith("https://poe.game.qq.com/trade2/search/poe2/"))
            self.assertTrue(body["summary"])

        bad_link = self.client.post("/api/build-link", json={"category": "invalid", "params": {}})
        self.assertEqual(bad_link.status_code, 400)

    def test_05_parse_bilingual_items_and_boundary(self) -> None:
        samples = [
            (
                "tablet_en",
                "tablet",
                "en",
                """Item Class: Tablets
Rarity: Magic
Breach Precursor Tablet of Rarity
--------
Item Level: 82
Uses Remaining: 10
--------
Map has 35% increased number of Rare Monsters
12% increased Rarity of Items found in Map""",
            ),
            (
                "tablet_zh",
                "tablet",
                "zh",
                """物品类别: 先驱石板
稀有度: 魔法
裂隙先驱石板
--------
物品等级: 82
剩余使用次数: 10
--------
地图内稀有怪物数量提高 35%
地图内获取物品的稀有度提高 12%""",
            ),
            (
                "waystone_en",
                "waystone",
                "en",
                """Item Class: Waystones
Rarity: Rare
Dread Spire
Waystone (Tier 16)
--------
Waystone Tier: 16
Item Rarity: +120% (augmented)
Monster Pack Size: +30% (augmented)
Waystone Drop Chance: +110% (augmented)
--------
Item Level: 80
--------
55% increased Rarity of Items found in Map""",
            ),
            (
                "waystone_zh",
                "waystone",
                "zh",
                """物品类别: 引路石
稀有度: 稀有
恐惧尖塔
引路石（阶级 16）
--------
地图阶级: 16
物品稀有度: +120% (augmented)
怪物群大小: +30% (augmented)
引路石掉落几率: +110% (augmented)
--------
物品等级: 80
--------
地图内物品稀有度提高 55%""",
            ),
            (
                "jewel_en",
                "jewel",
                "en",
                """Item Class: Jewels
Rarity: Rare
Grim Shard
Emerald
--------
Item Level: 82
--------
15% increased Critical Hit Chance
20% increased Critical Damage Bonus
6% increased Attack Speed
4% increased Movement Speed""",
            ),
            (
                "jewel_zh",
                "jewel",
                "zh",
                """物品类别: 珠宝
稀有度: 稀有
冷酷裂片
翠绿
--------
物品等级: 82
--------
暴击率提高 15%
暴击伤害加成提高 20%
攻击速度提高 6%
移动速度提高 4%""",
            ),
            (
                "base_en",
                "base",
                "en",
                """Item Class: Helmets
Rarity: Normal
Ancestral Tiara
--------
Sockets: S S
--------
Item Level: 82""",
            ),
            (
                "base_zh",
                "base",
                "zh",
                """物品类别: 头部
稀有度: 普通
先祖冠冕
--------
插槽: S S
--------
物品等级: 82""",
            ),
        ]

        for name, exp_cat, exp_lang, text in samples:
            r = self.client.post("/api/parse", json={"text": text})
            self.assertEqual(r.status_code, 200, f"parse failed for {name}: {r.text}")
            data = r.json()
            self.assertEqual(data["detected_category"], exp_cat, f"{name}: {data}")
            self.assertEqual(data["language"], exp_lang, f"{name}: {data}")
            self.assertTrue(
                isinstance(data.get("url_global"), str)
                and data["url_global"].startswith("https://www.pathofexile.com/trade2/search/poe2/"),
                f"{name} invalid url_global: {data.get('url_global')}",
            )

        empty_resp = self.client.post("/api/parse", json={"text": ""})
        self.assertEqual(empty_resp.status_code, 200)
        self.assertEqual(empty_resp.json()["detected_category"], "unknown")
        self.assertIsNone(empty_resp.json()["url_global"])

    def test_06_custom_crud_and_cleanup(self) -> None:
        custom_path = DATA_DIR / "custom_entries.json"
        before_raw = custom_path.read_text(encoding="utf-8") if custom_path.exists() else "[]"
        created_id: str | None = None
        try:
            bad = self.client.post("/api/custom", json={"title": "Missing Query"})
            self.assertEqual(bad.status_code, 400)

            payload = {
                "title": "__qa_e2e_temp_entry__",
                "category": "custom",
                "subcategory": "QA",
                "query_global": {"query": {"status": {"option": "securable"}, "type": "Ancestral Tiara"}},
            }
            cr = self.client.post("/api/custom", json=payload)
            self.assertEqual(cr.status_code, 201, cr.text)
            created = cr.json()
            created_id = created["id"]
            self.assertTrue(created_id.startswith("custom:"))

            lr = self.client.get("/api/custom")
            self.assertEqual(lr.status_code, 200)
            self.assertTrue(any(it["id"] == created_id for it in lr.json()["items"]))

            dr = self.client.delete(f"/api/custom/{created_id}")
            self.assertEqual(dr.status_code, 200)
            self.assertTrue(dr.json()["deleted"])
            created_id = None

            self.assertEqual(self.client.delete("/api/custom/custom:nonexistent").status_code, 404)
        finally:
            if created_id:
                self.client.delete(f"/api/custom/{created_id}")
            after_raw = custom_path.read_text(encoding="utf-8") if custom_path.exists() else "[]"
            self.assertEqual(json.loads(after_raw), json.loads(before_raw))

    def test_07_live_price_refresh_smoke_and_cache(self) -> None:
        target_id = "tablet:ab"
        r1 = self.client.post("/api/price/refresh", json={"entry_id": target_id, "force": True})
        self.assertEqual(r1.status_code, 200, r1.text)
        live1 = r1.json()["live_global"]
        self.assertIn(live1["status"], ("ok", "empty", "rate_limited", "error"))

        if live1["status"] == "ok":
            self.assertFalse(live1["from_cache"])
            self.assertGreater(live1["total_matches"], 0)
            r2 = self.client.post("/api/price/refresh", json={"entry_id": target_id, "force": False})
            self.assertEqual(r2.status_code, 200, r2.text)
            live2 = r2.json()["live_global"]
            self.assertEqual(live2["status"], "ok")
            self.assertTrue(live2["from_cache"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
