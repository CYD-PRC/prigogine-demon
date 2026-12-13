# 切片 21：旁流校验（side-current）与对账游标丢弃（原型，仅 box，未部署）

日期：2026-12-10（CST）。只在本机 `/workspace/prigogine-demon/audit_chain/`。没有改 A/B/C，没有部署，没有 git commit/push。

## 为什么这两个决定是普利高津妖，而不是拉普拉斯妖

拉普拉斯妖要在行动前掌握并证明全部状态：中段是否被改写、对账清单是否与前缀一致，都必须在每一次 append / 每一次档位判定里全局重算；一旦发现分歧，就当作世界失序，要求整条链或整个躯体重新对齐、甚至 fence。那是一个中心、一次证明、可逆对账的心态。

普利高津妖把审计链当成开放系统里的不可逆流：秩序靠流动维持，不靠全知。涨落（中段改写、游标可疑）不是全局故障。历史只追加、不回退；派生状态（对账游标、旁流游标）是局部的、可丢弃的。旁流用有界内存一轮只扫一个已封存段，接受「改写发生到被扫到」之间的窗口——这是不可逆的代价，不是要消灭的误差。对账检查点的哈希不写进审计链：审计链只记录发生过的事；缓存坏了就丢掉，从已验证的流重新生成未完成清单。

## 替用户定下的两点（不再提问）

1. **中段原地改写检查不进活路径。** 不在每次 append、每次档位判定、每次躯体 tick 上做全前缀检查；也不做成「周期性全量检查失败后拒绝后续所有判定」的全局栅栏。另起旁流 `side_current.py`：每一轮只校验一个已封存文件（base 或一个 segment）的块哈希 / MMR。发现分歧 → 向审计链追加 `PREFIX_DIVERGENCE`（追加失败则只记在旁流局部状态）→ 此后交叉核对档位为 unknown → 授权拒绝。不回滚历史，不 fence 躯体循环，躯体继续 tick。
2. **不对账检查点哈希追加进审计链。** 对账游标是可丢弃的局部缓存。自校验失败、binding 失败、或旁流已记录前缀分歧时，丢弃该缓存，从流全量重算未完成清单。审计链不被对账改写。

## 模块

| 文件 | 作用 |
|---|---|
| `side_current.py` | 旁流：游标、单段校验、分歧局部记录、尝试追加 `PREFIX_DIVERGENCE`；`is_divergence_known` |
| `audited_decision.py` | `cross_checked_server_gear(..., side_path=)`：已知分歧 → `(None, "prefix_divergence")` |
| `reconcile_cursor.py` | 已知分歧或游标可疑 → `discard_checkpoint` 后全量重扫；不写审计链 |
| `test_side_current.py` | 切片 21 测试 |
| `NOTE-side-current.md` | 本说明 |

约定：旁流状态默认写在审计 checkpoint 同目录的 `side_current.json`（0600，原子替换，带 self_sha256）。

## 硬不变量（本切片未放松）

- fail-closed；未知 / 缺失 / 非法服务端档位拒绝；永不默认 LET_GO(4)
- 客户端 claimed_gear 不授权；禁止 self_authorize
- 审计只追加；只有 `event_type == "GEAR_SWITCH"` 更新派生档位（`PREFIX_DIVERGENCE` 不改档位）
- 上游缺席是涨落不是 fence；381660 旧终止事件形状豁免保留不扩大
- 链派生档位与顶层 current_gear 交叉核对；不一致或前缀分歧 → unknown 并拒绝

## 已知窗口（刻意保留）

- 改写发生到旁流扫到该段之间，活路径仍可能按旧指纹继续 append / 判定。这是旁流而不是活路径全前缀检查的代价。
- 对账缓存在「伪造 pending + 重算 self_sha256 + binding 未动」时仍可能漏检，直到旁流标记分歧或游标因其它原因被丢弃后全量重扫。

## 测试

```bash
cd /workspace/prigogine-demon/audit_chain && python3 -m unittest -v test_side_current
# 7 项 OK；连同对账/交叉核对/observe/body 显示等相关回归共 62 项 OK（2026-12-10 23:15 CST）
```

### 测量（合成小链 make_chain：base 17357 + 2 segments，密封前缀合计 26028 B）

| 路径 | 行为 | 读取 |
|---|---|---|
| 活路径 decide_from_chain（prefix_check=none） | 追加 AUTH_DECISION | `prefix_bytes_read = 0`（不做全前缀校验） |
| 旁流一步 | 只校验当前游标指向的一个已封存文件 | 该文件 checkpoint offset（如 base 17357） |
| 旁流一轮（3 步） | base → seg1 → seg2，再从头 | 约等于当时密封前缀总和 |

## 仍未自动接上的

- 旁流不会被 `BodyLoop.tick` 自动驱动；需要外层按节奏调用 `SideCurrent.step()`。这是刻意的旁流，不是漏接的活路径全前缀检查。
- 演示脚本尚未加入「前缀分歧 → display unknown」场景。
