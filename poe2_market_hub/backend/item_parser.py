"""Bilingual (English + Simplified Chinese) PoE2 Ctrl+C clipboard item parser."""

from __future__ import annotations

import re
from typing import Any

from .trade_service import DELIRIUM_STAT_ID, TABLET_USES_STAT_ID, build_dynamic_query

TABLET_BASE_ALIASES: list[tuple[str, tuple[str, ...]]] = [
    ("Breach Tablet", ("breach precursor tablet", "breach tablet", "裂隙先驱石板", "裂隙石板")),
    ("Delirium Tablet", ("delirium precursor tablet", "delirium tablet", "惊悸先驱石板", "惊悸迷雾先驱石板", "惊悸迷雾石板", "迷雾先驱石板", "谵妄先驱石板", "惊悸石板", "谵妄石板")),
    ("Expedition Tablet", ("expedition precursor tablet", "expedition tablet", "先祖秘藏先驱石板", "先祖秘藏石板", "探险先驱石板", "远征先驱石板", "远征石板")),
    ("Ritual Tablet", ("ritual precursor tablet", "ritual tablet", "驱灵仪式先驱石板", "驱灵仪式石板", "仪式先驱石板", "仪式石板")),
    ("Overseer Tablet", ("overseer precursor tablet", "overseer tablet", "霸主先驱石板", "霸主石板", "首领先驱石板", "首领石板", "监视者先驱石板", "督军先驱石板", "督军石板")),
    ("Abyss Tablet", ("abyss precursor tablet", "abyss tablet", "深渊先驱石板", "深渊石板")),
    ("Temple Tablet", ("temple precursor tablet", "temple tablet", "神庙先驱石板", "神殿先驱石板", "瓦尔神庙石板", "神庙石板")),
    ("Irradiated Tablet", ("irradiated precursor tablet", "irradiated tablet", "precursor tablet", "能量辐照先驱石板", "能量辐照石板", "辐照先驱石板", "辐照石板", "辐射石板", "先驱石板")),
]

JEWEL_BASE_ALIASES: list[tuple[str, tuple[str, ...]]] = [
    ("Time-Lost Ruby", ("time-lost ruby", "失落红玉", "失落的红玉", "时光流逝红玉")),
    ("Time-Lost Emerald", ("time-lost emerald", "失落翠绿", "失落的翠绿", "时光流逝翠绿")),
    ("Time-Lost Sapphire", ("time-lost sapphire", "失落蓝玉", "失落的蓝玉", "时光流逝蓝玉")),
    ("Time-Lost Diamond", ("time-lost diamond", "失落钻石", "失落的钻石", "时光流逝钻石")),
    ("Ruby", ("ruby", "红玉", "红宝石")),
    ("Emerald", ("emerald", "翠绿", "绿宝石")),
    ("Sapphire", ("sapphire", "蓝玉", "蓝宝石")),
    ("Diamond", ("diamond", "钻石")),
]

_RARITY_MAP = {"normal": "normal", "普通": "normal", "magic": "magic", "魔法": "magic", "rare": "rare", "稀有": "rare", "unique": "unique", "传奇": "unique"}
_SUFFIX_TAG_RE = re.compile(r"\s*\((?:implicit|enchant|fractured|crafted|desecrated|augmented|unscalable|基底|附魔|破裂|工艺)\)\s*$", re.I)
_CJK_RE, _TOKEN_RE = re.compile(r"[\u4e00-\u9fff]"), re.compile(r"\(#\s*-\s*#\)|\+#|#")
_FIELD_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ilvl", re.compile(r"^(?:Item Level|物品等级)\s*:\s*(\d+)", re.I)),
    ("uses", re.compile(r"^(?:(?:Uses Remaining|剩余(?:使用)?次数|使用次数)\s*:\s*(\d+)|(\d+)\s+Uses Remaining)$", re.I)),
    ("tier", re.compile(r"^(?:Waystone Tier|(?:地图|引路石)阶级)\s*:\s*(\d+)", re.I)),
    ("quality", re.compile(r"^(?:Quality|品质)\s*:\s*\+?(\d+)%", re.I)),
    ("iir", re.compile(r"^(?:Item Rarity|物品稀有度)\s*:\s*\+?(\d+)%", re.I)),
    ("packsize", re.compile(r"^(?:Monster Pack Size|怪物群大小)\s*:\s*\+?(\d+)%", re.I)),
    ("bonus", re.compile(r"^(?:Waystone Drop Chance|(?:引路石|地图)掉落几率)\s*:\s*\+?(\d+)%", re.I)),
    ("gold", re.compile(r"^(?:Gold Found|金币掉落)\s*:\s*\+?(\d+)%", re.I)),
    ("exp", re.compile(r"^(?:Experience Gain|经验获取)\s*:\s*\+?(\d+)%", re.I)),
    ("delirium", re.compile(r"(?:Players in Area are\s*(\d+)%\s*Delirious|区域内玩家处于\s*(\d+)%\s*(?:惊悸|迷雾|谵妄))", re.I)),
]


def _norm_line(line: str) -> str:
    return re.sub(r"\s+", " ", _SUFFIX_TAG_RE.sub("", line.strip().translate(str.maketrans("\u3000％＋－–—：", " %+---:")))).strip()


def _to_num(text: str) -> int | float:
    val = float(text)
    return int(val) if val.is_integer() else round(val, 4)


def _strip_quality(name: str) -> str:
    return re.sub(r"^(?:Superior\s+|精良的|精良\s+)", "", name).strip()


def _compile_template(pattern: str, is_zh: bool) -> re.Pattern[str] | None:
    raw = _norm_line(pattern)
    if not raw:
        return None
    if "#" not in raw:
        if any(tok in raw for tok in (r"\d", "(?", ".*", ".+", "[0-9]")):
            try:
                return re.compile(raw, re.I)
            except re.error:
                return None
        if not is_zh and re.search(r"\b(?:an additional|1)\b", raw, re.I):
            raw = re.sub(r"\ban additional\b", "# additional", raw, flags=re.I)
            raw = re.sub(r"\b1\b", "#", raw)
            # Fall through to '#' template compiler, allowing literal 'an' where '#' stands
        else:
            return re.compile(rf"^{re.sub(r'\\ ', r'\\s*' if is_zh else r'\\s+', re.escape(raw))}$", re.I)

    def _lit(seg: str) -> str:
        e = re.sub(r"\\ ", r"\\s*" if is_zh else r"\\s+", re.escape(seg))
        return e if is_zh else re.sub(r"([a-z]{3,})\b", r"\1(?:es|s)?", e, flags=re.I)

    parts, pos = [], 0
    for m in _TOKEN_RE.finditer(raw):
        parts.append(_lit(raw[pos : m.start()]))
        tok = m.group(0)
        parts.append(r"\(?([+-]?\d+(?:\.\d+)?)\s*(?:to|-)\s*([+-]?\d+(?:\.\d+)?)\)?" if tok.startswith("(") else (r"[+-]?(\d+(?:\.\d+)?)" if tok == "+#" else r"(?:an|([+-]?\d+(?:\.\d+)?))"))
        pos = m.end()
    parts.append(_lit(raw[pos:]))
    try:
        return re.compile(rf"^{''.join(parts).replace(r'\%', r'\s*%')}$", re.I)
    except re.error:
        return None


def _collect_mod_defs(meta: dict[str, Any], catalog: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen, defs = set(), []

    def add_item(item: Any, fallback_sid: str = "") -> None:
        if not isinstance(item, dict):
            return
        sid = str(item.get("stat_id") or item.get("id") or fallback_sid).strip()
        if not sid or sid in seen:
            return
        en_pats = [str(item[k]).strip() for k in ("label_en", "pattern_en", "en", "text_en") if isinstance(item.get(k), str) and item[k].strip()]
        en_pats += [str(v).strip() for v in (item.get("patterns_en") or []) if isinstance(v, str) and v.strip()]
        pzh = item.get("patterns_zh")
        zh_pats = [pzh.strip()] if isinstance(pzh, str) and pzh.strip() else [str(x).strip() for x in (pzh or []) if str(x).strip()]
        if not zh_pats:
            zh_pats += [v.strip() for k in ("label", "label_zh", "zh", "cn") if isinstance((v := item.get(k)), str) and v.strip() and _CJK_RE.search(v)]
        if not en_pats and not zh_pats:
            return
        seen.add(sid)
        defs.append({
            "stat_id": sid, "inverse": bool(item.get("inverse", False)),
            "label": str(item.get("label") or item.get("label_zh") or (zh_pats[0] if zh_pats else en_pats[0])),
            "label_en": str(item.get("label_en") or (en_pats[0] if en_pats else "")),
            "en_pats": list(dict.fromkeys(en_pats)), "zh_pats": list(dict.fromkeys(zh_pats)),
        })

    for key in ("mods", "affixes", "stats", "prefixes", "suffixes"):
        raw = meta.get(key) if isinstance(meta, dict) else None
        if isinstance(raw, list):
            for entry in raw:
                add_item(entry)
        elif isinstance(raw, dict):
            for k, entry in raw.items():
                add_item(entry, str(k))
    for entry in catalog or []:
        if isinstance(entry, dict):
            for key in ("mods", "affixes", "required_mods"):
                for m in (entry.get(key) if isinstance(entry.get(key), list) else []):
                    add_item(m)
    return defs


def _match_mods(lines: list[str], mod_defs: list[dict[str, Any]], lang: str) -> list[dict[str, Any]]:
    compiled = []
    for d in mod_defs:
        order = ((d["zh_pats"], True), (d["en_pats"], False)) if lang == "zh" else ((d["en_pats"], False), (d["zh_pats"], True))
        if pats := [rx for plist, is_zh in order for p in plist if (rx := _compile_template(p, is_zh)) is not None]:
            compiled.append((d, pats))
    found, used_ids = [], set()
    for raw in lines:
        norm = _norm_line(raw)
        if not norm or norm.startswith(("{", "----")):
            continue
        for d, pats in compiled:
            if d["stat_id"] in used_ids or not (matched := next((m for rx in pats if (m := rx.search(norm))), None)):
                continue
            nums = [_to_num(g) for g in matched.groups() if g is not None]
            val = nums[0] if len(nums) == 1 else (_to_num(str(sum(nums) / len(nums))) if nums else (1 if re.search(r"\ban\b|一个", norm, re.I) else None))
            inv = bool(d["inverse"])
            if inv and val is not None and val > 0:
                val = -val
            used_ids.add(d["stat_id"])
            found.append({"stat_id": d["stat_id"], "label": d["label"], "label_en": d["label_en"], "value": val, "inverse": inv, "raw_line": raw.strip()})
            break
    return found


def _resolve_alias_base(text: str, table: list[tuple[str, tuple[str, ...]]]) -> str:
    low = text.lower()
    return next((canon for canon, aliases in table if any(a in low for a in aliases)), "")


def _resolve_base_from_catalog(header_base: str, catalog: list[dict[str, Any]]) -> str:
    low, best_en, best_len = _strip_quality(header_base).lower(), "", 0
    for entry in catalog or []:
        if not isinstance(entry, dict):
            continue
        q = (entry.get("query_global") or {}).get("query") or {}
        en_name = str(entry.get("base_type_en") or entry.get("base_type") or q.get("type") or entry.get("title_en") or entry.get("name_en") or "").strip()
        if not en_name:
            continue
        for cand in [en_name] + [str(entry[k]).strip() for k in ("title", "name_cn", "name", "base_type_cn", "base_type") if isinstance(entry.get(k), str) and entry[k].strip()]:
            cl = cand.lower()
            if cl == low:
                return en_name
            if len(cl) >= 2 and cl in low and len(cl) > best_len:
                best_en, best_len = en_name, len(cl)
    return best_en


def _stat_satisfies(mod_map: dict[str, dict[str, Any]], flt: dict[str, Any], uses: int | None, delirium: int | None) -> bool:
    sid = str(flt.get("id") or flt.get("stat_id") or "").strip()
    if not sid:
        return True
    vs = flt.get("value") if isinstance(flt.get("value"), dict) else {}
    lo, hi = vs.get("min", flt.get("min")), vs.get("max", flt.get("max"))
    if sid == TABLET_USES_STAT_ID:
        return True if uses is None else ((lo is None or uses >= lo) and (hi is None or uses <= hi))
    if sid == DELIRIUM_STAT_ID:
        return False if delirium is None else ((lo is None or delirium >= lo) and (hi is None or delirium <= hi))
    if (hit := mod_map.get(sid)) is None:
        return False
    v = hit.get("value")
    if lo is None and hi is None:
        return True
    if v is None or (hi is not None and v > hi):
        return False
    return True if lo is None else ((abs(v) >= lo) if (hit.get("inverse") and v < 0 and lo > 0) else (v >= lo))


def _check_stat_groups(groups: list[dict[str, Any]], mod_map: dict[str, dict[str, Any]], uses: int | None, delirium: int | None) -> bool:
    for grp in groups:
        if not isinstance(grp, dict) or not (flts := [f for f in (grp.get("filters") or []) if isinstance(f, dict) and not f.get("disabled")]):
            continue
        gtype = str(grp.get("type") or "and").lower()
        if gtype == "and" and not all(_stat_satisfies(mod_map, f, uses, delirium) for f in flts):
            return False
        if gtype == "not" and any(str(f.get("id") or "") in mod_map for f in flts):
            return False
        if gtype == "count" and sum(1 for f in flts if _stat_satisfies(mod_map, f, uses, delirium)) < int((grp.get("value") or {}).get("min") or 1):
            return False
    return True


def _match_catalog_entries(
    category: str, catalog: list[dict[str, Any]], *, base_en: str, base_raw: str, rarity: str,
    ilvl: int | None, uses: int | None, sockets: int | None, map_tier: int | None,
    map_stats: dict[str, Any], detected_mods: list[dict[str, Any]],
) -> list[str]:
    mod_map = {m["stat_id"]: m for m in detected_mods if m.get("stat_id")}
    matched, delirium = [], map_stats.get("delirium")
    for entry in catalog or []:
        if not isinstance(entry, dict) or not entry.get("id"):
            continue
        q = (entry.get("query_global") or {}).get("query") or {}
        flts = q.get("filters") or {}
        tf, mf = (flts.get("type_filters") or {}).get("filters") or {}, (flts.get("map_filters") or {}).get("filters") or {}
        ef, misc = (flts.get("equipment_filters") or {}).get("filters") or {}, (flts.get("misc_filters") or {}).get("filters") or {}
        req_type = str(entry.get("base_type_en") or q.get("type") or "").strip()

        if category in ("tablet", "jewel"):
            if req_type and (not base_en or req_type.lower() != base_en.lower()):
                continue
            groups = q.get("stats") if isinstance(q.get("stats"), list) else ([{"type": "and", "filters": entry["mods"]}] if isinstance(entry.get("mods"), list) else [])
            has_stat = any(str(f.get("id") or f.get("stat_id") or "") != TABLET_USES_STAT_ID for g in groups for f in (g.get("filters") or []) if isinstance(f, dict))
            if (has_stat or req_type) and _check_stat_groups(groups, mod_map, uses, delirium):
                matched.append(str(entry["id"]))
        elif category == "waystone":
            checks = ((map_tier, mf.get("map_tier")), (map_stats.get("iir"), mf.get("map_iir")), (map_stats.get("packsize"), mf.get("map_packsize")),
                      (map_stats.get("bonus"), mf.get("map_bonus")), (map_stats.get("gold"), mf.get("map_gold")), (map_stats.get("exp"), mf.get("map_experience")))
            if any(isinstance(r, dict) and ((r.get("min") is not None and (v is None or v < r["min"])) or (r.get("max") is not None and (v is None or v > r["max"]))) for v, r in checks):
                continue
            corr_opt = (misc.get("corrupted") or {}).get("option")
            if (corr_opt == "true" and not map_stats.get("corrupted")) or (corr_opt == "false" and map_stats.get("corrupted")):
                continue
            if _check_stat_groups(q.get("stats") if isinstance(q.get("stats"), list) else [], mod_map, uses, delirium):
                matched.append(str(entry["id"]))
        elif category == "base":
            eb, ecn = req_type or str(entry.get("base_type") or entry.get("title_en") or entry.get("name_en") or "").strip(), str(entry.get("title") or entry.get("name_cn") or entry.get("name") or "").strip()
            if not ((eb and base_en and eb.lower() == base_en.lower()) or (eb and eb.lower() in base_raw.lower()) or (ecn and ecn.lower() in base_raw.lower())):
                continue
            req_rar = str((tf.get("rarity") or {}).get("option") or entry.get("rarity") or "").lower()
            if (req_rar == "normal" and rarity != "normal") or (req_rar == "magic" and rarity != "magic") or (req_rar == "nonunique" and rarity == "unique"):
                continue
            sock_flt = ef.get("total_augment_sockets") or ef.get("rune_sockets") or {}
            min_ilvl, min_sock = (tf.get("ilvl") or {}).get("min", entry.get("min_ilvl")), sock_flt.get("min", entry.get("min_sockets"))
            if (min_ilvl is not None and (ilvl is None or ilvl < min_ilvl)) or (min_sock is not None and (sockets is None or sockets < min_sock)):
                continue
            matched.append(str(entry["id"]))
    return matched


def parse_clipboard_item(text: str, catalogs: dict[str, list[dict[str, Any]]], metas: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Parse an English or Simplified Chinese PoE2 Ctrl+C item string."""
    catalogs, metas, warnings = catalogs or {}, metas or {}, []
    raw_text = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw_text:
        return {"detected_category": "unknown", "language": "en", "item_name": "", "base_type": "", "base_type_en": "", "rarity": "unknown", "ilvl": None, "uses_remaining": None, "sockets": None, "map_tier": None, "map_stats": {"iir": None, "packsize": None, "bonus": None, "corrupted": False}, "detected_mods": [], "matched_entry_ids": [], "direct_query_global": None, "warnings": ["剪贴板文本为空"]}

    language = "zh" if (re.search(r"(?:物品类别|稀有度|物品等级|剩余(?:使用)?次数|地图阶级|引路石|石板|插槽)", raw_text) or _CJK_RE.search(raw_text[:120])) else "en"
    sections = [[ln.strip() for ln in sec.splitlines() if ln.strip()] for sec in re.split(r"-{4,}", raw_text) if sec.strip()]
    item_class, rarity, name_lines = "", "unknown", []
    for ln in (sections[0] if sections else []):
        norm = _norm_line(ln)
        if m := re.match(r"^(?:Item Class|物品类别)\s*:\s*(.+)$", norm, re.I):
            item_class = m.group(1).strip()
        elif m := re.match(r"^(?:Rarity|稀有度)\s*:\s*(.+)$", norm, re.I):
            rarity = _RARITY_MAP.get(m.group(1).strip().lower(), "unknown")
        else:
            name_lines.append(ln.strip())

    item_name = name_lines[0] if name_lines else ""
    base_clean = _strip_quality(name_lines[1] if len(name_lines) >= 2 else item_name)
    parsed_nums: dict[str, int] = {}
    sockets, corrupted, mod_candidates = None, False, []
    for sec_idx, sec in enumerate(sections):
        for ln in sec:
            norm = _norm_line(ln)
            if m := re.match(r"^(?:Sockets|插槽)\s*:\s*(.+)$", norm, re.I):
                toks = re.findall(r"[SRGBWA洞]", m.group(1), re.I)
                sockets = len(toks) if toks else None
            elif norm.lower() in ("corrupted", "已腐化"):
                corrupted = True
            elif hit := next(((k, m) for k, rx in _FIELD_PATTERNS if (m := rx.search(norm))), None):
                parsed_nums[hit[0]] = int(next(g for g in hit[1].groups() if g is not None))
            elif sec_idx > 0:
                mod_candidates.append(ln)

    ilvl, uses_remaining, map_tier, quality = parsed_nums.get("ilvl"), parsed_nums.get("uses"), parsed_nums.get("tier"), parsed_nums.get("quality")
    map_stats: dict[str, Any] = {"iir": parsed_nums.get("iir"), "packsize": parsed_nums.get("packsize"), "bonus": parsed_nums.get("bonus"), "corrupted": corrupted, **{k: parsed_nums[k] for k in ("gold", "exp", "delirium") if k in parsed_nums}}
    header_blob = f"{item_class} {item_name} {base_clean}".lower()
    if map_tier is None and (m := re.search(r"(?:tier|阶级)\s*(\d+)", f"{item_name} {base_clean}", re.I)):
        map_tier = int(m.group(1))
    tablet_en, jewel_en = _resolve_alias_base(header_blob, TABLET_BASE_ALIASES), _resolve_alias_base(header_blob, JEWEL_BASE_ALIASES)
    if tablet_en or "tablet" in header_blob or "石板" in header_blob or uses_remaining is not None:
        category, base_type_en = "tablet", tablet_en or "Irradiated Tablet"
    elif map_tier is not None or "waystone" in header_blob or "引路石" in header_blob:
        category, base_type_en = "waystone", f"Waystone (Tier {map_tier})" if map_tier else "Waystone"
    elif jewel_en or "jewel" in header_blob or "珠宝" in header_blob:
        category, base_type_en = "jewel", jewel_en
    elif rarity in ("normal", "magic") or _resolve_base_from_catalog(base_clean, catalogs.get("base", [])):
        category = "base"
        base_type_en = _resolve_base_from_catalog(base_clean, catalogs.get("base", [])) or ("" if _CJK_RE.search(base_clean) else base_clean)
    else:
        category, base_type_en = "unknown", ("" if _CJK_RE.search(base_clean) else base_clean)
        warnings.append("未能识别物品品类（支持石板 / 异界地图 / 珠宝 / 普通或魔法底材）")

    mod_defs = _collect_mod_defs(metas.get(category, {}), catalogs.get(category, [])) if category != "unknown" else []
    detected_mods = _match_mods(mod_candidates, mod_defs, language) if mod_defs else []
    matched_ids = _match_catalog_entries(category, catalogs.get(category, []), base_en=base_type_en, base_raw=base_clean, rarity=rarity, ilvl=ilvl, uses=uses_remaining, sockets=sockets, map_tier=map_tier, map_stats=map_stats, detected_mods=detected_mods) if category != "unknown" else []
    stat_params = [{"stat_id": m["stat_id"], **({"max": m["value"]} if (m["inverse"] and m["value"] is not None and m["value"] < 0) else ({"min": m["value"]} if m["value"] is not None else {}))} for m in detected_mods]
    query_args = {
        "tablet": {"base_en": base_type_en, "uses": uses_remaining, "stats": stat_params},
        "waystone": {"min_tier": map_tier, "min_iir": map_stats.get("iir"), "min_packsize": map_stats.get("packsize"), "min_bonus": map_stats.get("bonus"), "min_gold": map_stats.get("gold"), "min_exp": map_stats.get("exp"), "delirium_min": map_stats.get("delirium"), "corrupted": "yes" if corrupted else "any", "stats": stat_params},
        "jewel": {"base_type": base_type_en, "stats": stat_params, "mode": "and"},
        "base": {"base_type": base_type_en or base_clean, "rarity": rarity if rarity in ("normal", "magic") else "nonunique", "min_ilvl": ilvl, "min_sockets": sockets, "min_quality": quality, "corrupted": "yes" if corrupted else "any", "stats": stat_params},
    }
    direct_query = build_dynamic_query(category, query_args[category]) if category in query_args else None
    return {"detected_category": category, "language": language, "item_name": item_name, "base_type": base_clean, "base_type_en": base_type_en, "rarity": rarity, "ilvl": ilvl, "uses_remaining": uses_remaining, "sockets": sockets, "map_tier": map_tier, "map_stats": map_stats, "detected_mods": detected_mods, "matched_entry_ids": matched_ids, "direct_query_global": direct_query, "warnings": warnings}
