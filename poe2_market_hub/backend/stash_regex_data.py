"""PoE2 仓库搜索正则：三语词表、底材映射与数值范围辅助。"""

from __future__ import annotations

import re
from typing import Final

REGEX_MAX_LEN: Final[int] = 250
CLIENT_MODES: Final[tuple[str, ...]] = ("shss", "cn", "en")
CLIENT_MODE_LABELS: Final[dict[str, str]] = {
    "shss": "SHSS 简中补丁（底繁显简）",
    "cn": "官方国服简中",
    "en": "国际服英文",
}

# (stat_id): (shss_token, cn_token, en_token)
_STAT_TRIPLES: Final[dict[str, tuple[str, str, str]]] = {
    # 通用碑牌 & 引路石共享词条
    "explicit.stat_2065500219": ("怪物的效用", "怪物的效能", "Effectiveness"),
    "explicit.stat_3793155082": ("稀有怪物數量", "稀有怪物数量", "Rare Monsters"),
    "explicit.stat_2017682521": ("怪物群大小", "怪物群规模", "Pack Size"),
    "explicit.stat_2306002879": ("物品稀有度", "物品的稀有度", "Rarity of Items"),
    "explicit.stat_4142653832": ("怪物稀有度", "怪物稀有度", "Monster Rarity"),
    "explicit.stat_57434274": ("經驗", "经验值", "Experience"),
    "explicit.stat_1276056105": ("金幣", "金币", "Gold"),
    "explicit.stat_3873704640": ("魔法怪物", "魔法怪物", "Magic Monsters"),
    "explicit.stat_231864447": ("稀有箱子", "稀有宝箱", "Rare Chest"),
    "explicit.stat_2777224821": ("換界石數量", "引路石数量", "Quantity of Waystones"),
    "explicit.stat_689816330": ("神殿", "神龛", "Shrines"),
    "explicit.stat_1468737867": ("額外.*神殿", "额外的神龛", "additional Shrine"),
    "explicit.stat_4279535856": ("保險箱", "保险箱", "Strongboxes"),
    "explicit.stat_3240183538": ("額外.*保險箱", "额外的保险箱", "additional Strongbox"),
    "explicit.stat_1825943485": ("精髓", "精华", "Essences"),
    "explicit.stat_395808938": ("額外.*精髓", "额外的精华", "additional Essence"),
    "explicit.stat_2162684861": ("額外.*精髓", "额外的精华", "additional Essence"),
    "explicit.stat_3815617979": ("阿茲莫里魂靈", "阿兹莫里之灵", "Azmeri Spirit"),
    "explicit.stat_358129101": ("阿茲莫里魂靈", "阿兹莫里之灵", "Azmeri Spirit"),
    "explicit.stat_775597083": ("阿茲莫里魂靈", "阿兹莫里之灵", "Azmeri Spirit"),
    "explicit.stat_1352729973": ("盜賊流亡者", "盗贼流放者", "Rogue Exile"),
    "explicit.stat_3550168289": ("盜賊流亡者", "盗贼流放者", "Rogue Exile"),
    "explicit.stat_2839545956": ("召喚法陣", "召唤法阵", "Summoning Circle"),
    "explicit.stat_267210597": ("召喚法陣", "召唤法阵", "Summoning Circle"),
    "explicit.stat_588512487": ("額外變動詞綴", "额外.*随机词缀", "additional random Modifier"),
    "explicit.stat_3371085671": ("傳奇怪物.*額外", "传奇怪物额外", "Unique Monsters have"),
    # 炸坟（先祖秘藏）石板
    "explicit.stat_3653794255": ("額外一個維里西姆", "额外.*维金残片", "additional Verisium Remnant"),
    "explicit.stat_779964546": ("複製地圖中的符文", "复制符文怪物", "Duplicate Runic"),
    "explicit.stat_3871299443": ("額外符文詞綴", "额外.*符文词缀", "additional Runic Modifier"),
    "explicit.stat_1083387327": ("探險日誌", "日志数量", "Logbooks"),
    "explicit.stat_1640965354": ("符文怪物印記", "符文怪物标记", "Runic Monster Markers"),
    "explicit.stat_3520418269": ("掉落的維里西姆", "掉落的维金", "increased Verisium"),
    "explicit.stat_1109460697": ("維里西姆守望", "维金哨兵", "Verisium Sentry"),
    "explicit.stat_1183698646": ("封存於冰霜", "坚冰包裹", "encased in ice"),
    "explicit.stat_2852112245": ("瓦爾遺物", "瓦尔遗物", "Vaal Relic"),
    "explicit.stat_2905096233": ("探險怪物稀有度", "先祖秘藏怪物稀有度", "Expedition Monster Rarity"),
    "explicit.stat_3039133122": ("炸藥的範圍", "爆炸范围", "Explosive Area"),
    "explicit.stat_181823691": ("埋藏的保險箱", "埋藏的保险箱", "buried Strongbox"),
    # 深渊石板
    "explicit.stat_2890355696": ("4道額外深淵", "四个深渊", "four additional Abysses"),
    "explicit.stat_1070816711": ("額外.*深淵", "额外包含一个深渊", "additional Abyss"),
    "explicit.stat_243380454": ("深淵.*稀有怪物", "深渊额外生成", "spawned from Abysses"),
    "explicit.stat_944630113": ("深淵.*怪物數量", "深渊生成的怪物", "Abysses.*Monsters"),
    "explicit.stat_664606484": ("深淵怪物的?效用", "深渊怪物的效能", "Abyssal Monsters.*Effectiveness"),
    "explicit.stat_1710200734": ("褻瀆通貨", "渎灵通货", "Desecrated Currency"),
    "explicit.stat_4256531808": ("深淵坑洞", "深渊巨坑.*奖励", "Abyss Pits.*Rewards"),
    "explicit.stat_2722831300": ("(無盡|絕望)深淵", "绝望深渊", "Abyssal Depths"),
    "explicit.stat_2789248444": ("深淵詞綴", "深渊词缀", "Abyssal Modifiers"),
    # 裂隙 / 迷雾 / 仪式 / 霸主 / 神庙石板
    "explicit.stat_1210760818": ("裂痕.*怪物群", "裂隙.*怪物群", "Breaches.*Pack Size"),
    "explicit.stat_3762913035": ("不穩定裂痕", "不稳定裂隙", "Unstable Breaches"),
    "explicit.stat_2895378479": ("稀有裂痕怪物的效用", "稀有裂隙怪物的效能", "Rare Breach Monsters"),
    "explicit.stat_472809816": ("胎贈", "孕育赠礼", "Wombgifts"),
    "explicit.stat_2778285247": ("巢裔之血", "虫巢之血", "Hiveblood"),
    "explicit.stat_900933517": ("裂鏡碎片", "破溃之镜碎片", "Mirror Shards"),
    "explicit.stat_551040294": ("破碎之鏡", "破溃之镜数量", "Fracturing Mirrors"),
    "explicit.stat_3836551197": ("幻像斷片", "拟像裂片", "Simulacrum Splinters"),
    "explicit.stat_3465791711": ("譫妄怪物.*怪物群", "迷雾怪物.*怪物群", "Delirium Monsters.*Pack"),
    "explicit.stat_1769611692": ("譫妄程度", "亢奋度", "Deliriousness"),
    "explicit.stat_120737942": ("額外重骰", "额外重置恩典", "rerolling Favours"),
    "explicit.stat_4219853180": ("預兆", "预兆", "Omens"),
    "explicit.stat_159726667": ("貢禮", "贡品", "Tribute"),
    "explicit.stat_2282052746": ("重骰.*貢禮", "重置恩典.*贡品", "Rerolling.*Tribute"),
    "explicit.stat_1345835998": ("祭祀神壇所需的貢禮", "延时恩典.*贡品", "Deferring.*Tribute"),
    "explicit.stat_937291386": ("不消耗貢禮", "不消耗贡品", "no Tribute"),
    "explicit.stat_3119172063": ("地圖頭目.*物品數量", "首领掉落的物品数量", "Quantity of Items dropped by Map Bosses"),
    "explicit.stat_4255069232": ("地圖頭目.*稀有度", "首领掉落的物品稀有度", "Rarity of Items dropped by Map Bosses"),
    "explicit.stat_1457896329": ("地圖頭目.*換界石", "首领掉落的引路石", "Waystones dropped by Map Bosses"),
    "explicit.stat_3860150265": ("地圖頭目.*經驗", "首领提供的经验", "Map Bosses grant"),
    "explicit.stat_1940774881": ("瓦爾烽塔.*額外水晶", "瓦尔灯塔.*额外的水晶", "additional Crystal"),
    "explicit.stat_890040946": ("瓦爾烽塔.*怪物群", "瓦尔灯塔.*怪物群", "Vaal Beacons.*Pack"),
    "explicit.stat_3294218801": ("瓦爾烽塔.*額外", "瓦尔灯塔.*额外怪物群", "extra pack.*Vaal Beacons"),
    # 引路石专用正向与毒瘤
    "explicit.stat_2390685262": ("物品數量", "物品数量", "Quantity of Items"),
    "explicit.stat_2550456553": ("稀有怪物有1個額外詞綴", "稀有怪物额外", "Rare Monsters have.*Modifier"),
    "explicit.stat_3732878551": ("滿溢機率.*額外詞綴", "超越几率.*额外词缀", "Surpassing.*Modifier"),
    "enchant.stat_1715784068": ("譫妄為", "迷雾状态", "Delirious"),
    "explicit.stat_1629357380": ("時空鎖鏈", "时空锁链", "Temporal Chains"),
    "explicit.stat_554690751": ("元素要害", "元素要害", "Elemental Weakness"),
    "explicit.stat_2029171424": ("衰弱", "衰弱", "Enfeeble"),
    "explicit.stat_4181072906": ("護盾恢復", "护盾回复", "Recovery Rate"),
    "explicit.stat_3376488707": ("最大抗", "最大抗性", "maximum Player"),
    "explicit.stat_1898978455": ("穿透", "穿透.*元素抗", "Penetrates"),
    # 常用珠宝词条
    "explicit.stat_587431675": ("暴[击擊]率", "暴击率", "Critical Hit Chance"),
    "explicit.stat_3556824919": ("暴擊傷害加成", "暴击伤害加成", "Critical Damage Bonus"),
    "explicit.stat_681332047": ("攻擊速度", "攻击速度", "Attack Speed"),
    "explicit.stat_2250533757": ("移動速度", "移动速度", "Movement Speed"),
    "explicit.stat_2106365538": ("閃避值", "闪避值", "Evasion Rating"),
    "explicit.stat_1839076647": ("投射物傷害", "投射物伤害", "Projectile Damage"),
    "explicit.stat_4188894176": ("弓.*傷害", "弓类伤害", "Damage with Bows"),
    "explicit.stat_3759735052": ("弓.*攻擊速度", "弓类攻击速度", "Attack Speed with Bows"),
    "explicit.stat_2231156303": ("閃電傷害", "闪电伤害", "Lightning Damage"),
    "explicit.stat_387439868": ("攻擊元素傷害", "攻击元素伤害", "Elemental Damage with Attacks"),
    "explicit.stat_2482852589": ("最大能量護盾", "最大能量护盾", "maximum Energy Shield"),
    "explicit.stat_2974417149": ("法[术術][伤傷]害", "法术伤害", "Spell Damage"),
    "explicit.stat_2891184298": ("施法速度", "施法速度", "Cast Speed"),
    "explicit.stat_789117908": ("魔力回復率", "魔力回复速度", "Mana Regeneration"),
    "explicit.stat_737908626": ("法術暴擊率", "法术暴击率", "Critical Hit Chance for Spells"),
    "explicit.stat_274716455": ("法術暴擊傷害", "法术暴击伤害", "Critical Spell Damage"),
    "explicit.stat_3291658075": ("冰冷傷害", "冰霜伤害", "Cold Damage"),
    "explicit.stat_736967255": ("混沌傷害", "混沌伤害", "Chaos Damage"),
    "explicit.stat_3141070085": ("元素傷害", "元素伤害", "Elemental Damage"),
    "explicit.stat_2339757871": ("能量護盾充能率", "能量护盾充能速度", "Energy Shield Recharge Rate"),
    "explicit.stat_1589917703": ("召喚物.*傷害", "召唤物伤害", "Minions deal"),
    "explicit.stat_3091578504": ("召喚物.*速度", "召唤物攻速", "Minions have.*Speed"),
    "explicit.stat_2866361420": ("護甲", "护甲", "increased Armour"),
    "explicit.stat_4147897060": ("格挡几率", "格挡几率", "Block chance"),
    "explicit.stat_1002362373": ("近[战戰][伤傷]害", "近战伤害", "Melee Damage"),
    "explicit.stat_2843214518": ("攻擊傷害", "攻击伤害", "Attack Damage"),
    "explicit.stat_1310194496": ("全域物理傷害", "全域物理伤害", "Global Physical Damage"),
    "explicit.stat_3962278098": ("火焰傷害", "火焰伤害", "Fire Damage"),
    "explicit.stat_1060572482": ("小型天賦.*效果", "小天赋点效果", "Effect of Small Passive"),
    # 补全碑牌剩余 16 条
    "explicit.stat_2889272422": ("高一等級的胎贈", "孕育赠礼高一级", "Wombgifts.*Level higher"),
    "explicit.stat_2433436306": ("統領．弗倫", "弗伦", "Marshal of Xesht"),
    "explicit.stat_28208665": ("延遲的恩惠之物", "延时恩典重现", "reappear.*sooner"),
    "explicit.stat_1031644647": ("復活的怪物.*魔法怪物", "复活的怪物.*魔法", "Revived Monsters.*Magic"),
    "explicit.stat_3979184174": ("復活的怪物.*稀有怪物", "复活的怪物.*稀有", "Revived Monsters.*Rare"),
    "explicit.stat_3963944561": ("首名出土的符文怪物", "首名出土.*符文怪物", "first unearthed Runic"),
    "explicit.stat_3226351972": ("消散前.*額外持續", "消散前额外持续", "before dissipating"),
    "explicit.stat_3350944114": ("譫妄迷霧消散速度", "迷雾消散速度", "dissipates"),
    "explicit.stat_2323782229": ("譫妄迷霧.*暫停", "迷雾.*暂停", "Delirium Mirror Timer"),
    "explicit.stat_3962960008": ("譫妄.*傳奇頭目", "迷雾.*传奇首领", "Delirium.*Unique Bosses"),
    "explicit.stat_3040603554": ("額外.*保險箱", "额外的保险箱", "additional Strongbox"),
    "explicit.stat_3042527515": ("額外.*神殿", "额外的神龛", "additional Shrine"),
    "explicit.stat_1359775981": ("一群額外怪物.*瓦爾烽塔", "额外怪物群.*瓦尔灯塔", "extra packs.*Vaal Beacons"),
    "explicit.stat_632698321": ("瓦爾烽塔召喚額外怪物", "瓦尔灯塔召唤额外怪物", "Vaal Beacons summon"),
    "explicit.stat_3937291366": ("瓦爾烽塔傳奇怪物", "瓦尔灯塔.*传奇怪物", "Vaal Beacon Unique"),
    "explicit.stat_2514439422": ("瓦爾烽塔的寶箱為稀有", "瓦尔灯塔宝箱为稀有", "Vaal Beacon Chests are Rare"),
    # 补全珠宝剩余 32 条（含十字弓/盛怒/失落珠宝）
    "explicit.stat_427684353": ("十字弓傷害", "弩类伤害", "Damage with Crossbows"),
    "explicit.stat_1135928777": ("十字弓攻擊速度", "弩类攻击速度", "Attack Speed with Crossbows"),
    "explicit.stat_1604736568": ("擊殺時恢復.*魔力", "击杀恢复.*魔力", "maximum Mana on Kill"),
    "explicit.stat_293638271": ("感電機率", "感电几率", "chance to Shock"),
    "explicit.stat_1782086450": ("能量護盾開始充能", "能量护盾开始充能", "start of Energy Shield Recharge"),
    "explicit.stat_491450213": ("召喚物的暴擊率", "召唤物暴击率", "Minions.*Critical Hit Chance"),
    "explicit.stat_1854213750": ("召喚物.*暴擊傷害加成", "召唤物暴击伤害加成", "Minions.*Critical Damage Bonus"),
    "explicit.stat_770672621": ("召喚物.*最大生命", "召唤物最大生命", "Minions.*maximum Life"),
    "explicit.stat_2194114101": ("攻擊暴擊率", "攻击暴击率", "Critical Hit Chance for Attacks"),
    "explicit.stat_3714003708": ("攻擊傷害的暴擊傷害加成", "攻击暴击伤害加成", "Critical Damage Bonus for Attack Damage"),
    "explicit.stat_44972811": ("生命回復率", "生命回复速度", "Life Regeneration rate"),
    "explicit.stat_2023107756": ("擊殺時恢復.*生命", "击杀恢复.*生命", "maximum Life on Kill"),
    "explicit.stat_239367161": ("暈眩累積", "晕眩累积", "Stun Buildup"),
    "explicit.stat_2258007247": ("擊中時獲得.*盛怒", "击中获得.*怒火", "Rage on Hit"),
    "explicit.stat_1181501418": ("最大盛怒", "最大怒火", "Maximum Rage"),
    "explicit.stat_1852872083": ("稀有和傳奇.*傷害", "对稀有和传奇.*伤害", "Hits against Rare and Unique"),
    "explicit.stat_3891355829|1": ("升級範圍至中", "范围升级为中等", "Upgrades Radius to Medium"),
    "explicit.stat_3891355829|2": ("升級範圍至大", "范围升级为大型", "Upgrades Radius to Large"),
    "explicit.stat_3665922113": ("小型天[赋賦].*最大能量護盾", "范围内小天赋.*最大能量护盾", "Small Passive.*maximum Energy Shield"),
    "explicit.stat_1137305356": ("小型天[赋賦].*法[术術][伤傷]害", "范围内小天赋.*法术伤害", "Small Passive.*Spell Damage"),
    "explicit.stat_2768899959": ("小型天[赋賦].*閃電傷害", "范围内小天赋.*闪电伤害", "Small Passive.*Lightning Damage"),
    "explicit.stat_2442527254": ("小型天[赋賦].*冰冷傷害", "范围内小天赋.*冰霜伤害", "Small Passive.*Cold Damage"),
    "explicit.stat_455816363": ("小型天[赋賦].*投射物傷害", "范围内小天赋.*投射物伤害", "Small Passive.*Projectile Damage"),
    "explicit.stat_945774314": ("小型天[赋賦].*弓.*傷害", "范围内小天赋.*弓类伤害", "Small Passive.*Damage with Bows"),
    "explicit.stat_1337740333": ("小型天[赋賦].*近[战戰][伤傷]害", "范围内小天赋.*近战伤害", "Small Passive.*Melee Damage"),
    "explicit.stat_1417267954": ("小型天[赋賦].*全域物理傷害", "范围内小天赋.*全域物理伤害", "Small Passive.*Global Physical Damage"),
    "explicit.stat_2954360902": ("小型天[赋賦].*召喚物.*傷害", "范围内小天赋.*召唤物.*伤害", "Small Passive.*Minions deal"),
    "explicit.stat_2359002191": ("核心天[赋賦].*暴擊傷害加成", "范围内核心天赋.*暴击伤害加成", "Notable Passive.*Critical Damage Bonus"),
    "explicit.stat_2077117738": ("核心天[赋賦].*暴[击擊]率", "范围内核心天赋.*暴击率", "Notable Passive.*Critical Hit Chance"),
    "explicit.stat_2822644689": ("核心天[赋賦].*攻擊速度", "范围内核心天赋.*攻击速度", "Notable Passive.*Attack Speed"),
    "explicit.stat_1022759479": ("核心天[赋賦].*施法速度", "范围内核心天赋.*施法速度", "Notable Passive.*Cast Speed"),
    "explicit.stat_2704905000": ("核心天[赋賦].*法術暴擊率", "范围内核心天赋.*法术暴击率", "Notable Passive.*Critical Hit Chance for Spells"),
    # 补全热门底材装备词条（catalog_bases.json）
    "explicit.stat_1202301673": ("投射物技能等級", "投射物技能等级", "Level of all Projectile"),
    "explicit.stat_124131830": ("法術技能等級", "法术技能等级", "Level of all Spell"),
    "explicit.stat_1509134228": ("物理傷害", "物理伤害", "Physical Damage"),
    "explicit.stat_1545858329": ("閃電法術技能等級", "闪电法术技能等级", "Lightning Spell"),
    "explicit.stat_210067635": ("攻擊速度", "攻击速度", "Attack Speed"),
    "explicit.stat_2162097452": ("召喚物技能等級", "召唤物技能等级", "Level of all Minion"),
    "explicit.stat_2254480358": ("冰冷法術技能等級", "冰霜法术技能等级", "Cold Spell"),
    "explicit.stat_239953100": ("陷阱技能等級", "陷阱技能等级", "Level of all Trap"),
    "explicit.stat_2923486259": ("混沌抗性", "混沌抗性", "Chaos Resistance"),
    "explicit.stat_3299347043": ("最大生命", "最大生命", "maximum Life"),
    "explicit.stat_3489782002": ("最大能量護盾", "最大能量护盾", "maximum Energy Shield"),
    "explicit.stat_3981240776": ("精魂", "精魂", "Spirit"),
    "explicit.stat_4015621042": ("能量護盾", "能量护盾", "Energy Shield"),
    "explicit.stat_4052037485": ("最大能量護盾", "最大能量护盾", "maximum Energy Shield"),
    "explicit.stat_4226189338": ("混沌法術技能等級", "混沌法术技能等级", "Chaos Spell"),
    "explicit.stat_591105508": ("火焰法術技能等級", "火焰法术技能等级", "Fire Spell"),
    "explicit.stat_9187492": ("近戰技能等級", "近战技能等级", "Level of all Melee"),
}

SHSS_STAT_TOKENS: Final[dict[str, str]] = {k: v[0] for k, v in _STAT_TRIPLES.items()}
CN_STAT_TOKENS: Final[dict[str, str]] = {k: v[1] for k, v in _STAT_TRIPLES.items()}
EN_STAT_TOKENS: Final[dict[str, str]] = {k: v[2] for k, v in _STAT_TRIPLES.items()}

SHSS_WAYSTONE_STAT_OVERRIDES: Final[dict[str, str]] = {
    "explicit.stat_2065500219": "效能",
    "explicit.stat_3793155082": "稀有怪物",
    "explicit.stat_2777224821": "換界石",
    "explicit.stat_57434274": "經驗",
}

def _tri(shss: str, cn: str, en: str) -> dict[str, str]:
    return {"shss": shss, "cn": cn, "en": en}


TABLET_BASE_TOKENS: Final[dict[str, dict[str, str]]] = {
    "Abyss Tablet": _tri("深渊", "深渊", "Abyss"), "Breach Tablet": _tri("裂隙", "裂隙", "Breach"),
    "Ritual Tablet": _tri("驱灵仪式", "驱灵仪式", "Ritual"), "Expedition Tablet": _tri("先祖秘藏", "先祖秘藏", "Expedition"),
    "Delirium Tablet": _tri("惊悸迷雾", "惊悸迷雾", "Delirium"), "Overseer Tablet": _tri("霸主", "霸主", "Overseer"),
    "Irradiated Tablet": _tri("能量辐照", "能量辐照", "Irradiated"), "Temple Tablet": _tri("神庙", "神庙", "Temple"),
}

JEWEL_BASE_TOKENS: Final[dict[str, dict[str, str]]] = {
    "Emerald": _tri("翡翠", "翡翠", "Emerald"), "Sapphire": _tri("蓝玉", "蓝玉", "Sapphire"),
    "Ruby": _tri("红玉", "红玉", "Ruby"), "Time-Lost Emerald": _tri("失落的翡翠", "失落的翡翠", "Time-Lost Emerald"),
    "Time-Lost Sapphire": _tri("失落的蓝玉", "失落的蓝玉", "Time-Lost Sapphire"), "Time-Lost Ruby": _tri("失落的红玉", "失落的红玉", "Time-Lost Ruby"),
}

WAYSTONE_HEADER_TOKENS: Final[dict[str, dict[str, str]]] = {
    "map_iir": _tri("品稀", "物品稀有度", "Item Rarity"), "map_packsize": _tri("群规模", "怪物群规模", "Pack Size"),
    "map_bonus": _tri("掉落", "引路石掉落", "Waystone Drop"), "map_gold": _tri("金币", "金币", "Gold"),
    "map_experience": _tri("经验", "经验", "Experience"), "map_mon_rarity": _tri("物稀", "怪物稀有度", "Monster Rarity"),
    "map_mon_eff": _tri("效能", "怪物效能", "Effectiveness"), "map_magic_monsters": _tri("效能", "怪物效能", "Effectiveness"),
    "map_rare_monsters": _tri("物稀", "怪物稀有度", "Monster Rarity"), "delirium": _tri("譫妄", "迷雾", "Delirious"),
}

_SIMP = "额词缀数规经验币宝传渊惊雾预护锁链点缓电伤击动闪术唤挡战赋范围续时间机图标记志遗余变随绝渎灵货镜残灯奖励盗贼驱贡现后头领红蓝绿阶级双恶无狱圣毁灭锋锐铁钢银钻环带剑锤节权饰坠项诅减强稳净异层区对与为从进达选择获杀晕敌体华龛"
_TRAD = "額詞綴數規經驗幣寶傳淵驚霧預護鎖鏈點緩電傷擊動閃術喚擋戰賦範圍續時間機圖標記誌遺餘變隨絕褻靈貨鏡殘燈獎勵盜賊驅貢現後頭領紅藍綠階級雙惡無獄聖毀滅鋒銳鐵鋼銀鑽環帶劍錘節權飾墜項詛減強穩淨異層區對與為從進達選擇獲殺暈敵體華龕"
SIMP_TO_TRAD_MAP: Final[dict[str, str]] = dict(zip(_SIMP, _TRAD))


def normalize_mode(mode: str | None) -> str:
    """将客户端语言模式归一化，非法值回退为 shss。"""
    m = (mode or "").strip().lower()
    return m if m in CLIENT_MODES else "shss"


def build_min_number_regex(min_val: int) -> str:
    """精确生成匹配任意整数 >= min_val 的极简正则；min_val <= 0 返回空串。"""
    if min_val <= 0:
        return ""
    s = str(int(min_val))
    k = len(s)
    if min_val == 1:
        return r"[1-9]\d{0,3}"
    if min_val == 10 ** (k - 1):
        hi_z = max(k, 3)
        return rf"[1-9]\d{{{k - 1}}}" if k - 1 == hi_z else rf"[1-9]\d{{{k - 1},{hi_z}}}"

    last_nz = k - 1
    while last_nz > 0 and s[last_nz] == "0":
        last_nz -= 1

    parts: list[str] = []
    for i in range(last_nz, -1, -1):
        d = int(s[i])
        lo = d if i == last_nz else d + 1
        if lo > 9:
            continue
        rng = r"\d" if lo == 0 else (str(lo) if lo == 9 else f"[{lo}-9]")
        rem = k - 1 - i
        tail = "" if rem == 0 else (r"\d" if rem == 1 else rf"\d{{{rem}}}")
        parts.append(f"{s[:i]}{rng}{tail}")
    hi_d = max(k + 1, 4)
    parts.append(rf"\d{{{k + 1}}}" if k + 1 == hi_d else rf"\d{{{k + 1},{hi_d}}}")
    return parts[0] if len(parts) == 1 else f"({'|'.join(parts)})"


def resolve_stat_token(
    stat_id: str,
    mode: str,
    *,
    label: str = "",
    label_en: str = "",
    patterns_zh: list[str] | None = None,
) -> tuple[str, bool]:
    """查询 stat_id 对应短词根；未收录时回退到清洗后的标签并标记 is_fallback=True。"""
    m = normalize_mode(mode)
    table = {"shss": SHSS_STAT_TOKENS, "cn": CN_STAT_TOKENS, "en": EN_STAT_TOKENS}[m]
    if stat_id in table:
        return table[stat_id], False
    if m == "en":
        raw = re.sub(r"[+\-]?#%?|\([^)]*\)", " ", label_en or "")
        raw = re.sub(r"\b(increased|reduced|more|less|in Map|Map has|Map contains)\b", " ", raw, flags=re.I)
        return re.sub(r"\s+", " ", raw).strip()[:24].strip(), True
    src = label or (patterns_zh[0] if patterns_zh else "")
    cleaned = re.sub(r"[≥≤]=?\s*\d+%?|[+\-]\s*\d+%?|[+\-]?#%?|（[^）]*）|\([^)]*\)", "", src)
    cleaned = re.sub(r"地图[内中上的]*|提高|降低|增加|区域内|范围内|的", "", cleaned).strip()
    cleaned = (cleaned or src.strip())[:10]
    return ("".join(SIMP_TO_TRAD_MAP.get(ch, ch) for ch in cleaned) if m == "shss" else cleaned), True
