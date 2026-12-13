# 切片 20：body_loop 上游缺席显示 × 切片 19 observe origin（仅 box，只加测试）

文件：`audit_chain/test_body_loop_observe_display.py`，5 个测试，全部通过。本切片没有改生产代码。

| 场景 | status / reason | fenced | server_gear | server_gear_display | server_gear_origin |
|---|---|---|---|---|---|
| 对照：链与顶层一致 | continue / upstream_absent | False | 2 | 2 | cross_checked:segment_state |
| 无锁，读取期间 checkpoint 被改 | continue / upstream_absent | False | None | unknown | no_lock_snapshot_unstable |
| 读取期间锁被替换 | continue / upstream_absent | False | None | unknown | lock_replaced_during_observe |
| 锁反复出现/消失 | continue / upstream_absent | False | None | unknown | no_lock_snapshot_unstable 或 lock_replaced_during_observe |

- 未知场景下，slice-1 的 DerivedState 内部默认值仍是 1，但显示字段不会退回到 1。
- 上游缺席的 tick 不会改动审计链和审计 checkpoint（字节、mtime_ns、inode 都不变）。它只往 slice-1 的事件流里写 upstream.absent。
