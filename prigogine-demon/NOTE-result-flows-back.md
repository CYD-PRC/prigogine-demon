# 切片 33：结果流回发出方（仅 box 原型，未部署）

日期：2026-12-11（CST）。只改了本机 `/workspace/prigogine-demon/`。没有改 A/B/C，没有部署，没有 git commit/push，没有读取或打印任何密钥。改动前的副本在 `/workspace/slice33-backup/prigogine-demon/`。

## 开放系统的双向流动

切片 27 让工作从发出方流向接收方：A 在自己流里追加 `work.offer`，B 读到后在自己流里记 `work.intake`，放进自己的本地上游。但 B 做出决定之后，结果停在 B：`work.done` 用 `item_id`，未绑定审计时只记 `auth.decision`。A 读 B 的尾巴时，这些只是泛泛的 `peer.observed`，A 认不出“我发出的那项工作后来怎样了”。

普利高津妖是开放系统，靠不可逆流动维持秩序。流动应当双向：**工作流出，结果流回**。回流不是对账：

- 没有中心账本，没有共享结果表。结果记在接收方自己的流里，“认出结果”记在发出方自己的流里。
- 不 fence：结果写不进去、发出方缺席、接收方缺席，都不让任何躯体停下。
- 结果不授权：结果里若带档位，只作为声称（`server_gear_claim` + `gear_is_claim: true`），并标 `result_is_authorization: false`。

## 接收方：决定之后追加 `work.result`

`BodyLoop` 原来的一次 tick 拆成 `_tick_inner()`（原逻辑不变，额外把取出的上游项一起返回）和外面的 `_tick()`。`_tick()` 在决定之后调用 `_record_peer_work_result(item, out)`：

- 只针对 `origin == peer_work_intake` 的项。本地普通上游项不追加 `work.result`。
- tick 结果 `status == "ok"`（放行并记下完成）→ `outcome: "done"`。
- `status == "denied"`（未绑定审计的 unknown 拒绝、服务端档位不足、审计失败等）→ `outcome: "denied"`，带 `deny_reason`。
- `status == "result_unrecorded"`（放行了，但审计链里的完成没记上）→ 不是完成，不追加。

`work.result` 追加在**接收方自己的流**里，payload 带：`work_id`、`outcome`、`from_peer`（发出方，来自 intake 时记下的同伴）、`offer_from_body`（offer 里写的 `from_body`，若有）、`body_id`（接收方）、`offer_event_id`、`action`、`decision_event_id`、拒绝原因（若有）、档位声称（若服务端档位已知）。

为了把 offer 里的 `from_body` 带到结果，`work.intake` 的 payload 和放进本地上游的项多了一个 `offer_from_body` 字段。intake 去重不变。

## 发出方：读到指向自己的结果，追加 `work.result.seen`

`pull_peers` 增量读同伴尾巴时，遇到同伴的 `work.result`：

- 判断是否指向自己：结果的 `from_peer` 是自己，或 `offer_from_body` 是自己。两者都不是 → 不认，只是普通观察。
- 指向自己，且这个结果事件还没认过 → 在**发出方自己的流**追加 `work.result.seen`，带 `work_id`、`outcome`、`result_peer_id`（结果所在的同伴）、`result_event_id`、拒绝原因（若有）、档位声称（若有，标 `gear_is_claim`）。
- 去重键是（结果所在同伴，结果事件 id）。记忆来自发出方自己流里已有的 `work.result.seen`，在 `pull_peers` 开头那一次自己流的扫描里一起算出来（切片 30 的单趟扫描）。可丢弃的同伴游标不参与去重。
- 如果追加 `work.result.seen` 失败，对这个同伴的游标停在这条结果之前，下一轮重读再试。结果不丢，不 fence。

同一个结果事件只认一次；不同接收方各自的结果是不同的结果事件，发出方各认一次（广播式 offer 下，B、C 都会收，也都会给结果）。

## 不观察回声，不把结果当 offer

- `work.result.seen` 加入 `ECHO_KINDS`：同伴的 `work.result.seen` 不会被再记成 `peer.observed`。
- `work.result` 本身仍按切片 28/30 被观察一次（按同伴事件 id），不会每轮重复。
- `_peer_work_offer_id` 对 `work.result` / `work.result.seen` 一律返回 None，即使 payload 里写了 `kind: work.offer`，也不会被 intake。

## 发出方缺席：结果留在接收方流里

发出方缺席时，接收方照常决定、照常在自己流里追加 `work.result`，只在缺席边缘记 `peer.absent`，不 fence。发出方回来后读到这条结果，认一次。反过来，接收方在记下结果后缺席，发出方也不 fence；接收方回来后发出方读到并认一次。

## 改动

| 文件 | 改动 |
|---|---|
| `prigogine/body_loop.py` | `tick` 拆为 `_tick_inner`（返回取出的项和原结果）；新增 `_record_peer_work_result`：同伴流入的工作决定后追加 `work.result`。 |
| `prigogine/local_bodies.py` | 新增 `WORK_RESULT_KIND` / `WORK_RESULT_SEEN_KIND`；`ECHO_KINDS` 加入 `work.result.seen`；offer 识别排除结果；intake 与上游项带 `offer_from_body`；自己流单趟扫描新增 `results_seen` 记忆；同伴尾巴读取里识别指向自己的 `work.result`，追加 `work.result.seen`，失败时游标停在结果之前；同伴读取结果新增 `results_seen`、`duplicate_results_skipped`、`result_seen_error`。 |
| `prigogine/__init__.py` | 导出两个新常量，模块说明补切片 33。 |
| `tests/test_result_flows_back.py` | 新增 15 项测试。 |

## 测试

- `tests`：144 项 OK（原 129 + 新 15）。
- `audit_chain`：129 项 OK。
- `examples/demo_tick.py`：ALL CHECKS PASSED（运行改写了 `examples/_demo_data`，已从备份恢复）。

新增 15 项：
1. A offer，B 无审计交叉核对而拒绝：B 流有一条 `work.result`，`outcome: denied`，带 `work_id`、`from_peer: body-a`、`deny_reason: unknown_or_missing_server_gear`；A 下一轮自己流有一条 `work.result.seen`，指向 B 的那条结果事件。
2. B 绑定审计、服务端 4，shell 放行：`outcome: done`，A 认到一次；删 A 游标后再读仍一次。结果里的档位是声称；A 未绑定审计，本地 shell 仍 unknown 拒绝。
3. B 绑定审计、服务端 2：`outcome: denied`，`deny_reason: server_gear_below_required`，A 认到一次。
4. 删掉 A 的同伴游标再读三次：`work.result.seen` 不重复。
5. 发出方 A 缺席期间，B 决定并记下结果，不 fence；A 回来后认一次，再删游标仍一次。
6. 接收方 B 记下结果后缺席：A 连 tick 三轮不 fence；B 回来后 A 认一次；结果仍在 B 流里。
7. 本地普通上游项被拒绝：没有 `work.result`。
8. 三躯体多轮、每轮删游标：没有任何躯体把同伴的 `work.result.seen` 记成 `peer.observed`；B、C 各 intake 一次、各写一条结果；A 对 B、C 的结果各认一次；没有把结果 intake 成 offer。
9. 第三方 C 读到 B 流里指向 A 的结果：C 不追加 `work.result.seen`。
10. 三躯体完成一次往返后空转 12 轮：第 5 轮起各流长度不再增长。
11. 发出方换一个新的 `LocalBody` 对象（无内存状态）、删游标：仍只认一次。
12. `work.result.seen` 追加失败：本轮不认，游标停在结果之前；下一轮认一次；再删游标仍一次。
13. 结果的 `from_peer` 是别人、`offer_from_body` 是自己：认一次。
14. 同伴 `work.result` / `work.result.seen` 的 payload 写了 `kind: work.offer`：不 intake。
15. 放行但完成未记下（`result_unrecorded`）：不追加 `work.result`。

## 硬不变量（未放松）

fail-closed；未知档位拒绝；永不默认 LET_GO(4)；声称档位、结果里的档位都不授权；服务端是档位唯一权威；流只追加；拒绝、缺席、写失败都不 fence；空转不增长；空 segments 目录算缺席；只读不创建；第二次缺席可观察；不追同进程写入者身份。

## 剩余缺口

- **接收方追加 `work.result` 失败**：决定已经做出且 `work.pulled` 已记，结果不会自动补写。tick 结果里有 `work_result_error`，但不重试。
- **`result_unrecorded`**：放行但审计链完成记录缺失时不回流结果，发出方看不到结局。
- **接收方自己的流被删光**：结果和发出方的“已认”记忆都在各自流里。若接收方流被删，结果随之消失；若发出方流被删，发出方重读时会再认一次。不为此建中心账本。
- **广播式 offer**：每个接收方各给一条结果，发出方各认一次；没有指定接收方，也没有“应当有几个结果”的概念（这本来就不是对账）。
- **`work.result` 本身仍被同伴作为 `peer.observed` 观察一次**（按事件 id，不增长）。只有 `work.result.seen` 被当作回声跳过。
- **结果指向谁依赖 intake 时记下的同伴和 offer 的 `from_body`**。同进程里谁都可以往流里写带任意 `from_body` 的 offer 或结果；和切片 26 一样，不用进程隔离或签名去追。
- ~~切片 27 的取出与 `work.pulled` 之间~~：已由切片 34 收住（先 `work.pulled` 再 drop；失败不决定）。
