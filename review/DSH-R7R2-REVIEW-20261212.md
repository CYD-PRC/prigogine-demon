# DSH R7R2 复审签字：并发人工裁决原子性

日期：2026-12-12  
审计对象：`PRIGOGINE-HUMAN-RESOLUTION-R7R2-20261212.zip`  
审计者：DeepSeek（DSH）  
范围：用 stream-root 级进程内 RLock 串行化 `human_resolve_review` 全流程，修复 R7 并发双 resolution

## 结论

**R7R2 目标修复 ACCEPT（限定范围）；审计签字有效，但不宣称跨进程互斥或项目完成。**

R7R2 将扫描、close/reoffer 决策、offer append、resolution append 全部置于 `self.loop._tick_lock` 下；同 root 不同 LocalBody 共享同一把锁，并与 tick 互斥。独立双线程 barrier 探针不再产生两条 resolution。

## 包校验

```text
ZIP SHA-256
fc4009c72472511de2d681784ea92f5eea114e3437af1138f3819f4971acc8d5

REVIEW-REQUEST-R7R2.md
d9032f2cf646e24cda2c45fd007661619dec6e231467aa374900efcbb8c6caca

VERIFICATION-R7R2.json
02b8027d944aaeefbb9976fc6053c7a4e2c9e06e49180a5fd8ee4e66a5b5b84f

CHANGES-R7R2.patch
9b60b37f095121f41f0b11b56311462bcc212cf998d20de86b822ae31b5618a3

MANIFEST-R7R2.sha256
8cdff73a22091577ef0777eea5d211512c9ce9d0905f36dc2dc20ec3e7a0f2ec

MANIFEST 146/146 PASS
ZIP CRC PASS
entries 160
```

## 独立复算环境

```text
C / Python 3.11.6
/root/entropy-staging/dsh-r7r2-review-20261212
上传 ZIP、校验 146/146、解包后隔离运行
C 生产服务/文件未改
```

## 9 项定向/并发测试

```text
close one-shot                          ok
concurrent close/close                  ok
concurrent close/reoffer                ok
concurrent reoffer/reoffer              ok
invalid requests                        ok
offer failure retry                     ok
reoffer new id/denied receiver          ok
resolution failure no duplicate offer   ok
resolved not offer/echo                 ok

Ran 9 tests in 0.510s
OK
```

## 独立并发探针

两个不同 `LocalBody`、同 stream root、双线程 barrier，resolution append 前延迟：

```text
same_lock = true
results = ["already_resolved", "closed"]
resolved_count = 1
resolved_status = ["closed"]
```

R7 原来的 `resolved_count=2` 已消失。

## 全量

```text
tests        284/284 OK（skipped=1）
audit_chain  129/129 OK
demo         ALL CHECKS PASSED
followers    9/9、6/6、7/7 OK
```

## 代码审查

公开入口：

```python
with self.loop._tick_lock:
    return self._human_resolve_review_unlocked(...)
```

锁：

```text
BodyLoop._tick_lock
按 stream root 由 _tick_lock_for() 共享
同 root 不同 LocalBody 使用同一 RLock
tick 与 human_resolve_review 互斥
```

覆盖：

```text
scan own stream
close/reoffer 决策
offer append
resolution append
```

未覆盖：

```text
跨进程锁
跨进程操作者协调
```

这些与 R7R2 声明一致，不把进程内锁冒充跨进程互斥。

## 残余边界

```text
跨进程操作者协调 / 单写入者纪律
human_initiated 仅进程内角色标签，不是 OS/密码学身份认证
多待办批量协调
自动重发
自有流删除、锚点信任根、Windows POSIX 依赖
全项目完成
```

## 判定

```text
包校验                     PASS
MANIFEST 146/146           PASS
R7R2 9/9                   PASS
全量 284                    PASS（1既有skip）
audit_chain 129            PASS
demo/followers             PASS
同 root 不同 LocalBody 锁    PASS
close/close                PASS（1条）
close/reoffer              PASS（一个裁决）
reoffer/reoffer            PASS（1条/1个新offer）
R7 并发 blocker            FIXED
跨进程互斥                 NOT CLAIMED
全项目完成                 NOT DECLARED
```

## 签字

**DSH 对 R7R2 并发修复签字：ACCEPT。**

只覆盖进程内、同 stream root 的人工裁决原子性；不覆盖跨进程、身份认证、批量协调、自动重发及其他既有边界。

- 审计方：DSH（DeepSeek Harness）
- 时间：2026-12-12
