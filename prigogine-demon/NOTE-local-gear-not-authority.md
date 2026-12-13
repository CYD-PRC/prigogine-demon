# 切片 24：局部躯体自己的流不是给自己开门的权力（原型，仅 box，未部署）

日期：2026-12-10（CST）。只改了本机 `/workspace/prigogine-demon/`。没有改 A/B/C，没有部署，没有 git commit/push，没有读取或打印任何密钥。

## 切片 23 留下的问题

`LocalBody.set_own_gear` 往本躯体自己的流里追加 `gear.set`，`DerivedState.apply` 见到 `gear.set` 就改 `self.state.server_gear`。躯体循环没有 `audit_decider` 时，授权用的正是这个 DerivedState 档位。于是一个局部躯体写一条 `gear.set 4`，就能让自己的 shell 通过。这违反「禁止 self_authorize」和「服务端是档位唯一权威」。

## 普利高津妖的读法

局部躯体是开放的，继续流动；同伴缺席、上游缺席都是涨落，记下来，继续 tick。但局部流只是流动本身，不是权力。自己流里写下的档位，和同伴流里写下的档位一样，都只是一条被记录的声称。授权只认已经交叉核对过的服务端档位：审计链派生档位与顶层 `current_gear` 一致，且没有已知前缀分歧。

## 这一刀改了什么

| 文件 | 改动 |
|---|---|
| `prigogine/derived_state.py` | `DerivedState(..., stream_gear_is_claim=False)`。为 True 时，`gear.set` 只计入 `gear_claim_count`、记下 `last_claimed_gear`，**不改** `server_gear`。默认 False，切片 1 单循环行为不变。 |
| `prigogine/body_loop.py` | `BodyLoop(..., local_body_stream=False)`。为 True 且没有 `audit_decider` 时：有工作项 → 以 `server_gear=None` 判定 → 拒绝（`unknown_or_missing_server_gear`），拒绝写进本流 `auth.decision`，带 `server_gear_origin: no_audit_cross_check`；上游缺席的显示 → `server_gear: None`、`server_gear_display: "unknown"`，不再显示 DerivedState 默认 1。有 `audit_decider` 时走原有 `decide_from_chain` 交叉核对（切片 9/11）和只读观察（切片 17/19）。 |
| `prigogine/local_bodies.py` | `LocalBody` 的 DerivedState 用 `stream_gear_is_claim=True`，BodyLoop 用 `local_body_stream=True`。`set_own_gear` 追加的 `gear.set` 带 `claim_only: true`，文档改为「声称」。新增 `bind_audit(audit_decider, side_current=None)`：把局部躯体接到审计链交叉核对；可选旁流由循环在本次判定**之后**走一步。 |
| `prigogine/__init__.py` | 模块说明补切片 24。 |
| `tests/test_local_gear_not_authority.py` | 新增 10 项（见下）。 |
| `tests/test_local_bodies.py` | 切片 23 两项测试原先依赖「自己 set 的档位能授权」，按新规则改了断言（9 项仍全部通过）。 |

拒绝不是 fence：所有拒绝结果 `fenced: false`，躯体继续 tick。

## 测试

- 新增 `tests/test_local_gear_not_authority.py`：10 项通过。
  - 本躯体 `set_own_gear(4)` 后请求 shell → 拒绝，`server_gear: None`，`server_gear_display: unknown`，没有 `work.done`；事件带 `claim_only: true`。
  - 自己声称 5 再请求 `self_authorize` → 拒绝。
  - 同伴 B、C 声称 4 → 本躯体观察到 `peer_claimed_server_gear: 4`，shell 仍拒绝。
  - 没有审计交叉核对时，连只需档位 1 的 `observe` 也拒绝；上游缺席显示 unknown，不是默认 1。
  - 切片 23 遗留的检查点里缓存了 `server_gear: 4` → 不用于授权，shell 拒绝。
  - 三个局部躯体，body-c 的流被删：a、b 连续 3 轮都继续，`peer.absent` 记下，不 fence；a 自己声称 4 的 shell 被拒。
  - 绑定审计交叉核对、服务端链档位 2、自己声称 4 → shell 拒绝（`server_gear_below_required`，用的是 2，来源 `cross_checked:`）。服务端切到 4 → shell 放行并记入审计链。
  - 链派生档位 4、顶层 2（不一致）→ unknown，拒绝。
  - 审计检查点有 `prefix_divergence_seen` → unknown，拒绝。
  - 局部躯体 tick 在判定之后推进旁流一步，审计链前缀保持。
- 切片 23 `tests/test_local_bodies.py`：9 项通过。`tests/` 合计 44 项通过。
- `audit_chain` 回归：129 项通过。
- `examples/demo_tick.py`：ALL CHECKS PASSED。

## 硬不变量（未放松）

fail-closed；未知档位拒绝；永不默认 LET_GO(4)；不退回 DerivedState 默认 1 放行；claimed_gear 不授权；禁止 self_authorize；服务端是档位唯一权威；流只追加；拒绝、上游缺席、同伴缺席都不 fence。

## 剩余缺口

- 切片 1 的单循环路径（直接构造 `BodyLoop`，不是 `LocalBody`）没有 `audit_decider` 时，仍用 DerivedState 的 `gear.set` 档位授权。本刀按「局部躯体」范围没有改它，以免动到切片 1 的既有测试与演示。
- 交叉核对的可信度取决于审计链本身由谁写。原型里 `bind_audit` 绑的是 box 上合成的 A 格式链；没有接生产 A。若一个局部躯体能往它所绑的审计链里写 `GEAR_SWITCH` 并改顶层 `current_gear`，它仍能给自己升档。本刀没有证明审计链的写入者是服务端。
- 绑定后，AUTH_DECISION 由审计追加路径写入审计链（沿用切片 9），这是审计链的追加，不是对账哈希入链。
- 旧的局部检查点里可能还缓存着切片 23 写入的 `server_gear` 数字；局部躯体授权不再读它，但它仍在文件里，作为显示用途没有清理。
- 旁流推进与分歧记忆沿用切片 21/22：从改写发生到旁流扫到之间仍有窗口；分歧事件写不进链且局部旁流文件被删时的窗口仍在。本刀没有做前缀全知证明，也没有把对账哈希写进链。
