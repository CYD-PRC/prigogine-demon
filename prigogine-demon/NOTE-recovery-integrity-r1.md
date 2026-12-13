# R1：恢复判定、并发提交与分段坏行完整性

日期：2026-12-11

本切片只修改并行 Python 原型，未部署 A/B/C，未做 Windows 文件锁改造。

## 范围

### 1. AUTH_DECISION 与完成记录绑定

- `find_item_records` 的 `auth_by_event_id` 不再只按 event_id 命中；必须同时满足 `actor == body_id` 和 `details.item_id == work_id`。
- own-stream `work.done` 只接受同一 `body_id` 和 work；只有它引用的 AUTH_DECISION 同时通过 body/work 校验时，才可作为完成证据。
- 审计 WORK_DONE + POLL_OK 必须指向当前 AUTH_DECISION 的 event_id；若带 `auth_hash`，还必须等于该决定哈希。POLL_OK 若带 `work_event_id`，必须指向对应的 WORK_DONE。
- 直接 item 决定与 own-done 链接决定若指向不同事件，结果为 `unknown`，不选择其中之一。

### 2. own + blocking 仍是 unconfirmable

切片 39 的关联收窄不再让已识别的 own 覆盖未归属候选。只要还有一个候选无法证明归属或归属冲突，结果就是 `unknown/unconfirmable`；只有 own 且没有 blocking 时才返回真实结局。

### 3. 同一躯体的并发 tick

新增按 stream root 共享的进程内 `RLock`，覆盖 check/commit、决定和恢复整个 tick。它也对同一进程内新建的 LocalBody/BodyLoop 生效。

边界：这不是跨进程锁。不同进程仍必须遵守“一条链一个写入者”，不能因线程锁而并发写同一审计链。

### 4. 分段坏行与撕裂尾行

- `audit_chain.streaming_chain.iter_segment_events` 遇到坏 JSON、非法 UTF-8、非对象事件或无换行尾行时抛出 `SegmentIntegrityError`，不再跳过或当作缺失。
- `ChainVerifier` 将其转成 `ok=False`，错误包含 kind/source/byte_offset，游标停在最后一条有效事件之后。
- `prigogine.event_stream.EventStream.iter_events` 和 peer 读取使用同类 fail-closed 错误。BodyLoop 将自身流错误转成 `continue / own_stream_unreadable`，本轮不决定；peer 错误转成 `peer_stream_unreadable`，不记成缺席、不推进游标。
- 修复损坏后，后续 tick 可重读并按既有决定只补结果，不第二次决定。

## 硬约束对照

| 约束 | 测试 |
|---|---|
| 跨 item/body 决定不能证明 own done | `test_cross_item_auth_cannot_confirm_own_done`、`test_cross_body_auth_cannot_confirm_own_done` |
| 完成必须链接同一决定 | `test_done_must_link_to_same_decision`、`test_valid_done_link_still_returns_done` |
| 其他 body 的 done 不是完成 | `test_done_from_other_body_is_not_completion` |
| own+blocking 不可确认 | `test_own_and_blocking_stays_unconfirmable` |
| 同躯体并发最多提交一次 | `test_concurrent_ticks_share_commit_lock` |
| 坏 JSON/撕裂尾行不第二次决定 | `test_bad_segment_json_skips_then_recovers`、`test_torn_segment_tail_skips_then_recovers` |
| 校验器坏行失败 | `test_chain_verifier_fails_on_bad_segment` |
| own/peer 坏行不等于缺席 | `test_bad_own_stream_line_skips_without_decision`、`test_bad_peer_line_is_not_absence_or_intake` |

## 未扩大范围

- 审计扫描仍不校验完整哈希链；基底被整体换成格式正确的文件仍是已知缺口。
- 曾经有决定的基底被删除、流被清空导致局部记忆丢失、发送方对 `unconfirmable/item_unknown` 的后续策略，均保持交接时的已知缺口。
- 未引入中心账本、quorum、全局 fence 或结果授权。
- Windows 原生仍受既有 `fcntl/resource/os.geteuid` 限制；本轮没有加入跨平台锁。

新增测试：`tests/test_recovery_integrity_r1.py`。
