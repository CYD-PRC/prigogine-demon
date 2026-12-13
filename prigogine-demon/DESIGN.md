# 普利高津妖躯体 · 第一刀设计说明

日期：2026-12-10（CST）  
位置：`/workspace/prigogine-demon/`（仅本机沙箱；**未**改 A/B/C 上任何文件）

## 旧系统里像拉普拉斯妖的地方

- **全知状态**：`FerrymanState` 模块级单例把整条审计链（约 108 MB）和派生量装进同一进程；observation-anchor / B 上 consensus-follower 也曾整文件 `read_text()`。
- **可逆对账心态**：断链、fence、哈希锚点错误被当成“世界必须重新对齐”的故障，而不是流动中的涨落。
- **单一中心心跳**：A 上 submit 依赖 B/C 轮询；约 90 秒无 poll → fence → 503。身体能不能动，绑在中心核心的心跳上。
- **客户端自报曾可参与授权**（已部分收口）：`claimed` 与 `effective` 曾混淆；硬约束是服务端档位才是唯一权威。

## 这一刀改了什么

1. **追加只写、分段存放、流式读**：事件进 `segments/segment-*.jsonl`，读者按行迭代，没有 `read_text()` 整段加载；对外没有 rewrite/delete/truncate。
2. **派生状态增量更新 + 检查点**：检查点含 `last_event_id`、各段字节偏移和计数器；重启从检查点续跑，不必重放全历史。
3. **纯函数、fail-closed 的档位判定**：未知/缺失/非法服务端档位 → 拒绝；**永不**默认 `LET_GO(4)`；客户端档位只记为 `claimed_gear`，不参与放行；`self_authorize` 恒拒。
4. **上游缺席是涨落，不是全局 fence**：`BodyLoop` 在本地/文件流上 pull；上游文件不存在或为空时写 `upstream.absent` 并 `continue`，`fenced` 保持 false。不把“能否继续”绑在单一中心心跳上。

## 刻意没改的

- **没有**动 A/B/C 生产进程、配置、防火墙、git、ROLLBACK、SMMB 下发。
- **没有**开始 Rust 重写（按既有建议：先用 Python 把架构跑通）。
- **没有**自动升档逻辑、完整 SC/熵动力学、真实网络 body 协议、共识 quorum。
- **没有**把 B 的 `follower.py` OOM 修到生产（只作为下一刀候选，在原型里用同一套流式+检查点思路验证）。
- 档位仍是可见、可治理、可解释的门控；**不是**无界自我授权的“机器神”。

## 硬不变量（已测）

| 不变量 | 测试 |
|---|---|
| 未知档位拒绝；不默认 LET_GO | `tests/test_gears.py` |
| claimed_gear 不授权 | `tests/test_gears.py`, `tests/test_body_loop.py` |
| 审计追加只写、禁止改写 | `tests/test_append_only.py`, `tests/test_event_stream.py` |
| 流式读、大日志下内存有界（相对整文件加载） | `tests/test_event_stream.py::test_streaming_not_read_text` |
| 检查点续跑 | `tests/test_checkpoint.py` |
| 上游缺席不 fence | `tests/test_body_loop.py` |
| 禁止 self_authorize | `tests/test_gears.py` |

## 下一刀建议（仍并行、不上生产）

1. **把 B follower OOM 的修法做成可对照补丁原型**（流式读 `follower-log.jsonl` + 检查点偏移），只在本目录演练，不部署。
2. 给事件加可选哈希链（追加时算，校验时流式扫），仍不要求全量进内存。
3. 本地多 body 文件上游，验证“缺席涨落 + 局部自组织”，仍不连生产。
4. 架构稳定后，再评估把 **档位判定 / 追加 / 状态机** 抽成最小 Rust 内核；外围留 Python。
