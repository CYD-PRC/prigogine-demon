# DSH L2 复审签字：封闭世界证明核对

日期：2026-12-13  
审计对象：`prigogine-demon-l1` 工作区中的 L2 增量，HEAD `527765379a57202b581db58448b71baf964e664b`  
审计者：DeepSeek（DSH）  
范围：`prigogine.laplace.check.check` 的逐字节证明核对、快照保留与非法输入处理

## 结论

**L2 目标实现 ACCEPT（限定范围）；DSH 签字有效，但不宣称 L2/拉普拉斯躯体完成，也不把同一程序复算称为独立密码学信任根。**

`check(world, proof)` 只在世界核验通过、`proof` 为精确 `bytes` 且与 L1 重算字节完全一致时返回 L1 原结论；篡改、跨快照、尾随换行、空 proof、非法 world 和非 bytes 都返回 `unknown` + 空证明；合法世界不匹配时保留已核验快照，非法 world/非 bytes 时快照为 None。

## 起点与清单

```text
HEAD
527765379a57202b581db58448b71baf964e664b

AGENTS.md
07d041fd7c1fee9f4b548c85621959c57d57184e5e35a52f5ec3a4f116c0f90c
270 行，含第 6/7 节

MANIFEST-L2 3/3 PASS
L1 基线 8/8 未变
```

L1 基线 8/8：

```text
MANIFEST-L1 的 6 个文件
+ DSH-L1-REVIEW
+ ATTESTATION-DSH-L1
```

L1 `__init__.py`、`engine.py`、`model.py`、`tests/test_laplace_l1.py`、`HANDOVER-L1.md`、`MANIFEST-L1.sha256` 均未修改。`git diff` 为空；L2 仅新增：

```text
prigogine-demon/prigogine/laplace/check.py
prigogine-demon/tests/test_laplace_l2.py
HANDOVER-L2.md
MANIFEST-L2.sha256
```

未修改父包 `__init__.py`，未接入 tick、流、档位或审计链。

## 独立复算环境

```text
C / Linux / Python 3.11.6
/root/entropy-staging/dsh-l1-review-20261213
在 L1 副本上补入 L2 的两文件后隔离运行
C 生产服务/文件未改
```

Windows 自跑未作为签字依据；Linux 复算为准。

## 测试结果

### L2 定向

```text
Ran 9 tests in 0.005s
OK
```

覆盖：

```text
key fixture proof 精确通过
两次 check 相同
篡改 proof
另一快照 proof
尾随换行
未核验 world
非 bytes proof
不得进入 server_gear
纯导入/无盘写
```

### Linux 全量

```text
tests        319/319 OK（skipped=1）
audit_chain  129/129 OK
demo         ALL CHECKS PASSED
followers    9/9、6/6、7/7 OK
```

319 = L1 基线 310 + L2 新增 9；没有 L2 新增失败。

### 钥匙夹具

```text
status       entailed
proof_bytes  1049
proof_sha256 a8b9caa57d9dfdba4cdb9b3b18dd9c58034106c3914f417f7930687d0af891b3
```

与 L1 已签字的 Windows/Linux 夹具一致。

## 独立伪造探针

```text
精确 proof        -> 原 entailed claim，字节 SHA 一致
翻转一字节         -> unknown，proof b""，保留 world_id/facts_hash/rules_hash
另一快照 proof     -> unknown，proof b""，保留本世界快照
改 world_id/q      -> unknown，proof b""，换 world_id 或换 q 均拒绝
空 proof           -> unknown，proof b""，保留已核验快照
非法 facts_hash    -> unknown，proof b""，三个快照字段 None
bytearray proof    -> unknown，proof b""，三个快照字段 None
合法 unknown claim -> exact proof 返回原 unknown claim
```

未发现接受路径。

## 代码审查

```text
check(world, proof):
  1. proof 必须 exact bytes，否则 unverified（None 快照）
  2. answer(world) 重算
  3. 世界未核验（快照 None）-> 返回该空证明 unknown
  4. proof == 重算 proof -> 返回原 LaplaceClaim
  5. 否则 unknown + 空证明 + 重算快照
```

安全边界：

```text
不使用 server_gear / GearDecision / decide_authorization
不写盘、不读路径、不访问时钟/随机/网络
不修改 L1、不接入 tick/流/档位/审计链
```

## 残余边界

```text
核对是同一 L1 程序的复算，不是独立密码学信任根
不决定调用方是否相信结论
仅有限命题闭世界，不是一阶搜索
不实现模块级单例/可逆对账/单一中心
不部署、无部署清单、无 LICENSE
跨进程锁/操作者身份认证仍为既有边界
Windows 原生 POSIX 依赖仍存在
L2/拉普拉斯完成仍需第三方复核无未解决异议
全项目完成未声明
```

## 判定

```text
HEAD/AGENTS/L2 清单           PASS
L1 基线 8/8 未变              PASS
跟踪文件修改 0                PASS
L2 9/9                        PASS
Linux 全量 319/319            PASS（1既有skip）
audit_chain 129               PASS
demo/followers                PASS
proof 夹具字节/SHA-256        PASS
伪造/跨快照/非法输入           PASS
无授权/无盘写/无运行时接入      PASS
L2/第三方/部署/全项目          NOT DECLARED
```

## 签字

**DSH 对 L2 目标实现签字：ACCEPT。**

仅覆盖有限命题闭世界的逐字节证明核对、快照保留和非法输入拒绝；不覆盖独立信任根、一阶搜索、tick/流/档位/审计链接入、部署、许可证、跨平台 POSIX 或全项目完成。L2 完成仍需第三方复核无未解决异议。

- 审计方：DSH（DeepSeek Harness）
- 时间：2026-12-13
