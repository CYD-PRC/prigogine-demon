# 切片 35：取出的工作总会有结局（pulled gets an outcome）

## 缺口
切片 34 保证同伴工作只决定一次（先记 `work.pulled`，再去掉 spool 行）。但 `work.pulled` 之后，
决定没做完、`work.result` 追加失败、或进程被杀，都会让这一项永远没有结局流回发出方。

## 做法
`BodyLoop._tick` 在**每个 tick 的末尾**调用 `_recover_one`：
- 位置理由：放在本 tick 自己的决定和结果之后，正常路径不被拖慢；本 tick 刚决定的那一项被排除，
  不会马上重试一次刚失败的追加。放在 `BodyLoop` 而不是 `pull_peers`：决定逻辑、审计解码器、
  自己的流都在这里，不依赖同伴是否在场（同伴缺席时一样补）。
- 一遍流式扫自己的流：有 `work.pulled`（origin `peer_work_intake`）而没有同 work_id 的 `work.result`
  → “已取出、无结局”。没有孤儿（稳态）时只读这一遍，不再读别的、不写任何东西，空转不增长。
- 每次最多处理一项。多项孤儿时，本进程里最久没尝试的先来（内存里的可丢弃轮转，不是账本），
  一项卡住不会饿死别的。补写失败不 fence，下个 tick 再试（返回 `recovery.status = result_failed`）。
- 记忆全在自己流里：补写后有了 `work.result`，下轮不再是孤儿。丢掉 spool、peer 游标、
  新建 LocalBody 对象都不会重复补。

## 怎么判定“已决定 / 未决定”
先还原条目：优先 `work.pulled.item`（切片 35 起 pulled 带上取出的条目副本），否则用 `work.intake`
重建；两者都没有就不猜（`skipped: item_unknown`）。

然后只看不可逆记录：
1. 自己流里的 `auth.decision`：`item.work_id`（或 `item.id`）对得上，且 `allowed == false` → 已拒绝。
   自己流里没有任何东西能代表“放行”（身体写不了权力）。
2. 绑定了审计解码器时，只读扫描审计分段（`audited_decision.find_item_records`，不加锁、不写、不创建）：
   - AUTH_DECISION：`actor == body_id` 且 `details.item_id == work_id`。**切片 35 起**同伴工作的
     AUTH_DECISION 会带 `item_id`（只加在新事件上，不改写旧事件）。没放行 → 已拒绝。
   - 放行：自己流有 `work.done`（现带 `work_id`；其 `audit_event_id` 必须能在审计链里对上放行）
     → 完成；或审计链有同 item 的 WORK_DONE **和** POLL_OK → 完成；否则 → “放行但完成未记录”。
3. 什么都没有 → 未决定 → 再走一次 `_decide`（与正常路径同一函数，仍按服务端交叉核对档位，
   unknown 拒绝，永不默认 LET_GO）。
4. 任何读不了/对不上的怀疑（审计扫描出错、自己流里有 `work.done` 但没有审计可证实）
   → `unknown`：这一轮什么都不做、不再决定。**迟到的结局好过第二次决定。**

已决定 → 只补写 `work.result`，标 `recovered: true, recovery: "result_only"`，不新增 auth.decision /
WORK_DONE / work.done。未决定 → `recovery: "redecided"`。

## result_unrecorded 怎么处理
“放行了但完成没记上”不能说成 done，也不该让发出方一直等：补写 outcome **`unrecorded`**，
带 `authorized: true, completion_recorded: false`。不去补记一个 WORK_DONE（那是在没有新决定的
情况下凭空制造完成），也不重新放行。正常路径对 result_unrecorded 仍不写结果（切片 33 行为不变），
下一个 tick 由恢复发现“有放行、无完成”并补写 `unrecorded`；发出方认到后在自己的流里记
`work.result.seen`（outcome 为 unrecorded，带 `recovered`）。若补写时刚好重新决定得到 result_unrecorded，
同样交给下一个 tick。

## 其他
- 结果里的档位仍只是声称（`server_gear_claim` + `gear_is_claim`），`result_is_authorization` 恒为 false。
- 新增字段（只出现在新事件）：`work.pulled.item`、`work.done.work_id`、审计 AUTH_DECISION 的 `details.item_id`、
  `work.result.recovered/recovery`、`work.result.seen.recovered`。
- `BodyLoop._decide` 从 `_tick_inner` 里拆出，正常路径和恢复走同一决定函数。
- 现有测试 `test_decide_once` 里“`work.pulled` 已在流里、spool 行还在”那条原先断言 tick 后**没有**结果；
  现在该项是孤儿，会被恢复决定一次并写一条结果（仍然只有一次决定）。断言已相应改写。

## 剩余缺口
- 切片 35 之前产生的、审计里没有 `item_id` 的 AUTH_DECISION 认不出来；那类旧孤儿（绑审计时）会被再决定一次，
  审计链里会多一条同 item 的 AUTH_DECISION。无审计时旧孤儿按自己流认，没有这个问题。
- 审计扫描是线性的（只在存在孤儿、且每 tick 一项时发生）；只扫分段，不扫旧的 base events.json。
- 决定落在审计链（AUTH_DECISION）但还没来得及写 `item_id` 的窗口不存在（同一事件）；但“放行已记、
  自己流尚无 work.done”会被判为 `unrecorded`，即使本可以完成——这是保守取舍。
- 项目目录不是 git 仓库，备份在 `/workspace/slice35-backup/`。
