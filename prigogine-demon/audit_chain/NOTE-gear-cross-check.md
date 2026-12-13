# 切片 11：链推导 gear 与 A 顶层 current_gear 交叉核对（原型，仅 box，未部署）

## A 的事实（本地源码 /workspace/entropy-inventory/src/audit/state_machine.py）
- `_load_events`（863-885）：先读 base 的顶层 `current_gear`，写法是 `data.get("current_gear", 1)`，缺键时默认 1；分段模式下再用 `audit-segments/state.json` 覆盖其中包含的键（`_sync_segment_state` 197-206，键列表含 current_gear）。
- 分段模式默认开启（29-30）。
- 重置路径（routes/runtime_api.py:613-618）：current_gear=1，event_log 清空。

## 原型做法（audited_decision.py）
- `read_top_level_current_gear(appender)`：有界读取，不加载整条链。
  - base：只读文件尾部最多 1 MiB，取 events 数组之后的顶层键（`read_base_tail_meta`）。
  - 分段模式且 state.json 存在：读 state.json（上限 1 MiB），其中有 current_gear 就覆盖 base 的值，与 A 一致。
  - 返回状态：ok / missing / unreadable / illegal，并记录来源 segment_state 或 base_tail。
- `cross_checked_server_gear(ck, top)`：
  - 链推导 gear（只认 GEAR_SWITCH，切片 10）未知 → None；
  - 顶层 current_gear 缺失、读不到或非法 → None；
  - 两者不一致 → None；
  - 只有两者一致才返回该 gear。
  - None 交给 `decide_authorization` → `unknown_or_missing_server_gear` 拒绝。不会默认成 LET_GO(4)，也不会像 A 那样默认 1。
- 读取发生在 appender 的 flock 内（`decide_from_chain` 的 event_builder），所以核对和写入决策之间不会插入别的写者。
- 审计事件 details.server_gear_origin 记录结果：
  - `cross_checked:<来源>`
  - `gear_mismatch:chain=..,top=..:<来源>`
  - `top_level_<状态>:<来源>`
  - `chain_gear_status:...`

## 与 A 的差异（更严）
- A 缺 current_gear 时默认 1；原型视为未知并拒绝。

## 测试夹具调整
- `test_incremental_append.py` 的 `make_chain`：state.json 的 current_gear 改为等于链推导 gear。原来固定为 3，而链推导是 2，会被交叉核对判为不一致。
- `test_body_loop_audited.py`、`test_derived_gear_rule.py`：两处旧断言按新语义更新（origin 变为 cross_checked；后缀里的 GEAR_SWITCH 需要 state.json 同步更新才算一致）。
- 备份：/tmp/audited_decision.before_s11.py

## 测量
- 大链副本 tests_append/_t/s11_big（450,204 条）：一次 decide_from_chain 9.5 ms，tracemalloc 峰值约 1.1 MiB（含 hash 与 checkpoint 写入）。
