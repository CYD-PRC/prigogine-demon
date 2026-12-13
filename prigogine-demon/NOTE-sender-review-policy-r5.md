# R5：发送方人工复核待办策略

日期：2026-12-12

本轮只修改并行 Python 原型，未部署 A/B/C。

## 策略

发送方认到 `unconfirmable` 或 `item_unknown` 的 `work.result` 时，在自己的追加流中写入一条：

```text
work.review.required
  status                 pending_human_review
  manual_review_required true
  automatic_reoffer      false
  result_is_authorization false
```

并携带 work_id、outcome、结果所在 peer 和结果 event_id。该待办不授权、不自动重发、不伪造完成或拒绝。

## 顺序与失败恢复

1. 先追加 `work.review.required`。
2. 再追加既有的 `work.result.seen`。
3. 复核待办追加失败：不写 seen，peer 游标停在结果前，下轮重试。
4. seen 追加失败：待办已存在；下轮重读结果时按自有流去重，只补 seen。
5. 重启或删除 peer 游标：待办和 seen 的记忆都来自发送方自有流，不重复追加。

去重键为 `(result_peer_id, result_event_id)`。广播场景下不同接收方的结果各有独立待办；旧结果若已有 seen 而缺待办，也可补写待办。

## 边界

- `work.review.required` 加入 echo 排除，并明确不能作为 `work.offer` 被 intake，即使 payload 伪造 `kind: work.offer`。
- done、denied、unrecorded 不创建本策略的待办。
- 本轮只记录“待人工复核”，不实现人工裁决、关闭或重发流程。
- 不引入中心账本、全局 fence、结果授权或自动重试。
- 审计锚点、跨进程单写者和 Windows POSIX 依赖等既有边界不变。

新增 `tests/test_sender_review_policy_r5.py`。
