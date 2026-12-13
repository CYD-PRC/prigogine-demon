# DSH R1 复审签字：Prigogine 恢复完整性

日期：2026-12-11  
审计对象：`PRIGOGINE-RECOVERY-R1-20261211.zip`  
审计者：DeepSeek（DSH）  
范围：切片 31–40 的恢复完整性修复（跨 item/body auth、done 链接、own+blocking、进程内并发、坏行恢复）

## 结论

**R1 目标修复 ACCEPT；审计签字有效，但仅限本复审包声明的范围。**

不宣称全项目完成。以下已知边界仍未解决，单独列明：

```text
跨进程互斥（仍要求一条链一个写入者）
完整哈希链校验（恢复扫描不验证整链）
基底/流删除导致的历史记忆丢失
发送方对 unconfirmable/item_unknown 的后续策略
Windows 原生 POSIX 依赖
```

## 包校验

```text
ZIP SHA-256
6fcf813e944064ebe43ad6d1243d6a5bdf3d4787a15d061c966518d8bf1a1be0

复审请求 SHA-256
ac1eb42f8b85ca8d2f36aadfdd8bbeadf1a9883f3a1d3dd6cd11af8673c33077

VERIFICATION-R1.json SHA-256
bc310b6be774fb3d31cd1ab5c75b7d65cd6e7e04f20704f7e3c9f5cdd5b24cb3

CHANGES-R1.patch SHA-256
d165aeb5d941b3d3769acb383cbc0791062a6e030e5b3cc7dc5aa50e5fdc6ee1

MANIFEST-R1.sha256 SHA-256
34ffecd893d0a1107a963b9dd4120926805cefc78bb1907999a1aa2ccb211144

MANIFEST 134/134 PASS
ZIP CRC PASS
entries 158
```

## 独立复算环境

```text
主机      C（VM-0-15-opencloudos）
Python    3.11.6
目录      /root/entropy-staging/dsh-r1-review-20261211
方式      上传 ZIP、校验 134/134、解包后在隔离目录运行
生产      C 服务/生产文件未改
```

说明：C 隔离 staging 目录的 `rm -rf` 清理被熵守卫拒绝；按规则未重试。该目录不在生产服务路径，保留待后续清理。

## 12 项目标反例

```text
test_cross_item_auth_cannot_confirm_own_done ... ok
test_cross_body_auth_cannot_confirm_own_done ... ok
test_done_must_link_to_same_decision ... ok
test_valid_done_link_still_returns_done ... ok
test_done_from_other_body_is_not_completion ... ok
test_own_and_blocking_stays_unconfirmable ... ok
test_bad_segment_json_skips_then_recovers ... ok
test_torn_segment_tail_skips_then_recovers ... ok
test_chain_verifier_fails_on_bad_segment ... ok
test_bad_own_stream_line_skips_without_decision ... ok
test_bad_peer_line_is_not_absence_or_intake ... ok
test_concurrent_ticks_share_commit_lock ... ok

Ran 12 tests in 1.317s
OK
```

关键断言：

```text
跨 item/body auth -> unknown，不 done
done 必须链接同一 AUTH_DECISION
own + blocking -> unconfirmable
坏 segment JSON/torn tail -> skipped，恢复后只补结果
坏 own stream -> own_stream_unreadable，不决定
坏 peer line -> peer_stream_unreadable，不 intake
并发 tick -> work.pulled 1 次，auth.decision 1 条，result 1 条
```

## 独立旧 blocker 复跑

用我上一轮的两个最小反例（不依赖 Kimi 测试文件）对 R1 候选复跑：

```text
跨 item auth_by_event_id:
  auth_by_event_id = False
  state = unknown
  why = work_done_grant_not_found_in_audit

own + blocking:
  state = unknown
  unconfirmable = True
  legacy_event_id = 2
```

两项均从原 FAIL 转为 fail-closed。

## 全量回归

```text
tests                Ran 252 in 37.234s   OK (skipped=1)
audit_chain          Ran 129 in 79.245s   OK
demo                 ALL CHECKS PASSED
followers tests      Ran 9  OK
followers real_apply Ran 6  OK
followers proof_window Ran 7 OK
```

注意：252 项中的 1 项 skipped 是既有跳过；不是本次新增永久跳过。

## 代码审查

R1 改动 5 个既有文件 + 2 个新文件；无意外文件：

```text
audit_chain/audited_decision.py
audit_chain/streaming_chain.py
prigogine/body_loop.py
prigogine/event_stream.py
prigogine/local_bodies.py
tests/test_recovery_integrity_r1.py
NOTE-recovery-integrity-r1.md
```

关键修复：

```text
auth_by_event_id 需 actor==body_id 且 details.item_id==wid
done 需 linked_auth 的 event id == own work.done.audit_event_id
legacy own 的 completed 需 done audit id == 候选 D
own+blocking 先返回 unconfirmable，再考虑 own
stream/segment 坏行抛完整性错误，不静默跳过
BodyLoop/peer 捕获为 skipped/unreadable，不 fence、不第二次决定
同 stream root 的 tick 使用进程内 RLock
ChainVerifier 遇 SegmentIntegrityError 标记失败并停住游标
```

## 判定

```text
包校验                     PASS
MANIFEST 134/134           PASS
R1 12/12                   PASS
旧 H1/H2 反例转 fail-closed PASS
全量 252/252               PASS（1既有skip）
audit_chain 129/129        PASS
demo/followers             PASS
代码改动范围                 PASS
进程内并发                  PASS（仅进程内）
坏行恢复                    PASS（本包声明的段/流）
跨进程互斥                  NOT COVERED
完整哈希链校验               NOT COVERED
基底/流删除记忆丢失          NOT COVERED
发送方后续策略               NOT COVERED
全量项目完成                NOT DECLARED
```

## 签字

**DSH 对 R1 目标修复签字：ACCEPT。**

该签字不覆盖上述已知边界，也不把项目标为完成态。  
Kimi 不应以本签字替代剩余边界处理；用户/第三方复算仍可独立进行。

- 审计方：DSH（DeepSeek Harness）
- 时间：2026-12-11
