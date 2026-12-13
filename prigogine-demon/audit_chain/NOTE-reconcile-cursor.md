# 切片 15：tick 对账的可续扫游标（原型，仅 box，未部署）

文件：`reconcile_cursor.py` 的 `ResumableReconciler`；测试 `test_reconcile_cursor.py`（7 个，全部通过）。

## 对账 checkpoint（独立文件，不在审计链里）
内容：
- `positions`：每个文件扫到的字节位置（事件边界）
- `last_hash`：最后扫描事件的 hash，作为下次续扫的 prev_hash 锚点
- `pending_auth`：授权通过但没有 WORK_DONE 的清单
- `pending_poll`：有 WORK_DONE 但没有 POLL_OK 的清单
- `orphan_results`、`events_scanned`
- `binding`：每个文件的 dev、ino、已扫 offset，以及 [0, 已扫 offset) 的块哈希；另记审计 checkpoint 的 prev_hash / total（仅供参考）
- `self_sha256`：以上全部字段规范化 JSON 的 sha256

## 续扫前的校验（全部通过才续扫）
1. self_sha256 相符。
2. 审计 checkpoint 有效（存在、v2、verified_ok），且它记录的已验证前缀块哈希与磁盘一致（与切片 14 相同）。
3. 每个文件：dev/ino 相同；已扫位置不超过审计已验证位置；从磁盘重算 [0, 已扫位置) 的块哈希，与 binding 一致。

任一不满足 → `trusted=False`，写明原因，从头全量重扫。重扫的结果会给出，但不声称可信完整；只有重扫过程本身也通过上述审计 checkpoint 校验时，才会保存新的对账 checkpoint。审计 checkpoint 本身不可信时，不扫描，也不保存游标。

## 只读
- 审计链和审计 checkpoint 只读。唯一写入的是独立的对账 checkpoint（原子替换）。

## 已知缺口（重要）
- binding 只证明"已扫描的链字节没变"，不证明"pending 清单是从这些字节正确推导出来的"。
- 如果有人改掉 pending 清单，同时重算 self_sha256，并且不动 binding，续扫发现不了。测试 `test_forged_pending_with_valid_self_hash_is_known_gap` 固定了这一点：隐藏的未完成 tick 在续扫中消失，只有全量重扫能找回来。
- 没有密钥就无法把派生清单和前缀绑定起来防篡改；可行的缓解是定期全量重扫比对，但这需要用户决定。

## 测量（tests_append/_t/s14_big，约 450,214 条）
| 运行 | 扫描事件数 | 用时 | tracemalloc 峰值 |
|---|---|---|---|
| 游标首次运行 | 450,214 | 39.9 s | 3.06 MiB |
| 游标续扫，无新事件 | 0 | 0.47 s | 2.11 MiB |
| 切片 14 全量重扫 | 450,214 | 39.0 s | 3.06 MiB |
| 游标续扫，新增 3 个 tick（7 条事件） | 7 | 0.45 s | — |
| 全量重扫（同一状态） | 450,221 | 38.7 s | — |

- 续扫仍要约 0.45 s，因为第 2、3 步要重算整个已验证前缀（约 199 MB）的块哈希。事件本身只扫新增部分。
- 对账 checkpoint 17,703 B（含各文件块哈希）。
