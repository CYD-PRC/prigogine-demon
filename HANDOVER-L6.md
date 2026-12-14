# L6 实现交接：原始声明内容的对照回放

日期：2026-12-13

**这是 L6 实现交付，等待 DeepSeek 审计。未签字，不声明 L6 已完成，不声明拉普拉斯躯体已完成，不构成部署许可。**

## 1. 范围

```text
工作目录   prigogine-demon-l1
HEAD       527765379a57202b581db58448b71baf964e664b
AGENTS     07d041fd7c1fee9f4b548c85621959c57d57184e5e35a52f5ec3a4f116c0f90c
```

开工前已核对提示词列出的 34 个基线文件哈希，34/34 匹配。L1–L5 各自只在声明范围内被接受，不扩大到 L6 或部署。

本轮只新增实现与测试：

- `prigogine-demon/prigogine/laplace/replay.py`
- `prigogine-demon/tests/test_laplace_l6.py`

另新增本交接与 `MANIFEST-L6.sha256`。未修改 L1–L5 的实现、测试、交接、清单、签字件或第三方复核包。

`prigogine.laplace.replay.replay(...)` 先按原始内容重新 `declare`，再核验事后世界，并比较 `world_id`、q、三个预算和两个内容哈希；只有声明内容一致时才调用 `recheck(world, claim)`。事实与规则按集合比较，不用对象整体相等误判顺序差异。

声明失败返回 `None`，不继续看世界或主张。其他失败均返回 `LaplaceClaim`。预算被换时，即使证明字节不变，也会因声明不一致返回空证明的 `unknown`。

对照通过仍是主张，不表示开放世界已经相信。这是同一程序的复算，不是独立密码学信任根，也不决定快照时机或授权。

## 2. 硬约束与判定对照

| 约束 | 对应测试 |
|---|---|
| 第 7.2／7.8 节：声明内容、快照与证明绑定 | `test_changed_contents_are_unknown`、`test_changed_query_is_unknown` |
| 第 7.3 节：回放结论不授权 | `test_replay_does_not_authorize` |
| 第 7.4 节：三个预算属于声明对照 | `test_changed_budget_is_unknown` |
| 第 7.5 节：合法 unknown 保留证明 | `test_contradictory_unknown_pair_replays` |
| 第 7.7 节：纯导入、无盘写、无模块级可变状态 | `test_replay_import_scan_and_no_disk_write` |
| L6 第 3 节第 1 步：声明失败返回 None | `test_declaration_failure_is_none` |
| L6 第 3 节第 2–3 步：类型／世界核验失败 | `test_non_claim_is_unknown`、`test_unverified_world_has_empty_proof` |
| L6 第 3 节第 4 步：集合语义，比较 q、预算与哈希 | `test_reordered_facts_still_replay`、`test_changed_budget_is_unknown` |
| L6 第 3 节第 6 步：声明一致后完整复核主张 | `test_key_fixture_contents_replay`、`test_changed_claim_is_unknown` |

`test_changed_budget_is_unknown` 中已先确认：`max_steps` 从 32 改为 64 后，`recheck(changed_world, claim)` 仍等于钥匙主张；随后 `replay` 按预期返回空证明的 `unknown`。

## 3. 自跑测试输出

实际环境：Windows 10，Python 3.12.16。

### L1–L5 回归

```text
$ cd prigogine-demon
$ python -m unittest tests.test_laplace_l1 -v
Ran 19 tests in 0.027s
OK

$ python -m unittest tests.test_laplace_l2 -v
Ran 9 tests in 0.006s
OK

$ python -m unittest tests.test_laplace_l3 -v
Ran 9 tests in 0.005s
OK

$ python -m unittest tests.test_laplace_l4 -v
Ran 9 tests in 0.005s
OK

$ python -m unittest tests.test_laplace_l5 -v
Ran 11 tests in 0.008s
OK
```

### L6 定向

```text
$ python -m unittest tests.test_laplace_l6 -v
...
----------------------------------------------------------------------
Ran 13 tests in 0.011s

OK
```

13 个提示词点名方法全部存在并通过。钥匙夹具仍为：

```text
facts_hash   1e0a0a9692ed3a5e135c9ff5210f97ed7afa38e94b46b5c5090fe658c7e5650d
rules_hash   f9db08485ddc1ee18385f1610c08ceb3f201466bb585eff9144e5071030349cf
status       entailed
proof_bytes  1049
proof_sha256 a8b9caa57d9dfdba4cdb9b3b18dd9c58034106c3914f417f7930687d0af891b3
```

### 全量 tests 回归

```text
$ python -m unittest discover -s tests -v
...
ModuleNotFoundError: No module named 'fcntl'
...
----------------------------------------------------------------------
Ran 319 tests in 65.476s

FAILED (errors=100)
```

100 个错误仍沿既有 POSIX `fcntl` 导入链；全量输出中的 13 个 L6 测试均为 `ok`。未为消除既有 Windows 错误而修改开放世界代码、文档债或演示数据。完整回归仍以 Linux 审计复算为准。

## 4. 改动文件哈希

见根目录 `MANIFEST-L6.sha256`。清单只列本轮两个实现／测试文件和本交接，不列出清单自身；未修改 L1–L5／R12 清单。

## 5. 已知缺口与未做事项

- 返回仍是主张，不决定何时给出快照，也不决定调用方是否相信；对照通过不是开放世界已经相信。
- 这是同一程序的复算，不是独立密码学信任根。
- 不从开放世界取材，不接入 tick，不写流，不改档位或审计链，不授权。
- 不做一阶搜索，不实现模块级单例、可逆对账或单一中心。
- 不修改 L1–L5 已接受实现、测试、交接、清单、签字件、第三方复核包及其索引。
- 不修改父包导出、pyproject、wheel 过滤或开放世界运行时。
- 不处理第 6 节文档债，不修改 R12 清单、累计索引或既有第三方复核件。
- 不部署，不写部署清单，不选 LICENSE，不做跨进程锁。

L6 仍需 DeepSeek 审计签字，并由第三方复核确认没有未解决异议；测试全绿只是必要条件。

## 6. 平台说明

本轮实际只在 Windows 10／Python 3.12.16 运行，没有 Linux 自跑结果，不能写成 L6 已在 Linux 验证。L6 不使用文件锁、路径、时钟、随机或 POSIX 接口，纯度由 AST 和写盘包装测试检查。钥匙证明哈希与 L1–L5 已接受夹具一致，但 L6 的声明内容回放仍需 Linux 审计侧复跑。
