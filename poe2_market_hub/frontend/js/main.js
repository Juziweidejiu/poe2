import { createCustomEntry, deleteCustomEntry, fetchEntries, fetchMeta, refreshPrice, showToast } from './api.js';
import { initBuilderModal, openBuilder } from './builder.js';
import { clearPasteMatch, initPasteModal, openPasteModal, runPasteText } from './paste.js';
import { copyEntryRegex, getClientMode, initRegexModal, openRegexModal, setClientMode } from './regex_modal.js';
import { renderCards, renderCategories, renderSubcategories, updateCardLivePrice } from './render.js';

const BATCH_INTERVAL_MS = 3500;
const BATCH_LIMIT = 5;
const state = { category: 'tablet', subcategory: '', q: '', sort: 'global_desc', meta: null, visibleItems: [], pasteMatched: null };
const batch = { running: false, cancelled: false, timerId: null, resolveWait: null };
let dom = {};

const qs = (id) => document.getElementById(id);
const isRateLimitErr = (err) => err?.status === 429 || /429|rate.?limit|too many|冷却|限流|限频/i.test(String(err?.message || ''));

function toggleDialog(el, open) {
  if (!el) return;
  if (open) {
    el.hidden = false;
    el.classList.remove('hidden');
    if (typeof el.showModal === 'function') { if (!el.open) el.showModal(); }
    else el.classList.add('open');
    return;
  }
  if (typeof el.close === 'function') { if (el.open) el.close(); }
  else el.classList.remove('open');
  el.hidden = true;
  el.classList.add('hidden');
}

function updateRateBadge(rateLimit) {
  if (!dom.rateStatusBadge) return;
  if (!rateLimit) { dom.rateStatusBadge.textContent = '实价通道就绪'; return; }
  const cd = Number(rateLimit.cooldown_remaining || 0);
  if (rateLimit.busy) dom.rateStatusBadge.textContent = '市集查询中...';
  else if (cd > 0) dom.rateStatusBadge.textContent = `限频冷却 ${cd.toFixed(1)}s`;
  else dom.rateStatusBadge.textContent = `市集就绪 (≥${rateLimit.min_interval_sec ?? 3.2}s/次)`;
}

async function refreshMeta() {
  try {
    const meta = await fetchMeta();
    state.meta = meta;
    if (dom.leagueBadge) {
      dom.leagueBadge.textContent = `国际服: ${meta.league_global || 'Conquerors of Wraeclast'} · 国服: ${meta.league_cn || '瓦尔克拉斯征服者'}`;
    }
    updateRateBadge(meta.rate_limit);
    renderCategories(dom.categoryTabs, meta.counts || {}, state.category, handleCategorySelect);
    return meta;
  } catch (err) {
    showToast(err?.message || '加载图鉴元数据失败', 'error');
    return null;
  }
}

function findCardEl(entryId) {
  if (!dom.cardsGrid || !entryId) return null;
  const escId = typeof CSS !== 'undefined' && CSS.escape ? CSS.escape(entryId) : entryId;
  return dom.cardsGrid.querySelector(`[data-entry-id="${escId}"], [data-id="${escId}"]`);
}

function renderList(items, totalLabel = null) {
  state.visibleItems = Array.isArray(items) ? items : [];
  renderCards(dom.cardsGrid, state.visibleItems, {
    onRefresh: handleSingleRefresh,
    onDeleteCustom: handleDeleteCustom,
    onUseInBuilder: handleUseInBuilder,
    onCopyRegex: (id, btnEl) => copyEntryRegex(id, btnEl),
  });
  if (dom.resultCount) dom.resultCount.textContent = totalLabel ?? `共 ${state.visibleItems.length} 条`;
}

async function loadEntries() {
  if (state.pasteMatched) { await renderPasteMatched(state.pasteMatched); return; }
  try {
    const data = await fetchEntries({ category: state.category, subcategory: state.subcategory, q: state.q, sort: state.sort });
    renderSubcategories(dom.subcatBar, data.subcategories || [], state.subcategory, handleSubcatSelect);
    renderList(data.items || [], `共 ${data.total ?? (data.items || []).length} 条`);
  } catch (err) {
    showToast(err?.message || '加载条目失败', 'error');
  }
}

async function renderPasteMatched(result) {
  if (Array.isArray(result.matched_entries)) {
    renderList(result.matched_entries, `识别匹配 ${result.matched_entries.length} 条`);
    return;
  }
  const ids = new Set(result.matched_entry_ids || []);
  if (!ids.size) { renderList([], '识别匹配 0 条（可用上方按钮直查国际服）'); return; }
  const cat = result.detected_category && result.detected_category !== 'unknown' ? result.detected_category : state.category;
  const data = await fetchEntries({ category: cat, subcategory: '', q: '', sort: state.sort });
  const filtered = (data.items || []).filter((it) => ids.has(it.id));
  renderList(filtered, `识别匹配 ${filtered.length} 条`);
}

function handleCategorySelect(cat) {
  if (!cat || (cat === state.category && !state.pasteMatched)) return;
  state.category = cat;
  state.subcategory = '';
  state.pasteMatched = null;
  clearPasteMatch();
  if (state.meta?.counts) renderCategories(dom.categoryTabs, state.meta.counts, state.category, handleCategorySelect);
  loadEntries();
}

function handleSubcatSelect(subcat) {
  state.subcategory = subcat === state.subcategory ? '' : subcat;
  loadEntries();
}

async function handleSingleRefresh(entryOrId, arg2, arg3) {
  const entryId = typeof entryOrId === 'string' ? entryOrId : entryOrId?.id;
  if (!entryId) return;
  const entry = typeof entryOrId === 'object' ? entryOrId : state.visibleItems.find((x) => x.id === entryId);
  const btnEl = arg2?.tagName === 'BUTTON' ? arg2 : (arg3?.tagName === 'BUTTON' ? arg3 : null);
  const card = (arg3 && arg3 !== btnEl ? arg3 : (arg2 && arg2 !== btnEl ? arg2 : null)) || findCardEl(entryId);
  const btn = btnEl || card?.querySelector('[data-action="refresh"], .btn-refresh');
  if (btn?.disabled) return;

  const origText = btn?.textContent || '刷新实价';
  if (btn) { btn.disabled = true; btn.textContent = '刷新中...'; }
  card?.classList.add('is-loading');
  try {
    const res = await refreshPrice(entryId, true);
    if (entry) entry.live_global = res.live_global;
    if (card) updateCardLivePrice(card, res.live_global, entry?.url_global);
    showToast('实价已更新', 'success');
  } catch (err) {
    const limited = isRateLimitErr(err);
    showToast(limited ? 'GGG 国际服请求过于频繁（429 限频），请稍等数秒后再试' : (err?.message || '刷新实价失败'), limited ? 'warning' : 'error');
  } finally {
    card?.classList.remove('is-loading');
    if (btn) { btn.disabled = false; btn.textContent = origText; }
    fetchMeta().then((m) => m && updateRateBadge(m.rate_limit)).catch(() => {});
  }
}

async function handleDeleteCustom(entryOrId) {
  const entryId = typeof entryOrId === 'string' ? entryOrId : entryOrId?.id;
  const entry = typeof entryOrId === 'object' ? entryOrId : state.visibleItems.find((x) => x.id === entryId);
  const title = entry?.title || entryId;
  if (!entryId || !window.confirm(`确定删除自定义条目「${title}」？`)) return;
  try {
    await deleteCustomEntry(entryId);
    showToast('已删除自定义条目', 'success');
    await refreshMeta();
    await loadEntries();
  } catch (err) {
    showToast(err?.message || '删除失败', 'error');
  }
}

function handleUseInBuilder(entryOrId) {
  const entry = typeof entryOrId === 'object' ? entryOrId : state.visibleItems.find((x) => x.id === entryOrId);
  openBuilder(entry?.category || state.category, entry || null);
}

function sleepCancellable(ms) {
  return new Promise((resolve) => {
    batch.resolveWait = resolve;
    batch.timerId = setTimeout(() => { batch.timerId = null; batch.resolveWait = null; resolve(); }, ms);
  });
}

function cancelBatchRefresh() {
  if (!batch.running) return;
  batch.cancelled = true;
  if (batch.timerId) { clearTimeout(batch.timerId); batch.timerId = null; }
  batch.resolveWait?.();
  batch.resolveWait = null;
  showToast('已取消批量刷新', 'info');
}

async function handleBatchRefresh() {
  if (batch.running) { cancelBatchRefresh(); return; }
  const targets = state.visibleItems.slice(0, BATCH_LIMIT);
  if (!targets.length) { showToast('当前列表没有可刷新的条目', 'info'); return; }
  const btn = dom.batchRefreshBtn;
  const origText = btn?.textContent || '批量刷前5条实价';
  batch.running = true; batch.cancelled = false;
  btn?.classList.add('is-running');

  let okCount = 0;
  try {
    for (let i = 0; i < targets.length; i += 1) {
      if (batch.cancelled) break;
      if (btn) btn.textContent = `刷新中 (${i + 1}/${targets.length})...`;
      const item = targets[i];
      try {
        const res = await refreshPrice(item.id, true);
        item.live_global = res.live_global;
        const card = findCardEl(item.id);
        if (card) updateCardLivePrice(card, res.live_global, item.url_global);
        okCount += 1;
      } catch (err) {
        if (isRateLimitErr(err)) { showToast(`第 ${i + 1} 条触发 GGG 429 限频，已自动停止`, 'warning'); break; }
        showToast(`${item.title || item.id} 刷新失败: ${err?.message || '未知错误'}`, 'error');
      }
      if (i < targets.length - 1 && !batch.cancelled) await sleepCancellable(BATCH_INTERVAL_MS);
    }
    if (!batch.cancelled && okCount > 0) showToast(`批量实价刷新完成（成功 ${okCount}/${targets.length} 条）`, 'success');
  } finally {
    batch.running = false; batch.cancelled = false;
    btn?.classList.remove('is-running');
    if (btn) btn.textContent = origText;
    refreshMeta();
  }
}

function parseCustomUrlOrJson(rawText) {
  const raw = String(rawText || '').trim();
  if (!raw) throw new Error('请粘贴国际服 Trade2 搜索链接或 JSON 查询体');
  if (/^https?:\/\//i.test(raw)) {
    const parsed = new URL(raw);
    const qParam = parsed.searchParams.get('q');
    const isCn = /poe\.game\.qq\.com/i.test(parsed.hostname);
    return { query_global: qParam ? JSON.parse(qParam) : null, url_global: isCn ? null : raw, url_cn: isCn ? raw : null };
  }
  const parsedJson = JSON.parse(raw);
  if (!parsedJson || typeof parsedJson !== 'object') throw new Error('JSON 必须是有效对象');
  return { query_global: parsedJson };
}

const VALID_CUSTOM_CATEGORIES = new Set(['tablet', 'waystone', 'base', 'jewel']);

function bindCustomModal() {
  dom.addCustomBtn?.addEventListener('click', () => {
    dom.customForm?.reset();
    if (dom.customCategory) {
      dom.customCategory.value = VALID_CUSTOM_CATEGORIES.has(state.category) ? state.category : 'tablet';
    }
    toggleDialog(dom.customDialog, true);
  });
  dom.customClose?.addEventListener('click', () => toggleDialog(dom.customDialog, false));
  dom.customDialog?.addEventListener('click', (e) => { if (e.target === dom.customDialog) toggleDialog(dom.customDialog, false); });

  dom.customForm?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const title = dom.customTitle?.value.trim() || '';
    const category = dom.customCategory?.value || 'tablet';
    const subcategory = dom.customSubcat?.value.trim() || '自定义';
    const note = dom.customNote?.value.trim() || '';
    if (!title) { showToast('请填写自定义条目标题', 'error'); return; }

    let parsed;
    try { parsed = parseCustomUrlOrJson(dom.customUrlOrJson?.value || ''); }
    catch (err) { showToast(`链接或 JSON 格式无效：${err?.message || '无法解析'}`, 'error'); return; }

    if (dom.customSubmit) dom.customSubmit.disabled = true;
    try {
      await createCustomEntry({ title, category, subcategory, note, subtitle: note, ...parsed });
      toggleDialog(dom.customDialog, false);
      showToast('已保存自定义市集书签', 'success');
      state.category = 'custom';
      state.subcategory = '';
      if (state.pasteMatched) { state.pasteMatched = null; clearPasteMatch(); }
      await refreshMeta();
      await loadEntries();
    } catch (err) {
      showToast(err?.message || '保存自定义书签失败', 'error');
    } finally {
      if (dom.customSubmit) dom.customSubmit.disabled = false;
    }
  });
}

function bindControls() {
  let searchTimer = null;
  dom.searchInput?.addEventListener('input', (e) => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      state.q = e.target.value.trim();
      if (state.pasteMatched) { state.pasteMatched = null; clearPasteMatch(); }
      loadEntries();
    }, 200);
  });

  dom.searchInput?.addEventListener('paste', (e) => {
    const clip = e.clipboardData?.getData('text') || '';
    if (clip.includes('\n') && /(?:Rarity:|稀有度:|Item Class:|物品类别:)/i.test(clip)) {
      e.preventDefault();
      openPasteModal(clip);
      runPasteText(clip);
    }
  });

  dom.sortSelect?.addEventListener('change', (e) => { state.sort = e.target.value || 'global_desc'; loadEntries(); });
  dom.resetBtn?.addEventListener('click', () => {
    state.q = ''; state.subcategory = ''; state.sort = 'global_desc'; state.pasteMatched = null;
    if (dom.searchInput) dom.searchInput.value = '';
    if (dom.sortSelect) dom.sortSelect.value = 'global_desc';
    clearPasteMatch();
    loadEntries();
  });

  dom.pasteBtn?.addEventListener('click', () => openPasteModal());
  dom.builderBtn?.addEventListener('click', () => openBuilder(state.category));
  dom.batchRefreshBtn?.addEventListener('click', handleBatchRefresh);
  if (dom.regexModeSelect) {
    dom.regexModeSelect.value = getClientMode();
    dom.regexModeSelect.addEventListener('change', (e) => {
      if (e.target.value !== getClientMode()) setClientMode(e.target.value);
    });
  }
  dom.regexToolboxBtn?.addEventListener('click', () => {
    if (!dom.regexDialog?.open && !dom.regexDialog?.hasAttribute?.('open')) openRegexModal();
  });
}

async function init() {
  const ids = [
    'leagueBadge', 'rateStatusBadge', 'searchInput', 'pasteBtn', 'builderBtn', 'addCustomBtn',
    'regexModeSelect', 'regexToolboxBtn', 'regexDialog',
    'categoryTabs', 'subcatBar', 'sortSelect', 'batchRefreshBtn', 'resetBtn', 'resultCount',
    'matchBanner', 'pasteResultPanel', 'cardsGrid', 'pasteDialog', 'builderDialog',
    'customDialog', 'customClose', 'customForm', 'customTitle', 'customCategory',
    'customSubcat', 'customNote', 'customUrlOrJson', 'customSubmit',
  ];
  dom = Object.fromEntries(ids.map((id) => [id, qs(id)]));

  initRegexModal(dom.regexDialog);

  initBuilderModal(dom.builderDialog, {
    onSaved: async () => {
      state.category = 'custom';
      state.subcategory = '';
      if (state.pasteMatched) { state.pasteMatched = null; clearPasteMatch(); }
      await refreshMeta();
      await loadEntries();
    },
  });
  initPasteModal(dom.pasteDialog, dom.matchBanner, dom.pasteResultPanel, {
    onMatched: async (result) => { state.pasteMatched = result; await renderPasteMatched(result); },
    onClear: () => { state.pasteMatched = null; loadEntries(); },
  });

  bindCustomModal();
  bindControls();
  if (dom.sortSelect) dom.sortSelect.value = state.sort;
  await refreshMeta();
  await loadEntries();
}

document.addEventListener('DOMContentLoaded', init);
