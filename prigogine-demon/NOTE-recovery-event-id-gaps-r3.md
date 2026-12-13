# R3：中间 event_id 空洞按无法确认处理

日期：2026-12-11

本轮只修改并行 Python 原型，未部署 A/B/C。

## 修复

R2 的 prev_hash 检查只在相邻 event_id 存在时生效，因此删除中间事件可能让旧决定不可见而不报错。

R3 在 self-hash／prev_hash 扫描完成后，额外排序可见 event_id，并要求相邻 ID 连续：

```text
若 current_id != previous_id + 1
  -> AuditBaseUnreadable("audit event_id gap: missing <id>")
```

恢复将该异常转成 `unknown/skipped`，不写结果、不第二次决定；修复缺失记录后，只补真实结局。

## 范围边界

- 检查范围是当前可见的最小／最大 event_id 之间，checkpoint 从非 1 开始不会被误报为中间空洞。
- 可见范围之外的缺失，尤其是尾部删除，仍需要独立可信锚点；本轮未宣称解决。
- 另一条格式正确且自洽的替换链仍无法仅凭这些检查识别。
- 不写 checkpoint、不改审计链，不引入中心账本、全局 fence 或结果授权。

新增 `tests/test_recovery_event_id_gaps_r3.py`，覆盖直接探针、恢复跳过与修复、正常连续链。
