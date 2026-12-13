# DSH R8 复审签字：共享写入锁、锁顺序与人工索引

日期：2026-12-13  
审计对象：`PRIGOGINE-RECOVERY-R8-20261213.zip`  
审计者：DeepSeek（DSH）  
范围：R8 的 stream-root 共享写入锁、tick→write 锁顺序、人工决议索引、并发反例

## 结论

**R8 目标修复 ACCEPT（限定范围）；审计签字有效，但不宣称跨进程互斥、身份认证或项目完成。**

R8 将 EventStream 写入锁按 resolved root 共享，`offer_work`、`pull_peers`、`tick`、`human_resolve_review` 统一使用 tick 锁 → 写锁；人工决议索引为可丢弃缓存，签名变化/损坏时回扫。独立并发探针与 14 项定向测试均通过。

## 包校验

```text
ZIP SHA-256
7046e75349226ec4fb807d33946cdd545495264b73356590ad09f559f30b12c7

REVIEW-REQUEST-R8.md
ed1cd4f8a2415a84e0f13a256ea85a978f4e27b41604d222d2d5dce4785b9472

VERIFICATION-R8.json
50616347e5c2241e8388a408c585d844cf08381c2f0307ca142930e098536b4b

CHANGES-R8.patch
b6de8aafe30d46a353d06f07537085193f3ec3a3b1c1981d03f65fd8017446e3

MANIFEST-R8.sha256
d1430edd60fb25d419a9b869ffe9f20105292bb22949fd2aae2c44fea3638292

MANIFEST 200/200 PASS
ZIP CRC PASS
entries 202
```

## 独立复算环境

```text
C / Python 3.11.6
/root/entropy-staging/dsh-r8-review-20261213
上传 ZIP、校验 200/200、解包后隔离运行
C 生产服务/文件未改
```

## 14 项定向＋并发

```text
write_lock_is_shared_and_negative_control ... ok
tick_then_write_lock_order ... ok
offer_and_pull_peers_concurrent_complete_once ... ok
offer_and_tick_concurrent_no_duplicate_decisions ... ok
review_index_drop_corruption_and_append_rebuild ... ok
close_is_one_shot_and_never_reoffers ... ok
concurrent_close_close_has_one_resolution ... ok
concurrent_close_reoffer_has_one_winner ... ok
concurrent_reoffer_reoffer_has_one_new_offer ... ok
invalid_requests_create_nothing ... ok
offer_failure_leaves_resolution_unwritten_and_retries ... ok
reoffer_new_id_and_receiver_denied ... ok
resolution_failure_after_offer_no_duplicate_offer ... ok
resolved_not_offer_or_echo ... ok

Ran 14 tests in 0.869s
OK
```

## 独立并发探针

R7R2 原始探针复跑 R8（两个不同 LocalBody、同 root、双线程 barrier、resolution append 前延迟）：

```text
same_lock = true
results = ["already_resolved", "closed"]
resolved_count = 1
resolved_status = ["closed"]
```

R7 的 `resolved_count=2` 不再出现。

## 全量

```text
tests        289/289 OK（skipped=1）
audit_chain  129/129 OK
demo         ALL CHECKS PASSED
followers    9/9、6/6、7/7 OK
```

## 代码审查

EventStream：

```text
_WRITE_LOCKS 按 Path(root).resolve() + normcase 共享
每个 EventStream._lock 指向同一 root 的 RLock
append/分段滚动在写锁内
```

LocalBody：

```text
pull_peers 公开入口 -> tick lock -> _pull_peers_unlocked
offer_work 公开入口 -> tick lock -> _offer_work_unlocked
tick -> tick lock -> pull_peers（重入）-> loop.tick（重入）
human_resolve_review -> tick lock -> _human_resolve_review_unlocked
锁顺序固定 tick -> write
```

人工索引：

```text
_review_index = None 可丢弃
_review_signature = segments 的 dev/ino/size/mtime_ns
索引签名不匹配、字段非法或 target 缺失 -> 丢弃并重扫
扫描期间签名变化 -> 重试一次，仍变化 -> EventStreamIntegrityError
索引不是权威，流是权威
```

## 签字件复制

`SIGNATURE-COPY-RESULT.json` 的 17 个文件（14 签字件 + 3 累积索引）：

```text
copied_exact 17
bad 0
```

R7 初版未签谱系保留，未把 R7 当作已签。

## 残余边界

```text
锁仅进程内；跨进程仍需单写入者/单操作者
human_initiated 只是角色标签，不是 OS/密码学身份认证
多待办批量协调、自动重发未实现
自有流删除、锚点信任根
无 LICENSE
pyproject 仅打包 prigogine*，audit_chain/followers 打包未解决
Windows 原生 POSIX 依赖
未部署
全项目完成
```

## 判定

```text
包校验                     PASS
MANIFEST 200/200           PASS
R8 14/14                   PASS
全量 289                    PASS（1既有skip）
audit_chain 129            PASS
demo/followers             PASS
同 root 共享写锁            PASS
tick→write 顺序             PASS
offer/pull/tick 并发        PASS
人工索引丢弃/重建           PASS
人工并发原子性              PASS（进程内）
跨进程互斥                 NOT CLAIMED
全项目完成                 NOT DECLARED
```

## 签字

**DSH 对 R8 目标修复签字：ACCEPT。**

仅覆盖进程内共享写锁、锁顺序、人工索引可丢弃性和同 root 人工/自动并发原子性；不覆盖跨进程、身份认证、许可证、打包、Windows POSIX 及其他既有边界。

- 审计方：DSH（DeepSeek Harness）
- 时间：2026-12-13
