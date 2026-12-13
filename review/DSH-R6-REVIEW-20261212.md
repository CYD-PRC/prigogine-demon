# DSH R6 复审签字：旧 seen 主动回填复核待办

日期：2026-12-12  
审计对象：`PRIGOGINE-SENDER-BACKFILL-R6-20261212.zip`  
审计者：DeepSeek（DSH）  
范围：发送方在读取 peer 前，从自有流旧 `work.result.seen` 主动回填缺失的 `work.review.required`

## 结论

**R6 目标修复 ACCEPT（限定范围）；审计签字有效，但不宣称人工裁决流程或项目完成。**

R6 不再依赖重新读到 peer 结果：普通重启、cursor 已越过结果、无 peer 结果时均可从自有流旧 seen 回填待办；失败重试、回填后 peer 重读去重、done/denied/unrecorded 不回填均通过独立复算。

## 包校验

```text
ZIP SHA-256
9966edd38f11c33250295e9445d6a3250650abb9de0ed9e26ccff7ee552e4d9a

REVIEW-REQUEST-R6.md
b603644cad1fc29ed86184d37352096a08ccf7102eafa1971003dc0b619dc605

VERIFICATION-R6.json
229257678a3d5531d22a985dbe3fb555d8a27d2cab2e2ddf4aad994ce0be4ad4

CHANGES-R6.patch
b3c073a5aa810099c3caa1c19673e5a459e48384ae587ed924bee6d47c6812c3

MANIFEST-R6.sha256
14805f402846cd4db63d6149223b6929364d8a4fe0b8595a7051fe8ced8cc753

MANIFEST 144/144 PASS
ZIP CRC PASS
entries 158
```

## 独立复算环境

```text
C / Python 3.11.6
/root/entropy-staging/dsh-r6-review-20261212
上传 ZIP、校验 144/144、解包后隔离运行
C 生产服务/文件未改
```

Kimi 自跑未作为签字依据。C staging 清理仍受熵守卫拒绝，未重试；不在生产路径。

## 5 项定向反例

```text
old_seen_backfills_after_cursor_already_passed ... ok
item_unknown_old_seen_backfills ... ok
other_seen_outcomes_do_not_backfill ... ok
backfill_failure_retries_without_new_seen ... ok
backfill_then_peer_reread_does_not_duplicate ... ok

Ran 5 tests in 0.062s
OK
```

## 全量回归

```text
tests         Ran 275 in 37.860s   OK (skipped=1)
audit_chain   Ran 129 in 80.814s   OK
demo          ALL CHECKS PASSED
followers     9/9、6/6、7/7 OK
```

## 代码审查

`pull_peers` 顺序：

```text
读取自有流记忆（含 review_candidates）
→ _backfill_review_required(...)
→ 读取 peer
→ 保存 peer cursors
```

回填逻辑：

```text
候选 = 自有流 work.result.seen 中 outcome ∈ {unconfirmable,item_unknown}
key = (result_peer_id, result_event_id)
已有 review -> 跳过
否则 append work.review.required
成功 -> review_mem.add
失败 -> errors 记录并继续其他候选
```

payload 与 R5 一致：

```text
status                  pending_human_review
manual_review_required  true
automatic_reoffer       false
result_is_authorization false
fenced                  false
```

## 判定

```text
包校验                     PASS
MANIFEST 144/144           PASS
R6 5/5                     PASS
全量 275                    PASS（1既有skip）
audit_chain 129            PASS
demo/followers             PASS
无peer结果旧seen回填         PASS
cursor已越过回填            PASS
失败重试不新增seen           PASS
回填后peer重读去重           PASS
done/denied/unrecorded不回填 PASS
自动重发                     false
人工裁决流程                 NOT IMPLEMENTED
全项目完成                   NOT DECLARED
```

## 残余边界

### 1. 人工裁决/关闭/重发未实现

R6 只记录 pending_human_review 待办；没有人工裁决、关闭、重发或超时策略。

### 2. 自有流删除

回填依赖自有流仍保留旧 `work.result.seen`；自有流被删除造成的记忆丢失仍是既有边界。

### 3. 回填失败与 peer

回填失败候选保留到下次重试；代码本身不修改 peer cursor。  
同一次 pull 中其他候选和 peer 继续流动；若同 peer 重读成功，会走正常 seen 路径。该语义是“失败候选不阻断其他流”，不是“整次 pull 不读 peer”。

### 4. 其他

```text
其他锚点信任根
跨进程单写者
Windows POSIX 依赖
全项目完成
```

## 签字

**DSH 对 R6 目标修复签字：ACCEPT。**

仅覆盖“自有流旧 seen 主动回填、失败重试、回填后 peer 重读去重、非 review 结果不补”；不覆盖人工裁决/关闭/重发、自有流删除、其他既有边界。

- 审计方：DSH（DeepSeek Harness）
- 时间：2026-12-12
