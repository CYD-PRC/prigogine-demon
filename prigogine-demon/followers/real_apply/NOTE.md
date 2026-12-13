# 真实 _apply（sqlite + mind contract）对照：原版 vs 流式（未部署）

日期：2026-12-10（CST）。只在本机 `/workspace/prigogine-demon/followers/real_apply/`。没有改 A/B/C，没有部署，没有重启。

## 接线
- `followers/follower_streaming.py` 里的流式 `_apply_local_committed` 把 B 源码副本中的真实 `_apply`（`source-b/follower.py:111`）作为回调传入（第 215 行）。`_apply` 会调用 `smmb_mind_contract.apply_committed`，并写 sqlite replica DB（tasks、task_commands）。
- 源码副本 sha256 与 B 一致：follower.py `4400032d…a19414`，smmb_mind_contract.py `e693ef0f…73f9d8`。本轮没有重新连 B（用户电脑离线）。
- 对照脚本 `compare_real_apply.py` 分别加载原版 `source-b/follower.py` 和 `follower_streaming.py`，各自用独立的日志、DB、mind-state、follower-state 副本，每个场景在单独子进程里跑，峰值 RSS 取子进程 ru_maxrss。
- 合成日志 `synth_real.py`：每条带 task_row（500 个任务循环覆盖）和 1 条 command_rows；每 10 条带一个合法的 mind_state（合约 v1，带 quorum=2 的 commit proof）。
- tasks 表结构取自 A 的本地副本 `smmb_route.py`（基础列）。B 的 replica DB 实际结构没有读到。

## 结果 1：无崩溃，最终结果逐字节一致
| 日志 | replica/tasks.db | mind-state.json | applied_index |
|---|---|---|---|
| 8,000 条，34.5 MB | 逐字节一致（sha256 相同） | 逐字节一致 | 两边都是 8000 |
| 1,200 条（单元测试） | 逐字节一致 | 逐字节一致 | 一致 |

mind-state 通过 `is_committed()` 校验。

## 结果 2：检查点之间崩溃，再重启
模拟方式：在真实 `_apply` 返回之后、推进 applied_index 之前抛出 BaseException，模拟进程被杀。日志 3,000 条，第 2,350 次 apply 时崩溃，流式保存节奏为每 500 条。

| | 崩溃后磁盘 applied_index | 重启后重放的已应用条目 | sqlite_sequence | task_commands 中 seq 不同的行 | 除 seq 外的差异 | mind-state |
|---|---|---|---|---|---|---|
| 流式 | 2000 | 350（2001–2350） | 3350（干净运行为 3000） | 1000（从 cmd-0002001 起整体后移 350） | 0 | 逐字节一致 |
| 原版 | 2349 | 1（2350） | 3001 | 651（从 cmd-0002350 起整体后移 1） | 0 | 逐字节一致 |

结论：
- 崩溃重放只影响 `task_commands.seq`（AUTOINCREMENT）和 `sqlite_sequence`。原因是 `INSERT OR REPLACE` 遇到相同 command_id 时会删掉旧行再插入，拿到新的 seq。
- tasks 表内容、command 的其他列、mind-state 都不受影响。
- 原版也不是完全没有这个问题：它在 `_apply` 之后才 `_save_state`，所以崩溃时也会重放 1 条。流式把这个窗口放大到保存节奏（这里最多 500 条）。
- 实测：按 task_id 分组、按 seq 排序后，每个任务的 command_id 顺序在三种结果（干净、流式崩溃重放、原版崩溃重放）之间完全一致。
- seq 只用于 `ORDER BY seq` 取某个任务的命令记录（A 的 smmb_route.py:619）。整体后移一个常数不会改变先后顺序，但 seq 的绝对值会变。

## 结果 3：内存与耗时（真实 _apply）
| 日志 | 原版峰值 RSS | 流式峰值 RSS | 原版耗时 | 流式耗时 | 状态保存次数 原版/流式 |
|---|---|---|---|---|---|
| 8,000 条，34.5 MB（状态约 1.25 MB） | 114.1 MiB | 32.8 MiB | 99.0 s | 5.6 s | 8,000 / 17 |
| 76,925 条，332 MB（状态 12.06 MB，proofs 76,925 个） | 707 MiB（VmHWM 724,268 kB） | 100.6 MiB（基线 85.6 MiB） | 未跑完 | 70.1 s | — / 154 |

- 大日志的原版跑了两次都中途停止：第一次 13 分钟只应用到 7,006 条，第二次约 45 秒只到 374 条。按这个速度要 2 小时以上。原版的峰值是在它被停止前读到的。
- 流式大日志在没有新条目的后续轮询中平均约 0 s（快速路径）。
- 原版慢的主因：cProfile（3,000 条）显示 15.6 s 里有 11.1 s 花在 `_save_state`，其中绝大部分是 `json.dumps` 序列化 commit_proofs。单独测一次序列化 76,925 个 proof（12.06 MB）约 0.096 s，乘以 76,925 次保存约为 2 小时。
- 流式基线 85.6 MiB 偏高，是因为进程启动时要把 12 MB 的 follower-state（主要是 commit_proofs）整体载入。

## commit_proofs 要不要裁剪（只建议，不改生产）
事实：
- B 的 follower-state.json 为 10,570,880 字节。合成的 76,925 个 proof 为 12,055,013 字节，每个约 149 字节。两者量级接近，推测 B 的 state 主要也是 commit_proofs，但没有读 B 的 state 内容核实。
- B follower.py:255 `state.setdefault("commit_proofs", {}).update(...)` 只增不删。A 的 leader（本地副本 smmb_consensus.py）把 commit_proofs 限制在 1024 个，follower 没有这个限制。
- proof 只在 `_apply` 处理带 mind_state 的条目时使用。已经应用且不会再重放的 index，其 proof 不再需要。
- 每次保存状态都要序列化整个 proofs，这是原版慢的主因之一，也是内存基线偏高的原因之一。

建议（以后、需用户确认）：
1. 保留窗口：只保留 `index > applied_index - W` 的 proof，W 至少覆盖流式崩溃重放窗口（例如 500）再加一个余量，也要覆盖尚未提交的尾部。
2. 或者把 proofs 单独存成追加文件，按 index 定位读取，state 里只留窗口。
3. 风险：如果 proof 被删，而该条目之后又被重放且带 mind_state，`_apply` 会因 `commit_proof_missing` 抛错，applied_index 停在那里（fail-closed，不会放行错误的 mind，但会卡住）。所以窗口必须大于最大重放距离。
4. 不在 B 上执行。

## 测试
```bash
cd /workspace/prigogine-demon/followers/real_apply && python3 -m unittest -v test_real_apply   # 6 项 OK
cd /workspace/prigogine-demon && python3 -m unittest discover -s followers/tests              # 9 项 OK
cd /workspace/prigogine-demon && PYTHONPATH=. python3 -m unittest discover -s tests            # 25 项 OK
```
