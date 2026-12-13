# 切片 37：不可确认的旧孤儿得到明确结局 `unconfirmable`

## 缺口
切片 36：绑了审计的身体里，“已取出、无结果”的同伴工作若可能已被一条没有工作编号的旧审计决定处理过，
恢复就跳过它——不再决定，也不写结果。发出方因此一直等不到结局。

## 做法
`BodyLoop._recover_one` 在判定孤儿“不可确认”（unconfirmable）时：
1. 照旧在自己流里最多追加一条 `work.recovery.skipped` 说明（已有就不重复，包括切片 36 留下的）。
2. 追加一条自己流的 `work.result`，`outcome: "unconfirmable"`。字段：`work_id`、`from_peer`、
   `offer_from_body`、`result_is_authorization: false`、`recovered: true`、`recovery: "unconfirmable"`、
   `completion_recorded: false`、`decision_confirmable: false`、`decision_event_id: null`、
   `legacy_event_id` / `legacy_event_type`（命中的旧记录，只作线索）。
   不含 `authorized`、不含 `deny_reason`、没有档位声称。它不表示完成，也不表示被拒；
   只表示“是否决定过无法确认”，不声称它被决定过，也不声称它没被决定过。
3. 不新增 AUTH_DECISION / WORK_DONE / auth.decision，审计链一字不写（只读扫描照旧）。

## 只写一次
- 跨 tick：写了 `work.result` 后，这一项不再是孤儿（候选判定：有 pulled、无 result）。
- 写入失败：状态 `result_failed`，不 fence；**不**记进内存 `_unconfirmable`，下个 tick 重试。
  只有写成功后才记进 `_unconfirmable`。
- 新建 LocalBody / 重启：记忆在自己流里，已有结果就不会再写。
- 每 tick 仍最多处理一项，轮转不变，不挡别的孤儿。

## 发出方
`_see_peer_work_result` 原样记下 `outcome`，不按结局筛选，所以 `unconfirmable` 原样进入
`work.result.seen`（`result_is_authorization: false`，带 `recovered: true`）。发出方没有按结果重发或重试的逻辑，
`work.result` 也永远不当作 offer 接收。**发出方代码不需要改。**

## 改动
- `prigogine/body_loop.py`：`_append_work_result(extra=)`；`_recover_one` 的不可确认分支写结局。
- `tests/test_legacy_undecidable.py`：原来断言“不写结果”的地方改为“恰好一条 unconfirmable 结果”；
  “不再决定第二次”的断言保留。
- `tests/test_unconfirmable_outcome.py`：新增 7 项。
- 备份：`/workspace/slice37-backup/`。

## 结果
`tests` 184 项通过；audit_chain 129 项通过；demo ALL CHECKS PASSED。线上 A/B/C 未动。

## 剩余缺口
- 切片 36 的判据仍偏宽：被无关的旧记录挡住的孤儿，现在也会得到 `unconfirmable`，而不是真实结局。
- 还原不出条目的孤儿（`item_unknown`）仍没有结果，因为不知道该把结果发给谁。
- 审计扫描 IO 出错仍是跳过、不写结果（瞬时错误，下个 tick 再试）。
- 发出方只是记下结局；没有“收到 unconfirmable 后怎么办”的后续策略（例如人工确认）。
- 接收方自己的流被删光时，结果也随之消失（与切片 33 相同，不为此建中心账本）。
