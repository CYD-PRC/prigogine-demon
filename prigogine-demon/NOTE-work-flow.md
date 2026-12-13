# 切片 27：工作在躯体之间流动（仅 box 原型，未部署）

日期：2026-12-11（CST）。只改了本机 `/workspace/prigogine-demon/`。没有改 A/B/C，没有部署，没有 git commit/push，没有读取或打印任何密钥。改动前的副本在 `/workspace/slice27-backup/`。

## 这是躯体之间的流动，不是对账

切片 23 让多个局部躯体能读同伴流的新尾巴，并在自己的流里记 `peer.observed` / `peer.absent`。但那时只是“看见”，还没有东西沿着这些流从一个躯体流到另一个躯体。

这一刀让**工作**流动：

- A 把一项工作作为不可逆记录 `work.offer`（带工作编号 `work_id`）追加进 **A 自己的流**。
- B 增量读到 A 的尾巴，发现这条 offer，就把它收进 **B 自己的本地上游**（B 的 spool），并在 **B 自己的流**里追加 `work.intake`。
- B 的循环随后从自己的本地上游取出这项工作，过 **B 自己的授权**：审计链交叉核对的服务端档位。

这里没有中心账本，没有谁来分配工作，也没有把几条流对成一份“正确的全局状态”。offer 留在发出方的流里，intake 记在接收方的流里，各自是各自流上的不可逆事件。这是开放系统里的流动：工作从一条流穿过局部，进入另一条流。它不是拉普拉斯式的对账。

## 同一工作编号只收一次：记忆在自己的不可逆流里

- 同伴游标 `peer_cursors.json` 是可丢弃缓存。删掉它，B 会从头重读 A 的尾巴。
- 是否已经收过某个 `work_id`，**只看 B 自己流里已经记下的 `work.intake`**。已经有，就不再追加 intake，也不再放进本地上游。
- 没有为此新建任何中心文件或共享账本。三个躯体的 colony 根目录下仍然只有 `body-a` / `body-b` / `body-c` 三个目录。
- 两个同伴各自 offer 了同一个 `work_id`，B 也只收一次。
- 如果 B 写 `work.intake` 失败，B 把对这个同伴的游标停在这条 offer 之前，下一轮重读再试。不会丢，不 fence。

## 本地上游丢了：从自己流里补回，不重复

B 收下工作后，工作先作为 `work.intake` 落进 B 自己的流，再追加到 B 的本地上游 spool。B 的循环从 spool 取出这项工作时，在 B 自己的流里记一条 `work.pulled`。

每次读同伴前，B 从自己的流算出：
- 已收：有 `work.intake` 的编号；
- 已取：有 `work.pulled` 的编号；
- 在队：还在 spool 里的编号。

已收、但既不在队也没取过的编号，从自己流里的 intake 记录重新放回本地上游，只放一次。这样 intake 与 spool 追加之间崩了、或者 spool 丢了，工作不会丢，也不会重复收。

## 授权：同伴不能授权，offer 里的档位只是声称

- offer 里带的档位（`claimed_gear`，或写成 `server_gear` 的）在 `work.intake` 里记为 `offer_claimed_gear`，并标 `offer_gear_is_claim: true`。放进本地上游时只作为 `claimed_gear`。
- B 处理这项工作时，走原来的授权路径：有审计交叉核对就用交叉核对的服务端档位；没有就是 unknown，拒绝。切片 24–26 的规则没有放松。
- 测试：offer 声称 4 档、B 没绑定审计 → shell 拒绝（unknown）。B 绑定审计、服务端交叉核对为 2 → shell 拒绝（`server_gear_below_required`）。服务端升到 4 后，新的 offer 在 B 这里放行。放行来自服务端，不来自 offer。

## 同伴缺席：offer 不丢，发出方继续

- B 的流不在时，A 照常 `offer_work`，照常 tick，每轮在自己流里记 `peer.absent`，不 fence。offer 一直在 A 的追加式流里。
- B 回来后，从自己的游标接着读 A 的尾巴，收到这条 offer，intake 一次。
- 即使 B 回来时自己的流是空的（被删后本地重建），它也会从 A 的流里读到 offer 并收下。offer 在发出方那里没有丢。

## 改动

| 文件 | 改动 |
|---|---|
| `prigogine/local_bodies.py` | 新增 `offer_work(work_id, action=..., claimed_gear=...)`：往自己的流追加 `work.offer`。同伴尾巴读取里识别 `work.offer`，调用 `_intake_peer_offer`：按自己流里的 `work.intake` 去重，先追加 `work.intake`，再放进本地上游。新增 `_own_stream_work_facts`（从自己流算已收/已取）和 `_requeue_intake_backlog`（补回丢失的本地上游项）。intake 写失败时游标停在 offer 之前。同伴读取结果新增 `intaken`、`duplicate_offers_skipped`、`intake_error`。 |
| `prigogine/body_loop.py` | 从上游取出的项如果 `origin == peer_work_intake`，在本躯体自己的流里追加 `work.pulled`。其它行为不变。 |
| `prigogine/__init__.py` | 导出 `WORK_OFFER_KIND` / `WORK_INTAKE_KIND` / `WORK_PULLED_KIND`，模块说明补切片 27。 |
| `tests/test_work_flow.py` | 新增 8 项测试。 |

## 测试

`tests`：87 项通过（原 79 + 新 8）。`audit_chain`：129 项通过，与切片 26 后相同。

新增 8 项：
1. A 发出 offer，B 收到并 intake 一次，工作进入 B 的本地上游；offer 仍在 A 的流里；B 没有写 A 的流。
2. B 的同伴游标删除后重读 A 的尾巴：不重复 intake，也不重复放进上游；再删再读仍是一次。
3. 两个同伴 offer 同一编号，B 只收一次。
4. B 缺席（B 的流移走）：A 连 tick 三轮，不 fence，记 `peer.absent`，offer 仍在 A 的流里。B 带着原流回来后 intake 一次。
5. offer 声称 4 档，B 未绑定审计：intake 记下声称，shell 拒绝，unknown。
6. offer 声称 4 档，B 绑定审计、服务端 2：shell 拒绝；服务端 4 后，新 offer 放行。
7. 三个躯体 offer、tick、删游标、再 tick 之后，colony 根目录只有三个躯体目录，没有任何 ledger / centre / quorum 文件；每个接收方对每个编号只收一次。
8. intake 之后 spool 丢失：下一轮从自己流补回上游一次；取出之后不再补。

## 硬不变量（未放松）

fail-closed；未知档位拒绝；永不默认 LET_GO(4)；claimed_gear、调用方 server_gear、offer 里的档位都不授权；禁止 self_authorize；服务端是档位唯一权威；审计链和躯体流只追加；拒绝、上游缺席、同伴缺席、intake 写失败都不 fence。

## 剩余缺口

- **接收方自己的流被删光**：intake 记忆在接收方自己的流里。如果 B 的流被整个删掉，B 重读同伴 offer 时会再收一次。不为此建中心账本，这是局部记忆随局部流一起丢失的代价。
- ~~spool 取出与 `work.pulled` 之间~~：已由切片 34 收住。同伴项先 peek、先记 `work.pulled`、成功后再 drop；失败不决定、不 drop。
- **观察回声**：同伴之间会把对方的 `peer.observed` 再记成 `peer.observed`，每个 tick 都会增长（切片 23 起就有）。不影响 intake 去重，但会让流变长。可以考虑不观察同伴的观察记录。
- **每次读同伴都扫一遍自己的流**，算已收/已取。这是局部流，不是中心账本，但自己的流很长时这一步是线性的。可以做成可丢弃的本地增量缓存。
- **广播式 offer**：offer 写在发出方自己的流里，所有读它尾巴的同伴都会各自收下。没有指定接收方，也没有“完成回执”流回发出方。
- **审计链里的 AUTH_DECISION 不带 `work_id`**。同伴来的工作在审计链上无法按编号追到；B 自己流里的 `work.pulled` 和（未绑定时的）`auth.decision` 带编号。
- 切片 26 的缺口沿用：写入者角色只是进程内标签；旁流窗口仍在。本刀没有追操作系统级或密码学身份。
