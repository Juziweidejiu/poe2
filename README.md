# PoE2 本地工具链总览（PoB2 + 实时查价 + 天赋可视化 + Agent Skills）

面向多机同步与朋友分享的轻量化 **Path of Exile 2** 本地工具链：仓库只跟踪轻量脚本、配置与 Agent Skills，不提交数百 MB 的外部二进制与任何个人角色/凭据文件。

---

## 快速开始（新电脑 / 分享给朋友）

```powershell
git clone https://github.com/Juziweidejiu/poe2.git
cd poe2

# 一键安装官方 PoB-PoE2 v0.27.0 Portable + 无头运行脚本（推荐，默认走系统代理防断流）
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
- **`PathOfBuilding-PoE2/`** — 官方社区版 **Path of Building - PoE2 v0.27.0 Portable**（含 `0_1`–`1_0` 天赋树与预建 `Data/ModCache.lua`）
  - **GUI 可视化**：双击 `PathOfBuilding-PoE2/Path of Building-PoE2.exe`
  - **无头补充文件**：`HeadlessWrapper.lua`、`_SimpleGraphic.def.lua`（官方 `v0.27.0` tag）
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

## 4. `poe2brain` 与 `pob4agents`（可选增强）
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
