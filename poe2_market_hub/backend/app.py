"""Starlette REST API server and static frontend entrypoint for PoE2 Market Hub."""

from __future__ import annotations

import hashlib
import json
import mimetypes
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

# Override broken Windows registry MIME mappings (e.g. .js -> text/plain)
# so browsers never block ES module scripts (<script type="module">).
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("application/javascript", ".mjs")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import importer
from .item_parser import parse_clipboard_item
from .models import (
    CATEGORIES, CATEGORY_LABELS, DATA_DIR, HUB_ROOT,
    LEAGUE_CN, LEAGUE_GLOBAL, build_trade_url, entry_sort_value,
)
from .stash_regex import (
    build_regex_for_entry,
    build_regex_from_builder,
    build_regex_from_toolbox,
    list_presets_payload,
)
from .store import CatalogStore, CustomEntryStore, PriceCacheStore
from .trade_service import LivePriceService


def _decode_trade_url_query(url: str) -> dict[str, Any]:
    """Extract and validate a Trade2 JSON query payload from a trade URL."""
    raw_url = (url or "").strip()
    if not raw_url:
        raise ValueError("Empty trade URL")
    parsed = urlparse(raw_url)
    q_vals = parse_qs(parsed.query).get("q")
    if not q_vals or not q_vals[0]:
        raise ValueError("Trade URL must contain a ?q= query parameter")
    payload = json.loads(unquote(q_vals[0]))
    if not isinstance(payload, dict):
        raise ValueError("Decoded ?q= payload must be a JSON object")
    if isinstance(payload.get("query"), dict):
        payload.setdefault("sort", {"price": "asc"})
        return payload
    if any(k in payload for k in ("status", "stats", "filters", "type")):
        return {"query": payload, "sort": {"price": "asc"}}
    raise ValueError("Decoded JSON does not look like a Trade2 query")


def _entry_haystack(entry: dict[str, Any]) -> str:
    """Build a lowercase search string across catalog and custom entry fields."""
    fields = ("search_text", "title", "title_en", "subtitle", "name", "name_cn", "name_en", "base_type", "note", "notes", "subcategory", "subcategory_zh")
    parts = [str(entry[k]).strip() for k in fields if isinstance(entry.get(k), str) and entry[k].strip()]
    if isinstance(entry.get("tags"), list):
        parts.extend(str(t).strip() for t in entry["tags"] if str(t).strip())
    for mod in entry.get("mods") if isinstance(entry.get("mods"), list) else []:
        if isinstance(mod, dict):
            parts.extend(str(mod[mk]).strip() for mk in ("display", "label", "label_en", "key", "stat_id") if isinstance(mod.get(mk), str) and mod[mk].strip())
        elif isinstance(mod, str) and mod.strip():
            parts.append(mod.strip())
    return " ".join(parts).lower()


def _enrich_entries(entries: list[dict[str, Any]], price_cache: PriceCacheStore) -> list[dict[str, Any]]:
    """Attach live cached pricing and realm trade URLs to each entry copy."""
    live_map = price_cache.get_many([str(e["id"]) for e in entries if e.get("id")])
    return [
        {**e, "live_global": live_map.get(str(e.get("id") or "")), "url_global": build_trade_url(e.get("query_global"), "global"), "url_cn": build_trade_url(e.get("query_cn"), "cn")}
        for e in entries
    ]


def _sort_entries(items: list[dict[str, Any]], sort_by: str) -> list[dict[str, Any]]:
    """Sort entries while always keeping missing values (-1.0) at the bottom."""
    mode = sort_by if sort_by in ("global_desc", "global_asc", "cn_desc", "live_desc") else "global_desc"
    ascending = mode == "global_asc"

    def _key(item: dict[str, Any]) -> tuple[bool, float]:
        val = entry_sort_value(item, mode)
        missing = val <= 0
        return (missing, val if (ascending or missing) else -val)

    return sorted(items, key=_key)


def _build_subcategories(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Compute subcategory filter chips with entry counts."""
    counts: dict[str, dict[str, Any]] = {}
    for entry in entries:
        key = str(entry.get("subcategory") or "").strip()
        if not key:
            continue
        label = str(entry.get("subcategory_zh") or key).strip()
        if key not in counts:
            counts[key] = {"key": key, "label": label, "count": 0}
        counts[key]["count"] += 1
    return list(counts.values())


def _summarize_build_link(category: str, params: dict[str, Any]) -> str:
    """Create a concise Chinese summary describing a dynamic query."""
    parts = [CATEGORY_LABELS.get(category, category)]
    base = params.get("base_en") or params.get("base_type")
    if base:
        parts.append(str(base))
    if category == "tablet" and params.get("uses") is not None:
        parts.append(f"剩余次数≥{params['uses']}")
    if category == "waystone" and params.get("min_tier"):
        parts.append(f"T{params['min_tier']}+")
    if category == "base" and params.get("min_ilvl"):
        parts.append(f"iLvl≥{params['min_ilvl']}")
    stats = params.get("stats") or []
    if isinstance(stats, list) and stats:
        parts.append(f"{len(stats)}条词缀")
    return " · ".join(parts)


async def _read_json(request: Request) -> dict[str, Any]:
    """Parse JSON request body as a dict or raise ValueError."""
    data = await request.json()
    if not isinstance(data, dict):
        raise ValueError("Request JSON body must be an object")
    return data


def create_app(data_dir: Path = DATA_DIR, frontend_dir: Path | None = None) -> Starlette:
    """Construct and configure the Starlette ASGI application."""
    resolved_data = Path(data_dir)
    if not (resolved_data / "catalog_tablets.json").exists():
        importer.run_all_imports(resolved_data)

    resolved_frontend = Path(frontend_dir) if frontend_dir else (HUB_ROOT / "frontend")
    resolved_frontend.mkdir(parents=True, exist_ok=True)

    catalog_store = CatalogStore(resolved_data)
    price_cache = PriceCacheStore(resolved_data / "price_cache.db")
    custom_store = CustomEntryStore(resolved_data / "custom_entries.json")
    live_service = LivePriceService(price_cache)

    def _find_entry_by_id(entry_id: str) -> dict[str, Any] | None:
        pool = catalog_store.load_all(include_custom=False) + custom_store.list_all()
        return next((e for e in pool if e.get("id") == entry_id), None)

    async def index(_request: Request) -> Response:
        index_file = resolved_frontend / "index.html"
        return FileResponse(index_file) if index_file.exists() else JSONResponse({"error": "frontend/index.html not found"}, status_code=404)

    async def get_meta(_request: Request) -> JSONResponse:
        counts = {cat: len(catalog_store.load_category(cat)) for cat in CATEGORIES}
        counts["custom"] = len(custom_store.list_all())
        return JSONResponse({
            "league_global": LEAGUE_GLOBAL, "league_cn": LEAGUE_CN,
            "categories": [{"id": cat, "label": CATEGORY_LABELS[cat]} for cat in CATEGORIES],
            "counts": counts, "rate_limit": live_service.status_info(),
        })

    async def get_entries(request: Request) -> JSONResponse:
        qp = request.query_params
        category = (qp.get("category") or "all").strip().lower()
        subcategory = (qp.get("subcategory") or "").strip()
        q = (qp.get("q") or "").strip()
        sort_by = (qp.get("sort") or "global_desc").strip().lower()

        if category == "all":
            raw_entries = catalog_store.load_all(include_custom=False) + custom_store.list_all()
        elif category == "custom":
            raw_entries = custom_store.list_all()
        elif category in CATEGORIES:
            raw_entries = catalog_store.load_category(category)
        else:
            return JSONResponse({"error": f"Unknown category: {category}"}, status_code=400)

        subcategories = _build_subcategories(raw_entries)
        filtered = raw_entries
        if subcategory:
            sub_low = subcategory.lower()
            filtered = [e for e in filtered if sub_low in (str(e.get("subcategory") or "").lower(), str(e.get("subcategory_zh") or "").lower())]
        if q:
            tokens = q.lower().split()
            filtered = [e for e in filtered if all(tok in _entry_haystack(e) for tok in tokens)]

        sorted_items = _sort_entries(_enrich_entries(filtered, price_cache), sort_by)
        return JSONResponse({"items": sorted_items, "total": len(sorted_items), "subcategories": subcategories})

    async def get_builder_meta(request: Request) -> JSONResponse:
        category = request.path_params["category"].strip().lower()
        if category not in CATEGORIES:
            return JSONResponse({"error": f"Invalid builder category: {category}"}, status_code=404)
        meta = catalog_store.load_meta(category)
        if not meta:
            return JSONResponse({"error": f"Metadata not found for {category}"}, status_code=404)
        return JSONResponse(meta)

    async def post_build_link(request: Request) -> JSONResponse:
        try:
            body = await _read_json(request)
            category = str(body.get("category") or "").strip().lower()
            params = body.get("params") if isinstance(body.get("params"), dict) else {}
            query_global = LivePriceService.build_dynamic_query(category, params)
        except (ValueError, json.JSONDecodeError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

        return JSONResponse({
            "query_global": query_global,
            "url_global": build_trade_url(query_global, "global"),
            "url_cn": build_trade_url(query_global, "cn"),
            "summary": _summarize_build_link(category, params),
        })

    async def post_price_refresh(request: Request) -> JSONResponse:
        try:
            body = await _read_json(request)
        except (ValueError, json.JSONDecodeError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

        entry_id = str(body.get("entry_id") or "").strip()
        force = bool(body.get("force", False))
        query_global = body.get("query_global") if isinstance(body.get("query_global"), dict) else None

        if entry_id and query_global is None:
            entry = _find_entry_by_id(entry_id)
            if not entry:
                return JSONResponse({"error": f"Entry not found: {entry_id}"}, status_code=404)
            query_global = entry.get("query_global")
        if not isinstance(query_global, dict) or not query_global:
            return JSONResponse({"error": "Missing valid entry_id or query_global"}, status_code=400)

        cache_key = entry_id or str(body.get("cache_key") or "").strip()
        if not cache_key:
            digest = hashlib.sha1(json.dumps(query_global, sort_keys=True).encode("utf-8")).hexdigest()[:12]
            cache_key = f"dyn:{digest}"

        live_global = await live_service.refresh_price(cache_key, query_global, force=force)
        return JSONResponse({"entry_id": cache_key, "live_global": live_global})

    async def post_parse(request: Request) -> JSONResponse:
        try:
            body = await _read_json(request)
        except (ValueError, json.JSONDecodeError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

        text = str(body.get("text") or "")
        catalogs = {cat: catalog_store.load_category(cat) for cat in CATEGORIES}
        metas = {cat: catalog_store.load_meta(cat) for cat in CATEGORIES}
        parsed = parse_clipboard_item(text, catalogs, metas)

        entry_by_id = {str(e["id"]): e for cat_list in catalogs.values() for e in cat_list if e.get("id")}
        raw_matches = [entry_by_id[eid] for eid in parsed.get("matched_entry_ids", []) if eid in entry_by_id]
        matched_entries = _enrich_entries(raw_matches, price_cache)

        direct_q = parsed.get("direct_query_global")
        url_global = build_trade_url(direct_q, "global")
        url_cn = build_trade_url(parsed.get("direct_query_cn"), "cn") or (
            matched_entries[0].get("url_cn") if matched_entries else None
        )
        return JSONResponse({
            **parsed, "url_global": url_global, "url_cn": url_cn, "matched_entries": matched_entries,
        })

    async def get_custom(_request: Request) -> JSONResponse:
        return JSONResponse({"items": _enrich_entries(custom_store.list_all(), price_cache)})

    async def post_custom(request: Request) -> JSONResponse:
        try:
            entry_data = dict(await _read_json(request))
            for q_key, u_key in (("query_global", "url_global"), ("query_cn", "url_cn")):
                if not isinstance(entry_data.get(q_key), dict) and isinstance(entry_data.get(u_key), str) and entry_data[u_key].strip():
                    entry_data[q_key] = _decode_trade_url_query(entry_data[u_key])
        except (ValueError, json.JSONDecodeError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

        if not isinstance(entry_data.get("query_global"), dict) and not isinstance(entry_data.get("query_cn"), dict):
            return JSONResponse({"error": "Must provide query_global, url_global, query_cn, or url_cn"}, status_code=400)

        if not entry_data.get("title"):
            entry_data["title"] = str(entry_data.get("name") or entry_data.get("name_cn") or "自定义监控").strip()
        if not entry_data.get("category"):
            entry_data["category"] = "custom"
        if not entry_data.get("subcategory"):
            entry_data["subcategory"] = "Custom"
            entry_data.setdefault("subcategory_zh", "自定义")

        created = custom_store.add(entry_data)
        enriched = _enrich_entries([created], price_cache)[0]
        return JSONResponse(enriched, status_code=201)

    async def delete_custom(request: Request) -> JSONResponse:
        entry_id = request.path_params["entry_id"]
        if not custom_store.delete(entry_id):
            return JSONResponse({"error": f"Custom entry not found: {entry_id}"}, status_code=404)
        return JSONResponse({"deleted": True})

    async def get_regex_presets(request: Request) -> JSONResponse:
        qp = request.query_params
        return JSONResponse(list_presets_payload(mode=qp.get("mode") or "shss", category=qp.get("category")))

    async def get_regex_entry(request: Request) -> JSONResponse:
        entry_id = request.path_params["entry_id"]
        entry = _find_entry_by_id(entry_id)
        if not entry:
            return JSONResponse({"error": f"Entry not found: {entry_id}"}, status_code=404)
        cat = str(entry.get("category") or "").strip().lower()
        metas = {cat: catalog_store.load_meta(cat)} if cat in CATEGORIES else {c: catalog_store.load_meta(c) for c in CATEGORIES}
        res = build_regex_for_entry(entry, mode=request.query_params.get("mode") or "shss", metas=metas)
        return JSONResponse({"entry_id": entry_id, **res})

    async def post_regex_build(request: Request) -> JSONResponse:
        try:
            body = await _read_json(request)
        except (ValueError, json.JSONDecodeError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        source = str(body.get("source") or "").strip().lower()
        mode = str(body.get("mode") or "shss")
        try:
            if source == "builder":
                cat = str(body.get("category") or "").strip().lower()
                if cat not in CATEGORIES:
                    return JSONResponse({"error": f"Invalid builder category: {cat}"}, status_code=400)
                params = body.get("params") if isinstance(body.get("params"), dict) else {}
                return JSONResponse(build_regex_from_builder(cat, params, mode=mode, meta=catalog_store.load_meta(cat)))
            if source == "toolbox":
                return JSONResponse(build_regex_from_toolbox(body))
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        return JSONResponse({"error": f"Invalid or missing source: {source!r}"}, status_code=400)

    async def favicon(_request: Request) -> Response:
        return Response(status_code=204)

    routes = [
        Route("/", endpoint=index, methods=["GET"]),
        Route("/favicon.ico", endpoint=favicon, methods=["GET"]),
        Route("/api/meta", endpoint=get_meta, methods=["GET"]),
        Route("/api/entries", endpoint=get_entries, methods=["GET"]),
        Route("/api/builder-meta/{category:str}", endpoint=get_builder_meta, methods=["GET"]),
        Route("/api/build-link", endpoint=post_build_link, methods=["POST"]),
        Route("/api/price/refresh", endpoint=post_price_refresh, methods=["POST"]),
        Route("/api/parse", endpoint=post_parse, methods=["POST"]),
        Route("/api/custom", endpoint=get_custom, methods=["GET"]),
        Route("/api/custom", endpoint=post_custom, methods=["POST"]),
        Route("/api/custom/{entry_id:str}", endpoint=delete_custom, methods=["DELETE"]),
        Route("/api/regex/presets", endpoint=get_regex_presets, methods=["GET"]),
        Route("/api/regex/entry/{entry_id:path}", endpoint=get_regex_entry, methods=["GET"]),
        Route("/api/regex/build", endpoint=post_regex_build, methods=["POST"]),
        Mount("/static", app=StaticFiles(directory=str(resolved_frontend)), name="static"),
    ]
    return Starlette(routes=routes)


app = create_app()
