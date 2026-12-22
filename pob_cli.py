#!/usr/bin/env python3
"""Minimal headless CLI wrapper around local PathOfBuilding-PoE2 (v0.27.0+).

Uses PoB's own bundled x64 LuaJIT (`lua51.dll`) directly via ctypes so there are
no external Lua installs, no ABI mismatches, and zero third-party pip packages.

Usage:
  python pob_cli.py decode <code|file|url> [-o out.xml]
  python pob_cli.py encode <build.xml>
  python pob_cli.py stats  <code|file|url> [--full]
  python pob_cli.py diff   <base> <other>
  python pob_cli.py eval   <source> <script.lua | -c "lua code">
"""

from __future__ import annotations

import argparse
import base64
import ctypes
import json
import os
import re
import sys
import urllib.error
import urllib.request
import zlib
from pathlib import Path
from typing import Any

POB_DIR = Path(os.environ.get("POB2_DIR") or (Path(__file__).resolve().parent / "PathOfBuilding-PoE2"))
USER_AGENT = "Path of Building/0.27.0"

# Mirrors PathOfBuilding-PoE2/Modules/BuildSiteTools.lua
URL_REWRITERS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^https?://maxroll\.gg/poe2/pob/(.+?)\s*$"), "https://maxroll.gg/poe2/api/pob/{}"),
    (re.compile(r"^https?://pob\.codes/b/([\w-]+)"), "https://api.pob.codes/{}/raw"),
    (re.compile(r"^https?://pobb\.in/(?:pob/|raw/)?(.+?)(?:/raw)?\s*$"), "https://pobb.in/pob/{}"),
    (re.compile(r"^https?://poe2?\.ninja/(?:poe2/)?pob/(?:raw/)?(.+?)\s*$"), "https://poe.ninja/poe2/pob/raw/{}"),
    (re.compile(r"^https?://poe2db\.tw/pob/(.+?)(?:/raw)?\s*$"), "https://poe2db.tw/pob/{}/raw"),
    (re.compile(r"^https?://pastebin\.com/(?:raw/)?(\w+)"), "https://pastebin.com/raw/{}"),
    (re.compile(r"^https?://pastebinp\.com/(?:raw/)?(\w+)"), "https://pastebinp.com/raw/{}"),
    (re.compile(r"^https?://rentry\.co/(?:paste/)?(\w+)"), "https://rentry.co/paste/{}/raw"),
]


def _fetch_url(url: str) -> str:
    raw_url = url.strip()
    for pattern, template in URL_REWRITERS:
        m = pattern.match(raw_url)
        if m:
            raw_url = template.format(m.group(1))
            break
    req = urllib.request.Request(raw_url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.read().decode("utf-8", errors="replace").strip()
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Failed to fetch {raw_url}: HTTP {exc.code} {exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Failed to fetch {raw_url}: {exc.reason}") from exc


def decode_pob_code(code: str) -> str:
    cleaned = "".join(code.split())
    cleaned = cleaned.replace("-", "+").replace("_", "/")
    pad = len(cleaned) % 4
    if pad:
        cleaned += "=" * (4 - pad)
    try:
        compressed = base64.b64decode(cleaned)
        xml_bytes = zlib.decompress(compressed)
    except Exception as exc:
        raise ValueError(f"Invalid PoB share code (expected base64url + zlib XML): {exc}") from exc
    xml_text = xml_bytes.decode("utf-8", errors="replace")
    if "<PathOfBuilding" not in xml_text:
        raise ValueError("Decoded payload does not contain a <PathOfBuilding> XML root.")
    return xml_text


def encode_pob_xml(xml_text: str) -> str:
    compressed = zlib.compress(xml_text.encode("utf-8"), level=9)
    return base64.b64encode(compressed).decode("ascii").replace("+", "-").replace("/", "_")


def load_xml(source: str) -> str:
    s = source.strip()
    if s == "-":
        text = sys.stdin.read().strip()
    elif s.startswith("http://") or s.startswith("https://"):
        text = _fetch_url(s)
    elif Path(s).is_file():
        text = Path(s).read_text(encoding="utf-8-sig").strip()
    elif s.lower().endswith((".xml", ".txt")) or ("\\" in s or "/" in s):
        if len(s) < 260 and not re.match(r"^[A-Za-z0-9+/_-]{100,}={0,2}$", s):
            raise FileNotFoundError(f"File not found: {s}")
        text = s
    else:
        text = s

    if text.startswith("<?xml") or text.startswith("<PathOfBuilding"):
        return text
    return decode_pob_code(text)


# Lua helper injected once after HeadlessWrapper boots.
LUA_HELPERS = r"""
local dkjson = require("dkjson")

local function num(v)
    if type(v) == "number" and v == v and v ~= math.huge and v ~= -math.huge then
        return v
    end
    return nil
end

function __recalc__()
    build.buildFlag = true
    runCallback("OnFrame")
    return build.calcsTab.mainOutput
end

function __loadXML__(xmlText, name)
    loadBuildFromXML(xmlText, name or "cli_build")
    build.buildFlag = true
    runCallback("OnFrame")
    return build.calcsTab.mainOutput
end

function __collectStats__(includeFull)
    local out = build.calcsTab.mainOutput or {}
    local mainGroup = build.skillsTab.socketGroupList[build.mainSocketGroup or 1]
    local mainSkillName = ""
    if build.calcsTab.mainEnv and build.calcsTab.mainEnv.player and build.calcsTab.mainEnv.player.mainSkill then
        local ms = build.calcsTab.mainEnv.player.mainSkill
        if ms.activeEffect and ms.activeEffect.grantedEffect then
            mainSkillName = ms.activeEffect.grantedEffect.name or ""
        end
    end

    local offenceKeys = {
        "CombinedDPS", "TotalDPS", "FullDPS", "TotalDotDPS", "TotalDot",
        "AverageDamage", "AverageHit", "Speed", "HitSpeed", "AttackRate", "CastRate",
        "CritChance", "PreEffectiveCritChance", "CritMultiplier", "HitChance",
        "IgniteDPS", "BleedDPS", "PoisonDPS", "ImpaleDPS", "CullingDPS",
        "ManaCost", "ManaPerSecondCost", "LifeCost", "LifePerSecondCost",
        "AreaOfEffectRadiusMetres", "Cooldown",
    }
    local defenceKeys = {
        "Life", "LifeUnreserved", "Mana", "ManaUnreserved",
        "EnergyShield", "Spirit", "SpiritReserved", "SpiritUnreserved", "Ward",
        "TotalEHP", "Armour", "Evasion", "DeflectChance", "DeflectionRating", "DeflectEffect",
        "EffectiveMovementSpeedMod",
        "BlockChance", "BlockChanceMax", "SpellBlockChance",
        "MeleeEvadeChance", "ProjectileEvadeChance",
        "FireResist", "ColdResist", "LightningResist", "ChaosResist",
        "FireResistOverCap", "ColdResistOverCap", "LightningResistOverCap", "ChaosResistOverCap",
        "FireResistMax", "ColdResistMax", "LightningResistMax", "ChaosResistMax",
        "MissingFireResist", "MissingColdResist", "MissingLightningResist", "MissingChaosResist",
        "PhysicalMaximumHitTaken", "FireMaximumHitTaken", "ColdMaximumHitTaken",
        "LightningMaximumHitTaken", "ChaosMaximumHitTaken", "SecondMinimalMaximumHitTaken",
        "LifeRegenRecovery", "LifeRegen", "EnergyShieldRegenRecovery", "EnergyShieldRegen",
        "ManaRegenRecovery", "ManaRegen", "Str", "Dex", "Int",
    }

    local offence, defence = {}, {}
    for _, k in ipairs(offenceKeys) do
        local v = num(out[k])
        if v ~= nil then offence[k] = v end
    end
    for _, k in ipairs(defenceKeys) do
        local v = num(out[k])
        if v ~= nil then defence[k] = v end
    end

    local items = {}
    for slotName, slot in pairs(build.itemsTab.slots) do
        if slot.selItemId and slot.selItemId > 0 then
            local it = build.itemsTab.items[slot.selItemId]
            if it then
                local entry = {
                    slot = slotName,
                    name = it.name or "",
                    title = it.title or "",
                    baseName = it.baseName or "",
                    rarity = it.rarity or "",
                }
                if includeFull then
                    entry.raw = it.raw or ""
                end
                items[#items + 1] = entry
            end
        end
    end
    table.sort(items, function(a, b) return a.slot < b.slot end)

    local skills = {}
    for idx, sg in ipairs(build.skillsTab.socketGroupList) do
        local gems = {}
        for _, g in ipairs(sg.gemList or {}) do
            gems[#gems + 1] = {
                name = g.nameSpec or g.skillId or "",
                level = g.level,
                quality = g.quality,
                enabled = g.enabled ~= false,
                support = g.grantedEffect and g.grantedEffect.support or false,
            }
        end
        skills[#skills + 1] = {
            index = idx,
            label = sg.label or "",
            enabled = sg.enabled ~= false,
            isMain = idx == build.mainSocketGroup,
            mainActiveSkill = sg.mainActiveSkill,
            includeInFullDPS = sg.includeInFullDPS == true,
            gems = gems,
        }
    end

    local allocCount, ascCount = 0, 0
    local nodeIds = {}
    if build.spec and build.spec.allocNodes then
        for id, node in pairs(build.spec.allocNodes) do
            if node and node.type ~= "ClassStart" and node.type ~= "AscendClassStart" then
                if node.ascendancyName then
                    ascCount = ascCount + 1
                else
                    allocCount = allocCount + 1
                end
            end
            if includeFull then nodeIds[#nodeIds + 1] = id end
        end
        if includeFull then table.sort(nodeIds) end
    end

    local configInput = {}
    if build.configTab and build.configTab.input then
        for k, v in pairs(build.configTab.input) do
            local t = type(v)
            if t == "boolean" or t == "number" or t == "string" then
                configInput[k] = v
            end
        end
    end

    local result = {
        meta = {
            pobVersion = launch.versionNumber,
            treeVersion = build.spec and build.spec.treeVersion or nil,
            buildName = build.buildName or "",
            className = build.spec and build.spec.curClassName or "",
            ascendClassName = build.spec and build.spec.curAscendClassName or "",
            level = build.characterLevel,
            mainSocketGroup = build.mainSocketGroup,
            mainSkill = mainSkillName,
            mainGroupLabel = mainGroup and mainGroup.label or "",
        },
        offence = offence,
        defence = defence,
        tree = {
            allocatedPassives = allocCount,
            allocatedAscendancy = ascCount,
            nodes = includeFull and nodeIds or nil,
        },
        items = items,
        skills = skills,
        config = configInput,
    }
    return result
end

function __json__(val)
    return dkjson.encode(val, { indent = false })
end

function __setItemRaw__(slotName, rawText)
    local slot = build.itemsTab.slots[slotName]
    if not slot then error("Unknown slot: " .. tostring(slotName)) end
    local item = new("Item"):Item(rawText)
    if not item or not item.base then
        error("Failed to parse item text for slot " .. slotName)
    end
    item:NormaliseQuality()
    item:BuildModList()
    build.itemsTab:AddItem(item, true)
    slot:SetSelItemId(item.id)
    build.itemsTab:PopulateSlots()
    build.itemsTab:AddUndoState()
    return __recalc__()
end

function __allocNode__(nodeId)
    local node = build.spec.nodes[nodeId]
    if not node then error("Unknown node id: " .. tostring(nodeId)) end
    build.spec:AllocNode(node)
    build.spec:BuildAllDependsAndPaths()
    return __recalc__()
end

function __deallocNode__(nodeId)
    local node = build.spec.nodes[nodeId]
    if not node then error("Unknown node id: " .. tostring(nodeId)) end
    build.spec:DeallocNode(node)
    build.spec:BuildAllDependsAndPaths()
    return __recalc__()
end

function __exportXML__()
    return build:SaveDB("cli_export")
end
"""


class HeadlessPoB:
    """Boots PathOfBuilding-PoE2's bundled LuaJIT DLL once per invocation."""

    def __init__(self, pob_dir: Path = POB_DIR) -> None:
        if not pob_dir.is_dir():
            raise FileNotFoundError(f"PoB-PoE2 directory not found: {pob_dir}")
        self.pob_dir = pob_dir
        self._orig_cwd = Path.cwd()
        self._dll_handle = os.add_dll_directory(str(pob_dir))
        os.environ["PATH"] = str(pob_dir) + os.pathsep + os.environ.get("PATH", "")
        os.chdir(pob_dir)

        lua = ctypes.CDLL(str(pob_dir / "lua51.dll"))
        lua.luaL_newstate.restype = ctypes.c_void_p
        lua.lua_close.argtypes = [ctypes.c_void_p]
        lua.luaL_openlibs.argtypes = [ctypes.c_void_p]
        lua.luaL_loadstring.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        lua.luaL_loadstring.restype = ctypes.c_int
        lua.lua_pcall.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        lua.lua_pcall.restype = ctypes.c_int
        lua.lua_pushlstring.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t]
        lua.lua_setfield.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p]
        lua.lua_getfield.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p]
        lua.lua_tolstring.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_size_t)]
        lua.lua_tolstring.restype = ctypes.c_char_p
        lua.lua_settop.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self.lua = lua
        self.L = lua.luaL_newstate()
        lua.luaL_openlibs(self.L)

        # Silence PoB's boot prints so CLI stdout stays clean JSON; prevent io.read() hangs on startup errors.
        boot = r"""
arg = {}
package.cpath = "./?.dll;" .. package.cpath
package.path = "./?.lua;./?/init.lua;./lua/?.lua;./lua/?/init.lua;" .. package.path
local _orig_print = print
print = function(...) end
io.read = function()
    error("PoB startup blocked waiting for input: " .. tostring(__mainObject__ and __mainObject__.promptMsg))
end
dofile("HeadlessWrapper.lua")
print = _orig_print
if __mainObject__ and __mainObject__.promptMsg then
    error("PoB startup failed: " .. tostring(__mainObject__.promptMsg))
end
""" + LUA_HELPERS
        self.exec_lua(boot)

    def set_global_str(self, name: str, value: str) -> None:
        raw = value.encode("utf-8")
        self.lua.lua_pushlstring(self.L, raw, len(raw))
        self.lua.lua_setfield(self.L, -10002, name.encode("utf-8"))  # LUA_GLOBALSINDEX

    def get_global_str(self, name: str) -> str:
        self.lua.lua_getfield(self.L, -10002, name.encode("utf-8"))
        length = ctypes.c_size_t(0)
        ptr = self.lua.lua_tolstring(self.L, -1, ctypes.byref(length))
        result = ctypes.string_at(ptr, length.value).decode("utf-8", errors="replace") if ptr else ""
        self.lua.lua_settop(self.L, -2)
        return result

    def exec_lua(self, code: str) -> None:
        raw = code.encode("utf-8")
        rc = self.lua.luaL_loadstring(self.L, raw)
        if rc == 0:
            rc = self.lua.lua_pcall(self.L, 0, 0, 0)
        if rc != 0:
            length = ctypes.c_size_t(0)
            ptr = self.lua.lua_tolstring(self.L, -1, ctypes.byref(length))
            msg = ctypes.string_at(ptr, length.value).decode("utf-8", errors="replace") if ptr else f"Lua error {rc}"
            self.lua.lua_settop(self.L, -2)
            raise RuntimeError(msg)

    def get_stats(self, xml_text: str, name: str, include_full: bool = False) -> dict[str, Any]:
        self.set_global_str("__INPUT_XML__", xml_text)
        self.set_global_str("__INPUT_NAME__", name)
        flag = "true" if include_full else "false"
        self.exec_lua(f"__loadXML__(__INPUT_XML__, __INPUT_NAME__); __RESULT__ = __json__(__collectStats__({flag}))")
        return json.loads(self.get_global_str("__RESULT__"))

    def close(self) -> None:
        if self.L:
            self.lua.lua_close(self.L)
            self.L = None
        os.chdir(self._orig_cwd)
        self._dll_handle.close()


def _compute_diff(base: dict[str, Any], other: dict[str, Any]) -> dict[str, Any]:
    diff: dict[str, Any] = {}
    for section in ("offence", "defence"):
        sec_diff: dict[str, dict[str, Any]] = {}
        b_sec = base.get(section, {})
        o_sec = other.get(section, {})
        for key in sorted(set(b_sec) | set(o_sec)):
            bv = b_sec.get(key)
            ov = o_sec.get(key)
            if isinstance(bv, (int, float)) and isinstance(ov, (int, float)) and bv != ov:
                delta = ov - bv
                pct = (delta / abs(bv) * 100.0) if bv != 0 else None
                sec_diff[key] = {
                    "base": round(bv, 4),
                    "other": round(ov, 4),
                    "delta": round(delta, 4),
                    "pct": round(pct, 2) if pct is not None else None,
                }
        diff[section] = sec_diff
    return diff


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="Path of Building PoE2 headless CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_dec = sub.add_parser("decode", help="Decode a PoB code, file, or share URL to XML")
    p_dec.add_argument("source")
    p_dec.add_argument("-o", "--output", help="Write XML to file path")

    p_enc = sub.add_parser("encode", help="Encode a PoB XML file into a share code")
    p_enc.add_argument("xml_file")

    p_stats = sub.add_parser("stats", help="Calculate full stats JSON for a build")
    p_stats.add_argument("source")
    p_stats.add_argument("--full", action="store_true", help="Include raw items and allocated node IDs")

    p_diff = sub.add_parser("diff", help="Compare two builds in a single PoB startup")
    p_diff.add_argument("base")
    p_diff.add_argument("other")

    p_eval = sub.add_parser("eval", help="Load a build and run custom Lua for batch experiments")
    p_eval.add_argument("source")
    group = p_eval.add_mutually_exclusive_group(required=True)
    group.add_argument("-f", "--file", help="Path to Lua script file")
    group.add_argument("-c", "--code", help="Inline Lua code string")

    args = parser.parse_args()

    if args.cmd == "decode":
        xml_text = load_xml(args.source)
        if args.output:
            Path(args.output).write_text(xml_text, encoding="utf-8")
            print(f"Wrote {len(xml_text)} chars to {args.output}")
        else:
            print(xml_text)
        return

    if args.cmd == "encode":
        xml_text = Path(args.xml_file).read_text(encoding="utf-8-sig")
        print(encode_pob_xml(xml_text))
        return

    pob = HeadlessPoB()
    try:
        if args.cmd == "stats":
            xml_text = load_xml(args.source)
            stats = pob.get_stats(xml_text, "stats", include_full=args.full)
            print(json.dumps(stats, ensure_ascii=False, indent=2))
        elif args.cmd == "diff":
            base_xml = load_xml(args.base)
            other_xml = load_xml(args.other)
            base_stats = pob.get_stats(base_xml, "base")
            other_stats = pob.get_stats(other_xml, "other")
            print(json.dumps({
                "base": base_stats["meta"],
                "other": other_stats["meta"],
                "diff": _compute_diff(base_stats, other_stats),
            }, ensure_ascii=False, indent=2))
        elif args.cmd == "eval":
            xml_text = load_xml(args.source)
            lua_code = Path(args.file).read_text(encoding="utf-8-sig") if args.file else args.code
            pob.set_global_str("__INPUT_XML__", xml_text)
            pob.exec_lua("__loadXML__(__INPUT_XML__, 'eval')")
            pob.exec_lua(lua_code)
    finally:
        pob.close()


if __name__ == "__main__":
    main()
