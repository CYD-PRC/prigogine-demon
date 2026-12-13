# 切片 7：审计链 append 增量化（原型，仅 box，未部署）

文件：
- `incremental_append.py`：`IncrementalAppender.append()`
- `test_incremental_append.py`：18 个测试，全部通过
- 测试临时数据：`tests_append/_t/`（`_t/fp` 是 `_data/fp` 的副本）
- A 源码对照：`/workspace/entropy-inventory/src/audit/state_machine.py`（sha256 1e1a4386…d6ad1，与 src-20261210 一致）

## append 流程（持 `<base>.lock` 的 flock，对应 A append_event 1154-1157）
1. 快照：base、各 segment、segment `state.json` 的 (dev, ino, size, mtime_ns)。
2. 读 checkpoint：必须存在，且 `verified_ok=true`；逐文件核对 inode，文件不得缩小，checkpoint 里的文件不得缺失。任一不满足即拒绝。
3. 只读尾事件：从最后一个非空 segment 的末尾向前按 64 KiB 分块读，直到遇到前一个换行；没有 segment 时读 base 的 events 数组末尾。大链上每次读 65,537 B，而 segment 本身是 2.8 MB，base 是 132 MB。
   - 尾部没有换行（半截行）→ 拒绝。
   - 尾事件自哈希：ok，或 legacy 终止形态豁免（`self_hash_status`，与 A `_validate_disk_tail` 249-280 同逻辑，381660 形态保留）→ 通过；否则拒绝。
4. 尾事件的存储 hash 必须等于 checkpoint 的 `prev_hash`，并且 checkpoint 之后磁盘上不能有新字节。
   - 两者不一致，且 checkpoint 之后没有新字节 → 已验证的尾部被原地改写 → 拒绝（不采纳）。
   - checkpoint 之后有新字节（别的写者追加了，或本进程在写 segment 后、存 checkpoint 前崩溃）→ 用流式 verifier 只校验后缀。要求 `ok` 且 `started_from_checkpoint=True`；如果 verifier 只能丢弃 checkpoint 从头重扫，就拒绝。
5. 状态闸（见下表）。
6. 构造事件（A 1172-1182）：`event_id = total_verified + 1`，`prev_hash = 尾事件存储 hash`，终止类事件加 `termination_reason`，再算 hash。
   - APPEND-ONLY 增量形式：新 `event_id` 必须大于尾事件 id，否则拒绝。
7. 竞态守卫：写入前重新 stat，与第 1 步快照比较，有变化 → `ChainRaceError`。
8. 写入：只追加到最后一个 segment（A `_append_segment` 144-157：最后一个 segment 未满就用它，否则新建）。O_APPEND + fsync；新建 segment 用 O_EXCL，绝不接管或覆盖别人建的文件。base events.json 永不改写。
9. checkpoint 前移一条：只重算目标 segment 最后一个（不完整）块及其后的新块的块哈希；prev_hash、total_verified 更新；GEAR_SWITCH 更新 derived_gear。

## A 三道闸的保留情况
| 闸 | A 位置 | A 行为 | 原型 |
|---|---|---|---|
| gear_source 闸 | 666-682；state_restored 659-665 | 内存 gear_source=="auto" 且磁盘≠"auto" → 拒写；state_restored=False → 拒写 | 同样拒绝。磁盘值：base 尾部顶层键，再叠加 `audit-segments/state.json`（A `_sync_segment_state` 196-206 把 state.json 覆盖到内存） |
| TOP-KEY 闸 | 697-716；必需键 368-371 | 磁盘存在但缺顶层键 → 拒写 | 同样拒绝；base 缺失也拒绝（不重建） |
| APPEND-ONLY 闸 | 717-792（条数、max id、②-a id 集、②-b (id,hash) 对集） | 内存整链与磁盘比 | 增量等价：只 O_APPEND 追加，不改写；新 id 必须递增；checkpoint 记录的文件不得缺失、inode 不得变、不得缩小；已验证尾部不得被改写。②-a/②-b 的"磁盘有而内存不知道"在这里表现为 checkpoint 与磁盘尾部不一致，按第 4 步处理 |
| 竞态守卫 | 797-811 | 快照后 events.json (size, mtime_ns) 变化 → ChainRaceError | 比较 base + 所有 segment + state.json 的 (dev, ino, size, mtime_ns)。A 在分段模式下只 stat base（25-26 行说明 base 不可变），所以 segment 上的锁外写者 A 看不到；原型补上了 |

## 与 A 不同、且更严（fail-closed）的地方
- A 在"文件不可读"时跳过 gear_source / TOP-KEY / APPEND-ONLY 校验（`except Exception: pass`，多处）。原型读不到就拒绝。
- A `_validate_disk_tail`：尾事件没有 hash 时直接返回（放行）。原型 `self_hash_status` 返回 no_hash → 拒绝。
- A append_event 遇到 ChainRaceError 会重试 1 次（1150+，+4 s 截止）。原型不重试，直接拒绝，由调用方决定。

## 已知限制
- 默认路径只读尾事件，所以"同 inode、同大小的中段原地改写"在 append 时发现不了。测试 `test_middle_rewrite_default_not_checked_optional_checked` 记录了这一点：
  - 默认路径会继续追加；
  - 之后流式 verifier 恢复时检出 `prefix_changed`；
  - 可选 `recheck_prefix_blocks=True` 会在 append 前核对块哈希并拒绝，代价是读整个已验证前缀。
- event_id 用 `total_verified+1`（与 A 的 `len(event_log)+1` 一致）。若链上有历史缺号，理论上可能撞号；有 `新 id > 尾 id` 检查兜底拒绝。

## 测量（`tests_append/_t/fp`，450,204 事件：base 132.5 MB + 24 segments）
- 单次 append 平均 2.22 ms，最大 3.36 ms（20 次）。
- 每次尾读 65,537 B。
- append 后 checkpoint 17,922 B；verifier 从 checkpoint 恢复：ok，started_from_checkpoint=True，本次校验 0 条，legacy 豁免 [381660]。
