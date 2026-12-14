# DSH L3 复审签字：封闭世界声明

日期：2026-12-13  
审计对象：`prigogine-demon-l1` 工作区中的 L3 增量，HEAD `527765379a57202b581db58448b71baf964e664b`  
审计者：DeepSeek（DSH）  
范围：`prigogine.laplace.declare.declare` 的输入校验、规范内容哈希和原样保留

## 结论

**L3 目标实现 ACCEPT（限定范围）；DSH 签字有效，但不宣称 L3/拉普拉斯躯体完成。**

`declare` 只校验声明结构，按第 7.2 节计算 facts/rules 的内容哈希，返回新的 `ClosedWorld`；原始 facts/rules 的顺序和重复项保留，非法输入返回 None。未调用 `answer` 或 `check`，未修改 `__init__.py`，未接入 tick/流/档位/审计链。

## 基线

```text
HEAD
527765379a57202b581db58448b71baf964e664b

AGENTS.md
07d041fd7c1fee9f4b548c85621959c57d57184e5e35a52f5ec3a4f116c0f90c
270 行，含第 6/7 节

MANIFEST-L3 3/3 PASS
L1/L2 基线 15/15 PASS
跟踪文件修改 0
```

15 份基线：

```text
MANIFEST-L1 的 6 个文件
MANIFEST-L2 的 3 个文件
DSH-L1 报告 + 状态单
DSH-L2 报告 + 状态单
MANIFEST-L1.sha256
MANIFEST-L2.sha256
```

L3 仅新增：

```text
prigogine-demon/prigogine/laplace/declare.py
prigogine-demon/tests/test_laplace_l3.py
HANDOVER-L3.md
MANIFEST-L3.sha256
```

`git diff` 为空；既有跟踪文件零修改。

## 独立复算环境

```text
C / Linux / Python 3.11.6
/root/entropy-staging/dsh-l1-review-20261213
在 L1/L2 副本上补入 L3 两文件后隔离运行
C 生产服务/文件未改
```

Linux 复算为准；Windows 自跑不作为签字依据。

## 测试结果

### L3 定向

```text
Ran 9 tests in 0.004s
OK
```

覆盖：

```text
key fixture 哈希匹配 L1
保留 facts 输入顺序
重排 facts 哈希不变
重复 facts 保留但哈希不变
两次声明相同
矛盾 facts 可声明
非法声明返回 None
不调用 answer/不授权
纯导入/无盘写
```

### Linux 全量

```text
tests        328/328 OK（skipped=1）
audit_chain  129/129 OK
demo         ALL CHECKS PASSED
followers    9/9、6/6、7/7 OK
```

328 = L1 310 + L2 9 + L3 9；没有 L3 新增失败。

## 声明夹具

```text
facts_hash   1e0a0a9692ed3a5e135c9ff5210f97ed7afa38e94b46b5c5090fe658c7e5650d
rules_hash   f9db08485ddc1ee18385f1610c08ceb3f201466bb585eff9144e5071030349cf

answer(world).status       entailed
proof_bytes                1049
proof_sha256               a8b9caa57d9dfdba4cdb9b3b18dd9c58034106c3914f417f7930687d0af891b3
```

与 L1/L2 已签字夹具一致。

## 独立探针

```text
key 声明哈希 == L1 make_world          PASS
facts/rules 原顺序/重复项保留          PASS
无重言式重复规则保留，哈希与去重一致    PASS
空 facts/rules 可声明，哈希 []         PASS
空规则 Clause(()) 可声明，answer unknown PASS
矛盾 facts 可声明，answer unknown      PASS
facts/rules list、空 world_id、空 q、
bool/负数预算 -> None                  PASS
```

探针中带重言式的 rules 与去重 rules 的 rules_hash 不同，符合第 7.2 节“重言式仍留在哈希里”；这不是重复/顺序缺陷。

## 代码审查

```text
declare(world_id, facts, rules, q, max_steps, max_nodes, max_memory):
  1. 校验 world_id 非空 str、facts/rules 为 tuple、Literal/Clause 结构、q、预算
  2. 非法 -> None
  3. canonical 化 facts/rules 仅用于哈希
  4. 返回 ClosedWorld(facts=原 facts, rules=原 rules, 两个哈希)
```

安全边界：

```text
不调用 answer/check
不写盘、不读路径、不访问时钟/随机/网络
不授权、不写档位/审计链
不修改 L1/L2 文件或父包导出
```

## 残余边界

```text
声明成功不是核验成功，也不决定何时给快照
不决定调用方是否相信结论
仅有限命题闭世界，不是一阶搜索
未接入 tick/流/档位/审计链
未部署、无部署清单/LICENSE
跨进程锁/操作者身份仍为既有边界
Windows 原生 POSIX 依赖仍存在
L3/拉普拉斯完成仍需第三方复核无未解决异议
全项目完成未声明
```

## 判定

```text
HEAD/AGENTS/L3 清单           PASS
L1/L2 基线 15/15              PASS
跟踪文件修改 0                PASS
L3 9/9                        PASS
Linux 全量 328/328            PASS（1既有skip）
audit_chain 129               PASS
demo/followers                PASS
声明哈希/夹具                 PASS
顺序/重复/空规则/矛盾/非法      PASS
无 answer/check/授权/盘写       PASS
L3/第三方/部署/全项目          NOT DECLARED
```

## 签字

**DSH 对 L3 目标实现签字：ACCEPT。**

仅覆盖有限命题闭世界的声明、规范内容哈希、原样保留和非法输入拒绝；不覆盖核验/授权、一阶搜索、tick/流/档位/审计链接入、部署、许可证、跨平台 POSIX 或全项目完成。L3 完成仍需第三方复核无未解决异议。

- 审计方：DSH（DeepSeek Harness）
- 时间：2026-12-13
