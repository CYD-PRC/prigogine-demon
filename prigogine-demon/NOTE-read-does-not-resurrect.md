# 切片 31：读取不会把缺席的躯体造回来

只改本机原型 `/workspace/prigogine-demon/`。线上 A/B/C 未动，没有 commit/push，没有部署。

## 问题（切片 30 测试时发现）

`EventStream.__init__` 会 `mkdir` segments 目录，没有 segment 时还会 touch 一个空的
`segment-000001.jsonl`。`_segment_paths()` 也调用 `_ensure_segments_dir()`，所以
`count_events()`、`iter_events()` 这类读路径同样会重建目录。

结果：c 的 segments 被删掉以后，只要有人构造或读取 c 的 `EventStream`，c 的存储就回来了，
c 显得“回来了”，a、b 各多记一条 `peer.present`。观察者看了一眼，就把缺席的躯体造回来了。

## 普利高津妖原则

观察是流动中的看见。看见不能改变被看见的东西是否存在。
局部躯体自己继续活：它可以在**自己要追加**时恢复自己的存储。别人读它，不能替它恢复。
目录不存在，就是缺席。

## 改动

- `prigogine/event_stream.py`
  - `__init__` 不再创建 segments 目录，不再 touch 空 segment。
  - `_segment_paths()` 改为只读列举：目录不存在（或不是目录）返回 `[]`，不创建。
  - 新增只读的 `store_exists()`。
  - `_ensure_segments_dir()` 只在写入路径调用：`append()`（经 `_active_segment`）和新增的
    `create_store()`。
  - 新增 `create_store()`：躯体出生时由自己建立自己的存储（带一个空的首个 segment）。
- `prigogine/local_bodies.py`
  - `LocalColony.create` 原来靠 `EventStream.__init__` 的副作用建立各躯体的存储，现在改为
    显式调用每个躯体自己的 `body.stream.create_store()`。出生是所有者自己的动作。
- 同伴读取（`list_peer_segment_paths` / `iter_peer_events`）本来就不创建，未改。
  segments 不存在 => `PeerAbsent` => `peer.absent` 边界只记一次（切片 29）。

## 旧测试的调整

`tests/test_absence_edges.py`、`tests/test_observe_absence_edges.py` 里原来用
`EventStream(c_stream)` 模拟“c 回来了”。那正是观察者替 c 恢复。现在改为 c 自己追加一条
`c.own`（`colony.body("body-c").stream.append(...)`），断言不变。

## 测试

新增 `tests/test_read_does_not_resurrect.py`，11 项：
- 对不存在的路径构造 `EventStream`、`count_events`、`iter_events`、`iter_window`：什么都不创建。
- 删掉 segments 后再读（包括原来的句柄）：目录仍不存在。
- 自己 `append` 可以重建自己的存储。
- 出生时 `LocalColony.create` 建立各自存储。
- c 的 segments 删掉后，读取 c 并让 a、b 多轮 tick：c 的 segments 仍不存在；a、b 对 c 只有一条
  `peer.absent`，没有 `peer.present`。
- c 自己追加后存储恢复；a、b 看到 `peer.absent, peer.present`，恢复是 c 自己写出来的。
- 切片 30 保持：第二次缺席仍被 b 按事件 id 观察一次。
- 空转不增长（全部空转；c 缺席且中间夹读取）。
- intake 仍一次。
- 授权 unknown 仍拒绝，不 fence。

结果：
- `tests`：121 项 OK（原 110 + 新 11）。
- `audit_chain`：129 项 OK。
- `examples/demo_tick.py`：ALL CHECKS PASSED。

## 剩余缺口

- `create_store()` 是公开方法，同一进程里的代码仍可以替别的躯体调用它，或直接 `mkdir`。
  和切片 26 一样，这是同进程内的角色问题，不用进程隔离或签名去追。
- 存在但为空的 segments 目录（没有任何 segment 文件）仍算 present。同伴判定看的是目录在不在。
- `LocalBody.__post_init__` 和 `DerivedState` 会创建躯体自己的根目录 / checkpoint 父目录，
  但不创建 segments，所以不会把缺席变成 present。
- c 的 segments 被删后，如果 c 自己 tick 并因此追加（例如丢失记忆后重新记 `upstream.absent`），
  存储会恢复，同伴会看到 `peer.present`。这是 c 自己的恢复，符合原则。
