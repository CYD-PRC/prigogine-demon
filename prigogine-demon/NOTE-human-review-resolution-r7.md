# R7：人工关闭与一次性重发

日期：2026-12-12

本轮只修改并行 Python 原型，未部署 A/B/C。

## 显式接口

```python
LocalBody.human_resolve_review(review_event_id, "close")
LocalBody.human_resolve_review(review_event_id, "reoffer", action="...", claimed_gear=None)
```

tick 不会自动调用该接口。每个 review_event_id 只能有一个 `work.review.resolved`；重复调用返回 `already_resolved`，不重复写事件。

## 关闭

追加 `work.review.resolved(status=closed)`，不创建新 offer，不修改原待办或结果。

## 重发

- 必须明确提供 action，不猜测丢失的工作内容。
- 使用确定性新 work_id：`原id:reoffer:review_event_id`，不复用旧 id，避免接收方 intake 去重阻止重发。
- 新 `work.offer` 带 `retry_of/review_event_id/human_initiated/manual_reoffer`，同时保持 `claim_only` 和 `result_is_authorization=false`。
- 新工作仍由接收方自己的服务端档位授权；human_initiated 和 claimed_gear 都不能绕过审计。
- 先写 offer、再写 resolution。offer 失败则无 resolution；resolution 失败则下次复用已存在 offer，只补 resolution。
- 一旦重发已启动，不允许再用 close 覆盖。

## R7R2：与 tick 共享的进程内互斥

`human_resolve_review` 的公开入口使用 `self.loop._tick_lock` 包住完整扫描、裁决、offer 和 resolution；实际逻辑在 `_human_resolve_review_unlocked` 中执行。该锁由 BodyLoop 按 stream root 共享，因此：

- 同 root 的不同 LocalBody 实例也互斥；
- 人工裁决与 tick 不会交错修改同一待办；
- close/close、close/reoffer、reoffer/reoffer 并发时只有一个裁决成功，另一个返回 already_resolved；
- 这仍是进程内 RLock，不是跨进程锁，外部多进程仍须单写入者／单操作者。

新增三类双线程并发测试，与原 6 项顺序测试合计 9 项。

## 边界

- `human_initiated` 是进程内角色标签，不提供 OS／密码学身份认证。
- 多个待办仍分别裁决，不实现自动批量协调。
- `work.review.resolved` 不作为 offer，不产生观察回声。
- 不实现自动重发、中心账本或全局 fence。
- 自有流删除、锚点信任根、跨进程单写者和 Windows POSIX 依赖等边界不变。

新增 `tests/test_human_review_resolution_r7.py`。
