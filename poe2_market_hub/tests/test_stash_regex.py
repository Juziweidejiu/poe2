"""Automated verification suite for PoE2 Market Hub stash search regex feature."""

from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from starlette.testclient import TestClient

HUB_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = HUB_ROOT / "data"
FRONTEND_DIR = HUB_ROOT / "frontend"
if str(HUB_ROOT) not in sys.path:
    sys.path.insert(0, str(HUB_ROOT))

from backend.app import app, create_app  # noqa: E402
from backend.stash_regex import (  # noqa: E402
    build_regex_from_builder,
    compose_regex,
    quote_regex_segment,
)
from backend.stash_regex_data import (  # noqa: E402
    JEWEL_BASE_TOKENS,
    REGEX_MAX_LEN,
    SIMP_TO_TRAD_MAP,
    build_min_number_regex,
    resolve_stat_token,
)

_INVALID_NEG_RE = re.compile(r'!"')
_NEG_SEG_RE = re.compile(r'"![^"]+"')
_OPEN_QUANT_RE = re.compile(r"\{\d+,\}")
_SHSS_BLACKLIST: tuple[str, ...] = (
    "物品的稀有度",
    "引路石數量",
    "經驗值",
    "稀有寶箱",
    "阿茲莫里之靈",
    "符文怪物標記",
    "爆炸範圍",
    "四.*深淵",
    "四.*坑洞",
    "深淵巨坑",
    "孕育贈禮",
    "蟲巢之血",
    "譫妄度",
    "譫妄狀態",
    "超越.*額外詞綴",
    "翠绿珠宝",
    "蓝玉珠宝",
    "红玉珠宝",
    "冰霜傷害",
    "魔力回復速度",
    "能量護盾充能速度",
    "恢複",
    "弩类",
    "格擋機率",
    "復生體",
)


class TestStashRegex(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def _assert_valid_negation(self, regex: str, *, require_neg: bool = False) -> None:
        self.assertNotRegex(regex, _INVALID_NEG_RE, f'Forbidden !"..." negation syntax in: {regex}')
        if require_neg:
            self.assertRegex(regex, _NEG_SEG_RE, f'Expected "!..." negation segment in: {regex}')
        for m in re.finditer(r"!", regex):
            pos = m.start()
            self.assertGreater(pos, 0, f"Bare leading ! outside quotes in: {regex}")
            self.assertEqual(regex[pos - 1], '"', f"Negation ! must follow opening quote in: {regex}")

    def test_01_build_min_number_regex_boundaries(self) -> None:
        self.assertEqual(build_min_number_regex(0), "")
        self.assertEqual(build_min_number_regex(-10), "")
        thresholds = (1, 2, 9, 10, 11, 15, 19, 20, 25, 30, 40, 50, 99, 100, 101, 120, 199, 200, 250, 345, 500)
        for min_val in thresholds:
            pat = build_min_number_regex(min_val)
            self.assertTrue(pat, f"Empty pattern for min_val={min_val}")
            rx = re.compile(rf"^(?:{pat})$")
            for n in range(0, 501):
                matched = rx.fullmatch(str(n)) is not None
                self.assertEqual(matched, n >= min_val, f"min={min_val} pat={pat!r} failed on n={n}")
            self.assertIsNotNone(rx.fullmatch("1000"), f"min={min_val} pat={pat!r} missed 1000")

    def test_02_negation_syntax_iron_law(self) -> None:
        self.assertEqual(quote_regex_segment("最大抗", negate=True), '"!最大抗"')
        self.assertEqual(quote_regex_segment('!"鎖鏈"', negate=True), '"!鎖鏈"')
        self.assertEqual(quote_regex_segment("", negate=True), "")
        res = compose_regex(["效能.*[2-9]\\d", "物稀.*[3-9]\\d"], ["最大抗", "!護盾恢復", '!"鎖鏈"', "穿透"], mode="shss")
        self._assert_valid_negation(res["regex"], require_neg=True)
        for seg in ('"!最大抗"', '"!護盾恢復"', '"!鎖鏈"', '"!穿透"'):
            self.assertIn(seg, res["regex"])

    def test_03_presets_trilingual_and_domain_rules(self) -> None:
        for mode in ("shss", "cn", "en"):
            r = self.client.get("/api/regex/presets", params={"mode": mode})
            self.assertEqual(r.status_code, 200)
            data = r.json()
            self.assertEqual(data["mode"], mode)
            self.assertEqual(data["max_length"], REGEX_MAX_LEN)
            self.assertEqual({m["id"] for m in data["modes"]}, {"shss", "cn", "en"})
            self.assertEqual(set(data["chips"]), {"waystone_pos", "waystone_avoid", "tablet_prefix", "tablet_suffix"})
            self.assertGreaterEqual(len(data["presets"]), 20)
            for p in data["presets"]:
                rx = p["regex"]
                self.assertTrue(rx.strip(), f"Empty preset: {p['id']} ({mode})")
                self.assertEqual(p["length"], len(rx))
                self.assertLessEqual(p["length"], REGEX_MAX_LEN, f"Preset >250: {p['id']} ({mode})")
                self.assertFalse(p["over_limit"])
                self._assert_valid_negation(rx)

        for cat, cnt in (("waystone", 10), ("tablet_expedition", 4), ("tablet_other", 4), ("base_jewel", 2)):
            items = self.client.get("/api/regex/presets", params={"mode": "shss", "category": cat}).json()["presets"]
            self.assertEqual(len(items), cnt)
            self.assertTrue(all(p["category"] == cat for p in items))

        fb = self.client.get("/api/regex/presets", params={"mode": "invalid_lang"})
        self.assertEqual((fb.status_code, fb.json()["mode"]), (200, "shss"))

        by_id = {p["id"]: p["regex"] for p in self.client.get("/api/regex/presets", params={"mode": "shss"}).json()["presets"]}
        t0 = by_id["tab_exp_t0"]
        self.assertNotIn("瓦爾遺物", t0)
        self.assertIn("額外一個維里西姆", t0)
        self.assertNotIn("維里西姆", t0.replace("額外一個維里西姆", ""))
        self.assertNotIn("汙染地面", by_id["ws_toxic_clear"])
        self.assertNotIn("污染地面", by_id["ws_toxic_clear"])
        self._assert_valid_negation(by_id["ws_main_volume"], require_neg=True)

    def test_04_all_catalog_entries_and_custom_entry_regex(self) -> None:
        all_ids = [
            e["id"] for cat in ("tablet", "waystone", "base", "jewel")
            for e in self.client.get("/api/entries", params={"category": cat}).json()["items"]
        ]
        self.assertEqual(len(all_ids), 323, f"Expected 323 catalog entries, got {len(all_ids)}")

        for mode in ("shss", "cn", "en"):
            for eid in all_ids:
                resp = self.client.get(f"/api/regex/entry/{eid}", params={"mode": mode})
                self.assertEqual(resp.status_code, 200, f"entry={eid} mode={mode}")
                body = resp.json()
                self.assertEqual((body["entry_id"], body["mode"], body["length"]), (eid, mode, len(body["regex"])))
                self.assertTrue(body["regex"].strip(), f"Empty regex for {eid} ({mode})")
                self._assert_valid_negation(body["regex"])

        missing = self.client.get("/api/regex/entry/nonexistent_entry_id_9999")
        self.assertEqual(missing.status_code, 404)
        self.assertIn("error", missing.json())

        # Isolated temporary data_dir prevents polluting data/custom_entries.json
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            for f in DATA_DIR.glob("*.json"):
                if f.name != "custom_entries.json":
                    shutil.copy2(f, tmp_dir / f.name)
            iso = TestClient(create_app(data_dir=tmp_dir, frontend_dir=FRONTEND_DIR))
            created = iso.post("/api/custom", json={
                "title": "自选炸坟收藏", "category": "tablet",
                "query_global": {"query": {"type": "Expedition Tablet", "stats": [{"type": "and", "filters": [
                    {"id": "explicit.stat_588512487"},
                    {"id": "pseudo.pseudo_number_of_uses_remaining", "value": {"min": 10}},
                ]}]}, "sort": {"price": "asc"}},
            })
            self.assertEqual(created.status_code, 201)
            cid = created.json()["id"]
            for mode, expect in (("shss", "先祖秘藏"), ("cn", "剩余10次"), ("en", "Expedition")):
                res = iso.get(f"/api/regex/entry/{cid}", params={"mode": mode})
                self.assertEqual(res.status_code, 200)
                self.assertIn(expect, res.json()["regex"])

    def test_05_regex_build_builder_toolbox_and_errors(self) -> None:
        cases = (
            ("tablet", {"base_en": "Expedition Tablet", "uses": 10, "stats": [{"stat_id": "explicit.stat_588512487"}]}, "額外變動詞綴", False),
            ("waystone", {"min_tier": 15, "min_iir": 50, "min_packsize": 20, "delirium_min": 40, "exclude_stats": ["explicit.stat_3376488707", "explicit.stat_1629357380"]}, '"!最大抗"', False),
            ("base", {"base_type": "Ancestral Tiara", "min_ilvl": 82, "min_sockets": 2}, "先祖冠冕", True),
            ("jewel", {"base_type": "Sapphire", "mode": "count", "min_count": 2, "stats": [{"stat_id": "explicit.stat_587431675"}, {"stat_id": "explicit.stat_3556824919"}]}, "|", True),
        )
        for cat, params, expected_sub, expect_warn in cases:
            r = self.client.post("/api/regex/build", json={"source": "builder", "mode": "shss", "category": cat, "params": params})
            self.assertEqual(r.status_code, 200, f"builder {cat} failed: {r.text}")
            data = r.json()
            self.assertIn(expected_sub, data["regex"])
            self._assert_valid_negation(data["regex"], require_neg=(cat == "waystone"))
            if expect_warn:
                self.assertTrue(data["warnings"], f"Expected warnings for builder {cat}")

        tb_and = self.client.post("/api/regex/build", json={
            "source": "toolbox", "mode": "shss", "join_mode": "and",
            "include_chips": [{"id": "ws_eff", "min": 25}, {"id": "ws_mr", "min": 40}],
            "exclude_chips": ["av_maxres", "av_chains"], "extra_include": "譫妄", "extra_exclude": "元素要害",
        })
        self.assertEqual(tb_and.status_code, 200)
        rx_and = tb_and.json()["regex"]
        for tok in ("效能.*", "物稀.*", '"!元素要害"'):
            self.assertIn(tok, rx_and)
        self._assert_valid_negation(rx_and, require_neg=True)

        tb_or = self.client.post("/api/regex/build", json={
            "source": "toolbox", "mode": "en", "join_mode": "or",
            "include_chips": [{"id": "ts_mod"}, {"id": "ts_verisium"}], "exclude_chips": ["av_pen"],
        })
        self.assertEqual(tb_or.status_code, 200)
        rx_or = tb_or.json()["regex"]
        self.assertIn("|", rx_or)
        self.assertIn('"!Penetrates"', rx_or)
        self._assert_valid_negation(rx_or, require_neg=True)

        long_terms = " ".join(f"UltraLongKeywordSegment_{i:02d}" for i in range(15))
        over = self.client.post("/api/regex/build", json={"source": "toolbox", "mode": "en", "extra_include": long_terms}).json()
        self.assertGreater(over["length"], REGEX_MAX_LEN)
        self.assertTrue(over["over_limit"] and over["warnings"])

        for bad in ({"source": "unknown"}, {"source": "builder", "category": "invalid", "params": {}}, {"mode": "shss"}):
            r = self.client.post("/api/regex/build", json=bad)
            self.assertEqual(r.status_code, 400)
            self.assertIn("error", r.json())
        r_bad = self.client.post("/api/regex/build", content="[]", headers={"Content-Type": "application/json"})
        self.assertEqual(r_bad.status_code, 400)
        self.assertIn("error", r_bad.json())

    def test_06_frontend_static_integration(self) -> None:
        for path in ("/", "/static/regex.css", "/static/js/regex_modal.js", "/static/js/builder.js"):
            self.assertEqual(self.client.get(path).status_code, 200, f"GET {path} failed")
        html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
        modal_js = (FRONTEND_DIR / "js" / "regex_modal.js").read_text(encoding="utf-8")
        builder_js = (FRONTEND_DIR / "js" / "builder.js").read_text(encoding="utf-8")
        self.assertIn("/static/regex.css", html)
        ids = (
            "regexModeSelect", "regexToolboxBtn", "regexDialog", "regexClose", "regexModalMode",
            "regexTabPresets", "regexTabCustom", "regexBody",
            "builderRegexBar", "builderRegexCode", "builderRegexCount", "builderCopyRegexBtn",
        )
        for dom_id in ids:
            self.assertIn(f'id="{dom_id}"', html, f"Missing #{dom_id} in index.html")
            if dom_id != "builderRegexBar":
                self.assertIn(dom_id, modal_js, f"#{dom_id} missing in regex_modal.js")
        for sym in ("builderRegexBar", "updateBuilderRegexBar", "poe2:regex-mode-change"):
            self.assertIn(sym, builder_js)

    def test_07_all_meta_stats_explicitly_covered_and_context_overrides(self) -> None:
        meta_counts = (
            ("meta_tablets.json", 86),
            ("meta_waystones.json", 20),
            ("meta_jewels.json", 61),
        )
        for fname, expected_cnt in meta_counts:
            meta = json.loads((DATA_DIR / fname).read_text(encoding="utf-8"))
            stats = meta.get("stats") or []
            self.assertEqual(len(stats), expected_cnt, f"{fname} count mismatch")
            for st in stats:
                sid = st["stat_id"]
                for mode in ("shss", "cn", "en"):
                    tok, is_fb = resolve_stat_token(
                        sid, mode, label=st.get("label", ""), label_en=st.get("label_en", ""),
                    )
                    self.assertFalse(is_fb, f"Unmapped stat_id in {fname}: {sid} ({mode}) -> {tok!r}")
                    self.assertTrue(tok.strip(), f"Empty token for {sid} ({mode})")

        # Waystone vs Tablet context divergence for shared stat_ids
        ws_eff = build_regex_from_builder(
            "waystone", {"stats": [{"stat_id": "explicit.stat_2065500219"}]}, mode="shss",
        )["regex"]
        self.assertNotIn("怪物的效用", ws_eff)
        self.assertIn("效能", ws_eff)
        tab_eff = build_regex_from_builder(
            "tablet", {"stats": [{"stat_id": "explicit.stat_2065500219"}]}, mode="shss",
        )["regex"]
        self.assertIn("怪物的效用", tab_eff)

        ws_rare = build_regex_from_builder(
            "waystone", {"stats": [{"stat_id": "explicit.stat_3793155082"}]}, mode="shss",
        )["regex"]
        self.assertIn("稀有怪物", ws_rare)
        self.assertNotIn("稀有怪物數量", ws_rare)

        ws_drop = build_regex_from_builder(
            "waystone", {"stats": [{"stat_id": "explicit.stat_2777224821"}]}, mode="shss",
        )["regex"]
        self.assertIn("換界石", ws_drop)
        self.assertNotIn("換界石數量", ws_drop)

        # Jewel real base names (Emerald/Sapphire/Ruby + Time-Lost)
        expected_jewel_bases = {
            "Emerald": "翡翠",
            "Sapphire": "蓝玉",
            "Ruby": "红玉",
            "Time-Lost Emerald": "失落的翡翠",
            "Time-Lost Sapphire": "失落的蓝玉",
            "Time-Lost Ruby": "失落的红玉",
        }
        for en_name, zh_name in expected_jewel_bases.items():
            self.assertEqual(JEWEL_BASE_TOKENS[en_name]["shss"], zh_name)

        # Jewel preset must match real jewel base names instead of "珠宝"
        presets = {p["id"]: p["regex"] for p in self.client.get("/api/regex/presets", params={"mode": "shss"}).json()["presets"]}
        self.assertIn("翡翠|蓝玉|红玉", presets["jewel_crit_spd"])
        self.assertNotIn('"珠宝"', presets["jewel_crit_spd"])

    def test_08_shss_blacklist_zero_occurrences(self) -> None:
        self.assertNotIn("复", SIMP_TO_TRAD_MAP, "SIMP_TO_TRAD_MAP must not convert 复 -> 複 (breaks 恢复)")

        corpus: list[tuple[str, str]] = []
        # All 323 catalog entries
        for cat in ("tablet", "waystone", "base", "jewel"):
            for e in self.client.get("/api/entries", params={"category": cat}).json()["items"]:
                rx = self.client.get(f"/api/regex/entry/{e['id']}", params={"mode": "shss"}).json()["regex"]
                corpus.append((f"entry:{e['id']}", rx))
        # All 15 presets & 33 chips
        p_payload = self.client.get("/api/regex/presets", params={"mode": "shss"}).json()
        for p in p_payload["presets"]:
            corpus.append((f"preset:{p['id']}", p["regex"]))
        chip_count = 0
        for grp, chips in p_payload["chips"].items():
            for c in chips:
                chip_count += 1
                corpus.append((f"chip:{grp}:{c['id']}", c["token"]))
        self.assertEqual(chip_count, 34)

        # All 86+20+61 meta stats
        for fname in ("meta_tablets.json", "meta_waystones.json", "meta_jewels.json"):
            meta = json.loads((DATA_DIR / fname).read_text(encoding="utf-8"))
            for st in meta["stats"]:
                tok, _ = resolve_stat_token(st["stat_id"], "shss", label=st.get("label", ""))
                corpus.append((f"stat:{fname}:{st['stat_id']}", tok))

        hits: list[str] = []
        for src, text in corpus:
            for bad in _SHSS_BLACKLIST:
                if bad in text:
                    hits.append(f"{src} contains {bad!r}: {text}")
        self.assertEqual(hits, [], "Blacklisted SHSS tokens found:\n" + "\n".join(hits[:20]))

    def test_09_min_number_regex_no_open_quantifiers(self) -> None:
        thresholds = (1, 2, 5, 9, 10, 11, 15, 19, 20, 25, 30, 40, 50, 80, 99, 100, 101, 150, 200, 345, 500, 999, 1000)
        for min_val in thresholds:
            pat = build_min_number_regex(min_val)
            self.assertNotRegex(pat, _OPEN_QUANT_RE, f"Open quantifier {{k,}} found in min={min_val}: {pat!r}")
            rx = re.compile(rf"^(?:{pat})$")
            for n in range(0, 1001):
                self.assertEqual(rx.fullmatch(str(n)) is not None, n >= min_val, f"min={min_val} pat={pat!r} failed on {n}")

    def test_10_manual_reference_live_match(self) -> None:
        manual_path = HUB_ROOT.parent.parent / "PoE2_碑牌与地图词条正则参考手册.md"
        if not manual_path.is_file():
            self.skipTest(f"Optional live manual not present: {manual_path}")
        manual_text = manual_path.read_text(encoding="utf-8")
        # Split into tablet section (1) and waystone section (2)
        sec2_idx = manual_text.find("## 二、地图")
        self.assertGreater(sec2_idx, 0)
        sec_tablet = manual_text[:sec2_idx]
        sec_waystone = manual_text[sec2_idx:]

        # 1. All 86 meta_tablets shss tokens must match in manual tablet section
        meta_tab = json.loads((DATA_DIR / "meta_tablets.json").read_text(encoding="utf-8"))
        for st in meta_tab["stats"]:
            sid = st["stat_id"]
            tok, _ = resolve_stat_token(sid, "shss", label=st.get("label", ""))
            self.assertIsNotNone(
                re.search(tok, sec_tablet),
                f"Tablet stat {sid} ({st['label']}) token {tok!r} not matched in manual tablet section",
            )

        # 2. All tablet/waystone preset mod tokens & chips must match in manual
        p_payload = self.client.get("/api/regex/presets", params={"mode": "shss"}).json()
        by_id = {p["id"]: p["regex"] for p in p_payload["presets"]}
        for pid in ("tab_exp_t0", "tab_exp_godroll", "tab_exp_wide", "tab_common_double", "tab_abyss_hv", "tab_breach_deli_hv", "tab_ritual_temple_boss"):
            for seg in re.findall(r'"([^"]+)"', by_id[pid]):
                for alt in seg.split("|"):
                    self.assertIsNotNone(re.search(alt, sec_tablet), f"Preset {pid} alt {alt!r} missed manual tablet section")

        for pid in ("ws_high_value_catch", "ws_toxic_clear"):
            for seg in re.findall(r'"([^"]+)"', by_id[pid]):
                for alt in seg.split("|"):
                    self.assertIsNotNone(re.search(alt, sec_waystone), f"Preset {pid} alt {alt!r} missed manual waystone section")

        for grp in ("tablet_prefix", "tablet_suffix"):
            for c in p_payload["chips"][grp]:
                self.assertIsNotNone(re.search(c["token"], sec_tablet), f"Chip {c['id']} token {c['token']!r} missed manual tablet section")
        for c in p_payload["chips"]["waystone_avoid"]:
            self.assertIsNotNone(re.search(c["token"], sec_waystone), f"Chip {c['id']} token {c['token']!r} missed manual waystone section")
        for cid in ("ws_deli", "ws_iiq"):
            tok = next(c["token"] for c in p_payload["chips"]["waystone_pos"] if c["id"] == cid)
            self.assertIsNotNone(re.search(tok, sec_waystone), f"Chip {cid} token {tok!r} missed manual waystone section")


if __name__ == "__main__":
    unittest.main()
