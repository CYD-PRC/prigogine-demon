# 切片 36：旧审计决定认不出时，孤儿不再被决定第二次

## 缺口
切片 35 之前写下的审计 AUTH_DECISION（以及 WORK_DONE / POLL_OK）没有 `details.item_id`。
绑了审计的身体若有“已取出、无结果”的孤儿，而它的决定恰好是这类旧事件，恢复认不出，
会再决定一次，审计链里多出一条同 item 的 AUTH_DECISION。

## 判据（保守，一遍只读扫描，与 item_id 匹配同一遍）
孤儿在审计里**没有**按 `item_id`（或 work.done 的 audit_event_id）认到决定时，若审计链里存在一条
**有归属缺失**且“可能是它的”记录，则本孤儿“不可确认”（unconfirmable）：不决定、不写结果、不 fence。
“可能是它的”须同时满足：
1. 事件类型 AUTH_DECISION / WORK_DONE / POLL_OK，且**既无 `details.item_id`，也无 `details.item_scope`**
   （有任一者即“有归属”，永远不算旧记录）；
2. 属于本身体：AUTH_DECISION 看 `actor`，WORK_DONE/POLL_OK 看 `details.body_id`；
   字段缺失按“可能是”算，别的身体的不算；
3. 动作不矛盾：事件 `details.action` 与孤儿条目的 action 都已知且不同 → 不算；
4. 不能证明早于取出：事件 `timestamp >= work.pulled.ts − 300 秒`。取出时间未知、事件无时间或时间不可读
   → 无法界定，算。300 秒是时钟回拨的余量，宁可多挡。
“决定的记录”优先：只要按 item_id 认到了本 item 的决定，旧记录一律不再起作用（照常只补 result）。

## 为什么这么定
- 取出之后才可能有这项的决定，所以严格早于取出（含余量）的无归属记录不可能是它的，不挡。
- 无归属记录里分不出是不是它的，宁可让结局迟到：“迟到的结局好过第二次决定”。永不默认放行。
- 新的本地（非同伴）条目的决定现在带 `details.item_scope = "local"`（只加在新事件上），
  所以切片 36 之后产生的决定都有归属，**不会挡住以后的孤儿**。真正会被挡的，只有“取出时间在切片 36 之前、
  且其后存在切片 35 之前写的无归属记录”的孤儿。
- 全程只读：不写审计、不加锁、不创建。审计链里不记任何新东西。

## 自己流里的记录
不可确认时，在**自己流**里追加一条 `work.recovery.skipped`（`decided: false`，
`result_is_authorization: false`，带命中的 legacy 事件号），**每个孤儿最多一条**（追加前先看自己流
有没有同 work_id 的这条）。不进审计链。
进程内另记一个可丢弃的 `_unconfirmable` 集合：旧记录只增不减，所以同一进程里不再重扫、也不再选中它，
空转不增长、不起开销。新建 `LocalBody`/重启后会重扫一次，仍判不可确认，但不会再写第二条说明。

## 不挡别的孤儿
不可确认的孤儿不进入以后的候选；每 tick 最多一项且“最久没试的先来”，所以其它孤儿照常补。
审计扫描 IO 出错仍是 unknown → 跳过，但**不**记进 `_unconfirmable`（瞬时错误，下个 tick 再试）。
没绑审计的身体完全不受影响。

## 改动
- `audit_chain/audited_decision.py`：`find_item_records(legacy_scan=, legacy_action=, legacy_since_ts=)`
  返回 `legacy`；`_legacy_candidate`；`LEGACY_CLOCK_MARGIN_S`；`decide_from_chain(item_scope=)`。
- `prigogine/body_loop.py`：`_recorded_decision` 在无 item 决定、有 legacy 候选时返回 unknown/unconfirmable；
  `_recover_one` 记一次说明、维护 `_unconfirmable`；本地条目决定带 `item_scope`。
- `tests/test_legacy_undecidable.py`（15 项）。备份：`/workspace/slice36-backup/`。

## 剩余缺口
- 被挡住的旧孤儿永远没有结果（发出方一直等）；没有“人工确认后放行”的路径，也没有超时放弃。
- 判据偏宽：同身体、同动作、取出前 300 秒内或之后的任何无归属记录都会挡（含本来无关的）。
- 只扫审计分段，不扫旧的 base events.json；时间比较依赖同机墙钟（有余量，不保证时钟大幅跳变）。
- 取出事件早于切片 35 且没有 `ts`/条目副本的更老孤儿，仍依赖 work.intake 重建动作；重建不了则 `item_unknown` 跳过。
- 没有改写或补写任何旧审计事件，也没有给旧事件补 item_id（那需要改写审计）。
