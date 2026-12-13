# 切片 28：不转记观察回声（仅 box 原型，未部署）

日期：2026-12-11（CST）。只改了本机 `/workspace/prigogine-demon/`。没有改 A/B/C，没有部署，没有 git commit/push，没有读取或打印任何密钥。改动前的副本在 `/workspace/slice28-backup/`。

## 问题：回声，不是新的流

切片 23 起，`_pull_one_peer` 对同伴尾巴里的**每一条**事件都往自己流里追加一条 `peer.observed`，包括同伴的 `peer.observed`。于是：

- A 记下 B 的事件；
- B 读到 A 的这条 `peer.observed`，再记一条“我看见 A 看见我”；
- A 又读到 B 的这条，再记一条……

三个躯体互相 tick，`peer.observed` 每轮大约翻几倍：

| 轮 | a | b | c |
|---|---|---|---|
| 1 | 0 | 2 | 7 |
| 2 | 15 | 28 | 50 |
| 3 | 86 | 144 | 239 |
| 5 | 1700 | 2758 | 4471 |
| 6 | 7243 | 11728 | 18986 |

普利高津妖：流要带走发生过的事。“我看见你看见我”再写一遍，不带来任何新的发生，只消耗。

## 这一刀的规则

1. **同伴的 `peer.observed` 不再转记。** 读到就跳过，不追加自己的 `peer.observed`。游标照常前进。
2. **同伴的 `peer.absent` 只观察一次。** 同一个同伴、关于同一个缺席躯体的 `peer.absent`，只在第一次看到时记一条观察（记下 `peer_absent_about`）。之后这个同伴每轮重复写的 `peer.absent` 不再转记。
   - 躯体**自己**发现同伴缺席时写的 `peer.absent` 不变：每轮照记，这是它自己的一手涨落记录。
3. **其它同伴事件按同伴事件编号只观察一次。** work.offer、auth.decision、work.done、gear.set（声称）、work.intake、work.pulled、upstream.absent 等，每个同伴事件只记一条观察。
4. **“已经观察过”的记忆在自己的不可逆流里。** 每次 `pull_peers` 从自己流里的 `peer.observed` 记录算出：
   - 已观察的（来源同伴，同伴事件编号）；
   - 已观察的缺席（来源同伴，缺席的躯体）。

   同伴游标 `peer_cursors.json` 仍是可丢弃缓存，不作为记忆。删掉游标重读同伴尾巴，不会重复记观察。
5. **工作 intake 不变。** 跳过回声后仍检查这条是不是 work.offer；切片 27 的去重（按自己流里的 `work.intake`）原样保留。回声夹在两条 offer 之间也不影响收下。

不追写入者身份，不做全前缀证明，不 fence。

## 改动后的数量

同样场景：三个躯体，A 发一条 offer，`tick_all`：

| 轮 | a | b | c |
|---|---|---|---|
| 1 | 0 | 2 | 5 |
| 2 | 6 | 6 | 7 |
| 3 | 8 | 8 | 9 |
| 5 | 12 | 12 | 13 |
| 6 | 14 | 14 | 15 |

第 6 轮之后每个躯体每轮只多 2 条，来自同伴每轮新写的 `upstream.absent`（见剩余缺口）。不再有“观察的观察”的指数增长。三个躯体对 w1 的 intake：a 0（发出方）、b 1、c 1，不变。

c 缺席、只有 a 和 b 互相 tick：

| 轮 | 改前 a 观察 / b 观察 | 改后 a 观察 / b 观察 |
|---|---|---|
| 1 | 0 / 2 | 0 / 2 |
| 2 | 4 / 8 | 2 / 3 |
| 5 | 40 / 50 | 5 / 6 |

a 自己的 `peer.absent` 仍每轮一条（第 5 轮 5 条）；a 观察 b 的缺席只记 1 条。都不 fence。

## 改动

| 文件 | 改动 |
|---|---|
| `prigogine/local_bodies.py` | 新增 `ECHO_KINDS = {peer.observed}`；新增 `_own_stream_observation_memory`（从自己流算已观察事件与已观察缺席）和 `_observation_decision`（observe / echo / already_observed / absence_repeat）；`_pull_one_peer` 按判定决定是否追加 `peer.observed`，跳过时游标照常前进；观察同伴 `peer.absent` 时记下 `peer_absent_about`；同伴读取结果新增 `echo_skipped`、`already_observed_skipped`。模块说明补切片 28。 |
| `prigogine/__init__.py` | 导出 `ECHO_KINDS`。 |
| `tests/test_no_observation_echo.py` | 新增 6 项测试。 |
| `tests/test_work_flow.py` | 切片 27 第 2 项原来用 `observed >= 1` 证明“确实重读了 A 的尾巴”。现在重读不会重复记观察，改为 `observed == 0` 且 `already_observed_skipped >= 1`。intake 去重的断言不变。 |

## 测试

- `tests`：93 项通过（原 87 + 新 6）。
- `audit_chain`：129 项通过，与切片 27 后相同。

新增 6 项：
1. 三个躯体互相 tick 10 轮：没有任何躯体记下同伴的 `peer.observed`；从第 3 轮起每轮增量不超过 4，第 10 轮总数小于 60。
2. work.offer 被 b、c 各观察一次，各 intake 一次。
3. 删掉 b 的游标三次重读：b 对 a 的观察列表不变；b 的任何同伴事件都没有被观察两次；w3 只 intake 一次。
4. c 缺席、a 和 b 各 tick 5 轮：a 自己的 `peer.absent` 5 条；a 观察 b 的缺席 1 条（`peer_absent_about = body-c`），b 观察 a 的缺席 1 条；都不 fence。
5. 手工构造 A 的流：回声、回声、offer、回声、同编号 offer。b 跳过 3 条回声，offer 收下一次，重复 offer 跳过；游标前进到 A 流末尾；再 pull 不重复。
6. gear.set（声称）、auth.decision、work.done、work.offer 各被 b 观察一次；b 的派生服务端档位仍为 1。

## 硬不变量（未放松）

fail-closed；未知档位拒绝；永不默认 LET_GO(4)；同伴声称、调用方 server_gear、offer 里的档位都不授权；禁止 self_authorize；服务端是档位唯一权威；审计链和躯体流只追加；拒绝、上游缺席、同伴缺席、intake 写失败都不 fence。

## 剩余缺口

- **线性增长仍在：同伴的 `upstream.absent`。** 空转时每个躯体每轮往自己流里写一条 `upstream.absent`，同伴每轮观察一次，所以 `peer.observed` 每轮线性增加（约每轮 2 条）。它不是观察的回声，任务只点名了 `peer.observed` 和 `peer.absent`，本刀没有压制它。要消掉，可以像缺席一样只观察第一次，或者让空转不写 `upstream.absent`；后者会改变躯体自己的流，未做。
- **第二次缺席不单独记。** 缺席观察按（同伴，缺席躯体）只记一次。若 c 回来又再次缺席，b 自己会继续每轮写 `peer.absent`，但 a 不会再为 b 的这次新缺席记观察。
- **自己的流被删光**：观察记忆在自己流里。自己的流被整个删掉，重读同伴尾巴会再观察一次。与切片 27 的 intake 记忆同一性质，不为此建中心账本。
- **每次 `pull_peers` 扫两遍自己的流**（工作事实一遍，观察记忆一遍）。是局部流，可以合成一遍或做成可丢弃的增量缓存。
- 切片 27 的其它缺口沿用：spool 取出与 `work.pulled` 之间的窗口；广播式 offer；审计链 AUTH_DECISION 不带 work_id。切片 26：写入者角色只是进程内标签。
