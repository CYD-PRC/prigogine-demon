# L8 实现交接：世界与封闭性共同核对

日期：2026-12-14

**这是 L8 实现交付，等待 DeepSeek 审计。未签字，不声明 L8 已完成，不声明拉普拉斯躯体已完成，不构成部署许可。**

## 1. 范围

```text
工作目录   prigogine-demon-l1
HEAD       527765379a57202b581db58448b71baf964e664b
AGENTS     07d041fd7c1fee9f4b548c85621959c57d57184e5e35a52f5ec3a4f116c0f90c
```

开工前已核对提示词列出的 46 个基线文件哈希，46/46 匹配。L1–L7 各自只在声明范围内被接受，不扩大到 L8 或部署。

本轮只新增实现与测试：

- `prigogine-demon/prigogine/laplace/corroborate.py`
- `prigogine-demon/tests/test_laplace_l8.py`

另新增本交接与 `MANIFEST-L8.sha256`。未修改 L1–L7 的实现、测试、交接、清单、签字件或第三方复核包。

`prigogine.laplace.corroborate.corroborate(...)` 先按原始内容重新 `declare`，再核验事后世界并按 L6 的字段判断声明同一性，随后用 `closedness_proof` 重算并逐字节比较封闭性证明。两者都一致时才调用 `recheck(declared, claim)`。

世界与封闭性证明可以分开传递，但本次核对同时看见两者。世界预算被换或封闭性证明预算被换，都会返回空证明的 `unknown`，不会被另一侧的单独通过掩盖。

核对通过仍是主张，不表示开放世界已经相信。这是同一程序的复算，不是独立密码学信任根；封闭性证明是可检查字节，不是 bool 或授权。

## 2. 硬约束与判定对照

| 约束 | 对应测试 |
|---|---|
| 第 7.2／7.8 节：声明、快照、q 与预算绑定 | `test_presented_world_budget_change_is_unknown`、`test_closedness_budget_change_is_unknown` |
| 第 7.3 节：共同核对不授权 | `test_corroborate_does_not_authorize` |
| 第 7.5 节：合法 unknown 保留证明 | `test_contradictory_unknown_pair_corroborates` |
| 第 7.7 节：纯导入、无盘写、无模块级可变状态 | `test_corroborate_import_scan_and_no_disk_write` |
| L8 第 3 节第 1 步：声明失败返回 None | `test_declaration_failure_is_none` |
| L8 第 3 节第 2–3 步：类型失败与事后世界核验失败 | `test_non_world_is_unknown`、`test_non_bytes_closedness_is_unknown`、`test_non_claim_is_unknown`、`test_unverified_presented_world_returns_seen` |
| L8 第 3 节第 4 步：世界声明不一致优先拒绝 | `test_presented_world_budget_change_is_unknown` |
| L8 第 3 节第 5–6 步：封闭性证明逐字节一致 | `test_closedness_budget_change_is_unknown`、`test_trailing_newline_closedness_is_unknown` |
| L8 第 3 节第 7 步：双方一致后完整复核主张 | `test_key_fixture_corroborate`、`test_changed_claim_is_unknown` |

前置探针已确认：世界预算改为 64 后，`recheck` 与 `attest` 仍分别通过；`corroborate` 拒绝。封闭性证明预算改为 64 时，`replay` 仍通过；`corroborate` 拒绝。

## 3. 自跑测试输出

实际环境：Windows 10，Python 3.12.16。

### L1–L7 回归

```text
$ cd prigogine-demon
$ python -m unittest tests.test_laplace_l1 -v
Ran 19 tests in 0.032s
OK

$ python -m unittest tests.test_laplace_l2 -v
Ran 9 tests in 0.005s
OK

$ python -m unittest tests.test_laplace_l3 -v
Ran 9 tests in 0.004s
OK

$ python -m unittest tests.test_laplace_l4 -v
Ran 9 tests in 0.004s
OK

$ python -m unittest tests.test_laplace_l5 -v
Ran 11 tests in 0.007s
OK

$ python -m unittest tests.test_laplace_l6 -v
Ran 13 tests in 0.008s
OK

$ python -m unittest tests.test_laplace_l7 -v
Ran 14 tests in 0.007s
OK
```

### L8 定向

```text
$ python -m unittest tests.test_laplace_l8 -v
...
----------------------------------------------------------------------
Ran 15 tests in 0.010s

OK
```

15 个提示词点名方法全部存在并通过。夹具保持：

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
Ran 348 tests in 63.298s

FAILED (errors=100)
```

100 个错误仍沿既有 POSIX `fcntl` 导入链；全量输出中的 15 个 L8 测试均为 `ok`。未为消除既有 Windows 错误而修改开放世界代码、文档债或演示数据。完整回归仍以 Linux 审计复算为准。

## 4. 改动文件哈希

见根目录 `MANIFEST-L8.sha256`。清单只列本轮两个实现／测试文件和本交接，不列出清单自身；未修改 L1–L7／R12 清单。

## 5. 已知缺口与未做事项

- 返回仍是主张，不决定何时给出快照，也不决定调用方是否相信；核对通过不是开放世界已经相信。
- 封闭性证明是可检查字节，不是 bool，也不是授权；共同核对是同一程序复算，不是独立密码学信任根。
- 不从开放世界取材，不接入 tick，不写流，不改档位或审计链。
- 不做一阶搜索，不实现模块级单例、可逆对账或单一中心。
- 不修改 L1–L7 已接受实现、测试、交接、清单、签字件、第三方复核包及其索引。
- 不修改父包导出、pyproject、wheel 过滤或开放世界运行时。
- 不处理第 6 节文档债，不修改 R12 清单、累计索引或既有第三方复核件。
- 不部署，不写部署清单，不选 LICENSE，不做跨进程锁。

L8 仍需 DeepSeek 审计签字，并由第三方复核确认没有未解决异议；测试全绿只是必要条件。

## 6. 平台说明

本轮实际只在 Windows 10／Python 3.12.16 运行，没有 Linux 自跑结果，不能写成 L8 已在 Linux 验证。L8 不使用文件锁、路径、时钟、随机或 POSIX 接口，纯度由 AST 和写盘包装测试检查。夹具哈希与 L1–L7 已接受值一致，但 L8 的共同核对仍需 Linux 审计侧复跑。
