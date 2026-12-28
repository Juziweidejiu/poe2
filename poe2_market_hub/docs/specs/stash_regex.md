# PoE2 Market Hub —「复制仓库搜索正则」功能规格与共享契约

> 适用项目：`f:\Documents\My Games\Path of Exile 2\poe2\poe2_market_hub`  
> 状态：已定稿（自动推进版，含默认拍板决策）

---

## 1. 领域规则摘要（PoE2 1.0 仓库搜索框实机验证规范）

### 1.1 硬约束与语法铁律
1. **字符长度上限**：PoE2 仓库搜索框支持超过 50 字符（实机验证 68~90 字符正常高亮），安全上限为 **250 字符**；仍应优先采用 2~6 字独有词根压缩体积，超 250 字须高亮警示。
2. **逻辑连接**：
   - **AND（交集）**：空格分隔多个词段，如 `"效能.*[2-9]\d" "物稀.*[3-9]\d"`。
   - **OR（并集）**：同一对英文双引号内用 `|` 连接，如 `"額外變動詞綴|額外一個維里西姆"`。
   - **NOT（排除 — 核心避坑铁律）**：**感叹号 `!` 必须写在英文双引号内部**，且多个排除项拆分为独立词段：`" !最大抗"` → **`"!最大抗" "!護盾恢復" "!鎖鏈" "!穿透"`**。严禁写成 `!"..."`（实机验证全黑失效）。
3. **引号与转义**：词段含空格、`|`、`()`、`[]`、`.*`、`!` 时必须用英文双引号 `""` 包裹；内部双引号须剔除或转义以防截断。
4. **数值门槛正则**：匹配 `>= N` 的非负整数须兼容三位数（如 `>= 25` → `(2[5-9]|[3-9]\d|\d{3})`，`>= 120` → `(1[2-9]\d|[2-9]\d{2})`）。

### 1.2 三种客户端语言模式（`mode`）差异
| 模式值 | 显示名 | 底层 Unicode 特征（搜索框匹配的是底层字符，非渲染字形） |
| :--- | :--- | :--- |
| `shss`（默认） | `SHSS 简中补丁（底繁显简）` | **底子名**=简体（`先祖秘藏石板`、`引路石（ 15 阶）`→`"1[56] 阶"`）；**引路石顶栏汇总**=简体（`怪物效能`→`效能`、`怪物稀有度`→`物稀`、`物品稀有度`→`品稀`、`怪物群规模`→`群规模`、`引路石掉落几率`→`掉落`）；**词条正文（碑牌/引路石/珠宝）=严格繁体原字**（如碑牌用 `怪物的效用` 而非 `效能`，毒瘤用 `護盾恢復`/`時空鎖鏈`/`最大抗`/`穿透`/`點燃地面`/`冰緩地面`/`感電地面`，高价用 `變動詞綴`/`額外一個維里西姆`/`複製地圖中的符文`/`額外符文詞綴`/`探險日誌`/`剩餘10次`）。 |
| `cn` | `官方国服简中` | 全简体中文（`怪物效能`/`怪物稀有度`/`物品稀有度`/`稀有怪物数量`/`护盾回复`/`时空锁链`/`最大抗性`/`额外变动词缀`/`剩余10次`）。 |
| `en` | `国际服英文` | 全英文词根（`Effectiveness`/`Monster Rarity`/`Item Rarity`/`Pack Size`/`Waystone Drop`/`maximum Player`/`Recovery Rate`/`Temporal Chains`/`Penetrates`/`additional random Modifier`）。 |

### 1.3 实战避坑准则（来自实机排查）
- **炸坟石板禁止泛写 `"維里西姆"`**：会误抓廉价的 `掉落的維里西姆`；精品/T0 预设必须精确写 `"額外一個維里西姆"` 与 `"額外符文詞綴"`。
- **炸坟 T0 4 大硬通货神词**：`額外變動詞綴`、`額外一個維里西姆`、`複製地圖中的符文`、`額外符文詞綴`；`瓦爾遺物`/`封存於冰霜`/`維里西姆守望` 仅放入宽口防漏版。
- **引路石默认不硬塞 `"1[56] 阶"`**：仅当条件明确包含 `min_tier`（如 T15/T16）时才附加阶数词段。
- **排雷不误杀亵渎数量图**：默认毒瘤清单排除 `汙染地面`（亵渎物品数量图自带）。

---

## 2. 核心使用场景与非目标

### 2.1 三大场景
- **场景 A（单卡一键复制）**：每张条目卡片（石板/异界地图/底材/珠宝/收藏）底部操作区新增「复制正则」按钮，按当前全局客户端语言模式（默认 `shss`）生成并一键复制该条目对应的仓库搜索正则；Toast 回显正则内容与字数（超限或有降级提示时用 `warning` Toast）。
- **场景 B（顶栏「仓库正则工具箱」弹窗）**：
  - 顶栏提供全局客户端模式切换下拉框（`SHSS 简中` / `官方简中` / `英文`）+「仓库正则工具箱」按钮。
  - 弹窗含 2 个 Tab：
    1. **一键实战预设**：按类别筛选（异界地图 / 炸坟石板 / 裂隙·深渊·迷雾·仪式·神庙·通用石板 / 底材与珠宝），共 **15 条**实机/手册验证预设，每条显示标题、用途、字数徽标、正则预览与一键复制。
    2. **自定义组合生成器**：勾选正向词片（带可选数值下限输入）+ 勾选排除毒瘤词片 + 逻辑模式（`AND` 全部满足 / `OR` 满足任一）+ 额外手填包含/排除关键词 → 实时调用后端生成正则，展示 `当前字数 / 250` 计数条与一键复制。
- **场景 C（自选查价构造器同步生成）**：在现有 `builderDialog` 弹窗底部嵌入「同步仓库正则」预览条，每次条件变化或语言模式切换时同步生成当前已选条件对应的仓库正则并支持一键复制。

### 2.2 明确非目标（Out of Scope）
- 不修改现有 `data/catalog_*.json`、`data/meta_*.json`、`data/price_cache.db` 数据文件。
- 不修改现有 `/api/entries`、`/api/build-link`、`/api/parse`、`/api/price/refresh` 的响应结构，零回归风险。
- 不提供向游戏窗口自动发送按键或自动粘贴剪贴板功能（仅写系统剪贴板）。
- 不做自定义正则持久化收藏（已验证预设 + 实时组合足够轻量）。

---

## 3. 跨切片写死共享契约（Zero-Ambiguity Contract）

### 3.1 后端模块与导出签名

#### A. `backend/stash_regex_data.py`（≤ 240 行，纯数据与轻量辅助）
- `REGEX_MAX_LEN: int = 250`
- `CLIENT_MODES: tuple[str, ...] = ("shss", "cn", "en")`
- `CLIENT_MODE_LABELS: dict[str, str]`（`shss` / `cn` / `en` 中文说明）
- `SHSS_STAT_TOKENS: dict[str, str]`（key=`stat_id`，value=SHSS 底层繁体短词根；覆盖全部高频碑牌 40+、引路石 20、常用珠宝 stat）
- `CN_STAT_TOKENS: dict[str, str]`（key=`stat_id`，value=国服官方简体短词根，补充简化词根）
- `EN_STAT_TOKENS: dict[str, str]`（key=`stat_id`，value=英文短词根）
- `TABLET_BASE_TOKENS: dict[str, dict[str, str]]`（key=英文底材名如 `"Expedition Tablet"`，value=`{"shss": "先祖秘藏", "cn": "先祖秘藏", "en": "Expedition"}`）
- `JEWEL_BASE_TOKENS: dict[str, dict[str, str]]`（6 种珠宝底材三语映射）
- `WAYSTONE_HEADER_TOKENS: dict[str, dict[str, str]]`（key=`map_iir`/`map_packsize`/`map_bonus`/`map_gold`/`map_experience`/`map_mon_rarity`/`map_mon_eff`/`delirium`，value=三语顶栏/附魔短词根）
- `SIMP_TO_TRAD_MAP: dict[str, str]`（轻量 PoE 高频单字简繁映射表，供未收录 stat 的 `shss` 兜底降级使用）
- `normalize_mode(mode: str | None) -> str`（非法值统一回退 `"shss"`）
- `build_min_number_regex(min_val: int) -> str`（精确生成匹配任意整数 `>= min_val` 的极简正则；`min_val <= 0` 返回 `""`）
- `resolve_stat_token(stat_id: str, mode: str, *, label: str = "", label_en: str = "", patterns_zh: list[str] | None = None) -> tuple[str, bool]`（返回 `(token, is_fallback)`）

#### B. `backend/stash_regex_presets.py`（≤ 230 行，预设与工具箱词片）
- `STASH_REGEX_PRESETS: list[dict[str, Any]]`（15 条实战预设，每条字段：`id`, `category`, `category_label`, `title`, `description`, `tags`, `patterns: {"shss": str, "cn": str, "en": str}`）
  - 必含覆盖：
    - `waystone`（6 条）：走量主力（高效能+高怪稀排4毒瘤）、精品线（效能≥25+怪稀≥40排4毒瘤）、MF打宝（品稀≥50+效能≥20排4毒瘤）、高怪群车（怪群≥20+效能/怪稀排4毒瘤）、高价防漏（深渊头目/绝望深渊/4坑洞/亵渎/复生体/涂油/物品数量）、反向清仓（毒瘤图全标，不含汚染地面）。
    - `tablet_expedition`（3 条）：炸坟 T0 4 大神词单捞、好前缀+4 大神词天价成品、宽口防漏（含探险日志/冰封/守望/瓦尔遗物）。
    - `tablet_other`（4 条）：通用高价双收益前缀（效用+稀有度/怪群/稀有怪）、深渊高价石板（4道深渊/额外深渊/深渊效用/亵渎通货）、裂隙·迷雾高价石板（裂痕/幻像/裂镜/破碎之镜）、仪式·神庙·霸主高价石板（额外重骰/预兆/瓦尔烽塔额外水晶/地图头目物品数量）。
    - `base_jewel`（2 条）：高价值珠宝双爆+攻速/施速/移速初筛、常见高物等白底（82+ 快捷提示）。
- `TOOLBOX_CHIPS: dict[str, list[dict[str, Any]]]`（4 组：`waystone_pos`, `waystone_avoid`, `tablet_prefix`, `tablet_suffix`；每项字段：`id`, `label`, `tokens: {"shss": str, "cn": str, "en": str}`, `has_min: bool`, `default_min: int | None`, `value_mode: "after" | "before" | "none"`，其中 `after` 如 `效能.*25` 适用于引路石顶栏，`before` 如 `1[3-5]%.*效用` 适用于碑牌正文）。
- `get_presets(mode: str = "shss", category: str | None = None) -> list[dict[str, Any]]`
- `get_toolbox_chips(mode: str = "shss") -> dict[str, list[dict[str, Any]]]`

#### C. `backend/stash_regex.py`（≤ 260 行，核心拼装引擎）
- `quote_regex_segment(pattern: str, *, negate: bool = False) -> str`
  - 剔除内部 `"` 防止破坏边界；`negate=True` 时必输出 `f'"!{clean}"'`；正向词段含空格或正则元字符时用 `f'"{clean}"'` 包裹。
- `compose_regex(include_patterns: list[str], exclude_patterns: list[str] | None = None, *, join_mode: str = "and", mode: str = "shss", summary: str = "", warnings: list[str] | None = None) -> dict[str, Any]`
  - 返回统一结果结构：`{"mode": str, "regex": str, "length": int, "max_length": 250, "over_limit": bool, "summary": str, "warnings": list[str]}`。
- `build_regex_for_entry(entry: dict[str, Any], mode: str = "shss", metas: dict[str, Any] | None = None) -> dict[str, Any]`
  - 兼容全部 5 类条目（`tablet`/`waystone`/`base`/`jewel`/`custom`）；`jewel` 的 `count` 模式以 OR 合并高分词缀并在 `warnings` 说明「N选K已转为 OR 初筛，请人工复核条数」；`base` 的物等/孔数在 PoE2 仓库不可靠匹配时仅输出底材名并在 `warnings` 注明。
- `build_regex_from_builder(category: str, params: dict[str, Any], mode: str = "shss", meta: dict[str, Any] | None = None) -> dict[str, Any]`
- `build_regex_from_toolbox(payload: dict[str, Any]) -> dict[str, Any]`

### 3.2 HTTP API 路由契约（增量接入 `backend/app.py`）
| 方法与路径 | 请求参数 / JSON 体 | 200 响应 JSON | 错误码 |
| :--- | :--- | :--- | :--- |
| `GET /api/regex/presets` | Query: `mode` (`shss`\|`cn`\|`en`, 默认 `shss`), `category` (可选) | `{"mode", "max_length": 250, "modes": [{"id","label"}], "presets": [{"id","category","category_label","title","description","tags","regex","length","over_limit"}], "chips": {"waystone_pos": [...], "waystone_avoid": [...], "tablet_prefix": [...], "tablet_suffix": [...]}}` | 无（非法 `mode` 回退 `shss`） |
| `GET /api/regex/entry/{entry_id:str}` | Path: `entry_id`; Query: `mode` (默认 `shss`) | `{"entry_id", "mode", "regex", "length", "max_length": 250, "over_limit", "summary", "warnings": [...]}` | `404` 条目不存在 |
| `POST /api/regex/build` | Body: `{ "source": "builder"\|"toolbox", "mode": "shss", ... }` <br>• `builder`: `category`, `params` <br>• `toolbox`: `include_chips: [{"id","min"?}]`, `exclude_chips: [id]`, `join_mode: "and"\|"or"`, `extra_include?`, `extra_exclude?` | `{"mode", "regex", "length", "max_length": 250, "over_limit", "summary", "warnings": [...]}` | `400` 缺少/非法 `source` 或 `category` |

### 3.3 前端模块与 DOM/CSS 契约
- **`frontend/js/api.js`** 新增导出：
  - `fetchRegexPresets(mode = 'shss', category = '')`
  - `fetchEntryRegex(entryId, mode = 'shss')`
  - `buildStashRegex(payload)`
  - `copyText(text)`（`navigator.clipboard.writeText` + 隐藏 `textarea` `execCommand('copy')` 降级，返回 `Promise<boolean>`）
- **`frontend/js/regex_modal.js`** 新增导出：
  - `getClientMode()` / `setClientMode(mode)`（`localStorage` key: `poe2_hub_regex_mode`，默认 `'shss'`；变更时派发 `window.dispatchEvent(new CustomEvent('poe2:regex-mode-change', { detail: { mode } }))`）
  - `initRegexModal(dialogEl, { onModeChange } = {})`
  - `openRegexModal(defaultTab = 'presets')`
  - `copyEntryRegex(entryOrId, btnEl = null)`
  - `updateBuilderRegexBar(barEl, category, params)`（供 `builder.js` 薄调用，避免 `builder.js` 膨胀）
- **写死 DOM ID**（`frontend/index.html`）：
  - 顶栏：`#regexModeSelect`（3 个 `<option value="shss|cn|en">`）、`#regexToolboxBtn`
  - 工具箱弹窗：`#regexDialog`、`#regexClose`、`#regexModalMode`、`#regexTabPresets`、`#regexTabCustom`、`#regexBody`
  - 构造器同步条（位于 `#builderDialog` 底部 footer 之上）：`#builderRegexBar`（含 `#builderRegexCode`、`#builderRegexCount`、`#builderCopyRegexBtn`）
- **卡片按钮与样式**（`frontend/js/render.js` & `frontend/regex.css`）：
  - 卡片 `.card-secondary-actions` 新增 `<button type="button" class="btn-copy-regex" data-action="copy-regex">复制正则</button>`
  - `renderCards` 的 `handlers` 新增回调 `onCopyRegex(item, actionBtn)`
  - 所有新增样式全部写入 **`frontend/regex.css`**（在 `index.html` 引入），**严禁修改 445 行的 `frontend/styles.css`**。

---

## 4. 默认拍板决策（无需等待确认）
1. **默认客户端模式定为 `shss`**：用户主力客户端为 Steam + 易刷 + SHSS 合并补丁，设为默认可开箱即用；顶栏和弹窗均支持一键切 `cn`/`en` 并记住偏好。
2. **字符上限策略定为 250 硬警示 + 紧凑优先**：实机已证 >50 字符有效，采用 250 为 `over_limit` 阈值，避免误报；同时所有预设保持短词根风格。
3. **采用独立按需接口（`/api/regex/entry/{id}`）而非塞入 `/api/entries`**：避免 300+ 卡片首次加载冗余计算与三语体量膨胀，并保证现有 `/api/entries` 契约零变更。
4. **独立新建 `frontend/regex.css` 与 `frontend/js/regex_modal.js`**：规避修改 445 行老文件 `styles.css` 与膨胀 351 行的 `builder.js`，确保每切片都在极小可控范围内。
