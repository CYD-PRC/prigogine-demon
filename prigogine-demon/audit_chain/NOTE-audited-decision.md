# 切片 8：body kernel 齿轮决策接入增量审计 append（原型，仅 box，未部署）

文件：
- `audited_decision.py`：`AuditedGearDecider.decide(server_gear, action, claimed_gear, body_id)`
- `test_audited_decision.py`：8 个测试，全部通过
- 决策函数：`/workspace/prigogine-demon/prigogine/gears.py` 的 `decide_authorization`（切片 1，纯函数，未改动）
- 写入：`incremental_append.py`（切片 7）

## 行为
1. 先调用 `decide_authorization(server_gear=..., action=..., claimed_gear=...)`。
   - 只有服务端 gear 是权威。
   - claimed_gear 只记录，不参与放行。
   - 服务端 gear 未知、缺失或非法（None、"LET_GO"、4.5、True、0、6）→ 拒绝，不会默认成 LET_GO(4)。
2. 每次决策恰好追加 1 条 `AUTH_DECISION` 事件，经 `IncrementalAppender.append` 写入。details 记录：
   - action
   - policy_allowed / policy_reason
   - server_gear / server_gear_name
   - claimed_gear_raw（原值）/ claimed_gear（解析后）
   - required_gear
3. 追加抛出任何异常（尾部不可验证、checkpoint 损坏或校验失败、竞态、IO 错误）→ 返回 `allowed=False`，`reason="audit_append_failed:<异常类型>"`，`audit_recorded=False`。即使齿轮策略本身允许，也拒绝。
4. 返回值同时带 `policy_allowed` 和最终 `allowed`，便于看出"策略允许但因审计失败被拒"。

## 边界
- 如果失败发生在 segment 写入之后、checkpoint 保存之前，事件已经在磁盘上（append-only，不回滚），但本次决策仍然拒绝。下一次决策会把这段未入 checkpoint 的后缀校验后采纳。测试覆盖了这种情况。
- 策略拒绝时也会写审计；如果这次写审计失败，结果仍是拒绝。
- server_gear 由调用方传入，代表服务端齿轮。本切片没有从链上的 derived_gear 推导 server_gear。
