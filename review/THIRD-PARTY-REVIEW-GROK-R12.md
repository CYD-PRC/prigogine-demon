# 第三方累计复核记录（Grok Bot / Haro）— R1–R12

日期：2026-12-13（Asia/Shanghai）  
复核方：Grok Bot（Haro），与用户 CYD 共同做第三方复核；本记录为执行侧只读复算  
对象：累计包 `PRIGOGINE-CUMULATIVE-THIRD-PARTY-REVIEW-20261213.zip`  
工作副本：`/workspace/third-party-review-20261213/`（仅本机 box；未写入用户 D 盘，未改 Kimi 工作区，未改 GitHub，未改线上 A/B/C；未 commit / push / 部署；未联系 Kimi 或 DeepSeek）

对照先验：`/workspace/third-party-review-20261212/`（累计 ZIP `2218386f…217a1d`；意见为接受 R1–R7R2 累计基线，非项目完成）

---

## 总览（五件事）

| 项 | 结论 |
|---|---|
| 1. 包／清单同一性 | **PASS** |
| 2. 声明范围内的测试与反例 | **PASS**（Linux 独立复算） |
| 3. DSH 签字是否可复核 | **可复核**（12 阶段 ACCEPT + R7 未签谱系保留） |
| 4. 是否存在未解决异议 | **无真正异议**；仅有已声明边界与若干环境／文档说明 |
| 5. 是否接受当前累计基线 | **建议接受**（限定声明范围；项目完成 = false） |

本 ACCEPT **不**表示：独立密码学信任根、跨进程互斥、Windows 原生支持、许可证确认、或全项目完成。  
**不建议部署。**

---

## 1. 包／清单同一性

### 外层累计包

| 对象 | 期望 | 实测 |
|---|---|---|
| 累计 ZIP SHA-256 | `fb6732f570e1e2effe08ae8b03e2ef434be8d3595f25ce19dcb967d68178a000` | **一致** |
| ZIP 文件条目 | 104 | **104**（Python `zipfile` UTF-8 解包） |
| `HANDOVER-CURRENT-20261213.md` | `10950ed7c944a5eb0e18bd3c071cd19373c17ac867c87716c637ee5ab6df855a` | **一致**（交付件与包内字节相同） |
| `THIRD-PARTY-REVIEW-GUIDE-20261213.md` | `d8fee3ce0a8e029de2a520dc1e669d144a95d1e724138115e38e05631a7a50bc` | **一致** |
| `CUMULATIVE-REVIEW-INDEX-20261213.json` | `0b773a7a31048f5f5474e0dfc7d372d1bc98a6b6475efdd686796c7c711d8aa6` | **一致** |
| `SIGNED-CHAIN-VERIFY-20261213.json` | `403b9d2fb6c52da0daf40b353050ea36f44248110f6e301ad6a6a90ec0521931` | **一致** |

### 内嵌当前源码包（R12）

| 对象 | 期望 | 实测 |
|---|---|---|
| `PRIGOGINE-AUDIT-BENCH-R12-20261213.zip` | `0dccf8c3dabb2bf47bf8c3cd58e1491f8aef1f0002ab93053686b2640d9351d8` | **一致** |
| `MANIFEST-R12.sha256` 文件自身 | `bfc89cd4cd9d6e910c50a518d53cf50fda868715fab59718682b149116fa9043` | **一致** |
| 清单逐文件 | 267/267 | **267/267 OK**（UTF-8 解包后核对） |

### 最终 wheel／RECORD

| 对象 | 期望 | 实测 |
|---|---|---|
| `dist/prigogine_demon-0.1.0-py3-none-any.whl` | `7276d667031a4a57ede6fd40d77bc973e52d6609232b612da6eb6d3e3ad719c2` | **一致** |
| wheel 条目数 | 25 | **25** |
| RECORD 自洽（哈希／大小） | 25/25 | **25/25 PASS** |
| 禁止入包路径（`test_*.py`、followers 测试／辅助目录、audit_chain bench/gen） | 不存在 | **未出现** |
| `audit_chain/legacy_load.py` | 必须保留 | **在** |

### 签字报告／状态单

索引中 12 个已签阶段各 2 件 + R7 未签谱系 2 件，相对包内文件：**26/26 哈希匹配**。  
`SIGNED-CHAIN-VERIFY-20261213.json` 所载 24 个已签文件哈希：**24/24 PASS**（不含 R7 未签件，符合“已签字阶段”计数）。

R7 初版：

- `review/DSH-R7-REVIEW-20261212.md`、`review/ATTESTATION-DSH-R7-20261212.md` **存在**
- 结论均为 **CHANGES REQUIRED / 不签字**
- 阻断：并发 close/close 可产生 2 条 `work.review.resolved`
- 由 R7R2 修复并签字；谱系保留

### 与 2026-12-12 先验包的签字件字节对照

| 集合 | 结果 |
|---|---|
| R1–R6 与 R7R2 共 14 个签字报告／状态单 | **与先验累计包逐字节相同** |
| R7 未签 2 件 | 与先验累计包 **哈希不同**，但换行规范化（CRLF↔LF）后 **正文完全相同**；结论仍为 CHANGES REQUIRED。属打包换行差异，**不是改写拒绝结论** |

R8–R12 签字件为独立 DSH ACCEPT 报告／状态单（写明审计者 DeepSeek、包哈希、限定范围 ACCEPT）。对应 `VERIFICATION-R*.json` 仍为施工方送审记录（例如 R8 为 `READY_FOR_DEEPSEEK_REVIEW_NOT_SIGNED` / `deepseek_signed: false`），**未把 VERIFICATION 冒充 DSH 签字**。

### 跑 demo 后的工作副本

独立复算中 `python3 examples/demo_tick.py` 会改写 `examples/_demo_data/**`。复算后工作树相对 `MANIFEST-R12`：**261 OK / 6 FAIL**，失败项全部在 `_demo_data`。**ZIP 内部相对清单仍为 267/267**。不以 demo 改写后的工作树冒充包同一性。

---

## 2. 谱系（R7R2 → R12）

累计包内各阶段 `MANIFEST-*.sha256` 文件数：

| 阶段 | 文件数 | 相对上一阶段 |
|---|---|---|
| R1 | 134 | — |
| R2 | 136 | +2 |
| R3 | 138 | +2 |
| R4 | 140 | +2 |
| R5 | 142 | +2 |
| R6 | 144 | +2 |
| R7 | 146 | +2 |
| R7R2 | 146 | +0（改实现／测试；与先验一致） |
| R8 | 200 | +54 |
| R9 | 228 | +28 |
| R10 | 243 | +15 |
| R11 | 255 | +12 |
| R12 | 267 | +12 |

R7R2 清单文件哈希前缀 `8cdff73a…` 与 12 日复核记载一致。R8–R12 范围与索引／DSH 报告一致：共享写锁与可丢弃索引 → wheel／导入 → 剔 `test_*.py` → 剔 followers 辅助目录 → 剔 audit_chain bench/gen 并保留 `legacy_load`。

---

## 3. Linux 独立复算

环境：本机 box，用户 **`box` uid=1000**，Python **3.13.5**（DSH 记载为 3.11.6／常在 root 路径）。  
源码：`current-utf8/prigogine-demon`（UTF-8 解包）。  
原始日志目录：`/workspace/third-party-review-20261213/logs/`

### 指南第 2 节全套

| 命令 | 结果 | 日志 |
|---|---|---|
| `python3 -m unittest discover -s tests` | **Ran 291，OK**；本环境 **skipped=0** | `logs/tests-unittest.txt` |
| `cd audit_chain && python3 -m unittest discover` | **Ran 129，OK** | `logs/audit_chain-unittest.txt` |
| `python3 examples/demo_tick.py` | **ALL CHECKS PASSED** | `logs/demo_tick.txt` |
| followers `tests` | **9/9 OK** | `logs/followers-tests.txt` |
| followers `real_apply` | **6/6 OK** | `logs/followers-real_apply.txt` |
| followers `proof_window` | **7/7 OK** | `logs/followers-proof_window.txt` |

关于 skip：DSH 写 “1 existing skip”。`tests/test_legacy_base_scan.py` 在 root 下会对权限拒绝用例 `skipTest`。本机 uid=1000 非 root，该用例实跑，故 **skipped=0**。与 12 日复核相同，**不构成基线异议**。

### 指南第 3 节定向模块

| 模块 | 结果 |
|---|---|
| `tests.test_recovery_integrity_r1` | 12 OK |
| `tests.test_recovery_hash_chain_r2` | 4 OK |
| `tests.test_recovery_event_id_gaps_r3` | 3 OK |
| `tests.test_recovery_anchor_r4` | 4 OK |
| `tests.test_sender_review_policy_r5` | 7 OK |
| `tests.test_sender_review_backfill_r6` | 5 OK |
| `tests.test_human_review_resolution_r7` | 9 OK（含并发 close/close、close/reoffer、reoffer/reoffer） |
| `tests.test_stream_write_lock_r8` | 5 OK（同 root 共享锁、锁顺序、索引丢弃重建、offer∥pull／tick） |
| `tests.test_packaging_r9` | 2 OK |

汇总日志：`logs/focused-modules.txt`。全部 EXIT 0。

---

## 4. R8–R12 相对提示词／签字范围的核对

### R8（对照 `/workspace/kimi-next-round/KIMI-PROMPT-R8.md`）

| 要求 | 实测 |
|---|---|
| EventStream 按 resolved root 共享写锁 | `_WRITE_LOCKS` + `_write_lock_for`；同 root 两实例 `a._lock is b._lock == True` |
| 锁顺序 tick → write | `offer_work`／`pull_peers`／`human_resolve_review`／`LocalBody.tick` 先取 tick 锁；`append` 再取写锁；注释与 R8 测试 `test_tick_then_write_lock_order` 覆盖 |
| 可丢弃人工索引，不写进审计链 | `LocalBody._review_index` 仅内存；签名校验失败即丢弃；无 `review_index_path`；删除／损坏后不产生第二条 resolution（R8 测试覆盖） |
| 不把 README 改成“待复审” | 无“待复审”措辞 |
| 复制已有签字件 | `SIGNATURE-COPY-RESULT.json` 记载 copied_exact；嵌套树 `review/` 含 R1–R11 等 DSH 件 |
| `.gitignore` 数据目录 | 已含 `**/_data/`、`**/tests_append/`、`examples/_demo_data/`、`**/segments/` |
| 归档切片 40 HANDOVER | `HANDOVER-20261211-slice40.md` 存在；`HANDOVER.md` 为短指针 |
| 修正 AGENTS“不是 git 仓库” | 已改为“GitHub 已有提交，同一性仍以清单为准” |
| 不代选 LICENSE | 仍无 LICENSE（声明边界） |

说明：人工裁决的 scan+append 临界区由 **tick 锁**串行化；写锁包住每次 `append`。这与 DSH R8“tick 锁 → 写锁”表述一致，且限定为进程内。外部若绕过 LocalBody API 直接写流，仍依赖“一条链一个写入者”纪律——包与签字均未宣称跨进程互斥。

### R9–R12

与各自 DSH ACCEPT 及最终 25-entry wheel 一致：打包导入 → 去 `test_*.py` → 去 followers 辅助目录 → 去 audit_chain bench/gen、保留 `legacy_load`。本机 RECORD／禁止路径检查与之相符。

---

## 5. 硬不变量抽查（本机探针）

| 项 | 结果 |
|---|---|
| 未知／缺失档位拒绝、永不默认 LET_GO | `gears.py`／`body_loop.py` 明文约束仍在 |
| `self_authorize` 不可达 | gear 99 + `self_authorization_forbidden` |
| append-only | `rewrite`／`delete_event`／`truncate` 均抛 `AppendOnlyError` |
| torn tail | 故意截断行后 `iter_events` 抛 `EventStreamIntegrityError`（`stream_torn_tail`） |
| 同 root 写锁共享／异 root 不共享 | 探针确认 |

---

## 6. 文档与声明边界

### 文档滞后（说明项，非阻断）

内嵌源码树中：

- `README.md` 仍写“已签字阶段为 R1…R7R2”且“R8 尚未经 DeepSeek 审计签字”；
- `HANDOVER.md` 仍写“R12 尚未经 DeepSeek 审计签字”，锚点仍指向 `MANIFEST-R7R2.sha256`。

这与 **累计包**内已有的 R8–R12 DSH ACCEPT 以及 `HANDOVER-CURRENT-20261213.md`（正确列出 12 个已签阶段、`project_complete=false`）不一致。R9–R12 签字范围本就是打包清理，未要求同步改 README 至 R12。  
**累计交接件表述正确；不以过时 README 句否定签字件。** 建议后续单独修文档指针，但不作为本轮对声明范围的未解决异议。

### 已声明边界（不是异议）

与索引 `boundaries` 及交接一致，本复核 **不**把下列缺口升格为异议：

- checkpoint 不是独立密码学信任根；
- 无跨进程锁／操作者身份认证；`human_initiated` 仅为角色标签；
- 无自动重发／多待办批量协调；
- 自有流删除与无锚尾真实性限制仍在；
- 无 LICENSE；
- Windows 原生受 POSIX（fcntl／resource／geteuid）限制；
- 源码保留测试与基准，仅 wheel 过滤。

---

## 7. 是否存在未解决异议

**无。** 未发现：

- 外层／内嵌包或 267 清单哈希对不上；
- 24 已签件或 R7 谱系缺失／结论被改写（R7 仅换行符差异）；
- 声明范围内复算失败；
- R8 写锁／索引／锁顺序未落地或文档宣称跨进程单写者；
- wheel 混入测试／bench 或丢失 `legacy_load`；
- 把 `project_complete` 或生产部署写成 true。

---

## 8. 复核意见（非用户最终裁决）

**建议接受当前累计验收基线**，作为 R1–R6、R7R2、R8–R12 已签字范围的固化点，供后续工作对照。

理由：

1. 累计包、内嵌 R12 源码包、267 清单、wheel/RECORD、24 已签件 + R7 谱系均可独立复算一致；  
2. 相对 12 日基线，R1–R6／R7R2 签字件字节未变；R8–R12 为真实 DSH ACCEPT，而非 VERIFICATION 冒充；  
3. Linux 上全套回归（291／129／demo／9-6-7）与 R1–R9 定向模块（含 R8 锁与索引）通过；  
4. 硬不变量抽查仍成立；声明边界未被签字措辞吞掉；  
5. 状态仍为 `third_party_review` 待本复核、`project_complete=false`、`production_deployed=false`。

**明确不接受的外延：**

- 不把本建议写成独立密码学信任根；  
- 不把进程内 RLock 写成跨进程互斥；  
- 不把本基线写成 Windows 原生已支持或已选定 LICENSE；  
- **不把全项目标为完成，不建议部署。**

最终是否接受由用户 CYD 裁决。本文件仅为第三方复核执行侧记录。

---

## 附录：关键实测哈希速查

```text
累计 ZIP                 fb6732f570e1e2effe08ae8b03e2ef434be8d3595f25ce19dcb967d68178a000
HANDOVER-CURRENT-20261213 10950ed7c944a5eb0e18bd3c071cd19373c17ac867c87716c637ee5ab6df855a
GUIDE-20261213            d8fee3ce0a8e029de2a520dc1e669d144a95d1e724138115e38e05631a7a50bc
INDEX-20261213            0b773a7a31048f5f5474e0dfc7d372d1bc98a6b6475efdd686796c7c711d8aa6
SIGNED-CHAIN-VERIFY       403b9d2fb6c52da0daf40b353050ea36f44248110f6e301ad6a6a90ec0521931
R12 源码 ZIP              0dccf8c3dabb2bf47bf8c3cd58e1491f8aef1f0002ab93053686b2640d9351d8
MANIFEST-R12 文件         bfc89cd4cd9d6e910c50a518d53cf50fda868715fab59718682b149116fa9043
wheel                     7276d667031a4a57ede6fd40d77bc973e52d6609232b612da6eb6d3e3ad719c2
先验累计 ZIP（12 日）     2218386f6eecb222a188d997493029b779cc8f13f10a941bca61a4c6e3217a1d
```

复算身份：`uid=1000(box)`，Python 3.13.5，Asia/Shanghai  
复算命令工作目录：`/workspace/third-party-review-20261213/current-utf8/prigogine-demon`  
本记录路径：`/workspace/third-party-review-20261213/THIRD-PARTY-REVIEW-GROK-R12.md`
