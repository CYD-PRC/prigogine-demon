# 第三方复核记录（Grok Bot / Haro）— L8 拉普拉斯世界与封闭性共同核对

日期：2026-12-14（Asia/Shanghai）  
复核方：Grok Bot（Haro），与用户 CYD 共同做第三方复核；本记录为执行侧只读复算  
对象：`PRIGOGINE-L8-THIRD-PARTY-REVIEW-20261214.zip`  
工作副本：`/workspace/l8-third-party-review-20261214/`（仅本机 box；`delivered/` 为从用户电脑只读拷来的交付件，`extract/` 为原样解包树，复算在其副本 `work/` 中进行；未写入用户电脑，未改交付包与解包树中的任何文件，未联系 Kimi 或 DeepSeek，未 commit／push／部署，未触碰 A／B／C，未实现 L8）

对照提示词：`/workspace/kimi-l8-prompt/KIMI-L8-提示词.md`，SHA-256 `5bdcebe004fe85e08d42df60757f8c9accd3de50580a8dbcf39d8dd842efaa42`（202 行）  
对照章程：`AGENTS.md` 第 7 节（第 7 节正文写的是 L1；L8 范围以提示词为准；第 7 节对封闭世界、四态、不授权、纯度、不碰链与单向依赖的约束继续适用），SHA-256 `07d041fd7c1fee9f4b548c85621959c57d57184e5e35a52f5ec3a4f116c0f90c`（快照内，未变）  
基线提交：`527765379a57202b581db58448b71baf964e664b`

---

## 总览（五件事）

| 项 | 结论 |
|---|---|
| 1. 包／清单同一性 | **PASS** |
| 2. 声明范围内的测试与探针 | **PASS**（Linux 独立复算；独立探针 48/48） |
| 3. DSH 签字是否可复核 | **可复核**（限定范围 ACCEPT；十六份签字件哈希一致） |
| 4. 是否存在未解决异议 | **无真正异议**；仅有环境／文档说明 |
| 5. 是否接受当前 L8 实现基线 | **建议接受**（限定声明范围；**L8 完成 = false**，留给用户决定） |

本 ACCEPT **不**表示：何时给出快照、调用方应否相信、共同核对通过等于开放世界已经相信、复核构成独立密码学信任根、一阶搜索、tick／流／档位／审计链接入、Windows POSIX 依赖解决、跨进程锁、LICENSE 确认、部署许可、拉普拉斯躯体完成、或全项目完成。  
**不建议部署。完成不是部署许可。**  
「两个都完成再准备部署」指 **开放世界智能躯体（普里戈金）** 与 **封闭世界智能躯体（拉普拉斯）** 两个躯体，不是 L1 到 L8 的阶段。部署准备要求这两个躯体都完成。  
完成仍要求：DeepSeek 签字 **且** 第三方无未解决异议，再由用户确认；本记录消除「第三方 PENDING」中的执行侧缺口，但 **不** 自行把 `l8_complete` 写成 true（索引与交付状态字段保持 `false`／`PENDING`，本文件不改写它们）。

---

## 1. 包／清单同一性

### 拷贝来源

经 CopyToBox 从用户 Windows 电脑（machineId `ea91d8a5-…`）只读拷贝；任务指定的首选 machineId `cc538edc-…` 是手机（REDMI K80），不支持文件传输，故按任务规定改用备选机器。用户电脑上只做了目录列表与 `Get-FileHash`，无任何写入。

### 外层复核包

| 对象 | 期望 | 实测 |
|---|---|---|
| ZIP SHA-256 | `2224a484779a4fe14c94661ff7eaaf46d8870931b4f37a6baf82338d6889c299` | **一致**（767277 字节；box 内 `sha256sum` 与用户电脑上 `Get-FileHash` 两侧一致） |
| ZIP 文件条目 | 330 | **330**（`zipfile`；327 个 `source/` 文件 + 3 个包根元数据；目录条目 0） |
| CRC | PASS | **PASS**（`testzip()` 返回 `None`） |
| `source/` 下文件数 | 327 | **327** |
| 相对 L7 源码快照（321） | +6 耐久文件 | **一致**：`HANDOVER-L8.md`、`MANIFEST-L8.sha256`、`corroborate.py`、`test_laplace_l8.py`、`review/DSH-L8-REVIEW-20261214.md`、`review/ATTESTATION-DSH-L8-20261214.md`；移除 0；**两包共有的 321 个文件逐字节相同，改动 0** |

最后一行是本次最强的同一性证据：L1–L7 的实现、测试、交接、清单、DSH 签字件、AGENTS.md、wheel 等与已被用户接受的 L7 包快照逐字节一致。

### 交付伴随件（相对包内）

| 文件 | 交付 SHA-256 | 与包内一致 |
|---|---|---|
| `L8-THIRD-PARTY-REVIEW-GUIDE.md` | `89425ad7e7d395258f55b54cf5e675fb9a6083d802faaf38f1d1fb70de0a6a3c` | 是（zip 根） |
| `L8-REVIEW-INDEX-20261214.json` | `b5ce7a7c295304ca94c68cc0f92e8355aab30784f01750f0c6df4f1e25ca74c4` | 是（zip 根） |
| `L8-SIGNED-CHAIN-VERIFY-20261214.json` | `e6eda7b869e107fb32ea6134b0e5faaa1c3ce9bc32316d56a5c6b740bacd7873` | 是（zip 根） |
| `HANDOVER-L8.md` | `68f763d71a18d72b832658207ed3e396ae967ea9b630b365aad99f9a6360ef6e` | 是（`source/`） |
| `MANIFEST-L8.sha256` | `12a311019f492c1427fd6bb1ff0245e53f3be851249f7125fe5b8c92e0798eab` | 是（`source/`） |
| `DSH-L8-REVIEW-20261214.md` | `32ca49dd938ac97e669cebf72c247bf9d785f8a5659d77979ba944845a5529cf` | 是（`source/review/`） |
| `ATTESTATION-DSH-L8-20261214.md` | `c5919d43e26bf6b7f6ca977b6c48ccd0025e97de6f1bdc6d183e912936414519` | 是（`source/review/`） |
| `PACKAGE-RESULT-L8-THIRD-PARTY.json` | `961266538d0959e4e1fa345a36a9e6568477dcd1ac27226d8f4c5454893201f1` | 交付侧车（不在 zip 内）；其中 `index_sha256`／`guide_sha256`／`signed_chain_verification_sha256`／`zip_sha256` 四个哈希与实测一致 |

### MANIFEST-L1…L8

逐文件 `sha256sum -c`：**27/27 PASS**（L1 6 + L2–L8 各 3）

| 清单 | 自身 SHA-256 | 结果 |
|---|---|---|
| `MANIFEST-L1.sha256` | `3a89322d…8296e`（与 L7 复核一致） | 6/6 OK |
| `MANIFEST-L2.sha256` | `2e2d3f93…6f9f`（一致） | 3/3 OK |
| `MANIFEST-L3.sha256` | `0770a43b…88c6`（一致） | 3/3 OK |
| `MANIFEST-L4.sha256` | `80485d72…e0a5`（一致） | 3/3 OK |
| `MANIFEST-L5.sha256` | `2e70f79f…0c42`（一致） | 3/3 OK |
| `MANIFEST-L6.sha256` | `06bab282…d6cfc`（一致） | 3/3 OK |
| `MANIFEST-L7.sha256` | `bd16ffeb…567d`（一致） | 3/3 OK |
| `MANIFEST-L8.sha256` | `12a31101…8eab` | 3/3 OK |

L8 清单条目（仅本轮新增三项，不含清单自身）：

| 相对路径 | SHA-256 |
|---|---|
| `HANDOVER-L8.md` | `68f763d71a18d72b832658207ed3e396ae967ea9b630b365aad99f9a6360ef6e` |
| `prigogine-demon/prigogine/laplace/corroborate.py` | `67b27be034c26257fb662338102cf0808ab6c1dc88af8b0bcf32e4398d3f2e30` |
| `prigogine-demon/tests/test_laplace_l8.py` | `1a096aec576126e79570f2561eefd12851859dba3df5e5faa5b61e69aadd0100` |

### L1–L7 已接受实现哈希（快照内）

| 文件 | SHA-256 | 实测 |
|---|---|---|
| `__init__.py` | `57ffcdc9083772f2ba3ab3db7e323f3874b426d0fa18a8dd6046715334d0762a` | **未变**；源码中**无** `corroborate`；`__all__` 仍为 `Clause, ClosedWorld, LaplaceClaim, Literal, answer` |
| `engine.py` | `dec564e2c6597ad865fe6ada3cd63f733a610b69bec1e0a422edc963ad9bc2ed` | **未变** |
| `model.py` | `63dbb337cab6c65595d8da75b68ea88b5e7eb55b33f89c52bb63e77422ef820a` | **未变** |
| `check.py` | `e6259630d67fdb452cadb1eb644e92d941298733aad1ed1a2a87022e70e493ac` | **未变** |
| `declare.py` | `aec5ff91027c343e53dcc03ea784bb944af9f7d80e848a35ce54e47b77e11f66` | **未变** |
| `conclude.py` | `0fbbf2e3b7c1053a99063b830dd2b95ec10f8e2a4131d884a29c814e621172ad` | **未变** |
| `recheck.py` | `21be84941b0ca45a812f0a036160fc39e33d8735c69a486a6e5101979f5fa80b` | **未变** |
| `replay.py` | `a30e1eef98e82fd2d07c8414092947e2dc04b1cd8b256c860b2d1d3443344d60` | **未变** |
| `closedness.py` | `5e93a31114bc3407e8d3cced8c14820a7d022c5dff707d36427fcf7f9755aece` | **未变** |
| `test_laplace_l1…l7.py` | `5d873785…`／`628878cc…`／`789595a1…`／`2b1d1cf6…`／`9da54507…`／`f34187da…`／`017ac8b2…` | **全部未变**（与提示词／L7 复核所列逐字一致） |
| `MANIFEST-L1…L7`、`HANDOVER-L7.md`、AGENTS.md | 同上 | **未变** |

laplace 包目录下相对 L7 只多出 `corroborate.py`，tests 下只多出 `test_laplace_l8.py`；实现侧只新增这两个文件。

### DSH 签字链（16/16）

L1–L8 各一份报告 + 一份状态单，共 16 份；快照内实测哈希与 `L8-SIGNED-CHAIN-VERIFY-20261214.json`、`L8-REVIEW-INDEX-20261214.json` 及提示词所列 L1–L7 期望值逐一一致：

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

### L1–L7 原第三方复核包

L7 包不在快照内，但列于签字链记录的 `previous_review_packages`。两处核对：本机既有交付副本，以及用户电脑上原文件（只读 `Get-FileHash`）。

| 包 | SHA-256 | 本机副本 | 用户电脑 |
|---|---|---|---|
| L1 | `fc748ef4693587b04890e30d21341b0c89b6c036a212bceee359328e2da387c1` | **未变** | **未变** |
| L2 | `a2c53cecfe7b320e394330dc507795ececd80aff0ac702a9acb5cc1c8bfc32f0` | **未变** | **未变** |
| L3 | `16ce74721a07264ed1c231480bf44e860b489737696c56314e5d162f22076363` | **未变** | **未变** |
| L4 | `919e23ea87d1e50023ca6a4c8a3ad379c427c9dfcb695e8d3dee5cf91eb3be74` | **未变** | **未变** |
| L5 | `1cb378ccf8e03f2f2529139aa80ec4a9f08c318a04f974c20383df7c9b34e391` | **未变** | **未变** |
| L6 | `b643aef7d0c967a96f0a57363a7e9516de5406ae885279ac38f4ecdf9b85a37f` | **未变** | **未变** |
| L7 | `3039d81ed4cfca8cfd409bcd1302e6bf5c29d0683b14402c3a256ee094f60511` | **未变** | **未变** |

---

## 2. 声明范围内的测试与探针

### Linux 复跑（解包树副本 `work/`）

| 命令／范围 | 结果 |
|---|---|
| `unittest tests.test_laplace_l1` … `l8` 定向合计 | **99/99 OK**（19+9+9+9+11+13+14+15） |
| `unittest discover -s tests` | **390/390 OK**（= L7 的 375 + L8 的 15；本机 unittest skipped=0） |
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

与 L1–L7 已签字夹具相同。

### 独立探针（不依赖交付叙述）

探针脚本 `/workspace/l8-third-party-review-20261214/probes_l8.py`，输出 `probes_l8.out`。

| # | 探针 | 结果 |
|---|---|---|
| 01–02 | 钥匙 `corroborate` → 钥匙主张（entailed／1049／`a8b9caa…`）；封闭性 251／`7d1ed5a4…`／无换行 | PASS |
| 03 | 事后世界 `max_steps` 32→64、封闭性仍匹配：先确认 `recheck` 与 `attest` 仍等于钥匙主张；`corroborate` → `unknown` + `b""` + **seen** 快照（非 None） | PASS |
| 04 | 事后世界 `max_nodes`／`max_memory` 各自 →64 → `unknown` + 空证明 + seen 快照 | PASS |
| 05 | 封闭性 `max_steps` →64、世界匹配：先确认 `replay` 仍等于钥匙主张；`corroborate` → `unknown` + `b""` + **declared** 快照 | PASS |
| 06–08 | 封闭性 `max_nodes`／`max_memory`／q／`world_id` 被换 → `unknown` + 空证明 + declared 快照 | PASS |
| 09 | 两边都改：→ seen 快照，且 `closedness_proof` **未被调用**（世界门在前） | PASS |
| 10–11 | 内容／世界／封闭性一致地都是 64 → 返回该主张；内容 64 对世界与封闭性 32 → `unknown` | PASS |
| 12–13 | 两相异事实 `(p,s)`／`(s,p)`／`(s,p,s)`：封闭性相同，`corroborate` 返回原主张 | PASS |
| 14 | 两条规则重排 → 返回原主张 | PASS |
| 15 | 矛盾事实 `(p,¬p)` 以 `(¬p,p)` 交入：合法 `unknown` 原样保留，证明非空 | PASS |
| 16–19 | 尾随换行／前导空格／CRLF／非典范 JSON（indent、带空格分隔、键序反转）／空字节 → `unknown` + 空证明 + declared 快照 | PASS |
| 20–21 | `bytearray`、bytes 子类、`memoryview`、str → `unknown` + 三快照 None | PASS |
| 22–23 | 主张改 `refuted`／证明末字节翻转／证明清空／主张 `world_id` 改 → `unknown` + 空证明 | PASS |
| 24–25 | 非世界（None／dict／ClosedWorld 子类）、非主张（None／元组／dict）→ `unknown` + 三快照 None | PASS |
| 26 | 类型门在 `answer` 之前（类型失败时 `answer` 未被调用） | PASS |
| 27–28 | `facts_hash`／`rules_hash` 全 0 的事后世界 → 等于 `answer(world)`（unknown／空证明／None 快照），即使封闭性与主张也是坏的 | PASS |
| 29 | 另一组内容的合法世界 → `unknown` + seen 快照（≠ declared） | PASS |
| 30 | 声明失败（空 `world_id`／负预算／q 非 Literal）→ `None`；后三参数是一碰就抛异常的对象，未被访问；`answer`／`closedness_proof`／`recheck` 调用 0 次 | PASS |
| 30b–31 | `declare` 接受 `max_steps=0`（L3 既有行为）时 `corroborate` 不返回 None、走常规门；`corroborate` 为 None 当且仅当 `declare` 为 None | PASS |
| 32 | 不授权：结果非 `GearDecision`、无 `server_gear`／`allowed`；`decide_authorization(server_gear=…, action="shell")` → `allowed=False`、`unknown_or_missing_server_gear` | PASS |
| 33 | 导入白名单：仅 `__future__` 与相对导入 `closedness`(closedness_proof)／`declare`／`engine`(answer)／`model`／`recheck`；无绝对导入；**未使用 hashlib** | PASS |
| 34 | AST 无 `open`／`eval`／`exec`／`compile`／`__import__`（另查 getattr／setattr／globals 也无） | PASS |
| 35 | 不调用、不导入、不出现名字 `check`／`conclude`／`replay`／`attest`（AST 调用集合：declare、answer、closedness_proof、recheck、LaplaceClaim、type 及两个私有助手） | PASS |
| 36 | 禁词 `server_gear`／`decide_authorization`／`self_authorize`／`GearDecision`／`LET_GO` 不出现 | PASS |
| 37 | 模块级只有 `__all__` 元组，无可变状态 | PASS |
| 38 | `prigogine.laplace` 不导出 `corroborate`；`__init__.py` 源码不含该词 | PASS |
| 39 | 包住 `builtins.open`／`io.open`／`os.open`／`os.write`／`Path.write_*`，跑四条路径：命中 0 | PASS |
| 40–41 | 同进程两次结果与证明字节相同、输入未被改动；跨进程 `PYTHONHASHSEED` 0／1／12345 输出相同 | PASS |
| 42–44 | 步序：世界门失败时 `closedness_proof` 与 `recheck` 均不调用；封闭性门失败时 `recheck` 不调用；双门通过时 `recheck` 恰调用 1 次，参数是 **declared** 世界（不是事后世界）和原主张 | PASS |

合计独立探针：**48/48 PASS**。

说明：初版探针第 30 项曾用 `max_steps=0` 当作声明失败，结果不符，原因是已接受的 `declare` 本来接受 0 预算（L3 行为，非 L8 问题）；改用负预算后通过，并另加 30b 固定这一事实。这是探针假设的错误，不是实现缺陷。

### 提示词点名测试方法

`test_laplace_l8.py` 含提示词第 4 节全部 **15** 个方法名，15/15 复跑通过。

说明：`test_reordered_facts_same_declaration` 只用 `(P,)`／`(P,P)` 覆盖「重复写入」分支（提示词写的是「重复写入，或另一种顺序」，满足字面要求）；两相异事实与规则重排由本机探针 12–15 覆盖。与 L7 同类说明。

---

## 3. DSH 签字范围

已读 `DSH-L8-REVIEW-20261214.md` 与 `ATTESTATION-DSH-L8-20261214.md`。

- 结论：**L8 目标实现 ACCEPT（限定范围）**；明确不宣称 L8／拉普拉斯完成／部署。  
- 覆盖：先重新声明；世界同声明门（world_id／q／三预算／两哈希，集合语义）；封闭性逐字节门；双门通过后才 `recheck(declared, claim)`；仅声明失败返回 None；合法 unknown 完整通过；不授权／无盘写／无运行时接入。  
- 未覆盖：独立密码学信任根、一阶搜索、tick／流／档位／审计链接入、部署／LICENSE、跨进程锁／操作者身份、Windows POSIX、L8 完成、第三方复核本身、全项目完成。  
- DSH 复算环境写明为 C 上的隔离 staging 目录（Linux／Python 3.11.6）并称「C 生产未改」；本复核没有登录或接触 C，无法也未去核实这句话，只记录。  
- 与本机复算同向；签字件哈希可复核。DSH 的关键判定（世界预算 64 时 `recheck`／`attest` 仍过、`corroborate` 拒；封闭性预算 64 时 `replay` 仍过、`corroborate` 拒）本机独立复现，结果一致。  
- DSH 写的 390 拆分「L1 310 + …」中的 310 实为 L1 定向之外的整套既有测试与 L1 合计，算术成立（310+9+9+9+11+13+14+15=390），只是标签不精确，不影响结论。

---

## 4. 提示词／章程符合性

| 约束 | 本机核对 | 结果 |
|---|---|---|
| 仅新增 `corroborate.py` + `test_laplace_l8.py`（外加交接／清单／DSH 两件） | 相对 L7 ZIP 仅 +6；共有 321 文件逐字节相同 | PASS |
| 签名 10 参数 → `LaplaceClaim \| None` | 源码 | PASS |
| 第 1 步：`declare` 失败 → `None`，不看 world／closedness／claim | 探针 30（会抛异常的哨兵对象 + 调用计数） | PASS |
| 第 2 步：精确类型 `type(x) is …`；bytearray 不是 bytes；子类也拒 | 探针 20、21、24、25、26 | PASS |
| 第 3 步：`seen = answer(world)`，快照有 None 就返回 seen | 探针 27、28 | PASS |
| 第 4 步：世界不是同一声明 → unknown + `b""` + seen 快照，不再看封闭性 | 探针 03、04、09、29、42 | PASS |
| 同一声明判断按 L6 七字段，不用 `world == declared` | 源码 `_same_declaration`；探针 12–15 | PASS |
| 第 5–6 步：`closedness_proof` 重算；不完全相同 → unknown + `b""` + declared 快照 | 探针 05–08、16–19、43 | PASS |
| 第 7 步：双门通过 → `recheck(declared, claim)`；合法 unknown 保留 | 探针 01、15、44 | PASS |
| 只在第 1 步返回 `None` | 探针 31 及全部其他路径 | PASS |
| 不调用 `check`／`conclude`／`replay`／`attest` | AST 探针 35（注：被允许调用的 `recheck` 内部自己会用到已接受的核对逻辑，这是提示词允许的） | PASS |
| 不导出到 `__init__.py`；不新造 dataclass；不改 `ClosedWorld`／`LaplaceClaim` | 哈希未变；源码只有函数 | PASS |
| 不授权 | 探针 32、36；点名测试 | PASS |
| 第 7.7 节纯度 | 导入白名单、AST 禁名、无模块级可变状态、无盘写；无 hashlib（自然满足「只许 sha256」） | PASS |
| 不碰链／不接 tick／不改档 | 无相关导入 | PASS |
| 点名 15 测试 | 15/15 名齐、全过 | PASS |

---

## 5. HANDOVER-L8 与交接项

| 提示词第 6 节交接项 | HANDOVER-L8 |
|---|---|
| 1. 范围（改了／没改） | 有（含开工前 46/46 基线核对） |
| 2. 硬约束对照表 | 有（第 7.2／7.3／7.5／7.7／7.8 节与 L8 第 3 节七步） |
| 3. 自跑测试输出 | 有（Windows 10／Python 3.12.16；L1–L8 定向全绿；Windows 全量 348 项，100 个既有 `fcntl` 错误，15 个 L8 测试均 ok） |
| 4. 改动文件 sha256 清单 | 指向 `MANIFEST-L8.sha256`（3 项，不含自身） |
| 5. 已知缺口与未做 | 有（仍是主张；不决定快照／相信／授权；核对通过不是开放世界已经相信；同一程序复算非独立信任根；封闭性是字节不是 bool／授权） |
| 6. 平台说明 | 有（诚实写明只在 Windows 跑过，没有 Linux 自跑，不写成已在 Linux 验证） |

**签字／完成措辞：** 正文仍写「等待 DeepSeek 审计。未签字，不声明 L8 已完成……不构成部署许可。」这是审计之前写下的施工时措辞；打包语境下审计结论以 `review/DSH-L8-*`／`ATTESTATION-DSH-L8-*` 为准。判定：诚实的施工时快照，与包内审计件分离。记为说明，**不**构成未解决异议（与 L3–L7 同类）。

索引、指南、签字链记录与 `PACKAGE-RESULT` 都保持 `l8_complete=false`、`third_party_review=PENDING`、`laplace_complete=false`、`project_complete=false`、`production_deployed=false`。交付文未见把这些字段写成 true／已完成／可部署。本复核 **不改写** 这些字段。

---

## 6. 核对用户的交付声明

| 用户声明 | 本机实测 | 是否一致 |
|---|---|---|
| ZIP SHA-256 `2224a484…c299` | 一致（box 与用户电脑两侧） | 是 |
| 330 条目，CRC PASS | 330，CRC PASS | 是 |
| 完整源码快照 327 个文件 | 327 | 是 |
| L1–L8 清单 27/27 PASS | 27/27 | 是 |
| L1–L8 DSH 签字件 16/16 PASS | 16/16，与签字链记录一致 | 是 |
| 解包后 L1–L8 复跑 99/99 OK | 99/99（Linux） | 是 |
| 封闭性与推理证明夹具哈希匹配 | 251／`7d1ed5a4…`，1049／`a8b9caa5…` | 是 |
| L1–L7 原复核包哈希未变 | 七包均未变（本机副本与用户电脑原件） | 是 |
| L1–L7 基线、旧复核包、实现代码不变 | 与 L7 快照共有 321 文件改动 0 | 是 |

**与用户声明无出入。**

---

## 7. 发现（按严重度）

### 未解决异议

**无。**

### 说明（非异议）

1. **skipped 计数：** DSH／索引记 tests skipped=1；本机 discover 390 OK 且 unittest skipped=0。均全绿，属环境差异（与既往复核同类）。  
2. **Windows 全量：** 交付记 348 项、100 个既有 `fcntl` 导入错误（= L7 的 333 + L8 的 15，错误数不变）。这不是 L8 失败；本复核以 Linux 390 为准。  
3. **HANDOVER 时态：** 施工交付文仍写「等待 DeepSeek 审计。未签字」，早于审计；审计结论在 `review/DSH-L8-*`。不要只凭单个文件推断状态。  
4. **重排测试形态：** 点名测试只覆盖重复写入；相异事实与规则重排由本机探针覆盖，行为与提示词一致。  
5. **DSH 环境：** DSH 在 C 的 staging 目录复算并称 C 生产未改；本复核未接触 A／B／C，不对此作证。  
6. **DSH 计数标签：** 「L1 310」是整套既有测试加 L1，标签不精确，算术成立。  
7. **拷贝机器：** 任务给的首选 machineId 是手机，不能传文件；改用备选 Windows 机器拷贝，ZIP 哈希两侧一致。  
8. **复算产物：** 测试在 `work/` 副本中跑，`extract/` 原样解包树没有 `__pycache__`；交付 ZIP 未被触碰。

---

## 8. 明确不宣称（non-claims）

本记录 **不** 接受或证明：

- 决定何时给出快照，或「调用方应当相信」／「开放世界已经相信」  
- `corroborate`／封闭性字节作为授权决定，或进入 `server_gear`  
- 共同核对构成独立密码学信任根（同一程序链）  
- 一阶／开放世界搜索，或有限命题封闭世界以外的判定力  
- tick、事件流、档位、审计链、followers 与拉普拉斯的集成  
- 模块级单例、可逆对账、单一中心  
- 跨进程锁、操作者身份、LICENSE 选定  
- Windows 原生 POSIX（`fcntl` 等）依赖已解决  
- C 生产未改（DSH 自述，本复核未核实）  
- 部署许可、生产已部署、拉普拉斯躯体完成、或全项目完成  
- `l8_complete = true`／`laplace_complete = true`（完成仍需用户确认：DSH 签字且无未解决第三方异议；**两个躯体**都完成之后才谈部署准备）

当前状态（与索引一致；本文件不改索引）：

```text
L1–L7 third_party_review      = ACCEPTED_BY_USER_20261213
L8 dsh_accepted               = true（限定范围）
L8 third_party_review         = 本记录建议 ACCEPT（限定范围；无未解决异议）
l8_complete                   = false   # 留给用户决定，本文件不改索引
laplace_complete              = false
project_complete              = false
production_deployed           = false
```

---

## 9. 裁决

**建议接受（限定声明范围；附说明；无未解决异议）。**

对应英文档次：**accept with notes**（说明见第 7 节，均非 changes required）。

覆盖范围仅限：调用方交出当初选定内容、事后世界、一段封闭性证明字节与 `LaplaceClaim` 的 `corroborate`：先 `declare`（失败才返回 `None`）；精确类型门；`answer(world)` 自核；世界同声明门（失败给 seen 快照）；封闭性逐字节门（失败给 declared 快照）；双门都过才 `recheck(declared, claim)`；任一侧预算被换都不能被另一侧单独通过掩盖；合法 unknown 可完整通过；纯度与不授权；以及提示词点名的 15 项测试（含本机 48 项补充探针与钥匙夹具）。  
**L8 完成、拉普拉斯完成与部署许可均不由此文件单独授予；完成不是部署许可。**

---

## 10. 本机复算哈希速查

| 对象 | SHA-256 |
|---|---|
| L8 复核 ZIP | `2224a484779a4fe14c94661ff7eaaf46d8870931b4f37a6baf82338d6889c299` |
| L8 提示词 | `5bdcebe004fe85e08d42df60757f8c9accd3de50580a8dbcf39d8dd842efaa42` |
| AGENTS.md（章程） | `07d041fd7c1fee9f4b548c85621959c57d57184e5e35a52f5ec3a4f116c0f90c` |
| MANIFEST-L1…L8 文件自身 | `3a89322d…`／`2e2d3f93…`／`0770a43b…`／`80485d72…`／`2e70f79f…`／`06bab282…`／`bd16ffeb…`／`12a31101…` |
| `corroborate.py` | `67b27be034c26257fb662338102cf0808ab6c1dc88af8b0bcf32e4398d3f2e30` |
| `test_laplace_l8.py` | `1a096aec576126e79570f2561eefd12851859dba3df5e5faa5b61e69aadd0100` |
| `HANDOVER-L8.md` | `68f763d71a18d72b832658207ed3e396ae967ea9b630b365aad99f9a6360ef6e` |
| DSH L8 报告／状态单 | `32ca49dd…`／`c5919d43…` |
| L1–L7 原复核 ZIP | `fc748ef4…`／`a2c53cec…`／`16ce7472…`／`919e23ea…`／`1cb378cc…`／`b643aef7…`／`3039d81e…`（未变） |
| 钥匙 closedness | `7d1ed5a47c78d49a1b069cd47c3b41a5de78348fa6d337f2c22ea8652316f16e`（251 字节） |
| 钥匙 proof | `a8b9caa57d9dfdba4cdb9b3b18dd9c58034106c3914f417f7930687d0af891b3`（1049 字节，`entailed`） |
| 探针脚本／输出 | `9d300aeb…`／`d120ad25…` |

复核文件路径：`/workspace/l8-third-party-review-20261214/THIRD-PARTY-REVIEW-GROK-L8.md`

只读确认：用户电脑只做目录列表、拷贝与哈希；未修改 A／B／C；未 commit／push；未联系 Kimi／DeepSeek；未改写交付状态字段；`l8_complete` 保持 `false`。
