"""SmartFilter 独立红队验收测试套件（单测 + 规则边界 + PySide6 GUI 冒烟）。"""

from __future__ import annotations

import os
import re
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SMART_FILTER_DIR = Path(__file__).resolve().parent
if str(SMART_FILTER_DIR) not in sys.path:
    sys.path.insert(0, str(SMART_FILTER_DIR))

from bundle_codec import (
    BUNDLE_GRANULARITY,
    BundleIndex,
    _serialize_bundle_index,
    decompress_bundle,
    load_bundle_index,
    murmur64a,
    pack_uncompressed_bundle,
    read_virtual_file,
    write_patched_index,
)
from dat64_editor import DAT64_MAGIC, Dat64Table
from filter_generator import aggregate_unique_bases, generate_filter, validate_filter_text
from ggpk_codec import (
    GGPK_BACKUP_FILENAME,
    build_file_record,
    build_pdir_record,
    detect_pdir_hash_func,
    load_bundle_index_from_ggpk,
    murmur2_32,
    murmur3_32,
    read_pdir_record,
    read_root_pdir,
    read_virtual_file_from_ggpk,
)
from label_patcher import (
    BASE_NAME_COL,
    PATH_BASE_EN,
    PATH_BASE_ZH,
    PATH_WORDS_ZH,
    WORDS_EN_COL,
    WORDS_ZH_COL,
    LabelOptions,
    LabelPreviewItem,
    apply_labels,
    build_label_plan,
    format_price_tag,
    resolve_poe2_target,
    restore_backup,
    strip_smart_tag,
)
from models import (
    CurrencyItem,
    FilterConfig,
    GenerationReport,
    MarketSnapshot,
    UniqueBaseGroup,
    UniqueItem,
)


def _split_blocks(filter_text: str) -> list[str]:
    """按 Show/Hide 顶级块切分 .filter 文本以便做顺序与优先级断言。"""
    blocks: list[str] = []
    current: list[str] = []
    for line in filter_text.splitlines():
        if line.startswith(("Show", "Hide")):
            if current:
                blocks.append("\n".join(current))
            current = [line]
        elif current:
            current.append(line)
    if current:
        blocks.append("\n".join(current))
    return blocks


class TestAggregateUniqueBases(unittest.TestCase):
    """验证暗金按 BaseType 聚合定档逻辑与黑名单过滤。"""

    def setUp(self) -> None:
        self.cfg = FilterConfig(
            min_unique_ex=5.0,
            tier1_ex=30.0,
            tier0_div_multiplier=1.0,
            blacklist_bases=["Djinn Barya", "Inscribed Ultimatum", "Trash Base"],
        )
        self.div_ex = 100.0

    def test_single_base_high_tiers(self) -> None:
        uniques = [
            UniqueItem("Headhunter", "Heavy Belt", "accessory", 250.0),
            UniqueItem("Astramentis", "Stellar Amulet", "accessory", 100.0),  # 边界: == 1 Div
            UniqueItem("Valuable Ring", "Breach Ring", "accessory", 30.0),    # 边界: == tier1_ex
            UniqueItem("Decent Boots", "Tasalian Greaves", "armour", 5.0),    # 边界: == min_unique_ex
        ]
        groups = {g.base_type: g for g in aggregate_unique_bases(uniques, self.cfg, self.div_ex)}
        self.assertEqual(groups["Heavy Belt"].tier, "T0")
        self.assertEqual(groups["Stellar Amulet"].tier, "T0")
        self.assertEqual(groups["Breach Ring"].tier, "T1")
        self.assertEqual(groups["Tasalian Greaves"].tier, "T2")
        self.assertFalse(groups["Heavy Belt"].is_multi_base)

    def test_single_base_cheap_hidden(self) -> None:
        uniques = [
            UniqueItem("Vendor Junk", "Iron Ring", "accessory", 4.99),
            UniqueItem("Zero Price", "Crude Bow", "weapon", 0.0),
        ]
        groups = {g.base_type: g for g in aggregate_unique_bases(uniques, self.cfg, self.div_ex)}
        self.assertEqual(groups["Iron Ring"].tier, "HIDE")
        self.assertEqual(groups["Crude Bow"].tier, "HIDE")

    def test_multi_base_valuable_mixed(self) -> None:
        uniques = [
            UniqueItem("Chase Emerald", "Emerald", "jewel", 180.0),
            UniqueItem("Brick Emerald", "Emerald", "jewel", 1.5),
            UniqueItem("Mid Emerald", "Emerald", "jewel", 4.9),
            UniqueItem("Small Jackpot", "Gold Ring", "accessory", 30.0),
            UniqueItem("Brick Ring", "Gold Ring", "accessory", 1.0),
        ]
        groups = {g.base_type: g for g in aggregate_unique_bases(uniques, self.cfg, self.div_ex)}
        self.assertEqual(len(groups), 2)
        g = groups["Emerald"]
        self.assertTrue(g.is_multi_base)
        self.assertTrue(g.has_valuable)
        self.assertTrue(g.has_cheap)
        self.assertEqual(g.tier, "MULTI_VALUABLE")
        self.assertEqual(g.max_price_ex, 180.0)
        self.assertEqual(g.min_price_ex, 1.5)
        # 多基底最高大奖 < 1 Div (100 Ex) 时直接隐藏，避免垃圾盲盒刷屏
        self.assertEqual(groups["Gold Ring"].tier, "HIDE")

    def test_multi_base_all_cheap_hidden(self) -> None:
        uniques = [
            UniqueItem("Cheap A", "Sapphire Ring", "accessory", 2.0),
            UniqueItem("Cheap B", "Sapphire Ring", "accessory", 4.5),
        ]
        groups = aggregate_unique_bases(uniques, self.cfg, self.div_ex)
        self.assertEqual(len(groups), 1)
        self.assertTrue(groups[0].is_multi_base)
        self.assertEqual(groups[0].tier, "HIDE")

    def test_blacklist_excluded_from_groups(self) -> None:
        uniques = [
            UniqueItem("Expensive Barya", "Djinn Barya", "sanctum", 500.0),
            UniqueItem("Expensive Ult", "inscribed ultimatum", "ultimatum", 300.0),  # 大小写边界
            UniqueItem("Real Unique", "Gold Ring", "accessory", 20.0),
        ]
        groups = aggregate_unique_bases(uniques, self.cfg, self.div_ex)
        bases = {g.base_type for g in groups}
        self.assertNotIn("Djinn Barya", bases)
        self.assertNotIn("inscribed ultimatum", bases)
        self.assertIn("Gold Ring", bases)


class TestGenerateFilterRulesAndBoundaries(unittest.TestCase):
    """验证生成规则优先级、边界条件与校验零警告。"""

    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp_dir.cleanup)
        self.cfg = FilterConfig(
            output_dir=self.tmp_dir.name,
            output_filename="test_out.filter",
            use_custom_sounds=False,
        )
        self.snapshot = MarketSnapshot(
            league="Conquerors of Wraeclast",
            fetched_at="2026-12-15 12:00:00",
            divine_price_ex=120.0,
            currencies=[
                CurrencyItem("Divine Orb", "currency", 120.0),
                CurrencyItem("Greater Essence of Speed", "essences", 45.0),
                CurrencyItem("Omen of Whittling", "ritual", 150.0),
                CurrencyItem("Exotic Coinage", "expedition", 10.0),  # 炸坟<30应隐藏
                CurrencyItem("Orb of Transmutation", "currency", 0.05),
            ],
            uniques=[
                UniqueItem("Headhunter", "Heavy Belt", "accessory", 400.0),
                UniqueItem("Cheap Belt", "Heavy Belt", "accessory", 2.0),
                UniqueItem("Trash Unique", "Chain Belt", "accessory", 1.0),
            ],
        )

    def test_top_blacklist_priority(self) -> None:
        text, report = generate_filter(self.cfg, self.snapshot)
        blocks = _split_blocks(text)
        self.assertGreaterEqual(len(blocks), 2)
        self.assertTrue(blocks[0].startswith('Show # 1.1 任务物品'))
        self.assertTrue(blocks[1].startswith('Hide # 1.2 用户强制黑名单'))
        self.assertIn('"Djinn Barya"', blocks[1])
        self.assertIn('"Inscribed Ultimatum"', blocks[1])
        self.assertEqual(report.warnings, [])
        self.assertEqual(validate_filter_text(text, Path(self.tmp_dir.name)), [])

    def test_waystones_priority_and_hide(self) -> None:
        text, _ = generate_filter(self.cfg, self.snapshot)
        blocks = _split_blocks(text)
        ws_indices = [i for i, b in enumerate(blocks) if 'Class "Waystones"' in b]
        self.assertEqual(len(ws_indices), 3)
        b16, b15, bhide = [blocks[i] for i in ws_indices]
        self.assertTrue(b16.startswith("Show") and "WaystoneTier >= 16" in b16)
        self.assertTrue(b15.startswith("Show") and "WaystoneTier >= 15" in b15)
        self.assertTrue(bhide.startswith("Hide") and "WaystoneTier" not in bhide)
        self.assertLess(ws_indices[0], ws_indices[1])
        self.assertLess(ws_indices[1], ws_indices[2])

    def test_uncut_gems_exact_levels(self) -> None:
        text, _ = generate_filter(self.cfg, self.snapshot)
        blocks = _split_blocks(text)

        skill_show = next(b for b in blocks if b.startswith("Show") and 'Class "Uncut Skill Gems"' in b)
        self.assertIn('"Uncut Skill Gem (Level 19)" "Uncut Skill Gem (Level 20)"', skill_show)
        self.assertNotIn("Level 18", skill_show)

        spirit_show = next(b for b in blocks if b.startswith("Show") and 'Class "Uncut Spirit Gems"' in b)
        self.assertIn('"Uncut Spirit Gem (Level 19)" "Uncut Spirit Gem (Level 20)"', spirit_show)
        self.assertNotIn("Level 18", spirit_show)

        support_show = next(b for b in blocks if b.startswith("Show") and 'Class "Uncut Support Gems"' in b)
        self.assertIn('"Uncut Support Gem (Level 5)"', support_show)
        self.assertNotIn("Level 4", support_show)

        for cls_name in ("Uncut Skill Gems", "Uncut Spirit Gems", "Uncut Support Gems"):
            idx_show = next(i for i, b in enumerate(blocks) if b.startswith("Show") and f'Class "{cls_name}"' in b)
            idx_hide = next(i for i, b in enumerate(blocks) if b.startswith("Hide") and f'Class "{cls_name}"' in b)
            self.assertLess(idx_show, idx_hide)

    def test_personal_2h_sword_build_highlight_and_priority(self) -> None:
        text, _ = generate_filter(self.cfg, self.snapshot)
        blocks = _split_blocks(text)
        sword_blocks = [
            (i, b) for i, b in enumerate(blocks)
            if b.startswith("Show") and 'BaseType == ' in b and '"Greatsword"' in b and "武器大师·双手大剑" in b
        ]
        self.assertEqual(len(sword_blocks), 3)  # ilvl >= 82, 81, 79
        ilvls = [re.search(r"ItemLevel >= (\d+)", b).group(1) for _, b in sword_blocks]  # type: ignore[union-attr]
        self.assertEqual(ilvls, ["82", "81", "79"])
        # 仅 82 顶级底子不限阶级且全稀有度显示；81 与 79 仅限高阶金装（屏蔽 81 级鞋子/防具普通白蓝金）
        self.assertIn("Rarity <= Rare", sword_blocks[0][1])
        self.assertNotIn("UnidentifiedItemTier", sword_blocks[0][1])
        self.assertIn("Rarity Rare", sword_blocks[1][1])
        self.assertIn("UnidentifiedItemTier >= 3", sword_blocks[1][1])
        self.assertIn("Rarity Rare", sword_blocks[2][1])
        self.assertIn("UnidentifiedItemTier >= 3", sword_blocks[2][1])
        for _, b in sword_blocks:
            self.assertIn("SetTextColor 0 255 210 255", b)
            self.assertIn("MinimapIcon 1 Green Star", b)

        junk_hide_idx = next(i for i, b in enumerate(blocks) if b.startswith("Hide # 8. 终极垃圾"))
        self.assertLess(max(i for i, _ in sword_blocks), junk_hide_idx)

    def test_empty_snapshot_and_blacklist_overrides_whitelist(self) -> None:
        cfg = FilterConfig(
            output_dir=self.tmp_dir.name,
            output_filename="edge.filter",
            use_custom_sounds=False,
            whitelist_bases=["Divine Orb", "Djinn Barya"],
            blacklist_bases=["Djinn Barya"],
        )
        empty_snap = MarketSnapshot(
            league="Standard",
            fetched_at="2026-12-15 12:00:00",
            divine_price_ex=100.0,
            currencies=[],
            uniques=[],
        )
        text, report = generate_filter(cfg, empty_snap)
        self.assertEqual(report.warnings, [])
        self.assertEqual(validate_filter_text(text, Path(self.tmp_dir.name)), [])
        blocks = _split_blocks(text)
        wl_blocks = [b for b in blocks if "强制白名单" in b]
        self.assertTrue(any('"Divine Orb"' in b for b in wl_blocks))
        self.assertFalse(any('"Djinn Barya"' in b for b in wl_blocks))


def _build_synthetic_dat64(row_len: int, entries: list[dict[int, str]]) -> bytes:
    """构造最小合法 .datc64 字节流（行表 + 8xBB 分隔符 + UTF-16LE 字符串池）。"""
    row_count = len(entries)
    rows_buf = bytearray(row_count * row_len)
    pool = bytearray(b"\x00\x00")
    for r, col_map in enumerate(entries):
        for col_off, text in col_map.items():
            rel_off = len(DAT64_MAGIC) + len(pool)
            pool.extend(text.encode("utf-16-le") + b"\x00\x00")
            struct.pack_into("<Q", rows_buf, r * row_len + col_off, rel_off)
    return struct.pack("<I", row_count) + bytes(rows_buf) + DAT64_MAGIC + bytes(pool)


def _build_fake_poe2_dir(root: Path, vfiles: dict[str, bytes]) -> Path:
    """在临时目录构建最小 PoE2 Bundles2/_.index.bin + base.bundle.bin。"""
    bundles_dir = root / "Bundles2"
    bundles_dir.mkdir(parents=True, exist_ok=True)

    combined = bytearray()
    files_map: dict[int, tuple[int, int, int]] = {}
    file_order: list[int] = []
    for vpath, payload in vfiles.items():
        off = len(combined)
        combined.extend(payload)
        h = murmur64a(vpath.lower().encode("utf-8"))
        files_map[h] = (0, off, len(payload))
        file_order.append(h)

    (bundles_dir / "base.bundle.bin").write_bytes(pack_uncompressed_bundle(bytes(combined)))
    idx = BundleIndex(
        bundles=[("base", len(combined))],
        files=files_map,
        file_order=file_order,
        tail_bytes=b"\x11\x22\x33\x44",
    )
    (bundles_dir / "_.index.bin").write_bytes(pack_uncompressed_bundle(_serialize_bundle_index(idx)))
    return root


def _build_fake_ggpk_dir(
    root: Path,
    vfiles: dict[str, bytes],
    ext_vfiles: dict[str, bytes] | None = None,
    hash_fn=None,
) -> Path:
    """在临时目录构造合法合成 Content.ggpk（含 GGPK 根、PDIR('')、PDIR('Bundles2')、_.index.bin 及 base.bundle.bin）。"""
    root.mkdir(parents=True, exist_ok=True)
    if hash_fn is None:
        hash_fn = lambda s: murmur2_32(s.lower().encode("utf-16-le"), 0)

    bundles: list[tuple[str, int]] = []
    files_map: dict[int, tuple[int, int, int]] = {}
    file_order: list[int] = []

    base_combined = bytearray()
    for vpath, payload in vfiles.items():
        off = len(base_combined)
        base_combined.extend(payload)
        h = murmur64a(vpath.lower().encode("utf-8"))
        files_map[h] = (0, off, len(payload))
        file_order.append(h)
    bundles.append(("base", len(base_combined)))
    base_bundle_raw = pack_uncompressed_bundle(bytes(base_combined))

    if ext_vfiles:
        ext_combined = bytearray()
        for vpath, payload in ext_vfiles.items():
            off = len(ext_combined)
            ext_combined.extend(payload)
            h = murmur64a(vpath.lower().encode("utf-8"))
            files_map[h] = (1, off, len(payload))
            file_order.append(h)
        bundles.append(("EniBundle/eni_patch", len(ext_combined)))
        ext_path = root / "Bundles2" / "EniBundle" / "eni_patch.bundle.bin"
        ext_path.parent.mkdir(parents=True, exist_ok=True)
        ext_path.write_bytes(pack_uncompressed_bundle(bytes(ext_combined)))

    idx = BundleIndex(
        bundles=bundles,
        files=files_map,
        file_order=file_order,
        tail_bytes=b"\xAA\xBB\xCC\xDD",
    )
    index_raw = pack_uncompressed_bundle(_serialize_bundle_index(idx))

    # 拼装 GGPK：偏移 0 为 GGPK 根记录（含 1 个子偏移指向 root PDIR）
    ggpk_header_len = 20  # 8(head) + 4(version) + 8(root_pdir_offset)
    buf = bytearray(ggpk_header_len)

    base_file_off = len(buf)
    buf.extend(build_file_record("base.bundle.bin", base_bundle_raw))

    index_file_off = len(buf)
    buf.extend(build_file_record("_.index.bin", index_raw))

    bundles2_pdir_off = len(buf)
    buf.extend(
        build_pdir_record(
            "Bundles2",
            [
                (hash_fn("base.bundle.bin"), base_file_off),
                (hash_fn("_.index.bin"), index_file_off),
            ],
        )
    )

    root_pdir_off = len(buf)
    buf.extend(build_pdir_record("", [(hash_fn("Bundles2"), bundles2_pdir_off)]))

    struct.pack_into("<I4sIQ", buf, 0, ggpk_header_len, b"GGPK", 3, root_pdir_off)
    (root / "Content.ggpk").write_bytes(bytes(buf))
    return root


class TestBundleCodec(unittest.TestCase):
    """验证 murmur64a、Bundle 编解码与原子增量写回校验。"""

    def test_murmur64a_and_pack_decompress_roundtrip(self) -> None:
        self.assertEqual(murmur64a(b""), murmur64a(b""))
        self.assertNotEqual(murmur64a(b"abc"), murmur64a(b"abd"))
        for n in range(1, 17):
            sample = bytes(range(n))
            self.assertIsInstance(murmur64a(sample), int)

        self.assertEqual(decompress_bundle(pack_uncompressed_bundle(b"")), b"")
        multi_chunk = (b"PoE2SmartFilter!" * ((BUNDLE_GRANULARITY // 16) + 128))
        raw = pack_uncompressed_bundle(multi_chunk)
        self.assertEqual(decompress_bundle(raw), multi_chunk)

    def test_write_patched_index_preserves_existing_and_verifies(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            poe_dir = _build_fake_poe2_dir(
                Path(tmp),
                {
                    "data/a.txt": b"alpha",
                    "data/b.txt": b"bravo",
                },
            )
            idx = load_bundle_index(poe_dir / "Bundles2" / "_.index.bin")
            self.assertEqual(read_virtual_file(poe_dir, idx, "DATA/A.TXT"), b"alpha")

            write_patched_index(
                poe_dir,
                idx,
                "SmartFilterBundle/smart_labels",
                {"data/b.txt": b"bravo-v2", "data/c.txt": b"charlie"},
            )
            patched = load_bundle_index(poe_dir / "Bundles2" / "_.index.bin")
            self.assertEqual(patched.tail_bytes, b"\x11\x22\x33\x44")
            self.assertEqual(read_virtual_file(poe_dir, patched, "data/a.txt"), b"alpha")
            self.assertEqual(read_virtual_file(poe_dir, patched, "data/b.txt"), b"bravo-v2")
            self.assertEqual(read_virtual_file(poe_dir, patched, "data/c.txt"), b"charlie")
            self.assertTrue((poe_dir / "Bundles2" / "SmartFilterBundle" / "smart_labels.bundle.bin").is_file())


class TestDat64Table(unittest.TestCase):
    """验证 .datc64 解析、Append-Only 字符串写回与越界保护。"""

    def test_read_and_append_only_set_string(self) -> None:
        raw = _build_synthetic_dat64(
            64,
            [
                {4: "Headhunter", 48: "猎首"},
                {4: "Trash Ring", 48: "垃圾戒指"},
            ],
        )
        tbl = Dat64Table.from_bytes(raw)
        self.assertEqual(tbl.row_count, 2)
        self.assertEqual(tbl.row_len, 64)
        self.assertEqual(tbl.read_string(0, 4), "Headhunter")
        self.assertEqual(tbl.read_string(0, 48), "猎首")

        tbl.set_string(0, 48, "猎首[4d]")
        reloaded = Dat64Table.from_bytes(tbl.to_bytes())
        self.assertEqual(reloaded.read_string(0, 48), "猎首[4d]")
        self.assertEqual(reloaded.read_string(1, 48), "垃圾戒指")
        self.assertGreater(len(tbl.to_bytes()), len(raw))

        with self.assertRaises(IndexError):
            tbl.read_string(2, 48)
        with self.assertRaises(ValueError):
            tbl.set_string(0, 60, "bad")


class TestLabelPatcher(unittest.TestCase):
    """验证客户端标价预览、通货零覆盖、备份应用与一键还原。"""

    def test_format_and_strip_helpers(self) -> None:
        self.assertEqual(format_price_tag(400.0, 100.0), "4d")
        self.assertEqual(format_price_tag(150.0, 100.0), "1.5d")
        self.assertEqual(format_price_tag(1.0, 100.0), "1e")
        self.assertEqual(strip_smart_tag("猎首[100e]"), "猎首")
        self.assertEqual(strip_smart_tag("巨剑[大剑BD][暗≤2d]"), "巨剑")

    def test_plan_apply_idempotent_and_restore(self) -> None:
        words_bytes = _build_synthetic_dat64(
            64,
            [
                {WORDS_EN_COL: "Headhunter", WORDS_ZH_COL: "猎首[1e]"},
                {WORDS_EN_COL: "Cheap Unique", WORDS_ZH_COL: "垃圾暗金"},
            ],
        )
        base_en_bytes = _build_synthetic_dat64(
            48,
            [
                {BASE_NAME_COL: "Divine Orb"},
                {BASE_NAME_COL: "Greatsword"},
                {BASE_NAME_COL: "Heavy Belt"},
                {BASE_NAME_COL: "Obliterator Bow"},
            ],
        )
        base_zh_bytes = _build_synthetic_dat64(
            48,
            [
                {BASE_NAME_COL: "神圣石[易泥T0]"},
                {BASE_NAME_COL: "巨剑"},
                {BASE_NAME_COL: "重革腰带"},
                {BASE_NAME_COL: "毁灭者之弓"},
            ],
        )

        snapshot = MarketSnapshot(
            league="Conquerors of Wraeclast",
            fetched_at="2026-12-17 12:00:00",
            divine_price_ex=100.0,
            currencies=[CurrencyItem("Divine Orb", "currency", 100.0)],
            uniques=[
                UniqueItem("Headhunter", "Heavy Belt", "accessory", 400.0),
                UniqueItem("Cheap Unique", "Iron Ring", "accessory", 1.0),
            ],
        )

        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            poe_dir = _build_fake_poe2_dir(
                tmp_root / "Game",
                {
                    PATH_WORDS_ZH: words_bytes,
                    PATH_BASE_EN: base_en_bytes,
                    PATH_BASE_ZH: base_zh_bytes,
                },
            )
            backup_dir = tmp_root / "backups"
            opts = LabelOptions(poe_dir=str(poe_dir))
            original_index_bytes = (poe_dir / "Bundles2" / "_.index.bin").read_bytes()

            with patch("label_patcher.is_poe2_running", return_value=True):
                with self.assertRaises(RuntimeError):
                    apply_labels(poe_dir, snapshot, opts, backup_dir)

            with patch("label_patcher.is_poe2_running", return_value=False):
                plan = build_label_plan(poe_dir, snapshot, opts)
                by_en = {item.en_name: item for item in plan}
                self.assertNotIn("Divine Orb", by_en)
                self.assertEqual(by_en["Headhunter"].new_zh, "猎首[4d]")
                self.assertEqual(by_en["Cheap Unique"].new_zh, "垃圾暗金[1e]")
                self.assertEqual(by_en["Greatsword"].new_zh, "巨剑[10e]")
                self.assertEqual(by_en["Heavy Belt"].new_zh, "重革腰带[4d]")
                self.assertEqual(by_en["Obliterator Bow"].new_zh, "毁灭者之弓[15e]")

                modified, _ = apply_labels(poe_dir, snapshot, opts, backup_dir)
                self.assertEqual(modified, 5)
                self.assertEqual((backup_dir / "_.index.bin.bak").read_bytes(), original_index_bytes)

                patched_idx = load_bundle_index(poe_dir / "Bundles2" / "_.index.bin")
                patched_zh = Dat64Table.from_bytes(read_virtual_file(poe_dir, patched_idx, PATH_BASE_ZH))
                self.assertEqual(patched_zh.read_string(0, BASE_NAME_COL), "神圣石[易泥T0]")
                self.assertEqual(patched_zh.read_string(1, BASE_NAME_COL), "巨剑[10e]")

                modified_again, _ = apply_labels(poe_dir, snapshot, opts, backup_dir)
                self.assertEqual(modified_again, 0)

                msg = restore_backup(poe_dir, backup_dir)
                self.assertIn("_.index.bin", msg)
                self.assertEqual((poe_dir / "Bundles2" / "_.index.bin").read_bytes(), original_index_bytes)
                self.assertFalse((poe_dir / "Bundles2" / "SmartFilterBundle").exists())


class TestGgpkCodecAndPatcher(unittest.TestCase):
    """验证官网独立版 Content.ggpk 解析、哈希自动校准、Append-Only 写入与比特级秒级还原。"""

    def test_hash_calibration_and_external_fallback(self) -> None:
        m3_fn = lambda s: murmur3_32(s.lower().encode("utf-16-le"), 0)
        with tempfile.TemporaryDirectory() as tmp:
            poe_dir = _build_fake_ggpk_dir(
                Path(tmp) / "Standalone",
                vfiles={"data/internal.txt": b"in-ggpk"},
                ext_vfiles={"data/external.txt": b"from-eni-disk"},
                hash_fn=m3_fn,
            )
            ggpk_path = poe_dir / "Content.ggpk"

            # 验证多路径自动识别
            self.assertEqual(resolve_poe2_target(ggpk_path), ("ggpk", poe_dir, ggpk_path))
            self.assertEqual(resolve_poe2_target(poe_dir), ("ggpk", poe_dir, ggpk_path))
            self.assertEqual(resolve_poe2_target(Path(tmp)), ("ggpk", poe_dir, ggpk_path))

            # 验证 Murmur3 变体自动校准
            with ggpk_path.open("rb") as f:
                root_pdir = read_root_pdir(f)
                bundles2_pdir = read_pdir_record(f, root_pdir.entries[0].child_offset)
                detected = detect_pdir_hash_func(f, bundles2_pdir)
                self.assertEqual(detected("smart_labels.bundle.bin"), m3_fn("smart_labels.bundle.bin"))

            # 验证 GGPK 内读 + 外部磁盘回退读
            idx = load_bundle_index_from_ggpk(ggpk_path)
            self.assertEqual(read_virtual_file_from_ggpk(ggpk_path, poe_dir, idx, "data/internal.txt"), b"in-ggpk")
            self.assertEqual(read_virtual_file_from_ggpk(ggpk_path, poe_dir, idx, "data/external.txt"), b"from-eni-disk")

    def test_ggpk_plan_apply_verify_and_bit_exact_restore(self) -> None:
        words_bytes = _build_synthetic_dat64(
            64,
            [
                {WORDS_EN_COL: "Headhunter", WORDS_ZH_COL: "猎首[1e]"},
                {WORDS_EN_COL: "Cheap Unique", WORDS_ZH_COL: "垃圾暗金"},
            ],
        )
        base_en_bytes = _build_synthetic_dat64(
            48,
            [
                {BASE_NAME_COL: "Divine Orb"},
                {BASE_NAME_COL: "Greatsword"},
                {BASE_NAME_COL: "Heavy Belt"},
                {BASE_NAME_COL: "Obliterator Bow"},
            ],
        )
        base_zh_bytes = _build_synthetic_dat64(
            48,
            [
                {BASE_NAME_COL: "神圣石[易泥T0]"},
                {BASE_NAME_COL: "巨剑"},
                {BASE_NAME_COL: "重革腰带"},
                {BASE_NAME_COL: "毁灭者之弓"},
            ],
        )
        snapshot = MarketSnapshot(
            league="Conquerors of Wraeclast",
            fetched_at="2026-12-17 12:00:00",
            divine_price_ex=100.0,
            currencies=[CurrencyItem("Divine Orb", "currency", 100.0)],
            uniques=[
                UniqueItem("Headhunter", "Heavy Belt", "accessory", 400.0),
                UniqueItem("Cheap Unique", "Iron Ring", "accessory", 1.0),
            ],
        )

        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            poe_dir = _build_fake_ggpk_dir(
                tmp_root / "PoE2Standalone",
                vfiles={
                    PATH_WORDS_ZH: words_bytes,
                    PATH_BASE_EN: base_en_bytes,
                    PATH_BASE_ZH: base_zh_bytes,
                },
            )
            ggpk_path = poe_dir / "Content.ggpk"
            backup_dir = tmp_root / "backups"
            opts = LabelOptions(poe_dir=str(ggpk_path))
            original_ggpk_bytes = ggpk_path.read_bytes()

            with patch("label_patcher.is_poe2_running", return_value=False):
                # 1. GGPK 模式只读预览
                plan = build_label_plan(ggpk_path, snapshot, opts)
                by_en = {item.en_name: item for item in plan}
                self.assertNotIn("Divine Orb", by_en)
                self.assertEqual(by_en["Headhunter"].new_zh, "猎首[4d]")
                self.assertEqual(by_en["Cheap Unique"].new_zh, "垃圾暗金[1e]")
                self.assertEqual(by_en["Greatsword"].new_zh, "巨剑[10e]")
                self.assertEqual(by_en["Heavy Belt"].new_zh, "重革腰带[4d]")
                self.assertEqual(by_en["Obliterator Bow"].new_zh, "毁灭者之弓[15e]")
                self.assertEqual(ggpk_path.read_bytes(), original_ggpk_bytes)

                # 2. GGPK 模式 Append-Only 写入
                modified, _ = apply_labels(ggpk_path, snapshot, opts, backup_dir)
                self.assertEqual(modified, 5)
                self.assertTrue((backup_dir / GGPK_BACKUP_FILENAME).is_file())
                self.assertGreater(ggpk_path.stat().st_size, len(original_ggpk_bytes))

                # 3. 再次只读验证新暗金/底子名生效且通货名原样保留
                patched_idx = load_bundle_index_from_ggpk(ggpk_path)
                self.assertEqual(patched_idx.tail_bytes, b"\xAA\xBB\xCC\xDD")
                patched_words = Dat64Table.from_bytes(
                    read_virtual_file_from_ggpk(ggpk_path, poe_dir, patched_idx, PATH_WORDS_ZH)
                )
                patched_base = Dat64Table.from_bytes(
                    read_virtual_file_from_ggpk(ggpk_path, poe_dir, patched_idx, PATH_BASE_ZH)
                )
                self.assertEqual(patched_words.read_string(0, WORDS_ZH_COL), "猎首[4d]")
                self.assertEqual(patched_words.read_string(1, WORDS_ZH_COL), "垃圾暗金[1e]")
                self.assertEqual(patched_base.read_string(0, BASE_NAME_COL), "神圣石[易泥T0]")
                self.assertEqual(patched_base.read_string(1, BASE_NAME_COL), "巨剑[10e]")
                self.assertEqual(patched_base.read_string(2, BASE_NAME_COL), "重革腰带[4d]")
                self.assertEqual(patched_base.read_string(3, BASE_NAME_COL), "毁灭者之弓[15e]")

                # 4. 重复写入幂等（无需再次写入）
                modified_again, _ = apply_labels(ggpk_path, snapshot, opts, backup_dir)
                self.assertEqual(modified_again, 0)

                # 5. 秒级还原后与写入前 100% 比特级完全一致
                msg = restore_backup(poe_dir, backup_dir)
                self.assertIn("Content.ggpk", msg)
                self.assertFalse((backup_dir / GGPK_BACKUP_FILENAME).exists())
                self.assertEqual(ggpk_path.read_bytes(), original_ggpk_bytes)


class TestGuiSmoke(unittest.TestCase):
    """PySide6 离屏冒烟测试：初始化、5 个 Tab、模拟报告/标价刷新与搜索过滤。"""

    @classmethod
    def setUpClass(cls) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_window_init_tabs_and_mock_report(self) -> None:
        from gui import SmartFilterWindow

        with tempfile.TemporaryDirectory() as tmp:
            tmp_cfg = FilterConfig(output_dir=tmp, use_custom_sounds=False)
            with (
                patch("gui.FilterConfig.load", return_value=tmp_cfg),
                patch("gui.load_market_cache", return_value=None),
                patch.object(FilterConfig, "save", lambda _self: None),
            ):
                win = SmartFilterWindow()
                self.addCleanup(win.close)

                self.assertEqual(win.tabs.count(), 6)
                tab_titles = [win.tabs.tabText(i) for i in range(6)]
                self.assertEqual(
                    tab_titles,
                    ["核心设置", "流派与底子", "黑白名单", "物价与生成报告", "汉化补丁 (Steam/官网)", "客户端标价"],
                )

                mock_report = GenerationReport(
                    output_path=str(Path(tmp) / "Mock.filter"),
                    league="Conquerors of Wraeclast",
                    divine_price_ex=150.0,
                    fetched_at="2026-12-15 12:30:00",
                    total_rules=42,
                    kept_currencies=[("Divine Orb", "currency", 150.0, "T0")],
                    hidden_currencies=[("Scroll of Wisdom", "currency", 0.01)],
                    kept_unique_groups=[
                        UniqueBaseGroup(
                            base_type="Heavy Belt",
                            items=[
                                UniqueItem("Headhunter", "Heavy Belt", "accessory", 400.0),
                                UniqueItem("Meginord's Girdle", "Heavy Belt", "accessory", 1.0),
                            ],
                            max_price_ex=400.0,
                            min_price_ex=1.0,
                            is_multi_base=True,
                            has_valuable=True,
                            has_cheap=True,
                            tier="MULTI_VALUABLE",
                        )
                    ],
                    hidden_unique_groups=[
                        UniqueBaseGroup(
                            base_type="Iron Ring",
                            items=[UniqueItem("Le Heup", "Iron Ring", "accessory", 1.0)],
                            max_price_ex=1.0,
                            min_price_ex=1.0,
                            is_multi_base=False,
                            has_valuable=False,
                            has_cheap=True,
                            tier="HIDE",
                        )
                    ],
                    warnings=[],
                )

                win.last_report = mock_report
                win._refresh_report_tables()
                self.assertEqual(win.unique_table.rowCount(), 2)
                self.assertEqual(win.currency_table.rowCount(), 2)
                self.assertIn("多基底 1", win.report_summary.text())

                win.search_edit.setText("Heavy")
                self.assertEqual(win.unique_table.rowCount(), 1)
                self.assertEqual(win.currency_table.rowCount(), 0)

    def test_client_labels_tab_smoke(self) -> None:
        from gui import SmartFilterWindow

        with tempfile.TemporaryDirectory() as tmp:
            tmp_cfg = FilterConfig(output_dir=tmp, poe_install_dir=tmp, use_custom_sounds=False)
            with (
                patch("gui.FilterConfig.load", return_value=tmp_cfg),
                patch("gui.load_market_cache", return_value=None),
                patch.object(FilterConfig, "save", lambda _self: None),
            ):
                win = SmartFilterWindow()
                self.addCleanup(win.close)

                self.assertEqual(win.poe_dir_edit.text(), tmp)
                self.assertTrue(win._label_checks["label_uniques"].isChecked())
                self.assertTrue(win._label_checks["label_unique_bases"].isChecked())
                self.assertTrue(win._label_checks["label_hot_bases"].isChecked())

                previews = [
                    LabelPreviewItem("暗金", "Headhunter", "猎首", "猎首[4d]", "4d"),
                    LabelPreviewItem("暗金底子", "Heavy Belt", "重革腰带", "重革腰带[暗≤4d]", "≤4d"),
                    LabelPreviewItem("高价胚子", "Greatsword", "巨剑", "巨剑[大剑BD]", "大剑BD"),
                ]
                win._on_label_worker_succeeded("preview", previews)
                self.assertEqual(win.label_table.rowCount(), 3)
                self.assertEqual(win.label_summary.text(), "共 3 条：暗金 1 / 暗金底子 1 / 高价胚子 1")

                win.label_search_edit.setText("巨剑")
                self.assertEqual(win.label_table.rowCount(), 1)
                self.assertEqual(win.label_table.item(0, 1).text(), "Greatsword")

                with (
                    patch("gui.is_poe2_running", return_value=True),
                    patch("gui.QMessageBox.warning") as mock_warn,
                    patch.object(win, "_start_label_worker") as mock_start,
                ):
                    win._on_apply_labels()
                    mock_warn.assert_called_once()
                    mock_start.assert_not_called()


class TestPriceOverlayAndFilterUpdates(unittest.TestCase):
    """验证低价暗金 Hide、白底子 81/82+ 门槛、石板音效及方案 2 悬浮查价解析。"""

    def test_cheap_uniques_hidden_white_bases_81_and_tablet_sound(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sound_dir = Path(tmp) / "音效"
            sound_dir.mkdir(parents=True, exist_ok=True)
            (sound_dir / "先驱石板.mp3").write_bytes(b"")
            (sound_dir / "传奇先驱石板.mp3").write_bytes(b"")
            cfg = FilterConfig(
                output_dir=tmp,
                output_filename="test_v2.filter",
                base_min_ilvl=79,
                high_base_ilvl=81,
                top_base_ilvl=82,
                use_custom_sounds=True,
            )
            snap = MarketSnapshot(
                league="Conquerors of Wraeclast",
                fetched_at="2026-12-17 21:50:00",
                divine_price_ex=210.0,
                currencies=[],
                uniques=[UniqueItem(name="Headhunter", base_type="Heavy Belt", category="belt", price_ex=70000.0)],
            )
            text, _ = generate_filter(cfg, snap)
            self.assertIn("Hide # 6.5 隐藏低价垃圾暗金", text)
            self.assertNotIn("Show # 7.7c", text)
            self.assertIn("Show # 7.7b 高级热门基底顶级胚子 (ilvl>=82 白/蓝/金不限阶级)", text)
            self.assertIn("Show # 7.9b 高级项链 +3技能胚子 ilvl>=81 (白/蓝/金不限阶级)", text)
            self.assertIn('Show # 4.4 先驱石板 (普通/魔法/稀有)', text)
            self.assertIn('Class "Tablet"', text)
            self.assertIn('音效\\先驱石板.mp3', text)

    def test_overlay_parse_and_lookup_zh_items(self) -> None:
        from price_overlay import ZhEnDict, lookup_item_price, parse_poe2_item_text

        zd = ZhEnDict(
            zh_to_en_uniques={"猎首": "Headhunter", "垃圾腰带": "Trash Belt"},
            zh_to_en_bases={"重革腰带": "Heavy Belt", "神圣石": "Divine Orb", "双手巨剑": "Greatsword"},
            en_to_zh_uniques={"headhunter": "猎首", "trash belt": "垃圾腰带"},
            en_to_zh_bases={"heavy belt": "重革腰带", "divine orb": "神圣石", "greatsword": "双手巨剑"},
        )
        snap = MarketSnapshot(
            league="Conquerors of Wraeclast",
            fetched_at="2026-12-17 21:50:00",
            divine_price_ex=210.0,
            currencies=[CurrencyItem(name="Divine Orb", category="currency", price_ex=210.0)],
            uniques=[
                UniqueItem(name="Headhunter", base_type="Heavy Belt", category="belt", price_ex=73500.0),
                UniqueItem(name="Trash Belt", base_type="Heavy Belt", category="belt", price_ex=1.0),
            ],
        )
        cfg = FilterConfig(min_currency_ex=1.0, min_unique_ex=5.0, high_base_ilvl=81, top_base_ilvl=82)

        # 1) 中文未鉴定多基底暗金
        raw_unid = "物品类别: 腰带\n稀 有 度: 传奇\n重革腰带\n--------\n未鉴定\n物品等级: 82"
        p1 = parse_poe2_item_text(raw_unid, zd)
        self.assertIsNotNone(p1)
        assert p1 is not None
        r1 = lookup_item_price(p1, snap, cfg, zd)
        self.assertIn("多基底", r1.badge)
        self.assertIn("350.00 Div", r1.price_line)
        self.assertTrue(any("猎首" in d for d in r1.details))

        # 2) 中文堆叠通货
        raw_curr = "物品类别: 通货\n稀 有 度: 通货\n神圣石[210e]\n--------\n堆叠数量: 3/20"
        p2 = parse_poe2_item_text(raw_curr, zd)
        assert p2 is not None
        r2 = lookup_item_price(p2, snap, cfg, zd)
        self.assertEqual(r2.badge, "T0 神级")
        self.assertTrue(any("×3" in d for d in r2.details))

        # 3) 中文热门白底子 (79 vs 82)
        raw_base_79 = "物品类别: 双手剑\n稀 有 度: 普通\n双手巨剑\n--------\n物品等级: 79"
        p3 = parse_poe2_item_text(raw_base_79, zd)
        assert p3 is not None
        r3 = lookup_item_price(p3, snap, cfg, zd)
        self.assertIn("低物等 79", r3.badge)

    def test_hide_corrupted_and_twice_corrupted_equipment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snap = MarketSnapshot(
                league="Conquerors of Wraeclast",
                fetched_at="2026-12-19 09:07:00",
                divine_price_ex=210.0,
                currencies=[],
                uniques=[UniqueItem(name="Headhunter", base_type="Heavy Belt", category="belt", price_ex=70000.0)],
            )
            cfg_off = FilterConfig(
                output_dir=tmp,
                output_filename="no_vaal.filter",
                keep_twice_corrupted=False,
                use_custom_sounds=False,
            )
            text_off, _ = generate_filter(cfg_off, snap)
            self.assertNotIn("Show # 7.3 双瓦装备", text_off)
            self.assertIn("Hide # 7.0a 隐藏双瓦非暗金装备", text_off)
            self.assertIn("Hide # 7.0b 隐藏已腐化非暗金装备 (无法做装)", text_off)
            blocks = _split_blocks(text_off)
            idx_hide_2c = next(i for i, b in enumerate(blocks) if b.startswith("Hide # 7.0a"))
            idx_hide_c = next(i for i, b in enumerate(blocks) if b.startswith("Hide # 7.0b"))
            idx_unique = next(i for i, b in enumerate(blocks) if b.startswith("Show # 6. 暗金装备 T0"))
            idx_season = next(i for i, b in enumerate(blocks) if b.startswith("Show # 7.1 "))
            idx_hot82 = next(i for i, b in enumerate(blocks) if b.startswith("Show # 7.7b "))
            # 暗金/引路石/石板/宝石在 7.0 之前不受影响，7.1~7.9 做装底子在 7.0 之后会被屏蔽已腐化装备
            self.assertLess(idx_unique, idx_hide_2c)
            self.assertLess(idx_hide_2c, idx_season)
            self.assertLess(idx_hide_c, idx_hot82)
            self.assertNotIn('"Jewels"', blocks[idx_hide_2c])
            self.assertNotIn('"Jewels"', blocks[idx_hide_c])

            cfg_on = FilterConfig(
                output_dir=tmp,
                output_filename="with_vaal.filter",
                keep_twice_corrupted=True,
                use_custom_sounds=False,
            )
            text_on, _ = generate_filter(cfg_on, snap)
            self.assertIn("Show # 7.3 双瓦装备", text_on)
            self.assertNotIn("Hide # 7.0a", text_on)

    def test_exact_currency_matching_and_rune_threshold_and_t3(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            snap = MarketSnapshot(
                league="Conquerors of Wraeclast",
                fetched_at="2026-12-19 09:22:00",
                divine_price_ex=280.0,
                currencies=[
                    CurrencyItem(name="Mind Rune", category="runes", price_ex=42.0, quantity=13),
                    CurrencyItem(name="Greater Mind Rune", category="runes", price_ex=0.74, quantity=300),
                    CurrencyItem(name="Greater Adept Rune", category="runes", price_ex=2.34, quantity=460),
                    CurrencyItem(name="Greater Iron Rune", category="runes", price_ex=5.69, quantity=17000),
                    CurrencyItem(name="Orb of Alchemy", category="currency", price_ex=1.18, quantity=140000),
                    CurrencyItem(name="Medved's Saga", category="expedition", price_ex=14.7, quantity=950),
                    CurrencyItem(name="Exotic Coinage", category="expedition", price_ex=10.0, quantity=5000),
                ],
                uniques=[],
            )
            cfg = FilterConfig(
                output_dir=tmp,
                output_filename="runes.filter",
                min_currency_ex=1.0,
                min_rune_ex=5.0,
                tier1_ex=30.0,
                use_custom_sounds=False,
            )
            text, _ = generate_filter(cfg, snap)
            blocks = _split_blocks(text)
            # 1) Mind Rune 必须精确匹配，绝不能用子串把 Greater Mind Rune 误升进 T1
            mind_t1 = [b for b in blocks if b.startswith("Show # 3. 实时通货分档 T1") and '"Mind Rune"' in b]
            self.assertEqual(len(mind_t1), 1)
            self.assertIn('BaseType == "Mind Rune"', mind_t1[0])
            # 2) 低价符文 (0.74e 和 2.34e) 与未进 API 的探险神器/碎片都必须进 Hide 3.5，且精确匹配
            hide_35 = [b for b in blocks if b.startswith("Hide # 3.5 ")]
            self.assertEqual(len(hide_35), 1)
            self.assertIn("BaseType ==", hide_35[0])
            self.assertIn('"Greater Mind Rune"', hide_35[0])
            self.assertIn('"Greater Adept Rune"', hide_35[0])
            self.assertIn('"Sun Artifact"', hide_35[0])
            self.assertIn('"Runic Splinter"', hide_35[0])
            # 2b) 探险/结界/远古符文与低级秘术溶剂兜底隐藏在 3.5b，且在所有 Show 3.x 之后
            idx_35b = next(i for i, b in enumerate(blocks) if b.startswith("Hide # 3.5b"))
            self.assertIn('"Warding Rune of "', blocks[idx_35b])
            self.assertIn('"Ancient Rune of "', blocks[idx_35b])
            self.assertIn('"Thaumaturgic Flux"', blocks[idx_35b])
            # 2c) 82+ 顶级白装胚子具备独立纯白高亮规则 7.7a
            white_82 = [b for b in blocks if b.startswith("Show # 7.7a")]
            self.assertEqual(len(white_82), 1)
            self.assertIn("Rarity Normal", white_82[0])
            self.assertIn("ItemLevel >= 82", white_82[0])
            self.assertIn("SetBorderColor 255 255 255 255", white_82[0])
            self.assertIn("PlayEffect White", white_82[0])
            # 3) 高价符文 >= 5 Ex 保留在 T2
            iron_t2 = [b for b in blocks if b.startswith("Show # 3. 实时通货分档 T2") and '"Greater Iron Rune"' in b]
            self.assertEqual(len(iron_t2), 1)
            # 4) 基础小通货 1-5 Ex 保留在低调紧凑 T3 档（无光柱）
            alch_t3 = [b for b in blocks if b.startswith("Show # 3. 实时通货分档 T3") and '"Orb of Alchemy"' in b]
            self.assertEqual(len(alch_t3), 1)
            self.assertIn("SetFontSize 30", alch_t3[0])
            self.assertNotIn("PlayEffect", alch_t3[0])
            # 5) 炸坟高价道具（如 14.7e 梅德维德之传说）不能被 hide_cheap_expedition 误杀，仅隐藏铸币/神器等杂物
            saga_t2 = [b for b in blocks if b.startswith("Show # 3. 实时通货分档 T2") and '"Medved\'s Saga"' in b]
            self.assertEqual(len(saga_t2), 1)
            self.assertIn('"Exotic Coinage"', hide_35[0])


class TestShssPatcher(unittest.TestCase):
    """验证 SHSS 汉化补丁在 Steam 版与官网独立版 Content.ggpk 下的安装、易泥共存与无损还原。"""

    @staticmethod
    def _write_fake_shss_pack(path: Path, entries: dict[str, bytes]) -> None:
        import json, struct, zlib
        from shss_patcher import SHSS_MAGIC

        raw_buf = bytearray()
        meta_entries = []
        for vpath, data in entries.items():
            h = murmur64a(vpath.lower().encode("utf-8"))
            meta_entries.append([h, len(raw_buf), len(data)])
            raw_buf.extend(data)
        meta = {
            "title": "Test SHSS",
            "game_version": "1.0.0c",
            "entry_count": len(meta_entries),
            "raw_size": len(raw_buf),
            "entries": meta_entries,
        }
        meta_bytes = json.dumps(meta).encode("utf-8")
        comp = zlib.compress(bytes(raw_buf))
        path.write_bytes(SHSS_MAGIC + struct.pack("<III", 1, len(meta_entries), len(meta_bytes)) + meta_bytes + comp)

    def test_shss_steam_and_ggpk_install_eni_coexist_and_restore(self) -> None:
        from shss_patcher import apply_shss_patch, restore_shss_patch

        p_a = "data/statdescriptions/stat_descriptions.csd"
        p_b = "data/balance/traditional chinese/baseitemtypes.datc64"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pack_path = root / "test.shss"
            self._write_fake_shss_pack(pack_path, {p_a: b"SHSS_COLORED_STATS_V1", p_b: b"SHSS_BASEITEMTYPES_V1"})

            # 1) Steam 版测试：EniBundle/Localization 含 p_a（普通汉化无变色），EniBundle/Streaming 含 p_b（易泥实时标价）
            #    preserve_eni=True 必须放行 p_a 启用 SHSS 词条变色，同时保留 p_b 保住易泥 [xx e] 标价
            steam_dir = _build_fake_poe2_dir(
                root / "steam",
                {p_a: b"ORIG_STATS", p_b: b"ORIG_BASE"},
            )
            idx = load_bundle_index(steam_dir / "Bundles2" / "_.index.bin")
            from bundle_codec import write_patched_index
            write_patched_index(steam_dir, idx, "EniBundle/Localization/0", {p_a: b"ENI_PLAIN_STATS"})
            idx_after_loc = load_bundle_index(steam_dir / "Bundles2" / "_.index.bin")
            write_patched_index(steam_dir, idx_after_loc, "EniBundle/Streaming/0", {p_b: b"ENI_BASE_PRICES"})
            orig_steam_idx = (steam_dir / "Bundles2" / "_.index.bin").read_bytes()

            bdir_steam = root / "bak_steam"
            with patch("shss_patcher.is_poe2_running", return_value=False):
                mode, cnt, skipped = apply_shss_patch(steam_dir, bdir_steam, preserve_eni=True, pack_path=pack_path)
                self.assertEqual((mode, cnt, skipped), ("steam", 1, 1))
                idx2 = load_bundle_index(steam_dir / "Bundles2" / "_.index.bin")
                self.assertEqual(read_virtual_file(steam_dir, idx2, p_a), b"SHSS_COLORED_STATS_V1")
                self.assertEqual(read_virtual_file(steam_dir, idx2, p_b), b"ENI_BASE_PRICES")

                msg = restore_shss_patch(steam_dir, bdir_steam)
                self.assertIn("_.index.bin", msg)
                self.assertEqual((steam_dir / "Bundles2" / "_.index.bin").read_bytes(), orig_steam_idx)
                self.assertFalse((steam_dir / "Bundles2" / "ShssBundle").exists())

            # 2) 官网独立版 Content.ggpk 测试：纯净客户端全量安装 2 个文件 + 回读验证 + 比特级秒级还原
            ggpk_dir = _build_fake_ggpk_dir(
                root / "ggpk",
                {p_a: b"ORIG_GGPK_STATS", p_b: b"ORIG_GGPK_BASE"},
            )
            ggpk_file = ggpk_dir / "Content.ggpk"
            orig_ggpk_bytes = ggpk_file.read_bytes()
            bdir_ggpk = root / "bak_ggpk"

            with patch("shss_patcher.is_poe2_running", return_value=False):
                mode, cnt, skipped = apply_shss_patch(ggpk_dir, bdir_ggpk, preserve_eni=True, pack_path=pack_path)
                self.assertEqual((mode, cnt, skipped), ("ggpk", 2, 0))
                idx_g = load_bundle_index_from_ggpk(ggpk_file)
                self.assertEqual(read_virtual_file_from_ggpk(ggpk_file, ggpk_dir, idx_g, p_a), b"SHSS_COLORED_STATS_V1")
                self.assertEqual(read_virtual_file_from_ggpk(ggpk_file, ggpk_dir, idx_g, p_b), b"SHSS_BASEITEMTYPES_V1")

                msg_g = restore_shss_patch(ggpk_dir, bdir_ggpk)
                self.assertIn("Content.ggpk", msg_g)
                self.assertEqual(ggpk_file.read_bytes(), orig_ggpk_bytes)

    def test_csd_smart_merge_drops_deleted_and_keeps_new_stats(self) -> None:
        from shss_patcher import _merge_csd_bytes

        cur_csd = (
            "\ufeffno_description level\r\n"
            "description\r\n"
            "\t1 local_gem_level_+\r\n"
            "\t1\r\n"
            '\t\t1|# "{0:+d} to Level of Socketed Gems"\r\n'
            '\tlang "Traditional Chinese"\r\n'
            "\t1\r\n"
            '\t\t1|# "{0:+d}插槽中的宝石等级"\r\n'
            "description\r\n"
            "\t1 enemies_in_presence_are_haunted_for_x_ms\r\n"
            "\t1\r\n"
            '\t\t# "Enemies haunted for {0}ms"\r\n'
            '\tlang "Traditional Chinese"\r\n'
            "\t1\r\n"
            '\t\t# "在场敌人被惊恐 {0} 毫秒"\r\n'
        ).encode("utf-16-le")

        shss_csd = (
            "\ufeffno_description level\r\n"
            "description\r\n"
            "\t1 local_gem_level_+\r\n"
            "\t1\r\n"
            '\t\t1|# "<AT1>{{{0:+d}}} to Level of Socketed Gems"\r\n'
            '\tlang "Traditional Chinese"\r\n'
            "\t1\r\n"
            '\t\t1|# "<AT1>{{{0:+d}}}插槽中的寶石等級"\r\n'
            "description\r\n"
            "\t1 enemies_in_presence_are_haunted\r\n"
            "\t1\r\n"
            '\t\t1|# "Enemies are Haunted"\r\n'
            '\tlang "Traditional Chinese"\r\n'
            "\t1\r\n"
            '\t\t1|# "敵人很驚恐"\r\n'
        ).encode("utf-16-le")

        merged = _merge_csd_bytes(cur_csd, shss_csd).decode("utf-16-le")
        self.assertIn("<AT1>{{{0:+d}}}插槽中的寶石等級", merged)
        self.assertIn("enemies_in_presence_are_haunted_for_x_ms", merged)
        self.assertNotIn("1 enemies_in_presence_are_haunted\r\n", merged)


if __name__ == "__main__":
    unittest.main(verbosity=2)
