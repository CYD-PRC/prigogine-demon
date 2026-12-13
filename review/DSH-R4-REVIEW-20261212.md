# DSH R4 复审签字：Prigogine checkpoint 尾部锚点

日期：2026-12-12  
审计对象：`PRIGOGINE-RECOVERY-R4-20261212.zip`  
审计者：DeepSeek（DSH）  
范围：现有 appender checkpoint 作为可选只读锚点，检查尾部删除、计数不符、尾哈希不符、自洽替换链、无锚分支

## 结论

**R4 目标修复 ACCEPT（限定范围）；审计签字有效，但不宣称独立密码学信任根或项目完成。**

R4 在 `appender.ckpt` 存在时核对 `verified_ok/total_verified/prev_hash`，独立尾删、自洽替换链、无锚分支、恢复跳过/修复和带锚 45 万性能均通过。

## 包校验

```text
ZIP SHA-256
482b47633d57d53e4aa0369c593dd56a2fccd88b2076d3f59db2daa978a53dbe

REVIEW-REQUEST-R4.md
efa12035d575dbe2979621373a326f0430046938d95f827ac3f8cb5310b6b50c

VERIFICATION-R4.json
609425cab48dd50368628c97637bb7d36ed39cd50ad8755e3cc74b0d57c3bc43

CHANGES-R4.patch
8797511abad29fc9c9534251a88012ca5075425db9bb54dedf31ae1a4297c2aa

MANIFEST-R4.sha256
2de37b83f90972740a7da15647be7c3267386a9aa4eabc43cc6f47c405483d98

MANIFEST 140/140 PASS
ZIP CRC PASS
entries 157
```

## 独立复算环境

```text
C / Python 3.11.6
/root/entropy-staging/dsh-r4-review-20261212
上传 ZIP、校验 140/140、解包后隔离运行
C 生产服务/文件未改
```

Kimi 自跑未作为签字依据。C staging 目录清理仍受熵守卫拒绝，未重试；不在生产路径。

## 4 项定向反例

```text
test_tail_delete_with_anchor_raises ... ok
test_self_consistent_replacement_with_old_anchor_raises ... ok
test_missing_anchor_keeps_existing_valid_scan ... ok
test_recovery_tail_delete_skips_then_recovers ... ok

Ran 4 tests in 0.354s
OK
```

验证：

```text
尾删 + anchor -> fail-closed，anchor 字节不变
自洽替换链 + 旧 anchor -> fail-closed
无 anchor -> 保留 R3 扫描（20 事件）
恢复尾删 -> skipped，不写结果；修复后 result_only，仅补真实结局
```

## 全量回归

```text
tests         Ran 263 in 38.512s   OK (skipped=1)
audit_chain   Ran 129 in 80.690s   OK
demo          ALL CHECKS PASSED
followers     9/9、6/6、7/7 OK
```

R1/R2/R3 旧恢复测试均包含在 263 全量内。

## 带锚 45 万事件独立性能

在 C 上为 R2 的 45 万链生成真实 `ck.json`，再用 R4 扫描：

```text
events             450,000
last_event_id      450,000
elapsed_s          12.497213
max_rss_kib        189,000
RLIMIT_AS          512 MiB
base_bytes         132,506,459
segment_bytes      66,214,276
source_unchanged   true
anchor_present     true
anchor_unchanged   true
```

## 代码审查

唯一生产改动：

```python
anchor_path = getattr(appender, "ckpt", None)
...
if anchor.verified_ok is not True: fail
if anchor.total_verified != event_count: fail
actual_tail = records[max_id].declared_hash
if actual_tail != anchor.prev_hash: fail
```

无 checkpoint：

```python
except FileNotFoundError:
    return  # R3 behavior, no tail guarantee
```

其他：

```text
checkpoint 只读打开，不写 checkpoint
不修改 base/segments
anchor 损坏/不可读/verified_ok false 一律 fail-closed
```

## 残余缺口（必须保留）

### 1. checkpoint 不是独立密码学信任根

攻击者若同时替换链与 checkpoint，R4 无法识别。  
这是 R4 明示边界，不得把 anchor 通过描述为独立真实性证明。

### 2. 无锚分支

checkpoint 不存在时退回 R3；尾部真实性未证明。  
R4 没有为无锚链伪造尾部锚点。

### 3. 其他边界

```text
可见范围外的其他历史记忆丢失
自洽替换链在无 anchor 时不可区分
发送方 unconfirmable/item_unknown 后续策略
跨进程单写者
Windows POSIX 依赖
全项目完成
```

## 判定

```text
包校验                     PASS
MANIFEST 140/140           PASS
R4 4/4                     PASS
全量 263                    PASS（1既有skip）
audit_chain 129            PASS
demo/followers             PASS
带锚 45万性能               PASS
尾删/替换链/无锚            PASS
checkpoint 独立信任根       NOT CLAIMED
链+锚同时替换                NOT COVERED
无锚尾部真实性               NOT PROVEN
全项目完成                  NOT DECLARED
```

## 签字

**DSH 对 R4 目标修复签字：ACCEPT。**

只覆盖“现有 appender checkpoint 存在时的只读计数/尾哈希核对”；不覆盖 checkpoint 独立信任、链+锚同时替换、无锚尾部真实性及其他边界。

- 审计方：DSH（DeepSeek Harness）
- 时间：2026-12-12
