# 切片 30：观察同伴的缺席/恢复边界，按边界事件编号只观察一次（仅 box 原型，未部署）

日期：2026-12-11（CST）。只改了本机 `/workspace/prigogine-demon/`。没有改 A/B/C，没有部署，没有 git commit/push，没有读取或打印任何密钥。改动前的副本在 `/workspace/slice30-backup/`。

## 问题：第二次缺席被终身去重吞掉

切片 28 为了停观察回声，把“观察到同伴的 `peer.absent`”按（同伴，缺席躯体）终身只记一次。切片 29 之后，一手的 `peer.absent` / `peer.present` 本身已经是边界：持续缺席不再每轮写，c 回来再缺席时才写新的一条。于是出现矛盾：c 缺席、回来、再缺席，a 自己的流里有两条关于 c 的 `peer.absent`（中间一条 `peer.present`），但 b 只观察到第一条。新的一次缺席是新的涨落，同伴应该看见一次。

## 这一刀的规则

1. **边界按同伴那条事件的编号观察。** 观察记忆只有一个键：（来源同伴，同伴事件编号）。同伴的 `peer.absent`、`peer.present`、`upstream.absent`、`upstream.present` 和其它实质事件一样，按这个键只观察一次。切片 28 的终身键（同伴，缺席躯体）及其集合 `absences`、判定 `absence_repeat` 已删除。
2. **同一条边界事件不重复观察。** 重复 tick、删掉可丢弃的同伴游标 `peer_cursors.json` 后重读同伴尾巴，都不会再观察同一条边界。记忆在本躯体自己的不可逆流里（自己的 `peer.observed` 记录里的 `peer_event_id`）。
3. **回声仍不转记**（切片 28）：同伴的 `peer.observed` 不记成自己的 `peer.observed`。
4. **空转不增长保持**（切片 29）。
5. **观察记录多一个信息字段**：观察到同伴的 `peer.absent` / `peer.present` 时，`peer.observed` 里加 `peer_edge_about`（这条边界是关于哪个躯体的）。原有的 `peer_absent_about` 保留。只是信息，不参与授权。
6. **自己流的多遍扫描合成一遍。** `pull_peers` 开头原来扫三遍自己的流（切片 27 工作事实、切片 28 观察记忆、切片 29 边界记忆）。现在 `_own_stream_pull_memory()` 一遍流式读完，同时喂三份记忆。实测一次 `pull_peers` 里对自己流的完整遍历从 3 次降到 1 次（另有派生状态 `catch_up` 的增量读，从字节偏移开始，不是全扫）。没有引入中心状态或新的缓存文件。

授权不变：unknown 拒绝，永不默认 LET_GO(4)。

## 第二次缺席是否被观察到

c 缺席 4 轮 → c 回来 4 轮 → c 再缺席 4 轮，只有 a、b tick：

| | 改前（切片 29） | 改后（切片 30） |
|---|---|---|
| a 自己关于 c 的边界 | absent, present, absent | absent, present, absent |
| b 观察到 a 的关于 c 的边界 | **absent, present**（第二次缺席没被观察） | **absent, present, absent**（各一次，编号与 a 的三条边界事件一一对应） |

之后再 tick 5 轮、删掉 a 和 b 的同伴游标再 tick 5 轮，b 的观察不变，不重复。

## 空转

三个躯体 `tick_all` 全空转，事件数 a / b / c：

| 轮 | 改前 | 改后 |
|---|---|---|
| 1 | 1 / 2 / 3 | 1 / 2 / 3 |
| 2 | 3 / 3 / 3 | 3 / 3 / 3 |
| 3 | 3 / 3 / 3 | 3 / 3 / 3 |
| 5 | 3 / 3 / 3 | 3 / 3 / 3 |
| 10 | 3 / 3 / 3 | 3 / 3 / 3 |

两次缺席之后（c 仍缺席）继续只让 a、b tick，a、b 事件数也不再增长。

## 改动

| 文件 | 改动 |
|---|---|
| `prigogine/local_bodies.py` | 删掉观察记忆里的 `absences` 和 `absence_repeat` 判定；观察只按（来源同伴，同伴事件编号）。新增 `_own_stream_pull_memory()`：一遍读自己的流，得到工作事实、观察记忆、边界记忆；`pull_peers` 用它。`_own_stream_observation_memory`、`_own_stream_work_facts` 改为复用同一逻辑（`_feed_*`），单独调用时行为不变。观察到同伴 `peer.absent` / `peer.present` 时加 `peer_edge_about`。模块说明补切片 30。 |
| `prigogine/absence_edges.py` | `AbsenceEdgeMemory` 增加 `feed(event)`（逐条折叠）和 `load=False`（构造时不自己扫）。`_load` 改为逐条 `feed`。默认行为不变。 |
| `tests/test_observe_absence_edges.py` | 新增 7 项测试。 |

`audit_chain` 源码未改。

## 测试

- `tests`：110 项通过（原 103 + 新 7）。
- `audit_chain`：129 项通过（只跑 `test_*.py`），与切片 29 后相同。
- `examples/demo_tick.py`：ALL CHECKS PASSED。

新增 7 项：
1. c 缺席、回来、再缺席：a 自己关于 c 的边界为 absent、present、absent；b 观察到 a 的这三条，顺序相同，编号一一对应，各一次。
2. 之后重复 tick，再删掉同伴游标重读：b 的观察不变；没有任何同伴事件被观察两次；没有观察的观察。
3. 三个躯体空转 12 轮：第 4 轮起事件数不变。
4. 两次缺席之后 c 仍缺席，a、b 继续 tick：事件数不再增长。
5. a 发出 w30，中间 c 缺席、回来、再缺席，b 删游标重读：b 只 intake 一次。
6. 一次 `pull_peers` 对自己流的完整遍历只有 1 次。
7. 两次缺席之后 `set_own_gear(4)` 再请求 shell：denied，server_gear None，不 fence。

所有场景都不 fence。

## 测试时发现的一点（未改）

`EventStream._segment_paths()` 会在 segments 目录被删后把它重建（“local recovery”）。所以测“c 缺席”时，如果去读 c 自己的 `EventStream`（例如 `count_events()`），c 的 segments 目录会被重建，a、b 就看到 c 回来了，并各记一条 `peer.present`。第一次跑场景脚本时因此多出一条 `peer.present`。这不是同伴读取造成的：同伴读取用 `list_peer_segment_paths`，不建目录。新测试避开了这一点，只 tick a、b，不碰 c 的流对象。是否要让 `count_events` / `iter_events` 不重建目录，本刀没改。

## 硬不变量（未放松）

fail-closed；未知档位拒绝；永不默认 LET_GO(4)；同伴声称、调用方 server_gear、offer 里的档位、流里的 gear.set 都不授权；禁止 self_authorize；服务端是档位唯一权威；审计链和躯体流只追加；拒绝、上游缺席、同伴缺席、intake 写失败都不 fence。

## 剩余缺口

- **每次边界每个同伴多一条观察。** 每次缺席开始或结束，每个观察到它的同伴多一条 `peer.observed`。只随变化增长，不随 tick 增长。
- **自己的流被删光**：观察记忆和边界记忆都丢失，重读同伴尾巴会把同伴的边界再观察一次。与切片 27–29 同一性质，接受，不建中心账本。
- **自己的流每拍仍被完整读一次以上**：`pull_peers` 一次；`BodyLoop` 判上游边界时 `AbsenceEdgeMemory` 再完整读一次。后者在 pull 之后，中间可能追加了记录，没有并进来。可以做可丢弃的增量缓存（丢了就重扫自己的流）。
- **读自己的流会重建 segments 目录**（见上）。
- **审计链不在本刀范围**；线上旧系统每次 poll 写 SMMB_GEAR_REVOKE 的洪水在 A/B/C，本刀没碰。
- 切片 26–28 的其它缺口沿用：写入者角色只是进程内标签；spool 取出与 `work.pulled` 之间的窗口；广播式 offer。
