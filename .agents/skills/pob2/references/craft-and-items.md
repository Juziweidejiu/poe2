# PoE2 `1.0` Item Inspection & Crafting Solver (`pob2 item` / `pob2 craft`)

## 1. Equipment & Unique Database (`pob2 item`)
```powershell
# Inspect mod pool, open prefix/suffix slots, and PoE2 1.0 legality/advisories
pob2 item inspect [--slot S | --text "<txt>" | --file f] [--base B] [--ilvl 82]

# Rank unique items for a slot (JSON output key: `results`)
pob2 item db --slot S [--sort CombinedDPS|TotalEHP] [--limit 15] [--no-sanctified]
```

## 2. PoE2 `1.0` Crafting Solver (`pob2 craft`)
> **Flag Contract**: Crafting target mods use repeatable `--want` (v2 `plan-v2`/`next-v2` accept `--want`, `--flex`, or both; NEVER `--target`, which selects the daemon build slot `main`/`ref`).

```powershell
# Standalone base summary works via `--base` without clipboard text
pob2 craft inspect [--text "<txt>" | --file f | --base B [--ilvl 82]]

# Single-step hit probability or full outcome breakdown (supports --quality <0..50> --catalyst <tag> for Omen of Catalysing Exaltation)
pob2 craft odds --base "<Base>" --ilvl 82 (--want "T1 Spell Damage" [--want ...] | --outcomes) [--lever L] [--omen O] [--quality 20 --catalyst caster]

# Multi-step MDP crafting route from a base item (supports Buy-vs-Craft `--buy-price`)
pob2 craft plan --base "<Base>" --ilvl 82 --want "<mod>" [--want ...] [--base-cost 2] [--buy-price P] [--exclude X]

# Optimal next action on an existing rare/magic item (`--protect-existing` guards current keeper mods)
pob2 craft next (--text "<txt>" | --file f) --want "<mod>" [--want ...] [--protect-existing] [--buy-price P]

# Standalone Hypergraph SSP v2 solver (recommended default: 29-bit model with Catalysing/Greater Exalt, Abyss Mark isolation, per-side Whittling+Erasure, Omen of Light, Boss Omens, --open-prefix/--open-suffix, --magic-seed-buyout, smart flex --auto-target, and decision-tree missBranches)
pob2 craft plan-v2 --base "<Base>" --ilvl 82 [--auto-target --slot "<Slot>" [--target main]] [--want "<mod>"]... [--flex "[K:]<a|b>"]... [--open-prefix N] [--open-suffix N] [--base-cost N] [--compare-market [--base-rarity normal|magic|any]] [--buy-price P] [--fractured-buyout P [--fractured-target "<mod>"]] [--magic-seed-buyout P] [--jackpot] [--jackpot-resale <id>=<ex>] [--compare-v1]
pob2 craft plan-v2 --base "<Base>" --ilvl 82 --want "T2 maximum Life" --flex "2:T1 Fire Resistance|T1 Cold Resistance|T1 Lightning Resistance"
pob2 craft next-v2 (--text "<txt>" | --file f | --clipboard) [--want "<mod>"]... [--flex "[K:]<a|b>"]... [--open-prefix N] [--open-suffix N] [--base-cost N] [--compare-market [--base-rarity normal|magic|any]] [--buy-price P] [--fractured-buyout P [--fractured-target "<mod>"]] [--magic-seed-buyout P] [--jackpot] [--compare-v1]

# Custom playbook Monte Carlo verifier & stateful offline workbench emulator
pob2 craft verify-playbook (--file playbook.json | --text '<json>') [--sims 1000] [--seed 42] [--compare-v2]
pob2 craft emulate <start|hover|apply|inspect> [--session path] [--base "<Base>" --ilvl 82] [--lever L] [--omen O]... [--quality 20 --catalyst tag]
```

## 3. PoE2 `1.0` Crafting Legality, Affix Shifts & Clipboard Guardrails
- **Tier Order & Currency Floors (`0.2.1+`)**:
  - `T1` is the **strongest** tier (`0.2.1+` convention).
  - Greater / Perfect orb minimum mod-level floors: Transmutation & Augmentation `55 / 70`; Regal, Exalted & Chaos `35 / 50`.
  - Orb of Alchemy accepts **Normal (white) items only** and upgrades directly to a 4-mod Rare.
- **Hard Quality Cap (`50%`) & `Essence of the Breach`**:
  - The hard cap on item quality is now **`50%`** (previously `40%`), applying **only to quality on the item itself** (excluding external sources such as Gemling quality grants).
  - **`Essence of the Breach`** applies **`+20%` to Maximum Quality as a Fractured Modifier** (also occupying the item's sole `Crafted` slot).
- **Fracturing Orb, `Crafted` & `Desecrated` Slot Limits**:
  - **Fracturing Orb** requires a Rare item with **at least 4 Fracturable Modifiers** (previously any 4 modifiers).
  - **`Desecrated` modifiers explicitly CANNOT be Fractured** (and do not count toward the 4-fracturable-mod threshold; max 1 `Desecrated` mod independently; Focus `'Of Amanamu'` desecrated suffix `+1–2` Minion Skills replaced by an **`Amanamu's` Prefix** `+1` all Minion Skills; Bleeding/Incision Desecrated outcomes removed; Wand Desecrated Bleed magnitude replaced by `74–89%` increased DoT).
  - Maximum **1 `Crafted` mod slot** per item (Essences, Verisium Alloys, Liquid Emotions); a **Fractured** Crafted mod permanently occupies that slot (visually differentiated in `1.0`).
  - Conquerors castle treasury reforging material replaces unwanted modifiers with random Fractured modifiers.
- **Alloys, Fluxes & Bench (`1.0`)**:
  - Reforging Bench is renamed to **`Forgemaster's Bench`**.
  - **`Chilling Flux`**, **`Blazing Flux`**, **`Crackling Flux`**, and **`Void Flux`** each transform **a single random modifier** to their corresponding type (can no longer create multiple modifiers of the same type).
  - **`Celestial Alloy`** on Martial Weapons now grants **`5–8%` increased Critical Hit Chance** (previously Attack Speed); **`Swift Alloy`** on Belts **no longer grants `0.75–1` Flask Charges per second**. `Omen of Sinistral/Dextral Crystallisation` explicitly apply to Alloys as well.
- **Spell Gear, Martial Weapons, Gloves, Shields & Belts (`1.0`)**:
  - **Wand / Staff / Focus / Sceptre Gem-Level Prefixes & Caster `more` Damage**: Verified against unpacked `1.0` `Data/ModItem.lua`, **Wand** (`+1–+3` all Spell / `+4` single-element), **Staff** (`+1–+4` all Spell / `+5` single-element), **Focus** (`+1` all Spell, was up to `+2`; plus **`Amanamu's`** `+1` all Minion replacing `'Of Amanamu'` desecrated suffix), and **Sceptre** (`+1–+4` all Minion) gem-level modifiers all moved **from Suffix (now weight 0) to Prefix** (unique `Sunsplinter` grants `+2/+1/+1` Fire/Cold/Lightning skills at random). Prefixes on **Wands / Staves / Foci** granting `increased` Spell or typed damage changed to **`more`** damage (Wands pure `20–57%` / hybrid `9–28%` + Mana; Staves pure `32–99%` / hybrid `11–40%` + Mana; Foci `10–21%`), with new caster suffixes added on Wands/Staves (Curse/Exposure/Withered/Decay/Spell +2 Projectiles/max Elemental Infusions/Power Charge) and Sceptres (Puppet Master Surpassing chance).
  - **Martial Weapons & Gloves**: Martial Weapon crit affixes changed to **local `increased Critical Hit Chance`** (T1 **`57–66%`**; `of Unmaking` `35–40%`); **Gloves** no longer roll Critical Damage Bonus and now roll **Critical Hit Chance**. Two-handed Martial Weapons deal ~`1.3x` 1H damage (~`9%` lower flat added damage mods).
  - **Shields Split**: Split into **`Tower Shields`**, **`Crest Shields`**, and **`Targes`** (all three plus **`Bucklers`** count as Shields); **`Targes`** grant **Parry** instead of Raise Shield.
  - **Belts & Base Renames**: Belt implicits grant **`+1–2` Charm Slots** (was `+1–3`; global cap `6`; weapon `Rune of Liberation` `+1`), Belts gain Flask Charges/s prefixes (`+0.56–0.62/s` T1; Fine Belt implicit `0.25–0.33/s`; Rawhide/Linen Belt `30–40%` Flask recovery). `Sword Spear` renamed to **`Bladed Spear`**.
- **Removed / Unobtainable Tools & Omens**:
  - Orb of Scouring, Orb of Alteration, Homogenising Omens, and Recombinator do **not** exist in live PoE2 `1.0`.
  - Patch `1.0` additionally makes **4 Ritual Chaotic Omens** unobtainable: `Omen of Chaotic Rarity`, `Omen of Chaotic Quantity`, `Omen of Chaotic Monsters`, `Omen of Chaotic Effectiveness`.
  - Respect resistance override lines and **`Sanctified` (`0.78x–1.22x`)** roll bounds.
- **Augments, `Fox Idol` & Socket-Bound Runes (`1.0`)**:
  - **`Fox Idol`** socketed in Body Armour **no longer activates its own Bonded modifier** (still activates Bonded mods on *other* Idols in that Body Armour; the importer retains backward compatibility for legacy `0.5.5` localized/item text).
  - **`Aldur's Legacy` Runes** (+7 new) and `Astrid's Creativity` are **Socket-Bound** (cannot overwrite or socket into Martial Artist Runic Meridian Tattoos; cannot socket into the same Unique they came from). `Rune of Acrobatics` -> **`Rune of Liberation`** (`+1` Charm Slot in Weapon); `Legacy of Lifesprig` reworked (`200` Mana spent -> next plant skill Overgrown, was `+2` Spell Skills); `Legacy of Kingsguard` disabled; `Vision Runes` unobtainable; `Soul Core of Quipolatl` limited to 1; new `Soul Core of Vizoma`.
- **Jewels (`63` Sockets / `-30%` Radius) & Unpack Boundary**:
  - Passive tree has **63 Jewel Sockets** behind Notables/connectors (removed from main attribute highways; `/reclaimjewels`), and **all Radius Jewels** (including Uniques & existing copies) have **`-30%` radius** (`Against the Darkness` Notable Spirit `+6–8`).
  - Crit Chance, Poison/Bleed/Blind/Daze/Incision chance, weapon/skill-specific Crit Damage Bonus, and weapon-specific Attack Speed are removed from Jewel pools (universal Attack Speed, Crit Damage Bonus, and Crit Ailment Effect roll on all jewel types; `Ancient Potent/Ancient Liquid Contempt` `+1 Prefix/Suffix` count as Fractured; `Ancient Potent Liquid Melancholy` upgrades Time-Lost radius to Large with `25%` reduced small passive effect).
  - **Weight-Snapshot Boundary**: PoB2 `1.0` `Data/` is unpacked in `v0.26.0`, while empirical `1.0` `ModsView` weight snapshots are not yet re-measured; `pob2 craft` applies `1.0` legality advisories over current verified weight snapshots.
- **Legacy `0.1` `stale-base` Warning**:
  - Bases carrying removed `0.1` prefixes (`Expert ...`, `Advanced ...`, e.g., `Expert Hexer's Robe`) emit a structured `stale-base` warning and must not be treated as live `1.0` bases.
- **Tri-Realm Clipboard Parsing (`intl` / `tw` / `cn`)**:
  - CN/TW localized prefixes (`该装备的`, `此物品的`, `該裝備的`, `此裝備的`, `此物品的`) are normalized before tier matching, and numeric values determine exact `displayTier` / `modId`.
  - Localized Map Device Tablet bases (`INTL: Tablet` / `TW: 碑牌` / `CN: 石板`, e.g., `驱灵仪式石板`) and Sekhema Relic bases are supported natively; inspect tablet charge boundaries and strategies in `references/trade-and-tablets.md`.

## 4. Crafting Order & Reversibility (read `references/craft-playbook.md`)

> 做装先定序再动手：**先锁后做、先独占后共享、先可撤销后不可撤销**；50/50、神圣石、圣化/瓦永远放最后。

- **Desecration unveil pool**: without a boss omen (`Liege` / `Blackblooded` / `Sovereign`) the Well of Souls unveils 3 choices from **normal + desecrated mods** (`Omen of Abyssal Echoes` rerolls once and stacks with `Sinistral/Dextral Necromancy`); boss omens guarantee **1 of the 3 choices** comes from that boss's desecrated pool while the other 2 draw from the combined pool. `Omen of Light` + `Orb of Annulment` deterministically removes a missed desecrated mod (`100%`), making the bone loop reversible.
- **Quality window (`1.0.0`)**: item quality hard cap is **50%** (was 40%); **`Essence of the Breach`** (`+20% to Maximum Quality`, prefix) now applies as a **Fractured Modifier** (permanently occupying the fractured/prefix slot rather than being removable after filling quality). `Omen of Catalysing Exaltation` consumes all quality per use (empirical weight boost `1 + 0.20 * Q` up to 20%, then `5 + 0.12 * (Q - 20)` above 20%; use `--quality`/`--catalyst` on `craft odds`), so refill before each boosted attempt and apply the final quality tag last.
- **Whittling vs Erasure**: `Omen of Whittling` removes the **lowest required_level** mod (safe only while that mod is junk). It **stacks with** `Sinistral/Dextral Erasure` on the same Chaos Orb: Craft of Exile PoE 2 0.5.5.5 consumes both (`OmenOnChaosLowestLevelMod` is not mutually exclusive with `OmenOnChaosPrefix`/`Suffix`), skips fractured and off-side affixes, then removes the side's lowest required_level mod (equal levels are uniform), so the side choice is deterministic. Plain `Sinistral/Dextral Erasure` + Chaos also protects a completed opposite side (deterministic when the target side has only 1 removable mod).
- **Essence/Alloy vs crafted slot**: one `Crafted` mod per item — apply the guaranteed keeper (e.g. `Perfect Essence of the Mind`) last; incompatible or conflicting omens are rejected with `POE2-INVALID-ARGS`.
