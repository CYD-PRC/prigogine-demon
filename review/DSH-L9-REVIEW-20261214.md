# DSH L9 复审签字：随附封闭性核对

日期：2026-12-14  
审计对象：`prigogine-demon-l1` 工作区中的 L9 增量，HEAD `527765379a57202b581db58448b71baf964e664b`  
审计者：DeepSeek（DSH）  
范围：`prigogine.laplace.cohere.cohere` 对事后 world、随附 closedness 与 claim 的一致性核对

## 结论

**L9 目标实现 ACCEPT（限定范围）；DSH 签字有效，但不宣称 L9/拉普拉斯躯体完成。**

`cohere` 不接收原始内容，只核对事后 world、随附封闭性证明和主张是否彼此一致：先用 `answer` 核验世界，再用世界自身字段重算封闭性，逐字节一致后执行 `recheck(world, claim)`。它任何路径都返回 `LaplaceClaim`，不返回 None；合法 unknown 与 unconfirmable 可完整通过并保留状态/证明。

## 基线

```text
HEAD
527765379a57202b581db58448b71baf964e664b

AGENTS.md
07d041fd7c1fee9f4b548c85621959c57d57184e5e35a52f5ec3a4f116c0f90c
270 行，含第 6/7 节

MANIFEST-L9 3/3 PASS
L1–L8 基线 53/53 存在/核准
跟踪文件修改 0
```

L9 仅新增：

```text
prigogine-demon/prigogine/laplace/cohere.py
prigogine-demon/tests/test_laplace_l9.py
HANDOVER-L9.md
MANIFEST-L9.sha256
```

`git diff` 为空；L1–L8 实现、测试、交接、清单、签字件和第三方复核件均未修改。

## 独立复算环境

```text
C / Linux / Python 3.11.6
/root/entropy-staging/dsh-l1-review-20261213
在 L1–L8 副本上补入 L9 两文件后隔离运行
C 生产服务/文件未改
```

Linux 复算为准；Windows 自跑不作为签字依据。

## 测试结果

### L9 定向

```text
Ran 16 tests in 0.013s
OK
```

覆盖：

```text
key world/closedness/claim
两次 cohere 相同
世界重排/重复仍一致
另一个自洽声明通过（范围边界）
closedness 不属本世界 -> unknown
presented world 与 closedness 预算不一致 -> unknown
claim 改变 -> unknown
封闭性尾随换行 -> unknown
非法世界返回 seen 而非 None
非 world/非 bytes/非 claim
合法矛盾 unknown
合法 unconfirmable
不授权
纯导入/无盘写
```

### Linux 全量

```text
tests        406/406 OK（skipped=1）
audit_chain  129/129 OK
demo         ALL CHECKS PASSED
followers    9/9、6/6、7/7 OK
```

406 = L1 310 + L2 9 + L3 9 + L4 9 + L5 11 + L6 13 + L7 14 + L8 15 + L9 16；没有 L9 新增失败。

## 夹具

```text
closedness_bytes   251
closedness_sha256  7d1ed5a47c78d49a1b069cd47c3b41a5de78348fa6d337f2c22ea8652316f16e

proof_bytes        1049
proof_sha256       a8b9caa57d9dfdba4cdb9b3b18dd9c58034106c3914f417f7930687d0af891b3
```

## 独立探针

```text
exact                            -> 原 claim
重排世界                          -> 通过
自洽的另一声明（budget 64 + closedness 64）:
  corroborate                    -> unknown，b""
  cohere                         -> 原 claim（不比较原始内容，边界）
world 预算不匹配旧 closedness      -> unknown
closedness 预算不匹配 world        -> unknown
q/尾换行/末字节篡改                 -> unknown
claim 状态/proof 变更               -> unknown
非 world/非 bytes/非 claim          -> 仍返回 claim（None 快照）
非法世界（空 world_id）             -> 返回 seen，非 None
合法矛盾 unknown pair              -> 完整通过，proof 非空
合法 unconfirmable pair            -> 完整通过，status/proof 保留
```

## 代码审查

```text
cohere(world, closedness, claim):
  exact 类型检查，失败 -> _unverified_claim
  seen = answer(world)
  seen 快照 None -> 返回 seen
  expected = closedness_proof(
    world.world_id, world.facts, world.rules, world.q,
    world.max_steps, world.max_nodes, world.max_memory)
  closedness != expected -> unknown + b"" + seen 快照
  一致 -> recheck(world, claim)
```

安全边界：

```text
始终返回 LaplaceClaim，不返回 None
不接收原始内容，不判断事后世界是否属于当初内容
不决定快照时机/调用方信任/授权
不写盘、不访问路径/时钟/随机/网络
不接 tick/流/档位/审计链
不修改 L1–L8 或父包导出
```

## 残余边界

```text
随附核对通过不说明事后世界属于当初选定内容（由 corroborate 回答）
不表示开放世界已经相信
同一程序复算，不是独立密码学信任根
封闭性证明是可检查字节，不是 bool/授权
仅有限命题闭世界，不是一阶搜索
未接 tick/流/档位/审计链
未部署、无部署清单/LICENSE
跨进程锁/操作者身份仍为既有边界
Windows 原生 POSIX 依赖仍存在
L9/拉普拉斯完成仍需第三方复核无未解决异议
全项目完成未声明
```

## 判定

```text
HEAD/AGENTS/L9 清单           PASS
L1–L8 基线 53/53              PASS
跟踪文件修改 0                PASS
L9 16/16                      PASS
Linux 全量 406/406            PASS（1既有skip）
audit_chain 129               PASS
demo/followers                PASS
随附世界/封闭性绑定             PASS
始终返回 claim                  PASS
合法 unknown/unconfirmable     PASS
原始内容边界分离（corroborate）  PASS
无授权/无盘写/无运行时接入      PASS
L9/第三方/部署/全项目          NOT DECLARED
```

## 签字

**DSH 对 L9 目标实现签字：ACCEPT。**

仅覆盖有限命题闭世界的随附 world/closedness/claim 一致性核对、始终返回主张和合法 unknown/unconfirmable；不覆盖原始内容归属、独立信任根、一阶搜索、tick/流/档位/审计链接入、部署、许可证、跨平台 POSIX 或全项目完成。L9 完成仍需第三方复核无未解决异议。

- 审计方：DSH（DeepSeek Harness）
- 时间：2026-12-14
