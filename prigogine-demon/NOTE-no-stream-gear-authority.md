# 切片 25：任何原型事件流里的 gear.set 都不是授权依据（仅 box 原型，未部署）

日期：2026-12-10（CST）。只改了本机 `/workspace/prigogine-demon/`。没有改 A/B/C，没有部署，没有 git commit/push，没有读取或打印任何密钥。

## 切片 24 留下的缺口

切片 24 只关掉了局部躯体（`LocalBody`）的后门，靠两个开关 `stream_gear_is_claim` 和 `local_body_stream`。切片 1 的单循环直接构造 `BodyLoop`，两个开关都是默认 False，于是：

- `derived_state.py` 见到 `gear.set` 仍改检查点里的 `server_gear`；
- `body_loop.py` 在没有 `audit_decider` 时，仍用 `self.state.server_gear` 做授权，上游缺席时也把它显示出来（默认 1）。

写流的人只要追加一条 `gear.set {"server_gear": 4, "source": "api"}`，单循环的 shell 就能通过。`source` 字段挡不住：写流的人自己决定写什么 source。

## 普利高津妖的读法

躯体自己的事件流是流动本身，是不可逆地记下发生过的事。它不是权力。流里写下的档位，无论谁写、写的 source 是什么，都只是一条被记录的声称。授权只认审计链交叉核对过的服务端档位：链派生档位（只有链上 `GEAR_SWITCH` 会改它）与顶层 `current_gear` 一致，且没有已知前缀分歧。没有这个交叉核对，档位就是 unknown，拒绝。拒绝写进本流，是流动中的一条记录，不是 fence，循环继续。

## 这一刀改了什么

| 文件 | 改动 |
|---|---|
| `prigogine/derived_state.py` | `DerivedState.apply` 对**所有** `gear.set` 只计入 `gear_claim_count`、记下 `last_claimed_gear`，不再改 `server_gear`，也不再改 `gear_source`。不看 `source` 字段，不看 `stream_gear_is_claim`（参数保留，只为兼容调用方）。 |
| `prigogine/body_loop.py` | 删除切片 1 无 `audit_decider` 时用 DerivedState 档位授权并写 `work.done` 的整段路径。没有 `audit_decider` 时一律走 `_deny_without_cross_check`：以 `server_gear=None` 判定，拒绝（`unknown_or_missing_server_gear`），拒绝以 `auth.decision` 写进本流，带 `server_gear_origin: no_audit_cross_check`。上游缺席时没有 `audit_decider` 一律显示 `server_gear: None`、`server_gear_display: "unknown"`，不再显示默认 1。`local_body_stream` 参数保留，不再影响行为。 |
| `prigogine/__init__.py` | 模块说明补切片 25。 |
| `tests/test_body_loop.py` | 旧 `test_work_authorized_by_server_gear` 改为 `test_stream_gear_set_does_not_authorize`：流里 `gear.set 3 (source api)` 后 `execute_file` 被拒，unknown。`test_claimed_high_gear_cannot_authorize_shell` 的原因从 `server_gear_below_required` 改为 `unknown_or_missing_server_gear`。 |
| `tests/test_checkpoint.py` | 增量续读测试改为：两条 `gear.set (source api)` 后派生缓存 `server_gear` 仍是 1，`gear_claim_count` 1→2，`last_claimed_gear` 3→2；游标续读与计数保留的断言不变。 |
| `audit_chain/test_body_loop_audited.py` | 旧 `test_slice1_path_unchanged_without_decider`（observe 放行）改为 `test_without_decider_unknown_gear_denies_even_observe`：拒绝，unknown，拒绝写进本流，审计链没有 AUTH_DECISION，不 fence。 |
| `tests/test_no_stream_gear_authority.py` | 新增 13 项。 |

接了 `audit_decider` 的路径没有改：判定仍是 `AuditedGearDecider.decide_from_chain` 的交叉核对（切片 9/11/21），上游缺席显示仍是只读观察（切片 17/19）。旁流、分歧记忆、对账都没动；没有做全前缀证明，没有把对账哈希写进链。

## 测试

- 新增 `tests/test_no_stream_gear_authority.py`：13 项通过。
  - 单循环：流里依次写 `gear.set 4`，source 为 api / server / self；请求 shell → 拒绝，`server_gear: None`，`server_gear_display: unknown`，没有 `work.done`；拒绝写进本流一条 `auth.decision`；下一轮上游缺席照常 continue，不 fence。
  - 单循环没有交叉核对：`observe`（只需档位 1）也拒绝；上游缺席显示 unknown，不显示默认 1。
  - 旧检查点缓存 `server_gear: 4, gear_source: api` → 文件里仍是 4，但授权不用它：shell、observe 都拒绝。
  - `local_body_stream` 取 True / False 结果相同。
  - 单循环接上交叉核对，服务端在链上切到 4 且顶层一致 → shell 放行，来源 `cross_checked:`；流里自己写 `gear.set 1` 不影响。
  - 交叉核对服务端档位 2，流里写 `gear.set 4 (source api)` → shell 拒绝，`server_gear_below_required`，用的是 2。
  - 交叉核对不一致（链 4、顶层 2）→ unknown，拒绝。
  - 审计检查点有 `prefix_divergence_seen` → unknown，拒绝。
  - 交叉核对时上游缺席显示交叉核对档位 2。
  - 局部躯体：自己 `set_own_gear(4, source=api)` 后 shell 拒绝；绑定交叉核对、服务端 4 → shell 放行。局部躯体行为不变。
  - `DerivedState`：任何 source、任何 `stream_gear_is_claim` 值，`gear.set` 都只算声称。
- `tests/` 全量：57 项通过（原 44 + 新增 13）。
- `audit_chain` 全量：129 项通过。
- `examples/demo_tick.py`：ALL CHECKS PASSED。

## 硬不变量（未放松）

fail-closed；未知档位拒绝；永不默认 LET_GO(4)；不退回 DerivedState 默认 1 放行；claimed_gear 不授权；禁止 self_authorize；服务端是档位唯一权威；流只追加；拒绝、上游缺席、同伴缺席都不 fence。

## 剩余缺口

- 交叉核对的可信度仍取决于审计链由谁写。原型里绑定的是 box 上合成的 A 格式链，没有接生产 A。若一个躯体能往它所绑的审计链里写 `GEAR_SWITCH` 并改顶层 `current_gear`，它仍能给自己升档。本刀没有证明审计链的写入者是服务端。
- `AuditedGearDecider.decide(server_gear=...)` 是切片 8 的调用方自带档位接口，仍接受调用方传入的档位。`BodyLoop` 不用它，只用 `decide_from_chain`；但它是库级接口，调用它的代码可以自带档位。
- 派生检查点里的 `server_gear` 缓存字段仍在（默认 1，旧文件可能存着以前的数字）。授权和显示都不再读它，但文件内容没有清理。
- 旁流推进与分歧记忆沿用切片 21/22：从改写发生到旁流扫到之间仍有窗口；分歧事件写不进链且局部旁流文件被删时的窗口仍在。
