"""PoE2 仓库搜索正则核心拼装引擎（单卡 / 构造器 / 工具箱 / 预设）。"""

from __future__ import annotations

import re
from typing import Any

from . import stash_regex_data as _stash_regex_data
from .stash_regex_data import (
    CLIENT_MODES, CLIENT_MODE_LABELS, JEWEL_BASE_TOKENS, REGEX_MAX_LEN,
    TABLET_BASE_TOKENS, WAYSTONE_HEADER_TOKENS, build_min_number_regex,
    normalize_mode, resolve_stat_token,
)
from .stash_regex_presets import TOOLBOX_CHIPS, get_presets, get_toolbox_chips

SHSS_WAYSTONE_STAT_OVERRIDES: dict[str, str] = getattr(
    _stash_regex_data,
    "SHSS_WAYSTONE_STAT_OVERRIDES",
    {
        "explicit.stat_2065500219": "效能",
        "explicit.stat_3793155082": "稀有怪物",
        "explicit.stat_2777224821": "換界石",
        "explicit.stat_57434274": "經驗",
    },
)

_META_RE = re.compile(r'[\s|()\[\]{}.*+?^$\\!]')
_USES_ID = "pseudo.pseudo_number_of_uses_remaining"
_MAP_IIR_ID = "explicit.stat_2306002879"
_BASE_WARN = "物等、孔数或品质条件无法通过 PoE2 仓库正则可靠匹配，已按底材/词缀初筛，请悬停复核"
_CHIP_INDEX = {c["id"]: c for chips in TOOLBOX_CHIPS.values() for c in chips}
_WS_FILTER_KEYS = ("map_magic_monsters", "map_rare_monsters", "map_mon_eff", "map_mon_rarity", "map_iir", "map_packsize", "map_bonus", "map_gold", "map_experience")
_WS_BUILDER_MAP = (("min_eff", "map_magic_monsters"), ("min_mon_rarity", "map_rare_monsters"), ("min_iir", "map_iir"), ("min_packsize", "map_packsize"), ("min_bonus", "map_bonus"), ("min_gold", "map_gold"), ("min_exp", "map_experience"))
_CORRUPTED_TOKENS = {"shss": "已汙染", "cn": "已腐化", "en": "Corrupted"}


def _to_int(val: Any) -> int | None:
    if val is None or val == "" or isinstance(val, bool):
        return None
    try:
        return int(round(float(val)))
    except (TypeError, ValueError):
        return None

def _clean(text: Any) -> str:
    return str(text or "").replace('"', "").strip()

def quote_regex_segment(pattern: str, *, negate: bool = False) -> str:
    """规范化单个 PoE2 仓库正则词段；排除项强制输出 \"!关键词\"（感叹号在引号内）。"""
    clean = _clean(pattern)
    if not clean:
        return ""
    if negate:
        clean = clean.lstrip("!").strip()
        return f'"!{clean}"' if clean else ""
    return f'"{clean}"' if _META_RE.search(clean) else clean


def compose_regex(
    include_patterns: list[str], exclude_patterns: list[str] | None = None, *,
    join_mode: str = "and", mode: str = "shss", summary: str = "", warnings: list[str] | None = None,
) -> dict[str, Any]:
    """将包含/排除词段组合为标准 PoE2 仓库正则响应结构。"""
    m = normalize_mode(mode)
    jm = "or" if (join_mode or "").strip().lower() == "or" else "and"
    inc = list(dict.fromkeys(c for p in include_patterns if (c := _clean(p))))
    exc = list(dict.fromkeys(c for p in (exclude_patterns or []) if (c := _clean(p).lstrip("!").strip())))
    segs = [quote_regex_segment("|".join(inc))] if (jm == "or" and len(inc) > 1) else [s for p in inc if (s := quote_regex_segment(p))]
    segs.extend(s for p in exc if (s := quote_regex_segment(p, negate=True)))
    regex = " ".join(segs)
    length, over_limit = len(regex), len(regex) > REGEX_MAX_LEN
    warns = list(dict.fromkeys(str(w).strip() for w in (warnings or []) if str(w).strip()))
    if over_limit:
        warns.append(f"当前正则共 {length} 字符，超过 PoE2 仓库搜索框建议上限 {REGEX_MAX_LEN} 字符，请适当精简条件")
    return {"mode": m, "regex": regex, "length": length, "max_length": REGEX_MAX_LEN, "over_limit": over_limit, "summary": summary, "warnings": warns}


def list_presets_payload(mode: str = "shss", category: str | None = None) -> dict[str, Any]:
    """构建 GET /api/regex/presets 响应体。"""
    m = normalize_mode(mode)
    return {
        "mode": m, "max_length": REGEX_MAX_LEN,
        "modes": [{"id": mid, "label": CLIENT_MODE_LABELS[mid]} for mid in CLIENT_MODES],
        "presets": get_presets(m, category), "chips": get_toolbox_chips(m),
    }


def _meta_sources(meta_or_metas: dict[str, Any] | None, key: str) -> list[dict[str, Any]]:
    if not isinstance(meta_or_metas, dict):
        return []
    return [meta_or_metas] if isinstance(meta_or_metas.get(key), list) else [v for v in meta_or_metas.values() if isinstance(v, dict)]

def _meta_stat_index(meta_or_metas: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    return {str(st["stat_id"]): st for src in _meta_sources(meta_or_metas, "stats") for st in (src.get("stats") or []) if isinstance(st, dict) and st.get("stat_id")}

def _resolve_base(base_en: str, base_zh: str, mode: str, meta_or_metas: dict[str, Any] | None = None) -> str:
    if base_en in TABLET_BASE_TOKENS:
        return TABLET_BASE_TOKENS[base_en][mode]
    if base_en in JEWEL_BASE_TOKENS:
        return JEWEL_BASE_TOKENS[base_en][mode]
    if mode == "en" or base_zh:
        return (base_en or base_zh) if mode == "en" else base_zh
    low = base_en.lower()
    for src in _meta_sources(meta_or_metas, "bases"):
        for b in src.get("bases") or []:
            if isinstance(b, dict) and any(isinstance(b.get(k), str) and b[k].lower() == low for k in ("en", "type_en", "id", "label_en")):
                return str(b.get("zh") or b.get("label") or b.get("type_zh") or "").strip() or base_en
    return base_en

def _tier_pattern(min_tier: int | None, max_tier: int | None, mode: str) -> str:
    lo = min_tier if (min_tier is not None and min_tier > 0) else None
    hi = max_tier if (max_tier is not None and max_tier > 0) else None
    if lo is None:
        return ""
    num = str(lo) if ((hi is not None and hi == lo) or lo == 16 or (lo == 15 and hi == 15)) else ("1[56]" if (lo == 15 and (hi is None or hi >= 16)) else build_min_number_regex(lo))
    return f"Tier {num}" if mode == "en" else f"{num} 阶"

def _uses_pattern(min_uses: int | None, mode: str) -> str:
    return "" if (min_uses is None or min_uses < 10) else {"shss": "剩餘10次", "cn": "剩余10次", "en": "10 Uses Remaining"}[mode]

def _attach_min(token: str, min_val: int | None, value_mode: str, mode: str) -> str:
    if not token or min_val is None or min_val <= 0 or value_mode == "none" or not (num_re := build_min_number_regex(min_val)):
        return token
    return f"{num_re}%?.*{token}" if (value_mode == "before" and mode in ("shss", "en")) else f"{token}.*{num_re}"

def _resolve_stat(sid: str, mode: str, stat_meta: dict[str, dict[str, Any]], mod_map: dict[str, dict[str, Any]], warnings: list[str], category: str = "") -> str:
    if mode == "shss" and category == "waystone" and sid in SHSS_WAYSTONE_STAT_OVERRIDES:
        return SHSS_WAYSTONE_STAT_OVERRIDES[sid]
    info = mod_map.get(sid) or stat_meta.get(sid) or {}
    tok, fallback = resolve_stat_token(
        sid, mode, label=str(info.get("label") or ""), label_en=str(info.get("label_en") or ""),
        patterns_zh=info.get("patterns_zh") if isinstance(info.get("patterns_zh"), list) else None,
    )
    if fallback and tok:
        warnings.append("部分冷门词缀采用自动降级词根，建议在游戏内快速核对高亮结果")
    return tok


def build_regex_for_entry(entry: dict[str, Any], mode: str = "shss", metas: dict[str, Any] | None = None) -> dict[str, Any]:
    """为 5 类条目（tablet/waystone/base/jewel/custom）生成 PoE2 仓库搜索正则。"""
    m, cat = normalize_mode(mode), str(entry.get("category") or "custom").strip().lower()
    warnings, inc, exc = [], [], []
    stat_meta = _meta_stat_index(metas)
    mod_map = {str(md["stat_id"]): md for md in (entry.get("mods") or []) if isinstance(md, dict) and md.get("stat_id")}
    qg = (entry.get("query_global") or {}).get("query") if isinstance(entry.get("query_global"), dict) else {}
    qc = (entry.get("query_cn") or {}).get("query") if isinstance(entry.get("query_cn"), dict) else {}
    query = qg if isinstance(qg, dict) and qg else (qc if isinstance(qc, dict) else {})
    filters = query.get("filters") if isinstance(query.get("filters"), dict) else {}

    base_en = str(query.get("type") or "").strip() if isinstance(query.get("type"), str) else ""
    base_zh = str(qc.get("type") or "").strip() if isinstance(qc, dict) and isinstance(qc.get("type"), str) else ""
    if not base_zh and cat == "base":
        base_zh = str(entry.get("title") or entry.get("name_cn") or "").strip()
    if (base_en or base_zh) and (bt := _resolve_base(base_en, base_zh, m, metas)):
        inc.append(bt)
    elif cat == "base" and (fb_b := str(entry.get("title_en") if m == "en" else (entry.get("title") or entry.get("name_cn") or "")).strip()):
        inc.append(fb_b)
    elif cat == "jewel" and str(entry.get("subcategory") or "").strip() == "Time-Lost":
        inc.append("Time-Lost" if m == "en" else "失落")

    mf = (filters.get("map_filters") or {}).get("filters") if isinstance(filters.get("map_filters"), dict) else {}
    has_map_iir = False
    if isinstance(mf, dict) and mf:
        tc = mf.get("map_tier") if isinstance(mf.get("map_tier"), dict) else {}
        if tp := _tier_pattern(_to_int(tc.get("min")), _to_int(tc.get("max")), m):
            inc.append(tp)
        for key in _WS_FILTER_KEYS:
            lo = _to_int(mf[key].get("min")) if isinstance(mf.get(key), dict) else None
            if lo is not None and lo > 0:
                has_map_iir = has_map_iir or (key == "map_iir")
                inc.append(_attach_min(WAYSTONE_HEADER_TOKENS[key][m], lo, "after", m))
    misc_f = (filters.get("misc_filters") or {}).get("filters") if isinstance(filters.get("misc_filters"), dict) else {}
    if cat == "waystone" and isinstance(misc_f, dict):
        c_opt = str((misc_f.get("corrupted") or {}).get("option") or "").strip().lower()
        if c_opt == "true":
            inc.append(_CORRUPTED_TOKENS[m])
        elif c_opt == "false":
            exc.append(_CORRUPTED_TOKENS[m])

    tf = (filters.get("type_filters") or {}).get("filters") if isinstance(filters.get("type_filters"), dict) else {}
    ef = (filters.get("equipment_filters") or {}).get("filters") if isinstance(filters.get("equipment_filters"), dict) else {}
    if cat == "base" and ((isinstance(tf, dict) and (tf.get("ilvl") or tf.get("quality"))) or (isinstance(ef, dict) and ef.get("total_augment_sockets"))):
        warnings.append(_BASE_WARN)

    for grp in query.get("stats") if isinstance(query.get("stats"), list) else []:
        if not isinstance(grp, dict):
            continue
        gtype, sfs = str(grp.get("type") or "and").strip().lower(), grp.get("filters") if isinstance(grp.get("filters"), list) else []
        if gtype == "not":
            exc.extend(tok for f in sfs if isinstance(f, dict) and (sid := str(f.get("id") or "").strip()) and (tok := _resolve_stat(sid, m, stat_meta, mod_map, warnings, category=cat)))
        elif gtype == "count":
            toks = [tok for f in sfs if isinstance(f, dict) and (sid := str(f.get("id") or "").strip()) and (tok := _resolve_stat(sid, m, stat_meta, mod_map, warnings, category=cat))]
            if toks:
                inc.append("|".join(dict.fromkeys(toks)))
                warnings.append(f"N选K（{len(toks)}选{_to_int((grp.get('value') or {}).get('min')) or 1}）已转为 OR 初筛，请人工复核命中条数")
        else:
            for f in sfs:
                if not isinstance(f, dict) or not (sid := str(f.get("id") or "").strip()):
                    continue
                if sid == _USES_ID:
                    if up := _uses_pattern(_to_int((f.get("value") or {}).get("min")), m):
                        inc.append(up)
                elif not (has_map_iir and sid == _MAP_IIR_ID) and (tok := _resolve_stat(sid, m, stat_meta, mod_map, warnings, category=cat)):
                    inc.append(tok)

    if not inc and not exc:
        fb = str((entry.get("title_en") or entry.get("name_en") or entry.get("base_type") or entry.get("title") or "") if m == "en" else (entry.get("title") or entry.get("name_cn") or entry.get("name") or entry.get("base_type") or "")).strip()
        if fb:
            inc.append(fb[:24])
            warnings.append("该条目缺少结构化词缀条件，已按标题关键词降级生成")
    return compose_regex(inc, exc, join_mode="and", mode=m, summary=str(entry.get("title") or entry.get("title_en") or entry.get("id") or cat).strip(), warnings=warnings)


def build_regex_from_builder(category: str, params: dict[str, Any], mode: str = "shss", meta: dict[str, Any] | None = None) -> dict[str, Any]:
    """根据自选查价构造器参数同步生成 PoE2 仓库搜索正则。"""
    cat = (category or "").strip().lower()
    if cat not in ("tablet", "waystone", "base", "jewel"):
        raise ValueError(f"Unsupported builder category: {category!r}")
    m, p, stat_meta = normalize_mode(mode), (params if isinstance(params, dict) else {}), _meta_stat_index(meta)
    warnings, inc, exc = [], [], []
    if (base_en := str(p.get("base_en") or p.get("base_type") or "").strip()) and (bt := _resolve_base(base_en, "", m, meta)):
        inc.append(bt)
    if cat == "tablet" and (up := _uses_pattern(_to_int(p.get("uses")), m)):
        inc.append(up)
    elif cat == "waystone":
        if tp := _tier_pattern(_to_int(p.get("min_tier")), _to_int(p.get("max_tier")), m):
            inc.append(tp)
        for pk, hk in _WS_BUILDER_MAP:
            if (lo := _to_int(p.get(pk))) is not None and lo > 0:
                inc.append(_attach_min(WAYSTONE_HEADER_TOKENS[hk][m], lo, "after", m))
        if (_to_int(p.get("delirium_min")) or 0) > 0:
            inc.append(WAYSTONE_HEADER_TOKENS["delirium"][m])
        c_raw = str(p.get("corrupted") or "").strip().lower()
        if c_raw in ("true", "yes", "1"):
            inc.append(_CORRUPTED_TOKENS[m])
        elif c_raw in ("false", "no", "0"):
            exc.append(_CORRUPTED_TOKENS[m])
        exc.extend(tok for sid in (p.get("exclude_stats") or []) if str(sid).strip() and (tok := _resolve_stat(str(sid).strip(), m, stat_meta, {}, warnings, category=cat)))
    elif cat == "base" and any(_to_int(p.get(k)) for k in ("min_ilvl", "min_sockets", "min_quality")):
        warnings.append(_BASE_WARN)

    toks = [tok for st in (p.get("stats") or []) if isinstance(st, dict) and (sid := str(st.get("stat_id") or st.get("id") or "").strip()) and (tok := _resolve_stat(sid, m, stat_meta, {}, warnings, category=cat))]
    if cat == "jewel" and str(p.get("mode") or "and").strip().lower() == "count" and len(toks) > 1:
        inc.append("|".join(dict.fromkeys(toks)))
        warnings.append(f"N选K（{len(toks)}选{max(1, _to_int(p.get('min_count')) or 1)}）已转为 OR 初筛，请人工复核命中条数")
    else:
        inc.extend(toks)
    return compose_regex(inc, exc, join_mode="and", mode=m, summary=f"构造器 · {cat}", warnings=warnings)


def _split_terms(raw: Any) -> list[str]:
    if isinstance(raw, list):
        return [c for x in raw if (c := _clean(x))]
    return [c for t in re.split(r"[\s,，;；]+", raw.strip()) if (c := _clean(t))] if isinstance(raw, str) and raw.strip() else []


def build_regex_from_toolbox(payload: dict[str, Any]) -> dict[str, Any]:
    """根据仓库正则工具箱自定义词片与手填关键词拼装正则。"""
    if not isinstance(payload, dict):
        raise ValueError("Toolbox payload must be a JSON object")
    m = normalize_mode(payload.get("mode"))
    jm = "or" if str(payload.get("join_mode") or "and").strip().lower() == "or" else "and"
    inc, exc = [], []
    for item in payload.get("include_chips") if isinstance(payload.get("include_chips"), list) else []:
        cid = str(item.get("id") if isinstance(item, dict) else item or "").strip()
        if chip := _CHIP_INDEX.get(cid):
            inc.append(_attach_min(chip["tokens"][m], _to_int(item.get("min")) if isinstance(item, dict) else None, chip["value_mode"], m))
    for item in payload.get("exclude_chips") if isinstance(payload.get("exclude_chips"), list) else []:
        cid = str(item.get("id") if isinstance(item, dict) else item or "").strip()
        if chip := _CHIP_INDEX.get(cid):
            exc.append(chip["tokens"][m])
    inc.extend(_split_terms(payload.get("extra_include")))
    exc.extend(_split_terms(payload.get("extra_exclude")))
    return compose_regex(inc, exc, join_mode=jm, mode=m, summary="工具箱自定义组合")


build_entry_regex = build_regex_for_entry
build_builder_regex = build_regex_from_builder
build_toolbox_regex = build_regex_from_toolbox
