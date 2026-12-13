# DSH R3 复审签字：Prigogine event_id 空洞检测

日期：2026-12-12  
审计对象：`PRIGOGINE-RECOVERY-R3-20261211.zip`  
审计者：DeepSeek（DSH）  
范围：R2 独立反例——可见 event_id 中间缺失导致恢复扫描接受不完整历史

## 结论

**R3 目标修复 ACCEPT；审计签字有效，但不宣称全链完整性已完成。**

R3 在恢复扫描中增加了可见 event_id 连续性检查，独立 event_id=3 删除探针现在 fail-closed，恢复 skipped、不写结果、不第二次决定，修复后只补真实结局。

## 包校验

```text
ZIP SHA-256
778eeda566eb49b9b38eb11cdc2346127a2aa2137bd711c25865bafca247c17e

REVIEW-REQUEST-R3.md
ea7d78a27db2c680dd85686f38479fce92250d3a46369426ed086542de590f1d

VERIFICATION-R3.json
c1606bb3fae3d633e6187f441842a893e8aa308e4420014aae4ea87422cc035e

CHANGES-R3.patch
64f2dcf63d11d1612bfc7a5e6fed883c2afe419b56b9d4c3fc67b88adde53de5

MANIFEST-R3.sha256
6bf20f1158cb34edeccab2ae6ca2c5ab2f21a3a24bd50c0a22b65e634df2c747

MANIFEST 138/138 PASS
ZIP CRC PASS
entries 153
```

## 独立复算环境

```text
C / Python 3.11.6
/root/entropy-staging/dsh-r3-review-20261211
上传 ZIP、校验 138/138、解包后隔离运行
C 生产服务/文件未改
```

Kimi 自跑未作为签字依据。C 隔离 staging 清理命令仍受熵守卫拒绝，未重试；不在生产路径。

## 3 项定向反例

```text
test_contiguous_chain_still_result_only ... ok
test_direct_middle_gap_raises ... ok
test_recovery_middle_gap_skips_then_recovers ... ok

Ran 3 tests in 0.380s
OK
```

验证：

```text
直接删除 event_id=3 -> AuditBaseUnreadable("audit event_id gap: missing 3")
恢复遇 gap -> skipped，不写 result，不新增决定
修复事件 -> result_only，只补真实结局
连续链 -> 正常 result_only
```

## 独立缺口探针

复用 R2 的小链测试，独立删除 `event_id=3`：

```text
error = AuditBaseUnreadable: audit event_id gap: missing 3
events_seen = 19
removed_event_id = 3
```

与 R2 的 `error=null, events_seen=19` 对照，R3 已把该反例转为 fail-closed。

## 全量回归

```text
tests         Ran 259 in 37.653s   OK (skipped=1)
audit_chain   Ran 129 in 79.871s   OK
demo          ALL CHECKS PASSED
followers     9/9、6/6、7/7 OK
```

R1、R2 旧恢复测试均在 259 全量内通过。

## 45 万事件独立性能

复用 R2 的 45 万链，RLIMIT_AS 512 MiB：

```text
events             450,000
last_event_id      450,000
elapsed_s          11.963923
max_rss_kib        189,848
rlimit_as_mib      512
base_bytes         132,506,459
segment_bytes      66,214,276
source_unchanged   true
checkpoint_created false
```

与 R2/R3 报告同量级；未宣称常数内存或无性能开销。

## 代码审查

唯一生产改动：

```python
ordered_ids = sorted(records)
for previous_id, current_id in zip(ordered_ids, ordered_ids[1:]):
    if current_id != previous_id + 1:
        raise AuditBaseUnreadable(
            f"audit event_id gap: missing {previous_id + 1}"
        )
```

边界：

```text
可见范围 = 当前 records 的最小/最大 event_id
checkpoint 从非 1 起始不被误报为中间空洞
不强制可见范围从 1 开始
尾部删除不产生中间 gap，仍需 anchor
可见范围之外的缺失仍需 anchor
```

## 残余缺口（不包装为通过）

### 1. 尾部/可见范围外缺失

删除尾事件不会改变可见事件 id 的相邻连续性；本检查无法发现。  
可见范围之外的缺失同样需要独立可信锚点。

### 2. 自洽替换链

R3 未引入锚点；格式正确且自洽的替换链仍可能不可区分。

### 3. 其他边界

```text
base/stream 删除的其他记忆丢失
发送方 unconfirmable/item_unknown 后续策略
跨进程单写者
Windows POSIX 依赖
全项目完成
```

## 判定

```text
包校验                     PASS
MANIFEST 138/138           PASS
R3 3/3                     PASS
全量 259/259               PASS（1既有skip）
audit_chain 129            PASS
demo/followers             PASS
45万性能                   PASS
event_id=3 gap 探针        PASS（fail-closed）
中间 gap 恢复跳过/修复      PASS
尾部/范围外缺失             NOT COVERED
自洽替换链                 NOT COVERED
全项目完成                  NOT DECLARED
```

## 签字

**DSH 对 R3 目标修复签字：ACCEPT。**

签字只覆盖可见中间 event_id 连续性；不覆盖尾部/范围外缺失、自洽替换链、其他删除记忆丢失、跨进程、发送方策略和 Windows POSIX 依赖。

- 审计方：DSH（DeepSeek Harness）
- 时间：2026-12-12
