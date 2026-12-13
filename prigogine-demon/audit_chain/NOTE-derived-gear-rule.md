# 切片 10：derived_gear 规则与 A 的 GEAR_SWITCH 字段对照（仅 box，A/B/C 只读）

## A 的事实（本地源码副本 /workspace/entropy-inventory/src/；src-20261210/audit/state_machine.py 的 sha256 相同：1e1a4386…d6ad1）
- 真正的齿轮切换事件：`event_type: "GEAR_SWITCH"`，由 `FerrymanState.switch_gear` 构造（audit/state_machine.py:547-598）。
  - 字段：actor(source)、old_gear、new_gear、gear_name、entropy_previous、entropy_new、entropy_delta、direction、landauer_cost_joules、event_type、action、trigger_chain（585-598）。
  - 其中 `new_gear` 是切换后的档位（588）。
  - G5 吊销 watchdog 也走 switch_gear(4, source="g5_trust_revoke")（main.py:222-224；security/g5_trust_ledger.py:757）。
- 其他事件类型也带 old_gear/new_gear，但它们不是切换：
  - TOOL_CALL：new_gear = 当前 gear（models.py:283）
  - INTENT_BLOCK：new_gear = intent 的 target_gear，即"需要的档位"（routes/agent_api.py:202）
  - OUTPUT_VIOLATION：new_gear = verification 的 target_gear（routes/agent_api.py:220）
  - INTENT_WARN（routes/agent_api.py:947-948）
  - UPGRADE_APPROVE：在 switch_gear 之后追加（routes/runtime_api.py:537-553）
  - UPGRADE_REJECT：new_gear = current_gear（routes/runtime_api.py:575）
  - routes/runtime_api.py:386 统计 gear_distribution 时用 `e.get("new_gear", 4)`，缺字段时默认 4。这是统计口径，而且默认 LET_GO，原型不采用。
- A 自己的当前齿轮不从链上事件推导：它是顶层状态 `current_gear`，存在 base events.json 和 audit-segments/state.json 里（state_machine.py:867 加载，175/201 state.json）。重置路径会把 current_gear 设为 1，并清空 event_log（routes/runtime_api.py:613-618）。
- 没有发现 to_gear / from_gear 作为事件字段；trigger_chain 里只有字符串 `from_gear_x` / `to_gear_y`。

## 原型原来的规则（不一致）
- streaming_chain.py 和 incremental_append.py 原来是：`event_type == "GEAR_SWITCH" or "new_gear" in ev`。
- 问题：INTENT_BLOCK / OUTPUT_VIOLATION 等事件里的 new_gear 是"需要的档位"，可能是 4。这样 derived_gear 可能被抬到 LET_GO，削弱 fail-closed。

## 修改（仅 box）
- 两处都改成只认 `event_type == "GEAR_SWITCH"`（常量 `GEAR_SWITCH_EVENT_TYPE`）。
- CHECKPOINT_VERSION 1 → 2：旧 v1 checkpoint 可能存着按旧规则得到的 derived_gear，不再信任。
  - 流式 verifier 遇到 v1 会从头重扫。
  - 增量 append 遇到 v1 会拒绝，因此决策也拒绝，直到重新跑一次 verifier。
- 备份：/tmp/streaming_chain.before_s10.py、/tmp/incremental_append.before_s10.py

## 仍存在的差异（未改）
- A 的当前齿轮是顶层状态 current_gear，不是链上最后一次 GEAR_SWITCH。如果发生过重置（清空事件、gear=1），或状态文件被改过，链推导的 derived_gear 可能和 A 的 current_gear 不一致。
- 原型 gear 名 5 = "G5"，A GEAR_MAP 5 = "INTEGRATION"（policy/config.py:116）。只是名字不同，不影响判定。
