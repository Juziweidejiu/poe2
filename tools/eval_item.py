#!/usr/bin/env python3
"""单次启动 PoB2 Headless 批量评估候选装备收益与红线校验。

同时提供 Python API（供 shop_ranker.py 复用）与命令行单件评估入口。
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from pob_cli import HeadlessPoB, load_xml  # noqa: E402


@dataclass
class CandidateItem:
    id: str
    label: str
    raw_pob_text: str
    price_div: float | None = None
    price_display: str = ""
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class RedlineConfig:
    min_str: int | None = None  # None = 自动按 PoB2 实算 ReqStr
    min_dex: int | None = None  # None = 自动按 PoB2 实算 ReqDex
    min_int: int | None = None  # None = 自动按 PoB2 实算 ReqInt
    min_res: int = 75           # 火/冰/电抗性硬红线


@dataclass
class EvalResult:
    id: str
    label: str
    slot: str
    ok: bool
    error: str | None
    dps_base: float; dps_new: float; dps_delta: float; dps_pct: float
    ehp_base: float; ehp_new: float; ehp_delta: float; ehp_pct: float
    life_delta: float; armour_delta: float; es_delta: float
    iir_base: float; iir_new: float; iir_delta: float
    res: dict[str, float]        # fire, cold, lightning, chaos, chaos_delta
    attrs: dict[str, float]      # str, dex, int, req_str, req_dex, req_int
    redline_pass: bool
    redline_issues: list[str]
    price_div: float | None = None
    price_display: str = ""
    meta: dict[str, Any] = field(default_factory=dict)


LUA_EVAL_BATCH = r"""
local dkjson = require("dkjson")
local function _num(v)
    if type(v) == "number" and v == v and v ~= math.huge and v ~= -math.huge then return v end
    return 0
end
local function _snap(out)
    out = out or {}
    local iirMod = out.EffectiveLootRarityMod
    local iir = (type(iirMod) == "number" and iirMod == iirMod) and ((iirMod - 1) * 100) or 0
    return {
        dps = _num(out.CombinedDPS or out.TotalDPS), ehp = _num(out.TotalEHP),
        life = _num(out.Life), armour = _num(out.Armour), es = _num(out.EnergyShield),
        str = _num(out.Str), dex = _num(out.Dex), int = _num(out.Int),
        req_str = _num(out.ReqStr), req_dex = _num(out.ReqDex), req_int = _num(out.ReqInt),
        fire = _num(out.FireResist), cold = _num(out.ColdResist),
        lightning = _num(out.LightningResist), chaos = _num(out.ChaosResist), iir = iir,
    }
end
function __evalBatch__(slotName, itemsJson)
    local slotObj = build.itemsTab.slots[slotName]
    if not slotObj then return { error = "未知装备槽位: " .. tostring(slotName) } end
    local origId = slotObj.selItemId or 0
    local origItem = origId > 0 and build.itemsTab.items[origId] or nil
    local baseSnap = _snap(__recalc__())
    local items = dkjson.decode(itemsJson) or {}
    local results = {}
    for idx, entry in ipairs(items) do
        local rec = { id = entry.id, ok = false }
        local okNew, itemOrErr = pcall(function()
            local it = new("Item"):Item(entry.raw)
            if not it or not it.base then error("物品解析失败（缺少有效基底或格式错误）") end
            it:NormaliseQuality()
            it:BuildModList()
            return it
        end)
        if not okNew then
            rec.error = tostring(itemOrErr)
        else
            local item = itemOrErr
            local okCalc, snapOrErr = pcall(function()
                build.itemsTab:AddItem(item, true)
                slotObj:SetSelItemId(item.id)
                build.itemsTab:PopulateSlots()
                return _snap(__recalc__())
            end)
            slotObj:SetSelItemId(origId)
            if item.id then
                build.itemsTab.items[item.id] = nil
                local order = build.itemsTab.itemOrderList
                if order then
                    for i = #order, 1, -1 do
                        if order[i] == item.id then table.remove(order, i) break end
                    end
                end
            end
            build.itemsTab:PopulateSlots()
            if okCalc then rec.ok = true; rec.snap = snapOrErr else rec.error = tostring(snapOrErr) end
        end
        results[idx] = rec
    end
    return {
        slot = slotName,
        orig_item = origItem and { name = origItem.name or "", base_name = origItem.baseName or "" } or nil,
        base = baseSnap, after = _snap(__recalc__()), results = results,
    }
end
"""


def _pct(delta: float, base: float) -> float:
    return round((delta / abs(base)) * 100.0, 2) if base != 0 else 0.0


def _pick_res(s: dict[str, float], base_chaos: float | None = None) -> dict[str, float]:
    out = {k: round(s[k], 2) for k in ("fire", "cold", "lightning", "chaos")}
    if base_chaos is not None:
        out["chaos_delta"] = round(s["chaos"] - base_chaos, 2)
    return out


def _pick_attrs(s: dict[str, float]) -> dict[str, float]:
    return {k: round(s[k], 2) for k in ("str", "dex", "int", "req_str", "req_dex", "req_int")}


def _check_redlines(snap: dict[str, float], cfg: RedlineConfig) -> list[str]:
    issues: list[str] = []
    targets = (
        ("str", "力量", cfg.min_str if cfg.min_str is not None else snap["req_str"]),
        ("dex", "敏捷", cfg.min_dex if cfg.min_dex is not None else snap["req_dex"]),
        ("int", "智慧", cfg.min_int if cfg.min_int is not None else snap["req_int"]),
    )
    for key, label, req in targets:
        if snap[key] < req:
            issues.append(f"{label}不足({int(snap[key])}<{int(req)})")
    for key, label in (("fire", "火抗"), ("cold", "冰抗"), ("lightning", "电抗")):
        if snap[key] < cfg.min_res:
            issues.append(f"{label}不足({int(round(snap[key]))}%<{cfg.min_res}%)")
    return issues


def _build_eval_result(
    cand: CandidateItem, slot: str, base: dict[str, float], raw_rec: dict[str, Any], cfg: RedlineConfig
) -> EvalResult:
    if not raw_rec.get("ok"):
        err = str(raw_rec.get("error") or "未知计算错误")
        return EvalResult(
            id=cand.id, label=cand.label, slot=slot, ok=False, error=err,
            dps_base=round(base["dps"], 2), dps_new=round(base["dps"], 2), dps_delta=0.0, dps_pct=0.0,
            ehp_base=round(base["ehp"], 2), ehp_new=round(base["ehp"], 2), ehp_delta=0.0, ehp_pct=0.0,
            life_delta=0.0, armour_delta=0.0, es_delta=0.0,
            iir_base=round(base["iir"], 2), iir_new=round(base["iir"], 2), iir_delta=0.0,
            res=_pick_res(base, base["chaos"]), attrs=_pick_attrs(base),
            redline_pass=False, redline_issues=[err],
            price_div=cand.price_div, price_display=cand.price_display, meta=dict(cand.meta),
        )
    snap = raw_rec["snap"]
    dps_delta = snap["dps"] - base["dps"]
    ehp_delta = snap["ehp"] - base["ehp"]
    issues = _check_redlines(snap, cfg)
    return EvalResult(
        id=cand.id, label=cand.label, slot=slot, ok=True, error=None,
        dps_base=round(base["dps"], 2), dps_new=round(snap["dps"], 2),
        dps_delta=round(dps_delta, 2), dps_pct=_pct(dps_delta, base["dps"]),
        ehp_base=round(base["ehp"], 2), ehp_new=round(snap["ehp"], 2),
        ehp_delta=round(ehp_delta, 2), ehp_pct=_pct(ehp_delta, base["ehp"]),
        life_delta=round(snap["life"] - base["life"], 2),
        armour_delta=round(snap["armour"] - base["armour"], 2),
        es_delta=round(snap["es"] - base["es"], 2),
        iir_base=round(base["iir"], 2), iir_new=round(snap["iir"], 2),
        iir_delta=round(snap["iir"] - base["iir"], 2),
        res=_pick_res(snap, base["chaos"]), attrs=_pick_attrs(snap),
        redline_pass=(len(issues) == 0), redline_issues=issues,
        price_div=cand.price_div, price_display=cand.price_display, meta=dict(cand.meta),
    )


def evaluate_candidates(
    build_source: str,
    slot: str,
    candidates: list[CandidateItem],
    redline: RedlineConfig | None = None,
) -> tuple[dict[str, Any], list[EvalResult]]:
    t0 = time.perf_counter()
    cfg = redline or RedlineConfig()
    xml_text = load_xml(build_source)
    payload = json.dumps([{"id": c.id, "raw": c.raw_pob_text} for c in candidates], ensure_ascii=False)

    pob = HeadlessPoB()
    try:
        pob.exec_lua(LUA_EVAL_BATCH)
        pob.set_global_str("__INPUT_XML__", xml_text)
        pob.set_global_str("__BATCH_SLOT__", slot)
        pob.set_global_str("__BATCH_ITEMS__", payload)
        pob.exec_lua(
            "__loadXML__(__INPUT_XML__, 'eval_item'); "
            "__BATCH_OUT__ = __json__(__evalBatch__(__BATCH_SLOT__, __BATCH_ITEMS__))"
        )
        raw_out = json.loads(pob.get_global_str("__BATCH_OUT__"))
    finally:
        pob.close()

    if raw_out.get("error"):
        raise ValueError(str(raw_out["error"]))

    base, after = raw_out["base"], raw_out["after"]
    drift_dps = abs(after["dps"] - base["dps"])
    drift_ehp = abs(after["ehp"] - base["ehp"])
    base_info: dict[str, Any] = {
        "slot": raw_out["slot"], "orig_item": raw_out.get("orig_item"),
        "dps": round(base["dps"], 2), "ehp": round(base["ehp"], 2),
        "life": round(base["life"], 2), "armour": round(base["armour"], 2),
        "es": round(base["es"], 2), "iir": round(base["iir"], 2),
        "res": _pick_res(base), "attrs": _pick_attrs(base),
        "drift": {"dps": round(drift_dps, 6), "ehp": round(drift_ehp, 6), "ok": drift_dps < 1e-3 and drift_ehp < 1e-3},
        "elapsed_sec": round(time.perf_counter() - t0, 3),
    }
    raw_by_id = {r["id"]: r for r in raw_out.get("results", [])}
    eval_results = [
        _build_eval_result(c, slot, base, raw_by_id.get(c.id, {"ok": False, "error": "缺少返回结果"}), cfg)
        for c in candidates
    ]
    return base_info, eval_results


def _fmt_signed(val: float) -> str:
    return f"{val:+,.1f}" if abs(val) < 10000 else f"{val:+,.0f}"


def _print_card(base_info: dict[str, Any], res: EvalResult, warnings: list[str], is_translated: bool) -> None:
    orig = base_info.get("orig_item") or {}
    orig_title = orig.get("name") or orig.get("base_name") or "(空)"
    print("=" * 64)
    print(f"槽位: {res.slot} | 原装备: {orig_title}")
    print(f"候选: {res.label}" + (" [已自动汉译英]" if is_translated else ""))
    print("-" * 64)
    if not res.ok:
        print(f"[ERROR] 评估失败: {res.error}\n" + "=" * 64)
        return
    print(f"DPS : {res.dps_base:,.0f} -> {res.dps_new:,.0f} ({_fmt_signed(res.dps_delta)} / {res.dps_pct:+.2f}%)")
    print(f"EHP : {res.ehp_base:,.0f} -> {res.ehp_new:,.0f} ({_fmt_signed(res.ehp_delta)} / {res.ehp_pct:+.2f}%)")
    print(f"生存: 生命 {_fmt_signed(res.life_delta)} | 护甲 {_fmt_signed(res.armour_delta)} | ES {_fmt_signed(res.es_delta)}")
    print(f"IIR : {res.iir_base:.1f}% -> {res.iir_new:.1f}% ({res.iir_delta:+.1f}%)")
    r, a = res.res, res.attrs
    print(f"抗性: 火 {r['fire']:.0f}% | 冰 {r['cold']:.0f}% | 电 {r['lightning']:.0f}% | 混 {r['chaos']:.0f}% ({r['chaos_delta']:+.0f}%)")
    print(f"属性: 力 {a['str']:.0f}/{a['req_str']:.0f} | 敏 {a['dex']:.0f}/{a['req_dex']:.0f} | 智 {a['int']:.0f}/{a['req_int']:.0f}")
    print(f"结论: {'[PASS] 红线全部通过' if res.redline_pass else '[WARN] ' + ' | '.join(res.redline_issues)}")
    if warnings:
        print("转译告警:\n" + "\n".join(f"  - {w}" for w in warnings))
    drift = base_info["drift"]
    print(f"耗时: {base_info['elapsed_sec']:.2f}s | 基准还原校验: {'OK' if drift['ok'] else f'DRIFT({drift})'}")
    print("=" * 64)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="PoE2 装备单件替换收益评估（PoB2 Headless 实算）")
    parser.add_argument("build", help="PoB 分享码、XML 文件路径或分享链接")
    parser.add_argument("input_dash", nargs="?", choices=["-"], help="传 '-' 从标准输入读取装备文本")
    parser.add_argument("--clipboard", action="store_true", help="从系统剪贴板读取装备文本（默认）")
    parser.add_argument("--file", help="从指定文件读取装备文本")
    parser.add_argument("--slot", help="强制指定装备槽位（如 Boots / Gloves / Ring 1）")
    parser.add_argument("--min-str", type=int, default=None, help="力量红线（默认按 PoB2 ReqStr）")
    parser.add_argument("--min-dex", type=int, default=None, help="敏捷红线（默认按 PoB2 ReqDex）")
    parser.add_argument("--min-int", type=int, default=None, help="智慧红线（默认按 PoB2 ReqInt）")
    parser.add_argument("--min-res", type=int, default=75, help="火/冰/电抗性红线（默认 75）")
    parser.add_argument("--json", action="store_true", help="输出原始 JSON")
    args = parser.parse_args()

    from tools.item_utils import normalize_item_text, read_clipboard

    if args.file:
        raw_text = Path(args.file).read_text(encoding="utf-8-sig")
    elif args.input_dash == "-":
        raw_text = sys.stdin.read()
    else:
        raw_text = read_clipboard()

    parsed = normalize_item_text(raw_text, fallback_slot=args.slot)
    slot = args.slot or parsed.detected_slot
    if not slot:
        parser.error("无法自动识别装备槽位，请通过 --slot 指定（例如 --slot Boots）")

    cand = CandidateItem(id="cli_0", label=parsed.name or parsed.base_type or "Candidate", raw_pob_text=parsed.raw_pob_text)
    redline = RedlineConfig(min_str=args.min_str, min_dex=args.min_dex, min_int=args.min_int, min_res=args.min_res)
    base_info, results = evaluate_candidates(args.build, slot, [cand], redline=redline)
    res = results[0]

    if args.json:
        print(json.dumps({
            "base": base_info, "result": asdict(res),
            "is_translated": parsed.is_translated, "warnings": parsed.warnings,
        }, ensure_ascii=False, indent=2))
    else:
        _print_card(base_info, res, parsed.warnings, parsed.is_translated)


if __name__ == "__main__":
    main()
