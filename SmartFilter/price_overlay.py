"""方案 2：无侵入式 PoE2 悬浮行情查价条（不修改客户端文件，不与 Ctrl+C 复制冲突）。

原理：
- 注册全局热键（默认 Alt+Q，可在 GUI 自由切换），平时 Ctrl+C 复制完全不受影响。
- 按下热键时，后台模拟向 PoE2 发送一次 Ctrl+C 读取悬停物品文本，解析完成后立即还原用户原剪贴板。
- 使用离线中英字典 (cache/zh_en_dict.json) + 本地实时行情快照 (market_cache.json) 秒查价格，
  在鼠标旁弹出无焦点抢占的暗黑风悬浮提示卡。
"""

from __future__ import annotations

import ctypes
import json
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QAbstractNativeEventFilter, QPoint, QTimer, Qt
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import QApplication, QFrame, QLabel, QVBoxLayout

from base_catalog import CHANCE_BASES, HOT_CRAFTING_BASES, SEASON_SPECIAL_BASES
from models import APP_DIR, FilterConfig, MarketSnapshot

DEFAULT_DICT_PATH = APP_DIR / "cache" / "zh_en_dict.json"

# 可选全局热键映射 -> (Win32 MOD 掩码, Win32 VK 虚拟键码)
HOTKEY_PRESETS: dict[str, tuple[int, int]] = {
    "F2": (0x0000, 0x71),           # VK_F2（推荐：无修饰键，最稳）
    "F3": (0x0000, 0x72),           # VK_F3
    "F4": (0x0000, 0x73),           # VK_F4
    "Alt+Q": (0x0001, 0x51),        # MOD_ALT + 'Q'
    "Alt+E": (0x0001, 0x45),        # MOD_ALT + 'E'
    "Alt+W": (0x0001, 0x57),        # MOD_ALT + 'W'
    "Ctrl+Alt+C": (0x0003, 0x43),   # MOD_ALT | MOD_CONTROL + 'C'
}

_TAG_SUFFIX_RE = re.compile(r"\s*\[[^\]]*\]\s*$")
_ILVL_RE = re.compile(r"(?:Item Level|物品等级|物品等級)\s*[:：]\s*(\d+)", re.IGNORECASE)
_STACK_RE = re.compile(r"(?:Stack Size|堆叠数量|堆疊數量)\s*[:：]\s*([\d,]+)", re.IGNORECASE)
_RARITY_RE = re.compile(r"(?:Rarity|稀\s*有\s*度)\s*[:：]\s*(.+)", re.IGNORECASE)
_CLASS_RE = re.compile(r"(?:Item Class|物品类别|物品类型|物品種類)\s*[:：]\s*(.+)", re.IGNORECASE)

_RARITY_NORM: dict[str, str] = {
    "unique": "Unique",
    "传奇": "Unique",
    "傳奇": "Unique",
    "rare": "Rare",
    "稀有": "Rare",
    "magic": "Magic",
    "魔法": "Magic",
    "normal": "Normal",
    "普通": "Normal",
    "currency": "Currency",
    "通货": "Currency",
    "通貨": "Currency",
    "gem": "Gem",
    "宝石": "Gem",
    "寶石": "Gem",
}

_HOT_JEWELLERY_SET = {
    "Gold Amulet", "Solar Amulet", "Stellar Amulet", "Pearlescent Amulet", "Lunar Amulet",
    "Amber Amulet", "Jade Amulet", "Lapis Amulet",
    "Breach Ring", "Gold Ring", "Prismatic Ring", "Amethyst Ring", "Two-Stone Ring",
    "Heavy Belt", "Utility Belt", "Loaded Belt",
}


def strip_tag_suffix(text: str) -> str:
    """剥离历史标价后缀如 [352d] / [10e]，保留纯物品名。"""
    cur = text.strip()
    while True:
        nxt = _TAG_SUFFIX_RE.sub("", cur).strip()
        if nxt == cur:
            return cur
        cur = nxt


@dataclass
class ZhEnDict:
    """离线中英物品名映射表。"""

    zh_to_en_uniques: dict[str, str] = field(default_factory=dict)
    zh_to_en_bases: dict[str, str] = field(default_factory=dict)
    en_to_zh_uniques: dict[str, str] = field(default_factory=dict)
    en_to_zh_bases: dict[str, str] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path = DEFAULT_DICT_PATH) -> "ZhEnDict":
        if not path.is_file():
            return cls()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            u_map = {str(k): str(v) for k, v in raw.get("uniques", {}).items()}
            b_map = {str(k): str(v) for k, v in raw.get("bases", {}).items()}
            return cls(
                zh_to_en_uniques=u_map,
                zh_to_en_bases=b_map,
                en_to_zh_uniques={v.lower(): k for k, v in u_map.items()},
                en_to_zh_bases={v.lower(): k for k, v in b_map.items()},
            )
        except Exception:
            return cls()


@dataclass
class ParsedPoeItem:
    item_class: str = ""
    rarity: str = ""
    name_raw: str = ""
    base_raw: str = ""
    name_en: str = ""
    base_en: str = ""
    ilvl: int = 0
    stack_size: int = 1
    unidentified: bool = False


@dataclass
class PriceLookupResult:
    title: str
    subtitle: str
    badge: str
    badge_color: str
    price_line: str
    details: list[str] = field(default_factory=list)


def parse_poe2_item_text(text: str, zh_dict: ZhEnDict) -> Optional[ParsedPoeItem]:
    """解析 PoE2 Ctrl+C 剪贴板文本（兼容中文与英文客户端）。"""
    if not text or ("--------" not in text and "Rarity" not in text and "稀有度" not in text and "稀 有 度" not in text):
        return None
    lines = [ln.strip() for ln in text.replace("\r\n", "\n").split("\n") if ln.strip()]
    if len(lines) < 2:
        return None

    item = ParsedPoeItem()
    header_lines: list[str] = []
    in_header = True
    for ln in lines:
        if ln.startswith("--------"):
            in_header = False
            continue
        if in_header:
            m_cls = _CLASS_RE.match(ln)
            if m_cls:
                item.item_class = m_cls.group(1).strip()
                continue
            m_rar = _RARITY_RE.match(ln)
            if m_rar:
                raw_r = m_rar.group(1).strip()
                item.rarity = _RARITY_NORM.get(raw_r.lower(), raw_r)
                continue
            header_lines.append(strip_tag_suffix(ln))
        else:
            if ln in ("Unidentified", "未鉴定", "未鑑定"):
                item.unidentified = True
            m_ilvl = _ILVL_RE.match(ln)
            if m_ilvl:
                item.ilvl = int(m_ilvl.group(1))
            m_stack = _STACK_RE.match(ln)
            if m_stack:
                try:
                    item.stack_size = max(1, int(m_stack.group(1).replace(",", "")))
                except ValueError:
                    pass

    if not item.rarity and not item.item_class:
        return None
    if not header_lines:
        return None

    if len(header_lines) >= 2 and not item.unidentified and item.rarity in ("Unique", "Rare"):
        item.name_raw = header_lines[0]
        item.base_raw = header_lines[1]
    else:
        item.name_raw = header_lines[0]
        item.base_raw = header_lines[-1]

    item.name_en = (
        zh_dict.zh_to_en_uniques.get(item.name_raw)
        or zh_dict.zh_to_en_bases.get(item.name_raw)
        or item.name_raw
    )
    item.base_en = (
        zh_dict.zh_to_en_bases.get(item.base_raw)
        or zh_dict.zh_to_en_uniques.get(item.base_raw)
        or item.base_raw
    )
    return item


def _fmt_price(price_ex: float, divine_ex: float) -> str:
    if price_ex >= divine_ex and divine_ex > 0:
        return f"{price_ex / divine_ex:.2f} Div (≈ {price_ex:,.0f} Ex)"
    if price_ex >= 10:
        return f"{price_ex:.1f} Ex"
    return f"{price_ex:.2f} Ex"


def _tier_badge(price_ex: float, min_ex: float, tier1_ex: float, t0_ex: float) -> tuple[str, str]:
    if price_ex >= t0_ex:
        return "T0 神级", "#ff4d4f"
    if price_ex >= tier1_ex:
        return "T1 高价", "#ff8c2b"
    if price_ex >= min_ex:
        return "T2 捡取", "#e6c25a"
    return f"低价 (<{min_ex:g}e)", "#8c95a6"


def lookup_item_price(
    item: ParsedPoeItem,
    snapshot: Optional[MarketSnapshot],
    config: FilterConfig,
    zh_dict: ZhEnDict,
) -> PriceLookupResult:
    """根据解析后的物品与实时行情快照生成悬浮卡片展示内容。"""
    divine_ex = max(1.0, float(snapshot.divine_price_ex)) if snapshot else 200.0
    t0_ex = divine_ex * config.tier0_div_multiplier

    # 1. 优先匹配通货 / 符文 / 预兆 / 精华 / 碎片 / 石板等
    if snapshot:
        curr_map = {c.name.strip().lower(): c for c in snapshot.currencies}
        for cand in (item.name_en, item.base_en, item.name_raw, item.base_raw):
            c = curr_map.get(cand.strip().lower())
            if c:
                badge, color = _tier_badge(c.price_ex, config.min_currency_ex, config.tier1_ex, t0_ex)
                price_str = _fmt_price(c.price_ex, divine_ex)
                details = [f"类别: {c.category or '通货'}"]
                if item.stack_size > 1:
                    total_ex = c.price_ex * item.stack_size
                    details.append(f"当前堆叠 ×{item.stack_size} 总价: {_fmt_price(total_ex, divine_ex)}")
                return PriceLookupResult(
                    title=item.name_raw,
                    subtitle=c.name if c.name != item.name_raw else "",
                    badge=badge,
                    badge_color=color,
                    price_line=price_str,
                    details=details,
                )

    # 2. 暗金装备（已鉴定 & 未鉴定多基底）
    if item.rarity == "Unique" and snapshot:
        if not item.unidentified:
            for u in snapshot.uniques:
                if u.name.strip().lower() == item.name_en.strip().lower():
                    badge, color = _tier_badge(u.price_ex, config.min_unique_ex, config.tier1_ex, t0_ex)
                    return PriceLookupResult(
                        title=f"{item.name_raw} · {item.base_raw}",
                        subtitle=f"{u.name} ({u.base_type})",
                        badge=badge,
                        badge_color=color,
                        price_line=_fmt_price(u.price_ex, divine_ex),
                        details=[f"物等: {item.ilvl}" if item.ilvl else "暗金实时均价"],
                    )
        # 未鉴定暗金或名称未精确命中：按底子列出该底子对应的全部可能暗金
        same_base = [
            u for u in snapshot.uniques
            if u.base_type.strip().lower() == item.base_en.strip().lower()
        ]
        if same_base:
            same_base.sort(key=lambda x: x.price_ex, reverse=True)
            top = same_base[0]
            badge, color = _tier_badge(top.price_ex, config.min_unique_ex, config.tier1_ex, t0_ex)
            details = []
            for u in same_base[:5]:
                zh_u = zh_dict.en_to_zh_uniques.get(u.name.lower(), u.name)
                details.append(f"• {zh_u}: {_fmt_price(u.price_ex, divine_ex)}")
            if len(same_base) > 5:
                details.append(f"… 共 {len(same_base)} 件同底暗金")
            return PriceLookupResult(
                title=f"{item.base_raw} (未鉴定暗金)" if item.unidentified else f"{item.name_raw}",
                subtitle=f"底子: {item.base_en}",
                badge=f"多基底 · {badge}" if len(same_base) > 1 else badge,
                badge_color=color,
                price_line=f"最高 {_fmt_price(top.price_ex, divine_ex)}",
                details=details,
            )

    # 3. 热门做装底子 / 机会石底子 / 赛季特殊底子 / 热门饰品
    base_en = item.base_en
    is_hot = base_en in HOT_CRAFTING_BASES
    is_chance = base_en in CHANCE_BASES
    is_season = base_en in SEASON_SPECIAL_BASES
    is_jewel = base_en in _HOT_JEWELLERY_SET

    if is_hot or is_chance or is_season or is_jewel:
        tags: list[str] = []
        if is_season:
            tags.append("赛季特殊底子")
        if is_chance:
            tags.append("机会石热点底子")
        if is_hot:
            tags.append("热门做装底子")
        elif is_jewel:
            tags.append("热门饰品底子")

        if item.ilvl >= config.top_base_ilvl:
            badge, color = f"顶级 {item.ilvl}+", "#00d9b8"
            ilvl_tip = f"物等 {item.ilvl} ✓ 达到顶级门槛 ({config.top_base_ilvl}+)"
        elif item.ilvl >= config.high_base_ilvl:
            badge, color = f"高阶 {item.ilvl}+", "#66d18f"
            ilvl_tip = f"物等 {item.ilvl} ✓ 达到高阶门槛 ({config.high_base_ilvl}+)"
        elif item.ilvl > 0:
            badge, color = f"低物等 {item.ilvl}", "#8c95a6"
            ilvl_tip = f"物等 {item.ilvl} ✗ 低于 {config.high_base_ilvl} 白底门槛（仅 1-2e）"
        else:
            badge, color = "热门底子", "#66d18f"
            ilvl_tip = " | ".join(tags)

        return PriceLookupResult(
            title=item.base_raw,
            subtitle=base_en if base_en != item.base_raw else "",
            badge=badge,
            badge_color=color,
            price_line=" · ".join(tags),
            details=[ilvl_tip, f"稀有度: {item.rarity}"],
        )

    # 4. 普通冷门物品兜底
    return PriceLookupResult(
        title=item.name_raw or item.base_raw,
        subtitle=item.base_en if item.base_en != item.name_raw else "",
        badge="未入高价榜",
        badge_color="#7e8799",
        price_line="本地行情库无高价记录",
        details=[f"稀有度: {item.rarity or '未知'} | 物等: {item.ilvl or '-'}"],
    )


class PriceOverlayPopup(QFrame):
    """无焦点抢占的暗黑流放风悬浮查价卡片。"""

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.ToolTip
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setStyleSheet(
            """
            QFrame {
                background-color: rgba(18, 22, 31, 240);
                border: 1.5px solid #c89d4c;
                border-radius: 7px;
            }
            QLabel {
                background: transparent;
                border: none;
                color: #eaecef;
                font-family: "Microsoft YaHei UI", "Segoe UI";
            }
            """
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(4)

        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet("font-size: 14px; font-weight: 700; color: #f5d68b;")
        self.lbl_sub = QLabel()
        self.lbl_sub.setStyleSheet("font-size: 11px; color: #8c95a6;")
        self.lbl_price = QLabel()
        self.lbl_price.setStyleSheet("font-size: 15px; font-weight: 700; color: #ffffff;")
        self.lbl_details = QLabel()
        self.lbl_details.setStyleSheet("font-size: 12px; color: #cdd6e2;")
        self.lbl_details.setWordWrap(True)

        layout.addWidget(self.lbl_title)
        layout.addWidget(self.lbl_sub)
        layout.addWidget(self.lbl_price)
        layout.addWidget(self.lbl_details)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)

    def show_result(self, res: PriceLookupResult, duration_sec: float = 4.5) -> None:
        self.lbl_title.setText(
            f"{res.title}  <span style='color:{res.badge_color}; font-size:12px;'>[{res.badge}]</span>"
        )
        self.lbl_sub.setVisible(bool(res.subtitle))
        self.lbl_sub.setText(res.subtitle)
        self.lbl_price.setText(res.price_line)
        self.lbl_details.setVisible(bool(res.details))
        self.lbl_details.setText("\n".join(res.details))
        self.adjustSize()

        pos = QCursor.pos() + QPoint(18, 18)
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            x = min(pos.x(), geo.right() - self.width() - 8)
            y = min(pos.y(), geo.bottom() - self.height() - 8)
            pos = QPoint(max(geo.left() + 8, x), max(geo.top() + 8, y))
        self.move(pos)
        self.show()
        self._hide_timer.start(int(max(1.5, duration_sec) * 1000))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.hide()
        super().mousePressEvent(event)


def _send_ctrl_c_windows() -> None:
    """使用带硬件扫描码的 Win32 SendInput，先释放修饰键再向 PoE2 发送一次 Ctrl+C。"""
    if sys.platform != "win32":
        return
    user32 = ctypes.windll.user32
    INPUT_KEYBOARD = 1
    KEYEVENTF_KEYUP = 0x0002

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", ctypes.c_ushort),
            ("wScan", ctypes.c_ushort),
            ("dwFlags", ctypes.c_uint),
            ("time", ctypes.c_uint),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", ctypes.c_uint), ("u", _INPUT_UNION)]

    def _mk(vk: int, flags: int = 0) -> INPUT:
        scan = user32.MapVirtualKeyW(vk, 0) & 0xFFFF
        return INPUT(type=INPUT_KEYBOARD, u=_INPUT_UNION(ki=KEYBDINPUT(vk, scan, flags, 0, 0)))

    def _send_one(vk: int, flags: int = 0) -> None:
        inp = _mk(vk, flags)
        user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))

    # 1) 释放可能仍被按住的 Alt / Shift（左右键都释放）
    for vk in (0xA4, 0xA5, 0x12, 0xA0, 0xA1):
        _send_one(vk, KEYEVENTF_KEYUP)
    time.sleep(0.025)

    # 2) 分步带间隔发送 LCtrl + C，确保 PoE2 游戏帧循环稳稳采到组合键
    _send_one(0xA2, 0)                # VK_LCONTROL down
    time.sleep(0.03)
    _send_one(0x43, 0)                # 'C' down
    time.sleep(0.04)
    _send_one(0x43, KEYEVENTF_KEYUP)  # 'C' up
    time.sleep(0.02)
    _send_one(0xA2, KEYEVENTF_KEYUP)  # VK_LCONTROL up


class _WinHotkeyFilter(QAbstractNativeEventFilter):
    WM_HOTKEY = 0x0312

    def __init__(self, hotkey_id: int, callback: Callable[[], None]) -> None:
        super().__init__()
        self._hotkey_id = hotkey_id
        self._callback = callback

    def nativeEventFilter(self, eventType, message):  # noqa: N802
        if sys.platform == "win32" and bytes(eventType) in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            try:
                from ctypes import wintypes

                msg = wintypes.MSG.from_address(int(message))
                if msg.message == self.WM_HOTKEY and msg.wParam == self._hotkey_id:
                    self._callback()
                    return True, 0
            except Exception:
                pass
        return False, 0


class PriceOverlayController:
    """管理全局热键注册、无痕剪贴板查价与悬浮提示卡生命周期。"""

    HOTKEY_ID = 0x50E2

    def __init__(
        self,
        get_config: Callable[[], FilterConfig],
        get_snapshot: Callable[[], Optional[MarketSnapshot]],
        get_hwnd: Optional[Callable[[], int]] = None,
    ) -> None:
        self._get_config = get_config
        self._get_snapshot = get_snapshot
        self._get_hwnd = get_hwnd
        self._zh_dict = ZhEnDict.load()
        self._popup = PriceOverlayPopup()
        self._filter: Optional[_WinHotkeyFilter] = None
        self._registered = False
        self._registered_hwnd: int = 0
        self._busy = False

    def apply_settings(self, enabled: bool, hotkey_name: str) -> tuple[bool, str]:
        """启用/关闭或切换全局热键。返回 (是否成功, 状态提示)。"""
        self.unregister()
        if not enabled:
            return True, "悬浮查价条已关闭"
        if sys.platform != "win32":
            return False, "仅 Windows 支持全局热键"
        spec = HOTKEY_PRESETS.get(hotkey_name, HOTKEY_PRESETS["F2"])
        mod, vk = spec
        hwnd = int(self._get_hwnd()) if self._get_hwnd else 0
        # 0x4000 = MOD_NOREPEAT，长按不连发
        ok = bool(ctypes.windll.user32.RegisterHotKey(hwnd or None, self.HOTKEY_ID, mod | 0x4000, vk))
        if not ok:
            return False, f"热键 {hotkey_name} 已被其他软件占用，请换一个热键"
        self._registered = True
        self._registered_hwnd = hwnd
        self._filter = _WinHotkeyFilter(self.HOTKEY_ID, self.trigger_from_hotkey)
        app = QApplication.instance()
        if app is not None:
            app.installNativeEventFilter(self._filter)
        return True, f"悬浮查价条已就绪（按 {hotkey_name} 查价，支持自动抓取或先 Ctrl+C 后按 {hotkey_name}）"

    def unregister(self) -> None:
        app = QApplication.instance()
        if self._filter is not None and app is not None:
            app.removeNativeEventFilter(self._filter)
            self._filter = None
        if self._registered and sys.platform == "win32":
            try:
                ctypes.windll.user32.UnregisterHotKey(self._registered_hwnd or None, self.HOTKEY_ID)
            except Exception:
                pass
            self._registered = False
            self._registered_hwnd = 0

    def trigger_from_hotkey(self) -> None:
        if self._busy:
            return
        self._busy = True
        cb = QApplication.clipboard()
        old_text = cb.text()
        cb.setText("")
        _send_ctrl_c_windows()

        def _try_read(attempt: int) -> None:
            new_text = cb.text()
            if new_text or attempt >= 2:
                try:
                    if old_text:
                        cb.setText(old_text)
                    shown = False
                    if new_text:
                        shown = self.lookup_and_popup(new_text)
                    if not shown and old_text:
                        shown = self.lookup_and_popup(old_text)
                    if not shown:
                        hk = self._get_config().overlay_hotkey
                        self._popup.show_result(
                            PriceLookupResult(
                                title="悬浮查价热键已触发",
                                subtitle="",
                                badge="未检测到物品",
                                badge_color="#e6a23c",
                                price_line=f"请将鼠标悬停在游戏装备上按 {hk}",
                                details=[f"如游戏为管理员权限运行，可先 Ctrl+C 再按 {hk}"],
                            ),
                            duration_sec=2.5,
                        )
                finally:
                    self._busy = False
            else:
                QTimer.singleShot(120, lambda: _try_read(attempt + 1))

        QTimer.singleShot(120, lambda: _try_read(1))

    def show_demo_popup(self) -> None:
        """手动测试悬浮卡片显示效果。"""
        self.lookup_and_popup("物品类别: 腰带\n稀 有 度: 传奇\n猎首\n重革腰带\n--------\n物品等级: 82")

    def lookup_and_popup(self, raw_text: str) -> bool:
        parsed = parse_poe2_item_text(raw_text, self._zh_dict)
        if not parsed:
            return False
        cfg = self._get_config()
        res = lookup_item_price(parsed, self._get_snapshot(), cfg, self._zh_dict)
        self._popup.show_result(res, duration_sec=cfg.overlay_duration_sec)
        return True
