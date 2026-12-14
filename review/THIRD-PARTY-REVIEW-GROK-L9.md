# 第三方复核记录（Grok Bot / Haro）— L9 拉普拉斯世界与随附封闭性核对

日期：2026-12-14（Asia/Shanghai）  
复核方：Grok Bot（Haro），与用户 CYD 共同做第三方复核；本记录为执行侧只读复算  
对象：`PRIGOGINE-L9-THIRD-PARTY-REVIEW-20261214.zip`  
工作副本：`/workspace/l9-third-party-review-20261214/`（仅本机 box；`delivered/` 为从用户电脑只读拷来的交付件，`extract/` 为原样解包树，复算在其副本 `work/` 中进行；未写入用户电脑，未改交付包与解包树中的任何文件，未联系 Kimi 或 DeepSeek，未 commit／push／部署，未触碰 A／B／C，未实现 L9）

对照提示词：`/workspace/kimi-l9-prompt/KIMI-L9-提示词.md`，SHA-256 `5318a56d899c714c8e22901335e53a01a8e6650fb40bf56f18062fd9e38d3f24`（214 行）  
对照章程：`AGENTS.md` 第 7 节（第 7 节正文写的是 L1；L9 范围以提示词为准；第 7 节对封闭世界、四态、不授权、纯度、不碰链与单向依赖的约束继续适用），SHA-256 `07d041fd7c1fee9f4b548c85621959c57d57184e5e35a52f5ec3a4f116c0f90c`（快照内，未变）  
基线提交：`527765379a57202b581db58448b71baf964e664b`

---

## 总览（五件事）

| 项 | 结论 |
|---|---|
| 1. 包／清单同一性 | **PASS** |
| 2. 声明范围内的测试与探针 | **PASS**（Linux 独立复算；独立探针首轮 66/67，导出项为探针假阳性，新鲜解释器复测后 **67/67**） |
| 3. DSH 签字是否可复核 | **可复核**（限定范围 ACCEPT；十八份签字件哈希一致） |
| 4. 是否存在未解决异议 | **无真正异议**；仅有环境／文档说明 |
| 5. 是否接受当前 L9 实现基线 | **建议接受**（限定声明范围；**L9 完成 = false**，留给用户决定） |

本 ACCEPT **不**表示：何时给出快照、调用方应否相信、随附核对通过等于开放世界已经相信、随附核对说明事后世界属于当初选定内容、复核构成独立密码学信任根、一阶搜索、tick／流／档位／审计链接入、Windows POSIX 依赖解决、跨进程锁、LICENSE 确认、部署许可、拉普拉斯躯体完成、或全项目完成。  
**不建议部署。完成不是部署许可。**  
「两个都完成再准备部署」指 **开放世界智能躯体（普里戈金）** 与 **封闭世界智能躯体（拉普拉斯）** 两个躯体，不是 L1 到 L9 的阶段。部署准备要求这两个躯体都完成。  
完成仍要求：DeepSeek 签字 **且** 第三方无未解决异议，再由用户确认；本记录消除「第三方 PENDING」中的执行侧缺口，但 **不** 自行把 `l9_complete` 写成 true（索引与交付状态字段保持 `false`／`PENDING`，本文件不改写它们）。

---

## 1. 包／清单同一性

### 拷贝来源

经 CopyToBox 从用户 Windows 电脑（machineId `ea91d8a5-…`，标签「王缪胜」）只读拷贝。路径：

`C:\\Users\\HUAWEI\\Documents\\kimi\\tasks\\2026-11-08\\08-38-24-88e28374\\prigogine-demon-l1`

用户电脑上只做了目录列表、脚本查找、`Get-FileHash` 与 CopyToBox；无任何写入、移动、重命名或删除。

### 外层复核包

| 对象 | 期望 | 实测 |
|---|---|---|
| ZIP SHA-256 | `07f672d0720791909f84b0b0bc2b29cd704c4d502fbb4eb7490555138ba8a688` | **一致**（778589 字节；box 内 `sha256sum` 与用户电脑 `Get-FileHash` 两侧一致） |
| ZIP 文件条目 | 336 | **336**（`zipfile`；333 个 `source/` 文件 + 3 个包根元数据；目录条目 0） |
| CRC | PASS | **PASS**（`testzip()` 返回 `None`） |
| `source/` 下文件数 | 333 | **333** |
| 相对 L8 源码快照（327） | +6 耐久文件 | **一致**：`HANDOVER-L9.md`、`MANIFEST-L9.sha256`、`cohere.py`、`test_laplace_l9.py`、`review/DSH-L9-REVIEW-20261214.md`、`review/ATTESTATION-DSH-L9-20261214.md`；移除 0；**两包共有的 327 个文件逐字节相同，改动 0** |

最后一行是本次最强的同一性证据：L1–L8 的实现、测试、交接、清单、DSH 签字件、AGENTS.md、wheel 等与已被用户接受的 L8 包快照逐字节一致。

### 交付伴随件（相对包内）

| 文件 | 交付 SHA-256 | 与包内一致 |
|---|---|---|
| `L9-THIRD-PARTY-REVIEW-GUIDE.md` | `8766c12c0b289b65eaace18d312e4ef7e08f6f4a9a4cecc5f5a1597abb9659b4` | 是（zip 根） |
| `L9-REVIEW-INDEX-20261214.json` | `21bb59c5a6c33965af81ad4396de1680da68c2356d22571fe8f2f6dc3145fb2e` | 是（zip 根） |
| `L9-SIGNED-CHAIN-VERIFY-20261214.json` | `53f24928d7e59ddd68e7a98468306954945393eb45c3d4bb9984c308df2ed64a` | 是（zip 根） |
| `HANDOVER-L9.md` | `6aff897f8cd1f98d070bb4c2203c31400429da8d802f58cf137a1203c197baca` | 是（`source/`） |
| `MANIFEST-L9.sha256` | `cb5d848431d1d6638c11ff01f17d316618ddf3c0fc9c3dc082f2b657811488be` | 是（`source/`） |
| `DSH-L9-REVIEW-20261214.md` | `c9fe909b37ae987d6ce883324cf9c46e68ec7fccdf6486e8d544c71cebde3c2f` | 是（`source/review/`） |
| `ATTESTATION-DSH-L9-20261214.md` | `1a0644b82f1c2c9acc680177f4fbbe8651e8245669cf906d8526026b053dd6e5` | 是（`source/review/`） |
| `PACKAGE-RESULT-L9-THIRD-PARTY.json` | （交付侧车，不在 zip 内） | 其中 `index_sha256`／`guide_sha256`／`signed_chain_verification_sha256`／`zip_sha256` 四个哈希与实测一致 |

### MANIFEST-L1…L9

逐文件 `sha256sum -c`：**30/30 PASS**（L1 6 + L2–L9 各 3）

| 清单 | 自身 SHA-256 | 结果 |
|---|---|---|
| `MANIFEST-L1.sha256` | `3a89322d…8296e` | 6/6 OK |
| `MANIFEST-L2.sha256` | `2e2d3f93…6f9f` | 3/3 OK |
| `MANIFEST-L3.sha256` | `0770a43b…88c6` | 3/3 OK |
| `MANIFEST-L4.sha256` | `80485d72…e0a5` | 3/3 OK |
| `MANIFEST-L5.sha256` | `2e70f79f…0c42` | 3/3 OK |
| `MANIFEST-L6.sha256` | `06bab282…d6cfc` | 3/3 OK |
| `MANIFEST-L7.sha256` | `bd16ffeb…567d` | 3/3 OK |
| `MANIFEST-L8.sha256` | `12a31101…8eab` | 3/3 OK |
| `MANIFEST-L9.sha256` | `cb5d8484…88be` | 3/3 OK |

L9 清单条目（仅本轮新增三项，不含清单自身）：

| 相对路径 | SHA-256 |
|---|---|
| `HANDOVER-L9.md` | `6aff897f8cd1f98d070bb4c2203c31400429da8d802f58cf137a1203c197baca` |
| `prigogine-demon/prigogine/laplace/cohere.py` | `91dec3d06338a44b00212a051ca082e09d9f53de29352078ea4729d822188ca2` |
| `prigogine-demon/tests/test_laplace_l9.py` | `3fb792dbb64c2904251009ef932013dc129399e0bdcccedc631e23390ebfed02` |

### L1–L8 已接受实现哈希（快照内）

| 文件 | SHA-256 | 实测 |
|---|---|---|
| `__init__.py` | `57ffcdc9083772f2ba3ab3db7e323f3874b426d0fa18a8dd6046715334d0762a` | **未变**；源码中**无** `cohere`；`__all__` 仍为 `Clause, ClosedWorld, LaplaceClaim, Literal, answer` |
| `engine.py` | `dec564e2c6597ad865fe6ada3cd63f733a610b69bec1e0a422edc963ad9bc2ed` | **未变** |
| `model.py` | `63dbb337cab6c65595d8da75b68ea88b5e7eb55b33f89c52bb63e77422ef820a` | **未变** |
| `check.py` | `e6259630d67fdb452cadb1eb644e92d941298733aad1ed1a2a87022e70e493ac` | **未变** |
| `declare.py` | `aec5ff91027c343e53dcc03ea784bb944af9f7d80e848a35ce54e47b77e11f66` | **未变** |
| `conclude.py` | `0fbbf2e3b7c1053a99063b830dd2b95ec10f8e2a4131d884a29c814e621172ad` | **未变** |
| `recheck.py` | `21be84941b0ca45a812f0a036160fc39e33d8735c69a486a6e5101979f5fa80b` | **未变** |
| `replay.py` | `a30e1eef98e82fd2d07c8414092947e2dc04b1cd8b256c860b2d1d3443344d60` | **未变** |
| `closedness.py` | `5e93a31114bc3407e8d3cced8c14820a7d022c5dff707d36427fcf7f9755aece` | **未变** |
| `corroborate.py` | `67b27be034c26257fb662338102cf0808ab6c1dc88af8b0bcf32e4398d3f2e30` | **未变** |
| `test_laplace_l1…l8.py` | `5d873785…`／`628878cc…`／`789595a1…`／`2b1d1cf6…`／`9da54507…`／`f34187da…`／`017ac8b2…`／`1a096aec…` | **全部未变** |
| `MANIFEST-L8`／`HANDOVER-L8.md`／AGENTS.md | 同上 | **未变** |

laplace 包目录下相对 L8 只多出 `cohere.py`，tests 下只多出 `test_laplace_l9.py`；实现侧只新增这两个文件。

### DSH 签字链（18/18）

L1–L9 各一份报告 + 一份状态单，共 18 份；快照内实测哈希与 `L9-SIGNED-CHAIN-VERIFY-20261214.json`、`L9-REVIEW-INDEX-20261214.json` 及提示词所列 L1–L8 期望值逐一一致：

| 文件 | 期望 SHA-256 | 实测 |
|---|---|---|
| L1 report／attestation | `a8beb37c…`／`4017fc83…` | **一致** |
| L2 report／attestation | `0b4fd144…`／`f8c91f7c…` | **一致** |
| L3 report／attestation | `c2831e55…`／`da794f71…` | **一致** |
| L4 report／attestation | `4e3c33a3…`／`8fbb99ae…` | **一致** |
| L5 report／attestation | `5054c6e1…`／`a49354ee…` | **一致** |
| L6 report／attestation | `ac78a3d9…`／`0ca04728…` | **一致** |
| L7 report／attestation | `d1159301…`／`88cff24a…` | **一致** |
| L8 report／attestation | `32ca49dd…`／`c5919d43…` | **一致** |
| L9 report／attestation | `c9fe909b…`／`1a0644b8…` | **一致** |

### L1–L8 原第三方复核包

两处核对：本机既有交付副本，以及用户电脑上原文件（只读 `Get-FileHash`）。

| 包 | SHA-256 | 本机副本 | 用户电脑 |
|---|---|---|---|
| L1 | `fc748ef4693587b04890e30d21341b0c89b6c036a212bceee359328e2da387c1` | **未变** | **未变** |
| L2 | `a2c53cecfe7b320e394330dc507795ececd80aff0ac702a9acb5cc1c8bfc32f0` | **未变** | **未变** |
| L3 | `16ce74721a07264ed1c231480bf44e860b489737696c56314e5d162f22076363` | **未变** | **未变** |
| L4 | `919e23ea87d1e50023ca6a4c8a3ad379c427c9dfcb695e8d3dee5cf91eb3be74` | **未变** | **未变** |
| L5 | `1cb378ccf8e03f2f2529139aa80ec4a9f08c318a04f974c20383df7c9b34e391` | **未变** | **未变** |
| L6 | `b643aef7d0c967a96f0a57363a7e9516de5406ae885279ac38f4ecdf9b85a37f` | **未变** | **未变** |
| L7 | `3039d81ed4cfca8cfd409bcd1302e6bf5c29d0683b14402c3a256ee094f60511` | **未变** | **未变** |
| L8 | `2224a484779a4fe14c94661ff7eaaf46d8870931b4f37a6baf82338d6889c299` | **未变** | **未变** |

---

## 2. 声明范围内的测试与探针

### Linux 复跑（解包树副本 `work/`）

| 命令／范围 | 结果 |
|---|---|
| `unittest tests.test_laplace_l1` … `l9` 定向合计 | **115/115 OK**（19+9+9+9+11+13+14+15+16） |
| `unittest discover -s tests` | **406/406 OK**（本机 unittest skipped=0；索引／DSH 记 skipped=1） |
| `audit_chain` discover | **129/129 OK** |
| `examples/demo_tick.py` | **ALL CHECKS PASSED** |
| `followers` tests／real_apply／proof_window | **9/9、6/6、7/7 OK** |

平台：本机 box Linux／Python 3.13.5（DSH 为 Linux／Python 3.11.6；不以 Windows 全量为准）。

### 钥匙夹具

| 项 | 期望 | 实测 |
|---|---|---|
| closedness 长度 | 251 | **一致** |
| closedness SHA-256 | `7d1ed5a47c78d49a1b069cd47c3b41a5de78348fa6d337f2c22ea8652316f16e` | **一致**；无尾随换行 |
| status／proof 长度 | `entailed`／1049 | **一致** |
| proof SHA-256 | `a8b9caa57d9dfdba4cdb9b3b18dd9c58034106c3914f417f7930687d0af891b3` | **一致** |
| facts_hash | `1e0a0a9692ed3a5e135c9ff5210f97ed7afa38e94b46b5c5090fe658c7e5650d` | **一致** |
| rules_hash | `f9db08485ddc1ee18385f1610c08ceb3f201466bb585eff9144e5071030349cf` | **一致** |

与 L1–L8 已签字夹具相同。

### 独立探针（不依赖交付叙述）

探针脚本 `/workspace/l9-third-party-review-20261214/probes_l9.py`，输出 `probes_l9.out`。

| # | 探针 | 结果 |
|---|---|---|
| 01–02 | 钥匙 `cohere` → 钥匙主张（entailed／1049／`a8b9caa…`）；封闭性 251／`7d1ed5a4…`／无换行；facts／rules 哈希 | PASS |
| 03 | 两次 `cohere` 结论与证明字节相同 | PASS |
| 04 | 两相异事实 `(p,s)`／`(s,p)`／`(p,s,p)`／`(s,p,s)` 与规则重排：封闭性相同，`cohere` 返回原主张 | PASS |
| 05 | **区分夹具**：世界与封闭性都把 `max_steps` 32→64，主张仍是钥匙主张。`corroborate`（对钥匙内容）→ `unknown` + `b""`；`cohere` → 钥匙主张 `entailed` | PASS |
| 06 | 只换封闭性预算：先确认 `replay` 仍等于钥匙主张；`cohere` → `unknown` + `b""` + **seen** 快照 | PASS |
| 07 | 只换世界预算：先确认 `recheck` 仍等于钥匙主张；`cohere` → `unknown` + `b""` + 事后世界快照 | PASS |
| 08 | 封闭性尾随换行 → `unknown` + 空证明 | PASS |
| 09 | 空 `world_id`：用自身字段调 `corroborate` → `None`；`cohere` → 等于 `answer` 的主张，非 None，三快照 None | PASS |
| 10 | `facts_hash` 全 0 → 等于 `answer(world)` | PASS |
| 11 | 非世界（None／dict／str／ClosedWorld 子类）→ `unknown` + 三快照 None + `claim_only True` | PASS |
| 12 | 非 bytes 封闭性（bytearray／str／None）→ `unknown` + 三快照 None | PASS |
| 13 | 非主张（None／dict／bytes）→ `unknown` + 三快照 None | PASS |
| 14 | 主张状态改 `refuted` → `unknown` + 空证明 | PASS |
| 15 | 矛盾事实 `(p,¬p)` 以 `(¬p,p)` 交入：合法 `unknown` 原样保留，证明非空 | PASS |
| 16 | `max_steps=0` 的 `unconfirmable` 原样保留 | PASS |
| 17 | 不授权：源码无禁词；结果非 `GearDecision`；`decide_authorization` → 拒绝 | PASS |
| 18 | 导入白名单：仅 `__future__` 与相对导入；AST 无 `open`／`eval`／`exec`／`compile`／`__import__`；调用集合仅 `type`／`LaplaceClaim`／`answer`／`closedness_proof`／`recheck`／`_unverified_claim`；**未**调用 declare／check／conclude／replay／attest／corroborate | PASS |
| 19 | 包住写盘接口，命中 0；源码字节未变 | PASS |
| 20 | 不导出：`__all__` 不含 `cohere`；`__init__.py` 无该词。首轮探针在先 `from …cohere import` 后再 `hasattr` 出现假阳性；**新鲜解释器**在导入子模块前 `hasattr=False` | PASS（修正后） |
| 21 | 多条路径始终返回 `LaplaceClaim`，从不 `None` | PASS |
| 22 | 封闭性末字节翻转／`world_id` 不同／q 不同 → `unknown` | PASS |
| 23 | 类型门在 `answer` 之前（类型失败时 `answer` 调用 0 次） | PASS |
| 24 | 封闭性门失败时 `recheck` 不调用；一致时 `recheck` 恰 1 次 | PASS |
| 25 | 世界核验失败时 `closedness_proof` 不调用 | PASS |
| 26–28 | 无 hashlib 导入；模块级仅 `__all__`；输入未被改动 | PASS |

合计独立探针：**67/67 PASS**（含导出项在新鲜解释器下的复测）。

### 提示词点名测试方法

`test_laplace_l9.py` 含提示词第 4 节全部 **16** 个方法名，16/16 复跑通过。

---

## 3. DSH 签字范围

已读 `DSH-L9-REVIEW-20261214.md` 与 `ATTESTATION-DSH-L9-20261214.md`。

- 结论：**L9 目标实现 ACCEPT（限定范围）**；明确不宣称 L9／拉普拉斯完成／部署。  
- 覆盖：不接收原始内容；精确类型门；`answer(world)` 自核（失败返回 seen，不返回 None）；用世界自身字段 `closedness_proof` 重算并逐字节比较；一致后才 `recheck(world, claim)`；合法 unknown／unconfirmable 可完整通过；不授权／无盘写／无运行时接入；与 `corroborate` 的边界分离。  
- 未覆盖：事后世界是否属于当初选定内容、独立密码学信任根、一阶搜索、tick／流／档位／审计链接入、部署／LICENSE、跨进程锁／操作者身份、Windows POSIX、L9 完成、第三方复核本身、全项目完成。  
- DSH 复算环境写明为 C 上的隔离 staging 目录（Linux／Python 3.11.6）并称「C 生产未改」；本复核没有登录或接触 C，无法也未去核实这句话，只记录。  
- 与本机复算同向；签字件哈希可复核。DSH 的关键判定（两边都改预算时 `corroborate` 拒而 `cohere` 过；只改一边时 `cohere` 拒；空 `world_id` 时 `corroborate` 为 None 而 `cohere` 返回 answer）本机独立复现，结果一致。  
- DSH 写的 406 拆分「L1 310 + …」中的 310 实为 L1 定向之外的整套既有测试与 L1 合计，算术成立（310+9+9+9+11+13+14+15+16=406），只是标签不精确，不影响结论。

---

## 4. 提示词／章程符合性

| 约束 | 本机核对 | 结果 |
|---|---|---|
| 仅新增 `cohere.py` + `test_laplace_l9.py`（外加交接／清单／DSH 两件） | 相对 L8 ZIP 仅 +6；共有 327 文件逐字节相同 | PASS |
| 签名 `cohere(world, closedness, claim) -> LaplaceClaim`；从不 `None` | 源码与探针 21 | PASS |
| 函数名 `cohere`，不用 reconcile | 源码 | PASS |
| 第 1 步：精确类型 `type(x) is …`；bytearray 不是 bytes；子类也拒 | 探针 11–13、23 | PASS |
| 第 2 步：`seen = answer(world)`，快照有 None 就返回 seen | 探针 09、10、25 | PASS |
| 第 3–4 步：用世界自身字段重算封闭性；不完全相同 → unknown + `b""` + seen 快照 | 探针 06–08、22、24 | PASS |
| 第 5 步：完全相同 → `recheck(world, claim)`；合法 unknown／unconfirmable 保留 | 探针 02、15、16、24 | PASS |
| 不调用 declare／check／conclude／replay／attest／corroborate | AST 探针 18 | PASS |
| 不导出到 `__init__.py`；不新造 dataclass；不改 `ClosedWorld`／`LaplaceClaim` | 哈希未变；源码只有函数；导出探针 | PASS |
| 不回答「是否当初选定内容」（与 corroborate 边界） | 探针 05 | PASS |
| 不授权 | 探针 17 | PASS |
| 第 7.7 节纯度 | 导入白名单、AST 禁名、无模块级可变状态、无盘写；无 hashlib | PASS |
| 不碰链／不接 tick／不改档 | 无相关导入 | PASS |
| 点名 16 测试 | 16/16 名齐、全过 | PASS |

---

## 5. HANDOVER-L9 与交接项

| 提示词第 6 节交接项 | HANDOVER-L9 |
|---|---|
| 1. 范围（改了／没改） | 有（含开工前 53/53 基线核对） |
| 2. 硬约束对照表 | 有（第 7.2／7.3／7.5／7.7／7.8 节与 L9 第 3 节五步） |
| 3. 自跑测试输出 | 有（Windows 10／Python 3.12.16；L1–L9 定向全绿；Windows 全量 364 项，100 个既有 `fcntl` 错误，16 个 L9 测试均 ok） |
| 4. 改动文件 sha256 清单 | 指向 `MANIFEST-L9.sha256`（3 项，不含自身） |
| 5. 已知缺口与未做 | 有（仍是主张；不决定快照／相信／授权；随附核对通过不是开放世界已经相信，也不说明事后世界是当初选定内容；不返回 None；同一程序复算非独立信任根；封闭性是字节不是 bool／授权） |
| 6. 平台说明 | 有（诚实写明只在 Windows 跑过，没有 Linux 自跑，不写成已在 Linux 验证） |

**签字／完成措辞：** 正文仍写「等待 DeepSeek 审计。未签字，不声明 L9 已完成……不构成部署许可。」这是审计之前写下的施工时措辞；打包语境下审计结论以 `review/DSH-L9-*`／`ATTESTATION-DSH-L9-*` 为准。判定：诚实的施工时快照，与包内审计件分离。记为说明，**不**构成未解决异议（与 L3–L8 同类）。

索引、指南、签字链记录与 `PACKAGE-RESULT` 都保持 `l9_complete=false`、`third_party_review=PENDING`、`laplace_complete=false`、`project_complete=false`、`production_deployed=false`。交付文未见把这些字段写成 true／已完成／可部署。本复核 **不改写** 这些字段。

---

## 6. 核对用户的交付声明

| 用户声明 | 本机实测 | 是否一致 |
|---|---|---|
| ZIP SHA-256 `07f672d0…a688` | 一致（box 与用户电脑两侧） | 是 |
| 336 条目，CRC PASS | 336，CRC PASS | 是 |
| 完整源码快照 333 个文件 | 333 | 是 |
| L1–L9 清单 30/30 PASS | 30/30 | 是 |
| L1–L9 DSH 签字件 18/18 PASS | 18/18，与签字链记录一致 | 是 |
| 解包后 L1–L9 复跑 115/115 OK | 115/115（Linux） | 是 |
| 封闭性与推理证明夹具哈希匹配 | 251／`7d1ed5a4…`，1049／`a8b9caa5…` | 是 |
| L1–L8 原复核包哈希未变 | 八包均未变（本机副本与用户电脑原件） | 是 |
| L1–L8 基线、旧复核包、实现代码不变 | 与 L8 快照共有 327 文件改动 0 | 是 |

**与用户声明无出入。**

---

## 7. 发现（按严重度）

### 未解决异议

**无。**

### 说明（非异议）

1. **skipped 计数：** DSH／索引记 tests skipped=1；本机 discover 406 OK 且 unittest skipped=0。均全绿，属环境差异（与既往复核同类）。  
2. **Windows 全量：** 交付记 364 项、100 个既有 `fcntl` 导入错误（= L8 的 348 + L9 的 16，错误数不变）。这不是 L9 失败；本复核以 Linux 406 为准。  
3. **HANDOVER 时态：** 施工交付文仍写「等待 DeepSeek 审计。未签字」，早于审计；审计结论在 `review/DSH-L9-*`。不要只凭单个文件推断状态。  
4. **DSH 环境：** DSH 在 C 的 staging 目录复算并称 C 生产未改；本复核未接触 A／B／C，不对此作证。  
5. **DSH 计数标签：** 「L1 310」是整套既有测试加 L1，标签不精确，算术成立。  
6. **探针导出假阳性：** 首轮在已 `from prigogine.laplace.cohere import …` 之后再查 `hasattr(laplace, "cohere")` 会因 Python 子模块缓存而为 True；新鲜解释器在导入子模块前为 False，且 `__all__`／`__init__.py` 源码均无 `cohere`。这是探针假设错误，不是实现缺陷。  
7. **复算产物：** 测试在 `work/` 副本中跑，`extract/` 原样解包树没有被测试写入污染到交付判断；交付 ZIP 未被触碰。

---

## 8. 明确不宣称（non-claims）

本记录 **不** 接受或证明：

- 决定何时给出快照，或「调用方应当相信」／「开放世界已经相信」  
- 随附核对通过说明事后世界属于当初选定的内容（那仍是 `corroborate`）  
- `cohere`／封闭性字节作为授权决定，或进入 `server_gear`  
- 随附核对构成独立密码学信任根（同一程序链）  
- 一阶／开放世界搜索，或有限命题封闭世界以外的判定力  
- tick、事件流、档位、审计链、followers 与拉普拉斯的集成  
- 模块级单例、可逆对账、单一中心  
- 跨进程锁、操作者身份、LICENSE 选定  
- Windows 原生 POSIX（`fcntl` 等）依赖已解决  
- C 生产未改（DSH 自述，本复核未核实）  
- 部署许可、生产已部署、拉普拉斯躯体完成、或全项目完成  
- `l9_complete = true`／`laplace_complete = true`（完成仍需用户确认：DSH 签字且无未解决第三方异议；**两个躯体**都完成之后才谈部署准备）

当前状态（与索引一致；本文件不改索引）：

```text
L1–L7 third_party_review      = ACCEPTED_BY_USER_20261213
L8 third_party_review         = ACCEPTED_BY_USER_20261214
L9 dsh_accepted               = true（限定范围）
L9 third_party_review         = 本记录建议 ACCEPT（限定范围；无未解决异议）
l9_complete                   = false   # 留给用户决定，本文件不改索引
laplace_complete              = false
project_complete              = false
production_deployed           = false
```

---

## 9. 裁决

**建议接受（限定声明范围；附说明；无未解决异议）。**

对应英文档次：**accept with notes**（说明见第 7 节，均非 changes required）。

覆盖范围仅限：调用方交出事后世界、一段封闭性证明字节与 `LaplaceClaim` 的 `cohere`：精确类型门；`answer(world)` 自核（失败返回 seen，从不 None）；用世界自身字段重算封闭性并逐字节比较；一致后才 `recheck(world, claim)`；任一侧预算被换都不能被另一侧单独通过掩盖；两边一起换时 `cohere` 可通过而 `corroborate`（对原内容）仍拒——此为边界，非矛盾；合法 unknown／unconfirmable 可完整通过；纯度与不授权；以及提示词点名的 16 项测试（含本机 67 项补充探针与钥匙夹具）。  
**L9 完成、拉普拉斯完成与部署许可均不由此文件单独授予；完成不是部署许可。**

---

## 10. 本机复算哈希速查

| 对象 | SHA-256 |
|---|---|
| L9 复核 ZIP | `07f672d0720791909f84b0b0bc2b29cd704c4d502fbb4eb7490555138ba8a688` |
| L9 提示词 | `5318a56d899c714c8e22901335e53a01a8e6650fb40bf56f18062fd9e38d3f24` |
| AGENTS.md（章程） | `07d041fd7c1fee9f4b548c85621959c57d57184e5e35a52f5ec3a4f116c0f90c` |
| MANIFEST-L9 自身 | `cb5d848431d1d6638c11ff01f17d316618ddf3c0fc9c3dc082f2b657811488be` |
| `cohere.py` | `91dec3d06338a44b00212a051ca082e09d9f53de29352078ea4729d822188ca2` |
| `test_laplace_l9.py` | `3fb792dbb64c2904251009ef932013dc129399e0bdcccedc631e23390ebfed02` |
| `HANDOVER-L9.md` | `6aff897f8cd1f98d070bb4c2203c31400429da8d802f58cf137a1203c197baca` |
| DSH L9 报告／状态单 | `c9fe909b37ae987d6ce883324cf9c46e68ec7fccdf6486e8d544c71cebde3c2f`／`1a0644b82f1c2c9acc680177f4fbbe8651e8245669cf906d8526026b053dd6e5` |
| L1–L8 原复核 ZIP | `fc748ef4…`／`a2c53cec…`／`16ce7472…`／`919e23ea…`／`1cb378cc…`／`b643aef7…`／`3039d81e…`／`2224a484…`（未变） |
| 钥匙 closedness | `7d1ed5a47c78d49a1b069cd47c3b41a5de78348fa6d337f2c22ea8652316f16e`（251 字节） |
| 钥匙 proof | `a8b9caa57d9dfdba4cdb9b3b18dd9c58034106c3914f417f7930687d0af891b3`（1049 字节，`entailed`） |

复核文件路径：`/workspace/l9-third-party-review-20261214/THIRD-PARTY-REVIEW-GROK-L9.md`

只读确认：用户电脑只做目录列表、拷贝与哈希；未修改 A／B／C；未 commit／push；未联系 Kimi／DeepSeek／Srini／IEEE；未改写交付状态字段；`l9_complete` 保持 `false`。
