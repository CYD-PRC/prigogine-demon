# 切片 14：只读 tick 对账（原型，仅 box，未部署）

文件：`tick_reconcile.py` 的 `reconcile_ticks(base, seg_dir, checkpoint)`；测试 `test_tick_reconcile.py`（9 个，全部通过）。

## 做什么
- 列出 AUTH_DECISION 中 `details.policy_allowed == True`、但没有对应 WORK_DONE 的 tick。对应关系要求 `details.auth_event_id` 和 `details.auth_hash` 同时相等，只对上 id 不算。
- 单独列出 WORK_DONE 已记录、但没有对应 POLL_OK 的 tick（`work_without_poll`）。
- 列出指向未知 auth 的结果事件（`orphan_results`），例如 auth_hash 不对。
- 被拒绝的 AUTH_DECISION（policy_allowed 不是 True）不算未完成。

## 只读
- 所有文件只用 `rb` 打开；不写 checkpoint，不写链。测试比较了链字节、checkpoint 字节和 mtime，前后都不变。

## 信任范围（fail-closed）
- 只扫描流式 checkpoint 已验证的部分（每个文件的 checkpoint offset）。checkpoint 之后的字节记为 `unverified_suffix_bytes`，不解释。
- checkpoint 必须存在、版本为当前版本（v2）、`verified_ok=true`；每个文件要与 checkpoint 一致：inode 相同、没有缩小、已验证前缀的块哈希不变。任一不满足 → `trusted=False` 并写明原因。
- 扫描中的事件逐条复查自哈希（含 381660 legacy 形态豁免）和 prev_hash 衔接；失败 → `trusted=False`。
- `trusted=False` 时，列出的清单不能当作"完整"的证据。

## 内存
- 流式读取事件；内存中只保留未完成的 tick（pending_auth、pending_poll），上限 `max_pending`（默认 100,000）。超过上限 → `trusted=False`，原因 `pending_overflow`。

## 测量（tests_append/_t/s14_big，约 450,214 条；6 个 tick，其中 2 个在 WORK_DONE 处模拟失败）
- trusted=True；扫描 450,214 条；incomplete_work=2；work_without_poll=0。
- 用时 39.3 s，tracemalloc 峰值 3.06 MiB。
- 时间主要花在两处：核对 checkpoint 前缀的块哈希（读整个已验证前缀，约 199 MB），以及逐条重算事件自哈希。
