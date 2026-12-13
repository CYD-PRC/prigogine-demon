# commit_proofs 保留窗口原型（未部署）

日期：2026-12-10（CST）。只在本机 `/workspace/prigogine-demon/followers/proof_window/`。没有改 A/B/C，没有部署，没有重启，没有改 `_apply` 及其 SQL。

## 规则
- 只保留满足 `index > applied_index - W` 的 proof。
- 裁剪放在保存状态之前（`retained_save` 包装 `_save_state`）。follower 主循环在应用前会把 leader 发来的 proofs 合并进 state（B follower.py:255），所以在保存时裁剪也能去掉 leader 重发的旧 proof。
- 默认建议 W = 保存节奏 500 + 余量 500 = 1000。

## 关键发现：W >= 0 时，崩溃重放不会缺 proof
- 崩溃重放从**磁盘上**的 applied_index 之后开始，需要的 proof 的 index >= 磁盘 applied_index + 1。
- 磁盘上的 proofs 是和这个 applied_index 同一次原子写保存的，裁剪线是 磁盘 applied_index - W。只要 W >= 0，裁剪线 <= 磁盘 applied_index，所以 index >= applied_index + 1 的 proof 都保留。
- 未提交尾部的 index > commit_index >= applied_index，同样保留。
- 结论：**按这个规则，W 取 0 就已经覆盖重放区间和未提交尾部**。加大 W 只是多保留“已经应用过”的历史 proof，作为 applied_index 被人为回退等情况的余量。

## 实测：崩溃后重启（3,000 条合成日志，真实 `_apply`，保存节奏 500 条）
| W | 崩溃点（第几次 apply） | 崩溃后磁盘 applied_index | 崩溃后磁盘 proofs（范围） | 重启结果 |
|---|---|---|---|---|
| 不裁剪 | 2350 | 2000 | 3000（1–3000） | 正常，applied 3000 |
| 1000 | 2350 | 2000 | 2000（1001–3000） | 正常，applied 3000 |
| 100 | 2350 | 2000 | 1100（1901–3000） | 正常，applied 3000 |
| 0 | 2350 / 2499 / 2500 | 2000 | 1000（2001–3000） | 正常，applied 3000 |
| 0 | 2501 | 2500 | 500（2501–3000） | 正常，applied 3000 |
| 200 | 2499 / 2500 / 2501 | 2000 / 2000 / 2500 | — | 正常，applied 3000 |

- 重启后最终 `replica/tasks.db` 和 `mind-state.json`：不裁剪、W=1000、W=0 三者逐字节一致。
- 模拟 leader 每次轮询重发全部 3,000 个 proof：保存后磁盘 proofs 仍为 W 个（W=1000 时 1000 个，W=0 时 0 个），state 不会重新膨胀。
- 未提交尾部：commit_index=1500、W=1000 时，磁盘保留 proofs 501–3000（含未提交的 1501–3000）；commit_index 提到 3000 后全部应用，applied 3000，无错误。

## 实测：fail-closed 卡住
B 的 mind contract 在 proof 为空时返回的原因是 `commit_proof_index_mismatch`（`commit_proof_missing` 只在 proof 不是 dict 时返回）。`_apply` 对这个原因抛 `ValueError`。

| 场景 | 结果 |
|---|---|
| 磁盘 applied_index=2000，手工删掉 proofs 2001–2100 | 每次重试都报 `ValueError: commit_proof_index_mismatch`（连续 3 次）；磁盘 applied_index 停在 2000 |
| W=1000 在 applied=3000 时裁剪（只剩 2001–3000），再把 applied_index 人为改回 1500 并清掉游标 | 报 `ValueError`（commit_proof 相关）；applied 停在 < 3000 |

卡住的含义：不会放行错误的 mind-state（fail-closed），但 follower 的 applied_index 不再前进，replica DB 和 mind-state 落后于 leader。follower 主循环会把错误写进 `last_error`，下一轮继续重试，仍然失败。

## 状态文件大小与保存耗时（76,925 个合成 proof，applied_index=76,925，各 20 次取平均）
| | state 文件 | json.dumps | `_save_state`（含写盘、fsync、replace） | proofs 数 |
|---|---|---|---|---|
| 不裁剪 | 12,055,192 B | 77.64 ms | 94.27 ms | 76,925 |
| W=1000 | 157,270 B | 0.92 ms | 1.14 ms | 1,000 |
| W=2000 | 314,270 B | 1.85 ms | 1.99 ms | 2,000 |

- W=1000 时文件约为原来的 1/77，单次保存耗时约为原来的 1/83。
- B 的 follower-state.json 为 10,570,880 B，量级接近这里的不裁剪合成 state。

## 风险
1. 人为回退 applied_index、用旧日志重建、或从只恢复了一部分的备份恢复 state，可能让需要的 proof 已经不在窗口里，导致上面的卡住。
2. 游标失效会从 0 重新流式扫描，但扫描仍按 applied_index 跳过已应用条目，所以不会重新需要旧 proof。前提是 applied_index 本身没有丢。
3. 如果 state 文件整体丢失，`_load_state` 返回 applied_index=0，同时 proofs 也为空，从 0 重放带 mind_state 的条目会卡住。这是原版已有的问题，不是窗口引入的。
4. 窗口只在保存时裁剪；两次保存之间内存里可能暂时多于 W 个。

## 测试
```bash
cd /workspace/prigogine-demon/followers/proof_window && python3 -m unittest -v test_proof_window   # 7 项 OK
```
