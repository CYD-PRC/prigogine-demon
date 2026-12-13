# 切片 18：observe_cross_checked_gear 单元测试（仅 box）

文件：`test_observe_gear.py`，9 个测试，全部通过。被测函数：`audited_decision.py` 的 `observe_cross_checked_gear`。

| 场景 | 返回 gear | origin |
|---|---|---|
| 一致 | 2 | cross_checked:segment_state |
| 未验证后缀（磁盘比 checkpoint 多了事件） | None | unverified_suffix_or_tail_changed |
| 链推导 2 vs 顶层 3 | None | gear_mismatch:chain=2,top=3:segment_state |
| checkpoint verified_ok=false | None | audit_checkpoint_records_failed_verification |
| checkpoint 损坏 / 缺失 | None | audit_checkpoint_missing_or_invalid |
| state.json 损坏 | None | top_level_unreadable:segment_state |
| state.json 无 current_gear（base 尾部为 3，链为 2） | None | gear_mismatch:chain=2,top=3:base_tail |
| 顶层 current_gear=4.5 | None | top_level_illegal:segment_state |
| 尾事件被篡改 | None | tail_anchor_* |
| segment inode 被替换 | None | inode_changed:* |

只读确认：每个场景都在调用前后比较审计链文件、审计 checkpoint、state.json 的字节、mtime_ns 和 inode，全部不变。

副作用：observe 用 `open(lock_path, "a")` 取共享锁。如果 `<base>.lock` 原本不存在，会被新建一个空文件。链和 checkpoint 不受影响。
