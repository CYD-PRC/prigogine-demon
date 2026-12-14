# DSH L7 复审签字：封闭性证明与核对

日期：2026-12-13  
审计对象：`prigogine-demon-l1` 工作区中的 L7 增量，HEAD `527765379a57202b581db58448b71baf964e664b`  
审计者：DeepSeek（DSH）  
范围：`closedness_proof` 的 canonical 封闭性字节与 `attest` 的逐字节核对

## 结论

**L7 目标实现 ACCEPT（限定范围）；DSH 签字有效，但不宣称 L7/拉普拉斯躯体完成。**

封闭性证明是绑定 world_id、两内容哈希、q 和三个预算的无尾随换行 canonical JSON 字节，不是 bool、主张或授权。`attest` 先重新声明、逐字节核对 closedness，匹配后才对完整 claim 执行 `recheck`；预算被换时即使推理证明不变也会拒绝。

## 基线

```text
HEAD
527765379a57202b581db58448b71baf964e664b

AGENTS.md
07d041fd7c1fee9f4b548c85621959c57d57184e5e35a52f5ec3a4f116c0f90c
270 行，含第 6/7 节

MANIFEST-L7 3/3 PASS
L1–L6 基线 40/40 存在/核准
跟踪文件修改 0
```

L7 仅新增：

```text
prigogine-demon/prigogine/laplace/closedness.py
prigogine-demon/tests/test_laplace_l7.py
HANDOVER-L7.md
MANIFEST-L7.sha256
```

`git diff` 为空；L1–L6 实现、测试、交接、清单、签字件和第三方复核件均未修改。

## 独立复算环境

```text
C / Linux / Python 3.11.6
/root/entropy-staging/dsh-l1-review-20261213
在 L1–L6 副本上补入 L7 两文件后隔离运行
C 生产服务/文件未改
```

Linux 复算为准；Windows 自跑不作为签字依据。

## 测试结果

### L7 定向

```text
Ran 14 tests in 0.009s
OK
```

覆盖：

```text
key closedness 字节/长度/哈希
key attest
两次 attest 相同
facts 重排/重复封闭性不变
预算改变 -> unknown
q 改变 -> unknown
claim 改变 -> unknown
尾随换行 -> unknown
声明失败 -> None
非 bytes closedness -> unknown + None 快照
非 claim -> unknown + None 快照
合法矛盾 unknown 完整通过
不授权
纯导入/无盘写
```

### Linux 全量

```text
tests        375/375 OK（skipped=1）
audit_chain  129/129 OK
demo         ALL CHECKS PASSED
followers    9/9、6/6、7/7 OK
```

375 = L1 310 + L2 9 + L3 9 + L4 9 + L5 11 + L6 13 + L7 14；没有 L7 新增失败。

## 封闭性夹具

```text
closedness_bytes   251
closedness_sha256  7d1ed5a47c78d49a1b069cd47c3b41a5de78348fa6d337f2c22ea8652316f16e

proof_bytes        1049
proof_sha256       a8b9caa57d9dfdba4cdb9b3b18dd9c58034106c3914f417f7930687d0af891b3
```

封闭性字节精确等于测试中的单行 JSON，无尾随换行。

## 独立探针

```text
closedness 长度/哈希/无换行       PASS
EXACT bytes                     PASS
ATTEST 原 claim                  PASS
facts 重排/重复                  PASS
rules 重复                       PASS
budget 32->64                   unknown，b""
q/world_id 改变                  unknown，b""
closedness 尾换行/末字节篡改      unknown，b""
非 bytes closedness              unknown，None 快照
claim 状态改变                   unknown，b""，保留快照
合法矛盾 unknown                完整通过，proof 非空
无效声明                        None
```

## 代码审查

```text
closedness_proof(...):
  declare(原始内容)
  None -> None
  {world_id, facts_hash, rules_hash, q{atom,neg},
   max_steps, max_nodes, max_memory}
  -> canonical json UTF-8 bytes，无尾换行

attest(...):
  declare(原始内容)
  None -> None
  closedness/claim 类型 exact
  重算 expected closedness
  closedness != expected -> unknown + b"" + declared 快照
  匹配 -> recheck(declared, claim)
```

预算独立写入 closedness 字节，所以 recheck 忽略预算的情况下，attest 仍能拒绝预算替换。

安全边界：

```text
封闭性证明是可检查字节，不是 bool/授权/独立信任根
不决定快照时机/调用方信任/授权
不写盘、不访问路径/时钟/随机/网络
不接 tick/流/档位/审计链
不修改 L1–L6 或父包导出
```

## 残余边界

```text
核对通过仍是主张，不表示开放世界已经相信
同一程序复算，不是独立密码学信任根
仅有限命题闭世界，不是一阶搜索
未接 tick/流/档位/审计链
未部署、无部署清单/LICENSE
跨进程锁/操作者身份仍为既有边界
Windows 原生 POSIX 依赖仍存在
L7/拉普拉斯完成仍需第三方复核无未解决异议
全项目完成未声明
```

## 判定

```text
HEAD/AGENTS/L7 清单           PASS
L1–L6 基线 40/40              PASS
跟踪文件修改 0                PASS
L7 14/14                      PASS
Linux 全量 375/375            PASS（1既有skip）
audit_chain 129               PASS
demo/followers                PASS
closedness 字节/哈希           PASS
预算/q/world_id/claim 绑定     PASS
尾换行/字节篡改/非法类型       PASS
合法 unknown 完整通过           PASS
无授权/无盘写/无运行时接入      PASS
L7/第三方/部署/全项目          NOT DECLARED
```

## 签字

**DSH 对 L7 目标实现签字：ACCEPT。**

仅覆盖有限命题闭世界的 canonical 封闭性字节、逐字节核对、预算绑定和完整 claim 复核；不覆盖独立信任根、一阶搜索、tick/流/档位/审计链接入、部署、许可证、跨平台 POSIX 或全项目完成。L7 完成仍需第三方复核无未解决异议。

- 审计方：DSH（DeepSeek Harness）
- 时间：2026-12-13
