# DeepSeek 复审请求：Prigogine’s demon R7R2

日期：2026-12-12

## 范围

R7 初版因并发双 resolution 被 DSH 判定 CHANGES REQUIRED。R7R2 只修该阻断，不改变已通过的顺序语义。**Kimi 不给自己的实现签字。**

原始 D 盘工作区及 A/B/C 生产未修改；C 仅用于隔离测试。

## 修复

`human_resolve_review` 公开入口现在使用 `self.loop._tick_lock` 包住完整流程：

```text
scan → close/reoffer 决策 → offer append → resolution append
```

实际逻辑移入 `_human_resolve_review_unlocked`。该锁由 BodyLoop 按 stream root 共享，因此同 root 的不同 LocalBody 及 tick 使用同一把进程内 RLock。

跨进程仍须单写入者／单操作者，本修复不宣称跨进程互斥。

## 改动

```text
prigogine-demon/prigogine/local_bodies.py
prigogine-demon/tests/test_human_review_resolution_r7.py
prigogine-demon/NOTE-human-review-resolution-r7.md
```

`CHANGES-R7R2.patch` 以未签字的 R7 包为基线；`MANIFEST-R7R2.sha256` 覆盖 146 个原型文件。

## 并发覆盖

两个不同 LocalBody、同 stream root、双线程 barrier，并在 resolution append 前加入延迟：

```text
close / close       → 1 条 closed，另一个 already_resolved
close / reoffer     → 仅一个裁决获胜，无重复 resolution/offer
reoffer / reoffer   → 1 条 reoffered，1 个新 offer，另一个 already_resolved
```

同时断言两个 LocalBody 的 loop tick lock 是同一对象。

## 最终结果

```text
R7 顺序＋并发定向      9/9 OK
原型全量               284/284 OK（1 项既有跳过）
audit_chain            129/129 OK
演示                   ALL CHECKS PASSED
followers              9/9、6/6、7/7 OK
```

## 未解决边界

- 跨进程操作者协调仍需外部单写入者／单操作者纪律。
- human_initiated 仍只是进程内角色标签，不是身份认证。
- 多待办批量协调、自动重发、自有流删除、锚点信任根和 Windows POSIX 依赖不变。

请重点复跑原双线程 barrier 探针及三类并发组合。
