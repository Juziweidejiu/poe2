// Stash search regex toolbox modal, client mode manager, and builder sync bar.
import { fetchRegexPresets, fetchEntryRegex, buildStashRegex, copyText, showToast } from './api.js';

const STORAGE_KEY = 'poe2_hub_regex_mode';
const VALID_MODES = new Set(['shss', 'cn', 'en']);
const DEFAULT_MAX = 250;
const CHIP_GROUPS = [
  ['waystone_pos', '异界地图 · 正向收益词片', 'include'], ['waystone_avoid', '异界地图 · 排除毒瘤词片（自动 ! 取反）', 'exclude'],
  ['tablet_prefix', '碑牌 / 石板 · 正向高价前缀', 'include'], ['tablet_suffix', '碑牌 / 石板 · 正向高价后缀', 'include'],
];
const st = {
  ready: false, dialog: null, onModeChange: null, tab: 'presets', cat: '',
  cache: new Map(), loadSeq: 0, boxSeq: 0, barSeq: 0, timer: null,
  custom: { inc: new Map(), exc: new Set(), join: 'and', extInc: '', extExc: '', meta: null },
};

const $ = (id) => document.getElementById(id);
const normMode = (m) => (VALID_MODES.has(m) ? m : 'shss');
const escapeHtml = (v) => String(v ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');

function extractMeta(res, fallbackMax = DEFAULT_MAX) {
  const regex = String(res?.regex ?? '');
  const len = Number(res?.length ?? res?.char_count ?? regex.length);
  const maxLen = Number(res?.max_length ?? res?.max_chars ?? fallbackMax) || DEFAULT_MAX;
  const warnings = Array.isArray(res?.warnings) ? res.warnings.map(String).filter(Boolean) : [];
  return { regex, len, maxLen, over: Boolean(res?.over_limit ?? len > maxLen), warnings };
}

async function copyWithFeedback(meta, btn = null) {
  if (!(await copyText(meta.regex))) { showToast('复制失败，请检查浏览器剪贴板权限', 'error'); return false; }
  if (btn) {
    const orig = btn.dataset.origLabel || btn.textContent;
    btn.dataset.origLabel = orig;
    btn.textContent = '已复制';
    btn.classList.add('is-copied');
    window.clearTimeout(Number(btn.dataset.copyTimer || 0));
    btn.dataset.copyTimer = String(window.setTimeout(() => { btn.textContent = btn.dataset.origLabel || orig; btn.classList.remove('is-copied'); }, 1500));
  }
  const preview = meta.regex.length > 42 ? `${meta.regex.slice(0, 42)}…` : meta.regex;
  const notes = [meta.over ? `超过 ${meta.maxLen} 字上限` : '', ...meta.warnings].filter(Boolean);
  showToast(`已复制正则（${meta.len}/${meta.maxLen} 字）：${preview}${notes.length ? `（注意：${notes.join('；')}）` : ''}`, notes.length ? 'warning' : 'success');
  return true;
}

function syncSelects(mode) {
  for (const id of ['regexModeSelect', 'regexModalMode']) { const el = $(id); if (el && el.value !== mode) el.value = mode; }
}
export function getClientMode() {
  try { return normMode(window.localStorage.getItem(STORAGE_KEY)); } catch { return 'shss'; }
}
export function setClientMode(mode) {
  const next = normMode(mode);
  try { window.localStorage.setItem(STORAGE_KEY, next); } catch { /* ignore */ }
  syncSelects(next);
  window.dispatchEvent(new CustomEvent('poe2:regex-mode-change', { detail: { mode: next } }));
  return next;
}
async function ensurePresets(mode) {
  if (st.cache.has(mode)) return st.cache.get(mode);
  const data = await fetchRegexPresets(mode);
  st.cache.set(mode, data);
  return data;
}

function renderPresets(data) {
  const presets = Array.isArray(data?.presets) ? data.presets : [];
  const maxLen = Number(data?.max_length ?? data?.max_chars ?? DEFAULT_MAX) || DEFAULT_MAX;
  const cats = new Map([['', '全部']]);
  for (const p of presets) if (p?.category && !cats.has(p.category)) cats.set(p.category, p.category_label || p.category);
  const activeCat = cats.has(st.cat) ? st.cat : '';
  const list = activeCat ? presets.filter((p) => p.category === activeCat) : presets;
  const filters = [...cats.entries()].map(([k, lbl]) =>
    `<button type="button" class="btn btn-xs ${k === activeCat ? 'btn-primary' : 'btn-ghost'}" data-regex-cat="${escapeHtml(k)}">${escapeHtml(lbl)}</button>`
  ).join('');
  const cards = list.length ? list.map((p) => {
    const m = extractMeta(p, maxLen);
    const tags = (Array.isArray(p.tags) ? p.tags : []).map((t) => `<span class="badge">${escapeHtml(t)}</span>`).join('');
    return `<article class="regex-preset-card">
      <div class="regex-preset-head"><h3 class="regex-preset-title">${escapeHtml(p.title)}</h3><span class="regex-len-badge${m.over ? ' over-limit' : ''}">${m.len}/${m.maxLen} 字</span></div>
      ${p.description ? `<p class="regex-preset-desc">${escapeHtml(p.description)}</p>` : ''}${tags ? `<div class="regex-preset-tags">${tags}</div>` : ''}
      <div class="regex-code-row"><code class="regex-code${m.over ? ' over-limit' : ''}">${escapeHtml(m.regex)}</code><button type="button" class="btn-copy-regex" data-copy-preset="${escapeHtml(p.id)}">复制</button></div>
    </article>`;
  }).join('') : '<p class="muted">该分类下暂无预设。</p>';
  return `<div class="regex-filter-bar">${filters}</div><div class="regex-preset-list">${cards}</div>`;
}

function renderCustom(data) {
  const chipsMap = data?.chips || {};
  const maxLen = Number(data?.max_length ?? data?.max_chars ?? DEFAULT_MAX) || DEFAULT_MAX;
  const groups = CHIP_GROUPS.map(([key, title, kind]) => {
    const items = Array.isArray(chipsMap[key]) ? chipsMap[key] : [];
    if (!items.length) return '';
    const avoid = kind === 'exclude';
    const cells = items.map((c) => {
      const chk = avoid ? st.custom.exc.has(c.id) : st.custom.inc.has(c.id);
      const val = st.custom.inc.get(c.id) ?? (c.default_min != null ? String(c.default_min) : '');
      const minIn = c.has_min ? `<input type="number" class="regex-chip-min" data-chip-min="${escapeHtml(c.id)}" min="0" step="1" placeholder="${escapeHtml(c.default_min ?? '下限')}" value="${escapeHtml(chk ? val : '')}" />` : '';
      return `<label class="regex-chip-item${avoid ? ' is-avoid' : ''}${chk ? ' is-selected' : ''}"><input type="checkbox" data-chip-id="${escapeHtml(c.id)}" data-chip-kind="${kind}" data-default-min="${escapeHtml(c.default_min ?? '')}"${chk ? ' checked' : ''} /><span>${escapeHtml(c.label)}</span>${minIn}</label>`;
    }).join('');
    return `<section class="regex-chip-section"><h4>${escapeHtml(title)}</h4><div class="regex-chip-grid">${cells}</div></section>`;
  }).join('');
  return `<section class="regex-preview-box">
      <div class="regex-meter-row"><span id="regexCustomCount" class="regex-len-badge">0 / ${maxLen} 字</span><div class="regex-meter-track"><div id="regexCustomFill" class="regex-meter-fill"></div></div></div>
      <div class="regex-code-row"><code id="regexCustomCode" class="regex-code">勾选下方词片或输入关键词生成仓库正则…</code><button id="regexCustomCopyBtn" type="button" class="btn-copy-regex" disabled>复制正则</button></div>
      <div id="regexCustomWarnings" class="regex-warnings" hidden></div>
    </section>
    <div class="regex-custom-controls">
      <select id="regexJoinMode" class="select" aria-label="正向词片连接逻辑"><option value="and"${st.custom.join === 'and' ? ' selected' : ''}>AND（全部满足）</option><option value="or"${st.custom.join === 'or' ? ' selected' : ''}>OR（满足任一）</option></select>
      <input id="regexExtraInclude" class="input" type="text" placeholder="额外包含词（空格或逗号分隔）" value="${escapeHtml(st.custom.extInc)}" />
      <input id="regexExtraExclude" class="input" type="text" placeholder="额外排除词（空格或逗号分隔）" value="${escapeHtml(st.custom.extExc)}" />
    </div>${groups}`;
}

function updateCustomPreview(meta) {
  st.custom.meta = meta;
  const countEl = $('regexCustomCount'), fillEl = $('regexCustomFill'), codeEl = $('regexCustomCode'), copyBtn = $('regexCustomCopyBtn'), warnEl = $('regexCustomWarnings');
  if (!countEl || !codeEl) return;
  const { regex, len, maxLen, over, warnings } = meta || { regex: '', len: 0, maxLen: DEFAULT_MAX, over: false, warnings: [] };
  countEl.textContent = `${len} / ${maxLen} 字${over ? '（超限）' : ''}`;
  countEl.classList.toggle('over-limit', over);
  if (fillEl) { fillEl.style.width = `${Math.min(100, Math.round((len / maxLen) * 100))}%`; fillEl.classList.toggle('over-limit', over); }
  codeEl.textContent = regex || '勾选下方词片或输入关键词生成仓库正则…';
  codeEl.classList.toggle('over-limit', over);
  if (copyBtn) copyBtn.disabled = !regex;
  if (warnEl) {
    warnEl.replaceChildren();
    const lines = over ? [`已超出 ${maxLen} 字上限，请精简勾选词片`, ...warnings] : warnings;
    warnEl.hidden = !lines.length;
    for (const line of lines) { const d = document.createElement('div'); d.textContent = `⚠ ${line}`; warnEl.appendChild(d); }
  }
}

async function runCustomBuild() {
  const c = st.custom, seq = ++st.boxSeq;
  if (!c.inc.size && !c.exc.size && !c.extInc.trim() && !c.extExc.trim()) { updateCustomPreview(null); return; }
  const includeChips = [...c.inc.entries()].map(([id, s]) => (s !== '' && Number.isFinite(Number(s)) && Number(s) > 0 ? { id, min: Number(s) } : { id }));
  try {
    const res = await buildStashRegex({
      source: 'toolbox', mode: getClientMode(), include_chips: includeChips,
      exclude_chips: [...c.exc], join_mode: c.join, extra_include: c.extInc.trim(), extra_exclude: c.extExc.trim(),
    });
    if (seq === st.boxSeq) updateCustomPreview(extractMeta(res));
  } catch (err) {
    if (seq === st.boxSeq) showToast(`生成自定义正则失败：${err.message || err}`, 'error');
  }
}

const scheduleBuild = (ms = 160) => { window.clearTimeout(st.timer); st.timer = window.setTimeout(runCustomBuild, ms); };

async function refreshBody() {
  const body = $('regexBody');
  $('regexTabPresets')?.classList.toggle('active', st.tab === 'presets');
  $('regexTabCustom')?.classList.toggle('active', st.tab === 'custom');
  if (!body) return;
  const seq = ++st.loadSeq;
  body.textContent = '加载仓库正则数据中…';
  try {
    const data = await ensurePresets(getClientMode());
    if (seq !== st.loadSeq) return;
    body.innerHTML = st.tab === 'custom' ? renderCustom(data) : renderPresets(data);
    if (st.tab === 'custom') runCustomBuild();
  } catch (err) { if (seq === st.loadSeq) body.textContent = `加载失败：${err.message || err}`; }
}

function onBodyClick(e) {
  const catBtn = e.target.closest('[data-regex-cat]');
  if (catBtn) { st.cat = catBtn.dataset.regexCat || ''; refreshBody(); return; }
  const presetBtn = e.target.closest('[data-copy-preset]');
  if (presetBtn) {
    const data = st.cache.get(getClientMode());
    const preset = (data?.presets || []).find((p) => p.id === presetBtn.dataset.copyPreset);
    if (preset) copyWithFeedback(extractMeta(preset, data?.max_length ?? DEFAULT_MAX), presetBtn);
    return;
  }
  const customBtn = e.target.closest('#regexCustomCopyBtn');
  if (customBtn && st.custom.meta?.regex) copyWithFeedback(st.custom.meta, customBtn);
}

function onBodyChange(e) {
  const t = e.target;
  if (t.matches('input[data-chip-id]')) {
    const id = t.dataset.chipId, wrap = t.closest('.regex-chip-item');
    wrap?.classList.toggle('is-selected', t.checked);
    if (t.dataset.chipKind === 'exclude') t.checked ? st.custom.exc.add(id) : st.custom.exc.delete(id);
    else if (t.checked) {
      const minEl = wrap?.querySelector('[data-chip-min]');
      st.custom.inc.set(id, minEl && !minEl.value && t.dataset.defaultMin ? (minEl.value = t.dataset.defaultMin) : (minEl?.value || ''));
    } else st.custom.inc.delete(id);
    scheduleBuild(60);
  } else if (t.id === 'regexJoinMode') { st.custom.join = t.value === 'or' ? 'or' : 'and'; scheduleBuild(60); }
}

function onBodyInput(e) {
  const t = e.target;
  if (t.matches('input[data-chip-min]')) {
    const wrap = t.closest('.regex-chip-item'), cb = wrap?.querySelector('input[data-chip-id]');
    if (t.value !== '' && cb && !cb.checked) { cb.checked = true; wrap?.classList.add('is-selected'); }
    if (cb?.checked) st.custom.inc.set(t.dataset.chipMin, t.value);
    scheduleBuild(180);
  } else if (t.id === 'regexExtraInclude') { st.custom.extInc = t.value; scheduleBuild(180); }
  else if (t.id === 'regexExtraExclude') { st.custom.extExc = t.value; scheduleBuild(180); }
}

export function initRegexModal(dialogEl = null, { onModeChange } = {}) {
  st.dialog = dialogEl || $('regexDialog');
  if (onModeChange) st.onModeChange = onModeChange;
  syncSelects(getClientMode());
  if (st.ready) return;
  st.ready = true;
  $('regexModeSelect')?.addEventListener('change', (e) => setClientMode(e.target.value));
  $('regexModalMode')?.addEventListener('change', (e) => setClientMode(e.target.value));
  $('regexToolboxBtn')?.addEventListener('click', () => openRegexModal('presets'));
  $('regexClose')?.addEventListener('click', () => st.dialog?.close?.());
  st.dialog?.addEventListener('click', (e) => { if (e.target === st.dialog) st.dialog.close?.(); });
  $('regexTabPresets')?.addEventListener('click', () => { st.tab = 'presets'; refreshBody(); });
  $('regexTabCustom')?.addEventListener('click', () => { st.tab = 'custom'; refreshBody(); });
  const body = $('regexBody');
  if (body) { body.addEventListener('click', onBodyClick); body.addEventListener('change', onBodyChange); body.addEventListener('input', onBodyInput); }
  window.addEventListener('poe2:regex-mode-change', (e) => {
    const mode = normMode(e?.detail?.mode ?? getClientMode());
    syncSelects(mode);
    st.onModeChange?.(mode);
    if (st.dialog?.open) refreshBody();
  });
}
export function openRegexModal(defaultTabOrCategory = 'presets') {
  if (!st.ready) initRegexModal();
  const dialog = st.dialog || $('regexDialog');
  if (!dialog) return;
  st.dialog = dialog;
  if (defaultTabOrCategory === 'custom') st.tab = 'custom';
  else { st.tab = 'presets'; st.cat = defaultTabOrCategory && defaultTabOrCategory !== 'presets' ? String(defaultTabOrCategory) : ''; }
  syncSelects(getClientMode());
  if (!dialog.open) typeof dialog.showModal === 'function' ? dialog.showModal() : dialog.setAttribute('open', '');
  refreshBody();
}
export async function copyEntryRegex(entryOrId, btnEl = null) {
  const entryId = typeof entryOrId === 'string' ? entryOrId : entryOrId?.id;
  if (!entryId) { showToast('缺少条目 ID，无法生成正则', 'error'); return null; }
  if (btnEl) btnEl.disabled = true;
  try {
    const res = await fetchEntryRegex(entryId, getClientMode());
    const meta = extractMeta(res);
    if (!meta.regex) { showToast('该条目无法生成有效仓库搜索正则', 'warning'); return res; }
    await copyWithFeedback(meta, btnEl);
    return res;
  } catch (err) { showToast(`生成仓库正则失败：${err.message || err}`, 'error'); return null; }
  finally { if (btnEl) btnEl.disabled = false; }
}
export async function updateBuilderRegexBar(barEl, category, params) {
  if (!barEl) return null;
  const codeEl = barEl.querySelector('#builderRegexCode') || $('builderRegexCode');
  const countEl = barEl.querySelector('#builderRegexCount') || $('builderRegexCount');
  const copyBtn = barEl.querySelector('#builderCopyRegexBtn') || $('builderCopyRegexBtn');
  if (copyBtn && !copyBtn.dataset.regexBound) {
    copyBtn.dataset.regexBound = '1';
    copyBtn.addEventListener('click', () => { if (barEl._regexMeta?.regex) copyWithFeedback(barEl._regexMeta, copyBtn); });
  }
  const seq = ++st.barSeq;
  try {
    const res = await buildStashRegex({ source: 'builder', mode: getClientMode(), category, params: params || {} });
    if (seq !== st.barSeq) return null;
    const meta = extractMeta(res);
    barEl._regexMeta = meta;
    if (codeEl) { codeEl.textContent = meta.regex || '选择词缀条件后自动生成仓库搜索正则…'; codeEl.classList.toggle('over-limit', meta.over); }
    if (countEl) { countEl.textContent = `${meta.len} / ${meta.maxLen} 字${meta.over ? '（超限）' : ''}`; countEl.classList.toggle('over-limit', meta.over); }
    if (copyBtn) copyBtn.disabled = !meta.regex;
    return res;
  } catch (err) {
    if (seq !== st.barSeq) return null;
    if (codeEl) codeEl.textContent = `正则生成失败：${err.message || err}`;
    if (copyBtn) copyBtn.disabled = true;
    return null;
  }
}
