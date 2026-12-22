# PoE2 本地工具链总览（PoB2 + poe2brain + pob4agents）

## 1. 官方 PoB-PoE2 + 极简无头 CLI
- **`PathOfBuilding-PoE2/`** — 官方社区版 **Path of Building - PoE2 v0.27.0 Portable**（含完整天赋树 `0_1`–`1_0` 与预建 `Data/ModCache.lua`）
  - **GUI 可视化**：双击 `PathOfBuilding-PoE2/Path of Building-PoE2.exe`
  - **无头补充文件**：`HeadlessWrapper.lua`、`_SimpleGraphic.def.lua`（官方 `v0.27.0` tag）
- **`pob_cli.py`** — 零第三方依赖 Python CLI，直接驱动 PoB 自带 x64 LuaJIT (`lua51.dll`)：
  - `decode` / `encode` / `stats` / `diff` / `eval`

## 2. `poe2brain`（MCP + CLI + Skill）
- **安装位置**：`poe2brain/`（源码浅克隆）+ 独立虚拟环境 `poe2brain/.venv`
- **PoB2 无头引擎缓存**：`%USERPROFILE%\.cache\poe2brain\pob2`（Patch `1.0.0` / `1_0` 天赋树）
- **CLI 入口**：`f:\workPro\poe2\poe2brain\.venv\Scripts\poe2.exe`
- **MCP 注册**：已写入 `%USERPROFILE%\.gemini\config\mcp_config.json`（server 名 `poe2brain`，默认 `core` 精简 6 入口模式，通过 `poe2_module` 按需调用全部 64 个工具；需全量展开时可在 `args` 中加 `"--profile", "full"`）
- **Skill 部署**：`.agents/skills/poe2brain`
- **已初始化区服**：`international`（国际服，如需切回国服：`poe2brain\.venv\Scripts\poe2.exe init cn`）
- **免 `POESESSID`**：仅用公开 `trade2` 与本地 SQLite/FTS5 离线知识库。

## 3. `pob4agents`（`pob2` CLI + Skill）
- **安装位置**：`pob4agents2/pob2.exe`（v0.2.22，已通过 SHA-256 校验并加入 User `PATH`）
- **引擎缓存**：`%LOCALAPPDATA%\pob4agents2\engine`（含中文汉化包与 66 张离线机制知识卡）
- **Skill 部署**：工作区 `f:\workPro\poe2\.agents\skills\pob2` 及全局 `~/.agents/skills/pob2`、`~/.claude/skills/pob2`、`~/.dsh/skills/pob2`
- **常用命令**：`pob2 status`、`pob2 ground --verify`、`pob2 load <link/@file>`、`pob2 diagnose`、`pob2 craft plan-v2`
- **可选市集/私密角色凭证**（按需自配环境变量，切勿发在公开聊天或写进仓库）：
  - 国际/台服：`POB2_POESESSID`
  - 国服：`POB2_CN_POESESSID`

## 4. 新机器一键恢复（不随 Git 提交大体积二进制）
Git 仓库仅跟踪轻量脚本、说明文档与 `.agents/skills/`；`PathOfBuilding-PoE2/`（~543 MB）、`pob4agents2/`（~104 MB）与 `poe2brain/`（~274 MB，含独立 `.venv`）已列入 `.gitignore`。克隆本仓库后按需恢复：

```powershell
# A. 官方 PoB-PoE2 v0.27.0 Portable + 无头脚本
curl.exe -L -o pob2.zip https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/releases/download/v0.27.0/PathOfBuildingCommunity-PoE2-Portable.zip
mkdir PathOfBuilding-PoE2; tar.exe -xf pob2.zip -C PathOfBuilding-PoE2; del pob2.zip
curl.exe -sSL -o PathOfBuilding-PoE2\HeadlessWrapper.lua https://raw.githubusercontent.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/v0.27.0/src/HeadlessWrapper.lua
curl.exe -sSL -o PathOfBuilding-PoE2\_SimpleGraphic.def.lua https://raw.githubusercontent.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/v0.27.0/src/_SimpleGraphic.def.lua

# B. poe2brain (GPL-3.0-only, Based on poe2brain by lifan-builds — https://github.com/lifan-builds/poe2brain)
git clone --depth 1 https://github.com/lifan-builds/poe2brain.git poe2brain
python -m venv poe2brain\.venv
poe2brain\.venv\Scripts\python.exe -m pip install -e poe2brain
poe2brain\.venv\Scripts\poe2.exe bootstrap pob2
poe2brain\.venv\Scripts\poe2.exe init international

# C. pob4agents / pob2 (GPL-3.0-only, Path-of-Agents/pob4agents)
curl.exe -L -o p4a2.zip https://github.com/Path-of-Agents/pob4agents/releases/download/poe2-v0.2.22/pob4agents2-0.2.22-windows-x64.zip
# 校验 SHA-256 与上游 bucket/pob2.json 一致后解压至 pob4agents2\
mkdir pob4agents2; tar.exe -xf p4a2.zip -C pob4agents2; del p4a2.zip
pob4agents2\pob2.exe bootstrap
pob4agents2\pob2.exe setup --workspace .
```

## 给 AI 演算提升方案时推荐提供
- **最稳妥**：忍者网（`poe.ninja`）或 PoB 导出的 **PoB 分享码 / `.xml` 文件**（建议大段分享码存成 `.txt` / `.xml` 后发路径，省 Token）或 `pobb.in` / `poe.ninja` 链接。
- 一并说明：**区服（国际服/国服）**、**预算**、**当前卡点**（伤害 / 抗性 / 精魂 / 生存 / 蓝耗）。
