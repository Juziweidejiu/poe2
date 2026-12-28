"""PySide6 暗黑流放之路风格可视化控制面板。"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QStatusBar,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from base_catalog import BUILD_PACKS
from filter_generator import generate_filter, validate_filter_text
from label_patcher import (
    LabelOptions,
    LabelPreviewItem,
    apply_labels,
    build_label_plan,
    is_poe2_running,
    restore_backup,
)
from market_fetcher import fetch_available_leagues, fetch_market_snapshot, load_market_cache
from models import APP_DIR, FilterConfig, GenerationReport, MarketSnapshot
from price_overlay import HOTKEY_PRESETS, PriceOverlayController
from shss_patcher import DEFAULT_SHSS_PACK_PATH, apply_shss_patch, restore_shss_patch

DARK_QSS = """
QWidget { background-color: #14161a; color: #e2e4e9; font-family: "Microsoft YaHei UI", sans-serif; font-size: 13px; }
QMainWindow, QStatusBar { background-color: #101216; }
QGroupBox, QFrame#card { background-color: #1e2229; border: 1px solid #2e3440; border-radius: 6px; margin-top: 10px; padding: 10px; }
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 6px; color: #d4af37; font-weight: bold; }
QFrame#personalCard { background-color: #23211a; border: 1px solid #d4af37; border-radius: 6px; padding: 10px; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit {
    background-color: #14161a; border: 1px solid #353b47; border-radius: 4px; padding: 5px 8px; color: #f0f2f5;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QPlainTextEdit:focus { border-color: #d4af37; }
QPushButton { background-color: #272c35; border: 1px solid #3b4252; border-radius: 5px; padding: 6px 14px; color: #e2e4e9; }
QPushButton:hover { background-color: #323844; border-color: #d4af37; }
QPushButton:disabled { color: #666c7a; background-color: #1b1e24; }
QPushButton#primaryBtn { background-color: #d4af37; color: #14161a; font-weight: bold; border: 1px solid #e6b85c; }
QPushButton#primaryBtn:hover { background-color: #e6b85c; }
QTabWidget::pane { border: 1px solid #2e3440; background-color: #181b20; border-radius: 6px; }
QTabBar::tab { background-color: #1e2229; color: #9aa2b1; padding: 8px 18px; border-top-left-radius: 5px; border-top-right-radius: 5px; margin-right: 3px; }
QTabBar::tab:selected { background-color: #282d37; color: #e6b85c; font-weight: bold; border-bottom: 2px solid #d4af37; }
QTableWidget { background-color: #14161a; alternate-background-color: #1a1d23; gridline-color: #282d37; border: 1px solid #2e3440; }
QHeaderView::section { background-color: #1e2229; color: #d4af37; padding: 6px; border: 1px solid #2e3440; font-weight: bold; }
QLabel#pill { background-color: #232730; border: 1px solid #d4af37; border-radius: 12px; padding: 4px 12px; color: #e6b85c; font-weight: bold; }
"""

TIER_LABELS = {
    "T0": ("T0 神级", "#ff5555"),
    "T1": ("T1 高价", "#e6b85c"),
    "T2": ("T2 常规", "#66ccff"),
    "MULTI_VALUABLE": ("多基底潜力", "#c792ea"),
    "HIDE": ("低价显示", "#9e856c"),
}

LABEL_CATEGORY_COLORS = {
    "暗金": "#e6b85c",
    "暗金底子": "#c792ea",
    "高价胚子": "#66ccff",
}


class FetchWorker(QThread):
    progress = Signal(str)
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, league: str, proxy: str) -> None:
        super().__init__()
        self.league = league
        self.proxy = proxy

    def run(self) -> None:
        try:
            snap = fetch_market_snapshot(self.league, self.proxy, progress=self.progress.emit)
            self.succeeded.emit(snap)
        except Exception as exc:
            self.failed.emit(str(exc))


class LeagueWorker(QThread):
    succeeded = Signal(list)

    def __init__(self, proxy: str) -> None:
        super().__init__()
        self.proxy = proxy

    def run(self) -> None:
        self.succeeded.emit(fetch_available_leagues(self.proxy))


class LabelWorker(QThread):
    progress = Signal(str)
    succeeded = Signal(str, object)
    failed = Signal(str)

    def __init__(
        self,
        mode: str,
        poe_dir: Path,
        snapshot: Optional[MarketSnapshot],
        options: Optional[LabelOptions],
        backup_dir: Path,
    ) -> None:
        super().__init__()
        self.mode = mode
        self.poe_dir = poe_dir
        self.snapshot = snapshot
        self.options = options
        self.backup_dir = backup_dir

    def run(self) -> None:
        try:
            if self.mode == "preview":
                if self.snapshot is None or self.options is None:
                    raise ValueError("缺少物价缓存或标价配置")
                self.progress.emit("正在读取客户端数据并生成标价预览...")
                items = build_label_plan(self.poe_dir, self.snapshot, self.options)
                self.succeeded.emit("preview", items)
            elif self.mode == "apply":
                if self.snapshot is None or self.options is None:
                    raise ValueError("缺少物价缓存或标价配置")
                modified, items = apply_labels(
                    self.poe_dir,
                    self.snapshot,
                    self.options,
                    self.backup_dir,
                    progress=self.progress.emit,
                )
                self.succeeded.emit("apply", (modified, items))
            elif self.mode == "restore":
                self.progress.emit("正在还原原版 _.index.bin 并清理 SmartFilterBundle...")
                msg = restore_backup(self.poe_dir, self.backup_dir)
                self.succeeded.emit("restore", msg)
            else:
                raise ValueError(f"未知操作模式: {self.mode}")
        except Exception as exc:
            self.failed.emit(str(exc))


class ShssWorker(QThread):
    progress = Signal(str)
    succeeded = Signal(str, object)
    failed = Signal(str)

    def __init__(
        self,
        action: str,
        poe_dir: Path,
        backup_dir: Path,
        preserve_eni: bool = True,
    ) -> None:
        super().__init__()
        self.action = action
        self.poe_dir = poe_dir
        self.backup_dir = backup_dir
        self.preserve_eni = preserve_eni

    def run(self) -> None:
        try:
            if self.action == "install":
                res = apply_shss_patch(
                    self.poe_dir,
                    self.backup_dir,
                    preserve_eni=self.preserve_eni,
                    progress=self.progress.emit,
                )
                self.succeeded.emit("install", res)
            elif self.action == "restore":
                self.progress.emit("正在无损还原客户端备份...")
                msg = restore_shss_patch(self.poe_dir, self.backup_dir)
                self.succeeded.emit("restore", msg)
            else:
                raise ValueError(f"未知汉化操作: {self.action}")
        except Exception as exc:
            self.failed.emit(str(exc))


class SmartFilterWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.config = FilterConfig.load()
        self.snapshot: Optional[MarketSnapshot] = load_market_cache()
        self.last_report: Optional[GenerationReport] = None
        self._label_previews: list[LabelPreviewItem] = []
        self._loading = True
        self._worker: Optional[FetchWorker] = None
        self._league_worker: Optional[LeagueWorker] = None
        self._label_worker: Optional[LabelWorker] = None
        self._shss_worker: Optional[ShssWorker] = None
        self._overlay = PriceOverlayController(
            lambda: self.config,
            lambda: self.snapshot,
            lambda: int(self.winId()),
        )

        self.setWindowTitle("PoE2 智能物价过滤器 (SmartFilter)")
        self.resize(1220, 820)
        self._build_ui()
        self._load_state_to_ui()
        self._loading = False
        self._apply_overlay_settings()

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        main_layout = QVBoxLayout(root)
        main_layout.setSpacing(10)
        main_layout.addWidget(self._build_top_bar())

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_core_tab(), "核心设置")
        self.tabs.addTab(self._build_packs_tab(), "流派与底子")
        self.tabs.addTab(self._build_lists_tab(), "黑白名单")
        self.tabs.addTab(self._build_report_tab(), "物价与生成报告")
        self.tabs.addTab(self._build_shss_tab(), "汉化补丁 (Steam/官网)")
        self.tabs.addTab(self._build_client_labels_tab(), "客户端标价")
        main_layout.addWidget(self.tabs, 1)

        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("就绪。点击「一键拉取物价并生成」或「仅用缓存重新生成」。")

    def _build_top_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("card")
        grid = QGridLayout(bar)
        grid.setSpacing(8)

        self.league_combo = QComboBox()
        self.league_combo.setEditable(True)
        self.league_combo.setMinimumWidth(190)
        self.league_combo.currentTextChanged.connect(lambda v: self._update_cfg("league", v.strip()))

        self.refresh_league_btn = QPushButton("刷新赛季")
        self.refresh_league_btn.clicked.connect(self._on_refresh_leagues)

        self.proxy_edit = QLineEdit()
        self.proxy_edit.setPlaceholderText("留空=自动直连/系统代理 (如用代理可填 http://127.0.0.1:7890)")
        self.proxy_edit.textChanged.connect(lambda v: self._update_cfg("proxy", v.strip()))

        self.filename_edit = QLineEdit()
        self.filename_edit.textChanged.connect(lambda v: self._update_cfg("output_filename", v.strip()))

        self.dir_btn = QPushButton("选择目录")
        self.dir_btn.clicked.connect(self._on_pick_dir)
        self.dir_label = QLabel()
        self.dir_label.setStyleSheet("color: #9aa2b1;")

        self.rate_pill = QLabel("1 Divine ≈ -- Ex | 未拉取")
        self.rate_pill.setObjectName("pill")

        self.fetch_gen_btn = QPushButton("一键拉取物价并生成")
        self.fetch_gen_btn.setObjectName("primaryBtn")
        self.fetch_gen_btn.clicked.connect(self._on_fetch_and_generate)

        self.cache_gen_btn = QPushButton("仅用缓存重新生成")
        self.cache_gen_btn.clicked.connect(self._on_cache_generate)

        grid.addWidget(QLabel("赛季:"), 0, 0)
        grid.addWidget(self.league_combo, 0, 1)
        grid.addWidget(self.refresh_league_btn, 0, 2)
        grid.addWidget(QLabel("代理:"), 0, 3)
        grid.addWidget(self.proxy_edit, 0, 4)
        grid.addWidget(self.rate_pill, 0, 5, 1, 2, Qt.AlignRight)

        grid.addWidget(QLabel("输出文件名:"), 1, 0)
        grid.addWidget(self.filename_edit, 1, 1)
        grid.addWidget(self.dir_btn, 1, 2)
        grid.addWidget(self.dir_label, 1, 3, 1, 2)
        grid.addWidget(self.cache_gen_btn, 1, 5)
        grid.addWidget(self.fetch_gen_btn, 1, 6)
        grid.setColumnStretch(4, 1)
        return bar

    def _build_core_tab(self) -> QWidget:
        tab = QWidget()
        layout = QHBoxLayout(tab)
        self._core_widgets: dict[str, Any] = {}

        left_box = QGroupBox("价值分档与掉落门槛")
        left_form = QFormLayout(left_box)
        spin_defs: list[tuple[str, str, bool, float, float, str]] = [
            ("min_currency_ex", "通货最低门槛", True, 0.0, 5000.0, " Ex"),
            ("min_rune_ex", "符文最低门槛", True, 0.0, 5000.0, " Ex"),
            ("min_unique_ex", "暗金最低门槛", True, 0.0, 5000.0, " Ex"),
            ("tier1_ex", "T1 高价线", True, 1.0, 10000.0, " Ex"),
            ("tier0_div_multiplier", "T0 神级倍率", True, 0.1, 100.0, " Div"),
            ("min_waystone_tier", "引路石最低 T 阶", False, 1, 16, " T"),
            ("min_uncut_skill_level", "技能石最低等级", False, 1, 20, " 级"),
            ("min_uncut_spirit_level", "精魂石最低等级", False, 1, 20, " 级"),
            ("min_uncut_support_level", "辅助石最低等级 (6=全藏)", False, 1, 6, " 级"),
            ("base_min_ilvl", "蓝/金装最低物等", False, 1, 100, " ilvl"),
            ("high_base_ilvl", "白底子最低物等 (81/82)", False, 1, 100, " ilvl"),
            ("min_unid_tier", "蓝/金装未鉴定阶级门槛 (0=不限)", False, 0, 5, " 阶"),
            ("min_gold_stack", "金币堆叠下限", False, 0, 50000, " 金"),
        ]
        for attr, label, is_float, lo, hi, suffix in spin_defs:
            w: QDoubleSpinBox | QSpinBox = QDoubleSpinBox() if is_float else QSpinBox()
            w.setRange(lo, hi)  # type: ignore[arg-type]
            w.setSuffix(suffix)
            if is_float:
                w.setDecimals(1)
                w.setSingleStep(1.0 if attr != "tier0_div_multiplier" else 0.5)
            w.valueChanged.connect(lambda val, k=attr: self._update_cfg(k, val))
            self._core_widgets[attr] = w
            left_form.addRow(label + ":", w)

        right_box = QGroupBox("音效与做装胚子策略")
        right_layout = QVBoxLayout(right_box)
        chk_defs = [
            ("use_custom_sounds", "复用本地 音效\\ 语音包 (CustomAlertSound)"),
            ("keep_extra_sockets", "保留多孔胚子 (Sockets > 阈值)"),
            ("keep_high_quality", "保留高品质胚子 (Quality >= 20)"),
            ("keep_twice_corrupted", "保留双瓦/已腐化非暗金装备 (关闭则隐藏)"),
            ("keep_chance_bases", "保留机会石高价值底子"),
            ("hide_cheap_expedition", "屏蔽低价炸坟产物 (Logbook/Artifact)"),
        ]
        for attr, text in chk_defs:
            cb = QCheckBox(text)
            cb.toggled.connect(lambda val, k=attr: self._update_cfg(k, val))
            self._core_widgets[attr] = cb
            right_layout.addWidget(cb)

        overlay_box = QGroupBox("悬浮行情查价条（不改客户端，与易刷完全共存）")
        ov_layout = QVBoxLayout(overlay_box)
        self.overlay_chk = QCheckBox("启用游戏内悬浮查价条（鼠标悬停物品按快捷键秒看价格）")
        self.overlay_chk.toggled.connect(self._on_overlay_changed)
        hk_row = QHBoxLayout()
        hk_row.addWidget(QLabel("查价快捷键 (避开 Ctrl+C):"))
        self.overlay_hotkey_combo = QComboBox()
        self.overlay_hotkey_combo.addItems(list(HOTKEY_PRESETS.keys()))
        self.overlay_hotkey_combo.currentTextChanged.connect(self._on_overlay_changed)
        hk_row.addWidget(self.overlay_hotkey_combo)
        test_ov_btn = QPushButton("测试弹窗")
        test_ov_btn.clicked.connect(self._overlay.show_demo_popup)
        hk_row.addWidget(test_ov_btn)
        hk_row.addStretch(1)
        self.overlay_status_lbl = QLabel("未启用")
        self.overlay_status_lbl.setStyleSheet("color: #9aa2b1; font-size: 12px;")
        self.overlay_status_lbl.setWordWrap(True)
        ov_layout.addWidget(self.overlay_chk)
        ov_layout.addLayout(hk_row)
        ov_layout.addWidget(self.overlay_status_lbl)

        right_layout.addSpacing(8)
        right_layout.addWidget(overlay_box)
        right_layout.addStretch(1)

        layout.addWidget(left_box, 1)
        layout.addWidget(right_box, 1)
        return tab

    def _build_packs_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        vbox = QVBoxLayout(container)
        self._pack_checks: dict[str, QCheckBox] = {}

        ordered = sorted(BUILD_PACKS.items(), key=lambda kv: not bool(kv[1].get("is_personal")))
        for pack_id, info in ordered:
            is_personal = bool(info.get("is_personal"))
            card = QFrame()
            card.setObjectName("personalCard" if is_personal else "card")
            c_layout = QVBoxLayout(card)
            title = info.get("label", pack_id) + ("  [专属置顶]" if is_personal else "")
            cb = QCheckBox(title)
            cb.setStyleSheet("font-weight: bold; color: #e6b85c;" if is_personal else "font-weight: bold;")
            cb.toggled.connect(self._on_pack_toggled)
            self._pack_checks[pack_id] = cb

            desc = QLabel(info.get("description", ""))
            desc.setWordWrap(True)
            classes = ", ".join(info.get("classes", [])) or "无"
            bases = info.get("base_types", [])
            preview = ", ".join(bases[:8]) + (f" ... (共 {len(bases)} 个底子)" if len(bases) > 8 else "")
            meta = QLabel(f"类别: {classes}\n代表底子: {preview}")
            meta.setWordWrap(True)
            meta.setStyleSheet("color: #9aa2b1; font-size: 12px;")

            c_layout.addWidget(cb)
            c_layout.addWidget(desc)
            c_layout.addWidget(meta)
            vbox.addWidget(card)
        vbox.addStretch(1)
        scroll.setWidget(container)
        return scroll

    def _build_lists_tab(self) -> QWidget:
        tab = QWidget()
        layout = QHBoxLayout(tab)
        self.whitelist_edit = QPlainTextEdit()
        self.blacklist_edit = QPlainTextEdit()
        self.whitelist_edit.textChanged.connect(lambda: self._sync_text_list("whitelist_bases", self.whitelist_edit))
        self.blacklist_edit.textChanged.connect(lambda: self._sync_text_list("blacklist_bases", self.blacklist_edit))

        for title, editor, tip in [
            ("强制白名单 (每行一个 BaseType，无视价格必显)", self.whitelist_edit, "例如: Divine Orb"),
            ("强制黑名单 (每行一个 BaseType，无视价格必藏)", self.blacklist_edit, "例如: Djinn Barya"),
        ]:
            box = QGroupBox(title)
            v = QVBoxLayout(box)
            editor.setPlaceholderText(tip)
            v.addWidget(editor)
            layout.addWidget(box, 1)
        return tab

    def _build_report_tab(self) -> QWidget:
        tab = QWidget()
        vbox = QVBoxLayout(tab)
        top_row = QHBoxLayout()
        self.report_summary = QLabel("尚未生成过滤规则。请点击上方按钮生成。")
        self.report_summary.setStyleSheet("color: #e6b85c; font-weight: bold;")
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜索通货 / 暗金 / 底子名...")
        self.search_edit.setMaximumWidth(280)
        self.search_edit.textChanged.connect(self._refresh_report_tables)
        top_row.addWidget(self.report_summary, 1)
        top_row.addWidget(self.search_edit)
        vbox.addLayout(top_row)

        splitter = QSplitter(Qt.Horizontal)
        self.unique_table = self._make_table(["暗金底子 (BaseType)", "档位", "最高(Ex)", "最低(Ex)", "包含暗金"])
        self.currency_table = self._make_table(["通货/产物名称", "类别", "实时价(Ex)", "档位"])
        splitter.addWidget(self.unique_table)
        splitter.addWidget(self.currency_table)
        vbox.addWidget(splitter, 1)
        return tab

    def _build_shss_tab(self) -> QWidget:
        tab = QWidget()
        vbox = QVBoxLayout(tab)
        vbox.setSpacing(10)

        notice_card = QFrame()
        notice_card.setObjectName("personalCard")
        notice_layout = QVBoxLayout(notice_card)
        notice_layout.setContentsMargins(10, 8, 10, 8)
        pack_exists = DEFAULT_SHSS_PACK_PATH.is_file()
        pack_hint = (
            f"已内置补丁包：{DEFAULT_SHSS_PACK_PATH.name}（1.0.0c [SHSS]双切繁转简(查价)_v1.0，831 个补丁文件）"
            if pack_exists
            else f"未检测到补丁包：{DEFAULT_SHSS_PACK_PATH}（请确认 patch\\shss_1.0.0c.shss 与程序在同一目录）"
        )
        self.shss_notice = QLabel(
            "同时支持 Steam 版 (Bundles2\\_.index.bin) 与 官网独立版 (Content.ggpk)！\n"
            "• Steam 版写入独立子包 ShssBundle，不动官方 Tiny.V0.1.bundle.bin；\n"
            "• 官网版采用末尾追加 + FREE 链表挂接（不拷贝百G文件，通过官方 PackCheck，0.05 秒无损还原）；\n"
            "• 安装/还原前请先完全关闭《流放之路 2》。\n"
            + pack_hint
        )
        self.shss_notice.setWordWrap(True)
        self.shss_notice.setStyleSheet("color: #e6b85c; font-weight: bold;")
        notice_layout.addWidget(self.shss_notice)
        vbox.addWidget(notice_card)

        cfg_box = QGroupBox("SHSS 简中汉化+功能补丁安装 (Steam & 官网独立版通用)")
        cfg_layout = QVBoxLayout(cfg_box)

        dir_row = QHBoxLayout()
        dir_row.addWidget(QLabel("流放之路2安装目录:"))
        self.shss_dir_edit = QLineEdit()
        self.shss_dir_edit.setPlaceholderText(r"选择 Steam 版或官网独立版安装目录（含 Bundles2 或 Content.ggpk）")
        self.shss_dir_edit.textChanged.connect(self._on_shss_dir_changed)
        self.shss_pick_dir_btn = QPushButton("选择目录")
        self.shss_pick_dir_btn.clicked.connect(self._on_pick_poe_dir)
        self.shss_pick_file_btn = QPushButton("直接选 _.index.bin / Content.ggpk")
        self.shss_pick_file_btn.clicked.connect(self._on_pick_index_file)
        dir_row.addWidget(self.shss_dir_edit, 1)
        dir_row.addWidget(self.shss_pick_dir_btn)
        dir_row.addWidget(self.shss_pick_file_btn)
        cfg_layout.addLayout(dir_row)

        self.shss_preserve_eni_chk = QCheckBox(
            "自动保留易泥通货标价 (EniBundle 共存，跳过 47 个重合文件；未装易泥的纯净客户端自动装全量 831 个，推荐)"
        )
        self.shss_preserve_eni_chk.setChecked(True)
        cfg_layout.addWidget(self.shss_preserve_eni_chk)

        btn_row = QHBoxLayout()
        self.shss_install_btn = QPushButton("一键安装 SHSS 汉化补丁 (Steam / 官网版)")
        self.shss_install_btn.setObjectName("primaryBtn")
        self.shss_install_btn.clicked.connect(self._on_install_shss)
        self.shss_restore_btn = QPushButton("一键还原客户端备份")
        self.shss_restore_btn.clicked.connect(self._on_restore_shss)
        btn_row.addWidget(self.shss_install_btn)
        btn_row.addWidget(self.shss_restore_btn)
        btn_row.addStretch(1)
        cfg_layout.addLayout(btn_row)
        vbox.addWidget(cfg_box)

        log_box = QGroupBox("安装与校验日志")
        log_layout = QVBoxLayout(log_box)
        self.shss_log = QPlainTextEdit()
        self.shss_log.setReadOnly(True)
        self.shss_log.setPlaceholderText("点击「一键安装 SHSS 汉化补丁」后，将在此实时显示识别结果、写入进度与 SHA-256 回读校验...")
        log_layout.addWidget(self.shss_log, 1)
        vbox.addWidget(log_box, 1)
        return tab

    def _build_client_labels_tab(self) -> QWidget:
        tab = QWidget()
        vbox = QVBoxLayout(tab)
        vbox.setSpacing(10)

        notice_card = QFrame()
        notice_card.setObjectName("personalCard")
        notice_layout = QVBoxLayout(notice_card)
        notice_layout.setContentsMargins(10, 8, 10, 8)
        self.label_notice = QLabel(
            "提示：仅标注暗金与高价底子，不覆盖易泥通货标注；"
            "同时支持 Steam 版 (Bundles2\\_.index.bin) 与官网独立版 (Content.ggpk，采用末尾追加+秒级无损还原，不拷贝百G文件)；"
            "写入前请先关闭流放之路2。"
        )
        self.label_notice.setWordWrap(True)
        self.label_notice.setStyleSheet("color: #e6b85c; font-weight: bold;")
        notice_layout.addWidget(self.label_notice)
        vbox.addWidget(notice_card)

        cfg_box = QGroupBox("客户端目录与标价策略")
        cfg_layout = QVBoxLayout(cfg_box)

        dir_row = QHBoxLayout()
        dir_row.addWidget(QLabel("流放之路2安装目录:"))
        self.poe_dir_edit = QLineEdit()
        self.poe_dir_edit.setPlaceholderText(r"E:\SteamLibrary\steamapps\common\Path of Exile 2")
        self.poe_dir_edit.textChanged.connect(lambda v: self._update_cfg("poe_install_dir", v.strip()))
        self.pick_poe_dir_btn = QPushButton("选择目录")
        self.pick_poe_dir_btn.clicked.connect(self._on_pick_poe_dir)
        self.pick_index_btn = QPushButton("直接选 _.index.bin / Content.ggpk")
        self.pick_index_btn.clicked.connect(self._on_pick_index_file)
        dir_row.addWidget(self.poe_dir_edit, 1)
        dir_row.addWidget(self.pick_poe_dir_btn)
        dir_row.addWidget(self.pick_index_btn)
        cfg_layout.addLayout(dir_row)

        chk_row = QHBoxLayout()
        self._label_checks: dict[str, QCheckBox] = {}
        label_chk_defs = [
            ("label_uniques", "标注全部暗金价格（含 1e 垃圾暗金）"),
            ("label_unique_bases", "标注未鉴定暗金/多基底最高价（[暗≤xxx]）"),
            ("label_hot_bases", "标注高价做装胚子标签（[大剑BD] / [热胚]）"),
        ]
        for attr, text in label_chk_defs:
            cb = QCheckBox(text)
            cb.toggled.connect(lambda val, k=attr: self._update_cfg(k, val))
            self._label_checks[attr] = cb
            chk_row.addWidget(cb)
        chk_row.addStretch(1)
        cfg_layout.addLayout(chk_row)

        btn_row = QHBoxLayout()
        self.label_preview_btn = QPushButton("预览标价清单（只读）")
        self.label_preview_btn.clicked.connect(self._on_preview_labels)
        self.label_apply_btn = QPushButton("应用标价到客户端")
        self.label_apply_btn.setObjectName("primaryBtn")
        self.label_apply_btn.clicked.connect(self._on_apply_labels)
        self.label_restore_btn = QPushButton("一键还原备份")
        self.label_restore_btn.clicked.connect(self._on_restore_labels)
        btn_row.addWidget(self.label_preview_btn)
        btn_row.addWidget(self.label_apply_btn)
        btn_row.addWidget(self.label_restore_btn)
        btn_row.addStretch(1)
        cfg_layout.addLayout(btn_row)
        vbox.addWidget(cfg_box)

        filter_row = QHBoxLayout()
        self.label_summary = QLabel("尚未预览。点击「预览标价清单（只读）」查看将标注的暗金与高价底子。")
        self.label_summary.setStyleSheet("color: #e6b85c; font-weight: bold;")
        self.label_search_edit = QLineEdit()
        self.label_search_edit.setPlaceholderText("按英文名 / 中文名 / 类别过滤...")
        self.label_search_edit.setMaximumWidth(280)
        self.label_search_edit.textChanged.connect(self._refresh_label_table)
        filter_row.addWidget(self.label_summary, 1)
        filter_row.addWidget(self.label_search_edit)
        vbox.addLayout(filter_row)

        self.label_table = self._make_table(["类别", "英文原名", "原中文名", "标注后新名", "价格/说明"])
        vbox.addWidget(self.label_table, 1)
        return tab

    @staticmethod
    def _make_table(headers: list[str]) -> QTableWidget:
        tbl = QTableWidget(0, len(headers))
        tbl.setHorizontalHeaderLabels(headers)
        tbl.setAlternatingRowColors(True)
        tbl.setEditTriggers(QTableWidget.NoEditTriggers)
        tbl.setSelectionBehavior(QTableWidget.SelectRows)
        tbl.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        tbl.verticalHeader().setVisible(False)
        return tbl

    def _load_state_to_ui(self) -> None:
        if self.league_combo.findText(self.config.league) < 0:
            self.league_combo.addItem(self.config.league)
        self.league_combo.setCurrentText(self.config.league)
        self.proxy_edit.setText(self.config.proxy)
        self.filename_edit.setText(self.config.output_filename)
        self.dir_label.setText(self.config.output_dir)
        self.dir_label.setToolTip(self.config.output_dir)

        for attr, widget in self._core_widgets.items():
            val = getattr(self.config, attr)
            if isinstance(widget, QCheckBox):
                widget.setChecked(bool(val))
            else:
                widget.setValue(val)

        enabled = set(self.config.enabled_build_packs)
        for pid, cb in self._pack_checks.items():
            cb.setChecked(pid in enabled)

        self.whitelist_edit.setPlainText("\n".join(self.config.whitelist_bases))
        self.blacklist_edit.setPlainText("\n".join(self.config.blacklist_bases))
        self.poe_dir_edit.setText(self.config.poe_install_dir)
        self.shss_dir_edit.setText(self.config.poe_install_dir)
        for attr, cb in self._label_checks.items():
            cb.setChecked(bool(getattr(self.config, attr)))
        self.overlay_chk.setChecked(bool(self.config.overlay_enabled))
        if self.overlay_hotkey_combo.findText(self.config.overlay_hotkey) >= 0:
            self.overlay_hotkey_combo.setCurrentText(self.config.overlay_hotkey)
        self._update_rate_pill()

    def _on_overlay_changed(self, *_args: Any) -> None:
        if self._loading:
            return
        self.config.overlay_enabled = self.overlay_chk.isChecked()
        self.config.overlay_hotkey = self.overlay_hotkey_combo.currentText()
        self.config.save()
        self._apply_overlay_settings()

    def _apply_overlay_settings(self) -> None:
        ok, msg = self._overlay.apply_settings(self.config.overlay_enabled, self.config.overlay_hotkey)
        self.overlay_status_lbl.setText(msg)
        self.overlay_status_lbl.setStyleSheet(
            "color: #66d18f; font-size: 12px;" if (ok and self.config.overlay_enabled) else "color: #e6a23c; font-size: 12px;"
        )

    def closeEvent(self, event) -> None:  # noqa: N802
        self._overlay.unregister()
        super().closeEvent(event)

    def _update_cfg(self, key: str, value: Any) -> None:
        if self._loading:
            return
        setattr(self.config, key, value)
        self.config.save()

    def _on_pack_toggled(self) -> None:
        if self._loading:
            return
        self.config.enabled_build_packs = [pid for pid, cb in self._pack_checks.items() if cb.isChecked()]
        self.config.save()

    def _sync_text_list(self, key: str, editor: QPlainTextEdit) -> None:
        if self._loading:
            return
        lines = [line.strip() for line in editor.toPlainText().splitlines() if line.strip()]
        setattr(self.config, key, lines)
        self.config.save()

    def _on_pick_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "选择过滤器输出目录", self.config.output_dir)
        if chosen:
            self.config.output_dir = chosen
            self.dir_label.setText(chosen)
            self.dir_label.setToolTip(chosen)
            self.config.save()

    def _on_refresh_leagues(self) -> None:
        self.refresh_league_btn.setEnabled(False)
        self.status_bar.showMessage("正在刷新国际服赛季列表...")
        self._league_worker = LeagueWorker(self.config.proxy)
        self._league_worker.succeeded.connect(self._on_leagues_loaded)
        self._league_worker.start()

    def _on_leagues_loaded(self, leagues: list[str]) -> None:
        self.refresh_league_btn.setEnabled(True)
        cur = self.league_combo.currentText().strip()
        self._loading = True
        self.league_combo.clear()
        self.league_combo.addItems(leagues)
        if cur:
            if self.league_combo.findText(cur) < 0:
                self.league_combo.addItem(cur)
            self.league_combo.setCurrentText(cur)
        self._loading = False
        self.status_bar.showMessage(f"赛季列表已刷新，共 {len(leagues)} 个。")

    def _set_busy(self, busy: bool) -> None:
        self.fetch_gen_btn.setEnabled(not busy)
        self.cache_gen_btn.setEnabled(not busy)

    def _on_fetch_and_generate(self) -> None:
        self._set_busy(True)
        self.status_bar.showMessage("正在后台拉取实时物价...")
        self._worker = FetchWorker(self.config.league, self.config.proxy)
        self._worker.progress.connect(self.status_bar.showMessage)
        self._worker.succeeded.connect(self._on_fetch_succeeded)
        self._worker.failed.connect(self._on_fetch_failed)
        self._worker.start()

    def _on_fetch_succeeded(self, snapshot: MarketSnapshot) -> None:
        self.snapshot = snapshot
        self._update_rate_pill()
        self._run_generation(snapshot)
        self._set_busy(False)

    def _on_fetch_failed(self, err: str) -> None:
        self._set_busy(False)
        self.status_bar.showMessage(f"拉取失败: {err}")
        QMessageBox.warning(self, "物价拉取失败", err)

    def _on_cache_generate(self) -> None:
        snap = load_market_cache()
        if not snap:
            QMessageBox.information(self, "无本地缓存", "尚未找到本地物价缓存，请先点击「一键拉取物价并生成」。")
            return
        self.snapshot = snap
        self._update_rate_pill()
        self._run_generation(snap)

    def _run_generation(self, snapshot: MarketSnapshot) -> None:
        try:
            filter_text, report = generate_filter(self.config, snapshot)
            out_path = Path(report.output_path) if report.output_path else Path(self.config.output_dir) / self.config.output_filename
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(filter_text, encoding="utf-8")
            warnings = validate_filter_text(filter_text, out_path.parent)
            for w in warnings:
                if w not in report.warnings:
                    report.warnings.append(w)
            self.last_report = report
            self._refresh_report_tables()
            self.tabs.setCurrentIndex(3)
            warn_txt = f" | 校验警告: {len(report.warnings)}" if report.warnings else ""
            self.status_bar.showMessage(f"生成成功 ({report.total_rules} 条规则){warn_txt} -> {out_path}")
        except Exception as exc:
            self.status_bar.showMessage(f"生成失败: {exc}")
            QMessageBox.critical(self, "生成失败", str(exc))

    def _update_rate_pill(self) -> None:
        if self.snapshot:
            self.rate_pill.setText(f"1 Divine ≈ {self.snapshot.divine_price_ex:.1f} Ex | {self.snapshot.fetched_at}")
        else:
            self.rate_pill.setText("1 Divine ≈ -- Ex | 未拉取")

    def _refresh_report_tables(self) -> None:
        rep = self.last_report
        if not rep:
            return
        multi_cnt = sum(1 for g in rep.kept_unique_groups if g.is_multi_base)
        warn_info = f" | 警告 {len(rep.warnings)}" if rep.warnings else ""
        self.report_summary.setText(
            f"保留通货 {len(rep.kept_currencies)} | 隐藏通货 {len(rep.hidden_currencies)} | "
            f"高亮暗金底子 {len(rep.kept_unique_groups)} (多基底 {multi_cnt}) | 低价暗金(低调显示) {len(rep.hidden_unique_groups)}{warn_info}"
        )
        self.report_summary.setToolTip("\n".join(rep.warnings) if rep.warnings else "")
        kw = self.search_edit.text().strip().lower()

        all_groups = rep.kept_unique_groups + rep.hidden_unique_groups
        filtered_g = [
            g for g in all_groups
            if not kw or kw in g.base_type.lower() or any(kw in it.name.lower() for it in g.items)
        ]
        self.unique_table.setRowCount(len(filtered_g))
        for r, g in enumerate(filtered_g):
            label, color = TIER_LABELS.get(g.tier, (g.tier, "#e2e4e9"))
            names = ", ".join(f"{it.name}({it.price_ex:.1f})" for it in g.items[:3])
            if len(g.items) > 3:
                names += f" 等{len(g.items)}件"
            vals = [g.base_type, label, f"{g.max_price_ex:.1f}", f"{g.min_price_ex:.1f}", names]
            for c, txt in enumerate(vals):
                item = QTableWidgetItem(txt)
                if c == 1:
                    item.setForeground(QColor(color))
                self.unique_table.setItem(r, c, item)

        curr_rows = [
            (n, cat, px, TIER_LABELS.get(tier, (tier, "#66ccff"))[0], TIER_LABELS.get(tier, (tier, "#66ccff"))[1])
            for n, cat, px, tier in rep.kept_currencies
        ] + [
            (n, cat, px, "已隐藏", "#788090")
            for n, cat, px in rep.hidden_currencies
        ]
        filtered_c = [row for row in curr_rows if not kw or kw in row[0].lower() or kw in row[1].lower()]
        self.currency_table.setRowCount(len(filtered_c))
        for r, (n, cat, px, t_txt, t_col) in enumerate(filtered_c):
            for c, txt in enumerate([n, cat, f"{px:.2f}", t_txt]):
                item = QTableWidgetItem(txt)
                if c == 3:
                    item.setForeground(QColor(t_col))
                self.currency_table.setItem(r, c, item)

    def _on_shss_dir_changed(self, text: str) -> None:
        val = text.strip()
        if self.poe_dir_edit.text().strip() != val:
            self.poe_dir_edit.setText(val)
        self._update_cfg("poe_install_dir", val)

    def _on_pick_poe_dir(self) -> None:
        current = self.poe_dir_edit.text().strip() or self.config.poe_install_dir
        chosen = QFileDialog.getExistingDirectory(self, "选择流放之路2安装目录", current)
        if chosen:
            self.poe_dir_edit.setText(chosen)
            self.shss_dir_edit.setText(chosen)

    def _on_pick_index_file(self) -> None:
        current = self.poe_dir_edit.text().strip() or self.config.poe_install_dir
        chosen, _ = QFileDialog.getOpenFileName(
            self,
            "直接选择 PoE2 的 _.index.bin 或 Content.ggpk 文件",
            current,
            "PoE2 Client (_.index.bin Content.ggpk);;All Files (*.*)",
        )
        if chosen:
            p = Path(chosen)
            if p.name.lower() == "_.index.bin" and p.parent.name.lower() == "bundles2":
                resolved = str(p.parent.parent)
            elif p.name.lower() == "content.ggpk":
                resolved = str(p.parent)
            else:
                resolved = chosen
            self.poe_dir_edit.setText(resolved)
            self.shss_dir_edit.setText(resolved)

    def _set_shss_busy(self, busy: bool) -> None:
        self.shss_install_btn.setEnabled(not busy)
        self.shss_restore_btn.setEnabled(not busy)
        self.shss_pick_dir_btn.setEnabled(not busy)
        self.shss_pick_file_btn.setEnabled(not busy)

    def _append_shss_log(self, msg: str) -> None:
        self.shss_log.appendPlainText(msg)
        self.status_bar.showMessage(msg)

    def _on_install_shss(self) -> None:
        if is_poe2_running():
            QMessageBox.warning(
                self,
                "请先关闭流放之路2",
                "检测到流放之路2（PathOfExile）正在运行！\n请先关闭游戏客户端后再安装汉化补丁。",
            )
            return
        poe_dir = self.shss_dir_edit.text().strip() or self.config.poe_install_dir
        if not poe_dir:
            QMessageBox.warning(self, "未设置目录", "请先选择流放之路2安装目录。")
            return
        if not DEFAULT_SHSS_PACK_PATH.is_file():
            QMessageBox.warning(self, "缺少补丁包", f"未找到汉化补丁包：\n{DEFAULT_SHSS_PACK_PATH}")
            return
        preserve_eni = self.shss_preserve_eni_chk.isChecked()
        reply = QMessageBox.question(
            self,
            "确认安装 SHSS 汉化补丁",
            f"即将对以下游戏目录安装 SHSS 1.0.0c 简中汉化+功能补丁：\n{poe_dir}\n\n"
            "• 自动识别 Steam 版 (Bundles2) 或 官网独立版 (Content.ggpk)\n"
            f"• 易泥共存模式：{'开启（自动保留易泥通货标价）' if preserve_eni else '关闭（全量写入 831 个 SHSS 文件）'}\n"
            f"• 自动备份至 {self._label_backup_dir()}，随时可一键无损还原\n\n"
            "确认继续？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        self.shss_log.clear()
        self._set_shss_busy(True)
        self._shss_worker = ShssWorker("install", Path(poe_dir), self._label_backup_dir(), preserve_eni)
        self._shss_worker.progress.connect(self._append_shss_log)
        self._shss_worker.succeeded.connect(self._on_shss_succeeded)
        self._shss_worker.failed.connect(self._on_shss_failed)
        self._shss_worker.start()

    def _on_restore_shss(self) -> None:
        if is_poe2_running():
            QMessageBox.warning(
                self,
                "请先关闭流放之路2",
                "检测到流放之路2（PathOfExile）正在运行！\n请先关闭游戏客户端后再还原备份。",
            )
            return
        poe_dir = self.shss_dir_edit.text().strip() or self.config.poe_install_dir
        if not poe_dir:
            QMessageBox.warning(self, "未设置目录", "请先选择流放之路2安装目录。")
            return
        reply = QMessageBox.question(
            self,
            "确认还原客户端备份",
            f"将从 {self._label_backup_dir()} 无损还原客户端备份到：\n{poe_dir}\n"
            "（Steam 版恢复原 _.index.bin 并清理 ShssBundle；官网版 0.05 秒无损还原 Content.ggpk）。确认继续？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        self._set_shss_busy(True)
        self._shss_worker = ShssWorker("restore", Path(poe_dir), self._label_backup_dir())
        self._shss_worker.progress.connect(self._append_shss_log)
        self._shss_worker.succeeded.connect(self._on_shss_succeeded)
        self._shss_worker.failed.connect(self._on_shss_failed)
        self._shss_worker.start()

    def _on_shss_succeeded(self, action: str, payload: Any) -> None:
        self._set_shss_busy(False)
        if action == "install":
            mode, count, skipped = payload
            mode_txt = "官网独立版 (Content.ggpk)" if mode == "ggpk" else "Steam 版"
            msg = (
                f"SHSS 汉化补丁安装完成（{mode_txt}）！\n"
                f"已成功写入并校验 {count} 个补丁文件"
                + (f"，自动保留易泥重合文件 {skipped} 个。" if skipped else "。")
            )
            self._append_shss_log("[完成] " + msg.replace("\n", " "))
            QMessageBox.information(self, "汉化安装成功", msg)
        elif action == "restore":
            msg = str(payload)
            self._append_shss_log("[完成] " + msg)
            QMessageBox.information(self, "还原成功", msg)

    def _on_shss_failed(self, err: str) -> None:
        self._set_shss_busy(False)
        self._append_shss_log(f"[失败] {err}")
        QMessageBox.warning(self, "汉化补丁操作失败", err)

    def _ensure_label_snapshot(self) -> Optional[MarketSnapshot]:
        if self.snapshot is None:
            self.snapshot = load_market_cache()
            if self.snapshot is not None:
                self._update_rate_pill()
        if self.snapshot is None:
            QMessageBox.information(self, "无本地物价缓存", "尚未找到本地物价缓存，请先点击「一键拉取物价并生成」。")
            return None
        return self.snapshot

    def _current_label_options(self) -> LabelOptions:
        poe_dir = self.poe_dir_edit.text().strip() or self.config.poe_install_dir
        return LabelOptions(
            poe_dir=poe_dir,
            label_uniques=self._label_checks["label_uniques"].isChecked(),
            label_unique_bases=self._label_checks["label_unique_bases"].isChecked(),
            label_hot_bases=self._label_checks["label_hot_bases"].isChecked(),
        )

    @staticmethod
    def _label_backup_dir() -> Path:
        return APP_DIR / "backups"

    def _set_label_busy(self, busy: bool) -> None:
        self.label_preview_btn.setEnabled(not busy)
        self.label_apply_btn.setEnabled(not busy)
        self.label_restore_btn.setEnabled(not busy)
        self.pick_poe_dir_btn.setEnabled(not busy)

    def _start_label_worker(
        self,
        mode: str,
        poe_dir: Path,
        snapshot: Optional[MarketSnapshot],
        options: Optional[LabelOptions],
    ) -> None:
        self._set_label_busy(True)
        self._label_worker = LabelWorker(
            mode=mode,
            poe_dir=poe_dir,
            snapshot=snapshot,
            options=options,
            backup_dir=self._label_backup_dir(),
        )
        self._label_worker.progress.connect(self.status_bar.showMessage)
        self._label_worker.succeeded.connect(self._on_label_worker_succeeded)
        self._label_worker.failed.connect(self._on_label_worker_failed)
        self._label_worker.start()

    def _on_preview_labels(self) -> None:
        snap = self._ensure_label_snapshot()
        if snap is None:
            return
        opts = self._current_label_options()
        if not opts.poe_dir:
            QMessageBox.warning(self, "未设置目录", "请先选择流放之路2安装目录。")
            return
        self._start_label_worker("preview", Path(opts.poe_dir), snap, opts)

    def _on_apply_labels(self) -> None:
        if is_poe2_running():
            QMessageBox.warning(
                self,
                "请先关闭流放之路2",
                "检测到流放之路2（PathOfExile）正在运行！\n请先关闭游戏客户端后再应用客户端标价。",
            )
            return
        snap = self._ensure_label_snapshot()
        if snap is None:
            return
        opts = self._current_label_options()
        if not opts.poe_dir:
            QMessageBox.warning(self, "未设置目录", "请先选择流放之路2安装目录。")
            return
        reply = QMessageBox.question(
            self,
            "确认应用客户端标价",
            f"即将对以下游戏目录增量写入暗金与高价底子标价：\n{opts.poe_dir}\n\n"
            "• 不覆盖易泥通货标注\n"
            f"• Steam 版自动备份 _.index.bin.bak，官网版自动记录秒级还原元数据至 {self._label_backup_dir()}\n\n"
            "确认继续？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        self._start_label_worker("apply", Path(opts.poe_dir), snap, opts)

    def _on_restore_labels(self) -> None:
        if is_poe2_running():
            QMessageBox.warning(
                self,
                "请先关闭流放之路2",
                "检测到流放之路2（PathOfExile）正在运行！\n请先关闭游戏客户端后再还原备份。",
            )
            return
        poe_dir = self.poe_dir_edit.text().strip() or self.config.poe_install_dir
        if not poe_dir:
            QMessageBox.warning(self, "未设置目录", "请先选择流放之路2安装目录。")
            return
        reply = QMessageBox.question(
            self,
            "确认还原备份",
            f"将从 {self._label_backup_dir()} 无损还原客户端备份到：\n{poe_dir}\n"
            "（Steam 版恢复 _.index.bin 并清理 SmartFilterBundle；官网版秒级还原 Content.ggpk）。确认继续？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        self._start_label_worker("restore", Path(poe_dir), None, None)

    def _on_label_worker_succeeded(self, mode: str, payload: Any) -> None:
        self._set_label_busy(False)
        if mode == "preview":
            self._label_previews = list(payload)
            self._refresh_label_table()
            self.status_bar.showMessage(f"标价预览生成完成，共 {len(self._label_previews)} 条。")
        elif mode == "apply":
            modified, items = payload
            self._label_previews = list(items)
            self._refresh_label_table()
            msg = f"客户端标价应用完成：共更新 {modified} 条记录（预览清单 {len(self._label_previews)} 条）。"
            self.status_bar.showMessage(msg)
            QMessageBox.information(self, "应用成功", msg)
        elif mode == "restore":
            self._label_previews = []
            self._refresh_label_table()
            self.label_summary.setText(str(payload))
            self.status_bar.showMessage(str(payload))
            QMessageBox.information(self, "还原成功", str(payload))

    def _on_label_worker_failed(self, err: str) -> None:
        self._set_label_busy(False)
        self.status_bar.showMessage(f"客户端标价失败: {err}")
        QMessageBox.warning(self, "客户端标价失败", err)

    def _refresh_label_table(self) -> None:
        items = self._label_previews
        if not items:
            self.label_summary.setText("尚未预览。点击「预览标价清单（只读）」查看将标注的暗金与高价底子。")
            self.label_table.setRowCount(0)
            return

        u_cnt = sum(1 for it in items if it.category == "暗金")
        ub_cnt = sum(1 for it in items if it.category == "暗金底子")
        hb_cnt = sum(1 for it in items if it.category == "高价胚子")
        summary = f"共 {len(items)} 条：暗金 {u_cnt} / 暗金底子 {ub_cnt} / 高价胚子 {hb_cnt}"

        kw = self.label_search_edit.text().strip().lower()
        filtered = [
            it
            for it in items
            if not kw
            or kw in it.category.lower()
            or kw in it.en_name.lower()
            or kw in it.old_zh.lower()
            or kw in it.new_zh.lower()
            or kw in it.price_hint.lower()
        ]
        if kw:
            summary += f"（当前显示 {len(filtered)} 条）"
        self.label_summary.setText(summary)

        self.label_table.setRowCount(len(filtered))
        for r, it in enumerate(filtered):
            vals = [it.category, it.en_name, it.old_zh, it.new_zh, it.price_hint]
            for c, txt in enumerate(vals):
                cell = QTableWidgetItem(txt)
                if c == 0:
                    cell.setForeground(QColor(LABEL_CATEGORY_COLORS.get(it.category, "#e2e4e9")))
                elif c == 3:
                    cell.setForeground(QColor("#e6b85c"))
                self.label_table.setItem(r, c, cell)


def run_app() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setFont(QFont("Microsoft YaHei UI", 10))
    app.setStyleSheet(DARK_QSS)
    win = SmartFilterWindow()
    win.show()
    return app.exec()
