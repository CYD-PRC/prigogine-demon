# 切片 9：body loop 的授权决策接入增量审计链（原型，仅 box，未部署）

## 改动
- `prigogine/body_loop.py`：`BodyLoop(..., audit_decider=None)` 新增可选参数。
  - 传入 `AuditedGearDecider` 时：每次授权决策只写一条 `AUTH_DECISION`，经增量 append 写入 A 格式的分段审计链；切片 1 的 event_stream 不再写 `auth.decision`。
  - 不传时：保持切片 1 行为（`auth.decision` 写 event_stream，server_gear 取自 DerivedState）。
  - 上游缺失的路径不变：记录 `upstream.absent`，继续运行，不 fence。
- `audit_chain/audited_decision.py`：新增 `decide_from_chain()` 和 `chain_server_gear(ck)`。
- `audit_chain/incremental_append.py`：`append()` 新增可选参数 `event_builder(ck) -> event`，在同一把 flock 内、尾部和 checkpoint 校验通过之后调用。
- 测试：`audit_chain/test_body_loop_audited.py`，7 个，全部通过。
- 改动前备份：`/tmp/body_loop.before_s9.py`、`/tmp/audited_decision.before_s9.py`、`/tmp/incremental_append.before_s9.py`

## server_gear 来源（本切片改为从链推导）
- body loop 走审计路径时，server_gear 来自已验证的审计链 checkpoint 的 `derived_gear`，不再由调用方传入。
- 读取位置：在 appender 的 flock 内，通过 `event_builder` 读取。因此"读 gear"和"写决策"之间不会插入别的 gear 变更。
- checkpoint 之后若有新字节（别的写者追加了 GEAR_SWITCH），切片 7 的后缀校验会先把 checkpoint 前移，再用新的 derived_gear。
- fail-closed：只有 `gear_status == "from_chain"`，且 derived_gear 能被严格解析为 1..5，才采用。否则 server_gear=None → `unknown_or_missing_server_gear` 拒绝。不会默认成 LET_GO(4)。
- 审计事件 details 里记录 `server_gear_origin`（`from_chain` 或 `chain_gear_status:...`）。
- 切片 8 的 `decide(server_gear=...)` 仍保留，调用方传入 gear 的方式不变。
- 切片 1 DerivedState 的 `server_gear` 默认值仍是 1（bootstrap）。审计路径不用它。

## 审计失败
- 尾部不可验证、checkpoint 损坏或校验失败、竞态、IO 错误 → 该决策 `status=denied`，`reason=audit_append_failed:<异常>`，`audit_recorded=False`，`fenced=False`。
- 循环继续：下一 tick 上游缺失时照常 `continue / upstream_absent`。
- 被拒时不写 `work.done`。

## 已知限制
- 与切片 7 相同：默认 append 路径只读尾事件，同 inode、同大小的中段原地改写在决策时发现不了。如果被改写的中段里有 GEAR_SWITCH，derived_gear 可能是旧值。可选 `recheck_prefix_blocks=True` 能发现，但要读整个前缀。
- 允许之后，`work.done` / `poll.ok` 仍写切片 1 的 event_stream，没有进审计链。
