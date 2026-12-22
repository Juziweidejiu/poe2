# 断言验证、全维度消融与本地记忆（PoE2 `1.0` `pob2`）

这份参考只在需要时读。四条命令各自解决一个具体问题：

## 1. `pob2 verify` —— 先预测，再验证

`what-if` 告诉你「变了多少」；`verify` 再检查「是否和你说的方向一致」。它跑的是同一个 CoW 事务（`apply=false`），所以回滚与 `verified` 证明与 `what-if` 完全一致。

```powershell
pob2 verify tree --node 33631 --deallocate --expect down
pob2 verify item --slot Gloves --file "gloves.txt" --expect up
pob2 verify gem --group 1 --gem-index 1 --gem-level 21 --expect up
pob2 verify config --config-key usePowerCharges --config-value false --expect flat
```

- `--expect up|down|flat` 必填；不写会直接报错，不会默认成某个方向。
- 判定指标默认取 `summary` 的主指标顺序（`FullDPS → CombinedDPS → MinionCombinedDPS → TotalDPS → TotalDotDPS → TotalEHP → Life`），可用 `--metric` 指定。
- `flat` 用绝对容差（默认 `1e-6`），`up`/`down` 用相对容差（`1e-4`），浮点噪声不会被当成涨跌。
- **预测不成立时命令仍 exit 0**，输出 `expectation.met=false` 和 `reason`。脚本要卡失败请加 `--fail-on-mismatch`（exit 1 / `POE2-EXPECT-MISMATCH`）。
- 红字闸门与 `what-if` 相同：`redTextGate.required=true` 时先问用户，再 `--red-text-ack <gateKey>`。

## 2. `pob2 ablate` —— 每项移除一次，排出损失

```powershell
pob2 ablate --kind node --top 10 --pairs 3
pob2 ablate --kind all --metric ehp --max-singles 60
pob2 ablate --kind node --dry-run          # 只列候选，不测量
```

- `loss` 是「没有这一项时损失多少」，**正数=损失**；负数表示移除反而变强（例如去掉了副作用）。
- 节点默认走批量 `eval_node_paths`（`mode=remove`）评估**单点孤立贡献**（无额外连带移除）；当引擎不支持批量接口时自动回退到串行 CoW，并默认按 40 点上限截断（`--max-singles` 可调）。宝石是「组内禁用」，不是删除组。
- 诚实标记必须一起读：`complete`（是否全部测到）、`qualityComplete`（且无跳过项/跳过对）、`skippedCandidates`。跳过率 >50% 时命令直接失败（`POE2-ABLATE-INCOMPLETE`），不会把残缺排名当结论。
- `--pairs K` 给两两交互：`interaction > 0` 表示两者一起移除比各自损失之和更痛（超加成）。
- `--kind all` 可能耗时数分钟：交互式问答先用 `--kind node`。

## 3. `pob2 knowledge` / `pob2 ground` —— `1.0` 事实卡范围、探针边界与本地记忆

```powershell
pob2 ground "<kw>" [--category C] [--limit 10] [--verify] # <15ms 无引擎机制卡查询；--verify 跑引擎常量探针
pob2 knowledge status                          # 事实卡按 official/manual/unverified 分级 + 记忆健康度
pob2 knowledge show flux                       # 某主题的事实卡（带出处）与记忆
pob2 knowledge remember --topic spirit --text "训练1 精魂 215" --command "pob2 summary"
pob2 knowledge promote <id> --evidence @evidence.json
pob2 knowledge forget <id>
pob2 knowledge audit --strict                  # 有缺出处/陈旧/无证据就 exit 1
```

- **PoE2 `1.0` 机制事实卡范围（`assets/data/mechanics_facts.json`，共 63 张只读随包卡）**：
  - **全部 63 张均已核销至 `patch_verified: "1.0.0"`**：已按 PoE2 `1.0.0` 官方英文更新说明与现网 PoB2 `v0.26.0`（`3d6df1a6`）原生 `TreeData/1_0` / `Data/*` / `Modules/*` 逐卡对齐（涵盖 10 职业/27 升华与 Duelist 3 武器套、6 章战役与异界 75 点/巅峰 3 点、Poison 4s/Necrotic Poison/Decay/Gas Cloud/最大充能球树上 +2→+1/Opening Blows/Bleeding 30%/Ignite 5s/Exposure -30%/Volatility 移除、Corrupted Blood/Impale 20 层/Withered DoT、6 咒符栏、Sorcery Ward 5,000 上限、Meta-Gem 触发率 `CalcTriggers.lua` 建模、护甲 10× 与先于抗性、闪避含非范围法术且 Acrobatics 已于 0.3 起移出天赋树、偏斜 40%/95%、偷取 1s/40k 上限、50% 物品品质硬上限与 Fractured `Essence of the Breach`、Fracturing Orb `>=4` 可分裂且渎灵不可分裂、63 珠宝槽与 `-30%` 半径，以及 Verglas/Verisium/Glacial Bolt 500ms 等 PoB2 未模拟边界）。
- **`fact_card_probes` 与 `TreeData/1_0` 探针边界**：
  - `pob2 ground "<kw>" --verify`（及远端 MCP `poe2_ground(verify=true)`）运行 `fact_card_probes` 断言，直连已安装 PoB2 `v0.26.0` 引擎的 `Modules/Data.lua`、`Modules/CalcTriggers.lua`、`Data/Misc.lua`、`Data/Gems.lua`、`Data/Skills/*.lua`、`Data/Essence.lua`、`Data/ModVeiled.lua`、`Data/CurrencyNames.lua`、`Data/QuestRewards.lua` 与 `TreeData/1_0/tree.lua` 输出 `[已核验]` / `[待复核]` / `[未探针]`。
  - 在原生 PoB2 `v0.26.0`（`TreeData/1_0` + `1.0` `Data/`）下，`activeEnginePatch` 与 `nativeEngineDataPatch` 均为 `"1.0"`；若宿主机仍装有旧版 `0.5.5` 引擎（或混合过渡期），探针仍向后兼容按原生数据版本双轨校验（显式传入 `--patch <ver>` 可强制覆写）。
- **查询引导（`ground` / `knowledge` / MCP `guide`）**：
  - 查 PoE2 `1.0` 机制边界或防 PoE1 脑补优先调 `pob2 ground "<kw>"`（MCP 为 `poe2_ground`）；查出处与已验证本地记录用 `pob2 knowledge show <topic>`；使用远端 MCP 时按专题调 `poe2_get_guide(topic='core'|'audit'|'craft'|'trade'|'mechanics')`。
- **信任分级与本地记忆**：
  - 事实卡信任级别由 `source_ref` 推导：PoB2 `.lua`/RePoE → `official`；patch notes / poe2db / poe2wiki → `manual`；仓库内笔记或无法识别 → `unverified`。**不补造日期**：没有复核日期的卡全部计入 `unknownAge`。
  - 记忆：`POB2_MEMORY_DIR`，默认 `<runtime>/memory/memory.json`（目录 0700、文件 0600）。`remember` 只写 `unverified`；`promote` 必须带引擎证据（`command`、`metric`、`before`/`after`/`delta`、`rev`、`statsDigest`、`patch`、`treeVersion`）。
  - **记忆不是事实**：`ground`/`data` 永不读它，`unverified` 条目永不当作结论；条目记录的 `patch`/`treeVersion` 与当前引擎不一致时报 `stale`，不能再引用。
  - 记忆容量 2000 条；损坏的 store 报 `POE2-MEMORY-INVALID` 且拒绝覆盖写入。

## 4. `pob2 craft omens` / `base-price` / `plan --auto-target`

```powershell
pob2 craft omens [--modelled-only]        # 全部预兆：已建模 / 不支持 + 原因 + 价格
pob2 craft base-price --base "Prismatic Ring" --league Standard
pob2 craft plan --base "Prismatic Ring" --ilvl 82 --auto-target --slot "Ring 1"
```

- `craft omens`：未建模的预兆一定带 `reason`（`waystone-only`、`requires-orb-of-chance`、`requires-essence`、`requires-divine`、`requires-desecration`、`not-modelled`），绝不静默省略。
- `craft base-price`：只读 `securable` 白装挂单；没 cookie、没挂单、离线、被限流时返回 `status` + `hint`，**不给估价**（估价会污染后续 `--base-cost` 计算）。
- `plan --auto-target --slot S`：需要已在运行的 daemon（读该槽位的交易权重），把权重最高的过滤项映射回可制作词条，最多取 3 组；没有 daemon 时直接 exit 5，不会用编造的目标算成本。

## 5. `pob2 cookbook draft` —— 实测机制投稿草稿与确认闸门

当玩家在对话中分享一条**经过游戏内实测确认、且 PoB2 算错或未模拟**的机制时，按以下红线整理草稿：

1. **先问后拟、禁擅自提交**：先按 Cookbook v2 固定字段把结构化草稿展示给玩家核对，并询问是否愿意顺手提交；未经玩家明确确认不得生成或提交。
2. **缺项追问、严禁编造**：若玩家未说明 `game_patch`（如 `0.5.5`/`1.0.0`）、具体游戏实体名或 `repro_steps` 复现方法，只追问补齐缺项，**绝不编造版本号、实测步骤或引用二手攻略站**（`fextralife.com` / `mobalytics.gg` / `icy-veins.com` 会被硬拒收）。
3. **本地强校验 + 预填确认链接**：

```powershell
pob2 cookbook draft --draft @draft.json
pob2 cookbook draft --json @draft.json
pob2 cookbook draft --category skill --entity-kind active_skill --entity-name-en "Glacial Bolt" ...
```

- 命令离线校验全部 v2 必填项、反注入规则、二手站黑名单，并对照 `mechanics_cookbook.json.gz` 给出重复/重叠提醒；格式不合直接 `exit 1` 并列出缺项。
- 校验通过后输出 `<POB2_COOKBOOK_URL>/submit?prefill=<base64url>`（默认 `https://cookbook.moulei.win`）只读预览确认链接，玩家打开核对无误后点击「确认提交」即可入库待审。

## 6. `pob2 data supports` —— 离线子技能级辅助正反向匹配

不启动 LuaJIT Daemon，直接解析本地 PoB2 `Data/Gems.lua` + `Data/Skills/*.lua`，1:1 复现 `CalcTools.lua` RPN 后缀布尔求值与 `CalcActiveSkill.lua` 有界 `addSkillTypes` 不动点迭代（Pass 1 + 有界多轮收敛 + Pass 2 复检）：

```powershell
# 正向：拆分复合技能（如先祖战吼 3 子技能）并筛选可辅助宝石
pob2 data supports "Ancestral Cry" --part 1       # 支持主技能（含全支持血脉如 Dialla's Desire）
pob2 data supports "Ancestral Cry" --only-part 1  # 仅支持主技能（排除同时支持其他子技能或全支持的辅助）
pob2 data supports "先祖战吼" --all-parts --realm cn
pob2 data supports "Ancestral Cry" --only-require Warcry --lineage
pob2 data supports "Mace Strike" --with-supports "Duration Granter" --limit 30

# 反向：查某辅助支持哪些主动技能，或精诊对某技能各子技能的拒绝原因
pob2 data supports --by "Echoing Cry" --skill "Ancestral Cry"
pob2 data supports --by "Dialla's Desire" --realm cn --limit 30
```

- **子技能过滤（区分 `--part` 与 `--only-part`）**：`--part`/`--only-part`/`--exclude-part` 均接受 1-based 序号、子技能中英文名或 `skillId`；`--part <p>` 返回**支持该子技能的所有辅助（含全支持辅助）**，`--only-part <p>` 返回**仅支持该子技能的独占辅助（排除同时支持其他子技能及全支持的辅助）**；`--only-part` 与 `--all-parts` 互斥，`--lineage` 与 `--no-lineage` 互斥。
- **需求类型筛选**：`--require-type <SkillType>` 匹配需求表达式提及该类型的辅助；`--only-require <SkillType>` 仅保留需求仅含该类型的专属辅助（排除泛匹配）。
- **不可获取过滤与 1.0 自退场护栏**：复用 `gem_obtainability.ts` 统一真源，默认隐藏 `hidden`、非血脉 `Tier=0`、`Can no longer be obtained` 及 1.0 已移除辅助；加 `--include-unobtainable` 全量透出并附 `[1.0已移除/不可获取]` 原因标注。

## 7. `pob2 skills supports` —— 联 Daemon 零残留 CoW 辅助试算排序

基于 `pob2 data supports` 离线候选池（自动带入当前组已插辅助跑有界 `addSkillTypes` 不动点）叠加 PoE2 `1.0` 唯一性护栏，通过单次 `rank_supports` Lua CoW RPC 实测 DPS / EHP / 精魂 / 蓝耗增量，并在末尾做零漂移自证（`verified: true`）：

```powershell
pob2 skills supports --rank dps --top 10
pob2 skills supports --group 1 --part 1 --rank dps --top 10
pob2 skills supports --group 1 --replace 3 --rank ehp --top 10 --max-candidates 150
pob2 skills supports --lineage --gem-level 20 --gem-quality 20 --red-text-ack <gateKey>
```

- **红字闸门**：与其他优化命令一致，经 Daemon `runGated` 检查红字闸门（可用 `--red-text-ack <gateKey>` 放行）。
- **候选池上限与相关度分层选池**：默认 `--max-candidates 150`（硬上限 `400`）；发生截断时按目标技能的伤害类型/标签相关度与 Tier 分层预排并保底 `>=75%` 常规辅助名额（避免按字母序砍掉核心增伤辅助或让血脉辅助挤出常规辅助），并在 JSON 与 Markdown 顶部显式提示全量扫描参数。
- **无信号透明披露**：当 `--rank ehp`（或 `dps`）全部有效候选目标指标增量均 `<= 0` 时，JSON 标注 `metricHasPositiveDelta: false` / `allZeroTargetMetric`，Markdown 顶部明示改按次级指标排序，防止误读。
- **PoE2 `1.0` 唯一性护栏**：同组同 `gemFamily`（支持逗号多家族集合交集）辅助自动跳过（`--replace <gemIdx>` 时放行被替换槽位的 family 且禁止替换主动技能）；全构筑仅限 1 颗的 `isLineage` 血脉辅助与全局精魂保留辅助跨组去重，普通辅助允许跨组复用；精魂不足标 `[Spirit Overflow]`。
- **零残留自证**：试算完自动恢复 `gemList`、主技能组与派生缓存并回验基线（`verified: true`）；无子命令的 `pob2 skills` 100% 保持原样兼容。
