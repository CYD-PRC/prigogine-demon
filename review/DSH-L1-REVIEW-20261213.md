# DSH L1 复审签字：拉普拉斯封闭世界判定

日期：2026-12-13  
审计对象：`prigogine-demon-l1`，HEAD `527765379a57202b581db58448b71baf964e664b`  
审计者：DeepSeek（DSH）  
范围：L1 有限命题闭世界的 `prigogine.laplace.answer`、快照绑定证明、预算与测试

## 结论

**L1 目标实现 ACCEPT（限定范围）；DSH 签字有效，但不宣称 L1 全部完成、第三方复核完成或部署许可。**

实现符合第 7.2–7.10 节的有限命题闭世界判定：输入类型/哈希核验、四态、输入矛盾优先、固定顺序的有界归结、canonical proof、无授权、无磁盘写入、无模块级可变状态。

## 起点与清单

```text
HEAD
527765379a57202b581db58448b71baf964e664b

AGENTS.md
07d041fd7c1fee9f4b548c85621959c57d57184e5e35a52f5ec3a4f116c0f90c
270 行，含第 6/7 节

MANIFEST-L1 6/6 PASS
```

L1 新增：

```text
prigogine-demon/prigogine/laplace/__init__.py
prigogine-demon/prigogine/laplace/model.py
prigogine-demon/prigogine/laplace/engine.py
prigogine-demon/tests/test_laplace_l1.py
prigogine-demon/L1-WINDOWS-FULL-TEST.log
HANDOVER-L1.md
MANIFEST-L1.sha256
```

`git diff` 为空；交付时 `git status` 仅有上述未跟踪 L1 文件，审计后另新增本报告与状态单。既有跟踪文件零修改，旧 r8、原 D 盘交接目录、线上 A/B/C 未改。

## 独立复算环境

```text
C / Linux / Python 3.11.6
/root/entropy-staging/dsh-l1-review-20261213
上传后解包、隔离运行
C 生产服务/文件未改
```

Windows 侧仅复核 Kimi 原始日志，不把 Windows 自跑当签字依据。

## 测试结果

### L1 定向

```text
Ran 19 tests in 0.013s
OK
```

19 项均在 Linux 通过；Windows 原始日志第 76–94 行 19 项也均为 `ok`。

### Linux 全量

```text
tests        310/310 OK（skipped=1）
audit_chain  129/129 OK
demo         ALL CHECKS PASSED
followers    9/9、6/6、7/7 OK
```

310 = R12 基线 291 + L1 新增 19；没有因 L1 新增失败。

### Windows 全量日志

```text
Ran 268 tests in 61.415s
FAILED (errors=100)
```

复核：

```text
99 条显式 ModuleNotFoundError: No module named 'fcntl'
其余测试模块导入失败沿 test_incremental_append -> incremental_append -> fcntl
无 Laplace 相关 ERROR/FAIL
```

这是既有 POSIX 依赖，不是 L1 新失败。Windows 缺 42 个测试是因为相关模块在导入期被 fcntl 阻断；Linux 全量 310 才是完整回归。

## 钥匙夹具

```text
status       entailed
proof_bytes  1049
proof_sha256 a8b9caa57d9dfdba4cdb9b3b18dd9c58034106c3914f417f7930687d0af891b3
```

Linux 独立计算与 Handover 夹具 SHA-256 完全一致。

## 规范逐条核对

### 7.2 封闭可核验

```text
world_id 非空 str
facts_hash / rules_hash 64 位小写十六进制
facts/rules 按 canonical JSON 重算
不匹配/缺失 -> unknown，proof=b""，快照字段 None
```

### 7.3 结论不授权

```text
LaplaceClaim 无 server_gear/allowed
claim_only 构造时强制 True
不写档位/审计链/没有 self_authorize
塞进 decide_authorization(server_gear=claim) -> 拒绝
```

### 7.4 有界

```text
max_steps / max_memory 跨阶段累计，不重置
max_nodes 为当前阶段表长上限，不跨阶段累计
初始表超限 -> unconfirmable，不构造
预算耗尽 -> unconfirmable + stopped="budget"
```

### 7.5 四态

```text
entailed / refuted / unknown / unconfirmable
事实互补、空规则 -> unknown，不爆炸成 entailed/refuted
理论集导出空子句 -> unknown
```

### 7.6 语言与接口

```text
Literal / Clause / ClosedWorld / LaplaceClaim 全部 frozen dataclass
字段仅规范所列
对外仅 answer(world: ClosedWorld) -> LaplaceClaim
```

### 7.7 纯度

```text
只导入 hashlib/json/dataclasses/typing/enum 与包内模块
无 open/eval/exec/compile/importlib
无 os/pathlib/time/random/sqlite/socket/urllib
模块顶层只有导入/类/函数/常量
```

### 7.8 proof 绑定

```text
canonical JSON UTF-8，无尾换行
包含 facts_hash/rules_hash/world_id/q/status/stopped/
theory_clauses/trace/claim_only/assumption_entail/assumption_refute
```

### 7.9 判定顺序

```text
结构 -> 哈希 -> 输入矛盾 -> theory 阶段 -> entail 阶段 -> refute 阶段
```

### 7.10 测试

19 项测试全部存在并通过，覆盖指定正向、负向、预算、纯度、授权和夹具。

## 独立补测

在 19 项之外补跑：

```text
重复/乱序 fact + rule hash       一致
初始节点表超限                   unconfirmable，trace 空
负 q                             refuted，assumption 正确
大写 facts_hash                  空证明 unknown
空世界零预算                     unconfirmable
```

未发现规范偏差。

## 残余边界

```text
仅有限命题闭世界，不是一阶搜索
Proof 是快照绑定主张，不是独立密码学信任根
未接入 tick/流/档位/审计链
未实现模块级单例/可逆对账/单一中心
未部署；未写部署清单；无 LICENSE
跨进程锁/操作者身份认证仍为既有边界
Windows 原生 POSIX 依赖仍未解决
L1 完整完成仍需第三方复核且无未解决异议
全项目完成未声明
```

## 判定

```text
HEAD/AGENTS/MANIFEST-L1        PASS
既有跟踪文件零修改             PASS
L1 定向 19/19                  PASS
Linux 全量 310/310             PASS（1既有skip）
audit_chain 129                PASS
demo/followers                 PASS
proof 夹具字节/SHA-256         PASS
Windows errors 均既有 fcntl    PASS（非 L1）
无授权/无盘写/无模块状态        PASS
L1 完成/第三方/部署            NOT DECLARED
```

## 签字

**DSH 对 L1 目标实现签字：ACCEPT。**

仅覆盖有限命题闭世界判定、证明、预算、纯度和指定测试；不覆盖一阶搜索、tick 接入、部署、许可证、跨平台 POSIX、独立信任根或全项目完成。L1 完成仍需第三方复核无未解决异议。

- 审计方：DSH（DeepSeek Harness）
- 时间：2026-12-13
