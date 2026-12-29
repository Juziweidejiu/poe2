import { fetchBuilderMeta, buildLink, createCustomEntry, showToast } from './api.js';
import { escapeHtml } from './render.js';
import { updateBuilderRegexBar } from './regex_modal.js';

const metaCache = new Map();
const CATEGORY_NAMES = { tablet: '石板', waystone: '异界地图', base: '装备底材', jewel: '珠宝' };
const state = {
  modalEl: null, onSaved: null, category: 'tablet', meta: null,
  timer: null, reqSeq: 0, lastParams: null, lastLink: null, regexModeBound: false,
};

const qs = (id) => document.getElementById(id);
const numOrNull = (v) => (v === '' || v == null ? null : Number.isFinite(Number(v)) ? Number(v) : null);

function setDialogOpen(el, open) {
  if (!el) return;
  if (typeof el.showModal === 'function' && typeof el.close === 'function') {
    if (open && !el.open) el.showModal();
    else if (!open && el.open) el.close();
  }
  el.classList.toggle('is-open', open);
  el.classList.toggle('hidden', !open);
  el.setAttribute('aria-hidden', open ? 'false' : 'true');
}

function setLinkState(el, url) {
  if (!el) return;
  const valid = typeof url === 'string' && /^https?:\/\//i.test(url.trim());
  el.href = valid ? url.trim() : '#';
  el.classList.toggle('is-disabled', !valid);
  el.setAttribute('aria-disabled', valid ? 'false' : 'true');
}

const fieldWrap = (label, inner) => `<label class="builder-field"><span>${escapeHtml(label)}</span>${inner}</label>`;
const numInput = (label, name, val, extra = '') => fieldWrap(label, `<input type="number" data-field="${name}" value="${escapeHtml(val ?? '')}" ${extra} />`);
const selInput = (label, name, options, curVal) => fieldWrap(label, `<select data-field="${name}">${options.map(([v, t]) => `<option value="${escapeHtml(v)}"${v === (curVal ?? '') ? ' selected' : ''}>${escapeHtml(t)}</option>`).join('')}</select>`);

function statOptionsHtml(stats, selectedId, placeholder = '-- 不限 --') {
  return [`<option value="">${escapeHtml(placeholder)}</option>`, ...stats.map((s) =>
    `<option value="${escapeHtml(s.stat_id)}"${s.group ? ` data-group="${escapeHtml(s.group)}"` : ''} data-default-min="${escapeHtml(s.default_min ?? s.min ?? '')}"${s.stat_id === selectedId ? ' selected' : ''}>${escapeHtml(s.label)}</option>`
  )].join('');
}

function statRow(prefix, idx, stats, cur, placeholder, withMin = true) {
  const minHtml = withMin ? `<input class="builder-num" type="number" step="any" data-${prefix}-min="${idx}" value="${escapeHtml(cur?.min ?? '')}" placeholder="最低值" />` : '';
  return `<div class="builder-stat-row"><select class="builder-select" data-${prefix}-slot="${idx}">${statOptionsHtml(stats, cur?.stat_id || cur || '', placeholder)}</select>${minHtml}</div>`;
}

function extractPreset(category, item) {
  if (!item) return {};
  if (item.builder_params && typeof item.builder_params === 'object') return structuredClone(item.builder_params);
  const q = item.query_global?.query || {}, f = q.filters || {}, tf = f.type_filters?.filters || {}, mf = f.map_filters?.filters || {};
  const ef = f.equipment_filters?.filters || {}, misc = f.misc_filters?.filters || {};
  const groups = Array.isArray(q.stats) ? q.stats : [];
  const andF = groups.find((g) => g.type === 'and' || g.type === 'count')?.filters || [];
  const notF = groups.find((g) => g.type === 'not')?.filters || [];
  const mapStats = (arr, limit) => arr.slice(0, limit).map((x) => ({ stat_id: x.id, min: x.value?.min ?? null }));

  if (category === 'tablet') {
    const uses = andF.find((x) => x.id === 'pseudo.pseudo_number_of_uses_remaining');
    return { base_en: q.type || '', uses: uses?.value?.min ?? 10, stats: mapStats(andF.filter((x) => x.id !== 'pseudo.pseudo_number_of_uses_remaining'), 4) };
  }
  if (category === 'waystone') {
    const deli = andF.find((x) => x.id === 'enchant.stat_1715784068');
    return {
      min_tier: mf.map_tier?.min ?? null, max_tier: mf.map_tier?.max ?? null,
      min_eff: mf.map_magic_monsters?.min ?? null, min_mon_rarity: mf.map_rare_monsters?.min ?? null,
      min_iir: mf.map_iir?.min ?? null, min_packsize: mf.map_packsize?.min ?? null,
      min_bonus: mf.map_bonus?.min ?? null, min_revives: mf.map_revives?.min ?? null,
      delirium_min: deli?.value?.min ?? null, corrupted: misc.corrupted?.option ?? '',
      stats: mapStats(andF.filter((x) => x.id !== 'enchant.stat_1715784068'), 3), exclude_stats: notF.slice(0, 3).map((x) => x.id),
    };
  }
  if (category === 'base') {
    return { base_type: q.type || '', rarity: tf.rarity?.option || '', min_ilvl: tf.ilvl?.min ?? null, min_sockets: ef.rune_sockets?.min ?? ef.total_augment_sockets?.min ?? null, min_quality: tf.quality?.min ?? null };
  }
  if (category === 'jewel') {
    const countGrp = groups.find((g) => g.type === 'count');
    const allFilters = groups.length > 1
      ? groups.flatMap((g) => g.filters || [])
      : (groups[0]?.filters || []);
    const mode = groups.length > 1
      ? (countGrp ? 'count' : 'and')
      : (groups[0]?.type === 'count' ? 'count' : 'and');
    const minCount = countGrp?.value?.min ?? groups[0]?.value?.min ?? 2;
    return { base_type: q.type || '', mode, min_count: minCount, stats: mapStats(allFilters, 6) };
  }
  return {};
}

function renderTabletForm(meta, preset) {
  const bases = meta.bases || [];
  const selBase = bases.find((b) => b.type_en === preset.base_en) || bases[0] || {};
  const allowed = new Set([...(meta.base_orders?.[selBase.en] || []), ...(meta.common_order || [])]);
  const stats = (meta.stats || []).filter((s) => allowed.size === 0 || allowed.has(s.key));
  const statMap = new Map((meta.stats || []).map((s) => [s.stat_id, s]));
  const preSel = (preset.stats || []).filter((x) => statMap.get(x.stat_id)?.side === 1);
  const sufSel = (preset.stats || []).filter((x) => statMap.get(x.stat_id)?.side === 2);

  return `<div class="builder-grid">
    ${selInput('石板底材', 'base_en', bases.map((b) => [b.type_en, `${b.type_zh || b.zh} (${b.en})`]), selBase.type_en)}
    ${numInput('最低剩余次数', 'uses', preset.uses ?? 10, 'min="1" max="10"')}
  </div>
  <div class="builder-section"><h4>前缀词缀（最多 2 条，同组互斥）</h4>
    ${[0, 1].map((i) => statRow('pre', i, stats.filter((s) => s.side === 1), preSel[i], `-- 选择前缀 ${i + 1} --`)).join('')}
  </div>
  <div class="builder-section"><h4>后缀词缀（最多 2 条，同组互斥）</h4>
    ${[0, 1].map((i) => statRow('suf', i, stats.filter((s) => s.side === 2), sufSel[i], `-- 选择后缀 ${i + 1} --`)).join('')}
  </div>`;
}

function renderWaystoneForm(meta, preset) {
  const all = meta.stats || [];
  const pos = all.filter((s) => s.group !== 'avoid');
  const avoid = [...all.filter((s) => s.group === 'avoid'), ...pos];
  return `<div class="builder-grid">
    ${numInput('最低阶级 Tier', 'min_tier', preset.min_tier, 'min="1" max="16" placeholder="15"')}
    ${numInput('最高阶级 Tier', 'max_tier', preset.max_tier, 'min="1" max="16" placeholder="16"')}
    ${numInput('最低怪物效能 %', 'min_eff', preset.min_eff, 'min="0" placeholder="25"')}
    ${numInput('最低怪物稀有度 %', 'min_mon_rarity', preset.min_mon_rarity, 'min="0" placeholder="30"')}
    ${numInput('最低物品稀有度 IIR %', 'min_iir', preset.min_iir, 'min="0"')}
    ${numInput('最低怪物群规模 %', 'min_packsize', preset.min_packsize, 'min="0"')}
    ${numInput('最低引路石掉落 %', 'min_bonus', preset.min_bonus, 'min="0"')}
    ${numInput('最低复活次数', 'min_revives', preset.min_revives, 'min="0" max="6"')}
    ${selInput('腐化状态', 'corrupted', [['', '不限'], ['false', '未腐化'], ['true', '已腐化']], preset.corrupted)}
  </div>
  <div class="builder-section"><h4>正向词缀（最多 3 条）</h4>
    ${[0, 1, 2].map((i) => statRow('ws-pos', i, pos, (preset.stats || [])[i], `-- 正向词缀 ${i + 1} --`)).join('')}
  </div>
  <div class="builder-section"><h4>排除词缀 / 避坑（最多 3 条）</h4>
    ${[0, 1, 2].map((i) => statRow('ws-excl', i, avoid, (preset.exclude_stats || [])[i], `-- 排除危险词缀 ${i + 1} --`, false)).join('')}
  </div>`;
}

function renderBaseForm(meta, preset) {
  const bases = meta.bases || [];
  const matched = bases.some((b) => b.en === preset.base_type) ? preset.base_type : '';
  return `<div class="builder-grid">
    ${selInput('常用底材选择', 'base_select', [['', '-- 选择或下方自定义输入 --'], ...bases.map((b) => [b.en, `${b.zh} (${b.en})`])], matched)}
    ${fieldWrap('底材英文名（可手填）', `<input type="text" data-field="base_type" value="${escapeHtml(preset.base_type || '')}" placeholder="例如 Ancestral Tiara" />`)}
    ${selInput('稀有度', 'rarity', [['', '不限'], ['normal', '普通白装'], ['magic', '魔法底材'], ['nonunique', '非传奇']], preset.rarity)}
    ${numInput('最低物等 ilvl', 'min_ilvl', preset.min_ilvl, 'min="1" max="100" placeholder="82"')}
    ${numInput('最低孔数', 'min_sockets', preset.min_sockets, 'min="0" max="6" placeholder="2"')}
    ${numInput('最低品质 %', 'min_quality', preset.min_quality, 'min="0" max="30" placeholder="20"')}
  </div>`;
}

function renderJewelForm(meta, preset) {
  const bases = meta.bases || [];
  const mode = preset.mode === 'count' ? 'count' : 'and';
  const slotCount = (preset.stats || []).length > 5 ? 6 : 5;
  const slots = Array.from({ length: slotCount }, (_, i) => i);
  return `<div class="builder-grid">
    ${selInput('珠宝底材', 'base_type', [['', '不限底材'], ...bases.map((b) => [b.id, `${b.label} (${b.label_en || b.id})`])], preset.base_type)}
    ${selInput('匹配模式', 'mode', [['and', '全部满足 (AND)'], ['count', 'N 选 K (COUNT)']], mode)}
    ${numInput('N 选 K 至少命中', 'min_count', preset.min_count ?? 2, `min="1" max="${slotCount}" ${mode === 'count' ? '' : 'disabled'}`)}
  </div>
  <div class="builder-section"><h4>珠宝词缀（最多 ${slotCount} 条）</h4>
    ${slots.map((i) => statRow('jw', i, meta.stats || [], (preset.stats || [])[i], `-- 选择词缀 ${i + 1} --`)).join('')}
  </div>`;
}

function syncTabletMutex(bodyEl) {
  const sels = [...bodyEl.querySelectorAll('select[data-pre-slot], select[data-suf-slot]')];
  const chosen = new Map(sels.map((s) => [s, s.value ? s.selectedOptions[0]?.dataset.group : '']).filter(([, g]) => g));
  for (const s of sels) {
    const others = new Set([...chosen.entries()].filter(([el]) => el !== s).map(([, g]) => g));
    for (const opt of s.options) {
      opt.disabled = Boolean(opt.value && opt.dataset.group && others.has(opt.dataset.group) && opt.value !== s.value);
    }
  }
}

function collectStatRows(bodyEl, prefix, count) {
  const out = [];
  for (let i = 0; i < count; i++) {
    const sid = bodyEl.querySelector(`[data-${prefix}-slot="${i}"]`)?.value;
    if (!sid) continue;
    const m = numOrNull(bodyEl.querySelector(`[data-${prefix}-min="${i}"]`)?.value);
    out.push(m != null ? { stat_id: sid, min: m } : { stat_id: sid });
  }
  return out;
}

function collectParams(category, bodyEl) {
  const val = (f) => bodyEl.querySelector(`[data-field="${f}"]`)?.value?.trim() || '';
  const num = (f) => numOrNull(bodyEl.querySelector(`[data-field="${f}"]`)?.value);
  if (category === 'tablet') {
    return { base_en: val('base_en'), uses: num('uses') ?? 10, stats: [...collectStatRows(bodyEl, 'pre', 2), ...collectStatRows(bodyEl, 'suf', 2)] };
  }
  if (category === 'waystone') {
    return {
      min_tier: num('min_tier'), max_tier: num('max_tier'), min_eff: num('min_eff'), min_mon_rarity: num('min_mon_rarity'),
      min_iir: num('min_iir'), min_packsize: num('min_packsize'), min_bonus: num('min_bonus'), min_revives: num('min_revives'),
      corrupted: val('corrupted'), stats: collectStatRows(bodyEl, 'ws-pos', 3),
      exclude_stats: [0, 1, 2].map((i) => bodyEl.querySelector(`[data-ws-excl-slot="${i}"]`)?.value).filter(Boolean),
    };
  }
  if (category === 'base') return { base_type: val('base_type'), rarity: val('rarity'), min_ilvl: num('min_ilvl'), min_sockets: num('min_sockets'), min_quality: num('min_quality') };
  if (category === 'jewel') {
    const mode = val('mode') || 'and';
    const slotCount = bodyEl.querySelectorAll('[data-jw-slot]').length || 5;
    return { base_type: val('base_type'), mode, min_count: mode === 'count' ? (num('min_count') ?? 2) : null, stats: collectStatRows(bodyEl, 'jw', slotCount) };
  }
  return {};
}

function syncBuilderRegex(params = state.lastParams) {
  const barEl = qs('builderRegexBar');
  if (!barEl) return;
  Promise.resolve(updateBuilderRegexBar(barEl, state.category, params || {})).catch(() => {});
}

async function rebuildLinks() {
  const bodyEl = qs('builderBody'), summaryEl = qs('builderSummary');
  if (!bodyEl) return;
  const params = collectParams(state.category, bodyEl);
  state.lastParams = params;
  syncBuilderRegex(params);
  const seq = ++state.reqSeq;
  try {
    const res = await buildLink({ category: state.category, params });
    if (seq !== state.reqSeq) return;
    state.lastLink = res;
    setLinkState(qs('builderOpenGlobal'), res?.url_global);
    setLinkState(qs('builderOpenCn'), res?.url_cn);
    if (summaryEl) {
      const desc = res?.summary || `${CATEGORY_NAMES[state.category] || state.category} · 已选 ${(params.stats || []).length} 条词缀`;
      summaryEl.textContent = res?.url_global ? `${desc} · 市集链接已就绪` : `${desc} · 链接生成中`;
    }
  } catch (err) {
    if (seq !== state.reqSeq) return;
    if (summaryEl) summaryEl.textContent = `链接生成失败：${err?.message || err}`;
    setLinkState(qs('builderOpenGlobal'), '');
    setLinkState(qs('builderOpenCn'), '');
  }
}

const scheduleRebuild = () => {
  clearTimeout(state.timer);
  state.timer = setTimeout(rebuildLinks, 200);
};

function buildCustomPayload(title) {
  const params = state.lastParams || {};
  const metaStats = new Map((state.meta?.stats || []).map((s) => [s.stat_id, s]));
  const mods = (params.stats || []).map((st) => {
    const info = metaStats.get(st.stat_id);
    return {
      stat_id: st.stat_id, label: info?.label || st.stat_id, label_en: info?.label_en || '',
      display: st.min != null ? `≥ ${st.min}` : '不限数值', min: st.min ?? null,
    };
  });
  return {
    category: state.category, title, title_en: params.base_en || params.base_type || '',
    subtitle: `${CATEGORY_NAMES[state.category] || state.category} · 自选组合`,
    tags: ['自选收藏', CATEGORY_NAMES[state.category] || state.category], mods,
    query_global: state.lastLink?.query_global || state.lastLink?.query || null,
    url_global: state.lastLink?.url_global || null, url_cn: state.lastLink?.url_cn || null,
    builder_params: params,
  };
}

export function initBuilderModal(modalEl, { onSaved } = {}) {
  state.modalEl = modalEl || qs('builderDialog');
  state.onSaved = onSaved || null;
  if (!state.modalEl) return;

  if (!state.regexModeBound) {
    state.regexModeBound = true;
    window.addEventListener('poe2:regex-mode-change', () => {
      const modal = state.modalEl || qs('builderDialog');
      if (modal?.open) syncBuilderRegex();
    });
  }

  state.modalEl.addEventListener('click', (e) => {
    if (e.target === state.modalEl || e.target.closest('[data-close-modal], .modal-close, #builderClose')) {
      setDialogOpen(state.modalEl, false);
    }
  });

  qs('builderClear')?.addEventListener('click', () => {
    openBuilder(state.category, null);
  });

  qs('builderSaveCustom')?.addEventListener('click', async () => {
    const defTitle = `自选${CATEGORY_NAMES[state.category] || '配置'}`;
    let title = qs('builderTitleInput')?.value?.trim() || '';
    if (!title) {
      const prompted = window.prompt('请输入收藏标题：', defTitle);
      if (prompted == null) return;
      title = prompted.trim() || defTitle;
    }
    try {
      await createCustomEntry(buildCustomPayload(title));
      showToast?.('已保存到「我的收藏」', 'success');
      setDialogOpen(state.modalEl, false);
      state.onSaved?.();
    } catch (err) {
      showToast?.(`保存失败：${err?.message || err}`, 'error');
    }
  });
}

function renderFormBody(category, meta, preset) {
  const bodyEl = qs('builderBody');
  if (!bodyEl) return;
  const renderers = { tablet: renderTabletForm, waystone: renderWaystoneForm, base: renderBaseForm, jewel: renderJewelForm };
  const inner = renderers[category]?.(meta, preset) || '';
  bodyEl.innerHTML = `<div class="builder-title-bar">${fieldWrap('收藏标题（选填，点击保存时可再输入）',
    `<input id="builderTitleInput" type="text" value="${escapeHtml(preset._title || '')}" placeholder="例如：自选${escapeHtml(CATEGORY_NAMES[category] || '')}高收益配置" />`)}</div>${inner}`;

  if (category === 'tablet') syncTabletMutex(bodyEl);

  bodyEl.oninput = (e) => {
    if (e.target.id === 'builderTitleInput') return;
    if (category === 'base' && e.target.dataset.field === 'base_select') {
      const inp = bodyEl.querySelector('[data-field="base_type"]');
      if (inp && e.target.value) inp.value = e.target.value;
    }
    if (category === 'jewel' && e.target.dataset.field === 'mode') {
      const cnt = bodyEl.querySelector('[data-field="min_count"]');
      if (cnt) cnt.disabled = e.target.value !== 'count';
    }
    scheduleRebuild();
  };

  bodyEl.onchange = (e) => {
    const sel = e.target;
    if (category === 'tablet' && sel.dataset.field === 'base_en') {
      renderFormBody('tablet', meta, collectParams('tablet', bodyEl));
      scheduleRebuild();
      return;
    }
    const minEl = sel.nextElementSibling;
    if (sel.tagName === 'SELECT' && minEl?.matches('input[type="number"]') && sel.value && minEl.value === '') {
      const def = sel.selectedOptions[0]?.dataset.defaultMin;
      if (def) minEl.value = def;
    }
    if (category === 'tablet' && (sel.dataset.preSlot != null || sel.dataset.sufSlot != null)) syncTabletMutex(bodyEl);
    scheduleRebuild();
  };
}

export async function openBuilder(category, presetItem = null) {
  const modal = state.modalEl || qs('builderDialog');
  const bodyEl = qs('builderBody');
  const cat = CATEGORY_NAMES[category] ? category : (CATEGORY_NAMES[presetItem?.category] ? presetItem.category : 'tablet');
  state.category = cat;
  setDialogOpen(modal, true);
  if (bodyEl) bodyEl.innerHTML = '<div class="builder-loading">正在加载词缀与底材元数据...</div>';

  try {
    let meta = metaCache.get(cat);
    if (!meta) {
      const raw = await fetchBuilderMeta(cat);
      meta = raw?.meta || raw || {};
      metaCache.set(cat, meta);
    }
    state.meta = meta;
    const preset = extractPreset(cat, presetItem);
    if (presetItem?.title) preset._title = `${presetItem.title} (自选)`;
    renderFormBody(cat, meta, preset);
    await rebuildLinks();
  } catch (err) {
    if (bodyEl) bodyEl.innerHTML = `<div class="builder-error">加载失败：${escapeHtml(err?.message || err)}</div>`;
  }
}
