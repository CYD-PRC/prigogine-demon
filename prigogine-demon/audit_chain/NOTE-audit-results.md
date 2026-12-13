# 切片 13：WORK_DONE / POLL_OK 写入分段审计链（原型，仅 box，未部署）

## 改动
- `prigogine/body_loop.py`
  - `BodyLoop(..., audit_decider=None, audit_results=False)` 新增参数 `audit_results`。
  - 只有同时传入 `audit_decider` 且 `audit_results=True` 时，授权通过后才把 WORK_DONE、POLL_OK 写进分段审计链。
  - 不开启时保持切片 9 的行为：work.done / poll.ok 只写切片 1 的 event_stream。
- `audit_chain/audited_decision.py`：新增 `record_followup(appender, event_type, details, ...)`，以及常量 `WORK_DONE_EVENT_TYPE="WORK_DONE"`、`POLL_OK_EVENT_TYPE="POLL_OK"`。它走同一个 `IncrementalAppender.append`，所以尾锚、checkpoint、gear_source 闸、TOP-KEY 闸、竞态守卫全部照常生效。
- 一次 tick 在审计链上的顺序：AUTH_DECISION → WORK_DONE → POLL_OK。
  - 哈希链天然相连：WORK_DONE.prev_hash = AUTH_DECISION.hash，POLL_OK.prev_hash = WORK_DONE.hash。
  - 结果事件的 details 里另记 auth_event_id / auth_hash；POLL_OK 还记 work_event_id / work_hash。
- 齿轮规则不变：server_gear 仍来自链推导 gear 与顶层 current_gear 的交叉核对（切片 11），claimed_gear 只记录。
- `prefix_check` 默认仍是 none；没有实现周期性或抽样检查。

## 授权已审计、结果写入失败时的状态
前提：原型对 item 没有外部副作用，"work done" 只是审计轨迹里的一个声明。

| 审计链上已有 | 返回 status | reason |
|---|---|---|
| AUTH_DECISION(allowed) + WORK_DONE + POLL_OK | ok | work_done |
| AUTH_DECISION(allowed)，WORK_DONE 写入失败 | result_unrecorded | authorized_result_not_recorded |
| AUTH_DECISION(allowed) + WORK_DONE，POLL_OK 写入失败 | result_unrecorded | work_done_recorded_poll_ok_missing |

- `result_unrecorded` 时不报告 ok；返回值里带 work_recorded / poll_recorded / result_error，fenced=False，循环继续。
- 已经写进链的 AUTH_DECISION 不回滚（append-only）。事后可以从链上看出"授权了，但结果没有记录"。
- 授权本身被拒（包括审计失败导致的拒绝）：不写 WORK_DONE / POLL_OK。
- 上游缺失：不变，continue / upstream_absent，不 fence，也不写结果事件。

## 限制
- 结果事件和授权事件是两次独立的 append，各自持锁。两者之间可能有别的写者插入事件；哈希链仍然连续，但 AUTH_DECISION 和 WORK_DONE 不一定相邻。靠 details 里的 auth_event_id / auth_hash 关联。
- 切片 1 的 event_stream 在 audit_results=True 时不再写 work.done / poll.ok（结果只进审计链）。
