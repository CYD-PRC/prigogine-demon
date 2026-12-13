# 交接：普利高津妖躯体原型（截至切片 40）

交接时间：2026-12-11（Asia/Shanghai）
交出方：Grok Bot（Haro）
接收方：Kimi 施工，DeepSeek 审计，Grok Bot 与用户做第三方复核

## 1. 范围

这是在 Grok Bot 的电脑上并行开发的 Python 原型，用来把 entropy-runtime 从拉普拉斯妖（全状态、可逆对账、单一中心）改成普利高津妖（开放系统，靠不可逆流动维持秩序）。线上 A/B/C 没有改动，原型也没有部署。

本轮只做交接，没有改原型代码。切片 40 之后计划的下一步（分段里出现坏行或没写完的最后一行时，按无法确认处理）**没有开始**。

## 2. 目录

- `AGENTS.md`：本工作区的协作章程。
- `HANDOVER.md`：本文件。
- `MANIFEST.sha256`：逐文件 sha256，交接的同一性以此为准。
- `prigogine-demon/`：原型全部源码、测试、说明。
  - `prigogine/`：内核（事件流、派生状态、档位、躯体循环、本地躯体、缺席边界）。
  - `audit_chain/`：审计链（流式校验、增量追加、带审计的决定、Merkle 前缀、对账、旁路流）及测试。
  - `followers/`：跟随者流式读取的改造（针对 B 上 follower 日志过大导致的内存耗尽）及测试。
  - `tests/`：躯体原型测试。
  - `examples/demo_tick.py`：演示脚本。
  - `DESIGN.md`、`README.md`、各 `NOTE-*.md`：设计与每个切片的说明。
- `reference/`：entropy-runtime 现状清单（`INVENTORY.md`、`PROGRESS-20261210.md`、`BC-20261210.md`）和原协作章程副本。

没有包含的东西：运行测试时生成的数据（`audit_chain/_data`、`audit_chain/tests_append`、`followers/*/_data`，约 1.6 GB，测试会自己重新生成）、`__pycache__`、各切片的备份目录、从服务器拷下来的源码副本。

## 3. 已完成的内容（按切片）

- 事件流只追加；读取不会重建缺失的存储；分段目录缺失或为空都算同伴缺席。
- 档位只由链上的 `GEAR_SWITCH` 推导，并与顶层 `current_gear` 交叉核对，不一致即未知并拒绝。躯体不能写权威事件；本地档位和事件流里的 `gear.set` 都不授权。
- 同伴之间的观察不回声；缺席只在边界变化时记录。
- 工作以 `work.offer` / `work.intake` 流动，没有中心、没有法定人数、没有围栏。
- 切片 33：结果以 `work.result` 流回发送方，发送方记一次 `work.result.seen`；结果不授权。
- 切片 34：一项同伴工作只决定一次。
- 切片 35：已取出但没有结局的工作，在每轮结束时补出结局；已经决定过的只补结果，从未决定的再决定一次。
- 切片 36：切片 35 之前的旧审计决定没有工作编号。可能属于这项工作的旧记录会让补写跳过，不再决定。
- 切片 37：这类认不出的孤儿得到一条明确结局 `unconfirmable`，流回发送方。
- 切片 38：工作内容重建不出来的孤儿，只要 `work.pulled` 写明发送方，就得到 `item_unknown` 结局；已能判定决定过的，写真实结局。
- 切片 39：旧记录只有在别的记录证明它属于另一项工作时才被排除；归属不明或冲突时仍为 `unconfirmable`。
- 切片 40：补写时的审计扫描只读地覆盖基底文件 `events.json`。基底读不到、截断或格式错误时按无法确认处理，本轮跳过，不再决定。

## 4. 自跑结果（在交接副本上，Linux，Python 3.13.5）

```
cd prigogine-demon
python3 -m unittest discover -s tests
  Ran 240 tests ... OK
cd audit_chain && python3 -m unittest discover
  Ran 129 tests ... OK
cd .. && python3 examples/demo_tick.py
  ALL CHECKS PASSED
cd followers
python3 -m unittest discover -s tests
  Ran 9 tests ... OK
python3 -m unittest discover -s real_apply -p 'test_*.py'
  Ran 6 tests ... OK
python3 -m unittest discover -s proof_window -p 'test_*.py'
  Ran 7 tests ... OK
```

这些是交出方自己跑的结果，按写验分离，不能当作审计签字。Windows 上没有跑过。

## 4a. Windows 上的试跑（交接后在 `D:\Prigogine’s demon` 实测，Python 3.14.4）

原型依赖 POSIX 专用模块，**在 Windows 原生 Python 上跑不起来**：

```
python -m unittest discover -s tests
  Ran 198 tests ... FAILED (errors=80)     多数为 ModuleNotFoundError: No module named 'fcntl'
cd audit_chain && python -m unittest discover
  Ran 26 tests ... FAILED (errors=13)      No module named 'fcntl'
python examples/demo_tick.py
  ModuleNotFoundError: No module named 'fcntl'（incremental_append.py 第 22 行）
cd followers
python -m unittest discover -s tests
  Ran 9 tests ... OK
python -m unittest discover -s real_apply -p 'test_*.py'
  FAILED (errors=1)                        No module named 'resource'
python -m unittest discover -s proof_window -p 'test_*.py'
  FAILED (errors=1)                        No module named 'resource'
```

另有一处 `os.geteuid` 在 Windows 上不存在。审计链用 `fcntl` 做文件锁。要在这台机器上复算，需要 WSL 或 Linux；或者由 Kimi 把文件锁改成跨平台实现，改完由 DeepSeek 审计。本轮交接没有改代码。

## 5. 已知缺口

- 分段读取器会跳过坏行和没有换行的最后一行，损坏的分段行可能藏住一条决定，导致第二次决定。这是计划中的下一步，尚未开始。
- 审计扫描不校验哈希链。基底若被换成另一个格式正确的文件，只会读它的内容。
- 曾经有决定的基底如果被删除，会被当作“没有基底”，那些决定看不到。
- 本地工作的旧拒绝，以及没有任何关联记录的旧决定，仍会让孤儿得到 `unconfirmable`。
- 发送方对 `unconfirmable` / `item_unknown` 没有后续处理。
- 接收方或发送方自己的流被清空时，本地记忆随之丢失，可能再次接收或再次记录。没有中心账本。
- 同一进程内的代码仍可伪造 `from_body` 或写入者角色，按已定决定不追。
- 原型依赖 `fcntl`、`resource`、`os.geteuid`，Windows 原生 Python 无法运行大部分测试（见 4a）。
- 审计扫描是线性的。132 MB 基底加 64 MB 分段时，每次补写孤儿约 3.3 秒。

## 6. 建议的下一步

先由 DeepSeek 审计切片 31 到 40 的实现，重点是“不会第二次决定”和“结果不授权”。之后由 Kimi 接着做分段坏行那一步。
