# 切片 26：躯体不能给自己开门（仅 box 原型，未部署）

日期：2026-12-10（CST）。只改了本机 `/workspace/prigogine-demon/`。没有改 A/B/C，没有部署，没有 git commit/push，没有读取或打印任何密钥。改动前的副本在 `/workspace/slice26-backup/`。

## 切片 25 留下的两个口

1. `AuditedGearDecider.decide(server_gear=...)` 仍按调用方传入的档位做授权。调用方传 4，shell 就放行。目前只有切片 8 的测试调用它。
2. 增量追加不区分写入者。局部躯体绑定审计链后，手里有 `audit_decider.appender`，可以直接 `append({"event_type": "GEAR_SWITCH", "new_gear": 4})`，检查点的 `derived_gear` 就变成 4；再改顶层 `current_gear`，交叉核对就一致了。躯体这样能给自己升档。

## 普利高津妖的读法

躯体是开放的，继续流动。上游缺席、同伴缺席、追加被拒，都是流动中的涨落，记下来，接着动。但躯体不拥有给自己开门的膜：权威档位只来自服务端写入的 `GEAR_SWITCH` 与顶层 `current_gear` 的交叉核对。调用方说的档位、躯体自己往链里塞的档位，都只是声称。

## 这一刀改了什么

| 文件 | 改动 |
|---|---|
| `audit_chain/audited_decision.py` | `decide(server_gear=...)` 与 `decide_from_chain` 合并到同一个 `_decide_cross_checked`：在追加锁内读检查点派生档位与顶层 `current_gear` 做交叉核对（含切片 22 的分歧记忆）。调用方传入的 `server_gear` 只作为声称写进 AUTH_DECISION 的 `details.caller_server_gear_raw`，并标 `caller_server_gear_is_claim: true`。核对不上就是 unknown，拒绝。 |
| `audit_chain/incremental_append.py` | `IncrementalAppender(..., writer_role=...)`，构造时固定，`append()` 没有逐次传角色的参数。三种角色：`server` 可追加任何事件（含 `GEAR_SWITCH`），也可调用新增的 `set_top_level_current_gear()`；`body` 只能追加 `AUTH_DECISION`、`WORK_DONE`、`POLL_OK`；`side_current` 只能追加 `PREFIX_DIVERGENCE`。角色闸在 `event_builder` 之后、分配 id/hash 和写盘之前检查最终事件，拒绝时抛 `WriterRoleError`，链、检查点、顶层状态都不变。`set_top_level_current_gear()` 持同一把 `<base>.lock`，只改 `audit-segments/state.json` 的 `current_gear`，原子替换，非法档位值拒绝，不改写 base。新增 `role_view` / `body_view`：在同一组文件上另建一个指定角色的追加器。默认角色是 `server`，所以切片 26 之前的调用方行为不变。 |
| `prigogine/local_bodies.py` | `bind_audit`（以及构造时已带 `audit_decider` 的情况）把局部躯体的审计判定器换成 body 角色追加器上的判定器。躯体能拿到的旁流追加器换成 `side_current` 角色。新增 `append_audit_event(event)`、`set_audit_top_level_gear(gear)`：被角色闸拒绝时，在躯体自己的流里追加一条 `audit.authority_claim`（`claim_only: true`、`refused: true`、尝试的事件类型/档位），返回 `fenced: false`，不抛异常。没绑定审计链时同样拒绝并记声称。 |
| `prigogine/__init__.py` | 模块说明补切片 26。 |
| `audit_chain/test_audited_decision.py` | 按新规则改写 6 个切片 8 旧测试，见下。 |
| `tests/test_body_cannot_write_authority.py` | 新增 22 项。 |

没有做全前缀证明，没有把对账哈希写进链，旁流扫描节奏和对账游标都没动。

## 旧测试的改写（表达新规则，没有恢复调用方档位授权）

- `test_allow_is_audited`：先由服务端角色写 `GEAR_SWITCH 3` 并设顶层 3，再让调用方 `decide(server_gear=3, adapt)` 放行。放行来自服务端档位。
- `test_unknown_gear_denies`：把检查点 `gear_status` 改成 `unknown`，交叉核对档位未知 → 拒绝；调用方传的各种非法值作为声称记进事件。
- `test_claimed_gear_recorded_but_ignored`：调用方 `server_gear=1` 只是声称，记录的服务端档位是交叉核对的 2；调用方传 None 时 observe 按 2 放行。
- `test_append_failure_denies_even_if_policy_allows` (a)、`test_unverifiable_tail_denies`、`test_failed_checkpoint_denies`：先由服务端角色把权威档位设到 4/5。其中 (b)、尾部不可验证、检查点失败这三种情况，追加在锁内交叉核对之前就失败，所以报告的 policy 是 fail-closed 的 unknown；断言改为 `policy_allowed` 为 False，`allowed` 仍为 False。

## 测试

- 新增 `tests/test_body_cannot_write_authority.py`：22 项通过。
  - 调用方 `decide(server_gear=4)`，链档位 2 → shell 拒绝，`server_gear: 2`，事件里 `caller_server_gear_raw: 4`、`caller_server_gear_is_claim: true`；与 `decide_from_chain` 的结果逐字段相同。
  - 链 4、顶层 2 不一致，调用方传 4 → unknown，拒绝。
  - 服务端把链和顶层都设到 4，调用方传 1 → shell 放行，用的是 4。
  - body 角色追加器追加 `GEAR_SWITCH` → `WriterRoleError`，链字节、检查点、派生档位、顶层档位都不变；`PREFIX_DIVERGENCE`、`TOOL_CALL`、`INTENT_BLOCK`、无类型也拒绝。
  - body 角色追加器仍能追加 `AUTH_DECISION`、`WORK_DONE`、`POLL_OK`。
  - body 角色调 `set_top_level_current_gear(4)` → 拒绝，state.json 不变。
  - server 角色追加 `GEAR_SWITCH 4` 并设顶层 4 → 交叉核对 4，shell 放行；非法顶层值拒绝。
  - side_current 角色只能追加 `PREFIX_DIVERGENCE`，`GEAR_SWITCH` 和改顶层都拒绝。
  - 未知角色名在构造时拒绝；`append()` 没有逐次角色参数。
  - 局部躯体 `bind_audit` 后，它的判定器追加器是 body 角色，调用方自己的追加器仍是 server 角色。
  - 局部躯体 `append_audit_event(GEAR_SWITCH 4)` → 拒绝，自己的流里一条 `audit.authority_claim`，权威档位不变，随后 shell 按 2 拒绝，不 fence。
  - 局部躯体 `set_audit_top_level_gear(4)` → 拒绝，记声称，state.json 不变。
  - 服务端设 4 后，局部躯体的 tick 仍写出 `AUTH_DECISION`、`WORK_DONE`、`POLL_OK`，前缀保留；拒绝的判定也照样写进链。
  - 躯体通过自己手里的旁流追加器（含 `loop.side_current`）追加 `GEAR_SWITCH` → 拒绝。
  - 躯体绑定旁流后，旁流仍能把中段改写记成链上的 `PREFIX_DIVERGENCE`，之后 observe 拒绝、unknown、不 fence。
  - 拒绝两次权威写入后删掉同伴 c 的流 → a、b 连续 3 轮都记 `peer_absent`，不 fence。
  - 未绑定审计链的躯体尝试 → 拒绝，记声称，不 fence。
- `tests/` 全量：79 项通过（原 57 + 新增 22）。
- `audit_chain` 全量：129 项通过。
- `examples/demo_tick.py`：ALL CHECKS PASSED。

## 两个口是否关上

- 口 1（调用方 `decide(server_gear=...)`）：在原型 API 内关上。授权与 `decide_from_chain` 走同一段锁内交叉核对，调用方的值只进事件的声称字段。
- 口 2（追加不区分写入者）：对局部躯体经由原型交给它的追加器（它的判定器追加器、它绑定的旁流追加器）关上。body 角色写不了 `GEAR_SWITCH`，改不了顶层 `current_gear`；side_current 角色只能写 `PREFIX_DIVERGENCE`。服务端角色仍可追加 `GEAR_SWITCH` 并设顶层档位（原型内模拟）。

## 硬不变量（未放松）

fail-closed；未知档位拒绝；永不默认 LET_GO(4)；claimed_gear 和调用方 server_gear 都不授权；不退回 DerivedState 默认 1 放行；禁止 self_authorize；服务端是档位唯一权威；审计链和躯体流只追加；拒绝、上游缺席、同伴缺席、权威写入被拒都不 fence。

## 剩余缺口

- 角色只是原型对象上的标签，不是操作系统或密码学意义上的身份。同一进程里的代码可以自己构造 `IncrementalAppender(..., writer_role="server")`，或直接改文件：往 segment 追加一条自哈希正确的 `GEAR_SWITCH`，或改写 `audit-segments/state.json`。后缀校验会采纳合法追加的后缀，中段改写要等旁流扫到。真正的写入者隔离要靠进程/文件权限或签名，原型没有做。
- 单循环 `BodyLoop`（不是 `LocalBody`）接 `audit_decider` 时仍拿调用方给的追加器，默认 server 角色。它自己的代码只写 AUTH_DECISION/WORK_DONE/POLL_OK，但持有它的代码能用这个追加器写 `GEAR_SWITCH`。
- 派生检查点里的 `server_gear` 缓存字段仍在，授权和显示都不读它（切片 25）。
- 旁流从改写发生到扫到之间的窗口，以及分歧事件写不进链且局部旁流文件被删时的窗口，沿用切片 21/22，仍在。
- `decide()` 若在锁内交叉核对之前就追加失败，事件不落盘，调用方声称也就没有被记录；返回的判定是拒绝。
