/**
 * PoE2 Market Hub API client and toast notification helper.
 */

async function request(url, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (options.body !== undefined && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json';
  }

  const res = await fetch(url, { ...options, headers });
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`.trim();
    try {
      const data = await res.json();
      detail = data?.detail || data?.message || data?.error || detail;
    } catch {
      const text = await res.text().catch(() => '');
      if (text) detail = text;
    }
    throw new Error(detail);
  }
  if (res.status === 204) return null;
  return res.json();
}

/** Fetch global metadata, leagues, categories, and rate status. */
export function fetchMeta() {
  return request('/api/meta');
}

/** Fetch curated/custom entries filtered by category, subcategory, query, and sort. */
export function fetchEntries({ category, subcategory, q, sort } = {}) {
  const params = new URLSearchParams();
  if (category) params.set('category', category);
  if (subcategory) params.set('subcategory', subcategory);
  if (q) params.set('q', q);
  if (sort) params.set('sort', sort);
  const query = params.toString();
  return request(query ? `/api/entries?${query}` : '/api/entries');
}

/** Fetch affix builder metadata for a given category. */
export function fetchBuilderMeta(category) {
  return request(`/api/builder-meta/${encodeURIComponent(category)}`);
}

/** Build global and CN trade search URLs/payload from selected builder affixes. */
export function buildLink(payload) {
  return request('/api/build-link', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

/** Refresh live trade price for an entry. */
export function refreshPrice(entryId, force = false) {
  return request('/api/price/refresh', {
    method: 'POST',
    body: JSON.stringify({ entry_id: entryId, force }),
  });
}

/** Parse in-game item clipboard text and return matched entries. */
export function parseClipboard(text) {
  return request('/api/parse', {
    method: 'POST',
    body: JSON.stringify({ text }),
  });
}

/** Create a custom saved trade entry. */
export function createCustomEntry(payload) {
  return request('/api/custom', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

/** Delete a custom saved trade entry by ID. */
export function deleteCustomEntry(entryId) {
  return request(`/api/custom/${encodeURIComponent(entryId)}`, {
    method: 'DELETE',
  });
}

/** Show an auto-dismissing (3s) toast notification inside #toastContainer. */
export function showToast(message, type = 'info') {
  const container = document.getElementById('toastContainer');
  if (!container) return;

  const toast = document.createElement('div');
  toast.className = `toast toast-${type}`;
  toast.textContent = String(message ?? '');
  container.appendChild(toast);

  window.setTimeout(() => {
    toast.remove();
  }, 3000);
}
