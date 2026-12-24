#!/usr/bin/env python3
"""PoE2 自动天赋树加点 / 洗点优化器（单会话零漂移 PoB2 实算）。

用法:
  python tools/tree_optimizer.py <build> [--mode both|add|drop] [--top 8] [--swap-count 3] [--render out.png] [--json]
"""

from __future__ import annotations

import argparse, json, subprocess, sys, tempfile, time
import xml.etree.ElementTree as ET
from collections import deque
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from pob_cli import POB_DIR, HeadlessPoB, load_xml  # noqa: E402

SNAP_KEYS = ("dps", "ehp", "life", "armour", "es", "ms", "str", "dex", "int", "req_str", "req_dex", "req_int", "fire", "cold", "lightning", "chaos")

LUA_TREE_OPT = r"""
local dkjson = require("dkjson")
local function _num(v) return (type(v) == "number" and v == v and v ~= math.huge and v ~= -math.huge) and v or 0 end
local function _snap(out)
    out = out or {}
    local msMod = out.EffectiveMovementSpeedMod or out.MovementSpeedMod
    local ms = (type(msMod) == "number" and msMod == msMod) and ((msMod - 1) * 100) or 0
    return {
        dps = _num(out.CombinedDPS or out.TotalDPS), ehp = _num(out.TotalEHP),
        life = _num(out.Life), armour = _num(out.Armour), es = _num(out.EnergyShield), ms = ms,
        str = _num(out.Str), dex = _num(out.Dex), int = _num(out.Int),
        req_str = _num(out.ReqStr), req_dex = _num(out.ReqDex), req_int = _num(out.ReqInt),
        fire = _num(out.FireResist), cold = _num(out.ColdResist),
        lightning = _num(out.LightningResist), chaos = _num(out.ChaosResist),
    }
end
function __optTree__(payloadJson)
    local req = dkjson.decode(payloadJson) or {}
    local spec = build and build.spec
    if not spec or not spec.allocNodes or not spec.nodes then return { error = "无法读取 build.spec 天赋树状态" } end
    local base, addOut, dropOut = _snap(__recalc__()), {}, {}
    for _, nid in ipairs(req.add or {}) do
        local id = tonumber(nid); local node = spec.nodes[id]
        if node and not spec.allocNodes[id] then
            spec.allocNodes[id] = node
            local ok, res = pcall(__recalc__)
            spec.allocNodes[id] = nil
            addOut[tostring(id)] = ok and _snap(res) or nil
        end
    end
    for _, nid in ipairs(req.drop or {}) do
        local id = tonumber(nid); local orig = spec.allocNodes[id]
        if orig then
            spec.allocNodes[id] = nil
            local ok, res = pcall(__recalc__)
            spec.allocNodes[id] = orig
            dropOut[tostring(id)] = ok and _snap(res) or nil
        end
    end
    return { base = base, after = _snap(__recalc__()), add = addOut, drop = dropOut }
end
"""


def _parse_id_set(raw: str | None) -> set[int]:
    return {int(x) for x in raw.split(",") if x.strip().isdigit()} if raw else set()


def _pct(delta: float, base: float) -> float:
    return round((delta / base) * 100.0, 3) if base > 1e-9 else 0.0


def parse_tree_spec(xml_text: str) -> dict[str, Any]:
    root = ET.fromstring(xml_text)
    tree_el = root.find("Tree")
    specs = tree_el.findall("Spec") if tree_el is not None else []
    if not specs:
        raise ValueError("XML 中缺少 <Tree><Spec> 节点")
    idx = max(0, min(int(tree_el.attrib.get("activeSpec", "1")) - 1, len(specs) - 1))
    spec = specs[idx]
    nodes = _parse_id_set(spec.attrib.get("nodes"))
    ws = {k: _parse_id_set((spec.find(k).attrib.get("nodes") if spec.find(k) is not None else "")) for k in ("WeaponSet1", "WeaponSet2", "WeaponSet3")}
    socketed = {int(s.attrib["nodeId"]) for s in spec.findall("./Sockets/Socket") if s.attrib.get("nodeId", "").isdigit() and s.attrib.get("itemId", "0") not in ("", "0")}
    common = nodes - ws["WeaponSet1"] - ws["WeaponSet2"] - ws["WeaponSet3"]
    return {
        "tree_version": spec.attrib.get("treeVersion") or "1_0", "class_id": int(spec.attrib.get("classId") or "0"),
        "active_spec_idx": idx, "nodes": nodes, "common": common, "socketed": socketed,
        "ws1": ws["WeaponSet1"], "ws2": ws["WeaponSet2"], "ws3": ws["WeaponSet3"], "active": common | ws["WeaponSet1"],
    }


def load_tree_graph(tree_version: str, class_id: int) -> tuple[dict[int, dict[str, Any]], dict[int, set[int]], int | None]:
    path = POB_DIR / "TreeData" / tree_version / "tree.json"
    if not path.is_file():
        raise FileNotFoundError(f"未找到天赋树数据文件: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    nodes: dict[int, dict[str, Any]] = {}
    adj: dict[int, set[int]] = {}
    classes = data.get("classes") or []
    class_name = classes[class_id].get("name") if 0 <= class_id < len(classes) else None
    root_start: int | None = None
    for k, n in (data.get("nodes") or {}).items():
        if not k.isdigit(): continue
        nid = int(k); nodes[nid] = n; adj.setdefault(nid, set())
        if class_name and class_name in (n.get("classesStart") or []): root_start = nid
        for conn in n.get("connections") or []:
            cid = conn.get("id") if isinstance(conn, dict) else conn
            if isinstance(cid, int): adj[nid].add(cid); adj.setdefault(cid, set()).add(nid)
    return nodes, adj, root_start


def _is_skippable(n: dict[str, Any]) -> bool:
    return bool(n.get("isOnlyImage") or n.get("classesStart") or n.get("isAscendancyStart") or n.get("ascendancyName") or n.get("isMultipleChoiceOption") or not n.get("name"))


def _node_kind(n: dict[str, Any]) -> str:
    return "基石" if n.get("isKeystone") else "珠宝孔" if n.get("isJewelSocket") else "核心大点" if n.get("isNotable") else "小点"


def _bfs_reach(start: int, allowed: set[int], adj: dict[int, set[int]]) -> set[int]:
    if start not in allowed: return set()
    seen, q = {start}, deque([start])
    while q:
        cur = q.popleft()
        for nb in adj.get(cur, ()):
            if nb in allowed and nb not in seen: seen.add(nb); q.append(nb)
    return seen


def find_candidates(spec_info: dict[str, Any], nodes: dict[int, dict[str, Any]], adj: dict[int, set[int]], root_start: int | None) -> tuple[dict[int, str], dict[int, str]]:
    active, common, all_alloc = spec_info["active"], spec_info["common"], spec_info["nodes"]
    starts = {root_start} if root_start is not None else set()
    add_cands: dict[int, str] = {}
    for u in active | starts:
        un = nodes.get(u) or {}
        if un.get("ascendancyName") or un.get("isAscendancyStart"): continue
        for nb in adj.get(u, ()):
            if nb in all_alloc or nb in starts: continue
            n = nodes.get(nb)
            if not n or _is_skippable(n): continue
            src = "COMMON" if (u in common or u in starts) else "WS1"
            if add_cands.get(nb) != "COMMON": add_cands[nb] = src

    drop_cands: dict[int, str] = {}
    if root_start is not None:
        main_pool = {u for u in (active | starts) if not (nodes.get(u, {}).get("ascendancyName") or nodes.get(u, {}).get("isAscendancyStart"))}
        base_reach = _bfs_reach(root_start, main_pool, adj)
        for u in sorted(base_reach - starts):
            n = nodes.get(u)
            if not n or _is_skippable(n) or n.get("isJewelSocket") or n.get("isKeystone") or u in spec_info["socketed"]:
                continue
            if len(_bfs_reach(root_start, base_reach - {u}, adj)) == len(base_reach) - 1:
                drop_cands[u] = "COMMON" if u in common else "WS1"
    return add_cands, drop_cands


def _check_redlines(snap: dict[str, float], min_res: int = 75) -> list[str]:
    issues = [f"{lbl}不足({int(snap[k])}<{int(snap[rk])})" for k, rk, lbl in (("str", "req_str", "力量"), ("dex", "req_dex", "敏捷"), ("int", "req_int", "智慧")) if snap[k] < snap[rk]]
    issues += [f"{lbl}不足({int(round(snap[k]))}%<{min_res}%)" for k, lbl in (("fire", "火抗"), ("cold", "冰抗"), ("lightning", "电抗")) if snap[k] < min_res]
    return issues


def _pack_record(nid: int, src: str, n: dict[str, Any], base: dict[str, float], snap: dict[str, float]) -> dict[str, Any]:
    dps_d, ehp_d = snap["dps"] - base["dps"], snap["ehp"] - base["ehp"]
    issues = _check_redlines(snap)
    return {
        "id": nid, "name": n.get("name", f"Node {nid}"), "kind": _node_kind(n), "source": src,
        "stats": "; ".join((n.get("stats") or [])[:3]),
        "dps_delta": round(dps_d, 2), "dps_pct": _pct(dps_d, base["dps"]),
        "ehp_delta": round(ehp_d, 2), "ehp_pct": _pct(ehp_d, base["ehp"]),
        "life_delta": round(snap["life"] - base["life"], 1), "armour_delta": round(snap["armour"] - base["armour"], 1),
        "ms_delta": round(snap["ms"] - base["ms"], 2), "redline_pass": not issues, "redline_issues": issues, "_snap": snap,
    }


def _build_swaps(base: dict[str, float], adds: list[dict[str, Any]], drops: list[dict[str, Any]], top_k: int) -> list[dict[str, Any]]:
    best_adds = sorted([r for r in adds if r["source"] == "COMMON"], key=lambda r: (r["dps_pct"], r["ehp_pct"]), reverse=True)[:15]
    weak_drops = sorted([r for r in drops if r["source"] == "COMMON"], key=lambda r: (abs(r["dps_pct"]) + max(0.0, -r["ehp_pct"]) * 0.25))[:15]
    swaps: list[dict[str, Any]] = []
    for d in weak_drops:
        for a in best_adds:
            net_dps, net_ehp = a["dps_delta"] + d["dps_delta"], a["ehp_delta"] + d["ehp_delta"]
            if net_dps <= 0 and net_ehp <= 0:
                continue
            est = {k: base[k] + (d["_snap"][k] - base[k]) + (a["_snap"][k] - base[k]) for k in ("str", "dex", "int", "req_str", "req_dex", "req_int", "fire", "cold", "lightning")}
            issues = _check_redlines(est)
            swaps.append({
                "drop_id": d["id"], "drop_name": d["name"], "add_id": a["id"], "add_name": a["name"], "add_kind": a["kind"],
                "net_dps_delta": round(net_dps, 2), "net_dps_pct": _pct(net_dps, base["dps"]),
                "net_ehp_delta": round(net_ehp, 2), "net_ehp_pct": _pct(net_ehp, base["ehp"]),
                "net_life_delta": round(a["life_delta"] + d["life_delta"], 1), "net_ms_delta": round(a["ms_delta"] + d["ms_delta"], 2),
                "redline_pass": not issues, "redline_issues": issues,
            })
    swaps.sort(key=lambda s: (s["redline_pass"], s["net_dps_pct"], s["net_ehp_pct"]), reverse=True)
    picked, used_d, used_a = [], set(), set()
    for s in swaps:
        if s["drop_id"] in used_d or s["add_id"] in used_a:
            continue
        used_d.add(s["drop_id"]); used_a.add(s["add_id"]); picked.append(s)
        if len(picked) >= top_k:
            break
    return picked


def optimize_tree(build_source: str, mode: str = "both", top_n: int = 8, swap_count: int = 3) -> dict[str, Any]:
    t0 = time.perf_counter()
    xml_text = load_xml(build_source)
    spec_info = parse_tree_spec(xml_text)
    nodes, adj, root_start = load_tree_graph(spec_info["tree_version"], spec_info["class_id"])
    add_cands, drop_cands = find_candidates(spec_info, nodes, adj, root_start)
    add_ids = sorted(add_cands) if mode in ("both", "add") else []
    drop_ids = sorted(drop_cands) if mode in ("both", "drop") else []

    pob = HeadlessPoB()
    try:
        pob.exec_lua(LUA_TREE_OPT)
        pob.set_global_str("__INPUT_XML__", xml_text)
        pob.set_global_str("__OPT_REQ__", json.dumps({"add": add_ids, "drop": drop_ids}))
        pob.exec_lua("__loadXML__(__INPUT_XML__, 'tree_opt'); __OPT_OUT__ = __json__(__optTree__(__OPT_REQ__))")
        raw = json.loads(pob.get_global_str("__OPT_OUT__"))
    finally:
        pob.close()
    if raw.get("error"):
        raise ValueError(str(raw["error"]))

    base, after = raw["base"], raw["after"]
    drift_dps, drift_ehp = abs(after["dps"] - base["dps"]), abs(after["ehp"] - base["ehp"])
    adds = [_pack_record(i, add_cands[i], nodes[i], base, raw["add"][str(i)]) for i in add_ids if str(i) in raw.get("add", {})]
    drops = [_pack_record(i, drop_cands[i], nodes[i], base, raw["drop"][str(i)]) for i in drop_ids if str(i) in raw.get("drop", {})]
    swaps = _build_swaps(base, adds, drops, max(swap_count, top_n)) if mode == "both" else []
    for r in adds + drops:
        r.pop("_snap", None)

    return {
        "base": {k: round(base[k], 2) for k in SNAP_KEYS},
        "drift": {"dps": round(drift_dps, 6), "ehp": round(drift_ehp, 6), "ok": drift_dps < 1e-3 and drift_ehp < 1e-3},
        "counts": {"common": len(spec_info["common"]), "ws1": len(spec_info["ws1"]), "ws2": len(spec_info["ws2"]), "ws3": len(spec_info["ws3"]), "add_evaluated": len(adds), "drop_evaluated": len(drops)},
        "top_add_dps": sorted(adds, key=lambda r: (r["dps_pct"], r["ehp_pct"]), reverse=True)[:top_n],
        "top_add_ehp": sorted(adds, key=lambda r: (r["ehp_pct"], r["life_delta"]), reverse=True)[:top_n],
        "top_add_utility": sorted([r for r in adds if r["ms_delta"] > 0 or r["kind"] in ("核心大点", "基石", "珠宝孔")], key=lambda r: (r["kind"] == "珠宝孔", r["ms_delta"], r["dps_pct"]), reverse=True)[:top_n],
        "weakest_leaves": sorted(drops, key=lambda r: (abs(r["dps_pct"]), abs(r["ehp_pct"])))[:top_n],
        "swaps": swaps, "elapsed_sec": round(time.perf_counter() - t0, 3),
        "_xml": xml_text, "_spec_idx": spec_info["active_spec_idx"],
    }


def render_swap_guide(xml_text: str, spec_idx: int, swaps: list[dict[str, Any]], out_png: str) -> None:
    if not swaps:
        raise ValueError("没有可应用的推荐洗点配对，无法生成对比图")
    root = ET.fromstring(xml_text)
    spec = root.find("Tree").findall("Spec")[spec_idx]
    cur = _parse_id_set(spec.attrib.get("nodes"))
    for s in swaps:
        cur.discard(s["drop_id"]); cur.add(s["add_id"])
    spec.attrib["nodes"] = ",".join(str(x) for x in sorted(cur))
    with tempfile.TemporaryDirectory() as td:
        base_p, new_p = Path(td) / "base.xml", Path(td) / "new.xml"
        base_p.write_text(xml_text, encoding="utf-8")
        new_p.write_text(ET.tostring(root, encoding="unicode"), encoding="utf-8")
        subprocess.run([sys.executable, str(ROOT_DIR / "tools" / "render_tree_guide.py"), "diff", str(base_p), str(new_p), "-o", out_png, "--focus-changes"], check=True)


def print_report(res: dict[str, Any], mode: str, swap_count: int) -> None:
    b, d, c = res["base"], res["drift"], res["counts"]
    print(f"=== 天赋树优化报告 (耗时 {res['elapsed_sec']}s | 漂移校验: {'OK' if d['ok'] else 'DRIFT'} ΔDPS={d['dps']}) ===")
    print(f"基准: DPS {b['dps']:,.0f} | EHP {b['ehp']:,.0f} | 生命 {b['life']:.0f} | 护甲 {b['armour']:.0f} | 移速 {b['ms']:+.1f}%")
    print(f"属性/抗性: 力{b['str']:.0f}/{b['req_str']:.0f} 敏{b['dex']:.0f}/{b['req_dex']:.0f} 智{b['int']:.0f}/{b['req_int']:.0f} | 火{b['fire']:.0f}% 冰{b['cold']:.0f}% 电{b['lightning']:.0f}% 混{b['chaos']:.0f}%")
    print(f"隔离统计: COMMON={c['common']} WS1={c['ws1']} (已忽略 WS2={c['ws2']} WS3={c['ws3']}) | 实算加点={c['add_evaluated']} 叶子={c['drop_evaluated']}")

    def _show_add(title: str, rows: list[dict[str, Any]]) -> None:
        print(f"\n--- {title} ---")
        for i, r in enumerate(rows, 1):
            ms_s = f" 移速{r['ms_delta']:+.1f}%" if abs(r["ms_delta"]) >= 0.1 else ""
            print(f"  {i}. [{r['source']}] {r['name']} ({r['kind']} #{r['id']}) | DPS {r['dps_pct']:+.2f}% | EHP {r['ehp_pct']:+.2f}% | 生命{r['life_delta']:+.0f}{ms_s}")
            if r["stats"]:
                print(f"     词条: {r['stats']}")

    if mode in ("both", "add"):
        _show_add("Top 伤害加点推荐", res["top_add_dps"])
        _show_add("Top 生存加点推荐", res["top_add_ehp"])
        if res["top_add_utility"]:
            _show_add("高价值功能点（移速/大点/珠宝孔）", res["top_add_utility"])
    if mode in ("both", "drop"):
        print("\n--- 最弱可洗叶子节点（移除不断链） ---")
        for i, r in enumerate(res["weakest_leaves"], 1):
            rl = "红线OK" if r["redline_pass"] else "红线警告:" + ",".join(r["redline_issues"])
            print(f"  {i}. [{r['source']}] {r['name']} ({r['kind']} #{r['id']}) | DPS {r['dps_pct']:+.2f}% | EHP {r['ehp_pct']:+.2f}% | 生命{r['life_delta']:+.0f} | {rl}")
    if mode == "both":
        print(f"\n--- Top {swap_count} 推荐 1 换 1 洗点配对（COMMON） ---")
        for i, s in enumerate(res["swaps"][:swap_count], 1):
            rl = "红线OK" if s["redline_pass"] else "红线警告:" + ",".join(s["redline_issues"])
            print(f"  {i}. 洗掉 {s['drop_name']}(#{s['drop_id']}) -> 点出 {s['add_name']}({s['add_kind']} #{s['add_id']}) | 净DPS {s['net_dps_pct']:+.2f}% | 净EHP {s['net_ehp_pct']:+.2f}% | 生命{s['net_life_delta']:+.0f} | {rl}")


def main() -> int:
    ap = argparse.ArgumentParser(description="PoE2 自动天赋树加点/洗点优化器")
    ap.add_argument("build", help="PoB2 XML 文件路径 / 分享码 / URL")
    ap.add_argument("--mode", choices=("both", "add", "drop"), default="both")
    ap.add_argument("--top", type=int, default=8)
    ap.add_argument("--swap-count", type=int, default=3)
    ap.add_argument("--render", help="可选：应用 Top swap-count 洗点并输出对比标注图 PNG")
    ap.add_argument("--json", action="store_true", dest="as_json")
    args = ap.parse_args()

    res = optimize_tree(args.build, mode=args.mode, top_n=args.top, swap_count=args.swap_count)
    xml_text, spec_idx = res.pop("_xml"), res.pop("_spec_idx")
    if args.render:
        valid_swaps = [s for s in res["swaps"] if s["redline_pass"]][:args.swap_count]
        render_swap_guide(xml_text, spec_idx, valid_swaps or res["swaps"][:args.swap_count], args.render)
        res["rendered_png"] = args.render
    if args.as_json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print_report(res, args.mode, args.swap_count)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
