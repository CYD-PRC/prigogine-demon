# R6：旧 seen 的主动复核待办回填

日期：2026-12-12

本轮只修改并行 Python 原型，未部署 A/B/C。

## 修复

R5 能在重新读到同伴结果时补写缺失的 `work.review.required`，但普通重启且 peer 游标已越过结果时不会主动补写。

R6 在 `pull_peers` 的同一次发送方自有流扫描中：

1. 收集 outcome 为 `unconfirmable/item_unknown` 的旧 `work.result.seen`。
2. 在读取任何 peer 前，按 `(result_peer_id, result_event_id)` 检查待办是否已存在。
3. 缺失则追加与 R5 相同的 `work.review.required`。
4. 写入失败不新增 seen、不修改 peer 游标；下次 `pull_peers` 重试，其他候选和 peer 继续流动。

回填与后续 peer 重读共用同一待办去重记忆，不会重复追加。

## 边界

- 不自动重发、不授权、不新增人工裁决或关闭流程。
- 只处理发送方自有流中仍存在的 seen；自有流被删除造成的记忆丢失仍是既有边界。
- done、denied、unrecorded 不回填。
- 无回填事件时，peer 返回结构不变；有回填时增加一个 `reason=review_backfill` 的本地结果项。
- 其他锚点、跨进程单写者和 Windows POSIX 依赖不变。

新增 `tests/test_sender_review_backfill_r6.py`。
