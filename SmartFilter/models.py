"""数据模型与配置持久化模块。"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


def get_app_dir() -> Path:
    """获取程序运行目录（兼容直接运行 .py 与 PyInstaller 打包后的 .exe）。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


APP_DIR = get_app_dir()


def detect_poe2_filter_dir() -> Path:
    """自动探测本机 PoE2 过滤器目录（兼容重定向文档目录与任意解压位置）。"""
    parent_dir = APP_DIR.parent
    if parent_dir.name.lower() == "path of exile 2":
        return parent_dir
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
        ) as key:
            raw_docs, _ = winreg.QueryValueEx(key, "Personal")
            docs_dir = Path(os.path.expandvars(str(raw_docs)))
            candidate = docs_dir / "My Games" / "Path of Exile 2"
            if candidate.exists():
                return candidate
    except Exception:
        pass
    fallback = Path.home() / "Documents" / "My Games" / "Path of Exile 2"
    return fallback if fallback.exists() else parent_dir


def detect_poe2_install_dir() -> str:
    """自动探测常见盘符下的 Steam 版 PoE2 客户端安装目录。"""
    candidates = [
        Path(r"C:\Program Files (x86)\Steam\steamapps\common\Path of Exile 2"),
        Path(r"C:\Program Files\Steam\steamapps\common\Path of Exile 2"),
    ]
    for drive in ("E", "D", "F", "G", "C", "H"):
        candidates.append(Path(f"{drive}:\\SteamLibrary\\steamapps\\common\\Path of Exile 2"))
        candidates.append(Path(f"{drive}:\\Steam\\steamapps\\common\\Path of Exile 2"))
    for p in candidates:
        if (p / "Bundles2" / "_.index.bin").is_file():
            return str(p)
    return str(candidates[0])


DEFAULT_POE2_DIR = detect_poe2_filter_dir()
DEFAULT_CONFIG_PATH = APP_DIR / "config.json"
DEFAULT_CACHE_PATH = APP_DIR / "cache" / "market_cache.json"


@dataclass
class FilterConfig:
    """智能过滤器用户配置（默认按 T15+ 终局武器大师·双手大剑均衡模式预设）。"""

    # 基础连接与输出（默认留空自动跟随系统代理或直连）
    league: str = "Conquerors of Wraeclast"
    proxy: str = ""
    output_dir: str = str(DEFAULT_POE2_DIR)
    output_filename: str = "SmartFilter_Endgame.filter"

    # 价值分档门槛（单位：Exalted Orb）
    min_currency_ex: float = 5.0
    min_rune_ex: float = 5.0
    min_unique_ex: float = 5.0
    tier1_ex: float = 30.0
    tier0_div_multiplier: float = 1.0  # >= 1 Divine 归入 T0

    # 引路石 & 宝石
    min_waystone_tier: int = 15
    min_uncut_skill_level: int = 19
    min_uncut_spirit_level: int = 19
    min_uncut_support_level: int = 5

    # 底子与做装胚子（均衡模式）
    base_min_ilvl: int = 79
    high_base_ilvl: int = 81
    top_base_ilvl: int = 82
    min_unid_tier: int = 3
    keep_extra_sockets: bool = True
    keep_high_quality: bool = True
    keep_twice_corrupted: bool = False
    keep_chance_bases: bool = True

    # 金币与声音
    min_gold_stack: int = 500
    use_custom_sounds: bool = True
    sound_dir_name: str = "音效"

    # 专属 BD & 赛季热门流派底子包勾选
    enabled_build_packs: list[str] = field(
        default_factory=lambda: [
            "my_weaponmaster_2h_sword",
            "meta_jewellery_belts",
            "meta_es_armour",
            "meta_bows_quivers",
            "meta_jewels",
        ]
    )

    # 强制白名单（无论价格都显示）
    whitelist_bases: list[str] = field(
        default_factory=lambda: [
            "Mirror of Kalandra",
            "Divine Orb",
            "Perfect Jeweller's Orb",
            "Greater Jeweller's Orb",
            "Exalted Orb",
            "Chaos Orb",
            "Orb of Annulment",
            "Orb of Chance",
            "Vaal Orb",
        ]
    )

    # 强制黑名单（无论价格都隐藏）
    blacklist_bases: list[str] = field(
        default_factory=lambda: [
            "Djinn Barya",
            "Inscribed Ultimatum",
        ]
    )

    # 额外屏蔽低价炸坟产物
    hide_cheap_expedition: bool = True

    # 客户端标价（暗金 + 高价底子，不覆盖易泥通货标注）
    poe_install_dir: str = field(default_factory=detect_poe2_install_dir)
    label_uniques: bool = True
    label_unique_bases: bool = True
    label_hot_bases: bool = True

    # 方案 2：悬浮行情查价条（不改客户端文件，默认 F2 无修饰键干扰且不与 Ctrl+C 冲突）
    overlay_enabled: bool = True
    overlay_hotkey: str = "F2"
    overlay_duration_sec: float = 4.5

    def save(self, path: Path = DEFAULT_CONFIG_PATH) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @classmethod
    def load(cls, path: Path = DEFAULT_CONFIG_PATH) -> "FilterConfig":
        if not path.exists():
            cfg = cls()
            cfg.save(path)
            return cfg
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
            filtered = {k: v for k, v in raw.items() if k in valid_fields}
            return cls(**filtered)
        except Exception:
            return cls()


@dataclass
class CurrencyItem:
    name: str
    category: str
    price_ex: float
    quantity: int = 0
    api_id: str = ""
    source: str = "poe2scout"


@dataclass
class UniqueItem:
    name: str
    base_type: str
    category: str
    price_ex: float
    quantity: int = 0
    is_chanceable: bool = False


@dataclass
class UniqueBaseGroup:
    """按 BaseType 聚合后的暗金底子组，用于解决多件暗金共享同一底子的问题。"""

    base_type: str
    items: list[UniqueItem]
    max_price_ex: float
    min_price_ex: float
    is_multi_base: bool
    has_valuable: bool
    has_cheap: bool
    tier: str  # "T0", "T1", "T2", "MULTI_VALUABLE", "HIDE"


@dataclass
class MarketSnapshot:
    league: str
    fetched_at: str
    divine_price_ex: float
    currencies: list[CurrencyItem]
    uniques: list[UniqueItem]
    source_summary: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "league": self.league,
            "fetched_at": self.fetched_at,
            "divine_price_ex": self.divine_price_ex,
            "source_summary": self.source_summary,
            "currencies": [asdict(c) for c in self.currencies],
            "uniques": [asdict(u) for u in self.uniques],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "MarketSnapshot":
        return cls(
            league=data.get("league", "Conquerors of Wraeclast"),
            fetched_at=data.get("fetched_at", ""),
            divine_price_ex=float(data.get("divine_price_ex", 100.0)),
            source_summary=data.get("source_summary", ""),
            currencies=[CurrencyItem(**c) for c in data.get("currencies", [])],
            uniques=[UniqueItem(**u) for u in data.get("uniques", [])],
        )


@dataclass
class GenerationReport:
    output_path: str
    league: str
    divine_price_ex: float
    fetched_at: str
    total_rules: int
    kept_currencies: list[tuple[str, str, float, str]]  # (name, category, price_ex, tier)
    hidden_currencies: list[tuple[str, str, float]]
    kept_unique_groups: list[UniqueBaseGroup]
    hidden_unique_groups: list[UniqueBaseGroup]
    warnings: list[str] = field(default_factory=list)
