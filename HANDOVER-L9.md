# L9 实现交接：世界与随附封闭性证明的核对

日期：2026-12-14

**这是 L9 实现交付，等待 DeepSeek 审计。未签字，不声明 L9 已完成，不声明拉普拉斯躯体已完成，不构成部署许可。**

## 1. 范围

```text
工作目录   prigogine-demon-l1
HEAD       527765379a57202b581db58448b71baf964e664b
AGENTS     07d041fd7c1fee9f4b548c85621959c57d57184e5e35a52f5ec3a4f116c0f90c
```

开工前已核对提示词列出的 53 个基线文件哈希，53/53 匹配。L1–L8 各自只在声明范围内被接受，不扩大到 L9 或部署。

本轮只新增实现与测试：

- `prigogine-demon/prigogine/laplace/cohere.py`
- `prigogine-demon/tests/test_laplace_l9.py`

另新增本交接与 `MANIFEST-L9.sha256`。未修改 L1–L8 的实现、测试、交接、清单、签字件或第三方复核包。

`prigogine.laplace.cohere.cohere(world, closedness, claim)` 只接收事后世界、随附封闭性证明和主张，不接收原始内容。它先以 `answer` 核验世界，再用世界自身字段通过 `closedness_proof` 重算随附字节，完全一致后才执行 `recheck`。

随附核对只说明三者彼此一致，不回答事后世界是否属于当初选定的内容；后者仍由 `corroborate` 回答。`cohere` 在任何情况下都返回 `LaplaceClaim`，不返回 `None`。合法 `unknown` 和 `unconfirmable` 均可完整通过并保留原状态与证明。

核对通过仍是主张，不表示开放世界已经相信。这是同一程序复算，不是独立密码学信任根；封闭性证明是可检查字节，不是 bool 或授权。

## 2. 硬约束与判定对照

| 约束 | 对应测试 |
|---|---|
| 第 7.2／7.8 节：世界字段与随附封闭性绑定 | `test_closedness_not_this_world_is_unknown`、`test_presented_world_budget_differs_from_closedness_is_unknown` |
| 第 7.3 节：随附核对不授权 | `test_cohere_does_not_authorize` |
| 第 7.5 节：合法 unknown／unconfirmable 保留状态与证明 | `test_contradictory_unknown_pair_coheres`、`test_unconfirmable_pair_coheres` |
| 第 7.7 节：纯导入、无盘写、无模块级可变状态 | `test_cohere_import_scan_and_no_disk_write` |
| L9 第 3 节第 1 步：精确类型检查 | `test_non_world_is_unknown`、`test_non_bytes_closedness_is_unknown`、`test_non_claim_is_unknown` |
| L9 第 3 节第 2 步：世界核验失败返回 seen，不返回 None | `test_unverified_world_returns_seen_not_none` |
| L9 第 3 节第 3–4 步：用世界自身字段重算封闭性并逐字节比较 | `test_reordered_world_same_closedness`、`test_trailing_newline_closedness_is_unknown` |
| L9 第 3 节第 5 步：随附一致后完整复核主张 | `test_key_fixture_cohere`、`test_changed_claim_is_unknown` |
| 与原始内容对照的边界分离 | `test_self_consistent_other_declaration_coheres` |

前置探针均符合提示词：另一组预算自洽时 `corroborate` 对钥匙内容返回 `unknown`，而 `cohere` 通过；随附证明不属于当前世界时 `replay` 仍通过、`cohere` 拒绝；世界预算与随附证明不一致时 `recheck` 仍通过、`cohere` 拒绝；空 `world_id` 世界以自身字段调用 `corroborate` 返回 `None`，而 `cohere` 返回 `answer` 的核验失败主张。

## 3. 自跑测试输出

实际环境：Windows 10，Python 3.12.16。

### L1–L8 回归

```text
$ cd prigogine-demon
$ python -m unittest tests.test_laplace_l1 -v
Ran 19 tests in 0.024s
OK

$ python -m unittest tests.test_laplace_l2 -v
Ran 9 tests in 0.004s
OK

$ python -m unittest tests.test_laplace_l3 -v
Ran 9 tests in 0.004s
OK

$ python -m unittest tests.test_laplace_l4 -v
Ran 9 tests in 0.004s
OK

$ python -m unittest tests.test_laplace_l5 -v
Ran 11 tests in 0.006s
OK

$ python -m unittest tests.test_laplace_l6 -v
Ran 13 tests in 0.008s
OK

$ python -m unittest tests.test_laplace_l7 -v
Ran 14 tests in 0.009s
OK

$ python -m unittest tests.test_laplace_l8 -v
Ran 15 tests in 0.009s
OK
```

### L9 定向

```text
$ python -m unittest tests.test_laplace_l9 -v
...
----------------------------------------------------------------------
Ran 16 tests in 0.011s

OK
```

16 个提示词点名方法全部存在并通过。夹具保持：

```text
closedness_bytes   251
closedness_sha256  7d1ed5a47c78d49a1b069cd47c3b41a5de78348fa6d337f2c22ea8652316f16e
proof_bytes        1049
proof_sha256       a8b9caa57d9dfdba4cdb9b3b18dd9c58034106c3914f417f7930687d0af891b3
```

### 全量 tests 回归

```text
$ python -m unittest discover -s tests -v
...
ModuleNotFoundError: No module named 'fcntl'
...
----------------------------------------------------------------------
Ran 364 tests in 60.855s

FAILED (errors=100)
```

100 个错误仍沿既有 POSIX `fcntl` 导入链；全量输出中的 16 个 L9 测试均为 `ok`。未为消除既有 Windows 错误而修改开放世界代码、文档债或演示数据。完整回归仍以 Linux 审计复算为准。

## 4. 改动文件哈希

见根目录 `MANIFEST-L9.sha256`。清单只列本轮两个实现／测试文件和本交接，不列出清单自身；未修改 L1–L8／R12 清单。

## 5. 已知缺口与未做事项

- 返回仍是主张，不决定何时给出快照，也不决定调用方是否相信。
- 随附核对通过不说明事后世界是当初选定的内容；该问题仍由 `corroborate` 回答。
- 随附核对不返回 `None`，不是独立密码学信任根；封闭性证明不是 bool 或授权。
- 不从开放世界取材，不接入 tick，不写流，不改档位或审计链。
- 不做一阶搜索，不实现模块级单例、可逆对账或单一中心。
- 不修改 L1–L8 已接受实现、测试、交接、清单、签字件、第三方复核包及其索引、指南、签字链和打包结果。
- 不修改父包导出、pyproject、wheel 过滤或开放世界运行时。
- 不处理第 6 节文档债，不修改 R12 清单、累计索引或既有第三方复核件。
- 不部署，不写部署清单，不选 LICENSE，不做跨进程锁。

L9 仍需 DeepSeek 审计签字，并由第三方复核确认没有未解决异议；测试全绿只是必要条件。完成不是部署许可，两具躯体都完成之前不开始部署准备。

## 6. 平台说明

本轮实际只在 Windows 10／Python 3.12.16 运行，没有 Linux 自跑结果，不能写成 L9 已在 Linux 验证。L9 不使用文件锁、路径、时钟、随机或 POSIX 接口，纯度由 AST 和写盘包装测试检查。夹具哈希与 L1–L8 已接受值一致，但 L9 的随附核对仍需 Linux 审计侧复跑。
