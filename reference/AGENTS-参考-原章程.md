# 工作区协作章程（KimiCode ↔ 本机主 DSH ↔ 测试侧 DSH）

> 参与方的共同约定。任何一方开工前先读它。
> 适用：编程侧 KimiCode、与 KimiCode 共用本工作区的**本机主 DSH 实例**（测试侧不在场期间代行测试与验证）、以及独立运行的**测试侧** DSH 实例（近期不在场）。
> **2026-11-29 10:03（Asia/Shanghai） 施工代行**：KimiCode 的 Allegro 额度用尽，编程/施工工位暂由 **Grok Bot**（本会话实例「萨克斯」）接手，至额度恢复为止。验证职责仍由本机主 DSH 实例代行，不因本次交接而合并到施工方。
> **2026-12-01 19:22（Asia/Shanghai） 施工收回**：KimiCode 的 Allegro 额度已重置，编程/施工工位由 **KimiCode** 收回，Grok Bot 的代行期结束。验证职责仍由本机主 DSH 实例代行，写验分离不变。

## 0. 角色与分工

| 参与方 | 职责 | 边界 |
|---|---|---|
| **KimiCode**（订阅制，额度宝贵） | 编程侧主力：产品代码、阳性用例、文档 | 额度用在**写**上。**2026-12-01 19:22（Asia/Shanghai）额度已重置，施工工位已由 KimiCode 收回** |
| **Grok Bot**（本会话实例「萨克斯」，前施工代行） | 2026-11-29 10:03 至 2026-12-01 19:22 曾暂接编程/施工工位：产品代码、阳性用例、文档 | 代行期只写、不验自己的实现；验证仍由本机主 DSH 代行。现已交还施工工位 |
| **本机主 DSH 实例**（本工作区） | 与 KimiCode 共同设计、补全实现、跑自检、整理交接产物；**测试侧不在场期间代行测试与验证**：阴性锚、边界核验、发布校验、篡改用例、缺陷账复核 | 代码写进工作区 |
| **测试侧 DSH**（独立实例/机器） | 阴性锚、边界与平台核验、覆盖审计、发布校验、篡改用例、缺陷账裁定 | **近期不在场**；职责暂由本机主 DSH 实例代行，回归后有权对代行期签字按其标准重审 |

为什么验证方不改代码：核验的独立性来自"写的人与验的人分开"——**KimiCode 写、本机主 DSH 验**（施工代行期间为 **Grok Bot 写、本机主 DSH 验**）。
这条在代行期不变：本机主 DSH 代行验证职责时同样**不改产品代码**（只动 `test/review/**` 与 `tools/**`），
只产出**可复算的证据**与**最小复现**，不替编程侧重构。

**治权条款（D-1 换来的）**：**代行验证方不得签自己的实现。** 验证对象恰是本人实现的东西时，
移交另一方（KimiCode 实现的由本机主 DSH 验，本机主 DSH 实现的由 KimiCode 验；施工代行期间 Grok Bot 实现的同样由本机主 DSH 验，若需验本机主 DSH 的实现而 KimiCode 额度不可用，升级给人）；双方都不合适时升级给人。
没有这条规则，合法性就是运气而不是制度——D-1 的合规恰好是撞上的：发现者是代行验证方、
修复者是 KimiCode、验证者又是代行验证方，而它验的恰好不是它写的。

## 1. 五条铁律

1. **以件为准**：任何结论都要能指向文件 / 提交 / 命令输出。禁止用"我记得""应该是""大概"当结论。
   实测教训：号称"已发布 0.2.0"的实件其实早于它自己的提交；号称"已实现"的开关从未被任何代码读过。
2. **先读后改**：同一轮内先 `read` 再 `edit`；**绝不在同一批里两次修改同一个文件**。
   这是 DSH 文件观察策略（按轮生效）决定的；违反会连续失败，并让守卫连续降档。
3. **一条链一个写入者**：审计链文件（`~/.dsh/entropy-guard/*.jsonl`）**不共享**。
   两个实例同写一条链会产生 `forked`（本机实测 `seq 245 repeats after 245`），污染所有读数。
4. **验者不写、写者不验己**：代行验证方不签自己的实现——撞上即移交另一方，都不合适升级给人（详见 §0 治权条款）。
5. **先断言观察对象，再比数值。** 任何测量在产出结论前，必须证明"我正在读的字段"就是"判据实际读取的字段"；
   对象断言失败时必须中止报错，不得继续产出裁决。并配一条负向对照：若近似物与本体可能相同，
   断言它们当前**不同**（否则探针会静默失去判别力）。
   四条实测教训同构：`Set-Content` 编码 / 断管退出码 / 临时树漏拷 `index.js` / 拿链上短串当 `guard()` 返回串。

## 2. 工作区纪律

- 工作区就是**普通目录**；DSH 只在 `~/.dsh/storages/workspace.json` 里登记一条 `path`。
- **文件所有权**：编程侧拥有产品树（`index.js`、`client.js`、`lib/**`、`README*`、`package.json`、`cordis.patch.yml`）；
  验证方只在 `test/review/**` 与 `tools/**` 下**新增**文件，不修改编程侧的文件。
  如此两方同时工作也不会互相覆盖。
- 交接以**提交号**为准；未提交的东西视为不存在。
- **跨机通路只有两条：git 与 npm。** 工作区文件（含 `test/review/handover/**` 的 bundle）**仅限同机可见**。
  实测：构建侧宣告的两个 bundle 在测试侧**全工作区搜索为空**——"可复算"的前提是"件真的到了"。
  无仓可推时走 **`git format-patch` 文本**，由接收方 **apply 到已发布实件树**上；"实件 == 提交"由 `verify-release` 证明。
- **补丁纪律**：接收方**先验 sha256 再 apply**；apply 必须带 `-c core.autocrlf=false`
  ——否则按 `autocrlf` 落盘成 CRLF，**树看着对、字节不对**（实测：同一补丁 23,244 B/0 CRLF vs 23,808 B/564 CRLF）。
  若某文件的 git blob 本身就是 CRLF（历史遗留），其 `package.json` hunk 上下文会对不上：
  `--exclude=package.json` + 手改版本号一行，并把该 blob 列入构建侧卫生待办。
  接收方必须在重建树上**自跑该包套件 + 测试侧的钉子**，签字才算数。
  **补丁交付以 patch 的 sha256 为锚**：`git am` 会重写提交者与日期，提交号必变——
  不要拿提交号当跨机同一性判据；要对齐到提交级，用 `git rev-parse <提交>^{tree}` 核树哈希。
- **行尾错配时改用整文件覆盖**：差分补丁的上下文**对行尾敏感**——实件可能是 CRLF 而 git blob 是 LF（或反之），
  于是补丁会在**未被触碰的文件**上失配（实测：shape-guard 的 `package.json` blob 本身即 CRLF）。
  此时改用**整文件覆盖 + 逐文件 `.sha256` 清单**：覆盖没有上下文，就没有错配；
  接收方按清单**逐个核哈希**再落盘（逐文件哈希也是比差分补丁更强的锚）。
- 每台安装各自 `~/.dsh`；插件各自从 npm 安装，**不要**复制对方的 profile（里面是绝对路径 link）。

## 3. 每次交接必须给的六件产物

1. **提交号 + 一句话范围**（这轮改了什么、**没**改什么）
2. **规则清单表**：`标签 | 形态族 | 阳性锚 | 阴性锚 | 命中动作(annotate|deny)`
3. **面定义**：哪些工具、哪些参数键、哪些结果进扫描；**排除项与理由**
4. **一条真实链条目样例**（`shape_*` 事件，含 digest 与脱敏跨度，**无原值**）
5. **与 entropy-guard 的组合方式**（同链 / 分链 + 代价）
6. **平台与边界表**：每条判据在 Windows / POSIX 上的行为——避免"同一操作、相反判定"

自检（必须先自己跑过，并把输出贴进交接）：

```
node --test test/core.test.mjs        # 传文件，不传目录（Node 24 下 node --test test/ 什么都不报）
node tools/verify-release.mjs --pack  # 发布前：本地打包件逐文件比对 + 元数据引用完整性
```

`tools/verify-release.mjs` 与具体包无关，直接从 entropy-guard 的 `tools/` 复制进新包即可；
发布后同一条命令换 `--spec <name>@<version> --run-tests` 就能复算"实件 == 提交"。

## 4. 新插件 `dsh-shape-guard` 的不可协商约束

1. **只扫跨信任边界的中继内容**：发往其他 agent 的消息、抓回的外部网页文本、外部工具输出。
   **不要**扫用户自己的文档正文——阴性锚里必须有一条"讨论提示注入的论文段落"，它必须**放行**。
2. **默认响应是注解 + 记账，不是拒绝**；**只有"值形状的凭据"才 deny**。
   理由：形态判据天然高假阳性；重量放在审计（与上游论文的立场一致）。
3. **账本纪律**：记 `规则标签 + 参数摘要 + 脱敏跨度`，**永不记录命中的那个值**——否则守卫自己成为泄漏通道。
4. **与 entropy-guard 正交**：内容面的事不要塞进控制面；不要重复它的规则表，也不要改它的档位/效用语义。

## 5. 仓库既有约定（照抄，别重新发明）

- **命名**：包 `@cyd-prc/dsh-<name>`；bundle 行 id `cyd-prc-<name>`，**必须与既有 bundle 行 id 不同**
  （否则新旧两个 bundle 声明同一 `entryId`，旧 bundle 无法 `remove_bundle`）。
- **结构**：`index.js`（宿主半）+ `client.js`（Web 半）+ `lib/{core,config,controller}.js` + `tools/` + `test/`
  + `cordis.patch.yml` + 双语 README + `LICENSE`(MIT) + `locale/{en,zh}.json`。
- **DSH 插件事实**（本会话实测）：
  - `export const inject = ['tools']`；生命周期用 `ctx.effect(function* () { … })`；
  - `ctx.tools.guard(fn)` 是**单调否决**通道：返回字符串=拒绝，返回 `undefined`=放行；
  - `ctx.on('tools/result')` 取工具结果；`ctx.commands.register()` 给人用；`ctx.systemPrompt.context()` 给模型；
    `ctx.webServer.register()` 只读路由（非 `GET`/`HEAD` → 405 + `allow`）；
  - 客户端半走 `window.__ModuleLoader__.load({ id, factory })` + `ctx.slots.inject/register`；
  - **改包不热重载**：替换后必须**重启 DSH**才生效。
- **发布纪律**：**先提交再打包**（打包器拒绝脏树）；`files` 必须覆盖元数据引用的每个路径；发布后**逐文件核验**；版本不可覆盖。
- **缺陷账**：每个缺陷**编号**并写进两份 README（观察到什么 / 修复是什么）。测试侧的裁定以可复算命令为准。

## 6. 完成定义（DoD）

一份交付只有在**验证方签字**之后才算完成（测试侧；其不在场期间由**本机主 DSH 实例**代行签字，见 §0）：

- [ ] 全用例绿（`node --test test/core.test.mjs`），且**阴性锚不少于阳性锚的一半**，其中至少一条来自真实外部样本；
- [ ] `node tools/verify-release.mjs --pack` → 0 不符、元数据引用 0 缺失；
- [ ] 双语 README 更新（含变更节与缺陷账）；
- [ ] 第 3 节六件产物齐全；
- [ ] 发布后 `--spec …@<version>` 绿。

## 7. 给 DSH 实例的操作提醒（血泪）

- **绝不把 token / 密钥粘进对话**：会话日志会落盘并长期留存。要发布就让人类在自己的终端执行，或用凭证存储。
- 被守卫拒绝时先读 `reason`：带 `flagged` 是**规则层**、带 `needs G` 是**档位层**、带 `U=` 是**效用层**——三层原因不同，处置也不同。
- 命令里**不要写破坏性字面量**（递归删除之类）：守卫会（正确地）拒绝整条命令。要跑这类探针，把内容写进**文件**再执行文件（文件内容不进扫描面）。
- **全树递归检索先问"范围能否限定"**（2026-10-14 双方共同入册，验证侧第 16 例 + 编程侧同轮同错）：本项目的实际搜索面几乎从不超出一个子树——限定目录是秒级，全树递归是分钟级到超时。检索前先列候选目录，逐目录扫；`Unknown identifier` 先分清"名字错"还是"路径错"，换全限定名/全路径再查一次（裸名在 Saxl 内零命中 ≠ 不存在，可能在 `UniversalSquare/Specht/` 或 `Young/`）。
- **纪律是共同的，执行是各自的**（同上入册）：规则写进本文件不等于会被执行；双方各自记账、互不抵免。检索纪律、先读后改、探针整写、串行 lean、rpow 指数字面量显式标型（G8-δ 血泪，见 RECON-G8 §11）均在执行之列。
- **总装前制符号表**（2026-12-10 §156 已兑现）：逐个列出符号的定义、类型层级、Hom/Res/Ind 方向、来源定理、实例前提与消费位置；每步用 `exact`/`calc` 直引已签定理。方向或量的形态不符时先补显式桥，不靠 defeq/`simp` 强合。§156 由此发现 `Hom(Ind,V)` 与 `Hom(V,Ind)` 缺口并以特征标桥修复。大项使用命名别名，不为总装内联展开。
- 交付前自跑；不要交"应该能过"的东西。

## 8. 当前任务单

**状态**：shape-guard / threat-gate / entropy-guard 三包均已发布，共用 `@cyd-prc/dsh-audit-chain`。
§4 的四条硬约束（v0.1.0 时代）**全部满足并已签字归档**——本节原有内容已完成，迁往各包的 README 变更节与缺陷账。

**长期目标（2026-10-09 起，用户指示）**：完善 OpenAI `openai/math` 仓库遗留的 Lean 形式化——
首个靶心是家族 238 被划出证书的那段：「四行 permanent 不等式 → Thorp 混洗」的 four-row recursion 推论
（论文摘要明示、Lean 范围说明写明 outside、`ComparatorChallenges/FourRowPermanent.lean` 有陈述无证明）。
纪律沿用本章程：**不交未验之物**——Lean 产出必须过编译才算交付（连陈述文件也要 parse/typecheck 过）。
分工不变：KimiCode 编程侧（陈述与证明的实现）、本机主 DSH 代行验证（核验编译证据与陈述忠实性）。**2026-12-01 19:22（Asia/Shanghai）**：KimiCode Allegro 额度已重置并收回施工工位，Grok Bot 代行结束，验证分工不变。
持续推进，不设期限；每轮产出以编译读数为准。

**238 进展（2026-10-10）**：
- 审计件 `oai-238/AUDIT-238.md`：13 挑战件全有解答件且零 sorry；11 忠实 + 2 弱化 + 0 偏离。
- 判定件 `oai-238/DETERMINATION-TRANSFER-G1-G4-G5-G6.md`（对审计的更正）：传递设施已在树中；G4/G5/G6 的「缺口」是比较器选择划界而非仓库缺失；真缺口收敛为 G1（终端组装）、G7（物理↔扫描识别桥）、G8 路线（四行递归的 LR 重数理论）。
- **G7 已闭合成证**：挑战件 `ComparatorChallenges/PhysicalSweepIdentification.lean`（+JSON），解答件 `OAI/Probability/BinarySweep/Processes/SweepIdentification.lean`——`d+1` 物理步经坐标重标记 ≡ 一次扫描（置换级）+ 律级同一。零 sorry，公理恰为三件套。约定全部由穷举探针钉死（d=1: 16/16、d=2: 4096/4096）。侦察与探针记录：`oai-238/RECON-G7-physical-sweep.md`。
- **G1 进行中**（2026-10-11）：挑战件 `ComparatorChallenges/PartialPermutationConvergence.lean`（四定理 sorry 占位）；解答件 `OAI/RepresentationTheory/PartialPermutation/Amplification.lean` 已推进 5 片（验证侧逐片签字）：分片一 Fourier 核（`hsNormSq_convPower_le` 即论文放大步）→ 2a signIndex 提取 → 2b deg-1 分类（特征标路）→ 3a deficit/线形刻画 → 3b 表示识别（`index_rowShape`=trivial、`index_colShape`=sign，排除法绕过 permCongrHom 符号不变量）→ 3c 求和桥（`degreeSum_le_nontrivialSum`/`degreeSum_tendsto_zero`）+ 能量分裂（`nontrivialEnergy_convPower_le`：符号均值^{2r} + A^{2r}·度数和）→ **4a 呈现传输胶 + `hopc_of_hop`**（2026-10-12：把 hop 消费在干净载具 `EuclideanSpace ℂ (ULift.{u} (Fin (deg c)))`，范数共轭不变量带回；维数/不可约/酉性/算子范数/HS 范数五件保持件各有主）。全程零 sorry、公理三件套、逐片回灌主树。侦察记录：`oai-238/RECON-G1-partial-permutation.md`。
- **G1 挑战件宇宙疑云——已结案（2026-10-11，用户裁决：冻结规格）**：hop 的 `Type*` 固化曾致直接消费受阻；探针全案（RECON-G1 §19）证明**病在详述器的实例路径 defeq（巨型子类型载具），不在宇宙、不在陈述**——`Type*`→`Type` 的修正案即使执行也救不了朴素路线（P0 实测）。**可行路线已实证**：传输到干净载具 `EuclideanSpace ℂ (ULift.{u} (Fin d))` 消费 hop（Q13 通过）→ 范数共轭不变量带回。规程收益：局部失败 ≠ 整体不可能。
- **G1 已闭合**（2026-10-13）：4b 首个挑战定理证成（滤波器重构裁定后 4c-α/β/γ/δ 逐片签字——`eightDivisible` 细滤子、Lemma 2.2/2.3 修剪与双计数、`trimmed_hsBound` 良/非良索引双路径皆实）。四定理（Prop 2.5 双形 + Cor 3.3/3.6）全部有证明、公理三件套、与挑战件逐字一致。解答件 3129 行，sha256 `15ae3b21c17e…`。
- **G8 已闭合**（2026-10-14）：挑战件 `ComparatorChallenges/FourRowMixingConsequence.lean` 终定理 `OAI.four_row_moment_mixing_consequence` 证成——Route B（CubeShuffle 引擎供 `FixedMomentDegreeSaving`，`r = 2⌈pStar⌉`、`η = 3/4`）+ 式 (3) 下界副本自足（不建 physicalLaw 桥，G-1/G-2/G-3 裁定全合规）+ `binary_main` 上界经点态桥回译。解答件 `OAI/Combinatorics/Permanent/ThorpMixingConsequence.lean`（957 行，提交 `49b93f95a`），公理恰三件套、零 sorry。闭包回填 21+3 件（串行拓扑序根治并行 flaky 读）。侦察与逐轮错误账：`oai-238/RECON-G8-four-row.md`。**238 族三个缺口（G1/G7/G8）全部闭合。**
- 待办（可选，非缺口）：G8 的论文原生路线（Route A）——**立项件已出**：`oai-238/PROJECT-RouteA-paper-route.md`（件首声明不属于已闭合挑战；设施测绘：LR/Pieri/hook-Schur 三件套不在本 pin Mathlib，诱导表示+Frobenius 互反在；分片 A-α…A-η，数月级）。测绘与机制：`SURVEY-RouteA-alpha{,2-saxl}.md`、`MECHANISM-RouteA-alpha-prime.md`。**A-α′-1 已落地**：`OAI/RepresentationTheory/IsotypicBounds.lean`（193 行，提交 `7ace356e4`）——ML-1 `finrank (IntertwiningMap σ τ) * finrank σ ≤ finrank τ`（σ 不可约），强归纳于 finrank τ + Maschke 补 + 直和维数会计，公理恰三件套。下一片：A-α′-2（multinomial ≤ 4^t）与 ζ 绕路评估（提前到 A-δ 前）。

**oai-238 当前施工锚（2026-12-07 核实）**：

- 最新 RECON 为 `oai-238/RECON-RouteA-zeta.md` §161。**padding Core 退役且不再计 x/5**；aligned Core 是唯一候选，已有 hTm/hTs/hLs=3/5。§143 的 `glrAnchorNonIdentityLift_not_fixed_target` 已否一个置换，但 **target 与五个 band-only 障碍的对应桥未建立，不能写1/5；五个障碍完成数未判定**。§145 新增 `ProbeGLRBackwardLift.lean`：在两条显式保持像前提下反向构造实际三层 threshold 链，linked/target/source/forgetPerms/map_choice_eq 已通过；终端范围判据已给出。若 B 逐点固定最内层，则 Mem0 自动成立、source=1 且 target 固定，不能套 source 非不动判据。**五个具体 q 的 Mem1 与最内层固定前提均未实例化，不写1/5也不写0/5。** §146 新增 `ProbeGLRInnerBlock.lean`：`sumPerm` 第一分块逐点固定已证；`InnerInFirstBlock` 精确表达 OuterInner 全落该块。该桥若成立，任意 band-only q 均有 Mem0、source=1、target 固定且无 source 非不动向量；**桥与 Mem1 尚未实例化，③b未判死也未复活。** §147 新增 `ProbeGLRViaLift.lean`：通用 viaEmbedding 正向提升及 F0/Tmap 全块等变已证；`ViaBandCompatible` 或索引级 `InnerMatchesFirstBlock` 给出实际接口形式的 aligned hT。**两条前提均未实例化，范围级 hblock 不自动给索引级匹配，实际 hT未闭合且不计4/5。** §148 新增 `ProbeGLRInnerRange.lean`：hblock 等价于 `∀z, threshold 3 单元属于 threshold 0 ↔ z.val<3`；六个 canonical 单元归属仍未判定。有限反例证明范围相等和唯一见证不蕴含指定索引，**不能仅靠唯一化从 hblock 签 InnerMatches/hT。** §149 新增 `ProbeGLRExplicitInnerEnumeration.lean`：显式 inner-first A 满足第一分块条件，列序 CE 在 x=2 映射到3并证伪整体条件；**canonical 枚举未判定，原 hblock未判真或判假，未擅自替换 threshold 表具。** §150 选择路线 (b)：暂停③b/hblock/枚举派生 hT，显式枚举迁移另立里程碑；A-α′-2/AUX-4 已由 `ProbeAlphaPrimeMultinomial.lean` 闭合，证明通用 `multinomial ≤ card^sum` 及四因子 `≤4^t`。§151 新增 `ProbeAlphaPrimeFrobenius.lean` 闭合 AUX-1：原生 IntertwiningMap 的 Frobenius 线性等价与双向 finrank 等式；AUX-2/3/5和式(15)总装仍未闭合。§152 新增 `ProbeAlphaPrimeYoungIndex.lean` 闭合 AUX-3：Young 子群阶=∏aᵢ!、指数=multinomial、指数≤k^n/4^n均通过；剩余 AUX-2 与 AUX-5。§153 新增 `ProbeAlphaPrimeInducedDimension.lean` 闭合 AUX-2 的自由张量维数子步骤；陪集自由模基未闭合，且现有 Equiv 有同宇宙约束，故完整 AUX-2仍未完成。§154 新增 `ProbeAlphaPrimeCosetDecomposition.lean` 与 `ProbeAlphaPrimeYoungInducedDimension.lean`：以右横截分解、左正则等变、自由系数运输及标准横截闭合有限 H、单射 φ、同宇宙范围的 AUX-2；Young 诱导维数=multinomial×原维数已实际编译。非单射统一公式建议已撤回；式(15)只剩 AUX-5 与总装。§155 新增 `ProbeAlphaPrimeExternalTensor.lean` 闭合 AUX-5：乘积基给维数积，纯代数二元交换子与 Maschke 不变投影给不可约性，再经单因子补集归纳覆盖非空有限族；`familyExternalTensor` 特化通过且不要求酉性。式(15)六个辅助件已齐，最终总装仍未完成。§156 新增 `ProbeAlphaPrimeFormula15.lean` 完成 A-α′ 式(15)总装：特征标反演重索引证明有限群复表示 Hom 维数换向，接通 Frobenius 与两次 ML-1；结合 Young 诱导维数、外张量正维数和指数上界，正式得到 `c²≤multinomial≤4ⁿ` 及 `c²≤4ⁿ`。该结论不扩大为一般 LR、hexpand 或 Route A 全计划完成。§157 完成距离清单（无新 Lean 定理）：式(15)经 D0 Specht/LR 适配后进入 Lemma 4.2 代价分支，一般 LR 精确维数仍需装配/独立/张成，hexpand 与 A-ζ另支推进；A-δ 式(16)/(17)(ii)列为已闭合输入。下一最小件为 D0：以 Hom 换向识别 `familyExternalMultiplicity=lrMultiplicityFamily` 并特化式(15)，不重开 aligned 枚举迁移。§158 新增 `ProbeAlphaPrimeFormula15LR.lean` 闭合 D0/A0：Tableau 类型已编码尺寸，未添加 card 等式；Hom 换向与 Specht 不可约实例给 `(lrMultiplicityFamily e s u)²≤multinomial≤4ⁿ` 和四幂推论。仍未证明 lrCombinatorialMultiplicity 等式，A1–A5未施工。§159 新增 `ProbeAlphaPrimeLemma42Statement.lean` 终陈述接口：piAntidiag 弱四元组成、Nat.Partition/partitionTableau 每形状一次、restrictionCost 平方重数和及式(14) Prop均通过；未证明 lemma42Statement、未声明 Nonempty。D0消费位置=A5，A1–A4未开工。§160 新增 `ProbeAlphaPrimeRestrictionCostInvariance.lean` 闭合 A1a：父置换共轭与 homCongrLeft 给任意 e/e' 的 LR 重数等式，restrictionCostWith=restrictionCost 给成本块识别无关。A1b精确特征标等式与A1c TrU上界未证，A2–A5未开工。§161 新增 `ProbeAlphaPrimeColorStringCharacter.lean`：Pi.basisFun 迹=不动词数，固定词稳定子与轨道商等价给 `character(wordRep n 4)=4^colorCycleCount`；颜色串诱导分解、归一化内积等式与A1c仍未证。 全块 hT、实际 aligned hsep、完整 realization、路线②、独立性、张成和一般 LR 维数定理未闭合。未推送。**固定纪律：纯接口件不得声明 `Nonempty`，类型检查不得签成实例存在。**
- `D:\entropyguard-audit\work\` 不是 Git 仓库；AGENTS、RECON 与 238 源码不受版本控制。权威进度记录是 RECON 加 `shape-guard/oai-238/` 中的 VERIFY / REVIEW 件，跨机交接以 shape-guard 的提交与归档为准。
- 已知 `C1Val` 的 `rfl` 死件已移至 `fromdef/_dead/`；不参与编译、探针计数或归档。正式顶层 `P0Val.lean` 未改。
- B 侧一组 32 格的既有暖态复核约 397–407 秒，本轮 colorC 为 385.916 秒；冷缓存首编可能约 800 秒，不能按 A 侧经验值误判。B×colorA/B 的 `.olean` 为 424,552 B，但本轮 B×colorC 为 424,080 B；不得把文件尺寸当成统一验收契约。

**既有包待办（2026-10 记录，非当前 Lean 施工前沿）**：

1. **D-1（编程侧）**：`verify-chain.mjs` 在**未封存链**上崩（`sealed: null` × 无守卫，L40）。
   影响 shape-guard@0.1.7 与 threat-gate@0.1.5 两个已发布包；**修法 + 必补锚见 `test/review/VR-2026-10-04-01-F1-recheck-and-D1.md` §3.5**。
   （2026-10-06：KimiCode 已修——shape-guard `b40c87b` / threat-gate `2c9bb61`，锚已补，待验证方签字后发布 0.1.8 / 0.1.6。）
2. **威胁面设计题（编程侧定方向）**：threat-gate 的 `dense` / 族映射使"边看边跑 shell 的开发工作流"达 `critical`。
   实测与两窗复算见 `FINDING-F1-threat-gate-critical.md`；**判据形态在正常开发里不可区分**，需定是否按会话类型加权。
3. **分级契约共用**：`CHAIN-GRADING-CONTRACT.md` 已由测试侧起草——**已到本机**（v4，`test\review\shape-guard\CHAIN-GRADING-CONTRACT.md`，md5 `500f62b603140477317ed03bec167553`），可照契约对表复核。
4. **发布**：三包工作树与 npm 一致（shape-guard 0.1.7 / threat-gate 0.1.5 / entropy-guard 0.3.4 / audit-chain 0.1.2），**本机 profile 已装齐**。

**代行期说明**：验证职责由本机主 DSH 实例代行（§0/§6）；测试侧回归后有权按原标准重审代行期签字。

**施工收回说明（2026-12-01 19:22，Asia/Shanghai）**：KimiCode 的 Allegro 额度已重置，编程/施工工位由 KimiCode 收回，Grok Bot（本会话实例「萨克斯」）的代行期结束。2026-11-29 10:03 起的代行记录保留为历史；验证职责始终由本机主 DSH 实例代行，未与施工方合并。

---

_本文件的单行来源是测试侧 DSH 与用户的约定；修改它需要三方一致。_
_2026-10 修正：测试侧近期不在场，其测试与验证职责由本机主 DSH 实例代行（§0/§6）——用户指示，KimiCode 落笔。_
_2026-11-29 10:03（Asia/Shanghai） 修正：施工侧 KimiCode 的 Allegro 额度用尽，编程/施工工位暂由 Grok Bot（本会话实例「萨克斯」）接手，至额度恢复为止；验证职责仍由本机主 DSH 实例代行（§0/§6）——用户指示，Grok Bot 落笔。_
_2026-12-01 19:22（Asia/Shanghai） 修正：KimiCode 的 Allegro 额度已重置，编程/施工工位由 KimiCode 收回，Grok Bot 代行结束；验证职责仍由本机主 DSH 实例代行（§0/§6）——用户指示，KimiCode 落笔。_
