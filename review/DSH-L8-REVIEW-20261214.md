# DSH L8 复审签字：世界与封闭性共同核对

日期：2026-12-14  
审计对象：`prigogine-demon-l1` 工作区中的 L8 增量，HEAD `527765379a57202b581db58448b71baf964e664b`  
审计者：DeepSeek（DSH）  
范围：`prigogine.laplace.corroborate.corroborate` 对 presented world、closedness 和 claim 的联合核对

## 结论

**L8 目标实现 ACCEPT（限定范围）；DSH 签字有效，但不宣称 L8/拉普拉斯躯体完成。**

`corroborate` 先重新声明原始内容，再独立核对事后 world 是否属于同一声明、封闭性字节是否逐字节一致；两者都通过后才 `recheck(declared, claim)`。任一不一致返回空证明的 unknown；仅声明失败返回 None。世界预算或封闭性预算任一侧被换都会被拒绝，不能互相掩盖。

## 基线

```text
HEAD
527765379a57202b581db58448b71baf964e664b

AGENTS.md
07d041fd7c1fee9f4b548c85621959c57d57184e5e35a52f5ec3a4f116c0f90c
270 行，含第 6/7 节

MANIFEST-L8 3/3 PASS
L1–L7 基线 46/46 存在/核准
跟踪文件修改 0
```

L8 仅新增：

```text
prigogine-demon/prigogine/laplace/corroborate.py
prigogine-demon/tests/test_laplace_l8.py
HANDOVER-L8.md
MANIFEST-L8.sha256
```

`git diff` 为空；L1–L7 实现、测试、交接、清单、签字件和第三方复核件均未修改。

## 独立复算环境

```text
C / Linux / Python 3.11.6
/root/entropy-staging/dsh-l1-review-20261213
在 L1–L7 副本上补入 L8 两文件后隔离运行
C 生产服务/文件未改
```

Linux 复算为准；Windows 自跑不作为签字依据。

## 测试结果

### L8 定向

```text
Ran 15 tests in 0.010s
OK
```

覆盖：

```text
key world+closedness+claim
两次核对相同
facts 重排/重复
presented world 预算改变
closedness 预算改变
claim 改变
封闭性尾随换行
声明失败 None
非 world/非 bytes/非 claim
非法 presented world 返回 seen
合法矛盾 unknown
不授权
纯导入/无盘写
```

### Linux 全量

```text
tests        390/390 OK（skipped=1）
audit_chain  129/129 OK
demo         ALL CHECKS PASSED
followers    9/9、6/6、7/7 OK
```

390 = L1 310 + L2 9 + L3 9 + L4 9 + L5 11 + L6 13 + L7 14 + L8 15；没有 L8 新增失败。

## 夹具

```text
closedness_bytes   251
closedness_sha256  7d1ed5a47c78d49a1b069cd47c3b41a5de78348fa6d337f2c22ea8652316f16e

proof_bytes        1049
proof_sha256       a8b9caa57d9dfdba4cdb9b3b18dd9c58034106c3914f417f7930687d0af891b3
```

## 独立双门探针

```text
exact world/closedness/claim        -> 原 claim
facts/rules 重排/重复                -> 通过
presented world max_steps=64:
  recheck 仍通过；corroborate        -> unknown，b""
closedness max_steps=64:
  replay 仍通过；corroborate         -> unknown，b""
world_id/q 改变（声明/世界两侧）       -> unknown，b""
closedness 尾换行/末字节篡改          -> unknown，b""
非 world / 非 bytes / 非 claim        -> unknown，None 快照
非法 presented world                 -> seen invalid，None 快照
claim 状态改变                        -> unknown，b""
合法矛盾 unknown pair                -> 完整通过，proof 非空
声明失败                              -> None
```

## 代码审查

```text
corroborate(...):
  declared = declare(原始内容)
  declared is None -> None
  world/closedness/claim 类型 exact
  seen = answer(world)
  seen 快照 None -> 返回 seen
  world 不属于 declared -> unknown + b"" + seen 快照
  expected = closedness_proof(原始内容)
  closedness != expected -> unknown + b"" + declared 快照
  两者一致 -> recheck(declared, claim)
```

world 同声明按 world_id/q/三预算/两哈希判断；facts/rules 按集合哈希，不比较对象整体顺序或重复。世界门与 closedness 门顺序独立，任一失败都不会进入 recheck。

安全边界：

```text
不把失败改成 unknown 主张以外的授权
不决定快照时机/调用方信任/授权
不写盘、不访问路径/时钟/随机/网络
不接 tick/流/档位/审计链
不修改 L1–L7 或父包导出
```

## 残余边界

```text
共同核对通过仍是主张，不表示开放世界已经相信
同一程序复算，不是独立密码学信任根
封闭性证明是可检查字节，不是 bool/授权
仅有限命题闭世界，不是一阶搜索
未接 tick/流/档位/审计链
未部署、无部署清单/LICENSE
跨进程锁/操作者身份仍为既有边界
Windows 原生 POSIX 依赖仍存在
L8/拉普拉斯完成仍需第三方复核无未解决异议
全项目完成未声明
```

## 判定

```text
HEAD/AGENTS/L8 清单           PASS
L1–L7 基线 46/46              PASS
跟踪文件修改 0                PASS
L8 15/15                      PASS
Linux 全量 390/390            PASS（1既有skip）
audit_chain 129               PASS
demo/followers                PASS
world 同声明门                 PASS
closedness 字节门              PASS
双门一致后 recheck             PASS
预算/内容/q/world_id/claim     PASS
合法 unknown 完整通过           PASS
无授权/无盘写/无运行时接入      PASS
L8/第三方/部署/全项目          NOT DECLARED
```

## 签字

**DSH 对 L8 目标实现签字：ACCEPT。**

仅覆盖有限命题闭世界的 world+closedness 联合核对、预算双门和完整 claim 复核；不覆盖独立信任根、一阶搜索、tick/流/档位/审计链接入、部署、许可证、跨平台 POSIX 或全项目完成。L8 完成仍需第三方复核无未解决异议。

- 审计方：DSH（DeepSeek Harness）
- 时间：2026-12-14
