import { buildLink, parseClipboard, showToast } from './api.js';

const SAMPLE_TABLET_EN = `Item Class: Tablets
Rarity: Magic
Breach Precursor Tablet of Rarity
--------
Item Level: 82
Uses Remaining: 10
--------
Map has 35% increased number of Rare Monsters
12% increased Rarity of Items found in Map`;

const SAMPLE_JEWEL_EN = `Item Class: Jewels
Rarity: Rare
Grim Shard
Emerald
--------
Item Level: 82
--------
15% increased Critical Hit Chance
20% increased Critical Damage Bonus
6% increased Attack Speed
4% increased Movement Speed`;

const CATEGORY_NAMES = { tablet: '石板', waystone: '异界地图', base: '装备底材', jewel: '珠宝', unknown: '未识别品类' };

let refs = null;
let callbacks = { onMatched: null, onClear: null };
let currentResult = null;
let modStates = [];
let linkSeq = 0;

function esc(value) {
  return String(value ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function setVisible(el, visible) {
  if (!el) return;
  el.hidden = !visible;
  el.classList.toggle('hidden', !visible);
}

function toggleModal(modalEl, open) {
  if (!modalEl) return;
  if (open) {
    setVisible(modalEl, true);
    if (typeof modalEl.showModal === 'function') {
      if (!modalEl.open) modalEl.showModal();
    } else {
      modalEl.classList.add('open');
    }
    return;
  }
  if (typeof modalEl.close === 'function') {
    if (modalEl.open) modalEl.close();
  } else {
    modalEl.classList.remove('open');
  }
  setVisible(modalEl, false);
}

function setError(msg) {
  if (!refs?.errorEl) return;
  refs.errorEl.textContent = msg || '';
  setVisible(refs.errorEl, Boolean(msg));
}

function buildParamsFromState(result, states) {
  const cat = result.detected_category;
  const stats = states
    .filter((s) => s.checked)
    .map((s) => {
      const entry = { stat_id: s.stat_id };
      const num = s.value === '' || s.value === null ? NaN : Number(s.value);
      if (Number.isFinite(num)) {
        if (s.inverse && num < 0) entry.max = num;
        else entry.min = num;
      }
      return entry;
    });

  if (cat === 'tablet') return { base_en: result.base_type_en, uses: result.uses_remaining, stats };
  if (cat === 'waystone') {
    const ms = result.map_stats || {};
    return {
      min_tier: result.map_tier, min_iir: ms.iir ?? null, min_packsize: ms.packsize ?? null,
      min_bonus: ms.bonus ?? null, min_gold: ms.gold ?? null, min_exp: ms.exp ?? null,
      delirium_min: ms.delirium ?? null, corrupted: ms.corrupted ? 'yes' : 'any', stats,
    };
  }
  if (cat === 'jewel') return { base_type: result.base_type_en, mode: 'and', stats };
  if (cat === 'base') {
    return {
      base_type: result.base_type_en || result.base_type,
      rarity: ['normal', 'magic'].includes(result.rarity) ? result.rarity : 'nonunique',
      min_ilvl: result.ilvl, min_sockets: result.sockets,
      corrupted: result.map_stats?.corrupted ? 'yes' : 'any', stats,
    };
  }
  return null;
}

async function refreshDirectLink() {
  if (!currentResult || !refs?.panelEl) return;
  const globalBtn = refs.panelEl.querySelector('[data-paste-global]');
  const cnBtn = refs.panelEl.querySelector('[data-paste-cn]');
  const params = buildParamsFromState(currentResult, modStates);
  if (!params || !globalBtn) return;

  const seq = ++linkSeq;
  globalBtn.classList.add('is-loading');
  try {
    const data = await buildLink({ category: currentResult.detected_category, params });
    if (seq !== linkSeq) return;
    if (data?.url_global) {
      globalBtn.href = data.url_global;
      globalBtn.removeAttribute('aria-disabled');
    }
    if (cnBtn && data?.url_cn) {
      cnBtn.href = data.url_cn;
      setVisible(cnBtn, true);
    }
  } catch (err) {
    if (seq === linkSeq) showToast(err?.message || '生成市集直查链接失败', 'error');
  } finally {
    if (seq === linkSeq) globalBtn.classList.remove('is-loading');
  }
}

function renderBanner(result) {
  const banner = refs?.bannerEl;
  if (!banner) return;
  const catLabel = CATEGORY_NAMES[result.detected_category] || result.detected_category;
  const langTag = (result.language || 'en').toUpperCase();
  const baseLabel = result.base_type_en || result.base_type || result.item_name || '未知底材';
  const matchCount = Array.isArray(result.matched_entry_ids) ? result.matched_entry_ids.length : 0;

  const pills = [];
  if (result.ilvl != null) pills.push(`iLvl ${result.ilvl}`);
  if (result.uses_remaining != null) pills.push(`剩余 ${result.uses_remaining} 次`);
  if (result.map_tier != null) pills.push(`T${result.map_tier}`);
  if (result.sockets != null) pills.push(`${result.sockets} 孔`);
  if (result.rarity && result.rarity !== 'unknown') pills.push(result.rarity);

  const warningsHtml = (result.warnings || []).length
    ? `<div class="paste-warnings">${result.warnings.map((w) => `<span class="badge warn">${esc(w)}</span>`).join('')}</div>`
    : '';

  banner.innerHTML = `
    <div class="match-banner-main">
      <span class="badge badge-cat">${esc(catLabel)}</span>
      <span class="badge badge-lang">${esc(langTag)}</span>
      <strong class="match-base">${esc(baseLabel)}</strong>
      ${pills.map((p) => `<span class="badge">${esc(p)}</span>`).join('')}
      <span class="match-count ${matchCount > 0 ? 'has-match' : 'no-match'}">
        ${matchCount > 0 ? `命中 ${matchCount} 条高价图鉴` : '未命中图鉴（可直接查国际服市集）'}
      </span>
    </div>
    ${warningsHtml}`;
  setVisible(banner, true);
}

function renderPanel(result) {
  const panel = refs?.panelEl;
  if (!panel) return;
  modStates = (result.detected_mods || []).map((m, idx) => ({
    idx, stat_id: m.stat_id, label: m.label || m.label_en || m.stat_id,
    label_en: m.label_en || '', value: m.value ?? '', inverse: Boolean(m.inverse), checked: true,
  }));

  const modsHtml = modStates.length
    ? modStates.map((m) => `
      <label class="paste-mod-row" data-mod-idx="${m.idx}">
        <input type="checkbox" class="paste-mod-check" data-mod-idx="${m.idx}" checked />
        <span class="paste-mod-label">
          <span>${esc(m.label)}</span>
          ${m.label_en && m.label_en !== m.label ? `<small class="muted">${esc(m.label_en)}</small>` : ''}
        </span>
        <input type="number" step="any" class="paste-mod-val" data-mod-idx="${m.idx}" value="${esc(m.value)}" placeholder="数值" />
      </label>`).join('')
    : '<div class="paste-empty-mods muted">未识别到可筛选词缀，将按底材与基础属性直查市集。</div>';

  const hasQuery = result.detected_category && result.detected_category !== 'unknown';
  panel.innerHTML = `
    <div class="paste-panel-head">
      <strong>已识别词缀（勾选与微调阈值后实时更新直查链接）</strong>
      <div class="paste-panel-actions">
        ${hasQuery ? `<a class="btn btn-primary" data-paste-global href="${esc(result.url_global || '#')}" target="_blank" rel="noopener noreferrer">查国际服 ↗</a>` : ''}
        <a class="btn btn-secondary ${result.url_cn ? '' : 'hidden'}" data-paste-cn href="${esc(result.url_cn || '#')}" target="_blank" rel="noopener noreferrer"${result.url_cn ? '' : ' hidden'}>查国服 ↗</a>
        <button type="button" class="btn btn-ghost" data-paste-clear>退出匹配</button>
      </div>
    </div>
    <div class="paste-mods-list">${modsHtml}</div>`;

  panel.querySelectorAll('.paste-mod-check').forEach((cb) => {
    cb.addEventListener('change', (e) => {
      const idx = Number(e.target.dataset.modIdx);
      if (modStates[idx]) {
        modStates[idx].checked = e.target.checked;
        refreshDirectLink();
      }
    });
  });

  let valTimer = null;
  panel.querySelectorAll('.paste-mod-val').forEach((inp) => {
    inp.addEventListener('input', (e) => {
      const idx = Number(e.target.dataset.modIdx);
      if (!modStates[idx]) return;
      modStates[idx].value = e.target.value;
      clearTimeout(valTimer);
      valTimer = setTimeout(refreshDirectLink, 180);
    });
  });

  panel.querySelector('[data-paste-clear]')?.addEventListener('click', () => {
    clearPasteMatch();
    callbacks.onClear?.();
  });

  setVisible(panel, true);
  if (hasQuery && !result.url_global) refreshDirectLink();
}

export function clearPasteMatch() {
  currentResult = null;
  modStates = [];
  if (refs?.bannerEl) { refs.bannerEl.innerHTML = ''; setVisible(refs.bannerEl, false); }
  if (refs?.panelEl) { refs.panelEl.innerHTML = ''; setVisible(refs.panelEl, false); }
}

export async function runPasteText(text) {
  const raw = String(text || '').trim();
  if (!raw) {
    setError('请先粘贴 PoE2 游戏内 Ctrl+C 复制的物品文本。');
    return null;
  }
  setError('');
  const submitBtn = refs?.submitEl;
  const origLabel = submitBtn?.textContent || '开始识别';
  if (submitBtn) { submitBtn.disabled = true; submitBtn.textContent = '识别中...'; }
  try {
    const result = await parseClipboard(raw);
    currentResult = result;
    toggleModal(refs?.modalEl, false);
    renderBanner(result);
    renderPanel(result);
    callbacks.onMatched?.(result);
    return result;
  } catch (err) {
    const msg = err?.message || '物品文本解析失败';
    setError(msg);
    showToast(msg, 'error');
    return null;
  } finally {
    if (submitBtn) { submitBtn.disabled = false; submitBtn.textContent = origLabel; }
  }
}

export function openPasteModal(initialText = '') {
  if (!refs?.modalEl) return;
  setError('');
  if (refs.textareaEl && initialText) refs.textareaEl.value = initialText;
  toggleModal(refs.modalEl, true);
  refs.textareaEl?.focus();
}

export function initPasteModal(modalEl, bannerEl, panelEl, { onMatched, onClear } = {}) {
  callbacks = { onMatched: onMatched || null, onClear: onClear || null };
  const find = (sel, id) => modalEl?.querySelector(sel) || document.getElementById(id);
  refs = {
    modalEl, bannerEl, panelEl,
    textareaEl: find('#pasteTextarea', 'pasteTextarea'),
    submitEl: find('#pasteSubmit', 'pasteSubmit'),
    closeEl: find('#pasteClose', 'pasteClose'),
    sampleEnEl: find('#pasteSampleEn', 'pasteSampleEn'),
    sampleJewelEl: find('#pasteSampleJewel', 'pasteSampleJewel'),
    errorEl: find('#pasteError', 'pasteError'),
  };

  refs.closeEl?.addEventListener('click', () => toggleModal(modalEl, false));
  modalEl?.addEventListener('click', (e) => { if (e.target === modalEl) toggleModal(modalEl, false); });
  refs.sampleEnEl?.addEventListener('click', () => { if (refs.textareaEl) refs.textareaEl.value = SAMPLE_TABLET_EN; setError(''); });
  refs.sampleJewelEl?.addEventListener('click', () => { if (refs.textareaEl) refs.textareaEl.value = SAMPLE_JEWEL_EN; setError(''); });
  refs.submitEl?.addEventListener('click', () => runPasteText(refs.textareaEl?.value || ''));
  refs.textareaEl?.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
      e.preventDefault();
      runPasteText(refs.textareaEl?.value || '');
    }
  });
}
