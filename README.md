# PoE2 本地工具链总览（PoB2 + 实时查价 + 天赋可视化 + Agent Skills）

面向多机同步与朋友分享的轻量化 **Path of Exile 2** 本地工具链：仓库只跟踪轻量脚本、配置与 Agent Skills，不提交数百 MB 的外部二进制与任何个人角色/凭据文件。

---

## 快速开始（新电脑 / 分享给朋友）

```powershell
git clone https://github.com/Juziweidejiu/poe2.git
cd poe2

# 一键安装官方 PoB-PoE2 v0.28.0 Portable + 无头运行脚本（推荐，默认走系统代理防断流）
powershell -ExecutionPolicy Bypass -File .\setup.ps1 -Component pob2

# 如需同时安装 poe2brain 与 pob4agents2：
# powershell -ExecutionPolicy Bypass -File .\setup.ps1 -Component all -Region international

# 可选：天赋图渲染/截图自动标注依赖
pip install pillow numpy
```

> 若你的 PoB2 已安装在其他目录（无需重复下载），设置环境变量 `POB2_DIR` 即可直接复用：
> ```powershell
> $env:POB2_DIR = "D:\path\to\PathOfBuilding-PoE2"
> ```

---

## 1. 官方 PoB-PoE2 + 极简无头 CLI (`pob_cli.py`)
- **`PathOfBuilding-PoE2/`** — 官方社区版 **Path of Building - PoE2 v0.28.0 Portable**（含 `0_1`–`1_0` 天赋树与预建 `Data/ModCache.lua`）
  - **GUI 可视化**：双击 `PathOfBuilding-PoE2/Path of Building-PoE2.exe`
  - **无头补充文件**：`HeadlessWrapper.lua`、`_SimpleGraphic.def.lua`（官方 `v0.28.0` tag）
- **`pob_cli.py`** — 零第三方依赖 Python CLI，直接驱动 PoB 自带 x64 LuaJIT (`lua51.dll`)：
  - `python pob_cli.py decode <code|file|url> [-o build.xml]`
  - `python pob_cli.py encode <build.xml>`
  - `python pob_cli.py stats  <code|file|url> [--full]`
  - `python pob_cli.py diff   <base> <other>`
  - `python pob_cli.py eval   <source> -f script.lua` 或 `-c "lua code"`
  - 已内置 `io.read` 拦截保护，启动报错时立即抛出异常而非无头挂死。

## 2. 实时市集与物价辅助 (`tools/market_price.py`)
**零第三方依赖、免 `POESESSID`**，仅调用公开只读接口（`poe.ninja` PoE2 汇率 + 官方 `trade2` 公开搜索/抓取，自动探测最新挑战赛季）：

```powershell
# 查看最新汇率与热门通货（1 D = ? E / ? C）
python tools/market_price.py rates

# 模糊查询符文 / 灵魂核心 / 偶像 / 传承辅助宝石 / 未雕刻宝石实时价
python tools/market_price.py price "Severing"
python tools/market_price.py price "Uul-Netol" --type LineageSupportGems

# 快速搜 Trade2 真实 securable 在售双手武器底价
python tools/market_price.py search-weapon --category weapon.twosword --min-pdps 750 --melee-lv 4 --max-div 40 --limit 5

# 直接解析任意 PoE2 官方市集搜索链接，抓取前 5 条挂单及词缀
python tools/market_price.py search-url "<trade2_search_url>" --limit 5
```

> **配装与查价避坑建议**：
> - 先拉实时市集再定预算，避免用经验估价导致买不起或溢价。
> - 改武器孔位前先确认是否存在 **插槽绑定（Socketed / cannot be removed）** 与 **`Limited to: 1`** 限制。
> - 测辅助宝石时留意词条互斥（例如禁用元素伤害但保留混沌伤害）。

## 3. 天赋点法图与自动注解工具 (`tools/render_tree_guide.py`)
直接读取 `PathOfBuilding-PoE2/TreeData/<ver>/tree.json`，支持 **3 种模式**：

```powershell
# ① 无截图直接生成深色游戏风格天赋点法总览图 + 右侧结构化注解栏（自动区分主树/武器套装 I/II/III）
python tools/render_tree_guide.py render build.xml -o out/tree_guide.png --title "推荐天赋点法"

# ② 对比两套 PoB 生成洗点路线图（红叉=洗掉，绿线=新点，可选自动计算真实 DPS/EHP 变化）
python tools/render_tree_guide.py diff base.xml target.xml -o out/respec_guide.png --focus-changes --calc-dps

# ③ 自动多尺度对齐到游戏内天赋树截图并叠加红绿标注（支持画外方向提示）
python tools/render_tree_guide.py annotate base.xml --screenshot tree.jpg --target target.xml -o out/annotated.png
# 或手动指定节点 ID：
python tools/render_tree_guide.py annotate base.xml --screenshot tree.jpg --remove 48006,44424 --add 25711,9020 -o out/annotated.png
```

- 可选 `--labels custom_cn.json`（格式：`{"节点ID或英文名": "中文名"}`）自动替换注解为中文名。
- 可选 `--notes tips.json`（JSON 字符串数组）在右侧面板追加避坑提示。
- 依赖：`pip install pillow`（模式 ③ 截图对齐额外需要 `pip install numpy`）。

## 4. 剪贴板/文本一键验装神器 (`tools/eval_item.py`)
在游戏内或市集按 `Ctrl+C` 复制单件装备，直接在本地 PoB2 无头引擎中**实算真实 DPS / EHP / 稀有度 (IIR) 变化**，并自动校对**力量/敏捷/智慧属性需求与火/冰/电 75% 抗性红线**（支持中英文装备文本）：

```powershell
# 读取系统剪贴板中的装备文本直接验装（默认模式）
python tools/eval_item.py build.xml --clipboard

# 强制指定槽位（如戒指双槽 Ring 1 / Ring 2，或 Boots / Gloves / Helmet / Body Armour / Belt / Weapon 1）
python tools/eval_item.py build.xml --clipboard --slot "Ring 1"

# 自定义属性与抗性红线，或从文本文件读取装备
python tools/eval_item.py build.xml --file item.txt --min-str 150 --min-res 75
```

- 支持传入 `.xml`、存有 PoB 分享码的 `.txt`（如 `角色信息.txt`）或 `pobb.in` / `poe.ninja` 链接。
- **快捷脚本**：普通玩家可直接把 `角色信息.txt` 或 `.xml` 拖到根目录 **`一键验装.bat`** 上（或直接双击后按提示输入路径），随后每次在游戏/市集 `Ctrl+C` 复制装备后按回车即可连续验装。

## 5. 市集自动淘货 + PoB2 批量跑分器 (`tools/shop_ranker.py`)
自动调用 Trade2 公开市集抓取真实在售挂单并按实时汇率折算 **神圣石 (D)** 价格，随后在**单次 PoB2 无头会话**中批量替换跑分并按红线达标情况与收益排序：

```powershell
# 按预设槽位淘货（支持 boots / gloves / ring / amulet / helmet / body / belt / weapon）
python tools/shop_ranker.py build.xml --preset boots --max-div 10 --limit 10

# 直接传入官方 PoE2 市集搜索链接，对筛选结果批量跑分排序
python tools/shop_ranker.py build.xml --url "<trade2_search_url>" --limit 15
```

- **快捷脚本**：普通玩家可直接双击或拖入角色文件到根目录 **`市集淘货跑分.bat`**，按交互提示选择槽位、最高预算 (D) 与拉取数量即可一键出榜。

## 6. 自动天赋树加点/洗点优化器 (`tools/tree_optimizer.py`)
在**单次 PoB2 无头会话**中自动评估候选加点邻接点与不断链可洗叶子节点（自动隔离 `COMMON`/`WS1` 并忽略 `WS2/WS3`），结合属性与抗性红线校验实算真实 DPS / EHP / 移速收益，并给出 **1 换 1 洗点配对**：

```powershell
# 同时评估推荐加点、最弱可洗叶子与 Top 3 一换一洗点配对（默认模式）
python tools/tree_optimizer.py build.xml --mode both --top 8 --swap-count 3

# 仅评估下一步最优加点，或仅筛查最弱可洗叶子节点
python tools/tree_optimizer.py build.xml --mode add --top 8
python tools/tree_optimizer.py build.xml --mode drop --top 8

# 应用推荐洗点并自动调用 render_tree_guide.py 生成对比标注图
python tools/tree_optimizer.py build.xml --swap-count 3 --render respec.png

# 输出完整 JSON 结果供脚本或 Agent 读取
python tools/tree_optimizer.py build.xml --mode both --top 8 --swap-count 3 --json
```

## 7. 智能物价过滤器与客户端辅助 (`SmartFilter/`)
基于 PySide6 的 PoE2 1.0 动态物价过滤器生成、悬浮查价与客户端辅助工具集：

```powershell
# 启动图形界面（或直接双击根目录 启动智能过滤器.bat）
python SmartFilter/main.py

# 无界面拉取实时行情并生成 .filter（支持 --offline 使用本地缓存）
python SmartFilter/main.py --headless-generate

# 运行 SmartFilter 单元测试
python -m unittest SmartFilter/test_smart_filter.py -v
```

- **动态物价过滤**：拉取 `poe2scout` / `poe.ninja` 实时行情，按通货/符文/暗金分档与流派底子包生成 `.filter` 并输出到本机 `Documents\My Games\Path of Exile 2`。
- **悬浮行情查价条 (`price_overlay.py`)**：无侵入全局热键（默认 `F2`）读取物品并展示离线中英词典 + 实时行情。
- **客户端标价与补丁 (`label_patcher.py` / `shss_patcher.py`)**：支持 Steam `Bundles2` 与官网独立版 `Content.ggpk` 增量操作与无损还原（大体积备份 `backups/`、二进制补丁包 `patch/` 与本机 `config.json` 已列入 `.gitignore`）。
- 依赖：`pip install PySide6 requests`（客户端 Bundle 解压额外需要 `ooz`）。

## 8. `poe2brain` 与 `pob4agents`（可选增强）
- **`.agents/skills/poe2brain`** — 上游 [lifan-builds/poe2brain](https://github.com/lifan-builds/poe2brain) (GPL-3.0-only)，支持 MCP + CLI（`poe2brain\.venv\Scripts\poe2.exe`），免 `POESESSID`。
- **`.agents/skills/pob2`** — 上游 [Path-of-Agents/pob4agents](https://github.com/Path-of-Agents/pob4agents) (GPL-3.0-only)，提供中文汉化引擎缓存与 66 张离线机制知识卡。
- **可选私密凭证**（仅按需配在本地环境变量，切勿发聊天框或写入仓库）：
  - 国际/台服：`POB2_POESESSID`
  - 国服：`POB2_CN_POESESSID`

---

## 给 AI 演算提升方案时推荐提供
- **最稳妥**：把忍者网（`poe.ninja`）或 PoB 导出的 **PoB 分享码 / `.xml` 文件** 存到本地 `.txt` / `.xml` 后发路径（节省上下文，避免长文本断流），或发 `pobb.in` / `poe.ninja` 短链接。
- 一并说明：**区服（国际服/国服）**、**预算**、**当前卡点**（伤害 / 抗性 / 精魂 / 生存 / 蓝耗）。

> **隐私红线**：切勿把游戏存档目录（含 `*.credentials` 登录凭据、个人角色文件、滤镜、音效）提交到本公开仓库。
