"""Lossless HTML catalog importer for PoE2 tablets and equipment bases."""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from .models import DATA_DIR, HUB_ROOT

SOURCE_DIR = HUB_ROOT.parent / "流放之路2"
DEFAULT_TABLETS_HTML = SOURCE_DIR / "1.0 石板高价值词缀与组合查询12-22.html"
DEFAULT_BASES_HTML = SOURCE_DIR / "1.0 装备底材价格文档-12月20日.html"

_COUNT_TAGS = {1: "单词缀", 2: "双词缀", 3: "三词缀"}
_SECTION_META = {"white": ("normal", "普通白装"), "blue": ("magic", "魔法底材")}
_TABLET_SYNONYMS = {
    "r": "稀有怪 黄怪 金怪", "e": "怪效 效率", "u": "重投 重掷 刷新 重置次数", "t": "预兆几率",
    "m": "怪物稀有", "i": "掉宝 物品稀有", "a": "金怪 黄怪", "A": "金怪 黄怪",
    "I": "额外词缀 随机词缀", "p": "群规模 群落 密度", "Y": "小精灵 白魂", "K": "小精灵 白魂",
    "L": "炸坟日志", "j": "镜子碎片", "F": "镜子数量", "C": "晶体", "G": "迷雾密度",
    "U": "重置减耗 重置省贡品", "h": "延时减耗 延时省贡品 延迟", "V": "维金 文物 残片 溢出",
    "O": "多一词 符文词缀", "W": "拟像 裂片 堆叠", "q": "4深渊 四深渊",
}

_SECTION_RE = re.compile(r'<section[^>]*id="(white|blue)"[^>]*>(.*?)</section>', re.S)
_ARTICLE_RE = re.compile(r'<article\s+id="([^"]+)"\s+data-q="([^"]*)"[^>]*>(.*?)</article>', re.S)
_H2_RE = re.compile(r"<h2>(.*?)</h2>", re.S)
_ALT_RE = re.compile(r'<img[^>]*alt="([^"]*)"', re.S)
_COND_RE = re.compile(r'<div\s+class="cond">(.*?)</div>', re.S)
_LINK_RE = re.compile(r'<a[^>]*href="([^"]*)"[^>]*><span>([^<]*)</span><b>([^<]*)</b></a>', re.S)
_PRICE_RE = re.compile(r"^(\d+(?:\.\d+)?)\s*([DCE])$", re.I)


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _build_tablet_query(row: dict[str, Any], names: list[str], eng: list[str], is_global: bool) -> dict[str, Any]:
    b = int(row.get("b") or 0)
    uses_filter = {"id": "pseudo.pseudo_number_of_uses_remaining", "value": {"min": 10, "max": 10}}
    query: dict[str, Any] = {
        "status": {"option": "securable"},
        "stats": [{"type": "and", "filters": [uses_filter, *row.get("q", [])]}],
        "filters": {
            "type_filters": {"filters": {"category": {"option": "map.tablet"}, "rarity": {"option": "nonunique"}}},
            "trade_filters": {"filters": {"collapse": {"option": "true"}, "indexed": {"option": "12hours"}}},
        },
    }
    if b > 0:
        query["type"] = f"{eng[b]} Tablet" if is_global else f"{names[b]}石板"
    return {"query": query, "sort": {"price": "asc"}}


def _parse_tablet_snapshot(snap: dict[str, Any] | None, date: str = "2026-12-22") -> dict[str, Any]:
    p = snap if isinstance(snap, dict) else {}
    raw_v = p.get("v")
    return {
        "low": str(p.get("low") or p.get("ask") or ""),
        "mid": str(p.get("mid") or ""),
        "value_c": round(float(raw_v), 4) if raw_v is not None else -1.0,
        "count": int(p.get("n") or 0),
        "date": date,
    }


def import_tablets(html_path: Path = DEFAULT_TABLETS_HTML, data_dir: Path = DATA_DIR) -> tuple[int, dict[str, Any]]:
    """Parse tablet catalog and stat metadata from the source HTML into JSON files."""
    text = Path(html_path).read_text(encoding="utf-8")
    m = re.search(r"const\s+db\s*=\s*(\{.*?\});", text, re.S)
    if not m:
        raise ValueError(f"Could not locate `const db = {{...}};` in {html_path}")
    db = json.loads(m.group(1))
    ids, names, eng = db["ids"], db["names"], db["eng"]
    labels, en_map, pat_map, pool = db["labels"], db["en"], db["pat"], db["pool"]
    inverse = set(db.get("inverse", ""))

    entries: list[dict[str, Any]] = []
    for row in db["rows"]:
        b = int(row.get("b") or 0)
        sub_en = eng[b] if b < len(eng) else ""
        sub_zh = names[b] if b < len(names) else ""
        title = f"{sub_zh}石板" if sub_zh else "通用石板词缀"
        title_en = f"{sub_en} Tablet" if sub_en else "Precursor Tablet"
        mods: list[dict[str, Any]] = []
        search_parts = [row["id"], title, title_en, sub_en, sub_zh]

        for f_item, q_item in zip(row.get("f", []), row.get("q", [])):
            k, _, display = f_item[0], f_item[1], str(f_item[2])
            q_val = q_item.get("value") or {}
            lbl, lbl_en = labels.get(k, ""), en_map.get(k, "")
            mods.append({
                "key": k, "label": lbl, "label_en": lbl_en,
                "stat_id": str(q_item.get("id") or f"explicit.stat_{ids[k]}"),
                "display": display, "min": q_val.get("min"), "max": q_val.get("max"),
            })
            search_parts.extend([lbl, lbl_en, display, _TABLET_SYNONYMS.get(k, "")])

        count_tag = _COUNT_TAGS.get(len(mods), f"{len(mods)}词缀")
        tags = [t for t in (count_tag, sub_zh) if t]
        search_parts.extend(tags)
        prices = row.get("p") or []
        entries.append({
            "id": f"tablet:{row['id']}", "category": "tablet",
            "subcategory": sub_en, "subcategory_zh": sub_zh,
            "title": title, "title_en": title_en,
            "subtitle": f"{count_tag} · 剩余 10 次", "tags": tags,
            "search_text": " ".join(p.strip() for p in search_parts if p and p.strip()).lower(),
            "mods": mods,
            "query_global": _build_tablet_query(row, names, eng, is_global=True),
            "query_cn": _build_tablet_query(row, names, eng, is_global=False),
            "snapshot_global": _parse_tablet_snapshot(prices[1] if len(prices) > 1 else None),
            "snapshot_cn": _parse_tablet_snapshot(prices[0] if len(prices) > 0 else None),
            "is_custom": False,
        })

    meta = {
        "bases": [
            {"index": i, "zh": names[i], "en": eng[i], "type_en": f"{eng[i]} Tablet", "type_zh": f"{names[i]}石板"}
            for i in range(1, min(len(names), len(eng)))
        ],
        "stats": [
            {
                "key": k, "stat_id": f"explicit.stat_{stat_num}",
                "label": labels.get(k, ""), "label_en": en_map.get(k, ""),
                "patterns_zh": [p.replace("@", "#") for p in pat_map.get(k, [])],
                "side": pool[k][0], "group": pool[k][1],
                "min": pool[k][2], "max": pool[k][3], "inverse": k in inverse,
            }
            for k, stat_num in ids.items()
        ],
        "common_order": list(db.get("order", "")),
        "base_orders": {eng[i]: list(db["orders"][i]) for i in range(1, min(len(eng), len(db.get("orders", []))))},
    }
    _write_json(data_dir / "catalog_tablets.json", entries)
    _write_json(data_dir / "meta_tablets.json", meta)
    return len(entries), meta


def _estimate_chaos(price_text: str) -> float:
    m = _PRICE_RE.match(price_text.strip())
    if not m:
        return -1.0
    val, unit = float(m.group(1)), m.group(2).upper()
    if unit == "D":
        return round(val * 25.0, 2)
    return round(val, 2) if unit == "C" else round(val / 14.0, 2)


def _decode_trade_query(href: str) -> dict[str, Any]:
    m = re.search(r"[?&]q=([^&#]+)", href)
    if not m:
        raise ValueError(f"Missing ?q= parameter in trade URL: {href}")
    payload = json.loads(unquote(m.group(1)))
    if not isinstance(payload, dict) or "query" not in payload:
        raise ValueError(f"Invalid trade query JSON in URL: {href}")
    payload.setdefault("sort", {"price": "asc"})
    return payload


def import_bases(html_path: Path = DEFAULT_BASES_HTML, data_dir: Path = DATA_DIR) -> tuple[int, dict[str, Any]]:
    """Parse equipment base catalog and presets from the source HTML into JSON files."""
    text = Path(html_path).read_text(encoding="utf-8")
    entries: list[dict[str, Any]] = []
    base_pairs: dict[tuple[str, str], dict[str, str]] = {}
    ilvl_seen: dict[str, dict[str, Any]] = {}
    socket_seen: dict[str, dict[str, Any]] = {}

    for sec_id, sec_body in _SECTION_RE.findall(text):
        sub_en, sub_zh = _SECTION_META[sec_id]
        for aid, raw_dq, body in _ARTICLE_RE.findall(sec_body):
            title = html.unescape(_H2_RE.search(body).group(1)).strip()
            alt_m, cond_m = _ALT_RE.search(body), _COND_RE.search(body)
            title_en = html.unescape(alt_m.group(1)).strip() if alt_m else ""
            subtitle = html.unescape(cond_m.group(1)).strip() if cond_m else ""
            data_q = html.unescape(raw_dq).strip()

            cn_query: dict[str, Any] = {}
            gl_query: dict[str, Any] = {}
            cn_price, gl_price = "", ""
            for href, srv, ptxt in _LINK_RE.findall(body):
                decoded = _decode_trade_query(html.unescape(href))
                p_clean = html.unescape(ptxt).strip()
                if srv.strip() == "国服":
                    cn_query, cn_price = decoded, p_clean
                else:
                    gl_query, gl_price = decoded, p_clean

            q_gl, q_cn = gl_query.get("query", {}), cn_query.get("query", {})
            type_zh, type_en = str(q_cn.get("type") or "").strip(), str(q_gl.get("type") or "").strip()
            if type_zh and type_en:
                base_pairs[(type_zh, type_en)] = {"zh": type_zh, "en": type_en}

            tf = q_gl.get("filters", {}).get("type_filters", {}).get("filters", {})
            ef = q_gl.get("filters", {}).get("equipment_filters", {}).get("filters", {})
            if isinstance(tf.get("ilvl"), dict):
                ilvl_obj = tf["ilvl"]
                lo, hi = ilvl_obj.get("min"), ilvl_obj.get("max")
                lbl = f"物等 {lo}–{hi}" if lo is not None and hi is not None else f"物等 {lo}+"
                ilvl_seen[lbl] = {"label": lbl, **ilvl_obj}
            if isinstance(ef.get("total_augment_sockets"), dict):
                sock_obj = ef["total_augment_sockets"]
                lbl = f"{sock_obj.get('min')} 孔"
                socket_seen[lbl] = {"label": lbl, **sock_obj}

            stat_filters = ((q_gl.get("stats") or [{}])[0]).get("filters") or []
            cond_parts = [p.strip() for p in subtitle.split("·") if p.strip()]
            mods: list[dict[str, Any]] = []
            if sub_en == "magic" and stat_filters:
                for idx_m, sf in enumerate(stat_filters):
                    disp = cond_parts[idx_m] if idx_m < len(cond_parts) else subtitle
                    sval = sf.get("value") or {}
                    mods.append({
                        "key": "", "label": disp, "label_en": "",
                        "stat_id": str(sf.get("id") or ""), "display": disp,
                        "min": sval.get("min"), "max": sval.get("max"),
                    })

            entries.append({
                "id": f"base:{aid}", "category": "base",
                "subcategory": sub_en, "subcategory_zh": sub_zh,
                "title": title, "title_en": title_en, "subtitle": subtitle,
                "tags": [sub_zh, *cond_parts],
                "search_text": f"{data_q} {title_en} {title}".strip().lower(),
                "mods": mods, "query_global": gl_query, "query_cn": cn_query,
                "snapshot_global": {"low": gl_price, "mid": "", "value_c": _estimate_chaos(gl_price), "count": 0, "date": "2026-12-20"},
                "snapshot_cn": {"low": cn_price, "mid": "", "value_c": _estimate_chaos(cn_price), "count": 0, "date": "2026-12-20"},
                "is_custom": False,
            })

    meta = {
        "bases": sorted(base_pairs.values(), key=lambda x: x["en"]),
        "rarities": [{"value": "normal", "label": "普通白装"}, {"value": "magic", "label": "魔法底材"}],
        "ilvl_presets": sorted(ilvl_seen.values(), key=lambda x: (x.get("min", 0), x.get("max", 999))),
        "socket_presets": sorted(socket_seen.values(), key=lambda x: x.get("min", 0)),
    }
    _write_json(data_dir / "catalog_bases.json", entries)
    _write_json(data_dir / "meta_bases.json", meta)
    return len(entries), meta


def run_all_imports(data_dir: Path = DATA_DIR) -> dict[str, Any]:
    """Run all lossless HTML importers and optional curated generators."""
    t_count, t_meta = import_tablets(DEFAULT_TABLETS_HTML, data_dir)
    b_count, b_meta = import_bases(DEFAULT_BASES_HTML, data_dir)
    summary: dict[str, Any] = {
        "tablets": {"count": t_count, "stats": len(t_meta["stats"]), "bases": len(t_meta["bases"])},
        "bases": {"count": b_count, "unique_bases": len(b_meta["bases"])},
    }
    try:
        from . import curated_waystones_jewels
        if hasattr(curated_waystones_jewels, "generate_waystones_and_jewels"):
            summary["waystones_jewels"] = curated_waystones_jewels.generate_waystones_and_jewels(data_dir)
    except ImportError:
        summary["waystones_jewels"] = "skipped (module not present)"
    return summary


if __name__ == "__main__":
    print(json.dumps(run_all_imports(), ensure_ascii=False, indent=2))
