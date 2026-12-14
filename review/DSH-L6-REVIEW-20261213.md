# DSH L6 复审签字：原始声明内容回放

日期：2026-12-13  
审计对象：`prigogine-demon-l1` 工作区中的 L6 增量，HEAD `527765379a57202b581db58448b71baf964e664b`  
审计者：DeepSeek（DSH）  
范围：`prigogine.laplace.replay.replay` 对原始内容、事后 world 与 claim 的对照回放

## 结论

**L6 目标实现 ACCEPT（限定范围）；DSH 签字有效，但不宣称 L6/拉普拉斯躯体完成。**

`replay` 先按原始内容重新 `declare`，再核验事后 world 的 world_id、q、三个预算和两个内容哈希；facts/rules 按哈希集合语义比较，不因顺序或重复差异误判。声明一致后才执行 `recheck(world, claim)`。声明失败返回 None；其他失败返回空证明的 unknown。

## 基线

```text
HEAD
527765379a57202b581db58448b71baf964e664b

AGENTS.md
07d041fd7c1fee9f4b548c85621959c57d57184e5e35a52f5ec3a4f116c0f90c
270 行，含第 6/7 节

MANIFEST-L6 3/3 PASS
L1–L5 基线 34/34 存在/核准
跟踪文件修改 0
```

L6 仅新增：

```text
prigogine-demon/prigogine/laplace/replay.py
prigogine-demon/tests/test_laplace_l6.py
HANDOVER-L6.md
MANIFEST-L6.sha256
```

`git diff` 为空；L1–L5 实现、测试、交接、清单、签字件和第三方复核件均未修改。

## 独立复算环境

```text
C / Linux / Python 3.11.6
/root/entropy-staging/dsh-l1-review-20261213
在 L1–L5 副本上补入 L6 两文件后隔离运行
C 生产服务/文件未改
```

Linux 复算为准；Windows 自跑不作为签字依据。

## 测试结果

### L6 定向

```text
Ran 13 tests in 0.010s
OK
```

覆盖：

```text
key world/claim 回放
两次回放相同
facts 重排/重复仍回放
内容改变 -> unknown
预算 32->64 -> unknown（recheck 仍通过）
q 改变 -> unknown
claim 改变 -> unknown
声明失败 -> None
非法 world -> 空证明 + None 快照
非 claim -> 空证明 + None 快照
合法矛盾 unknown 完整通过
不授权
纯导入/无盘写
```

### Linux 全量

```text
tests        361/361 OK（skipped=1）
audit_chain  129/129 OK
demo         ALL CHECKS PASSED
followers    9/9、6/6、7/7 OK
```

361 = L1 310 + L2 9 + L3 9 + L4 9 + L5 11 + L6 13；没有 L6 新增失败。

### 钥匙夹具

```text
facts_hash   1e0a0a9692ed3a5e135c9ff5210f97ed7afa38e94b46b5c5090fe658c7e5650d
rules_hash   f9db08485ddc1ee18385f1610c08ceb3f201466bb585eff9144e5071030349cf

status       entailed
proof_bytes  1049
proof_sha256 a8b9caa57d9dfdba4cdb9b3b18dd9c58034106c3914f417f7930687d0af891b3
```

## 独立探针

```text
exact contents                 -> 原 claim
facts=(P,P) / rules 重复       -> 仍通过
facts 重排                     -> 仍通过
max_steps 32->64:
  recheck(changed_world,claim) -> 仍等于原 claim
  replay(... max_steps=64)     -> unknown，b""，保留 changed_world 快照
facts/rules 内容改变            -> unknown，b""
world_id 改变                   -> unknown，b""，保留 world 快照
q 改变                         -> unknown，b""
proof 篡改                     -> unknown，b""
合法矛盾 unknown pair          -> 完整通过，proof 非空
无效声明                        -> None
```

## 代码审查

```text
replay(...):
  declared = declare(原始内容)
  declared is None -> None
  world/claim 类型 exact 检查
  seen = answer(world)
  seen 快照 None -> 返回 seen
  _same_declaration(world, declared):
    world_id
    q
    max_steps / max_nodes / max_memory
    facts_hash / rules_hash
  不一致 -> unknown + b"" + seen 快照
  一致 -> recheck(world, claim)
```

facts/rules 只按 canonical 哈希比较，不比较对象整体顺序或重复；符合“集合理解”。预算不属于 `recheck`/`answer` 哈希，因此必须由 replay 单独对照，代码已覆盖。

安全边界：

```text
不授权、不决定快照时机/调用方信任
不写盘、不访问路径/时钟/随机/网络
不接 tick/流/档位/审计链
不修改 L1–L5 或父包导出
```

## 残余边界

```text
回放通过仍是主张，不表示开放世界已经相信
同一程序复算，不是独立密码学信任根
仅有限命题闭世界，不是一阶搜索
未接 tick/流/档位/审计链
未部署、无部署清单/LICENSE
跨进程锁/操作者身份仍为既有边界
Windows 原生 POSIX 依赖仍存在
L6/拉普拉斯完成仍需第三方复核无未解决异议
全项目完成未声明
```

## 判定

```text
HEAD/AGENTS/L6 清单           PASS
L1–L5 基线 34/34              PASS
跟踪文件修改 0                PASS
L6 13/13                      PASS
Linux 全量 361/361            PASS（1既有skip）
audit_chain 129               PASS
demo/followers                PASS
集合语义/预算对照              PASS
内容/q/world_id/预算/claim     PASS
合法 unknown 完整通过           PASS
无授权/无盘写/无运行时接入      PASS
L6/第三方/部署/全项目          NOT DECLARED
```

## 签字

**DSH 对 L6 目标实现签字：ACCEPT。**

仅覆盖有限命题闭世界的原始内容回放、集合语义、预算对照和完整 claim 复核；不覆盖独立信任根、一阶搜索、tick/流/档位/审计链接入、部署、许可证、跨平台 POSIX 或全项目完成。L6 完成仍需第三方复核无未解决异议。

- 审计方：DSH（DeepSeek Harness）
- 时间：2026-12-13
