# DSH L4 复审签字：声明、判定与核对的一次组合调用

日期：2026-12-13  
审计对象：`prigogine-demon-l1` 工作区中的 L4 增量，HEAD `527765379a57202b581db58448b71baf964e664b`  
审计者：DeepSeek（DSH）  
范围：`prigogine.laplace.conclude.conclude` 的 declare→answer→check 组合

## 结论

**L4 目标实现 ACCEPT（限定范围）；DSH 签字有效，但不宣称 L4/拉普拉斯躯体完成。**

`conclude` 对同一组参数依次调用 `declare`、`answer`、`check`，返回 `(world, checked)`；声明失败返回 `None`，不伪装成 unknown 主张；矛盾世界正常返回带快照证明的 unknown 主张。返回值仍只是世界与主张，不决定快照时机、信任或授权。

## 基线

```text
HEAD
527765379a57202b581db58448b71baf964e664b

AGENTS.md
07d041fd7c1fee9f4b548c85621959c57d57184e5e35a52f5ec3a4f116c0f90c
270 行，含第 6/7 节

MANIFEST-L4 3/3 PASS
L1–L3 基线 22/22 存在/核准
跟踪文件修改 0
```

L4 仅新增：

```text
prigogine-demon/prigogine/laplace/conclude.py
prigogine-demon/tests/test_laplace_l4.py
HANDOVER-L4.md
MANIFEST-L4.sha256
```

`git diff` 为空；L1/L2/L3 实现、测试、交接、清单、签字件和第三方复核件均未修改。

## 独立复算环境

```text
C / Linux / Python 3.11.6
/root/entropy-staging/dsh-l1-review-20261213
在 L1/L2/L3 副本上补入 L4 两文件后隔离运行
C 生产服务/文件未改
```

Linux 复算为准；Windows 自跑不作为签字依据。

## 测试结果

### L4 定向

```text
Ran 9 tests in 0.005s
OK
```

覆盖：

```text
key fixture 与已签 proof 一致
world 与 claim 快照绑定
保留 facts 输入顺序
两次 conclude 相同
矛盾 facts -> unknown 带证明
非法输入 -> None
不授权
纯导入/无盘写
声明失败不是 unknown claim
```

### Linux 全量

```text
tests        337/337 OK（skipped=1）
audit_chain  129/129 OK
demo         ALL CHECKS PASSED
followers    9/9、6/6、7/7 OK
```

337 = L1 310 + L2 9 + L3 9 + L4 9；没有 L4 新增失败。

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
key:
  result 是 tuple
  world == declare(...)
  checked == answer(world) == check(world, answer.proof)
  status entailed，proof 1049 bytes

contradictory facts:
  result 非 None；checked.status unknown
  proof 非空；world_id/facts_hash/rules_hash 非 None

invalid world_id:
  result is None
  不是 LaplaceClaim，也不是 tuple

facts=(R,P,P):
  world.facts 保留原顺序和重复
  world.rules 保留

two calls identical: True
```

未发现 L4 新增偏差。

## 代码审查

```text
conclude(...):
  world = declare(...)
  if world is None: return None
  claim = answer(world)
  checked = check(world, claim.proof)
  return world, checked
```

安全边界：

```text
不把声明失败改写为 unknown 主张
不决定快照时机/调用方信任/授权
不写盘、不读路径、不访问时钟/随机/网络
不接入 tick/流/档位/审计链
不修改 L1–L3 或父包导出
```

## 残余边界

```text
返回世界与主张，不决定快照时机、信任或授权
声明/核对是同一程序链，不是独立密码学信任根
仅有限命题闭世界，不是一阶搜索
未接入 tick/流/档位/审计链
未部署、无部署清单/LICENSE
跨进程锁/操作者身份仍为既有边界
Windows 原生 POSIX 依赖仍存在
L4/拉普拉斯完成仍需第三方复核无未解决异议
全项目完成未声明
```

## 判定

```text
HEAD/AGENTS/L4 清单           PASS
L1–L3 基线 22/22              PASS
跟踪文件修改 0                PASS
L4 9/9                        PASS
Linux 全量 337/337            PASS（1既有skip）
audit_chain 129               PASS
demo/followers                PASS
组合返回/快照绑定              PASS
声明失败 None/矛盾 unknown      PASS
顺序/重复/非法输入              PASS
无授权/无盘写/无运行时接入      PASS
L4/第三方/部署/全项目          NOT DECLARED
```

## 签字

**DSH 对 L4 目标实现签字：ACCEPT。**

仅覆盖有限命题闭世界的声明→判定→核对组合、失败 None 和矛盾 unknown；不覆盖独立信任根、一阶搜索、tick/流/档位/审计链接入、部署、许可证、跨平台 POSIX 或全项目完成。L4 完成仍需第三方复核无未解决异议。

- 审计方：DSH（DeepSeek Harness）
- 时间：2026-12-13
