# DSH L5 复审签字：完整世界/主张事后复核

日期：2026-12-13  
审计对象：`prigogine-demon-l1` 工作区中的 L5 增量，HEAD `527765379a57202b581db58448b71baf964e664b`  
审计者：DeepSeek（DSH）  
范围：`prigogine.laplace.recheck.recheck` 对 world + claim 的完整复核

## 结论

**L5 目标实现 ACCEPT（限定范围）；DSH 签字有效，但不宣称 L5/拉普拉斯躯体完成。**

`recheck` 调用已接受的 `check(world, claim.proof)` 后，还比较整个 `LaplaceClaim`：status、claim_only、world_id、facts_hash、rules_hash 和 proof 必须全部一致。任一不一致返回空证明的 unknown；合法 `unknown` 主张可复核通过并保留非空证明。

## 基线

```text
HEAD
527765379a57202b581db58448b71baf964e664b

AGENTS.md
07d041fd7c1fee9f4b548c85621959c57d57184e5e35a52f5ec3a4f116c0f90c
270 行，含第 6/7 节

MANIFEST-L5 3/3 PASS
L1–L4 基线 28/28 存在/核准
跟踪文件修改 0
```

L5 仅新增：

```text
prigogine-demon/prigogine/laplace/recheck.py
prigogine-demon/tests/test_laplace_l5.py
HANDOVER-L5.md
MANIFEST-L5.sha256
```

`git diff` 为空；L1–L4 实现、测试、交接、清单、签字件和第三方复核件均未修改。

## 独立复算环境

```text
C / Linux / Python 3.11.6
/root/entropy-staging/dsh-l1-review-20261213
在 L1–L4 副本上补入 L5 两文件后隔离运行
C 生产服务/文件未改
```

Linux 复算为准；Windows 自跑不作为签字依据。

## 测试结果

### L5 定向

```text
Ran 11 tests in 0.010s
OK
```

覆盖：

```text
key world/claim 完整复核
两次复核相同
status 改变 -> unknown
snapshot 字段改变 -> unknown
proof 篡改 -> unknown
跨快照 claim -> unknown
非法 world -> 空证明 + None 快照
非 LaplaceClaim -> 空证明 + None 快照
合法矛盾 unknown 完整通过
不授权
纯导入/无盘写
```

### Linux 全量

```text
tests        348/348 OK（skipped=1）
audit_chain  129/129 OK
demo         ALL CHECKS PASSED
followers    9/9、6/6、7/7 OK
```

348 = L1 310 + L2 9 + L3 9 + L4 9 + L5 11；没有 L5 新增失败。

### 钥匙夹具

```text
status       entailed
proof_bytes  1049
proof_sha256 a8b9caa57d9dfdba4cdb9b3b18dd9c58034106c3914f417f7930687d0af891b3
```

## 独立探针

```text
exact pair              -> 原 claim，proof 1049
status 改为 refuted     -> unknown，b""，保留 world 快照
world_id 改为 other     -> unknown，b""，保留 world 快照
proof 翻转一字节         -> unknown，b""，保留 world 快照
claim_only 强制 False   -> unknown，b""，保留 world 快照
非法 world facts_hash   -> unknown，b""，三个快照字段 None
非 claim None           -> unknown，b""，三个快照字段 None
合法矛盾 unknown pair   -> 完整通过，proof 非空
```

未发现完整 claim 比较遗漏。

## 代码审查

```text
recheck(world, claim):
  world/claim 类型必须 exact
  checked = check(world, claim.proof)
  若 checked 快照 None -> 返回 checked
  claim == checked -> 返回 checked
  否则 -> unknown + b"" + checked 快照
```

安全边界：

```text
不把不一致 claim 通过
不授权、不决定快照时机/调用方信任
不写盘、不读路径、不访问时钟/随机/网络
不接 tick/流/档位/审计链
不修改 L1–L4 或父包导出
```

## 残余边界

```text
复核通过仍是主张，不表示开放世界已经相信
同一程序复算，不是独立密码学信任根
仅有限命题闭世界，不是一阶搜索
未接 tick/流/档位/审计链
未部署、无部署清单/LICENSE
跨进程锁/操作者身份仍为既有边界
Windows 原生 POSIX 依赖仍存在
L5/拉普拉斯完成仍需第三方复核无未解决异议
全项目完成未声明
```

## 判定

```text
HEAD/AGENTS/L5 清单           PASS
L1–L4 基线 28/28              PASS
跟踪文件修改 0                PASS
L5 11/11                      PASS
Linux 全量 348/348            PASS（1既有skip）
audit_chain 129               PASS
demo/followers                PASS
完整 claim 比较                PASS
合法 unknown 保留 proof        PASS
非法 world/非 claim            PASS
无授权/无盘写/无运行时接入      PASS
L5/第三方/部署/全项目          NOT DECLARED
```

## 签字

**DSH 对 L5 目标实现签字：ACCEPT。**

仅覆盖有限命题闭世界的 world+claim 完整复核、合法 unknown 和非法输入拒绝；不覆盖独立信任根、一阶搜索、tick/流/档位/审计链接入、部署、许可证、跨平台 POSIX 或全项目完成。L5 完成仍需第三方复核无未解决异议。

- 审计方：DSH（DeepSeek Harness）
- 时间：2026-12-13
