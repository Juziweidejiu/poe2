from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ParsedItem:
    raw_pob_text: str
    name: str
    base_type: str
    detected_slot: str | None
    item_iir: float
    is_translated: bool
    warnings: list[str] = field(default_factory=list)


_SLOT_CLASS_MAP: list[tuple[tuple[str, ...], str]] = [
    (("boots", "靴", "鞋"), "Boots"),
    (("gloves", "手套", "护腕", "護腕"), "Gloves"),
    (("ring", "戒指"), "Ring 1"),
    (("amulet", "项链", "項鍊", "护身符", "護身符"), "Amulet"),
    (("helmet", "头盔", "頭盔", "兜帽"), "Helmet"),
    (("body armour", "胸甲", "护甲", "護甲"), "Body Armour"),
    (("belt", "腰带", "腰帶"), "Belt"),
    (("shield", "focus", "buckler", "quiver", "盾", "箭袋", "法器"), "Weapon 2"),
    (("two hand", "bow", "quarterstaff", "crossbow", "staff", "one hand", "wand", "sceptre", "dagger",
      "claw", "spear", "flail", "sword", "axe", "mace", "双手", "雙手", "单手", "單手", "弓", "法杖",
      "短杖", "细杖", "弩", "矛", "匕首", "爪", "剑", "斧", "锤"), "Weapon 1"),
]
_BASE_KW_MAP: list[tuple[tuple[str, ...], str]] = [
    (("boots", "greaves", "shoes", "slippers", "sabatons", "靴", "鞋"), "Boots"),
    (("gloves", "gauntlets", "bracers", "mitts", "wraps", "cuffs", "手套", "护腕", "護腕"), "Gloves"),
    (("ring", "戒指"), "Ring 1"),
    (("amulet", "项链", "項鍊", "护身符", "護身符"), "Amulet"),
    (("helmet", "helm", "crown", "mask", "hood", "circlet", "cap", "头盔", "頭盔", "兜帽", "面具", "皇冠"), "Helmet"),
    (("body armour", "plate", "jacket", "robe", "coat", "vest", "cuirass", "regalia", "mail",
      "brigandine", "garb", "mantle", "raiment", "胸甲", "战甲", "法袍"), "Body Armour"),
    (("belt", "sash", "腰带", "腰帶"), "Belt"),
    (("shield", "targe", "buckler", "focus", "quiver", "盾", "箭袋", "法器"), "Weapon 2"),
    (("greatsword", "sword", "axe", "mace", "maul", "bow", "quarterstaff", "crossbow", "staff", "wand",
      "sceptre", "dagger", "claw", "spear", "flail", "khanda", "双手", "弓", "法杖", "短杖", "细杖",
      "弩", "矛", "匕首", "爪", "巨剑", "战斧"), "Weapon 1"),
]
_FALLBACK_BASES = {
    "Boots": "Iron Greaves", "Gloves": "Suede Bracers", "Ring 1": "Gold Ring", "Amulet": "Crimson Amulet",
    "Helmet": "Iron Helm", "Body Armour": "Plate Vest", "Belt": "Rawhide Belt",
    "Weapon 1": "Broad Greatsword", "Weapon 2": "Splintered Tower Shield",
}
_CN_RARITY = {"普通": "Normal", "魔法": "Magic", "稀有": "Rare", "传奇": "Unique", "傳奇": "Unique",
              "normal": "Normal", "magic": "Magic", "rare": "Rare", "unique": "Unique"}
_TRADE_RARITY = {0: "Normal", 1: "Magic", 2: "Rare", 3: "Unique"}


def _clean_tags(s: str) -> str:
    return re.sub(r"\[([^\]]+)\]", r"\1", re.sub(r"\[([^\]|]+)\|([^\]]+)\]", r"\2", s))


def read_clipboard() -> str:
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; Get-Clipboard -Raw"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5,
        )
        if res.returncode == 0 and res.stdout:
            return res.stdout
    except Exception:
        pass
    import tkinter as tk
    root = tk.Tk()
    root.withdraw()
    try:
        return root.clipboard_get()
    finally:
        root.destroy()


def extract_item_iir(text: str) -> float:
    total = sum(float(m.group(1)) for m in re.finditer(r"(\d+(?:\.\d+)?)%\s*increased\s+Rarity\s+of\s+Items\s+found", text, re.I))
    for m in re.finditer(r"(?:增加|提高)\s*(\d+(?:\.\d+)?)%\s*找到的物品稀有度|找到的物品稀有度(?:增加|提高)\s*(\d+(?:\.\d+)?)%", text):
        total += float(m.group(1) or m.group(2))
    return total


def _match_kw(text: str, table: list[tuple[tuple[str, ...], str]]) -> str | None:
    low = text.lower()
    for kws, slot in table:
        for kw in kws:
            if (re.search(rf"\b{re.escape(kw)}\b", low) if kw.isascii() else kw in low):
                return slot
    return None


def detect_slot(text: str, base_type: str = "") -> str | None:
    for line in text.splitlines()[:8]:
        if (m := re.match(r"^\s*(?:Item Class|物品类别|物品種類)\s*[:：]\s*(.+)$", line.strip(), re.I)):
            if (slot := _match_kw(m.group(1), _SLOT_CLASS_MAP)):
                return slot
    if base_type and (slot := _match_kw(base_type, _BASE_KW_MAP)):
        return slot
    return _match_kw("\n".join(text.splitlines()[:6]), _BASE_KW_MAP)


def trade2_listing_to_pob(entry: dict[str, Any]) -> ParsedItem:
    item = entry["item"] if isinstance(entry.get("item"), dict) else entry
    raw_rarity = item.get("rarity")
    rarity = raw_rarity.strip().title() if isinstance(raw_rarity, str) and raw_rarity.strip() else _TRADE_RARITY.get(item.get("frameType", 2), "Rare")
    name = _clean_tags(str(item.get("name") or "")).strip()
    base_type = _clean_tags(str(item.get("baseType") or item.get("typeLine") or "")).strip()
    lines = [f"Rarity: {rarity}"] + ([name] if rarity in ("Rare", "Unique") and name else []) + ([base_type] if base_type else [])
    prop_map = {"Quality": "Quality", "Armour": "Armour", "Evasion Rating": "Evasion", "Evasion": "Evasion",
                "Energy Shield": "Energy Shield", "Physical Damage": "Physical Damage",
                "Critical Strike Chance": "Critical Strike Chance", "Attacks per Second": "Attacks per Second", "Spirit": "Spirit"}
    for prop in item.get("properties") or []:
        pname, vals = _clean_tags(str(prop.get("name") or "")).strip(), prop.get("values") or []
        if pname in prop_map and vals:
            v = _clean_tags(str(vals[0][0])).strip()
            lines.append(f"{prop_map[pname]}: {v.lstrip('+').rstrip('%') if pname == 'Quality' else v}")
    if item.get("ilvl"):
        lines.append(f"Item Level: {item['ilvl']}")
    imp_block = (
        [f"{{enchant}}{_clean_tags(str(m)).strip()}" for m in item.get("enchantMods") or []]
        + [f"{{rune}}{_clean_tags(str(m)).strip()}" for m in item.get("runeMods") or []]
        + [_clean_tags(str(m)).strip() for m in item.get("implicitMods") or []]
    )
    lines.extend([f"Implicits: {len(imp_block)}", *imp_block])
    lines.extend(f"{{fractured}}{_clean_tags(str(m)).strip()}" for m in item.get("fracturedMods") or [])
    lines.extend(_clean_tags(str(m)).strip() for m in item.get("explicitMods") or [])
    lines.extend(f"{{desecrated}}{_clean_tags(str(m)).strip()}" for m in item.get("desecratedMods") or [])
    if item.get("corrupted"):
        lines.append("Corrupted")
    raw_pob = "\n".join(lines)
    return ParsedItem(raw_pob, name or base_type, base_type, detect_slot(raw_pob, base_type), extract_item_iir(raw_pob), False, [])


_CN_MOD_RULES: list[tuple[re.Pattern[str], str]] = [(re.compile(p), t) for p, t in (
    (r"^\+(\d+)\s*最大生命$", "+{0} to maximum Life"), (r"^\+(\d+)\s*最大魔力$", "+{0} to maximum Mana"),
    (r"^\+(\d+)\s*最大能量护盾$", "+{0} to maximum Energy Shield"), (r"^\+(\d+)\s*护甲值?$", "+{0} to Armour"),
    (r"^\+(\d+)\s*闪避值?$", "+{0} to Evasion Rating"),
    (r"^(?:增加|提高)\s*(\d+)%\s*护甲与闪避$|^护甲与闪避(?:增加|提高)\s*(\d+)%$", "{0}% increased Armour and Evasion"),
    (r"^(?:增加|提高)\s*(\d+)%\s*护甲与能量护盾$", "{0}% increased Armour and Energy Shield"),
    (r"^(?:增加|提高)\s*(\d+)%\s*闪避与能量护盾$", "{0}% increased Evasion and Energy Shield"),
    (r"^(?:增加|提高)\s*(\d+)%\s*护甲值?$|^护甲值?(?:增加|提高)\s*(\d+)%$", "{0}% increased Armour"),
    (r"^(?:增加|提高)\s*(\d+)%\s*闪避值?$|^闪避值?(?:增加|提高)\s*(\d+)%$", "{0}% increased Evasion Rating"),
    (r"^(?:增加|提高)\s*(\d+)%\s*能量护盾$|^能量护盾(?:增加|提高)\s*(\d+)%$", "{0}% increased Energy Shield"),
    (r"^护甲值的?\s*(\d+)%\s*(?:也会)?套用至元素伤害$|^(\d+)%\s*的?护甲(?:也)?套用至元素伤害$", "{0}% of Armour also applies to Elemental Damage"),
    (r"^(?:增加|提高)\s*(\d+)%\s*移动速度$|^移动速度(?:增加|提高)\s*(\d+)%$", "{0}% increased Movement Speed"),
    (r"^(?:增加|提高)\s*(\d+)%\s*找到的物品稀有度$|^找到的物品稀有度(?:增加|提高)\s*(\d+)%$", "{0}% increased Rarity of Items found"),
    (r"^\+(\d+)%\s*(?:所有|全)元素抗性$", "+{0}% to all Elemental Resistances"),
    (r"^\+(\d+)%\s*火焰(?:与|和)冰霜抗性$", "+{0}% to Fire and Cold Resistances"),
    (r"^\+(\d+)%\s*火焰(?:与|和)闪电抗性$", "+{0}% to Fire and Lightning Resistances"),
    (r"^\+(\d+)%\s*冰霜(?:与|和)闪电抗性$", "+{0}% to Cold and Lightning Resistances"),
    (r"^\+(\d+)%\s*火焰抗性$", "+{0}% to Fire Resistance"), (r"^\+(\d+)%\s*冰霜抗性$", "+{0}% to Cold Resistance"),
    (r"^\+(\d+)%\s*闪电抗性$", "+{0}% to Lightning Resistance"), (r"^\+(\d+)%\s*混沌抗性$", "+{0}% to Chaos Resistance"),
    (r"^\+(\d+)\s*(?:全能力|全部能力值|所有属性)$", "+{0} to all Attributes"),
    (r"^\+(\d+)\s*力量$", "+{0} to Strength"), (r"^\+(\d+)\s*敏捷$", "+{0} to Dexterity"), (r"^\+(\d+)\s*智慧$", "+{0} to Intelligence"),
    (r"^(?:增加|提高)\s*(\d+)%\s*攻击速度$|^攻击速度(?:增加|提高)\s*(\d+)%$", "{0}% increased Attack Speed"),
    (r"^(?:增加|提高)\s*(\d+)%\s*施法速度$|^施法速度(?:增加|提高)\s*(\d+)%$", "{0}% increased Cast Speed"),
    (r"^(?:所有|全部)?近战技能(?:宝石)?等级\s*\+(\d+)$", "+{0} to Level of all Melee Skills"),
    (r"^(?:所有|全部)?攻击技能(?:宝石)?等级\s*\+(\d+)$", "+{0} to Level of all Attack Skills"),
    (r"^(?:所有|全部)?法术技能(?:宝石)?等级\s*\+(\d+)$", "+{0} to Level of all Spell Skills"),
    (r"^(?:所有|全部)技能(?:宝石)?等级\s*\+(\d+)$", "+{0} to Level of all Skills"),
    (r"^攻击附加\s*(\d+)\s*(?:到|至)\s*(\d+)\s*点?物理伤害$", "Adds {0} to {1} Physical Damage to Attacks"),
    (r"^附加\s*(\d+)\s*(?:到|至)\s*(\d+)\s*点?物理伤害$", "Adds {0} to {1} Physical Damage"),
    (r"^附加\s*(\d+)\s*(?:到|至)\s*(\d+)\s*点?火焰伤害$", "Adds {0} to {1} Fire Damage"),
    (r"^附加\s*(\d+)\s*(?:到|至)\s*(\d+)\s*点?冰霜伤害$", "Adds {0} to {1} Cold Damage"),
    (r"^附加\s*(\d+)\s*(?:到|至)\s*(\d+)\s*点?闪电伤害$", "Adds {0} to {1} Lightning Damage"),
    (r"^(?:增加|提高)\s*(\d+)%\s*物理伤害$|^物理伤害(?:增加|提高)\s*(\d+)%$", "{0}% increased Physical Damage"),
    (r"^(?:增加|提高)\s*(\d+)%\s*攻击元素伤害$|^攻击元素伤害(?:增加|提高)\s*(\d+)%$", "{0}% increased Elemental Damage with Attacks"),
    (r"^(?:增加|提高)\s*(\d+)%\s*元素伤害$|^元素伤害(?:增加|提高)\s*(\d+)%$", "{0}% increased Elemental Damage"),
    (r"^(\d+(?:\.\d+)?)%\s*的?物理(?:攻击)?伤害偷取生命$", "Leeches {0}% of Physical Damage as Life"),
    (r"^(\d+(?:\.\d+)?)%\s*的?物理(?:攻击)?伤害偷取魔力$", "Leeches {0}% of Physical Damage as Mana"),
    (r"^\+(\d+)\s*命中值?$", "+{0} to Accuracy Rating"), (r"^(?:增加|提高)\s*(\d+)%\s*暴击率$", "{0}% increased Critical Hit Chance"),
    (r"^\+(\d+)%\s*暴击伤害加成$", "+{0}% to Critical Damage Bonus"), (r"^\+(\d+)\s*精魂$", "+{0} to Spirit"),
    (r"^每秒回复\s*(\d+(?:\.\d+)?)\s*点?生命$", "Regenerate {0} Life per second"),
    (r"^(?:增加|提高)\s*(\d+)%\s*魔力回复率$", "{0}% increased Mana Regeneration Rate"),
    (r"^\+(\d+)%\s*格挡几率$", "+{0}% to Block chance"),
)]


def _translate_cn_mod(line: str) -> str | None:
    s = re.sub(r"(\d+(?:\.\d+)?)\s*\(\d+(?:\.\d+)?[-–]\d+(?:\.\d+)?\)", r"\1", line.strip())
    s = re.sub(r"\((\d+(?:\.\d+)?)[-–]\d+(?:\.\d+)?\)", r"\1", s).strip()
    tag = ""
    for cn_tag, pob_tag in (("(implicit)", ""), ("(基底)", ""), ("(enchant)", "{enchant}"), ("(附魔)", "{enchant}"),
                            ("(rune)", "{rune}"), ("(符文)", "{rune}"), ("(fractured)", "{fractured}"),
                            ("(破裂)", "{fractured}"), ("(desecrated)", "{desecrated}")):
        if s.lower().endswith(cn_tag):
            tag, s = pob_tag, s[: -len(cn_tag)].strip()
            break
    for pat, tmpl in _CN_MOD_RULES:
        if (m := pat.match(s)):
            return f"{tag}{tmpl.format(*(g for g in m.groups() if g is not None))}"
    return None


def _translate_cn_item(raw_text: str, fallback_slot: str | None) -> ParsedItem:
    sections = [sec.strip().splitlines() for sec in re.split(r"\n-{4,}\n", raw_text.strip()) if sec.strip()]
    rarity, name, base_type, ilvl, corrupted, translated_cnt = "Rare", "", "", "", False, 0
    headers, implicits, explicits, warnings, unknown_lines = [], [], [], [], []
    if sections:
        head = [ln.strip() for ln in sections[0] if ln.strip() and not ln.strip().startswith(("物品类别:", "物品类别：", "物品種類:"))]
        idx = 0
        if head and (mr := re.match(r"^(?:稀有度|稀 有 度|Rarity)\s*[:：]\s*(.+)$", head[0], re.I)):
            rv = mr.group(1).strip()
            rarity, idx = _CN_RARITY.get(rv.lower(), _CN_RARITY.get(rv, "Rare")), 1
        rem = head[idx:]
        if rarity in ("Rare", "Unique") and len(rem) >= 2:
            name, base_type = rem[0], rem[1]
        elif rem:
            base_type = rem[0]

    hdr_pats = ((r"^(?:品质|品質|Quality)\s*[:：]\s*\+?(\d+)%", "Quality: {0}"),
                (r"^(?:护甲值?|護甲值?|Armour)\s*[:：]\s*(\d+)", "Armour: {0}"),
                (r"^(?:闪避值?|閃避值?|Evasion(?: Rating)?)\s*[:：]\s*(\d+)", "Evasion: {0}"),
                (r"^(?:能量护盾|能量護盾|Energy Shield)\s*[:：]\s*(\d+)", "Energy Shield: {0}"),
                (r"^(?:精魂|Spirit)\s*[:：]\s*(\d+)", "Spirit: {0}"))
    seen_ilvl = False
    for sec in sections[1:]:
        clean_sec = [ln.strip() for ln in sec if ln.strip() and not ln.strip().startswith("{")]
        if not clean_sec or re.match(r"^(?:需求|Requirements)\s*[:：]?", clean_sec[0], re.I):
            continue
        for ln in clean_sec:
            if re.match(r"^(?:已污染|已腐化|Corrupted)$", ln, re.I):
                corrupted = True
            elif (mi := re.match(r"^(?:物品等级|物品等級|Item Level)\s*[:：]\s*(\d+)", ln, re.I)):
                ilvl, seen_ilvl = mi.group(1), True
            elif re.match(r"^(?:插槽|等级|力量|敏捷|智慧|Sockets|Level|Str|Dex|Int)\s*[:：]", ln, re.I):
                continue
            elif any((mh := re.match(hp, ln, re.I)) and (headers.append(ht.format(mh.group(1))) or True) for hp, ht in hdr_pats):
                continue
            elif seen_ilvl or re.search(r"[+\d%]", ln):
                if (tr := _translate_cn_mod(ln)):
                    translated_cnt += 1
                    is_imp = any(t in ln.lower() for t in ("(implicit)", "(基底)", "(enchant)", "(附魔)", "(rune)", "(符文)"))
                    (implicits if is_imp else explicits).append(tr)
                else:
                    unknown_lines.append(ln)

    slot = detect_slot(raw_text, base_type) or fallback_slot
    if re.search(r"[\u4e00-\u9fff]", base_type) or not base_type:
        fb_base = _FALLBACK_BASES.get(slot or "", "Iron Greaves")
        warnings.append(f"中文底材 '{base_type or '未知'}' 已回退为通用英文底材 '{fb_base}'")
        base_type = fb_base
    if re.search(r"[\u4e00-\u9fff]", name):
        name = "Translated Item"

    out = [f"Rarity: {rarity}"] + ([name] if rarity in ("Rare", "Unique") and name else []) + [base_type] + headers
    if ilvl:
        out.append(f"Item Level: {ilvl}")
    out.extend([f"Implicits: {len(implicits)}", *implicits, *explicits, *(["Corrupted"] if corrupted else [])])
    raw_pob = "\n".join(out)
    warnings.append(f"中文轻量转译: 成功转译 {translated_cnt} 条词缀, 未识别 {len(unknown_lines)} 行")
    if unknown_lines:
        warnings.append("未识别行: " + " | ".join(unknown_lines[:5]))
    return ParsedItem(raw_pob, name or base_type, base_type, slot, extract_item_iir(raw_pob), True, warnings)


def normalize_item_text(raw_text: str, fallback_slot: str | None = None) -> ParsedItem:
    text = raw_text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").strip()
    if text.lstrip().startswith("{"):
        try:
            parsed = trade2_listing_to_pob(json.loads(text))
            if not parsed.detected_slot and fallback_slot:
                parsed.detected_slot = fallback_slot
            return parsed
        except Exception as exc:
            return ParsedItem(text, "", "", fallback_slot, extract_item_iir(text), False, [f"JSON 解析失败: {exc}"])
    if re.search(r"[\u4e00-\u9fff]", text):
        return _translate_cn_item(text, fallback_slot)
    cleaned_lines = [_clean_tags(ln).strip() for ln in text.splitlines() if not ln.strip().startswith(("Note:", "Item Class:"))]
    cleaned = "\n".join(ln for ln in cleaned_lines if ln != "--------").strip()
    raw_lines = [ln for ln in cleaned.splitlines() if ln]
    rarity, name, base_type = "Rare", "", ""
    if raw_lines and raw_lines[0].lower().startswith("rarity:"):
        rarity, rem = raw_lines[0].split(":", 1)[1].strip().title(), raw_lines[1:]
    else:
        rem = raw_lines
    if rarity in ("Rare", "Unique") and len(rem) >= 2:
        name, base_type = rem[0], rem[1]
    elif rem:
        base_type = rem[0]
    return ParsedItem(cleaned, name or base_type, base_type, detect_slot(text, base_type) or fallback_slot, extract_item_iir(cleaned), False, [])
