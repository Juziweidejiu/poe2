"""PoE2 仓库搜索正则：15 条实战预设与工具箱可视化词片库。"""

from __future__ import annotations

from typing import Any, Final

from .stash_regex_data import REGEX_MAX_LEN, normalize_mode

_CAT_LABELS: Final[dict[str, str]] = {
    "waystone": "异界地图",
    "tablet_expedition": "炸坟石板",
    "tablet_other": "裂隙·深渊·迷雾·仪式·神庙·通用石板",
    "base_jewel": "底材与珠宝",
}


def _preset(
    pid: str, cat: str, title: str, desc: str, tags: list[str], shss: str, cn: str, en: str,
) -> dict[str, Any]:
    return {
        "id": pid, "category": cat, "category_label": _CAT_LABELS[cat],
        "title": title, "description": desc, "tags": tags,
        "patterns": {"shss": shss, "cn": cn, "en": en},
    }


def _chip(
    cid: str, label: str, shss: str, cn: str, en: str,
    has_min: bool = False, default_min: int | None = None, value_mode: str = "none",
) -> dict[str, Any]:
    return {
        "id": cid, "label": label, "tokens": {"shss": shss, "cn": cn, "en": en},
        "has_min": has_min, "default_min": default_min, "value_mode": value_mode,
    }


_AV4_SHSS = '"!最大抗" "!護盾恢復" "!鎖鏈" "!穿透"'
_AV4_CN = '"!最大抗性" "!护盾回复" "!时空锁链" "!穿透"'
_AV4_EN = '"!maximum Player" "!Recovery Rate" "!Temporal Chains" "!Penetrates"'

_T0_SHSS = '"額外變動詞綴|額外一個維里西姆|複製地圖中的符文|額外符文詞綴"'
_T0_CN = '"额外.*随机词缀|额外.*维金残片|复制符文怪物|额外.*符文词缀"'
_T0_EN = '"additional random Modifier|additional Verisium Remnant|Duplicate Runic|additional Runic Modifier"'

STASH_REGEX_PRESETS: Final[list[dict[str, Any]]] = [
    # --- waystone (6 条) ---
    _preset(
        "ws_main_volume", "waystone", "走量主力图（高效能+高怪稀排4毒瘤）",
        "怪物效能 ≥20% 且怪物稀有度 ≥30%，排除降最大抗/降回复/时空锁链/元素穿透。", ["走量", "高效能", "排毒瘤"],
        f'"效能.*[2-9]\\d" "物稀.*[3-9]\\d" {_AV4_SHSS}',
        f'"怪物效能.*[2-9]\\d" "怪物稀有度.*[3-9]\\d" {_AV4_CN}',
        f'"Effectiveness.*[2-9]\\d" "Monster Rarity.*[3-9]\\d" {_AV4_EN}',
    ),
    _preset(
        "ws_premium", "waystone", "精品高配图（效能≥25+怪稀≥40排4毒瘤）",
        "高回报精选线：效能 ≥25%、怪稀 ≥40%，兼容三位数，排除 4 大毒瘤词缀。", ["精品", "高回报", "排毒瘤"],
        f'"效能.*(2[5-9]|[3-9]\\d|\\d{{3}})" "物稀.*([4-9]\\d|\\d{{3}})" {_AV4_SHSS}',
        f'"怪物效能.*(2[5-9]|[3-9]\\d|\\d{{3}})" "怪物稀有度.*([4-9]\\d|\\d{{3}})" {_AV4_CN}',
        f'"Effectiveness.*(2[5-9]|[3-9]\\d|\\d{{3}})" "Monster Rarity.*([4-9]\\d|\\d{{3}})" {_AV4_EN}',
    ),
    _preset(
        "ws_mf_iir", "waystone", "MF 打宝图（品稀≥50+效能≥20排4毒瘤）",
        "高物品稀有度打宝底图：物品稀有度 ≥50% 且怪物效能 ≥20%，排除 4 毒瘤。", ["MF", "物品稀有度", "排毒瘤"],
        f'"品稀.*([5-9]\\d|\\d{{3}})" "效能.*([2-9]\\d|\\d{{3}})" {_AV4_SHSS}',
        f'"物品稀有度.*([5-9]\\d|\\d{{3}})" "怪物效能.*([2-9]\\d|\\d{{3}})" {_AV4_CN}',
        f'"Item Rarity.*([5-9]\\d|\\d{{3}})" "Effectiveness.*([2-9]\\d|\\d{{3}})" {_AV4_EN}',
    ),
    _preset(
        "ws_pack_size", "waystone", "高怪群速刷车（怪群≥20+效能/怪稀排4毒瘤）",
        "怪物群规模 ≥20%，同时具备高效能或高怪稀，适合组队/机制刷怪并排 4 毒瘤。", ["怪群", "速刷", "排毒瘤"],
        f'"群规模.*([2-9]\\d|\\d{{3}})" "效能.*[2-9]\\d|物稀.*[3-9]\\d" {_AV4_SHSS}',
        f'"怪物群规模.*([2-9]\\d|\\d{{3}})" "怪物效能.*[2-9]\\d|怪物稀有度.*[3-9]\\d" {_AV4_CN}',
        f'"Pack Size.*([2-9]\\d|\\d{{3}})" "Effectiveness.*[2-9]\\d|Monster Rarity.*[3-9]\\d" {_AV4_EN}',
    ),
    _preset(
        "ws_high_value_catch", "waystone", "高价特殊图防漏初筛",
        "一键捞出深渊头目、绝望深渊、4 坑洞、亵渎、复生体、涂油迷雾与物品数量词条。", ["防漏", "深渊", "亵渎", "涂油"],
        '"深淵頭目|絕望深淵|額外4個坑洞|褻瀆|複生體|譫妄為|物品數量"',
        '"深渊首领|绝望深渊|四个.*坑|渎灵|复生体|迷雾状态|物品数量"',
        '"Abyssal Boss|Abyssal Depths|four.*Pit|Desecrated|Revenant|Delirious|Quantity of Items"',
    ),
    _preset(
        "ws_toxic_clear", "waystone", "反向清仓（毒瘤图全标，不误杀亵渎图）",
        "高亮常见毒瘤与元素地面图以便批量重铸/卖店；已刻意排除汙染地面，不误杀亵渎数量图。", ["反向清仓", "排雷"],
        '"最大抗|護盾恢復|時空鎖鏈|穿透|點燃地面|冰緩地面|感電地面|元素要害"',
        '"最大抗性|护盾回复|时空锁链|穿透.*元素抗|点燃地面|冰缓地面|感电地面|元素要害"',
        '"maximum Player|Recovery Rate|Temporal Chains|Penetrates|Ignited Ground|Chilled Ground|Shocked Ground|Elemental Weakness"',
    ),
    _preset(
        "ws_exp_daily", "waystone", "炸坟日常稳刷图（T15+ 效能≥25+怪稀≥30排4毒瘤）",
        "炸坟中低配日常主力引路石：怪物效能≥25% 且怪物稀有度≥30%，排除 4 大防暴毙毒瘤。", ["炸坟", "日常刷图", "效能", "排毒瘤"],
        f'"1[56] 阶" "效能.*(2[5-9]|[3-9]\\d|\\d{{3}})" "物稀.*([3-9]\\d|\\d{{3}})" {_AV4_SHSS}',
        f'"1[56] 阶" "怪物效能.*(2[5-9]|[3-9]\\d|\\d{{3}})" "怪物稀有度.*([3-9]\\d|\\d{{3}})" {_AV4_CN}',
        f'"Tier 1[56]" "Effectiveness.*(2[5-9]|[3-9]\\d|\\d{{3}})" "Monster Rarity.*([3-9]\\d|\\d{{3}})" {_AV4_EN}',
    ),
    _preset(
        "ws_exp_high_eff", "waystone", "炸坟高能冲刺图（T15+ 效能≥50 排4毒瘤）",
        "炸坟核心吃怪物效能乘区，直接从仓库挑出 50%+ 高效能图且避开 4 大危险词缀。", ["炸坟", "高效能", "排毒瘤"],
        f'"1[56] 阶" "效能.*([5-9]\\d|\\d{{3}})" {_AV4_SHSS}',
        f'"1[56] 阶" "怪物效能.*([5-9]\\d|\\d{{3}})" {_AV4_CN}',
        f'"Tier 1[56]" "Effectiveness.*([5-9]\\d|\\d{{3}})" {_AV4_EN}',
    ),
    _preset(
        "ws_exp_jadom", "waystone", "炸坟贾多专刷图（已腐化 + 效能≥30 排4毒瘤）",
        "走贾多间谍之道必须用已瓦引路石：锁定已腐化且怪物效能≥30%，并排除 4 毒瘤。", ["炸坟", "贾多", "已腐化", "排毒瘤"],
        f'"已汙染" "效能.*([3-9]\\d|\\d{{3}})" {_AV4_SHSS}',
        f'"已腐化" "怪物效能.*([3-9]\\d|\\d{{3}})" {_AV4_CN}',
        f'"Corrupted" "Effectiveness.*([3-9]\\d|\\d{{3}})" {_AV4_EN}',
    ),
    _preset(
        "ws_exp_pure60", "waystone", "炸坟极限纯效能图（T15+ 效能≥60 冲高收益）",
        "炸坟高配冲 60%~86% 极限效能大货图，不排毒瘤避免漏掉可洗/可卖高能底子。", ["炸坟", "纯效能", "高价图"],
        '"1[56] 阶" "效能.*([6-9]\\d|\\d{3})"',
        '"1[56] 阶" "怪物效能.*([6-9]\\d|\\d{3})"',
        '"Tier 1[56]" "Effectiveness.*([6-9]\\d|\\d{3})"',
    ),
    # --- tablet_expedition (4 条) ---
    _preset(
        "tab_exp_self_farm", "tablet_expedition", "炸坟自用日常刷图石板（好前缀+符文/爆炸/日志）",
        "不局限于 30D 天价货，一键挑出适合自己日常插图刷炸坟的效用/怪稀+符文/范围/日志石板。", ["炸坟", "自用刷图", "实用"],
        '"先祖秘藏" "怪物的效用|怪物稀有度|稀有怪物數量" "符文怪物印記|炸藥的範圍|探險日誌|複製地圖中的符文|額外一個維里西姆|額外符文詞綴"',
        '"先祖秘藏" "怪物的效能|怪物稀有度|稀有怪物数量" "符文怪物标记|爆炸范围|日志数量|复制符文怪物|额外.*维金残片|额外.*符文词缀"',
        '"Expedition" "Effectiveness|Monster Rarity|Rare Monsters" "Runic Monster Markers|Explosive Area|Logbooks|Duplicate Runic|additional Verisium Remnant|additional Runic"',
    ),
    _preset(
        "tab_exp_t0", "tablet_expedition", "炸坟 T0 四大神词单捞",
        "精准匹配炸坟 4 大硬通货后缀（额外变动/额外维里西姆/复制符文/额外符文词缀），不含廉价掉落词。", ["炸坟", "T0", "精准"],
        f'"先祖秘藏" {_T0_SHSS}', f'"先祖秘藏" {_T0_CN}', f'"Expedition" {_T0_EN}',
    ),
    _preset(
        "tab_exp_godroll", "tablet_expedition", "炸坟好前缀 + 四大神词天价成品",
        "同时满足顶级增益前缀（效用/怪稀/稀有怪/怪群）与 T0 四大神词的成品炸坟石板。", ["炸坟", "天价成品", "双好词"],
        f'"先祖秘藏" "怪物的效用|怪物稀有度|稀有怪物數量|怪物群大小" {_T0_SHSS}',
        f'"先祖秘藏" "怪物的效能|怪物稀有度|稀有怪物数量|怪物群规模" {_T0_CN}',
        f'"Expedition" "Effectiveness|Monster Rarity|Rare Monsters|Pack Size" {_T0_EN}',
    ),
    _preset(
        "tab_exp_wide", "tablet_expedition", "炸坟宽口防漏版（含日志/冰封/守望/瓦尔遗物）",
        "在 T0 四大神词基础上额外兼容探险日志、冰封首领、维里西姆守望与瓦尔遗物，适合收货防漏。", ["炸坟", "宽口", "防漏"],
        '"先祖秘藏" "額外變動詞綴|額外一個維里西姆|複製地圖中的符文|額外符文詞綴|探險日誌|封存於冰霜|維里西姆守望|瓦爾遺物"',
        '"先祖秘藏" "额外.*随机词缀|额外.*维金残片|复制符文怪物|额外.*符文词缀|日志数量|坚冰包裹|维金哨兵|瓦尔遗物"',
        '"Expedition" "additional random Modifier|additional Verisium Remnant|Duplicate Runic|additional Runic|Logbooks|encased in ice|Verisium Sentry|Vaal Relic"',
    ),
    # --- tablet_other (4 条) ---
    _preset(
        "tab_common_double", "tablet_other", "通用高价双收益前缀石板",
        "同时具备「怪物的效用」与「怪稀/品稀/怪群/稀有怪」之一的高价值通配底板。", ["通用", "双前缀", "效用"],
        '"怪物的效用" "怪物稀有度|物品稀有度|怪物群大小|稀有怪物數量"',
        '"怪物的效能" "怪物稀有度|物品的稀有度|怪物群规模|稀有怪物数量"',
        '"Effectiveness" "Monster Rarity|Rarity of Items|Pack Size|Rare Monsters"',
    ),
    _preset(
        "tab_abyss_hv", "tablet_other", "深渊高价石板（4道深渊/额外深渊/效用/亵渎）",
        "快速筛出 4 道额外深渊、额外深渊、关闭巨坑深渊效用与亵渎通货等高价深渊石板。", ["深渊", "亵渎通货"],
        '"深渊" "4道額外深淵|額外.*深淵|深淵怪物的?效用|褻瀆通貨"',
        '"深渊" "四个深渊|额外包含一个深渊|深渊怪物的效能|渎灵通货"',
        '"Abyss" "four additional Abysses|additional Abyss|Abyssal Monsters.*Effectiveness|Desecrated Currency"',
    ),
    _preset(
        "tab_breach_deli_hv", "tablet_other", "裂隙·迷雾高价石板（裂痕/幻像/破碎之镜）",
        "聚焦裂隙稀有怪效用/不稳定裂痕/孕育赠礼，以及迷雾幻像断片/破碎之镜/镜子碎片。", ["裂隙", "迷雾"],
        '"裂隙|惊悸迷雾" "稀有裂痕怪物的效用|不穩定裂痕|胎贈|幻像斷片|破碎之鏡|裂鏡碎片"',
        '"裂隙|惊悸迷雾" "稀有裂隙怪物的效能|不稳定裂隙|孕育赠礼|拟像裂片|破溃之镜"',
        '"Breach|Delirium" "Rare Breach Monsters|Unstable Breaches|Wombgifts|Simulacrum Splinters|Fracturing Mirrors|Mirror Shards"',
    ),
    _preset(
        "tab_ritual_temple_boss", "tablet_other", "仪式·神庙·霸主高价石板",
        "一步筛选仪式额外重骰/预兆、神庙瓦尔烽塔额外水晶，以及霸主地图头目物品数量。", ["仪式", "神庙", "霸主"],
        '"驱灵仪式|神庙|霸主" "額外重骰|預兆|瓦爾烽塔.*額外水晶|地圖頭目.*物品數量"',
        '"驱灵仪式|神庙|霸主" "额外重置恩典|预兆|瓦尔灯塔.*额外的水晶|首领掉落的物品数量"',
        '"Ritual|Temple|Overseer" "rerolling Favours|Omens|additional Crystal|Quantity of Items dropped by Map Bosses"',
    ),
    # --- base_jewel (2 条) ---
    _preset(
        "jewel_crit_spd", "base_jewel", "高价值珠宝双爆 + 速度/护盾初筛",
        "筛出带暴击率或暴击伤害加成，且含攻速/施速/移速/最大能量护盾的高潜珠宝。", ["珠宝", "双爆", "初筛"],
        '"翡翠|蓝玉|红玉" "暴擊率|暴擊傷害加成" "攻擊速度|施法速度|移動速度|最大能量護盾"',
        '"翡翠|蓝玉|红玉" "暴击率|暴击伤害加成" "攻击速度|施法速度|移动速度|最大能量护盾"',
        '"Emerald|Sapphire|Ruby" "Critical Hit Chance|Critical Damage Bonus" "Attack Speed|Cast Speed|Movement Speed|maximum Energy Shield"',
    ),
    _preset(
        "base_hv_white", "base_jewel", "常见高物等热门白底初筛（82+ 需悬停核验）",
        "快速高亮星辉/日曜项链、邪恶束衣、先祖冠冕、丝克玛便鞋等热门底材；82+ 物等请悬停确认。", ["底材", "82+提示"],
        '"星辉项链|日曜项链|邪恶束衣|先祖冠冕|丝克玛便鞋|塔萨里奥法器|炼狱战弩|毁灭者之弓"',
        '"星辉项链|日曜项链|邪恶束衣|先祖冠冕|丝克玛便鞋|塔萨里奥法器|炼狱战弩|毁灭者之弓"',
        '"Stellar Amulet|Solar Amulet|Vile Robe|Ancestral Tiara|Sekhema Sandals|Tasalian Focus|Infernal Crossbow|Obliterator Bow"',
    ),
]

TOOLBOX_CHIPS: Final[dict[str, list[dict[str, Any]]]] = {
    "waystone_pos": [
        _chip("ws_eff", "怪物效能", "效能", "怪物效能", "Effectiveness", True, 20, "after"),
        _chip("ws_mr", "怪物稀有度", "物稀", "怪物稀有度", "Monster Rarity", True, 30, "after"),
        _chip("ws_iir", "物品稀有度", "品稀", "物品稀有度", "Item Rarity", True, 50, "after"),
        _chip("ws_pack", "怪物群规模", "群规模", "怪物群规模", "Pack Size", True, 20, "after"),
        _chip("ws_drop", "引路石掉落", "掉落", "引路石掉落", "Waystone Drop", True, 60, "after"),
        _chip("ws_t15", "仅 T15/T16", "1[56] 阶", "1[56] 阶", "Tier 1[56]"),
        _chip("ws_corrupt", "已腐化（瓦图）", "已汙染", "已腐化", "Corrupted"),
        _chip("ws_deli", "迷雾涂油", "譫妄為", "迷雾状态", "Delirious"),
        _chip("ws_iiq", "物品数量", "物品數量", "物品数量", "Quantity of Items", True, 15, "before"),
    ],
    "waystone_avoid": [
        _chip("av_maxres", "降最大抗性", "最大抗", "最大抗性", "maximum Player"),
        _chip("av_rec", "降生命护盾回复", "護盾恢復", "护盾回复", "Recovery Rate"),
        _chip("av_chains", "时空锁链", "鎖鏈", "时空锁链", "Temporal Chains"),
        _chip("av_pen", "怪物元素穿透", "穿透", "穿透.*元素抗", "Penetrates"),
        _chip("av_ew", "元素要害诅咒", "元素要害", "元素要害", "Elemental Weakness"),
        _chip("av_ign", "点燃地面", "點燃地面", "点燃地面", "Ignited Ground"),
        _chip("av_chill", "冰缓地面", "冰緩地面", "冰缓地面", "Chilled Ground"),
        _chip("av_shock", "感电地面", "感電地面", "感电地面", "Shocked Ground"),
    ],
    "tablet_prefix": [
        _chip("tp_eff", "怪物效能", "怪物的效用", "怪物的效能", "Effectiveness", True, 13, "before"),
        _chip("tp_mr", "怪物稀有度", "怪物稀有度", "怪物稀有度", "Monster Rarity", True, 18, "before"),
        _chip("tp_iir", "物品稀有度", "物品稀有度", "物品的稀有度", "Rarity of Items", True, 10, "before"),
        _chip("tp_pack", "怪物群规模", "怪物群大小", "怪物群规模", "Pack Size", True, 6, "before"),
        _chip("tp_rare", "稀有怪物数量", "稀有怪物數量", "稀有怪物数量", "Rare Monsters", True, 30, "before"),
        _chip("tp_uses", "满次 10 次", "剩餘10次", "剩余10次", "10 Uses Remaining"),
    ],
    "tablet_suffix": [
        _chip("ts_mod", "额外变动词缀", "額外變動詞綴", "额外.*随机词缀", "additional random Modifier"),
        _chip("ts_verisium", "额外维里西姆", "額外一個維里西姆", "额外.*维金残片", "additional Verisium Remnant"),
        _chip("ts_dup_runic", "复制符文怪物", "複製地圖中的符文", "复制符文怪物", "Duplicate Runic"),
        _chip("ts_runic_mod", "额外符文词缀", "額外符文詞綴", "额外.*符文词缀", "additional Runic Modifier"),
        _chip("ts_logbook", "探险日志", "探險日誌", "日志数量", "Logbooks"),
        _chip("ts_abyss4", "四道额外深渊", "4道額外深淵", "四个深渊", "four additional Abysses"),
        _chip("ts_desec", "深渊亵渎通货", "褻瀆通貨", "渎灵通货", "Desecrated Currency"),
        _chip("ts_reroll", "仪式额外重骰", "額外重骰", "额外重置恩典", "rerolling Favours"),
        _chip("ts_omen", "仪式预兆", "預兆", "预兆", "Omens"),
        _chip("ts_crystal", "烽塔额外水晶", "瓦爾烽塔.*額外水晶", "瓦尔灯塔.*额外的水晶", "additional Crystal"),
        _chip("ts_boss_qty", "首领物品数量", "地圖頭目.*物品數量", "首领掉落的物品数量", "Quantity of Items dropped by Map Bosses"),
    ],
}


def get_presets(mode: str = "shss", category: str | None = None) -> list[dict[str, Any]]:
    """按语言模式与可选分类返回预设列表（附带 length 与 over_limit）。"""
    m = normalize_mode(mode)
    cat = (category or "").strip()
    out: list[dict[str, Any]] = []
    for p in STASH_REGEX_PRESETS:
        if cat and p["category"] != cat:
            continue
        regex = p["patterns"][m]
        out.append({
            "id": p["id"], "category": p["category"], "category_label": p["category_label"],
            "title": p["title"], "description": p["description"], "tags": list(p["tags"]),
            "regex": regex, "length": len(regex), "over_limit": len(regex) > REGEX_MAX_LEN,
        })
    return out


def get_toolbox_chips(mode: str = "shss") -> dict[str, list[dict[str, Any]]]:
    """按语言模式返回 4 组工具箱可视化词片。"""
    m = normalize_mode(mode)
    return {
        group: [
            {
                "id": c["id"], "label": c["label"], "token": c["tokens"][m],
                "has_min": c["has_min"], "default_min": c["default_min"], "value_mode": c["value_mode"],
            }
            for c in chips
        ]
        for group, chips in TOOLBOX_CHIPS.items()
    }
