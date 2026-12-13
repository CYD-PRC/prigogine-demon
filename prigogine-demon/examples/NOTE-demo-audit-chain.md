# 切片 16：demo_tick.py 走审计链端到端（仅 box，合成数据）

运行：`python3 examples/demo_tick.py`
数据目录：`examples/_demo_data/`（每次运行重建）
改动前备份：`/tmp/demo_tick.before_s16.py`

输出：
```
[1] chain verified ok=True total=60 legacy_exemptions=[30] chain_derived_gear=2
[2] upstream absent
  tick: {"status": "continue", "reason": "upstream_absent", "fenced": false, "server_gear": 1}
[3] authorized tick (explore, claimed_gear=4)
  tick: {"status": "ok", ..., "server_gear": 2, "audit_event_id": 61, "work_event_id": 62, "poll_event_id": 63, "work_recorded": true, "poll_recorded": true}
[4] denied tick (shell needs gear 4, claimed_gear=4 ignored)
  tick: {"status": "denied", "reason": "server_gear_below_required", ..., "server_gear": 2}
[5] authorized tick, WORK_DONE append fails
  tick: {"status": "result_unrecorded", "reason": "authorized_result_not_recorded", ..., "audit_event_id": 65, "work_recorded": false, "poll_recorded": false}
[6] audit chain tail: ['59:TOOL_CALL', '60:TOOL_CALL', '61:AUTH_DECISION', '62:WORK_DONE', '63:POLL_OK', '64:AUTH_DECISION', '65:AUTH_DECISION']
[7] read-only reconcile: trusted=True scanned=65 incomplete_work=[(65, 'explore')] work_without_poll=0
[8] cursor first run: trusted=True scanned=65 incomplete=1
    cursor resume:    trusted=True from_cursor=True scanned=0 incomplete=1
[9] audit chain unchanged by reconciliation: True
```

注意：[2] 上游缺失时显示的 server_gear=1，来自切片 1 的 DerivedState（默认 1），不是审计链推导的 gear。缺失路径不做授权，所以不影响判定，但显示容易误读。

## 切片 17
- `audit_chain/audited_decision.py` 新增 `observe_cross_checked_gear(appender)`：只读查看交叉核对后的 server gear。
  - 用共享锁（LOCK_SH）读取；不写审计事件，不更新 checkpoint。
  - 以下情况返回 None（unknown）：审计 checkpoint 缺失或校验失败；文件缺失、inode 变化、缩小；checkpoint 之后有未验证后缀（验证后缀需要写 checkpoint，所以显示保持 unknown）；尾锚不通过；链推导 gear 未知；顶层 current_gear 缺失、读不到或非法；两者不一致。
- `prigogine/body_loop.py`：上游缺失且传入了 audit_decider 时，返回 server_gear（None 表示未知）、server_gear_display（数值或 "unknown"）和 server_gear_origin。不传 audit_decider 时保持切片 1 行为。
- `examples/demo_tick.py`：加了显式 `check()`，`python -O` 下也不会被去掉。新增 [10]：state.json 损坏时显示 unknown。
- 备份：/tmp/audited_decision.before_s17.py、/tmp/body_loop.before_s17.py、/tmp/demo_tick.before_s17.py
