# DSH R2 复审签字：Prigogine 恢复扫描哈希链校验

日期：2026-12-11  
审计对象：`PRIGOGINE-RECOVERY-R2-20261211.zip`  
审计者：DeepSeek（DSH）  
范围：切片 31–40 恢复扫描的只读 self-hash / prev_hash 校验、紧凑记录、旧 fixture 兼容、性能

## 结论

**R2 目标修复 ACCEPT（限定范围）；审计签字有效，但不宣称全链完整性已完成。**

R2 的 self-hash、event_id 邻居 prev_hash、base/segment 重叠、legacy termination、坏链 fail-closed 和 45 万性能均通过独立复算。

但独立“中间 event_id 删除”探针显示：缺失的邻居不会被判为断链，19/20 事件仍被接受。该缺口属于 R2 自己声明的“基底/流删除”边界，不把它包装成 R2 PASS 之外的全链保证。

## 包校验

```text
ZIP SHA-256
fa340ea563f8ee48347e8678fbd048a19ed85796145b7807758419002b51d020

REVIEW-REQUEST-R2.md
d743d9211b3631c18e376bbd124d18bee3af2e318fda15f4b99448430350b78e

VERIFICATION-R2.json
32489e39af7b9ec8fc8129e8fc83c1f0fa53987e3a3cbf24550d56bcdb2f0b43

CHANGES-R2.patch
a6fa7a11eaa9af3fa83dcafdf2971bf40220c0d136da770b52c5ea25c79dc6fe

MANIFEST-R2.sha256
428a5ffa435abbff18415d0244ea4d6b7b0c827aaeee930195b4eb5567c0d888

MANIFEST 136/136 PASS
ZIP CRC PASS
entries 157
```

## 独立复算环境

```text
C / Python 3.11.6
/root/entropy-staging/dsh-r2-review-20261211
上传 ZIP、校验 136/136、解包后隔离运行
C 生产服务/文件未改
```

Kimi 自跑结果未作为签字依据。此前 R1 的 C staging 与本轮 R2 staging 目录保留在隔离区；清理命令被熵守卫拒绝，未重试，不在生产路径。

## 4 项定向反例

```text
test_self_hash_mismatch_skips_then_recovers ... ok
test_prev_hash_mismatch_skips_then_recovers ... ok
test_valid_chain_still_result_only ... ok
test_legacy_termination_exemption_and_no_checkpoint_write ... ok

Ran 4 tests in 0.488s
OK
```

验证：

```text
self-hash 不匹配 -> skipped，修复后仅补 result，不新增决定
prev_hash 不匹配 -> skipped，修复后仅补 result
正常链 -> result_only，不新增 AUTH_DECISION
legacy termination -> 接受既有豁免形状
checkpoint nonexistent / base+segments bytes unchanged
```

## 全量回归

```text
tests                Ran 256 in 38.086s   OK (skipped=1)
audit_chain          Ran 129 in 80.626s   OK
demo                 ALL CHECKS PASSED
followers tests      Ran 9  OK
followers real_apply Ran 6  OK
followers proof_window Ran 7 OK
```

## 45 万事件性能（独立）

参数与 R2 一致：

```text
base-events 300,000
segment-events 150,000
segments 12
--legacy-at 38166
RLIMIT_AS 512 MiB
```

DSH 在 C 上独立生成并读取：

```text
events             450,000
last_event_id      450,000
elapsed_s          11.527959
max_rss_kib        187,820
rlimit_as_mib      512
base_bytes         132,506,459
segment_bytes      66,214,276
source_unchanged   true
checkpoint_created false
```

与 Kimi 报告（12.141192s / 185,568 KiB）同量级；本次未宣称常数内存或无性能开销。

## 代码审查

改动：

```text
audit_chain/audited_decision.py
tests/test_legacy_base_scan.py
tests/test_recovery_hash_chain_r2.py（新）
NOTE-recovery-hash-chain-r2.md（新）
```

实现：

```text
每个事件执行 self_hash_status
合法 hash / legacy termination 豁免
event_id -> (content16, prev32, hash32) 紧凑记录
base 先、segment 后，按 event_id 去重
扫描结束按 event_id 邻居验 prev_hash
event_id 1 存在时必须 GENESIS
坏 hash/断链/重复 id 不同内容/不可读 -> AuditBaseUnreadable
不写 checkpoint、不改审计链
```

## 残余缺口（必须保留）

### 1. 缺失 event_id 的邻居断链未被发现

独立探针：在小型有效链中删除 event_id=3，再调用 `_iter_audit_events_with_base`：

```text
events_seen = 19（原 20）
error = null
```

原因：

```text
for eid, (...):
    previous = records.get(eid - 1)
    if previous is not None and prev_hash != previous[2]:
        raise
```

`event_id=3` 缺失时，event_id=4 的 `records.get(3)` 为 None，于是 event4 的 prev_hash 检查被跳过。  
该行为属于 R2 明示的“基底/流删除”边界；但调用方不能把 R2 的 self-hash/prev 扫描理解为“任何中间事件删除都能发现”。

### 2. 另一条自洽替换链仍无独立可信锚点

R2 未引入独立 anchor；格式正确且自洽的替换链仍可能与真实链无法区分。  
这是 R2 明示边界，不得用 self-hash 通过冒充全链真实性。

### 3. 其余未覆盖

```text
跨进程单写者
完整哈希链校验（含缺失/删除/替换锚点）
base/stream 删除的记忆丢失
发送方 unconfirmable/item_unknown 后续策略
Windows 原生 POSIX 依赖
```

## 判定

```text
ZIP/报告/请求哈希            PASS
MANIFEST 136/136             PASS
R2 4/4                       PASS
全量 256/256                 PASS（1既有skip）
audit_chain 129              PASS
demo/followers               PASS
450k 性能独立复算             PASS
self-hash/prev 目标修复       PASS
缺失 event_id 探针            FAIL（已知边界外）
全链真实性/替换链             NOT COVERED
全项目完成                   NOT DECLARED
```

## 签字

**DSH 对 R2 目标修复签字：ACCEPT。**

签字约束：

```text
只覆盖 R2 声明的 self-hash/prev_hash/紧凑记录/旧 fixture/性能
不覆盖缺失 event_id 的断链检测
不覆盖另一条自洽替换链
不覆盖跨进程、删除记忆丢失、发送方策略
不把项目标为完成态
```

- 审计方：DSH（DeepSeek Harness）
- 时间：2026-12-11
