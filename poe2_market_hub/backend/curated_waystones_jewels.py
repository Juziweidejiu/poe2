"""Curated PoE2 1.0 Waystone & Jewel high-value preset and metadata generator."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
OFFICIAL_STATS_PATH = Path(r"F:\workPro\poe2\poe2brain\data\ee2\trade2_official_stats.json")

WAYSTONE_SUBCATS = [
    {"id": "Expedition", "label": "炸坟专刷图", "label_en": "Expedition Farm"},
    {"id": "T16", "label": "T16 终局图", "label_en": "T16 Endgame"},
    {"id": "MF", "label": "打宝高稀有", "label_en": "Magic Find / Rarity"},
    {"id": "SafeFarm", "label": "无毒安全图", "label_en": "Safe Fast Farm"},
]

WAYSTONE_FILTER_DEFS = [
    {"key": "map_tier", "label": "地图阶级 (T)", "label_en": "Waystone Tier", "min": 1, "max": 16, "step": 1},
    {"key": "map_magic_monsters", "label": "怪物效能 %", "label_en": "Monster Effectiveness %", "min": 0, "max": 120, "step": 5},
    {"key": "map_rare_monsters", "label": "怪物稀有度 %", "label_en": "Monster Rarity %", "min": 0, "max": 150, "step": 5},
    {"key": "map_iir", "label": "物品稀有度 %", "label_en": "Item Rarity %", "min": 0, "max": 150, "step": 5},
    {"key": "map_packsize", "label": "怪物群规模 %", "label_en": "Pack Size %", "min": 0, "max": 100, "step": 5},
    {"key": "map_bonus", "label": "引路石掉落 %", "label_en": "Waystone Drop %", "min": 0, "max": 300, "step": 10},
    {"key": "map_revives", "label": "剩余复活次数", "label_en": "Revives Available", "min": 0, "max": 6, "step": 1},
]

# (key, stat_id, label, label_en, group, default_min)
_WS_STAT_ROWS: list[tuple[str, str, str, str, str, int | None]] = [
    ("ws_map_iir", "explicit.stat_2306002879", "地图内物品稀有度提高 #%", "#% increased Rarity of Items found in Map", "loot", 50),
    ("ws_map_iiq", "explicit.stat_2390685262", "地图内物品数量提高 #%", "#% increased Quantity of Items found in Map", "loot", 15),
    ("ws_pack_size", "explicit.stat_2017682521", "地图内怪物群规模提高 #%", "#% increased Pack Size in Map", "pack", 20),
    ("ws_rare_cnt", "explicit.stat_3793155082", "地图稀有怪物数量提高 #%", "Map has #% increased number of Rare Monsters", "pack", 35),
    ("ws_magic_cnt", "explicit.stat_3873704640", "地图魔法怪物数量提高 #%", "Map has #% increased Magic Monsters", "pack", 35),
    ("ws_mon_rarity", "explicit.stat_4142653832", "地图怪物稀有度提高 #%", "Map has #% increased Monster Rarity", "loot", 35),
    ("ws_mon_eff", "explicit.stat_2065500219", "怪物效能提高 #%", "Monsters have #% increased Effectiveness", "loot", 25),
    ("ws_rare_mod", "explicit.stat_2550456553", "稀有怪物额外拥有 # 个词缀", "Rare Monsters have # additional Modifier", "loot", 1),
    ("ws_rare_surp", "explicit.stat_3732878551", "地图稀有怪物有 #% 超越几率额外词缀", "Rare Monsters in Map have a #% Surpassing chance to have an additional Modifier", "loot", 40),
    ("ws_drop_qty", "explicit.stat_2777224821", "地图内引路石掉落数量提高 #%", "#% increased Quantity of Waystones found in Map", "sustain", 60),
    ("ws_gold", "explicit.stat_1276056105", "地图内金币掉落提高 #%", "#% increased Gold found in Map (Gold Piles)", "loot", 40),
    ("ws_exp", "explicit.stat_57434274", "地图内经验获取提高 #%", "#% increased Experience gain in Map", "exp", 30),
    ("ws_delirious", "enchant.stat_1715784068", "区域内玩家处于 #% 迷雾状态", "Players in Area are #% Delirious", "delirium", 40),
    ("ws_deli_pack", "explicit.stat_3465791711", "地图内迷雾怪物群规模提高 #%", "Delirium Monsters in Map have #% increased Pack Size", "delirium", 25),
    ("ws_temp_chains_p", "explicit.stat_1629357380", "玩家周期性受到时空锁链诅咒", "Players are periodically Cursed with Temporal Chains", "avoid", None),
    ("ws_elem_weak_p", "explicit.stat_554690751", "玩家周期性受到元素要害诅咒", "Players are periodically Cursed with Elemental Weakness", "avoid", None),
    ("ws_enfeeble_p", "explicit.stat_2029171424", "玩家周期性受到衰弱诅咒", "Players are periodically Cursed with Enfeeble", "avoid", None),
    ("ws_less_rec", "explicit.stat_4181072906", "玩家生命和能量护盾回复率降低 #%", "Players have #% less Recovery Rate of Life and Energy Shield", "avoid", None),
    ("ws_max_res", "explicit.stat_3376488707", "玩家最大抗性 #%", "#% maximum Player Resistances", "avoid", None),
    ("ws_mon_pen", "explicit.stat_1898978455", "怪物伤害穿透 #% 元素抗性", "Monster Damage Penetrates #% Elemental Resistances", "avoid", None),
]

JEWEL_SUBCATS = [
    {"id": "Emerald", "label": "翠绿珠宝", "label_en": "Emerald"},
    {"id": "Sapphire", "label": "蓝玉珠宝", "label_en": "Sapphire"},
    {"id": "Ruby", "label": "红玉珠宝", "label_en": "Ruby"},
    {"id": "Time-Lost", "label": "失落珠宝", "label_en": "Time-Lost"},
]

JEWEL_BASES = [
    {"id": "Emerald", "label": "翠绿珠宝", "label_en": "Emerald"},
    {"id": "Sapphire", "label": "蓝玉珠宝", "label_en": "Sapphire"},
    {"id": "Ruby", "label": "红玉珠宝", "label_en": "Ruby"},
    {"id": "Time-Lost Emerald", "label": "失落翠绿珠宝", "label_en": "Time-Lost Emerald"},
    {"id": "Time-Lost Sapphire", "label": "失落蓝玉珠宝", "label_en": "Time-Lost Sapphire"},
    {"id": "Time-Lost Ruby", "label": "失落红玉珠宝", "label_en": "Time-Lost Ruby"},
]

_JW_STAT_ROWS: list[tuple[str, str, str, str, str, int | None]] = [
    ("jw_crit_chance", "explicit.stat_587431675", "暴击率提高 #%", "#% increased Critical Hit Chance", "emerald", 12),
    ("jw_crit_dmg", "explicit.stat_3556824919", "暴击伤害加成提高 #%", "#% increased Critical Damage Bonus", "emerald", 15),
    ("jw_as", "explicit.stat_681332047", "攻击速度提高 #%", "#% increased Attack Speed", "emerald", 5),
    ("jw_ms", "explicit.stat_2250533757", "移动速度提高 #%", "#% increased Movement Speed", "emerald", 3),
    ("jw_evasion", "explicit.stat_2106365538", "闪避值提高 #%", "#% increased Evasion Rating", "emerald", 15),
    ("jw_proj_dmg", "explicit.stat_1839076647", "投射物伤害提高 #%", "#% increased Projectile Damage", "emerald", 15),
    ("jw_bow_dmg", "explicit.stat_4188894176", "弓类伤害提高 #%", "#% increased Damage with Bows", "emerald", 15),
    ("jw_bow_as", "explicit.stat_3759735052", "弓类攻击速度提高 #%", "#% increased Attack Speed with Bows", "emerald", 6),
    ("jw_xbow_dmg", "explicit.stat_427684353", "弩类伤害提高 #%", "#% increased Damage with Crossbows", "emerald", 15),
    ("jw_xbow_as", "explicit.stat_1135928777", "弩类攻击速度提高 #%", "#% increased Attack Speed with Crossbows", "emerald", 6),
    ("jw_light_dmg", "explicit.stat_2231156303", "闪电伤害提高 #%", "#% increased Lightning Damage", "emerald", 15),
    ("jw_elem_atk", "explicit.stat_387439868", "攻击元素伤害提高 #%", "#% increased Elemental Damage with Attacks", "emerald", 15),
    ("jw_mana_kill", "explicit.stat_1604736568", "击杀恢复 #% 最大魔力", "Recover #% of maximum Mana on Kill (Jewel)", "emerald", 2),
    ("jw_shock_ch", "explicit.stat_293638271", "感电几率提高 #%", "#% increased chance to Shock", "emerald", 15),
    ("jw_es_max", "explicit.stat_2482852589", "最大能量护盾提高 #%", "#% increased maximum Energy Shield", "sapphire", 14),
    ("jw_spell_dmg", "explicit.stat_2974417149", "法术伤害提高 #%", "#% increased Spell Damage", "sapphire", 15),
    ("jw_cast_spd", "explicit.stat_2891184298", "施法速度提高 #%", "#% increased Cast Speed", "sapphire", 5),
    ("jw_mana_regen", "explicit.stat_789117908", "魔力回复速度提高 #%", "#% increased Mana Regeneration Rate", "sapphire", 15),
    ("jw_spell_crit", "explicit.stat_737908626", "法术暴击率提高 #%", "#% increased Critical Hit Chance for Spells", "sapphire", 15),
    ("jw_spell_cdmg", "explicit.stat_274716455", "法术暴击伤害加成提高 #%", "#% increased Critical Spell Damage Bonus", "sapphire", 15),
    ("jw_cold_dmg", "explicit.stat_3291658075", "冰霜伤害提高 #%", "#% increased Cold Damage", "sapphire", 15),
    ("jw_chaos_dmg", "explicit.stat_736967255", "混沌伤害提高 #%", "#% increased Chaos Damage", "sapphire", 15),
    ("jw_elem_dmg", "explicit.stat_3141070085", "元素伤害提高 #%", "#% increased Elemental Damage", "sapphire", 15),
    ("jw_es_rech", "explicit.stat_2339757871", "能量护盾充能速度提高 #%", "#% increased Energy Shield Recharge Rate", "sapphire", 15),
    ("jw_es_start", "explicit.stat_1782086450", "能量护盾开始充能加快 #%", "#% faster start of Energy Shield Recharge", "sapphire", 12),
    ("jw_min_dmg", "explicit.stat_1589917703", "召唤物伤害提高 #%", "Minions deal #% increased Damage", "sapphire", 15),
    ("jw_min_spd", "explicit.stat_3091578504", "召唤物攻速与施法速度提高 #%", "Minions have #% increased Attack and Cast Speed", "sapphire", 6),
    ("jw_min_crit", "explicit.stat_491450213", "召唤物暴击率提高 #%", "Minions have #% increased Critical Hit Chance", "sapphire", 15),
    ("jw_min_cdmg", "explicit.stat_1854213750", "召唤物暴击伤害加成提高 #%", "Minions have #% increased Critical Damage Bonus", "sapphire", 15),
    ("jw_min_life", "explicit.stat_770672621", "召唤物最大生命提高 #%", "Minions have #% increased maximum Life", "sapphire", 12),
    ("jw_armour", "explicit.stat_2866361420", "护甲提高 #%", "#% increased Armour", "ruby", 15),
    ("jw_block", "explicit.stat_4147897060", "格挡几率提高 #%", "#% increased Block chance", "ruby", 5),
    ("jw_melee_dmg", "explicit.stat_1002362373", "近战伤害提高 #%", "#% increased Melee Damage", "ruby", 15),
    ("jw_atk_dmg", "explicit.stat_2843214518", "攻击伤害提高 #%", "#% increased Attack Damage", "ruby", 15),
    ("jw_atk_crit", "explicit.stat_2194114101", "攻击暴击率提高 #%", "#% increased Critical Hit Chance for Attacks", "ruby", 15),
    ("jw_atk_cdmg", "explicit.stat_3714003708", "攻击暴击伤害加成提高 #%", "#% increased Critical Damage Bonus for Attack Damage", "ruby", 15),
    ("jw_phys_dmg", "explicit.stat_1310194496", "全域物理伤害提高 #%", "#% increased Global Physical Damage", "ruby", 15),
    ("jw_fire_dmg", "explicit.stat_3962278098", "火焰伤害提高 #%", "#% increased Fire Damage", "ruby", 15),
    ("jw_life_regen", "explicit.stat_44972811", "生命回复速度提高 #%", "#% increased Life Regeneration rate", "ruby", 12),
    ("jw_life_kill", "explicit.stat_2023107756", "击杀恢复 #% 最大生命", "Recover #% of maximum Life on Kill", "ruby", 2),
    ("jw_stun_build", "explicit.stat_239367161", "晕眩累积提高 #%", "#% increased Stun Buildup", "ruby", 15),
    ("jw_rage_hit", "explicit.stat_2258007247", "击中获得 # 点怒火", "Gain # Rage on Hit", "ruby", 1),
    ("jw_max_rage", "explicit.stat_1181501418", "最大怒火 +#", "# to Maximum Rage", "ruby", 3),
    ("jw_rare_hit", "explicit.stat_1852872083", "对稀有和传奇敌人击中伤害提高 #%", "#% increased Damage with Hits against Rare and Unique Enemies", "ruby", 15),
    ("tl_rad_med", "explicit.stat_3891355829|1", "范围升级为中等", "Upgrades Radius to Medium", "time_lost", None),
    ("tl_rad_lrg", "explicit.stat_3891355829|2", "范围升级为大型", "Upgrades Radius to Large", "time_lost", None),
    ("tl_small_eff", "explicit.stat_1060572482", "范围内小天赋点效果提高 #%", "#% increased Effect of Small Passive Skills in Radius", "time_lost", 15),
    ("tl_s_es", "explicit.stat_3665922113", "范围内小天赋额外提供 #% 最大能量护盾", "Small Passive Skills in Radius also grant #% increased maximum Energy Shield", "time_lost", 2),
    ("tl_s_spell", "explicit.stat_1137305356", "范围内小天赋额外提供 #% 法术伤害", "Small Passive Skills in Radius also grant #% increased Spell Damage", "time_lost", 3),
    ("tl_s_light", "explicit.stat_2768899959", "范围内小天赋额外提供 #% 闪电伤害", "Small Passive Skills in Radius also grant #% increased Lightning Damage", "time_lost", 3),
    ("tl_s_cold", "explicit.stat_2442527254", "范围内小天赋额外提供 #% 冰霜伤害", "Small Passive Skills in Radius also grant #% increased Cold Damage", "time_lost", 3),
    ("tl_s_proj", "explicit.stat_455816363", "范围内小天赋额外提供 #% 投射物伤害", "Small Passive Skills in Radius also grant #% increased Projectile Damage", "time_lost", 3),
    ("tl_s_bow", "explicit.stat_945774314", "范围内小天赋额外提供 #% 弓类伤害", "Small Passive Skills in Radius also grant #% increased Damage with Bows", "time_lost", 3),
    ("tl_s_melee", "explicit.stat_1337740333", "范围内小天赋额外提供 #% 近战伤害", "Small Passive Skills in Radius also grant #% increased Melee Damage", "time_lost", 3),
    ("tl_s_phys", "explicit.stat_1417267954", "范围内小天赋额外提供 #% 全域物理伤害", "Small Passive Skills in Radius also grant #% increased Global Physical Damage", "time_lost", 3),
    ("tl_s_min", "explicit.stat_2954360902", "范围内小天赋额外提供召唤物 #% 伤害", "Small Passive Skills in Radius also grant Minions deal #% increased Damage", "time_lost", 3),
    ("tl_n_cdmg", "explicit.stat_2359002191", "范围内核心天赋额外提供 #% 暴击伤害加成", "Notable Passive Skills in Radius also grant #% increased Critical Damage Bonus", "time_lost", 8),
    ("tl_n_crit", "explicit.stat_2077117738", "范围内核心天赋额外提供 #% 暴击率", "Notable Passive Skills in Radius also grant #% increased Critical Hit Chance", "time_lost", 8),
    ("tl_n_as", "explicit.stat_2822644689", "范围内核心天赋额外提供 #% 攻击速度", "Notable Passive Skills in Radius also grant #% increased Attack Speed", "time_lost", 3),
    ("tl_n_cs", "explicit.stat_1022759479", "范围内核心天赋额外提供 #% 施法速度", "Notable Passive Skills in Radius also grant #% increased Cast Speed", "time_lost", 3),
    ("tl_n_scrit", "explicit.stat_2704905000", "范围内核心天赋额外提供 #% 法术暴击率", "Notable Passive Skills in Radius also grant #% increased Critical Hit Chance for Spells", "time_lost", 8),
]


def _to_stat_dict(rows: list[tuple[str, str, str, str, str, int | None]]) -> list[dict[str, Any]]:
    return [
        {"key": k, "stat_id": sid, "label": zh, "label_en": en, "group": grp, "default_min": dmin}
        for k, sid, zh, en, grp, dmin in rows
    ]


def _fmt_mod(meta_item: dict[str, Any], lo: int | float | None, hi: int | float | None = None, *, exclude: bool = False) -> dict[str, Any]:
    label = meta_item["label"]
    if exclude:
        disp = f"排除：{label}"
    elif lo is not None and "#" in label:
        disp = label.replace("#", f"≥{lo}")
    elif lo is not None:
        disp = f"{label} ≥{lo}"
    else:
        disp = label
    return {
        "key": meta_item["key"],
        "label": label,
        "label_en": meta_item["label_en"],
        "stat_id": meta_item["stat_id"],
        "display": disp,
        "min": lo,
        "max": hi,
    }


def _make_entry(
    *, eid: str, cat: str, sub: str, sub_zh: str, title: str, title_en: str, subt: str,
    tags: list[str], mods: list[dict[str, Any]], query: dict[str, Any], score: int, base: str | None = None,
) -> dict[str, Any]:
    blob_parts = [eid, base, sub, sub_zh, title, title_en, subt, *tags, *(m["label"] for m in mods), *(m["label_en"] for m in mods)]
    return {
        "id": eid, "category": cat, "subcategory": sub, "subcategory_zh": sub_zh,
        "title": title, "title_en": title_en, "subtitle": subt, "tags": tags,
        "search_text": " ".join(str(x) for x in blob_parts if x).lower(), "mods": mods,
        "query_global": {"query": query, "sort": {"price": "asc"}},
        "query_cn": None, "snapshot_global": {"low": "参考实时", "mid": "", "value_c": score, "count": 0, "date": "curated-1.0"},
        "snapshot_cn": None, "is_custom": False,
    }


def _stat_flt(stat_map: dict[str, dict[str, Any]], key: str, lo: int | float | None) -> dict[str, Any]:
    flt: dict[str, Any] = {"id": stat_map[key]["stat_id"]}
    if lo is not None:
        flt["value"] = {"min": lo}
    return flt


# (id, sub, title, title_en, subtitle, tags, score, map_filters, and_mods, not_mods, corrupted)
# Official PoE2 1.0 map_filters: map_magic_monsters = Monster Effectiveness, map_rare_monsters = Monster Rarity
_WS_SPECS: list[tuple[Any, ...]] = [
    ("ws:exp_eff_70", "Expedition", "炸坟毕业纯高效能图 (效能≥70%)", "T15+ Pure Effectiveness 70%+", "炸坟高配冲刺 70%~86% 纯怪物效能图，市集核心高价货", ["炸坟", "高效能", "高价", "T15+"], 100, {"map_tier": {"min": 15}, "map_magic_monsters": {"min": 70}}, [], [], None),
    ("ws:exp_eff_50", "Expedition", "炸坟高能冲刺图 (效能≥50%)", "T15+ Monster Effectiveness 50%+", "炸坟核心吃效能乘区，T15+ 怪物效能≥50% 性价比高能底图", ["炸坟", "高效能", "T15+"], 96, {"map_tier": {"min": 15}, "map_magic_monsters": {"min": 50}}, [], [], None),
    ("ws:exp_jadom_corrupt", "Expedition", "炸坟贾多专刷已腐化高能图 (效能≥40%)", "T15+ Corrupted Effectiveness 40%+", "走贾多间谍之道必须瓦图：已腐化 + 怪物效能≥40% 排常见毒瘤", ["炸坟", "贾多", "已腐化", "效能"], 94, {"map_tier": {"min": 15}, "map_magic_monsters": {"min": 40}}, [], ["ws_max_res", "ws_less_rec", "ws_temp_chains_p"], "true"),
    ("ws:exp_eff_monrar", "Expedition", "炸坟中配稳刷图 (效能≥30% + 怪稀≥35%)", "T15+ Eff 30%+ & Monster Rarity 35%+", "中低配炸坟主力：双高怪物效能与怪物稀有度，稳刷不亏本", ["炸坟", "效能", "怪物稀有度"], 90, {"map_tier": {"min": 15}, "map_magic_monsters": {"min": 30}, "map_rare_monsters": {"min": 35}}, [], ["ws_max_res", "ws_less_rec"], None),
    ("ws:t16_eff_50", "T16", "T16 高怪物效能终局图 (效能≥50%)", "T16 High Effectiveness 50%+", "80 级怪物区域 + 高怪物效能，终局刷图与高物等掉落兼顾", ["T16", "高效能", "80级"], 98, {"map_tier": {"min": 16}, "map_magic_monsters": {"min": 50}}, [], [], None),
    ("ws:t16_eff_monrar", "T16", "T16 效能+怪物稀有度双高图", "T16 Eff 25%+ & Monster Rarity 35%+", "T16 怪物效能≥25% + 怪物稀有度≥35%，通货底材产出稳定", ["T16", "效能", "怪物稀有度"], 93, {"map_tier": {"min": 16}, "map_magic_monsters": {"min": 25}, "map_rare_monsters": {"min": 35}}, [], [], None),
    ("ws:t16_iir_pack", "T16", "T16 高IIR+高群规模终局图", "T16 IIR 40%+ & Pack Size 20%+", "T16 物品稀有度≥40% + 怪物群规模≥20% + 引路石掉落≥70%", ["T16", "IIR", "怪群"], 91, {"map_tier": {"min": 16}, "map_iir": {"min": 40}, "map_packsize": {"min": 20}, "map_bonus": {"min": 70}}, [], [], None),
    ("ws:t16_corrupt_eff", "T16", "T16 已腐化高效能+怪稀冲刺图", "T16 Corrupted Eff 30%+ & MonRarity 30%+", "已腐化 T16 双收益高能图，适合顶配清图与瓦图大师策略", ["T16", "腐化", "效能", "怪稀"], 92, {"map_tier": {"min": 16}, "map_magic_monsters": {"min": 30}, "map_rare_monsters": {"min": 30}}, [], [], "true"),
    ("ws:mf_monrar_65", "MF", "T15+ 极限怪物稀有度图 (怪稀≥65%)", "T15+ Extreme Monster Rarity 65%+", "纯堆怪物稀有度≥65%，放大黄怪与机制怪掉落品质", ["MF", "怪物稀有度", "T15+"], 95, {"map_tier": {"min": 15}, "map_rare_monsters": {"min": 65}}, [], [], None),
    ("ws:mf_iir_60", "MF", "T15+ 高物品稀有度打宝图 (IIR≥60%)", "T15+ High Item Rarity 60%+", "T15+ 顶栏物品稀有度≥60%，配合打宝装高效刷通货传奇", ["MF", "IIR", "T15+"], 89, {"map_tier": {"min": 15}, "map_iir": {"min": 60}}, [], [], None),
    ("ws:mf_iir_monrar", "MF", "T15+ 双稀有打宝图 (IIR≥40% + 怪稀≥40%)", "T15+ Dual Rarity (IIR 40%+ & MonRar 40%+)", "物品稀有度与怪物稀有度双高叠加，泛用性极强的打宝底图", ["MF", "双稀有", "IIR"], 88, {"map_tier": {"min": 15}, "map_iir": {"min": 40}, "map_rare_monsters": {"min": 40}}, [], [], None),
    ("ws:mf_iir_pack", "MF", "T15+ 高IIR+高群规模速刷图", "T15+ IIR 45%+ & Pack Size 25%+", "物品稀有度≥45% 配怪物群规模≥25%，适合裂隙/迷雾清屏", ["MF", "IIR", "怪群"], 87, {"map_tier": {"min": 15}, "map_iir": {"min": 45}, "map_packsize": {"min": 25}}, [], [], None),
    ("ws:mf_pack_40", "MF", "T15+ 极限怪物群规模图 (怪群≥40%)", "T15+ Extreme Pack Size 40%+", "怪物群规模≥40%，裂隙/深渊/仪式机制怪数量拉满", ["MF", "怪群", "裂隙"], 86, {"map_tier": {"min": 15}, "map_packsize": {"min": 40}}, [], [], None),
    ("ws:safe_exp_eff_40", "SafeFarm", "T15+ 无毒高效能安全图 (效能≥40%)", "T15+ Safe Effectiveness 40%+ (No Toxic)", "屏蔽降最大抗/降回复/时空锁链/元素穿透，炸坟稳刷高能图", ["安全", "炸坟", "高效能", "无毒词"], 92, {"map_tier": {"min": 15}, "map_magic_monsters": {"min": 40}}, [], ["ws_max_res", "ws_less_rec", "ws_temp_chains_p", "ws_mon_pen"], None),
    ("ws:safe_eff_monrar", "SafeFarm", "T15+ 无毒双高走量图 (效能≥25% + 怪稀≥30%)", "T15+ Safe Eff 25%+ & MonRar 30%+", "日常最顺手的走量主力图，过滤 4 大毒瘤词缀", ["安全", "无毒词", "走量"], 85, {"map_tier": {"min": 15}, "map_magic_monsters": {"min": 25}, "map_rare_monsters": {"min": 30}}, [], ["ws_max_res", "ws_less_rec", "ws_temp_chains_p", "ws_mon_pen"], None),
    ("ws:safe_iir_pack", "SafeFarm", "T15+ 无毒打宝图 (IIR≥45% + 怪群≥20%)", "T15+ Safe IIR 45%+ & Pack 20%+", "高 IIR 与怪群且屏蔽 4 毒瘤，轻松刷图不暴毙", ["安全", "无毒词", "IIR"], 84, {"map_tier": {"min": 15}, "map_iir": {"min": 45}, "map_packsize": {"min": 20}}, [], ["ws_max_res", "ws_less_rec", "ws_temp_chains_p", "ws_mon_pen"], None),
    ("ws:safe_t16_revive", "SafeFarm", "T16 安全多复活高效能图 (效能≥25%)", "T16 Safe Revives 2+ & Eff 25%+", "T16 保留 ≥2 次复活且过滤 4 毒瘤，冲级与稳刷兼顾", ["安全", "T16", "多复活"], 83, {"map_tier": {"min": 16}, "map_magic_monsters": {"min": 25}, "map_revives": {"min": 2}}, [], ["ws_max_res", "ws_less_rec", "ws_temp_chains_p", "ws_mon_pen"], None),
    ("ws:safe_pack_30", "SafeFarm", "T15+ 安全高群规模速刷图 (怪群≥30%)", "T15+ Safe Pack Size 30%+", "怪物群规模≥30% 且屏蔽 4 毒瘤与元素要害，极速清图", ["安全", "怪群", "速刷"], 81, {"map_tier": {"min": 15}, "map_packsize": {"min": 30}}, [], ["ws_max_res", "ws_less_rec", "ws_temp_chains_p", "ws_elem_weak_p"], None),
]

# (id, sub, base, title, title_en, subtitle, tags, score, mode, min_cnt, req_mods, pool_mods)
_JW_SPECS: list[tuple[Any, ...]] = [
    ("jw:em_crit_as_ms", "Emerald", "Emerald", "翠绿极品四选三：双爆+攻速+移速", "Emerald 3-of-4 Crit/AS/MS", "暴击+爆伤+攻速+移速 4选3，敏捷攻速流通用毕业", ["翠绿", "双爆", "移速", "4选3"], 98, "count", 3, [], [("jw_crit_chance", 12), ("jw_crit_dmg", 15), ("jw_as", 5), ("jw_ms", 3)]),
    ("jw:em_bow_proj", "Emerald", "Emerald", "翠绿弓箭手五选三：双爆+弓伤+弓速+投射", "Emerald 3-of-5 Bow/Proj Crit", "暴击/爆伤/弓伤/弓速/投射物伤害 5选3 高价组合", ["翠绿", "弓系", "投射物", "5选3"], 95, "count", 3, [], [("jw_crit_chance", 12), ("jw_crit_dmg", 15), ("jw_bow_dmg", 15), ("jw_bow_as", 6), ("jw_proj_dmg", 15)]),
    ("jw:em_light_elem", "Emerald", "Emerald", "翠绿闪电/元素攻击五选三", "Emerald 3-of-5 Lightning/Elem", "双爆+闪电伤+攻击元素伤+攻速 5选3，电弓/电矛核心", ["翠绿", "闪电", "攻击元素", "5选3"], 92, "count", 3, [], [("jw_crit_chance", 12), ("jw_crit_dmg", 15), ("jw_light_dmg", 15), ("jw_elem_atk", 15), ("jw_as", 5)]),
    ("jw:em_xbow_phys", "Emerald", "Emerald", "翠绿弩/物理暴击五选三", "Emerald 3-of-5 Crossbow/Phys", "双爆+弩伤+弩速+全域物理 5选3，雇佣兵/弩炮手优选", ["翠绿", "弩", "物理", "5选3"], 86, "count", 3, [], [("jw_crit_chance", 12), ("jw_crit_dmg", 15), ("jw_xbow_dmg", 15), ("jw_xbow_as", 6), ("jw_phys_dmg", 15)]),
    ("jw:em_ms_mana_ev", "Emerald", "Emerald", "翠绿速刷功能：移速+闪避+杀敌回蓝+双爆", "Emerald 3-of-4 MS/EV/ManaKill", "移速+闪避+击杀回蓝+暴击 4选3，高机动续航", ["翠绿", "移速", "击杀回蓝", "闪避"], 83, "count", 3, [], [("jw_ms", 3), ("jw_evasion", 15), ("jw_mana_kill", 2), ("jw_crit_chance", 12)]),
    ("jw:sap_es_spell_cast", "Sapphire", "Sapphire", "蓝玉ES法术四选三：护盾+法伤+施法+回蓝", "Sapphire 3-of-4 ES/Spell/Cast", "最大ES+法伤+施法速度+魔力回复 4选3，法系万金油", ["蓝玉", "能量护盾", "施法", "4选3"], 97, "count", 3, [], [("jw_es_max", 14), ("jw_spell_dmg", 15), ("jw_cast_spd", 5), ("jw_mana_regen", 15)]),
    ("jw:sap_es_spell_crit", "Sapphire", "Sapphire", "蓝玉双爆法系五选三：护盾+法爆+法爆伤", "Sapphire 3-of-5 ES/Spell Crit", "最大ES+法暴+法爆伤+施法+法伤 5选3 顶级法术珠宝", ["蓝玉", "法术双爆", "ES", "5选3"], 96, "count", 3, [], [("jw_es_max", 14), ("jw_spell_crit", 15), ("jw_spell_cdmg", 15), ("jw_cast_spd", 5), ("jw_spell_dmg", 15)]),
    ("jw:sap_cold_chaos", "Sapphire", "Sapphire", "蓝玉冰霜/混沌ES五选三", "Sapphire 3-of-5 Cold/Chaos ES", "最大ES+冰霜/混沌/元素伤+施法+法爆 5选3", ["蓝玉", "冰霜", "混沌", "5选3"], 89, "count", 3, [], [("jw_es_max", 14), ("jw_cold_dmg", 15), ("jw_chaos_dmg", 15), ("jw_elem_dmg", 15), ("jw_cast_spd", 5)]),
    ("jw:sap_minion_bis", "Sapphire", "Sapphire", "蓝玉召唤师毕业五选三", "Sapphire 3-of-5 Minion BiS", "最大ES+召唤伤+召唤攻速+召唤双爆 5选3 高需求", ["蓝玉", "召唤", "ES", "5选3"], 93, "count", 3, [], [("jw_es_max", 14), ("jw_min_dmg", 15), ("jw_min_spd", 6), ("jw_min_crit", 15), ("jw_min_cdmg", 15)]),
    ("jw:sap_es_defense", "Sapphire", "Sapphire", "蓝玉纯ES防御续航四选三", "Sapphire 3-of-4 ES Defense", "最大ES+充能启动+充能速度+回蓝 4选3，CI流必备", ["蓝玉", "ES充能", "防御", "4选3"], 88, "count", 3, [], [("jw_es_max", 14), ("jw_es_start", 12), ("jw_es_rech", 15), ("jw_mana_regen", 15)]),
    ("jw:rub_melee_crit", "Ruby", "Ruby", "红玉近战双爆四选三", "Ruby 3-of-4 Melee Crit", "近战伤+攻击暴击+攻击爆伤+攻速 4选3，高爆发近战", ["红玉", "近战", "双爆", "4选3"], 94, "count", 3, [], [("jw_melee_dmg", 15), ("jw_atk_crit", 15), ("jw_atk_cdmg", 15), ("jw_as", 5)]),
    ("jw:rub_fire_rage", "Ruby", "Ruby", "红玉火焰/怒火战士五选三", "Ruby 3-of-5 Fire & Rage", "火焰伤+攻击伤+击中怒火+最大怒火+攻击爆伤 5选3", ["红玉", "火焰", "怒火", "5选3"], 90, "count", 3, [], [("jw_fire_dmg", 15), ("jw_atk_dmg", 15), ("jw_rage_hit", 1), ("jw_max_rage", 3), ("jw_atk_cdmg", 15)]),
    ("jw:rub_armour_block", "Ruby", "Ruby", "红玉护甲格挡防御四选三", "Ruby 3-of-4 Armour/Block", "护甲+格挡几率+生命回复+物理伤 4选3，盾战硬核优选", ["红玉", "护甲", "格挡", "4选3"], 87, "count", 3, [], [("jw_armour", 15), ("jw_block", 5), ("jw_life_regen", 12), ("jw_phys_dmg", 15)]),
    ("jw:rub_phys_stun", "Ruby", "Ruby", "红玉物理晕眩Boss向四选三", "Ruby 3-of-4 Phys/Stun/Boss", "全域物理+近战伤+晕眩累积+对稀有/传奇增伤 4选3", ["红玉", "物理", "晕眩", "攻坚"], 84, "count", 3, [], [("jw_phys_dmg", 15), ("jw_melee_dmg", 15), ("jw_stun_build", 15), ("jw_rare_hit", 15)]),
    ("jw:rub_sustain_tank", "Ruby", "Ruby", "红玉续航生存四选三", "Ruby 3-of-4 Tank Sustain", "护甲+格挡+击杀回血+最大怒火 4选3，稳刷攻坚", ["红玉", "续航", "击杀回血", "格挡"], 81, "count", 3, [], [("jw_armour", 15), ("jw_block", 5), ("jw_life_kill", 2), ("jw_max_rage", 3)]),
    ("jw:tl_sap_lrg_es", "Time-Lost", "Time-Lost Sapphire", "失落蓝玉·大范围ES+小天赋效果", "Time-Lost Sapphire Large ES", "大范围 + 小天赋效果提高 + 小天赋额外最大ES，天价极品", ["失落", "蓝玉", "大范围", "ES"], 100, "and", 0, [], [("tl_rad_lrg", None), ("tl_small_eff", 15), ("tl_s_es", 2)]),
    ("jw:tl_sap_lrg_spell", "Time-Lost", "Time-Lost Sapphire", "失落蓝玉·大范围法术/施法/法爆", "Time-Lost Sapphire Large Spell", "大范围必带 + 范围内法伤/施法/法爆/召唤伤 4选2", ["失落", "蓝玉", "大范围", "法术"], 96, "combo", 2, [("tl_rad_lrg", None)], [("tl_s_spell", 3), ("tl_n_cs", 3), ("tl_n_scrit", 8), ("tl_s_min", 3)]),
    ("jw:tl_em_lrg_bow", "Time-Lost", "Time-Lost Emerald", "失落翠绿·大范围弓/投射/双爆", "Time-Lost Emerald Large Bow/Crit", "大范围必带 + 范围内投射/弓/闪电/核心双爆攻速 5选2", ["失落", "翠绿", "大范围", "弓系"], 97, "combo", 2, [("tl_rad_lrg", None)], [("tl_s_proj", 3), ("tl_s_bow", 3), ("tl_s_light", 3), ("tl_n_cdmg", 8), ("tl_n_as", 3)]),
    ("jw:tl_rub_lrg_melee", "Time-Lost", "Time-Lost Ruby", "失落红玉·大范围近战/物理/爆伤", "Time-Lost Ruby Large Melee/Phys", "大范围必带 + 范围内近战/物理/核心双爆攻速 4选2", ["失落", "红玉", "大范围", "近战"], 93, "combo", 2, [("tl_rad_lrg", None)], [("tl_s_melee", 3), ("tl_s_phys", 3), ("tl_n_cdmg", 8), ("tl_n_as", 3)]),
    ("jw:tl_any_med_eff", "Time-Lost", None, "失落通用·中范围+小天赋效果+核心暴击", "Time-Lost Any Medium + Effect", "不限底材：中等范围 + 小天赋效果提高 + 核心暴击率", ["失落", "中范围", "小天赋效果", "通用"], 85, "and", 0, [], [("tl_rad_med", None), ("tl_small_eff", 15), ("tl_n_crit", 8)]),
]


def _build_waystone_entries(stat_map: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    sub_zh = {s["id"]: s["label"] for s in WAYSTONE_SUBCATS}
    out: list[dict[str, Any]] = []
    for eid, sub, title, title_en, subt, tags, score, mf, and_mods, not_mods, corrupted in _WS_SPECS:
        groups: list[dict[str, Any]] = [{"type": "and", "filters": [_stat_flt(stat_map, k, lo) for k, lo in and_mods]}]
        if not_mods:
            groups.append({"type": "not", "filters": [{"id": stat_map[k]["stat_id"]} for k in not_mods]})
        filters: dict[str, Any] = {
            "type_filters": {"filters": {"category": {"option": "map.waystone"}, "rarity": {"option": "nonunique"}}},
            "map_filters": {"filters": mf},
            "trade_filters": {"filters": {"collapse": {"option": "true"}}},
        }
        if corrupted:
            filters["misc_filters"] = {"filters": {"corrupted": {"option": corrupted}}}
        _mf_labels = {
            "map_tier": ("地图阶级", "Waystone Tier", "T"),
            "map_magic_monsters": ("怪物效能", "Monster Effectiveness", "%"),
            "map_rare_monsters": ("怪物稀有度", "Monster Rarity", "%"),
            "map_iir": ("物品稀有度", "Item Rarity", "%"),
            "map_packsize": ("怪物群规模", "Pack Size", "%"),
            "map_bonus": ("引路石掉落", "Waystone Drop", "%"),
            "map_revives": ("剩余复活次数", "Revives Available", "次"),
        }
        mf_mods: list[dict[str, Any]] = []
        for mk, mv in mf.items():
            if mk in _mf_labels and isinstance(mv, dict) and mv.get("min") is not None:
                zh_l, en_l, unit = _mf_labels[mk]
                lo = mv["min"]
                disp = f"≥T{lo}" if unit == "T" else f"≥{lo}{unit}"
                mf_mods.append({"key": mk, "label": zh_l, "label_en": en_l, "stat_id": "", "display": disp, "min": lo, "max": mv.get("max")})
        if corrupted == "true":
            mf_mods.append({"key": "corrupted", "label": "腐化状态", "label_en": "Corrupted", "stat_id": "", "display": "已腐化", "min": None, "max": None})
        mods = mf_mods + [_fmt_mod(stat_map[k], lo) for k, lo in and_mods] + [_fmt_mod(stat_map[k], None, exclude=True) for k in not_mods]
        out.append(_make_entry(eid=eid, cat="waystone", sub=sub, sub_zh=sub_zh[sub], title=title, title_en=title_en, subt=subt, tags=tags, mods=mods,
                               query={"status": {"option": "securable"}, "filters": filters, "stats": groups}, score=score))
    return out


def _build_jewel_entries(stat_map: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    sub_zh = {s["id"]: s["label"] for s in JEWEL_SUBCATS}
    out: list[dict[str, Any]] = []
    for eid, sub, base, title, title_en, subt, tags, score, mode, min_cnt, req, pool in _JW_SPECS:
        mods = [_fmt_mod(stat_map[k], lo) for k, lo in (req + pool)]
        if mode == "count":
            groups = [{"type": "count", "filters": [_stat_flt(stat_map, k, lo) for k, lo in pool], "value": {"min": min_cnt}}]
        elif mode == "combo":
            groups = [{"type": "and", "filters": [_stat_flt(stat_map, k, lo) for k, lo in req]},
                      {"type": "count", "filters": [_stat_flt(stat_map, k, lo) for k, lo in pool], "value": {"min": min_cnt}}]
        else:
            groups = [{"type": "and", "filters": [_stat_flt(stat_map, k, lo) for k, lo in (req + pool)]}]
        q: dict[str, Any] = {
            "status": {"option": "securable"},
            "filters": {"type_filters": {"filters": {"category": {"option": "jewel"}, "rarity": {"option": "nonunique"}}},
                        "trade_filters": {"filters": {"collapse": {"option": "true"}}}},
            "stats": groups,
        }
        if base:
            q["type"] = base
        out.append(_make_entry(eid=eid, cat="jewel", sub=sub, sub_zh=sub_zh[sub], title=title, title_en=title_en, subt=subt, tags=tags, mods=mods, query=q, score=score, base=base))
    return out


def generate_waystones_and_jewels(data_dir: Path) -> dict[str, Any]:
    """Generate curated Waystones & Jewels catalogs and metadata JSON files."""
    out_dir = Path(data_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ws_stats = _to_stat_dict(_WS_STAT_ROWS)
    jw_stats = _to_stat_dict(_JW_STAT_ROWS)
    ws_map = {s["key"]: s for s in ws_stats}
    jw_map = {s["key"]: s for s in jw_stats}

    cat_ws = _build_waystone_entries(ws_map)
    meta_ws = {"subcategories": WAYSTONE_SUBCATS, "map_filter_defs": WAYSTONE_FILTER_DEFS, "stats": ws_stats}
    cat_jw = _build_jewel_entries(jw_map)
    meta_jw = {"subcategories": JEWEL_SUBCATS, "bases": JEWEL_BASES, "stats": jw_stats}

    for fname, payload in (
        ("catalog_waystones.json", cat_ws),
        ("meta_waystones.json", meta_ws),
        ("catalog_jewels.json", cat_jw),
        ("meta_jewels.json", meta_jw),
    ):
        (out_dir / fname).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    return {"waystones": len(cat_ws), "waystone_stats": len(ws_stats), "jewels": len(cat_jw), "jewel_stats": len(jw_stats)}


if __name__ == "__main__":
    summary = generate_waystones_and_jewels(DEFAULT_DATA_DIR)
    official = json.loads(OFFICIAL_STATS_PATH.read_text(encoding="utf-8"))
    official_ids = {e["id"] for grp in official.values() for e in grp}
    checked: set[str] = set()
    for fname in ("catalog_waystones.json", "meta_waystones.json", "catalog_jewels.json", "meta_jewels.json"):
        obj = json.loads((DEFAULT_DATA_DIR / fname).read_text(encoding="utf-8"))
        stack: list[Any] = [obj]
        while stack:
            cur = stack.pop()
            if isinstance(cur, dict):
                for k, v in cur.items():
                    if k in ("stat_id", "id") and isinstance(v, str) and ("." in v):
                        assert v in official_ids, f"Unknown stat_id {v!r} in {fname}"
                        checked.add(v)
                    else:
                        stack.append(v)
            elif isinstance(cur, list):
                stack.extend(cur)
    print(f"Generated: {summary} | Verified {len(checked)} unique stat_ids 100% in trade2_official_stats.json")
