# PoE2 `1.0` Trade2 (`securable` Lock), Tri-Realm Auth, Endgame & Map Device Tablets

## 1. Trade2 Commands & Behavioral Rules (`pob2 trade`)
> **Global Iron Law**: ALL PoE2 Trade2 links, live searches, recommendations, and tablet queries hard-lock **Instant Buyout (`query.status.option = "securable"`)**. In-Person whisper listings are permanently disabled; never ask for or expose `--status` overrides.

- **Live Snapshot Only (Zero `.md`/Note Reuse)**: NEVER write `pob2 trade` listings or price quotes into `.md` files/notes to reuse across later turns or time windows. Whenever the user asks again to check the market, compare prices, or recommend gear upgrades, always re-run `pob2 trade` live; never read saved files or prior conversation history as current market state.

### `pob2 trade link` (L0 / Anonymous Weight-Sorted Buyout Link)
```powershell
pob2 trade link --slot S [--league L] [--budget N --currency exalted|divine] [--min-weight W] [--no-check]
```
- Computes PoB2 stat weights (all enabled skills if none ticked for Full DPS) and generates a Trade2 `?q=` link sorted by weight with `status.option="securable"` locked.
- Makes no request to the trade site: the league is `--league` or the bundled Trade2 metadata's, and listings are not counted (`--no-check` is accepted and changes nothing). Open the link in a browser logged into `pathofexile.com`.
- **Locking**: weight generation runs in the daemon and blocks other calls on that build slot until complete (seconds; longer on large builds).
- **Darkness vs Rage Guardrail (`--include-rage`)**: When the loaded build actively uses `1.0` Darkness (e.g. Assassin `Dark Fortune` / `Eclipse` / `Conceal`), `pob2 trade link|search|recommend` and `pob2 skills supports` automatically filter Rage-gaining stats/supports (such as `stat_2709367754` / `stat_3292710273` on `Heart of the Well` or `Rage I-III`) and tag/demote conflicting listings (`[Darkness Conflict]`, or `[Rage@Str>=200]` for `Meginord's Girdle`); pass `--include-rage` to override.

### `pob2 trade recommend` (Live Top-N PoB2 Slot Evaluation)
```powershell
pob2 trade recommend --slot S [--league L] [--budget N --currency exalted|divine] [--ehp-weight 0.5] [--fetch 20] [--limit 5]
```
- Requires `POB2_POESESSID` in environment (NEVER pass cookies via CLI argv) for full Authenticated L1 (`weight <= 160`); degrades gracefully when unauthenticated or expired (see Section 2).
- Trade2 sorts by PoB2 weight; the top `--fetch` listings are swapped into `--slot S` and evaluated inside PoB2 in batches of 10 (holding the daemon slot meanwhile) to return upgrades and best listing per base.
- **Scope disclosure**: explicitly tell the user it evaluates only those top `--fetch` listings, not the entire market.
- **Choosing `--ehp-weight` explicitly (NEVER leave default silently)**:
  - Survival-first user priority -> `1` to `2`
  - Damage-first user priority -> `0` to `0.25`
  - Otherwise infer from the build (thin EHP / uncapped resistances -> higher weight). If unsure, run `0.5` and `1` and compare. Always state which `--ehp-weight` was used and why; DPS% and EHP% deltas are reported either way.

## 2. Tri-Realm `POB2_*` Auth, Host Allowlists & Graceful Degradation
| Realm | Env Variable (never CLI argv) | Strict Host Allowlist | Without Cookie / On `401`/`403` |
| :--- | :--- | :--- | :--- |
| `intl` / `tw` | `POB2_POESESSID` (compat `POB2_POE_COOKIE`, temporary) | `www.pathofexile.com` / `pathofexile.tw` | Degrades to Guest L1 (`count <= 45` + local 24-dim rerank) + L0 `securable` link |
| `cn` | `POB2_CN_POESESSID` (never legacy `POE2_CN_POESESSID`) | `poe.game.qq.com` | Degrades to L0 `securable` link (`0` live Search calls) |

- Cookies are sent ONLY to their realm's allowlisted host (keep `POB2_PROXY` trusted), scrubbed from process env immediately after load (`delete process.env.*`), and redacted from all logs/errors/JSON.
- **Expired Configured Cookie Notice**: When a user-configured cookie (`POB2_POESESSID`, `POB2_POE_COOKIE`, or `POB2_CN_POESESSID`) returns `401`/`403`/login-required, the CLI emits an explicit one-line warning (both JSON `warnings[]` and Markdown, zero cookie echo) prompting a refresh while degrading cleanly; when no cookie was configured, zero cookie-expiry warning is emitted.
- **Bundled Trade2 Metadata**: Tri-realm `{intl,tw,cn}_{leagues,items,stats}.json` metadata ships bundled under `assets/ssot/data/trade2_meta` alongside the `pob2` binary (zero extra setup required for `--offline` or fallback mode); set `POB2_META_FIXTURE_DIR` only if you want to override it with a custom snapshot directory.

## 3. Map Device Tablets (`pob2 tablet`) & Sekhema Relics
```powershell
pob2 tablet plan [--strategy breach|ritual|abyss|delirium|expedition|boss|temple|xp|safe] [--slots 1..6] [--budget starter|mid|endgame] [--realm intl|tw|cn] [--build <file> | --target <slot>]
pob2 tablet inspect (--text "<txt>" | --file f) [--realm intl|tw|cn] [--price]
pob2 tablet regex [--realm intl|tw|cn] [filters...]  # Hard-capped <= 50 Unicode runes
pob2 relic plan [--pool <path> [--bench-iterations N]] [--realm intl|tw|cn] [--shape <shape>] [--stat <expr>] [--budget N] [--currency exalted|chaos|divine]
pob2 regex waystone [--avoid "<词>" | --list] [--min-quant N] [--min-pack N] [--realm intl|tw|cn] [--max-chars 50]  # Does not use --target; <= 50 chars, decoy-safe
```
- **8 Tri-Realm Tablet Bases** (`INTL: Tablet` / `TW: 碑牌` / `CN: 石板`):
  - `Irradiated Tablet` (`輻照碑牌` / `能量辐照石板`), `Breach Tablet` (`裂痕碑牌` / `裂隙石板`), `Ritual Tablet` (`祭祀碑牌` / `驱灵仪式石板`), `Delirium Tablet` (`譫妄碑牌` / `惊悸迷雾石板`), `Expedition Tablet` (`探險碑牌` / `先祖秘藏石板`), `Abyss Tablet` (`深淵碑牌` / `深渊石板`), `Overseer Tablet` (`總督碑牌` / `霸主石板`), `Temple Tablet` (`神廟碑牌` / `神庙石板`).
- **Elastic Map Device Slots (`--slots 1..6`)**:
  - Do not hardcode 3 tablet slots across patches (`0.5.5`/`1.0`); pass `--slots <N>` when the player has unlocked a specific number of Map Device slots, or let `--waystone-mods` derive the default. `--unique-map` and `--tower` emit non-blocking contextual hints.
- **Full-Charge Trade Filter Guard (CRITICAL)**:
  - Standard tablets and 6 unique tablets max at `10` uses (`pseudo.pseudo_number_of_uses_remaining min=10`).
  - **4 Unique Tablets are natively 1-use** — NEVER lock `uses >= 10` (returns 0 listings); lock `min=1`:
    - `Mastered Domain` (`主宰領地` / `疆域主宰`), `The Grand Project` (`偉大計劃` / `宏伟计划`), `Visions of Paradise` (`天堂異象` / `乐园幻象`), `Unforeseen Consequences` (`始料未及的後果` / `无常因果`).
- **Reverse-Better Rolls**:
  - `Wraeclast Besieged` (negative `reduced Pack Size` increases pack size), `Clear Skies` (higher positive `reduced Deliriousness` is safer), `Freedom of Faith` (lower Tribute cost increase is better).
- **Anti-Fabrication (`R-10` & Sekhema Relics)**:
  - Tablet/Relic crafting mod weights (`DropChance=1`) are undisclosed; NEVER fabricate roll probabilities.
  - Sekhema Relics (`Urn`, `Amphora`, `Vase`, `Seal`, `Coffer`, `Tapestry`, `Incense`): there is **no built-in sample pool**. Calling `pob2 relic plan` **without `--pool`** returns **only** the tri-realm `securable` Trade2 shortlink and `queryPayload` (zero board packing; `--bench-iterations` without `--pool` exits `1` with `POE2-INVALID-ARGS`). Pass `--pool <file>` (JSON `{board: {rows, cols, legalCells}, relics: [{id, width, height, score}]}` with the player's own relics and scores) to solve 2D exact-cover board packing alongside the Trade2 link; report unmodeled mechanics honestly rather than fabricating values.

## 4. PoE2 `1.0` Conquerors of Wraeclast & Endgame Atlas Rules
- **Challenge League (`Conquerors of Wraeclast`)**: Launches with **Standard**, **Hardcore**, **Solo Self-Found (SSF)**, and **Private League** variations; **Hardcore** variations are parented to **Standard Conquerors of Wraeclast** (dying in HC continues in Standard Conquerors of Wraeclast). Early Access league character creation is closed (existing EA characters/items remain accessible).
- **Core Atlas Tree Rebuilt (`75` Points)**: The Core Atlas Tree has been completely recreated with fewer nodes and optional multi-choice difficulty nodes, requiring **`75` points** to fully allocate. Points now come **only from Fortress maps with Icons or quest objectives** (supply far exceeds 75; previous auto-complete fortress point mechanics are removed).
- **Pinnacle Boss Points (`6 -> 3`)**: Defeating League Pinnacle Bosses now awards **3** Atlas Passive Points for their respective tree (previously `6`); **Expedition** is unaffected.
- **5 Boss Fragments Decoupled from Tablet Waystone Quantity**: Drop chances for `Ancient Crisis Fragment`, `Faded Crisis Fragment`, `Weathered Crisis Fragment`, `Origin Cradle`, and `Origin Spark` **no longer scale** with the Tablet `increased Waystones found in Area` modifier (they still scale with Waystone drop chance on Waystones themselves).
- **Real-Time Commander Waystone Clearing**: Conquerors of Wraeclast introduces 3 endgame factions, 100+ conquerable castles (faction-held castles act as Atlas launch points), and a real-time **Commander** system where assigning troops and **Waystones** sends armies to clear Atlas maps and collect rewards.
- **6 Fail-on-Death Maps**: Cannot be repeated on death — `The Jade Isles`, `Sacred Reservoir`, `Derelict Mansion`, `Sealed Vault`, `The Patriarch Halls`, and `The Matriarch Halls`.
- **Waystone UI & League Drop Changes**:
  - Waystone item popups now display the **target area monster level**.
  - Simulacrum Splinters are no longer withheld until Delirium encounter end; Ancient modifiers no longer appear in City Biomes; Amanamu's Void Omens are chance-based (was `100%`) and Abyssal Omens scale with quantity; 4 Ritual Chaotic Omens (`Chaotic Rarity`/`Quantity`/`Monsters`/`Effectiveness`) are unobtainable.
  - Master updates: Doryani (`Dam the River` adds Azmeri Spirits influencing Rares; `Archaic Corruption` adds `13%` extra Essence corruption; `Head of the Snake` & `Stitch the Flesh` text clarified); Jado (`Eastern Knowledge` replaced by `Secrets of the Azmeri`; `Stolen Relics` uses an `Ornate Strongbox`).
- **`1.0` Waystone & Tablet Verification**: Inspect current Waystone brick keys via `pob2 regex waystone --list --realm <intl|tw|cn>` and query `pob2 ground -q "atlas" -q "waystone"` for verified `1.0` mechanics; report any unmodeled post-`1.0` Waystone or Tablet modifier honestly as `[PoB2未模拟]`.
