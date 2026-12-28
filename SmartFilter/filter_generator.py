"""PoE2 1.0 动态 .filter 生成与校验引擎。"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Iterable

from base_catalog import (
    BUILD_PACKS,
    CHANCE_BASES,
    CHEAP_UNLISTED_RUNE_BASES,
    EXACT_ITEM_SOUND_MAP,
    EXPEDITION_CURRENCIES,
    HOT_CRAFTING_BASES,
    SEASON_10_FALLBACK_GROUPS,
    SEASON_SPECIAL_BASES,
    resolve_sound_action,
)
from models import (
    APP_DIR,
    CurrencyItem,
    FilterConfig,
    GenerationReport,
    MarketSnapshot,
    UniqueBaseGroup,
    UniqueItem,
)

_T0_WHITELIST_FALLBACK = {"Mirror of Kalandra", "Divine Orb", "Perfect Jeweller's Orb"}
_UNCUT_PREFIXES = ("Uncut Skill Gem", "Uncut Spirit Gem", "Uncut Support Gem")
_KNOWN_INVALID_API_BASES = {
    "Rune of Acrobatics",
    "Ancient Rune of Mechanism",
    "Ancient Rune of Extraction",
    "Ancient Rune of Blades",
}


def _normalize_base_type(name: str) -> str:
    """将第三方物价站中的旧版/别名底子名规整为 PoE2 1.0 客户端真实 BaseType。"""
    s = name.strip()
    if s == "Precursor Tablet":
        return "Tablet"
    if s.endswith(" Precursor Tablet"):
        return s[: -len(" Precursor Tablet")] + " Tablet"
    return s


def _load_reference_valid_bases(output_dir: Path, exclude_filename: str) -> set[str]:
    """扫描同目录下最新版本的参考过滤器（排除过时旧赛季文件），提取客户端已验证的 BaseType 集合。"""
    valid: set[str] = set()
    if not output_dir.is_dir():
        return valid
    candidates = [
        p for p in output_dir.glob("*.filter")
        if p.name != exclude_filename and not p.name.startswith("SmartFilter")
    ]
    if not candidates:
        return valid
    # 仅使用与最新参考过滤器修改时间相近（7天内）的当前版本过滤器，避免混入旧版本(如0.5)废弃底子
    newest_mtime = max(p.stat().st_mtime for p in candidates)
    recent_files = [p for p in candidates if newest_mtime - p.stat().st_mtime <= 7 * 86400]
    for p in recent_files:
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for line in re.findall(r"BaseType\s+.*", txt):
            valid.update(re.findall(r'"([^"]+)"', line))
    return valid
def _load_client_valid_bases() -> set[str]:
    """读取从客户端 baseitemtypes.datc64 导出的精确英文底子名，用于安全启用 BaseType ==。"""
    dict_path = APP_DIR / "cache" / "zh_en_dict.json"
    if not dict_path.is_file():
        return set()
    try:
        data = json.loads(dict_path.read_text(encoding="utf-8"))
        return {str(v) for v in data.get("bases", {}).values() if v}
    except Exception:
        return set()


def _split_exact_basetypes(names: list[str], client_valid: set[str]) -> list[tuple[str, list[str]]]:
    """优先使用 BaseType == 精确匹配，消除如 Mind Rune 误匹配 Greater Mind Rune 的子串冲突。"""
    if not client_valid:
        return [("==", names)]
    exact = [n for n in names if n in client_valid]
    fuzzy = [n for n in names if n not in client_valid]
    out: list[tuple[str, list[str]]] = []
    if exact:
        out.append(("==", exact))
    if fuzzy:
        out.append(("", fuzzy))
    return out


_JUNK_FALLBACK_CLASSES = [
    "Amulets", "Rings", "Belts", "Gloves", "Boots", "Helmets", "Body Armours",
    "Quivers", "Claws", "Daggers", "Wands", "One Hand Axes", "One Hand Maces",
    "One Hand Swords", "Sceptres", "Staves", "Bows", "Two Hand Axes",
    "Two Hand Maces", "Two Hand Swords", "Tower Shields", "Crest Shields",
    "Targes", "Spears", "Flails", "Quarterstaves", "Crossbows", "Traps",
    "Foci", "Bucklers", "Talismans", "Flasks", "Charms",
    "Relics",
]


def _quote_list(items: Iterable[str]) -> str:
    seen: set[str] = set()
    parts: list[str] = []
    for raw in items:
        s = raw.strip()
        if s and s not in seen:
            seen.add(s)
            parts.append(f'"{s.replace(chr(34), "")}"')
    return " ".join(parts)


def _block(action: str, comment: str, body: list[str]) -> str:
    lines = [f"{action} # {comment}"]
    lines.extend(f"    {line}" for line in body if line)
    return "\n".join(lines)


def _is_uncut_gem(name: str) -> bool:
    return name.startswith(_UNCUT_PREFIXES)


def _pick_currency_sound(category: str, tier: str) -> tuple[str, int]:
    cat = category.lower()
    if "omen" in cat or "ritual" in cat:
        return ("omen_t0" if tier == "T0" else ("omen_high" if tier == "T1" else "omen")), (1 if tier == "T0" else 2)
    if "essence" in cat:
        return ("essence_high" if tier in ("T0", "T1") else "essence"), 2
    if "rune" in cat:
        return ("rune_high" if tier in ("T0", "T1") else "rune"), 2
    if "soul" in cat or "ultimatum" in cat:
        return ("soul_core_high" if tier in ("T0", "T1") else "soul_core"), 2
    if "delirium" in cat:
        return ("delirium_t0" if tier == "T0" else ("delirium_high" if tier == "T1" else "delirium")), 2
    if "vault" in cat:
        return "vaultkey", 1
    if "idol" in cat:
        return ("idol_t0" if tier == "T0" else ("idol_high" if tier == "T1" else "idol")), 2
    if "lineage" in cat:
        return ("lineage_t0" if tier == "T0" else ("lineage_high" if tier == "T1" else "lineage")), 2
    if "verisium" in cat:
        return ("verisium_high" if tier in ("T0", "T1") else "verisium"), 2
    if "incursion" in cat or "vaal" in cat:
        return ("temple_t0" if tier == "T0" else ("temple_high" if tier == "T1" else "temple")), 2
    if "abyss" in cat:
        return ("bone_t0" if tier == "T0" else ("bone_high" if tier == "T1" else "bone")), 2
    if "expedition" in cat:
        return "logbook", 2
    if "catalyst" in cat:
        return ("catalyst_high" if tier in ("T0", "T1") else "catalyst"), 2
    if any(k in cat for k in ("splinter", "fragment", "breach", "boss")):
        return "splinter", 3
    if "tablet" in cat:
        return "tablet", 2
    if tier == "T0":
        return "t0_jackpot", 1
    if tier == "T1":
        return "misc_t1", 2
    return "misc_currency", 3


def aggregate_unique_bases(
    uniques: list[UniqueItem],
    config: FilterConfig,
    divine_price_ex: float,
) -> list[UniqueBaseGroup]:
    """按 base_type 聚合暗金并定档，保留多基底高潜力暗金。"""
    blacklist_lower = {b.strip().lower() for b in config.blacklist_bases if b.strip()}
    grouped: dict[str, list[UniqueItem]] = defaultdict(list)
    for item in uniques:
        base = _normalize_base_type(item.base_type)
        if not base or base in _KNOWN_INVALID_API_BASES or base.lower() in blacklist_lower:
            continue
        grouped[base].append(item)

    t0_threshold = divine_price_ex * config.tier0_div_multiplier
    groups: list[UniqueBaseGroup] = []
    for base, items in grouped.items():
        prices = [max(0.0, float(u.price_ex)) for u in items]
        max_p, min_p = max(prices), min(prices)
        is_multi = len(items) > 1
        has_val = max_p >= config.min_unique_ex
        has_cheap = min_p < config.min_unique_ex

        if not has_val:
            tier = "HIDE"
        elif is_multi and has_cheap:
            # 多基底盲盒暗金（同底含垃圾与高价）：仅大奖 >= 1 Div (t0_threshold) 才保留，低价盲盒直接隐藏
            tier = "MULTI_VALUABLE" if max_p >= t0_threshold else "HIDE"
        elif max_p >= t0_threshold:
            tier = "T0"
        elif max_p >= config.tier1_ex:
            tier = "T1"
        else:
            tier = "T2"

        groups.append(
            UniqueBaseGroup(
                base_type=base,
                items=sorted(items, key=lambda x: x.price_ex, reverse=True),
                max_price_ex=max_p,
                min_price_ex=min_p,
                is_multi_base=is_multi,
                has_valuable=has_val,
                has_cheap=has_cheap,
                tier=tier,
            )
        )
    groups.sort(key=lambda g: (g.max_price_ex, g.base_type), reverse=True)
    return groups


def _style_lines(tier: str, sound_line: str) -> list[str]:
    """宝石流光爽感配色：饱满 jewel-tone 高辨识底色 + 锐利文字与同系亮框 + 紧凑字号，一眼想捡又不肿。"""
    if tier == "T0":
        return [
            "SetTextColor 225 18 18 255",
            "SetBackgroundColor 255 252 244 252",
            "SetBorderColor 245 28 28 255",
            "SetFontSize 43",
            "MinimapIcon 0 Red Star",
            "PlayEffect Red",
            sound_line,
            "DisableDropSound",
        ]
    if tier == "T1":
        return [
            "SetTextColor 255 255 255 255",
            "SetBackgroundColor 204 34 42 246",
            "SetBorderColor 255 214 78 255",
            "SetFontSize 38",
            "MinimapIcon 1 Orange Circle",
            "PlayEffect Orange",
            sound_line,
            "DisableDropSound",
        ]
    if tier == "T2":
        return [
            "SetTextColor 22 15 8 255",
            "SetBackgroundColor 238 184 68 242",
            "SetBorderColor 255 240 172 255",
            "SetFontSize 34",
            "MinimapIcon 2 Yellow Circle",
            "PlayEffect Yellow Temp",
            sound_line,
            "DisableDropSound",
        ]
    # T3 小通货低调档（1–5 Ex 基础通货，无光柱不吵眼，保留语音提醒）
    return [
        "SetTextColor 245 218 142 255",
        "SetBackgroundColor 34 28 18 220",
        "SetBorderColor 195 160 88 215",
        "SetFontSize 30",
        sound_line,
        "DisableDropSound",
    ]


def _append_build_pack_rules(blocks: list[str], config: FilterConfig) -> None:
    """生成第 7 段：高价值胚子、专属 BD 与热门流派底子规则。"""
    if not config.keep_twice_corrupted:
        # 保留暗金（第 6 节）、引路石/石板/宝石（第 4-5 节）与珠宝（不含在 _JUNK_FALLBACK_CLASSES 内），
        # 隐藏无法做装的双瓦/已腐化非暗金装备。
        equip_classes = _quote_list(_JUNK_FALLBACK_CLASSES)
        blocks.append(_block("Hide", "7.0a 隐藏双瓦非暗金装备", [
            "Rarity <= Rare",
            "TwiceCorrupted True",
            f"Class {equip_classes}",
            "DisableDropSound",
        ]))
        blocks.append(_block("Hide", "7.0b 隐藏已腐化非暗金装备 (无法做装)", [
            "Rarity <= Rare",
            "Corrupted True",
            f"Class {equip_classes}",
            "DisableDropSound",
        ]))
    blocks.append(_block("Hide", "7.0c 隐藏非暗金弩类与特拉珊火炮", [
        "Rarity <= Rare",
        'Class "Crossbows"',
        "DisableDropSound",
    ]))
    blocks.append(_block("Hide", "7.0d 隐藏非暗金特拉珊火炮", [
        "Rarity <= Rare",
        'BaseType == "Trarthan Cannon"',
        "DisableDropSound",
    ]))
    if SEASON_SPECIAL_BASES:
        blocks.append(_block("Show", "7.1 赛季特殊饰品底子", [
            f"BaseType == {_quote_list(SEASON_SPECIAL_BASES)}",
            "SetTextColor 255 255 255 255",
            "SetBackgroundColor 128 42 192 244",
            "SetBorderColor 232 178 255 255",
            "SetFontSize 37",
            "MinimapIcon 1 Pink Diamond",
            "PlayEffect Pink",
            resolve_sound_action("season_base", config, 2, 300),
            "DisableDropSound",
        ]))
    if config.keep_chance_bases and CHANCE_BASES:
        blocks.append(_block("Show", "7.2 机会石白色底子", [
            "Rarity Normal",
            f"BaseType == {_quote_list(CHANCE_BASES)}",
            "SetTextColor 255 255 255 255",
            "SetBackgroundColor 32 118 178 238",
            "SetBorderColor 182 234 255 255",
            "SetFontSize 34",
            "MinimapIcon 2 Blue Diamond",
            resolve_sound_action("chance", config, 3, 250),
            "DisableDropSound",
        ]))
    if config.keep_twice_corrupted:
        blocks.append(_block("Show", "7.3 双瓦装备", [
            "TwiceCorrupted True",
            "SetTextColor 255 248 248 255",
            "SetBackgroundColor 188 22 52 246",
            "SetBorderColor 255 186 118 255",
            "SetFontSize 38",
            "MinimapIcon 1 Red Kite",
            "PlayEffect Red",
            resolve_sound_action("double_corrupt", config, 2, 300),
            "DisableDropSound",
        ]))
    enabled = [k for k in config.enabled_build_packs if k in BUILD_PACKS]
    hot_jewellery_bases = [
        "Gold Amulet", "Solar Amulet", "Stellar Amulet", "Pearlescent Amulet", "Lunar Amulet",
        "Amber Amulet", "Jade Amulet", "Lapis Amulet",
        "Breach Ring", "Gold Ring", "Prismatic Ring", "Amethyst Ring", "Two-Stone Ring",
        "Heavy Belt", "Utility Belt", "Loaded Belt",
    ]
    # 汇总当前允许显示金装与卓越孔数的「热门基底池」（含市集热胚 + 热门饰品 + 已勾选流派底子），彻底排除冷门垃圾基底
    rare_allowed_bases: list[str] = list(dict.fromkeys([
        *HOT_CRAFTING_BASES,
        *hot_jewellery_bases,
        *(b for k in enabled for b in BUILD_PACKS[k].get("base_types", [])),
    ]))
    rare_allowed_classes: list[str] = list(dict.fromkeys(
        c for k in enabled if k != "meta_jewels" for c in BUILD_PACKS[k].get("classes", [])
    ))

    if config.keep_extra_sockets:
        blocks.append(_block("Show", "7.4 高孔做装胚子 (3-6孔)", [
            'Sockets "3" "4" "5" "6"',
            "SetTextColor 255 255 255 255",
            "SetBackgroundColor 18 138 136 242",
            "SetBorderColor 155 255 245 255",
            "SetFontSize 36",
            "MinimapIcon 2 Blue Square",
            "PlayEffect White Temp",
        ]))
        blocks.append(_block("Show", "7.4b 双孔高物等顶级防具与副手胚子", [
            'Class "Helmets" "Gloves" "Boots" "Foci" "Tower Shields" "Crest Shields"',
            f"ItemLevel >= {config.base_min_ilvl}",
            'Sockets "2"',
            f"BaseType == {_quote_list(rare_allowed_bases)}",
            "SetTextColor 232 255 255 255",
            "SetBackgroundColor 22 96 108 232",
            "SetBorderColor 118 228 230 245",
            "SetFontSize 34",
            "MinimapIcon 2 Blue Square",
        ]))
        blocks.append(_block("Show", f"7.4c 双孔顶级单手武器卓越胚子 (ilvl>={config.high_base_ilvl} 单手锤/匕首/战矛/法杖/权杖)", [
            'Class "One Hand Maces" "Daggers" "Spears" "Wands" "Sceptres"',
            f"ItemLevel >= {config.high_base_ilvl}",
            'Sockets "2"',
            f"BaseType == {_quote_list(rare_allowed_bases)}",
            "SetTextColor 255 255 255 255",
            "SetBackgroundColor 14 128 138 246",
            "SetBorderColor 255 224 96 255",
            "SetFontSize 37",
            "MinimapIcon 1 Blue Diamond",
            "PlayEffect White",
            resolve_sound_action("personal_base", config, 2, 300),
            "DisableDropSound",
        ]))
    if config.keep_high_quality:
        blocks.append(_block("Show", "7.5 高品质做装胚子 (Quality >= 20)", [
            "Quality >= 20",
            "Rarity <= Rare",
            "SetTextColor 255 252 224 255",
            "SetBackgroundColor 74 118 28 236",
            "SetBorderColor 206 248 116 250",
            "SetFontSize 34",
            "MinimapIcon 2 Green Square",
        ]))
    # 7.5b 除双手大剑/戒指/项链/鞋子外，其余装备的魔法物品至少 2 阶（Tier >= 2）才显示
    magic_exempt_classes = {"Two Hand Swords", "Rings", "Amulets", "Boots", "Flasks", "Charms", "Relics"}
    magic_tier2_classes = [c for c in _JUNK_FALLBACK_CLASSES if c not in magic_exempt_classes]
    blocks.append(_block("Hide", "7.5b 隐藏低阶魔法装备 (大剑/戒指/项链/鞋子除外，其余魔法需>=2阶)", [
        "Rarity Magic",
        "UnidentifiedItemTier < 2",
        f"Class {_quote_list(magic_tier2_classes)}",
        "DisableDropSound",
    ]))

    # 7.6 高阶未鉴定金装（严格限定在热门基底/已勾选类别内，按 Tier 5/4/3 分档高亮）
    for tier_lv, font, bg, border in (
        (5, 37, "118 82 14 242", "255 220 68 255"),
        (4, 34, "84 58 14 236", "248 178 58 248"),
        (3, 32, "54 48 18 228", "188 224 98 238"),
    ):
        if config.min_unid_tier <= tier_lv:
            base_lines = [
                "Rarity Rare",
                "Identified False",
                f"UnidentifiedItemTier >= {tier_lv}",
                "SetTextColor 255 248 196 255",
                f"SetBackgroundColor {bg}",
                f"SetBorderColor {border}",
                f"SetFontSize {font}",
            ]
            if tier_lv >= 4:
                base_lines.append("MinimapIcon 2 Yellow Kite")
            if tier_lv >= 5:
                base_lines.append("PlayEffect Yellow Temp")
            if rare_allowed_bases:
                blocks.append(_block("Show", f"7.6 未鉴定高阶热门金装 Tier >= {tier_lv} (基底)", [
                    f"BaseType == {_quote_list(rare_allowed_bases)}",
                    *base_lines,
                ]))
            if rare_allowed_classes:
                blocks.append(_block("Show", f"7.6 未鉴定高阶热门金装 Tier >= {tier_lv} (类别)", [
                    f"Class {_quote_list(rare_allowed_classes)}",
                    *base_lines,
                ]))

    # 7.6b 81+ 热门单手武器高阶鉴宝胚（单手锤不挑底子出 +4近战=6D / +4近战+攻速=20D；法杖/权杖81+出 +5法术/+5召唤）
    if "meta_1h_maces_shields" in enabled:
        blocks.append(_block("Show", f"7.6b 81+ 单手锤高阶鉴宝胚 (ilvl>={config.high_base_ilvl}, Tier>=4, 博+4近战/高攻速)", [
            'Class "One Hand Maces"',
            "Rarity >= Magic",
            "Rarity <= Rare",
            "Identified False",
            f"ItemLevel >= {config.high_base_ilvl}",
            "UnidentifiedItemTier >= 4",
            "SetTextColor 255 242 186 255",
            "SetBackgroundColor 98 62 18 242",
            "SetBorderColor 255 204 72 255",
            "SetFontSize 35",
            "MinimapIcon 2 Orange Kite",
            resolve_sound_action("meta_base", config, 6, 300),
            "DisableDropSound",
        ]))
    if "meta_casters" in enabled:
        blocks.append(_block("Show", f"7.6c 81+ 法杖/权杖高阶蓝装鉴宝胚 (ilvl>={config.high_base_ilvl}, Tier>=4, 博+5法术/+5召唤)", [
            'Class "Wands" "Sceptres"',
            "Rarity Magic",
            "Identified False",
            f"ItemLevel >= {config.high_base_ilvl}",
            "UnidentifiedItemTier >= 4",
            f"BaseType == {_quote_list(BUILD_PACKS['meta_casters']['base_types'])}",
            "SetTextColor 220 242 255 255",
            "SetBackgroundColor 32 68 124 238",
            "SetBorderColor 132 210 255 250",
            "SetFontSize 34",
            "MinimapIcon 2 Blue Diamond",
        ]))

    if "meta_jewels" in enabled:
        blocks.append(_block("Show", "7.7 珠宝与失落珠宝", [
            'Class "Jewels"',
            "SetTextColor 255 255 255 255",
            "SetBackgroundColor 16 142 178 244",
            "SetBorderColor 168 250 255 255",
            "SetFontSize 36",
            "MinimapIcon 1 Blue Diamond",
            "PlayEffect Blue Temp",
            resolve_sound_action("jewel", config, 2, 280),
            "DisableDropSound",
        ]))
    else:
        blocks.append(_block("Hide", "7.7 隐藏非暗金珠宝与失落珠宝", [
            "Rarity <= Rare",
            'Class "Jewels"',
            "DisableDropSound",
        ]))

    # 7.7a 82+ 顶级热门白装胚子：单独纯白高对比样式（白字+白框+白菱形+白光柱），一眼与蓝/金装区分开
    if rare_allowed_bases:
        blocks.append(_block("Show", f"7.7a 顶级热门白装胚子 (ilvl>={config.top_base_ilvl} 纯白高亮)", [
            "Rarity Normal",
            f"ItemLevel >= {config.top_base_ilvl}",
            f"BaseType == {_quote_list(rare_allowed_bases)}",
            "SetTextColor 255 255 255 255",
            "SetBackgroundColor 42 46 58 248",
            "SetBorderColor 255 255 255 255",
            "SetFontSize 38",
            "MinimapIcon 1 White Diamond",
            "PlayEffect White",
            resolve_sound_action("personal_base", config, 2, 300),
            "DisableDropSound",
        ]))

    # 7.7b 官方市集实查高价热门高级基底：仅 82+ 顶级胚子白/蓝/金无视阶级全显（81 级鞋子/防具出不了 T1 35速等顶阶词缀，不再无视阶级显示）
    tier_cond = [f"UnidentifiedItemTier >= {config.min_unid_tier}"] if config.min_unid_tier > 0 else []
    if HOT_CRAFTING_BASES:
        blocks.append(_block("Show", f"7.7b 高级热门基底顶级胚子 (ilvl>={config.top_base_ilvl} 白/蓝/金不限阶级)", [
            "Rarity <= Rare",
            f"ItemLevel >= {config.top_base_ilvl}",
            f"BaseType == {_quote_list(HOT_CRAFTING_BASES)}",
            "SetTextColor 0 255 210 255",
            "SetBackgroundColor 8 56 50 246",
            "SetBorderColor 255 218 72 255",
            "SetFontSize 37",
            "MinimapIcon 1 Green Diamond",
            "PlayEffect Green",
            resolve_sound_action("personal_base", config, 2, 300),
            "DisableDropSound",
        ]))
        blocks.append(_block("Show", f"7.7d 高级热门基底高阶蓝装 (ilvl>={config.base_min_ilvl}, Tier>={config.min_unid_tier})", [
            "Rarity Magic",
            "Identified False",
            f"ItemLevel >= {config.base_min_ilvl}",
            *tier_cond,
            f"BaseType == {_quote_list(HOT_CRAFTING_BASES)}",
            "SetTextColor 230 246 255 255",
            "SetBackgroundColor 28 74 128 236",
            "SetBorderColor 120 202 255 248",
            "SetFontSize 33",
            "MinimapIcon 2 Blue Diamond",
        ]))

    # 7.8 专属 BD 与热门流派高级基底：仅 82+ 白/蓝/金无视阶级全显；81 及以下仅显高阶金装（低级基底一律隐藏）
    ilvl_tiers = [
        (config.top_base_ilvl, "顶级不限阶级", 37, True, False),
        (config.high_base_ilvl, "高阶金", 34, False, True),
        (config.base_min_ilvl, "可用高阶金", 32, False, True),
    ]
    for pack_key in enabled:
        if pack_key == "meta_jewels":
            continue
        pack = BUILD_PACKS[pack_key]
        is_personal = bool(pack.get("is_personal"))
        conds: list[tuple[str, str]] = []
        if pack.get("base_types"):
            conds.append(("底子", f"BaseType == {_quote_list(pack['base_types'])}"))
        elif pack.get("classes"):
            conds.append(("类别", f"Class {_quote_list(pack['classes'])}"))
        for ilvl, tag, font, with_beam, need_tier in ilvl_tiers:
            for sub_label, match_line in conds:
                if is_personal:
                    style = [
                        "SetTextColor 0 255 210 255",
                        "SetBackgroundColor 8 56 50 246" if with_beam else "SetBackgroundColor 10 48 44 236",
                        "SetBorderColor 255 218 72 255" if with_beam else "SetBorderColor 72 225 190 240",
                        f"SetFontSize {font}",
                        "MinimapIcon 1 Green Star",
                    ]
                    if with_beam:
                        style.extend(["PlayEffect Green", resolve_sound_action("personal_base", config, 2, 300), "DisableDropSound"])
                else:
                    style = [
                        "SetTextColor 255 248 220 255",
                        "SetBackgroundColor 28 82 145 240" if with_beam else "SetBackgroundColor 28 56 96 230",
                        "SetBorderColor 122 214 255 255" if with_beam else "SetBorderColor 112 178 232 235",
                        f"SetFontSize {font}",
                    ]
                    if with_beam:
                        style.extend(["MinimapIcon 2 Blue Diamond", "PlayEffect Blue Temp", resolve_sound_action("meta_base", config, 6, 300), "DisableDropSound"])
                rule_conds = [
                    "Rarity Rare" if need_tier else "Rarity <= Rare",
                    f"ItemLevel >= {ilvl}",
                    *(tier_cond if need_tier else []),
                    match_line,
                    *style,
                ]
                blocks.append(_block(
                    "Show",
                    f"7.8 {pack['label']}-{sub_label} ({tag} ilvl>={ilvl})",
                    rule_conds,
                ))

    # 7.9 热门高级饰品：82+ 全饰品白/蓝/金不限阶级；81+ 仅高级项链（+3技能门槛）不限阶级；其余 79-81 仅显高阶蓝/金
    hot_amulet_bases = [b for b in hot_jewellery_bases if "Amulet" in b]
    blocks.append(_block("Show", f"7.9a 高级饰品顶级胚子 ilvl>={config.top_base_ilvl} (白/蓝/金不限阶级)", [
        'Class "Rings" "Amulets" "Belts"',
        "Rarity <= Rare",
        f"ItemLevel >= {config.top_base_ilvl}",
        f"BaseType == {_quote_list(hot_jewellery_bases)}",
        "SetTextColor 255 242 172 255",
        "SetBackgroundColor 42 62 118 244",
        "SetBorderColor 255 215 72 255",
        "SetFontSize 37",
        "MinimapIcon 2 Yellow Diamond",
        "PlayEffect Yellow Temp",
        resolve_sound_action("personal_base", config, 2, 300),
        "DisableDropSound",
    ]))
    if config.high_base_ilvl < config.top_base_ilvl and hot_amulet_bases:
        blocks.append(_block("Show", f"7.9b 高级项链 +3技能胚子 ilvl>={config.high_base_ilvl} (白/蓝/金不限阶级)", [
            'Class "Amulets"',
            "Rarity <= Rare",
            f"ItemLevel >= {config.high_base_ilvl}",
            f"BaseType == {_quote_list(hot_amulet_bases)}",
            "SetTextColor 255 248 225 255",
            "SetBackgroundColor 32 58 106 236",
            "SetBorderColor 138 208 255 250",
            "SetFontSize 34",
            resolve_sound_action("meta_base", config, 6, 300),
            "DisableDropSound",
        ]))
    blocks.append(_block("Show", f"7.9c 高级饰品高阶金装 ilvl>={config.base_min_ilvl} (Tier>={config.min_unid_tier})", [
        'Class "Rings" "Amulets" "Belts"',
        "Rarity Rare",
        f"ItemLevel >= {config.base_min_ilvl}",
        *tier_cond,
        f"BaseType == {_quote_list(hot_jewellery_bases)}",
        "SetTextColor 255 238 182 255",
        "SetBackgroundColor 36 48 82 230",
        "SetBorderColor 176 215 255 240",
        "SetFontSize 33",
    ]))
    blocks.append(_block("Show", f"7.9d 高级饰品高阶蓝装 ilvl>={config.base_min_ilvl} (Tier>={config.min_unid_tier})", [
        'Class "Rings" "Amulets" "Belts"',
        "Rarity Magic",
        "Identified False",
        f"ItemLevel >= {config.base_min_ilvl}",
        *tier_cond,
        f"BaseType == {_quote_list(hot_jewellery_bases)}",
        "SetTextColor 208 238 255 255",
        "SetBackgroundColor 24 52 92 228",
        "SetBorderColor 115 198 255 240",
        "SetFontSize 32",
    ]))


def generate_filter(
    config: FilterConfig,
    snapshot: MarketSnapshot,
) -> tuple[str, GenerationReport]:
    """根据配置与实时行情快照生成 PoE2 1.0 .filter 文件并落盘。"""
    blocks: list[str] = []
    divine_ex = max(1.0, float(snapshot.divine_price_ex))
    t0_ex = divine_ex * config.tier0_div_multiplier
    blacklist = [b.strip() for b in config.blacklist_bases if b.strip()]
    blacklist_lower = {b.lower() for b in blacklist}
    whitelist = [w.strip() for w in config.whitelist_bases if w.strip() and w.strip().lower() not in blacklist_lower]
    whitelist_lower = {w.lower() for w in whitelist}
    client_valid_bases = _load_client_valid_bases()

    # 1. 任务物品 & 强制黑名单
    blocks.append(_block("Show", "1.1 任务物品强制显示", [
        'Class "Quest Items" "Instance Local Items"',
        "SetTextColor 236 255 232 255",
        "SetBackgroundColor 28 118 42 242",
        "SetBorderColor 112 255 96 255",
        "SetFontSize 37",
        "MinimapIcon 0 Green Pentagon",
        "PlayEffect Green",
        resolve_sound_action("quest", config, 4, 300),
        "DisableDropSound",
    ]))
    if blacklist:
        for op, grp in _split_exact_basetypes(blacklist, client_valid_bases):
            bt_line = f"BaseType == {_quote_list(grp)}" if op else f"BaseType {_quote_list(grp)}"
            blocks.append(_block("Hide", "1.2 用户强制黑名单", [
                bt_line,
                "DisableDropSound",
            ]))

    # 2. 强制白名单（按物品专属语音分组，避免崇高石播报成混沌石）
    price_lookup = {c.name.strip().lower(): c.price_ex for c in snapshot.currencies}
    wl_groups: dict[tuple[str, str, int], list[str]] = defaultdict(list)
    default_wl_sound = {"T0": ("t0_jackpot", 1), "T1": ("misc_t1", 2), "T2": ("misc_currency", 3), "T3": ("misc_currency", 3)}
    for name in whitelist:
        if name.lower() == "verisium":
            # 维金在先祖密藏高频成堆掉落，仅堆叠 >= 100 时清爽无语音显示，小堆全部隐藏
            blocks.append(_block("Show", "2. 强制白名单 (维金堆叠 >= 100)", [
                'BaseType == "Verisium"',
                "StackSize >= 100",
                "SetTextColor 255 210 116 255",
                "SetBackgroundColor 76 54 24 240",
                "SetBorderColor 255 204 102 255",
                "SetFontSize 35",
                "DisableDropSound",
            ]))
            blocks.append(_block("Hide", "2. 强制白名单 (隐藏小堆维金 < 100)", [
                'BaseType == "Verisium"',
                "DisableDropSound",
            ]))
            continue
        p = price_lookup.get(name.lower())
        if name in _T0_WHITELIST_FALLBACK or (p is not None and p >= t0_ex):
            tier = "T0"
        elif p is None or p >= config.tier1_ex:
            tier = "T1"
        elif p >= 5.0:
            tier = "T2"
        else:
            tier = "T3"
        if tier == "T0":
            s_key = "t0_hajimi"
        elif tier == "T1":
            s_key = "t1_hajimi"
        else:
            s_key = EXACT_ITEM_SOUND_MAP.get(name, default_wl_sound[tier][0])
        fb = default_wl_sound[tier][1]
        wl_groups[(tier, s_key, fb)].append(name)

    for tier in ("T0", "T1", "T2", "T3"):
        for (t, s_key, fb), names in sorted(wl_groups.items()):
            if t != tier:
                continue
            blocks.append(_block("Show", f"2. 强制白名单 ({tier} · {s_key})", [
                f"BaseType == {_quote_list(names)}" if all(n in EXACT_ITEM_SOUND_MAP for n in names) else f"BaseType {_quote_list(names)}",
                *_style_lines(tier, resolve_sound_action(s_key, config, fb, 300)),
            ]))

    # 3. 通货/符文/灵核/精华/预兆/裂片/炸坟动态分档 & 金币
    kept_currencies: list[tuple[str, str, float, str]] = []
    hidden_currencies: list[tuple[str, str, float]] = []
    curr_groups: dict[tuple[str, str, int], list[str]] = defaultdict(list)
    hide_curr_names: list[str] = []

    reference_bases = _load_reference_valid_bases(Path(config.output_dir), config.output_filename)

    for c in snapshot.currencies:
        name = _normalize_base_type(c.name)
        if not name or name in _KNOWN_INVALID_API_BASES or name.lower() == "gold" or _is_uncut_gem(name):
            continue
        if name.lower() in blacklist_lower or name.lower() in whitelist_lower:
            continue
        cat_lower = c.category.lower()
        if cat_lower == "runes" and c.quantity == 0 and reference_bases and name not in reference_bases:
            continue
        price = max(0.0, float(c.price_ex))
        is_exp_junk = name in EXPEDITION_CURRENCIES
        effective_min_ex = max(config.min_currency_ex, config.min_rune_ex) if cat_lower == "runes" else config.min_currency_ex
        if price < effective_min_ex or (config.hide_cheap_expedition and is_exp_junk and price < config.tier1_ex):
            hidden_currencies.append((name, c.category, price))
            is_valid_for_hide = (name in client_valid_bases) if client_valid_bases else (not reference_bases or name in reference_bases)
            if is_valid_for_hide:
                hide_curr_names.append(name)
            continue
        if price >= t0_ex:
            tier = "T0"
        elif price >= config.tier1_ex:
            tier = "T1"
        elif price >= 5.0:
            tier = "T2"
        else:
            tier = "T3"
        kept_currencies.append((name, c.category, price, tier))
        if tier == "T0":
            s_key, fb = "t0_hajimi", 1
        elif tier == "T1":
            s_key, fb = "t1_hajimi", 2
        else:
            s_key, fb = _pick_currency_sound(c.category, tier)
            if name in EXACT_ITEM_SOUND_MAP:
                s_key = EXACT_ITEM_SOUND_MAP[name]
        curr_groups[(tier, s_key, fb)].append(name)

    for tier in ("T0", "T1", "T2", "T3"):
        for (t, s_key, fb), names in sorted(curr_groups.items()):
            if t != tier:
                continue
            for op, grp in _split_exact_basetypes(names, client_valid_bases):
                bt_line = f"BaseType == {_quote_list(grp)}" if op else f"BaseType {_quote_list(grp)}"
                blocks.append(_block("Show", f"3. 实时通货分档 {tier} ({s_key})", [
                    bt_line,
                    *_style_lines(tier, resolve_sound_action(s_key, config, fb, 300)),
                ]))

    # 3.3b 1.0 赛季专属通货（猩红之皮/血石/血瓶/星辉矿石/溶剂/徽记/孕育赠礼/卡古兰宝石等）
    # 凡已被实时 API 价格分档或显式黑/白名单覆盖的自动跳过，未收录的全部补齐颜色、光柱与专属语音
    handled_curr_lower = (
        {n.lower() for n, _, _, _ in kept_currencies}
        | {n.lower() for n, _, _ in hidden_currencies}
        | blacklist_lower
        | whitelist_lower
    )
    for tier, s_key, exact, raw_names in SEASON_10_FALLBACK_GROUPS:
        pending = [
            n for n in raw_names
            if n.lower() not in handled_curr_lower
            and (not exact or not reference_bases or n in reference_bases)
        ]
        if not pending:
            continue
        op = "==" if exact else ""
        bt_line = f"BaseType == {_quote_list(pending)}" if op else f"BaseType {_quote_list(pending)}"
        fb = 1 if tier == "T0" else (2 if tier == "T1" else 3)
        eff_key = "t0_hajimi" if tier == "T0" else ("t1_hajimi" if tier == "T1" else s_key)
        blocks.append(_block("Show", f"3.3b 1.0 赛季通货兜底 {tier} ({eff_key})", [
            bt_line,
            *_style_lines(tier, resolve_sound_action(eff_key, config, fb, 300)),
        ]))

    if config.hide_cheap_expedition:
        blocks.append(_block("Show", "3.4 高物等先祖密藏日志", [
            'Class "Expedition Logbook"',
            f"ItemLevel >= {config.base_min_ilvl}",
            *_style_lines("T1", resolve_sound_action("logbook", config, 2, 300)),
        ]))
        blocks.append(_block("Hide", "3.4b 隐藏低阶先祖密藏日志", [
            'Class "Expedition Logbook"',
            "DisableDropSound",
        ]))
        # 无论 API 是否收录，强制隐藏探险廉价神器/异域铸币/符文碎片/请愿碎片（已被上方白名单或 T0/T1 放行的不受影响）
        kept_lower = {n.lower() for n, _, _, _ in kept_currencies}
        hide_lower = {n.lower() for n in hide_curr_names}
        for exp_name in sorted(EXPEDITION_CURRENCIES):
            el = exp_name.lower()
            if el in whitelist_lower or el in kept_lower or el in hide_lower:
                continue
            if not client_valid_bases or exp_name in client_valid_bases:
                hide_curr_names.append(exp_name)
                hide_lower.add(el)
    if hide_curr_names:
        for op, grp in _split_exact_basetypes(hide_curr_names, client_valid_bases):
            bt_line = f"BaseType == {_quote_list(grp)}" if op else f"BaseType {_quote_list(grp)}"
            blocks.append(_block("Hide", "3.5 低于门槛的低价通货", [
                bt_line,
                "DisableDropSound",
            ]))
    # 3.5b/3.5c 兜底隐藏所有未被上方实时高价规则放行的低价结界/远古/探险符文与低级秘术溶剂
    blocks.append(_block("Hide", "3.5b 兜底隐藏低价探险/结界/远古符文与低级秘术溶剂", [
        'BaseType "Warding Rune of " "Ancient Rune of " "Thaumaturgic Flux"',
        "DisableDropSound",
    ]))
    unlisted_junk_runes = [
        r for r in CHEAP_UNLISTED_RUNE_BASES
        if r.lower() not in whitelist_lower and (not client_valid_bases or r in client_valid_bases)
    ]
    if unlisted_junk_runes:
        blocks.append(_block("Hide", "3.5c 兜底隐藏空白/淬炼/次级探险符文", [
            f"BaseType == {_quote_list(unlisted_junk_runes)}",
            "DisableDropSound",
        ]))

    blocks.append(_block("Show", f"3.6 金币堆叠 >= {config.min_gold_stack}", [
        'BaseType == "Gold"',
        f"StackSize >= {config.min_gold_stack}",
        "SetTextColor 255 218 108 250",
        "SetBackgroundColor 38 30 14 205",
        "SetBorderColor 208 164 68 205",
        "SetFontSize 31",
        "DisableDropSound",
    ]))
    blocks.append(_block("Hide", "3.6b 隐藏小堆金币", [
        'BaseType == "Gold"',
        "DisableDropSound",
    ]))

    # 4. 引路石（Waystones）— T16 皇室白金绯字 / T15 冰魄浅蓝，清新抓眼一眼想捡
    blocks.append(_block("Show", "4.1 T16 顶级引路石", [
        'Class "Waystones"',
        "WaystoneTier >= 16",
        "SetTextColor 148 18 82 255",
        "SetBackgroundColor 255 246 226 248",
        "SetBorderColor 245 142 28 255",
        "SetFontSize 39",
        "MinimapIcon 0 Orange Star",
        "PlayEffect Orange",
        resolve_sound_action("waystone_t16", config, 1, 300),
        "DisableDropSound",
    ]))
    blocks.append(_block("Show", f"4.2 高阶引路石 T{config.min_waystone_tier}+", [
        'Class "Waystones"',
        f"WaystoneTier >= {config.min_waystone_tier}",
        "SetTextColor 14 40 78 255",
        "SetBackgroundColor 216 238 255 244",
        "SetBorderColor 56 150 245 255",
        "SetFontSize 36",
        "MinimapIcon 1 Blue Square",
        "PlayEffect Blue Temp",
        resolve_sound_action("waystone_high", config, 2, 280),
        "DisableDropSound",
    ]))
    blocks.append(_block("Hide", "4.3 隐藏低阶引路石", [
        'Class "Waystones"',
        "DisableDropSound",
    ]))

    # 4.4 先驱石板（Tablet）：普通/魔法/稀有石板全部高亮并播报 先驱石板.mp3；
    # 暗金石板仍交由第 6 节实时物价分档处理（高价响 T0/T1，普通暗金石板兜底响 传奇先驱石板.mp3）
    blocks.append(_block("Show", "4.4 先驱石板 (普通/魔法/稀有)", [
        "Rarity <= Rare",
        'Class "Tablet"',
        "SetTextColor 24 6 16 255",
        "SetBackgroundColor 246 108 170 244",
        "SetBorderColor 255 218 236 255",
        "SetFontSize 36",
        "MinimapIcon 2 Pink Diamond",
        "PlayEffect Pink Temp",
        resolve_sound_action("tablet", config, 2, 300),
        "DisableDropSound",
    ]))

    # 5. 未雕刻宝石（Uncut Gems）— 蓝宝/金珀/翡翠三色饱满宝石风
    gem_specs = [
        ("Uncut Skill Gems", "Uncut Skill Gem", config.min_uncut_skill_level, 20, "gem_skill",
         ("255 255 255 255", "42 128 232 242", "168 224 255 255", "Blue")),
        ("Uncut Spirit Gems", "Uncut Spirit Gem", config.min_uncut_spirit_level, 20, "gem_spirit",
         ("28 20 5 255", "238 192 50 244", "255 248 198 255", "Yellow")),
        ("Uncut Support Gems", "Uncut Support Gem", config.min_uncut_support_level, 5, "gem_support",
         ("255 255 255 255", "34 176 112 242", "166 255 216 255", "Green")),
    ]
    for gem_cls, prefix, min_lv, max_lv, s_key, (fg, bg, bd, eff_col) in gem_specs:
        keep_names = [f"{prefix} (Level {lv})" for lv in range(max(1, min_lv), max_lv + 1)]
        if keep_names:
            blocks.append(_block("Show", f"5. {gem_cls} Lv{min_lv}+", [
                f'Class "{gem_cls}"',
                f"BaseType == {_quote_list(keep_names)}",
                f"SetTextColor {fg}",
                f"SetBackgroundColor {bg}",
                f"SetBorderColor {bd}",
                "SetFontSize 35",
                f"MinimapIcon 1 {eff_col} Circle",
                f"PlayEffect {eff_col} Temp",
                resolve_sound_action(s_key, config, 2, 300),
                "DisableDropSound",
            ]))
        blocks.append(_block("Hide", f"5. 隐藏低级 {gem_cls}", [
            f'Class "{gem_cls}"',
            "DisableDropSound",
        ]))

    # 5.9 隐藏已鉴定后扔回地上的装备与珠宝（魔法/稀有/暗金生效；白装底子、通货、引路石、石板、宝石不受影响）
    id_hide_classes = [*_JUNK_FALLBACK_CLASSES, "Jewels"]
    blocks.append(_block("Hide", "5.9 隐藏已鉴定后扔回地上的蓝/金/暗金装备与珠宝", [
        "Rarity >= Magic",
        "Identified True",
        f"Class {_quote_list(id_hide_classes)}",
        "DisableDropSound",
    ]))

    # 6. 暗金装备（按底子聚合）
    unique_groups = aggregate_unique_bases(snapshot.uniques, config, divine_ex)
    kept_uniques = [g for g in unique_groups if g.tier != "HIDE"]
    hidden_uniques = [g for g in unique_groups if g.tier == "HIDE"]
    by_tier: dict[str, list[str]] = defaultdict(list)
    for g in kept_uniques:
        if reference_bases and g.base_type not in reference_bases:
            continue
        by_tier[g.tier].append(g.base_type)

    # 短词暗金底子（如 Ring / Sapphire）必须精确匹配，避免误匹配 Gold Ring 等长名底子；
    # 其余长名底子用宽松 BaseType，防止第三方物价站残留改名底子导致游戏拒绝加载。
    exact_short_bases = {"Ring", "Ruby", "Sapphire", "Emerald", "Diamond", "Garment"}

    def _append_unique_tier(tier_key: str, comment: str, style_lines: list[str]) -> None:
        all_bases = by_tier[tier_key]
        if not all_bases:
            return
        exact_list = [b for b in all_bases if b in exact_short_bases]
        fuzzy_list = [b for b in all_bases if b not in exact_short_bases]
        if exact_list:
            blocks.append(_block("Show", f"{comment} (精确短底子)", [
                "Rarity Unique",
                f"BaseType == {_quote_list(exact_list)}",
                *style_lines,
            ]))
        if fuzzy_list:
            blocks.append(_block("Show", comment, [
                "Rarity Unique",
                f"BaseType {_quote_list(fuzzy_list)}",
                *style_lines,
            ]))

    _append_unique_tier("T0", "6. 暗金装备 T0", _style_lines("T0", resolve_sound_action("unique_t0", config, 1, 300)))
    _append_unique_tier(
        "T1",
        "6. 暗金装备 T1",
        [
            "SetTextColor 24 10 0 255",
            "SetBackgroundColor 242 128 28 246",
            "SetBorderColor 255 236 162 255",
            "SetFontSize 38",
            "MinimapIcon 1 Orange Star",
            "PlayEffect Orange",
            resolve_sound_action("unique_t1", config, 2, 300),
            "DisableDropSound",
        ],
    )

    _append_unique_tier(
        "MULTI_VALUABLE",
        "6. 多基底潜力暗金 (含高价与低价)",
        [
            "SetTextColor 255 255 255 255",
            "SetBackgroundColor 184 36 150 246",
            "SetBorderColor 255 206 244 255",
            "SetFontSize 38",
            "MinimapIcon 1 Pink Star",
            "PlayEffect Pink",
            resolve_sound_action("unique_multi", config, 2, 300),
            "DisableDropSound",
        ],
    )
    _append_unique_tier(
        "T2",
        "6. 暗金装备 T2",
        [
            "SetTextColor 255 238 212 255",
            "SetBackgroundColor 168 68 24 236",
            "SetBorderColor 248 156 64 248",
            "SetFontSize 34",
            "MinimapIcon 2 Brown Star",
            "PlayEffect Brown Temp",
            resolve_sound_action("unique_t2", config, 3, 280),
            "DisableDropSound",
        ],
    )
    blocks.append(_block("Show", "6.4 暗金先驱石板兜底 (传奇先驱石板音效)", [
        "Rarity Unique",
        'Class "Tablet"',
        "SetTextColor 20 10 4 255",
        "SetBackgroundColor 218 118 42 242",
        "SetBorderColor 255 225 166 255",
        "SetFontSize 36",
        "MinimapIcon 2 Brown Diamond",
        "PlayEffect Brown Temp",
        resolve_sound_action("tablet_unique", config, 2, 300),
        "DisableDropSound",
    ]))
    blocks.append(_block("Hide", "6.5 隐藏低价垃圾暗金 (< 暗金门槛)", [
        "Rarity Unique",
        "DisableDropSound",
    ]))

    # 7. 高价值做装胚子 & 专属 BD / 热门流派底子
    _append_build_pack_rules(blocks, config)

    # 8. 终极垃圾兜底 Hide
    blocks.append(_block("Hide", "8. 终极垃圾装备与药剂杂物兜底隐藏", [
        "Rarity <= Rare",
        f"Class {_quote_list(_JUNK_FALLBACK_CLASSES)}",
        "DisableDropSound",
    ]))

    header = "\n".join([
        "# ============================================================",
        f"# PoE2 1.0 SmartFilter 动态行情过滤器 | 赛季: {snapshot.league}",
        f"# 更新时间: {snapshot.fetched_at} | 1 Divine = {divine_ex:.1f} Exalted",
        f"# 门槛: 通货>={config.min_currency_ex}Ex | 暗金>={config.min_unique_ex}Ex | T1>={config.tier1_ex}Ex | T0>={t0_ex:.1f}Ex",
        "# ============================================================",
        "",
    ])
    filter_text = header + "\n\n".join(blocks) + "\n"

    output_dir = Path(config.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / config.output_filename
    output_path.write_text(filter_text, encoding="utf-8")

    warnings = validate_filter_text(filter_text, output_dir)
    report = GenerationReport(
        output_path=str(output_path),
        league=snapshot.league,
        divine_price_ex=divine_ex,
        fetched_at=snapshot.fetched_at,
        total_rules=len(blocks),
        kept_currencies=sorted(kept_currencies, key=lambda x: x[2], reverse=True),
        hidden_currencies=sorted(hidden_currencies, key=lambda x: x[2], reverse=True),
        kept_unique_groups=kept_uniques,
        hidden_unique_groups=hidden_uniques,
        warnings=warnings,
    )
    return filter_text, report


VALID_MINIMAP_COLORS = {"Blue", "Brown", "Green", "Orange", "Pink", "Red", "White", "Yellow"}
VALID_MINIMAP_SHAPES = {
    "Circle", "Cross", "Diamond", "Hexagon", "Kite",
    "Moon", "Pentagon", "Raindrop", "Square", "Star", "UpsideDownHouse",
}
VALID_EFFECT_COLORS = {"Blue", "Brown", "Green", "Orange", "Pink", "Red", "White", "Yellow"}


def validate_filter_text(filter_text: str, output_dir: Path) -> list[str]:
    """校验生成的 .filter 文本：块结构、缩进、引号闭合、PoE2 标记合法性与自定义音效文件存在性。"""
    warnings: list[str] = []
    in_block = False
    block_has_body = False
    block_start_line = 0
    sound_re = re.compile(r'CustomAlertSound\s+"([^"]+)"\s+(\d+)')
    icon_re = re.compile(r'MinimapIcon\s+(-?\d+)\s+(\w+)\s+(\w+)')
    effect_re = re.compile(r'PlayEffect\s+(\w+)')

    for idx, raw in enumerate(filter_text.splitlines(), start=1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        code_part = raw.split("#", 1)[0]
        if code_part.count('"') % 2 != 0:
            warnings.append(f"第 {idx} 行存在未闭合的双引号")

        if raw.startswith(("Show", "Hide")):
            if in_block and not block_has_body:
                warnings.append(f"第 {block_start_line} 行的规则块为空")
            in_block = True
            block_has_body = False
            block_start_line = idx
            continue

        if not in_block:
            warnings.append(f"第 {idx} 行不在 Show/Hide 规则块内: {stripped[:40]}")
            continue
        if not raw.startswith(("    ", "\t")):
            warnings.append(f"第 {idx} 行缺少规则块缩进: {stripped[:40]}")
        block_has_body = True

        m_icon = icon_re.search(code_part)
        if m_icon:
            color, shape = m_icon.group(2), m_icon.group(3)
            if color not in VALID_MINIMAP_COLORS or shape not in VALID_MINIMAP_SHAPES:
                warnings.append(f"第 {idx} 行存在无效的 MinimapIcon: {color} {shape}")

        m_eff = effect_re.search(code_part)
        if m_eff:
            eff_color = m_eff.group(1)
            if eff_color not in VALID_EFFECT_COLORS:
                warnings.append(f"第 {idx} 行存在无效的 PlayEffect 颜色: {eff_color}")

        m = sound_re.search(code_part)
        if m:
            rel_sound = m.group(1)
            sound_file = Path(output_dir) / Path(rel_sound.replace("\\", "/"))
            if not sound_file.is_file():
                warnings.append(f"第 {idx} 行引用的音效文件不存在: {rel_sound}")

    if in_block and not block_has_body:
        warnings.append(f"第 {block_start_line} 行的规则块为空")
    return warnings
