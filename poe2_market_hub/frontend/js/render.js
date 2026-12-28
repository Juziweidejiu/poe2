const CATEGORIES = [
  { key: 'tablet', label: '石板' },
  { key: 'waystone', label: '异界地图' },
  { key: 'base', label: '装备底材' },
  { key: 'jewel', label: '珠宝' },
  { key: 'custom', label: '我的收藏' },
];

const cardMetaMap = new WeakMap();

export function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function safeUrl(url) {
  if (typeof url !== 'string') return '';
  const trimmed = url.trim();
  return /^https?:\/\//i.test(trimmed) ? trimmed : '';
}

function formatShortTime(isoStr) {
  if (!isoStr) return '';
  const d = new Date(isoStr);
  if (Number.isNaN(d.getTime())) return '';
  const pad = (n) => String(n).padStart(2, '0');
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function formatSnapDate(dateStr) {
  if (!dateStr) return '参考';
  const m = String(dateStr).match(/^\d{4}-(\d{2}-\d{2})$/);
  return m ? m[1] : String(dateStr);
}

export function renderCategories(container, counts, activeCategory, onSelect) {
  if (!container) return;
  const safeCounts = counts || {};
  container.innerHTML = CATEGORIES.map(({ key, label }) => {
    const active = key === activeCategory ? ' active' : '';
    const count = Number(safeCounts[key] || 0);
    return `<button type="button" class="cat-tab${active}" data-cat="${escapeHtml(key)}" aria-pressed="${key === activeCategory ? 'true' : 'false'}">
      <span class="cat-label">${escapeHtml(label)}</span>
      <span class="cat-badge">${count}</span>
    </button>`;
  }).join('');

  container.onclick = (e) => {
    const btn = e.target.closest('button[data-cat]');
    if (!btn || !container.contains(btn)) return;
    onSelect?.(btn.dataset.cat);
  };
}

export function renderSubcategories(container, subcats, activeSubcat, onSelect) {
  if (!container) return;
  const list = Array.isArray(subcats) ? subcats : [];
  const totalCount = list.reduce((acc, s) => acc + Number(s?.count || 0), 0);
  const allActive = !activeSubcat ? ' active' : '';
  const allHtml = `<button type="button" class="subcat-pill${allActive}" data-subcat="">全部${totalCount > 0 ? ` (${totalCount})` : ''}</button>`;
  const itemsHtml = list.map((sub) => {
    const key = String(sub?.key ?? '');
    const active = key === activeSubcat ? ' active' : '';
    const count = sub?.count != null ? ` (${Number(sub.count)})` : '';
    return `<button type="button" class="subcat-pill${active}" data-subcat="${escapeHtml(key)}">${escapeHtml(sub?.label || key)}${count}</button>`;
  }).join('');

  container.innerHTML = allHtml + itemsHtml;
  container.onclick = (e) => {
    const btn = e.target.closest('button[data-subcat]');
    if (!btn || !container.contains(btn)) return;
    onSelect?.(btn.dataset.subcat || '');
  };
}

function renderModLine(mod) {
  if (!mod) return '';
  const label = String(mod.label || '').trim();
  const display = String(mod.display || '').trim();
  const labelEn = String(mod.label_en || '').trim();
  const stem = label.split('#')[0].trim();
  const showBoth = Boolean(label && display && (!stem || !display.includes(stem)));

  const content = showBoth
    ? `<span class="mod-label">${escapeHtml(label)}</span><span class="mod-val">${escapeHtml(display)}</span>`
    : `<span class="mod-label">${escapeHtml(display || label)}</span>`;
  return `<li class="card-mod" title="${escapeHtml(labelEn)}">${content}</li>`;
}

function renderGlobalPriceHtml(live, snap, fallbackUrl) {
  const targetUrl = safeUrl(live?.trade_url) || safeUrl(fallbackUrl);
  const linkAttrs = targetUrl
    ? `href="${escapeHtml(targetUrl)}" target="_blank" rel="noopener noreferrer"`
    : 'href="#" aria-disabled="true"';

  let bodyHtml = '';
  if (live && live.status === 'ok') {
    const timeStr = formatShortTime(live.updated_at);
    const cacheTag = live.from_cache ? '实时 · 缓存' : '实时';
    const matches = Number(live.total_matches || 0);
    bodyHtml = `
      <div class="price-head">
        <span class="badge-live">${escapeHtml(cacheTag)}</span>
        ${timeStr ? `<span class="price-time">${escapeHtml(timeStr)}</span>` : ''}
        <span class="price-matches">在售 ${matches}</span>
      </div>
      <div class="price-values">
        <span class="price-low">最低 <strong>${escapeHtml(live.low_text || '-')}</strong></span>
        <span class="price-mid">中位 <strong>${escapeHtml(live.mid_text || '-')}</strong></span>
      </div>`;
  } else {
    let note = '';
    if (live?.status === 'empty') {
      note = '<span class="badge-warn">暂无在售 (0)</span>';
    } else if (live?.status === 'rate_limited' || live?.status === 'error') {
      note = `<span class="badge-err" title="${escapeHtml(live.error || '')}">实价暂不可用</span>`;
    }

    if (snap && (snap.low || snap.mid)) {
      const dateTag = formatSnapDate(snap.date);
      const countText = snap.count != null ? ` · ${Number(snap.count)}条` : '';
      bodyHtml = `
        <div class="price-head">
          <span class="badge-snap">参考 ${escapeHtml(dateTag)}</span>
          ${note}
          ${countText ? `<span class="price-matches">${escapeHtml(countText)}</span>` : ''}
        </div>
        <div class="price-values">
          <span class="price-low">最低 <strong>${escapeHtml(snap.low || '-')}</strong></span>
          <span class="price-mid">中位 <strong>${escapeHtml(snap.mid || '-')}</strong></span>
        </div>`;
    } else {
      bodyHtml = `
        <div class="price-head">
          <span class="badge-snap">国际服</span>
          ${note || '<span class="price-time">点击刷新实价</span>'}
        </div>
        <div class="price-values"><span class="price-empty">暂无报价，点击右侧查实价或直达市集</span></div>`;
    }
  }

  return `
    <a class="price-global-link" ${linkAttrs} title="打开国际服市集搜索">${bodyHtml}</a>
    <div class="price-global-actions">
      <a class="btn-trade-global${targetUrl ? '' : ' is-disabled'}" ${linkAttrs}>国际服市集 ↗</a>
      <button type="button" class="btn-refresh" data-action="refresh">🔄 刷新实价</button>
    </div>`;
}

function buildCardElement(item) {
  const card = document.createElement('article');
  card.className = 'card';
  card.dataset.entryId = String(item?.id ?? '');

  const tags = Array.isArray(item?.tags) ? item.tags : [];
  const mods = Array.isArray(item?.mods) ? item.mods : [];
  const cnUrl = safeUrl(item?.url_cn);
  const fallbackUrl = safeUrl(item?.url_global);

  card.innerHTML = `
    <header class="card-header">
      <div class="card-titles">
        <h3 class="card-title">${escapeHtml(item?.title || '未命名配置')}</h3>
        ${item?.title_en ? `<div class="card-title-en">${escapeHtml(item.title_en)}</div>` : ''}
        ${item?.subtitle ? `<div class="card-subtitle">${escapeHtml(item.subtitle)}</div>` : ''}
      </div>
      ${tags.length ? `<div class="card-tags">${tags.map((t) => `<span class="tag-badge">${escapeHtml(t)}</span>`).join('')}</div>` : ''}
    </header>
    ${mods.length ? `<ul class="card-mods">${mods.map(renderModLine).join('')}</ul>` : ''}
    <section class="price-global-box" aria-label="国际服价格">
      ${renderGlobalPriceHtml(item?.live_global, item?.snapshot_global, fallbackUrl)}
    </section>
    <footer class="card-footer">
      <div class="card-secondary-links">
        ${cnUrl ? `<a class="btn-link-cn" href="${escapeHtml(cnUrl)}" target="_blank" rel="noopener noreferrer">国服参考（含价格）↗</a>` : ''}
      </div>
      <div class="card-secondary-actions">
        ${item?.is_custom ? '<button type="button" class="btn-delete-custom" data-action="delete">删除</button>' : ''}
        <button type="button" class="btn-copy-regex" data-action="copy-regex" data-id="${escapeHtml(item?.id ?? '')}">复制正则</button>
        <button type="button" class="btn-use-builder" data-action="builder">二次调整</button>
      </div>
    </footer>`;

  cardMetaMap.set(card, {
    snapshot: item?.snapshot_global || null,
    fallbackUrl,
  });
  return card;
}

export function renderCards(container, items, handlers) {
  if (!container) return;
  const list = Array.isArray(items) ? items : [];
  container.innerHTML = '';

  if (list.length === 0) {
    container.innerHTML = `
      <div class="empty-state">
        <div class="empty-title">暂无匹配的市集配置</div>
        <div class="empty-hint">尝试清空关键词、切换子分类，或使用「自选查价器」自定义组合。</div>
      </div>`;
    container.onclick = null;
    return;
  }

  const itemMap = new Map();
  const frag = document.createDocumentFragment();
  for (const item of list) {
    if (item?.id != null) itemMap.set(String(item.id), item);
    frag.appendChild(buildCardElement(item));
  }
  container.appendChild(frag);

  container.onclick = (e) => {
    const actionBtn = e.target.closest('button[data-action]');
    if (!actionBtn || !container.contains(actionBtn)) return;
    const cardEl = actionBtn.closest('article.card');
    if (!cardEl) return;
    const entryId = cardEl.dataset.entryId || '';
    const action = actionBtn.dataset.action;

    if (action === 'refresh') {
      handlers?.onRefresh?.(entryId, actionBtn, cardEl);
    } else if (action === 'delete') {
      handlers?.onDeleteCustom?.(entryId);
    } else if (action === 'copy-regex') {
      handlers?.onCopyRegex?.(actionBtn.dataset.id || entryId, actionBtn, itemMap.get(entryId) || null);
    } else if (action === 'builder') {
      const item = itemMap.get(entryId);
      if (item) handlers?.onUseInBuilder?.(item);
    }
  };
}

export function updateCardLivePrice(cardEl, liveData, fallbackUrl) {
  if (!cardEl) return;
  const box = cardEl.querySelector('.price-global-box');
  if (!box) return;
  const meta = cardMetaMap.get(cardEl) || {};
  const resolvedFallback = safeUrl(fallbackUrl) || meta.fallbackUrl || '';
  box.innerHTML = renderGlobalPriceHtml(liveData, meta.snapshot || null, resolvedFallback);
}
