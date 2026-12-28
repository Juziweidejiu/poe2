# Current Sprint — 复制仓库搜索正则（Stash Regex）

- **详细规格与零歧义契约**：`docs/specs/stash_regex.md`
- **基线验证命令**：`python -m unittest tests/test_hub_e2e.py -v`
- **新增快测命令**：`python -m unittest tests/test_stash_regex.py -v`

---

## Wave 1 — 基础数据与前端底座（可并行）

### Slice W1-A：后端正则数据词表与预设库
- **波次与依赖**：Wave 1（无依赖）｜**建议模型**：`inherit`
- **Allowed Files**：
  - `backend/stash_regex_data.py`（新建，≤ 240 行）
  - `backend/stash_regex_presets.py`（新建，≤ 230 行）
- **Frozen Modules**：所有现有 `backend/*.py`、`data/*`、`frontend/*`、`tests/*`
- **契约与 AC**：
  - 严格实现 `docs/specs/stash_regex.md` §3.1 A/B 全部导出常量与函数。
  - `SHSS_STAT_TOKENS` 与 `STASH_REGEX_PRESETS`（15 条）严格遵守实机验证繁体原字与 `"!词"`（感叹号在引号内）规范；炸坟 T0 不含 `瓦爾遺物` 且不泛写 `維里西姆`。
  - 快测：`python -c "from backend import stash_regex_data as d, stash_regex_presets as p; assert len(p.get_presets('shss'))>=14; assert d.build_min_number_regex(25)"`

### Slice W1-B：前端正则样式与 API/剪贴板封装
- **波次与依赖**：Wave 1（无依赖，与 W1-A 并行）｜**建议模型**：`flash`
- **Allowed Files**：
  - `frontend/regex.css`（新建，≤ 180 行）
  - `frontend/js/api.js`（修改，+45 行，总计 ≤ 150 行）
- **Frozen Modules**：`backend/*`、`frontend/styles.css`、`frontend/index.html`、`frontend/js/main.js`、`frontend/js/render.js`、`frontend/js/builder.js`
- **契约与 AC**：
  - `api.js` 新增导出 `fetchRegexPresets`、`fetchEntryRegex`、`buildStashRegex`、`copyText`（兼容剪贴板降级）。
  - `regex.css` 完整覆盖顶栏语言选择、`.btn-copy-regex`、`#regexDialog` 预设卡片/勾选器/字数条、`#builderRegexBar` 样式，视觉与暗金主题一致。
  - 快测：`node --check frontend/js/api.js`

---

## Wave 2 — 后端核心引擎与前端工具箱模块（可并行）

### Slice W2-A：后端正则生成引擎与 Starlette 路由
- **波次与依赖**：Wave 2（依赖 `W1-A`）｜**建议模型**：`inherit`
- **Allowed Files**：
  - `backend/stash_regex.py`（新建，≤ 260 行）
  - `backend/app.py`（修改，+40 行，总计 ≤ 350 行）
- **Frozen Modules**：`backend/stash_regex_data.py`、`backend/stash_regex_presets.py`、`backend/models.py`、`backend/store.py`、`backend/trade_service.py`、`frontend/*`
- **契约与 AC**：
  - 实现 `docs/specs/stash_regex.md` §3.1 C 与 §3.2 全部 3 个路由（`GET /api/regex/presets`、`GET /api/regex/entry/{entry_id}`、`POST /api/regex/build`）。
  - 所有排除词段均通过 `quote_regex_segment(..., negate=True)` 输出 `"!..."`；5 类条目均可稳定生成非空有效正则；`build_min_number_regex` 边界正确。
  - 快测：`python -m unittest tests/test_hub_e2e.py -v` 零回归通过。

### Slice W2-B：前端仓库正则工具箱与同步条逻辑
- **波次与依赖**：Wave 2（依赖 `W1-B`，与 W2-A 并行）｜**建议模型**：`inherit`
- **Allowed Files**：
  - `frontend/js/regex_modal.js`（新建，≤ 280 行）
- **Frozen Modules**：`backend/*`、`frontend/index.html`、`frontend/styles.css`、`frontend/js/main.js`、`frontend/js/render.js`、`frontend/js/builder.js`
- **契约与 AC**：
  - 实现 `docs/specs/stash_regex.md` §3.3 `regex_modal.js` 全部 6 个导出函数；支持模式持久化、预设分类过滤与一键复制、自定义勾选器实时防抖调用 `buildStashRegex` + 字数条、单卡 `copyEntryRegex`、构造器 `updateBuilderRegexBar`。
  - 快测：`node --check frontend/js/regex_modal.js`

---

## Wave 3 — 界面薄装配与全链路自动化测试（可并行）

### Slice W3-A：页面骨架、单卡按钮与主控薄装配
- **波次与依赖**：Wave 3（依赖 `W2-A` & `W2-B`）｜**建议模型**：`inherit`
- **Allowed Files**：
  - `frontend/index.html`（修改，+55 行，总计 ≤ 210 行）
  - `frontend/js/render.js`（修改，+15 行，总计 ≤ 260 行）
  - `frontend/js/main.js`（修改，+22 行，总计 ≤ 350 行）
- **Frozen Modules**：`backend/*`、`frontend/styles.css`、`frontend/js/regex_modal.js`、`frontend/js/builder.js`
- **契约与 AC**：
  - `index.html` 引入 `/static/regex.css`，添加顶栏 `#regexModeSelect` / `#regexToolboxBtn`、`#regexDialog` 及 `#builderRegexBar`。
  - `render.js` 卡片添加 `data-action="copy-regex"` 按钮；`main.js` 接入 `initRegexModal`、语言切换与 `onCopyRegex`。
  - 快测：`node --check frontend/js/render.js; node --check frontend/js/main.js`

### Slice W3-B：构造器同步正则集成与正则自动化测试套件
- **波次与依赖**：Wave 3（依赖 `W2-A` & `W2-B`，与 W3-A 文件互斥可并行）｜**建议模型**：`inherit`
- **Allowed Files**：
  - `frontend/js/builder.js`（修改，+18 行，总计 ≤ 370 行）
  - `tests/test_stash_regex.py`（新建，≤ 220 行）
- **Frozen Modules**：`backend/*`、`frontend/index.html`、`frontend/js/main.js`、`frontend/js/render.js`、`frontend/js/regex_modal.js`、`tests/test_hub_e2e.py`
- **契约与 AC**：
  - `builder.js` 在 `rebuildLinks()` 中薄调用 `updateBuilderRegexBar(qs('builderRegexBar'), state.category, params)`，监听语言模式变更事件自动刷新。
  - `tests/test_stash_regex.py` 覆盖：数值正则 0..500 精确匹配、`"!"` 引号内语法断言、三语预设（含炸坟防误击断言）、5 类条目 `/api/regex/entry/{id}`、`/api/regex/build`（`builder` & `toolbox`）与 400/404 边界。
  - 验收：`python -m unittest tests/test_stash_regex.py tests/test_hub_e2e.py -v` 全绿且 `node --check frontend/js/builder.js` 通过。
