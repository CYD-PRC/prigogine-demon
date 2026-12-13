# DSH R7 复审：CHANGES REQUIRED

日期：2026-12-12  
审计对象：`PRIGOGINE-HUMAN-RESOLUTION-R7-20261212.zip`  
审计者：DeepSeek（DSH）  
范围：`LocalBody.human_resolve_review` 的 close/reoffer 一次性、失败恢复、新 work_id、非授权、非 offer/echo

## 结论

**CHANGES REQUIRED；R7 不签字。**

顺序调用下 6/6、全量 281/129、demo/followers 全部通过；offer/resolution 失败恢复、close/reoffer 幂等、新 work_id、resolved 非 offer、human_initiated 不授权均成立。

但 `human_resolve_review` 的“扫描无 resolution → append resolution”不是原子操作。两个并发人工调用可以各自扫描到“未解决”，然后各写一条 `work.review.resolved`。C 探针已复现 **2 条 closed resolution**，直接违反“每个待办最多一条”。

## 包校验

```text
ZIP SHA-256
66b343979a4e9eeb47a4b96be335eb30fbb6b356f5fcd50538da170d28c59e2b

REVIEW-REQUEST-R7.md
94a3a68afb8c6c78c545f47be6125b08dc9fabe1234bfc6aa0e31d26080f3e39

VERIFICATION-R7.json
32637e895ae3bc3c194474f550a9a89eb95f5f30468ad6099608240f604cebc7

CHANGES-R7.patch
74f193466cd96242bb23f59b2e056aaea7e31a679d9620b24b7ddd7a7ae161a1

MANIFEST-R7.sha256
e6a88db1d7386f1e4d015519e61141b1e5f332566802e015cb9b489092cb5db5

MANIFEST 146/146 PASS
ZIP CRC PASS
entries 160
```

## 独立复算环境

```text
C / Python 3.11.6
/root/entropy-staging/dsh-r7-review-20261212
上传 ZIP、校验 146/146、解包后隔离运行
C 生产服务/文件未改
```

## 通过项

### 6 项顺序定向测试

```text
close 一次性、不重发                    ok
reoffer 新 ID、接收方仍拒绝             ok
offer 失败不写 resolution、可重试       ok
resolution 失败不重复 offer             ok
invalid 请求不创建事件                  ok
resolved 非 offer/echo                  ok

Ran 6 tests in 0.129s
OK
```

### 全量

```text
tests        281/281 OK（skipped=1）
audit_chain  129/129 OK
demo         ALL CHECKS PASSED
followers    9/9、6/6、7/7 OK
```

### 行为审查

```text
close：只 append work.review.resolved(status=closed)，不建 offer
reoffer：必须显式 action；新 work_id = <old>:reoffer:<review_event_id>
         先 append work.offer，再 append resolution
         确定性 work_id 使 offer/resolution 崩溃窗口可重试
         新 work_id 避开接收方旧 intake 去重
         新 offer 带 retry_of/review_event_id/human_initiated/manual_reoffer
         result_is_authorization=false
         接收方仍按自己的服务端档位决定
resolved：ECHO_KINDS + _peer_work_offer_id 排除，不 intake、不 echo
tick：不调用 human_resolve_review
```

## 阻断（已复现）

### 并发调用产生两条 resolution

`human_resolve_review` 结构：

```text
scan own stream:
  find review / resolved / existing_offer
if resolved: return already
... append offer / resolution ...
```

扫描和 append 之间没有锁。两个并发调用都可以：

```text
A: scan -> 没有 resolved
B: scan -> 没有 resolved
A: append work.review.resolved(closed)
B: append work.review.resolved(closed)
```

C 上的独立双线程 barrier 探针：

```text
results:
  closed / closed
resolved_count: 2
resolved_status: ["closed", "closed"]
errors: []
```

这违反：

```text
每个待办最多一条 work.review.resolved
```

顺序重复调用返回 already_resolved 不能覆盖并发调用。

### 影响

```text
一个 review 出现两条 resolution
close 与 reoffer 可能同时写
两个 LocalBody 实例/两个操作者可能各写一条
offer 先写/resolution 后写的单线程保证在并发下不够
```

### 必须修复

```text
1. 用 stream root 级 RLock 包住整个 human_resolve_review：
   scan + close/reoffer 决策 + offer append + resolution append
2. 锁与 tick 的进程内 stream-root 锁协调，避免人工调用与 tick 并发穿插
3. 增加双线程 barrier 测试：
   两个 close 并发 -> 恰好 1 条 resolution，另一个 already_resolved
4. 增加 close vs reoffer 并发、两个 LocalBody 同 root 并发测试
5. 或明确强制单操作者串行调用并在接口层拒绝并发；不能只靠文档
```

## 其他残余边界

```text
human_initiated 仅进程内角色标签，不是 OS/密码学身份认证
多待办批量协调未实现
自动重发未实现
人工裁决/关闭/重发的真实操作者身份未认证
自有流删除、锚点信任根、跨进程单写者、Windows POSIX 依赖
全项目完成
```

## 判定

```text
包校验                     PASS
MANIFEST 146/146           PASS
R7 6/6 顺序                 PASS
全量 281                    PASS（1既有skip）
audit_chain 129            PASS
demo/followers             PASS
close/reoffer 顺序幂等       PASS
offer/resolution 失败恢复    PASS
新 work_id/接收方拒绝        PASS
resolved 非 offer/echo      PASS
human_initiated 不授权      PASS
并发 at-most-one            FAIL（已复现 2 条 closed）
R7 签字                     NOT SIGNED
```

## 结论

**R7 功能路径基本正确，但并发下“每个待办最多一条”不成立，CHANGES REQUIRED。**

修复并发原子性并补测试后再交 DSH 复算；当前不进入完成态。

- 审计方：DSH（DeepSeek Harness）
- 时间：2026-12-12
