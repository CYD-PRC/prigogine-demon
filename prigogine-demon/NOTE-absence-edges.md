# 切片 29：缺席只记边界（仅 box 原型，未部署）

日期：2026-12-11（CST）。只改了本机 `/workspace/prigogine-demon/`。没有改 A/B/C，没有部署，没有 git commit/push，没有读取或打印任何密钥。改动前的副本在 `/workspace/slice29-backup/`。

## 问题：持续的同一种缺席，每拍都在写

切片 28 停掉了观察回声，指数增长没了，但空转仍线性增长：

- 上游为空时，`body_loop.py` 每个 tick 往自己流里追加一条 `upstream.absent`；
- 同伴缺席时，`local_bodies.py` 每个 tick 追加一条 `peer.absent`；
- 同伴每轮观察对方新写的这些缺席记录，又追加 `peer.observed`。

普利高津妖：涨落要被看见，但持续的同一种缺席不是每一拍都新发生的事。流应记下**变化**：缺席开始、缺席结束。持续缺席期间躯体继续 tick，不 fence。

## 这一刀的规则

1. **上游**：从有到无，记一条 `upstream.absent`（payload `edge: "begin"`）。之后连续空转不再追加。上游再次有工作，先记一条 `upstream.present`（`edge: "end"`），再处理工作（`work.pulled`、授权等都在它之后）。一开始就有工作、之前没有缺席记录时，不写 `upstream.present`。
2. **同伴**：从在到缺席，记一条 `peer.absent`（`edge: "begin"`）。持续缺席不再每轮追加。同伴的流又能读到时，记一条 `peer.present`（`edge: "end"`）。同伴再次缺席，再记一条新的 `peer.absent`。
3. **记忆在本躯体自己的不可逆流里**：判断“是否已经处于缺席”，看自己流里最近一次本躯体自己的缺席/恢复记录（上游：`upstream.absent` / `upstream.present`；同伴：按 `peer_id` 看自己的 `peer.absent` / `peer.present`）。不用可丢弃的同伴游标 `peer_cursors.json`。自己的流被删光，记忆丢失，下次会再记一条新的边界；接受，不建中心账本。
   - 自己流里的 `peer.observed`（对同伴事件的观察）不算本躯体自己的边界，即使它观察到的是同伴的 `upstream.absent` 或 `peer.absent`。
4. **授权不变**：unknown 仍拒绝，不默认 LET_GO，流里的 `gear.set` 仍只是声称。这一刀不碰任何授权路径。
5. **观察规则保持切片 28**：同伴的 `peer.observed` 不转记；同伴的 `peer.absent` 按（同伴，缺席躯体）只观察一次；其它同伴事件按同伴事件编号只观察一次。

返回值新增：空转 tick 有 `absence_edge_recorded`（本拍是否写了边界）；同伴读取结果有 `absence_edge_recorded` / `presence_edge_recorded`。没写边界时 `event_id` 为 None。`reason` 仍是 `upstream_absent` / `peer_absent`，`fenced` 仍是 False。

## 空转前后的事件增长

三个躯体，`tick_all`，全部空转：

| 轮 | 改前 a / b / c | 改后 a / b / c |
|---|---|---|
| 1 | 1 / 2 / 3 | 1 / 2 / 3 |
| 2 | 4 / 5 / 6 | 3 / 3 / 3 |
| 3 | 7 / 8 / 9 | 3 / 3 / 3 |
| 5 | 13 / 14 / 15 | 3 / 3 / 3 |
| 10 | 28 / 29 / 30 | 3 / 3 / 3 |

改前每个躯体每轮 +3（自己一条 `upstream.absent`，观察两个同伴各一条）。改后第 3 轮起每轮 +0。每个躯体流里 `upstream.absent` 1 条。

c 缺席，只有 a、b tick：

| 轮 | 改前 a / b | 改后 a / b |
|---|---|---|
| 1 | 2 / 4 | 2 / 4 |
| 2 | 6 / 7 | 4 / 4 |
| 3 | 9 / 10 | 4 / 4 |
| 5 | 15 / 16 | 4 / 4 |

单循环空转 10 轮：改前 10 条 `upstream.absent`，改后 1 条。

边界序列（单循环）：空转 10 轮 → `upstream.absent`；放入工作 → `upstream.present`, `auth.decision`（无交叉核对，unknown，拒绝）；再空转 → `upstream.absent`。

边界序列（a 看 c）：c 缺席 5 轮 → a 自己 `peer.absent(body-c)` 1 条；c 回来 3 轮 → `peer.present(body-c)` 1 条；c 再缺席 3 轮 → 又一条 `peer.absent(body-c)`。

## 改动

| 文件 | 改动 |
|---|---|
| `prigogine/absence_edges.py` | 新增。`AbsenceEdgeMemory`：流式扫一遍本躯体自己的流，得到上游最近边界和每个同伴的最近边界；提供 `note_upstream_absent/present`、`note_peer_absent/present`，只在边界时返回 True。新常量 `upstream.present`、`peer.present`。 |
| `prigogine/body_loop.py` | 上游为空：只在新缺席边界写 `upstream.absent`。取到工作：若自己流里最近上游边界是缺席，先写 `upstream.present`（在 `work.pulled` 之前）。模块说明补切片 29。 |
| `prigogine/local_bodies.py` | `pull_peers` 每次从自己流读一次边界记忆；同伴缺席（`PeerAbsent` / `OSError`）走 `_record_peer_absence_edge`，只在边界写 `peer.absent`；同伴读成功且之前记过缺席，写一条 `peer.present`。模块说明补切片 29。 |
| `prigogine/__init__.py` | 导出 `AbsenceEdgeMemory`、`UPSTREAM_ABSENT_KIND`、`UPSTREAM_PRESENT_KIND`、`PEER_PRESENT_KIND`。 |
| `tests/test_absence_edges.py` | 新增 10 项测试。 |
| `tests/test_body_loop.py` | `test_absent_upstream_continues_not_fenced`：3 轮空转后 `upstream_absent_count >= 3` 改为 `== 1`。每轮 continue、不 fence 的断言不变。 |
| `tests/test_local_bodies.py` | `test_peer_absent_is_fluctuation_not_fence_across_ticks`：`peer_absent_count >= 3` 改为 `== 1`。不 fence 断言不变。 |
| `tests/test_no_observation_echo.py` | `test_peer_absent_observed_once_and_not_fenced`：a、b 自己的 `peer.absent` 5 条改为 1 条（切片 28 注释“每轮照记”被切片 29 取代）。观察同伴缺席只 1 条的断言不变。 |

## 测试

- `tests`：103 项通过（原 93 + 新 10）。
- `audit_chain`：129 项通过，与切片 28 后相同。
- `examples/demo_tick.py`：ALL CHECKS PASSED。

新增 10 项：
1. 单循环空转 10 轮：`upstream.absent` 1 条，流共 1 条；每轮 continue、不 fence；只有第 1 轮 `absence_edge_recorded`。
2. 空转 5 轮 → 放入工作 → 再空转 5 轮：缺席/恢复序列为 absent、present、absent。
3. 一开始就有工作：不写 `upstream.present`。
4. c 缺席 6 轮：a 自己关于 c 的 `peer.absent` 1 条，无 `peer.present`；c 回来 4 轮：`peer.present` 1 条；c 再缺席 3 轮：关于 c 的 `peer.absent` 2 条；序列 absent、present、absent。都不 fence。
5. 三个躯体空转 12 轮：第 4 轮起每个躯体事件数不变；各自 `upstream.absent` 1 条，无 `peer.absent`。
6. 空转后 a 发 w29，b 删游标重读：b、c 各 intake 一次。
7. 空转 3 轮后删掉自己的流：再空转 3 轮，新流里 `upstream.absent` 1 条（记忆丢失，接受，但不每轮写）。
8. 同伴游标每轮删掉：同伴持续缺席仍只 1 条 `peer.absent`（记忆不在游标里）。
9. 自己流里只有观察到同伴 `upstream.absent` / `peer.absent` 的 `peer.observed`：不算本躯体自己的边界。
10. 空转后 `set_own_gear(4)` 再请求 shell：denied，server_gear None，不 fence；同时记下 `upstream.present`。

## 硬不变量（未放松）

fail-closed；未知档位拒绝；永不默认 LET_GO(4)；同伴声称、调用方 server_gear、offer 里的档位、流里的 gear.set 都不授权；禁止 self_authorize；服务端是档位唯一权威；审计链和躯体流只追加；拒绝、上游缺席、同伴缺席、intake 写失败都不 fence。

## 剩余缺口

- **切片 28 的缺席观察去重会吞掉第二次缺席。** 观察同伴的 `peer.absent` 按（同伴，缺席躯体）只记一次。c 回来（a 记 `peer.present`，b 观察得到）再缺席时，a 自己会写第二条 `peer.absent`，但 b 不再观察它。现在一手的缺席记录本身就是边界，可以改为按同伴事件编号观察，不再吞；任务要求保持切片 28 规则，本刀未改。
- **边界事件本身被同伴观察一次。** 每次上游/同伴缺席开始或结束，每个同伴多一条 `peer.observed`。只随变化增长，不随 tick 增长。
- **自己的流被删光**：边界记忆丢失，会再记一条边界。接受。
- **每拍扫自己的流**：`AbsenceEdgeMemory` 每次判定都流式扫一遍自己的流。局部躯体每次 `pull_peers` 已经扫两遍（工作事实、观察记忆），现在是三遍。可以合成一遍，或做可丢弃的增量缓存（缓存丢失就重扫自己的流）。
- **派生计数变义**：`DerivedState.upstream_absent_count` / `peer_absent_count` 现在数的是边界次数，不再是空转 tick 数。
- **审计链不在本刀范围**：审计链上的 AUTH_DECISION 等不受影响；线上旧系统每次 poll 写 SMMB_GEAR_REVOKE 的洪水在 A/B/C，本刀没碰。
- 切片 26–28 的其它缺口沿用：写入者角色只是进程内标签；spool 取出与 `work.pulled` 之间的窗口；广播式 offer。
