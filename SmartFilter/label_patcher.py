"""PoE2 1.0 客户端暗金与高价底子标价引擎（增量保留易泥通货标价）。"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from base_catalog import HOT_CRAFTING_BASES
from bundle_codec import (
    BundleIndex,
    load_bundle_index,
    read_virtual_file,
    write_patched_index,
)
from dat64_editor import Dat64Table
from ggpk_codec import (
    load_bundle_index_from_ggpk,
    read_virtual_file_from_ggpk,
    restore_ggpk_backup,
    write_patched_ggpk,
)
from models import MarketSnapshot

PATH_BASE_EN = "data/balance/baseitemtypes.datc64"
PATH_BASE_ZH = "data/balance/traditional chinese/baseitemtypes.datc64"
PATH_WORDS_ZH = "data/balance/traditional chinese/words.datc64"
SMART_BUNDLE_REL_NAME = "SmartFilterBundle/smart_labels"
SMART_GGPK_BUNDLE_NAME = "smart_labels"

BASE_NAME_COL = 32
WORDS_EN_COL = 4
WORDS_ZH_COL = 48

_HOT_BASE_PRICE_EX: dict[str, float] = {
    "greatsword": 10.0,
    "ancestral sword": 50.0,
    "regalia longsword": 50.0,
    "ornate longsword": 60.0,
    "tyrant blade": 25.0,
    "flamberge": 25.0,
    "khanda": 23.0,
    "balanced longsword": 20.0,
    "holy longsword": 10.0,
    "gemini bow": 20.0,
    "gemini crossbow": 15.0,
}

_TWO_HAND_SWORD_BASES: set[str] = {
    "greatsword",
    "ancestral sword",
    "regalia longsword",
    "ornate longsword",
    "tyrant blade",
    "flamberge",
    "khanda",
    "balanced longsword",
    "holy longsword",
}

_SMART_TAG_SUFFIX_RE = re.compile(r"(?:\s*\[[^\]]*\])+$")
_POE2_EXES = ("pathofexilesteam.exe", "pathofexile.exe")


@dataclass
class LabelOptions:
    """客户端暗金+底子标价选项。"""

    poe_dir: str = r"E:\SteamLibrary\steamapps\common\Path of Exile 2"
    label_uniques: bool = True
    label_unique_bases: bool = True
    label_hot_bases: bool = True


@dataclass
class LabelPreviewItem:
    """单条标价预览记录。"""

    category: str  # "暗金" / "暗金底子" / "高价胚子"
    en_name: str
    old_zh: str
    new_zh: str
    price_hint: str


def is_poe2_running() -> bool:
    """通过 tasklist 检查 PathOfExileSteam.exe / PathOfExile.exe 是否正在运行。"""
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=creationflags,
        )
    except Exception:
        return False

    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        first_col = line.split(",", 1)[0].strip().strip('"').lower()
        if first_col in _POE2_EXES:
            return True
    return False


def format_price_tag(price_ex: float, divine_ex: float) -> str:
    """将 Exalted 估价格式化为极简标签（如 242d / 1.5d / 35e / 1e / 0.5e）。"""
    div_rate = divine_ex if divine_ex > 0 else 100.0
    if price_ex >= div_rate:
        d_val = price_ex / div_rate
        if d_val >= 10 or abs(d_val - round(d_val)) < 0.05:
            return f"{round(d_val)}d"
        return f"{d_val:.1f}d"

    if price_ex <= 0:
        return "0e"
    if price_ex < 1.0:
        rounded = round(price_ex, 1)
        if rounded <= 0:
            return "0.1e"
        if abs(rounded - round(rounded)) < 0.05:
            return f"{round(rounded)}e"
        return f"{rounded:.1f}e"
    if price_ex >= 10 or abs(price_ex - round(price_ex)) < 0.05:
        return f"{round(price_ex)}e"
    return f"{price_ex:.1f}e"


def strip_smart_tag(zh: str) -> str:
    """剥离末尾已有的 [...] 标价后缀（仅用于暗金与装备底子行，绝不用于通货行）。"""
    return _SMART_TAG_SUFFIX_RE.sub("", zh).strip()


def _is_valid_steam_index(p: Path) -> bool:
    """判断是否为有效的 Steam _.index.bin（排除空文件/占位文件，真实索引至少数 MB）。"""
    try:
        return p.is_file() and p.stat().st_size >= 1024 * 100
    except OSError:
        return False


def resolve_poe2_target(user_path: Path) -> tuple[str, Path, Path]:
    """智能识别 PoE2 客户端类型与目标路径，返回 ('steam'|'ggpk', poe_dir, target_file)。"""
    p = Path(str(user_path).strip().strip('"'))

    # 1. 若用户直接选中了文件，按文件类型精确识别
    if p.is_file():
        low = p.name.lower()
        if low == "_.index.bin":
            return "steam", p.parent.parent, p
        if low == "content.ggpk":
            return "ggpk", p.parent, p

    # 2. 目录模式下：若目录内存在有效 Steam 索引（>=100KB），优先 Steam；否则优先 Content.ggpk
    direct_idx = p / "_.index.bin"
    if _is_valid_steam_index(direct_idx):
        return "steam", p.parent, direct_idx
    std_idx = p / "Bundles2" / "_.index.bin"
    if _is_valid_steam_index(std_idx):
        return "steam", p, std_idx
    direct_ggpk = p / "Content.ggpk"
    if direct_ggpk.is_file():
        return "ggpk", p, direct_ggpk

    # 兼容测试或极小合成索引（无 Content.ggpk 时允许任意非空 _.index.bin）
    if direct_idx.is_file() and direct_idx.stat().st_size >= 60:
        return "steam", p.parent, direct_idx
    if std_idx.is_file() and std_idx.stat().st_size >= 60:
        return "steam", p, std_idx

    if p.is_dir():
        for pat in ("*/Bundles2/_.index.bin", "*/*/Bundles2/_.index.bin"):
            for hit in p.glob(pat):
                if _is_valid_steam_index(hit):
                    return "steam", hit.parent.parent, hit
        for pat in ("*/Content.ggpk", "*/*/Content.ggpk"):
            for hit in p.glob(pat):
                if hit.is_file():
                    return "ggpk", hit.parent, hit

    raise FileNotFoundError(
        f"未找到 PoE2 索引文件 ({std_idx}) 或官网版 Content.ggpk ({direct_ggpk})\n"
        "提示：请点击【直接选 _.index.bin / Content.ggpk】按钮，直接选中客户端核心文件！"
    )


def resolve_poe2_root_and_index(user_path: Path) -> tuple[Path, Path]:
    """兼容旧接口：解析游戏根目录与目标索引/GGPK 路径。"""
    _mode, poe_dir, target_path = resolve_poe2_target(user_path)
    return poe_dir, target_path


def _compute_plan(
    poe_dir: Path,
    snapshot: MarketSnapshot,
    options: LabelOptions,
) -> tuple[
    str,
    Path,
    Path,
    BundleIndex,
    Dat64Table,
    Dat64Table,
    list[tuple[int, str]],
    list[tuple[int, str]],
    list[LabelPreviewItem],
]:
    """加载索引与目标表并计算所有待修改行（纯只读，自动适配 Steam / GGPK）。"""
    mode, resolved_dir, target_path = resolve_poe2_target(Path(poe_dir))

    if mode == "ggpk":
        idx = load_bundle_index_from_ggpk(target_path)
        read_vf = lambda vpath: read_virtual_file_from_ggpk(target_path, resolved_dir, idx, vpath)
    else:
        idx = load_bundle_index(target_path)
        read_vf = lambda vpath: read_virtual_file(resolved_dir, idx, vpath)

    words_tbl = Dat64Table.from_bytes(read_vf(PATH_WORDS_ZH))
    base_en_tbl = Dat64Table.from_bytes(read_vf(PATH_BASE_EN))
    base_zh_tbl = Dat64Table.from_bytes(read_vf(PATH_BASE_ZH))

    # 1. 构建市集查找表
    unique_price_by_en: dict[str, float] = {}
    base_max_unique_ex: dict[str, float] = {}
    for u in snapshot.uniques:
        u_en = u.name.strip().lower()
        if u_en:
            prev = unique_price_by_en.get(u_en)
            if prev is None or u.price_ex > prev:
                unique_price_by_en[u_en] = u.price_ex

        b_en = u.base_type.strip().lower()
        if b_en and u.price_ex >= 5.0:
            prev_b = base_max_unique_ex.get(b_en, 0.0)
            if u.price_ex > prev_b:
                base_max_unique_ex[b_en] = u.price_ex

    # 严格跳过所有通货/碎片/符文/精华/预兆，100% 保留易泥标注
    currency_en_set: set[str] = {
        c.name.strip().lower() for c in snapshot.currencies if c.name.strip()
    }
    hot_bases_set: set[str] = {b.strip().lower() for b in HOT_CRAFTING_BASES}

    words_patches: list[tuple[int, str]] = []
    base_patches: list[tuple[int, str]] = []
    previews: list[LabelPreviewItem] = []

    # 2. 全部暗金（Words.datc64）
    if options.label_uniques:
        for row in range(words_tbl.row_count):
            en = words_tbl.read_string(row, WORDS_EN_COL).strip()
            if not en:
                continue
            price_ex = unique_price_by_en.get(en.lower())
            if price_ex is None:
                continue
            zh = words_tbl.read_string(row, WORDS_ZH_COL).strip()
            if not zh:
                continue
            tag = format_price_tag(price_ex, snapshot.divine_price_ex)
            clean_zh = strip_smart_tag(zh)
            new_zh = f"{clean_zh}[{tag}]"
            words_patches.append((row, new_zh))
            previews.append(
                LabelPreviewItem(
                    category="暗金",
                    en_name=en,
                    old_zh=zh,
                    new_zh=new_zh,
                    price_hint=tag,
                )
            )

    # 3. 暗金底子 & 高价热门胚子（BaseItemTypes.datc64）
    if options.label_unique_bases or options.label_hot_bases:
        row_count = min(base_en_tbl.row_count, base_zh_tbl.row_count)
        for row in range(row_count):
            en = base_en_tbl.read_string(row, BASE_NAME_COL).strip()
            if not en:
                continue
            en_key = en.lower()
            if en_key in currency_en_set:
                continue

            zh = base_zh_tbl.read_string(row, BASE_NAME_COL).strip()
            if not zh:
                continue

            is_hot = options.label_hot_bases and (en_key in hot_bases_set)
            max_u_ex = base_max_unique_ex.get(en_key, 0.0)
            has_u = options.label_unique_bases and (max_u_ex >= 5.0)
            if not is_hot and not has_u:
                continue

            # 严格采用易刷/易泥同款纯 [数字e/d] 格式（不含中文/≤/|，确保查价器正则可直接剥离）
            hot_ex = _HOT_BASE_PRICE_EX.get(en_key, 15.0) if is_hot else 0.0
            eff_ex = max(max_u_ex if has_u else 0.0, hot_ex)
            tag = format_price_tag(eff_ex, snapshot.divine_price_ex)

            clean_zh = strip_smart_tag(zh)
            new_zh = f"{clean_zh}[{tag}]"
            category = "高价胚子" if (is_hot and not has_u) else "暗金底子"
            price_hint = f"暗金最高 {tag}" if has_u else f"热门胚子参考 {tag}"

            base_patches.append((row, new_zh))
            previews.append(
                LabelPreviewItem(
                    category=category,
                    en_name=en,
                    old_zh=zh,
                    new_zh=new_zh,
                    price_hint=price_hint,
                )
            )

    return (
        mode,
        resolved_dir,
        target_path,
        idx,
        words_tbl,
        base_zh_tbl,
        words_patches,
        base_patches,
        previews,
    )


def build_label_plan(
    poe_dir: Path,
    snapshot: MarketSnapshot,
    options: LabelOptions,
) -> list[LabelPreviewItem]:
    """纯只读计算本次将修改的所有客户端标价预览清单。"""
    _mode, _dir, _tgt, _idx, _w, _b, _wp, _bp, previews = _compute_plan(
        Path(poe_dir), snapshot, options
    )
    return previews


def apply_labels(
    poe_dir: Path,
    snapshot: MarketSnapshot,
    options: LabelOptions,
    backup_dir: Path,
    progress: Callable[[str], None] | None = None,
) -> tuple[int, list[LabelPreviewItem]]:
    """自动备份后将暗金与底子标价增量写入客户端（支持 Steam 与 GGPK 双模式）。"""
    if is_poe2_running():
        raise RuntimeError(
            "检测到流放之路2正在运行，请先关闭游戏再应用客户端标价！"
        )

    backup_dir = Path(backup_dir)
    mode, resolved_dir, target_path = resolve_poe2_target(Path(poe_dir))

    def _emit(msg: str) -> None:
        if progress is not None:
            progress(msg)

    # 1. Steam 模式首次写入前备份原始 _.index.bin（GGPK 模式在 write_patched_ggpk 内记录秒级元数据）
    backup_dir.mkdir(parents=True, exist_ok=True)
    if mode == "steam":
        backup_path = backup_dir / "_.index.bin.bak"
        if not backup_path.exists():
            _emit("正在备份原始 _.index.bin ...")
            shutil.copy2(target_path, backup_path)

    # 2. 读取当前表并计算增量补丁
    _emit(f"正在读取客户端数据表并计算标价清单（{'官网 GGPK 版' if mode == 'ggpk' else 'Steam 版'}）...")
    (
        _mode,
        _dir,
        _tgt,
        idx,
        words_tbl,
        base_zh_tbl,
        words_patches,
        base_patches,
        previews,
    ) = _compute_plan(target_path, snapshot, options)

    modified_count = 0
    file_payloads: dict[str, bytes] = {}

    if words_patches:
        words_changed = 0
        for row, new_zh in words_patches:
            if words_tbl.read_string(row, WORDS_ZH_COL) != new_zh:
                words_tbl.set_string(row, WORDS_ZH_COL, new_zh)
                words_changed += 1
        if words_changed:
            file_payloads[PATH_WORDS_ZH] = words_tbl.to_bytes()
            modified_count += words_changed

    if base_patches:
        base_changed = 0
        for row, new_zh in base_patches:
            if base_zh_tbl.read_string(row, BASE_NAME_COL) != new_zh:
                base_zh_tbl.set_string(row, BASE_NAME_COL, new_zh)
                base_changed += 1
        if base_changed:
            file_payloads[PATH_BASE_ZH] = base_zh_tbl.to_bytes()
            modified_count += base_changed

    if not file_payloads:
        _emit("所有标价已是最新，无需写入。")
        return 0, previews

    # 始终同时打包两张表，防止仅更新其中一张时覆盖掉 smart_labels.bundle.bin 中另一张表的数据
    file_payloads.setdefault(PATH_WORDS_ZH, words_tbl.to_bytes())
    file_payloads.setdefault(PATH_BASE_ZH, base_zh_tbl.to_bytes())

    # 3. 写入并回读校验
    _emit(f"正在写入 {modified_count} 条标价并执行回读校验 ...")
    if mode == "ggpk":
        write_patched_ggpk(
            target_path,
            idx,
            SMART_GGPK_BUNDLE_NAME,
            file_payloads,
            backup_dir,
        )
    else:
        write_patched_index(resolved_dir, idx, SMART_BUNDLE_REL_NAME, file_payloads)

    _emit(f"客户端标价应用完成，共更新 {modified_count} 条记录。")
    return modified_count, previews


def restore_backup(poe_dir: Path, backup_dir: Path) -> str:
    """自动按 Steam / GGPK 模式无损还原客户端标价备份。"""
    if is_poe2_running():
        raise RuntimeError(
            "检测到流放之路2正在运行，请先关闭游戏再恢复备份！"
        )

    mode, _resolved_dir, target_path = resolve_poe2_target(Path(poe_dir))
    if mode == "ggpk":
        return restore_ggpk_backup(target_path, Path(backup_dir))

    bundles_root = target_path.parent
    backup_path = Path(backup_dir) / "_.index.bin.bak"
    if not backup_path.is_file():
        raise FileNotFoundError(f"未找到索引备份文件: {backup_path}")

    tmp_index = bundles_root / "_.index.bin.tmp"

    shutil.copy2(backup_path, tmp_index)
    os.replace(tmp_index, target_path)

    smart_bundle_dir = bundles_root / "SmartFilterBundle"
    if smart_bundle_dir.exists():
        shutil.rmtree(smart_bundle_dir)

    return f"已成功恢复 _.index.bin 并清理 {smart_bundle_dir.name}。"
