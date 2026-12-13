# 切片 38：还原不出工作内容的孤儿，也能有明确结局

## 缺口
`work.pulled` 没有条目副本、也没有 `work.intake` 时，工作内容还原不出来。此前恢复只跳过它
（`skipped: item_unknown`），发送方一直等不到结果。

## 做法（`BodyLoop._recover_item_unknown`）
条目还原不出来时，不猜内容，也不再决定。按下面的顺序判断：
1. 先看**不需要工作内容**的记录来判断是否已决定：自己流里按 work_id 记下的 `auth.decision` 拒绝、
   自己流里的 `work.done`、审计链里按 `item_id` 对上的记录。
2. 已决定，且 `work.pulled` 里写了发送方 → 补写**真实结局** `denied` / `done` / `unrecorded`
   （与切片 35 相同），标 `recovery: "result_only"`、`item_content_known: false`。
3. 判断不出是否决定过（没有记录、可能有旧的无编号审计记录、或 `work.done` 无法被审计证实）
   → 写明确结局 **`item_unknown`**。
4. `work.pulled` 里看不出发送方 → 没有可回流的对象，继续跳过。在自己流里最多记一条
   `work.recovery.skipped`（`reason: item_unknown_sender_unknown`），不每轮都记。
5. 审计读取出错是暂时的：这一轮跳过，下一轮再试，不写结果。

发送方只从自己流的 `work.pulled` 读取：顶层的 `from_peer` / `offer_from_body` / `from_body`，
或它的 `item` 副本里的同名字段。如果 `work.intake` 在，条目本来就能还原，不会走到这里。

## 为什么叫 `item_unknown`，不叫 `unconfirmable`
`unconfirmable`（切片 37）指工作内容已知，但可能已被一条旧的无编号审计决定处理过。
`item_unknown` 指工作内容本身已经丢了。两者含义不同，所以分开命名，发送方能分清。
如果内容未知、同时又有旧记录，结局仍是 `item_unknown`，并附上 `legacy_event_id` 作线索。

`item_unknown` 结果的字段：`work_id`、`from_peer`、`offer_from_body`（有才写）、
`result_is_authorization: false`、`recovered: true`、`recovery: "item_unknown"`、
`item_content_known: false`、`completion_recorded: false`、`decision_confirmable: false`、
`action: null`（不猜成 observe）。不含 `authorized`、`deny_reason`，也没有档位声称。

## 只写一次
写出 `work.result` 后，这一项就不再是孤儿。写入失败时状态为 `result_failed`，不 fence，下一轮重试。
新建 LocalBody 后，记忆仍在自己流里。每轮最多处理一项，轮转不变，永远跳过的孤儿不会挡住别的孤儿。
审计链一字不写。

## 发送方
`_see_peer_work_result` 原样记下 outcome，所以不用改。`item_unknown` 原样进入 `work.result.seen`，
只记一次，不会因此重发，也不当作授权。

## 改动
- `prigogine/body_loop.py`：新增 `_pulled_sender`、`_note_skip_once`、`_recover_item_unknown`；
  `_append_work_result` 在 action 明确为 None 时写 null。
- `tests/test_item_unknown_outcome.py`：新增 17 项。
- 备份：`/workspace/slice38-backup/`。

## 剩余缺口
- 看不出发送方的孤儿永远没有结果。这是有意的：没有可回流的对象。
- 内容未知、且没有绑审计时，`work.done` 无法证实，结局是 `item_unknown`，不会说成 done。
- 发送方没有针对 `item_unknown` 的后续策略。
