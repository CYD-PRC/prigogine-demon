# L4 实现交接：声明、判定与核对的一次纯调用

日期：2026-12-13

**这是 L4 实现交付，等待 DeepSeek 审计。未签字，不声明 L4 已完成，不声明拉普拉斯躯体已完成，不构成部署许可。**

## 1. 范围

```text
工作目录   prigogine-demon-l1
HEAD       527765379a57202b581db58448b71baf964e664b
AGENTS     07d041fd7c1fee9f4b548c85621959c57d57184e5e35a52f5ec3a4f116c0f90c
```

开工前已核对提示词列出的 22 个基线文件哈希，22/22 匹配。L1、L2、L3 各自只在声明范围内被接受，不扩大到 L4 或部署。

本轮只新增实现与测试：

- `prigogine-demon/prigogine/laplace/conclude.py`
- `prigogine-demon/tests/test_laplace_l4.py`

另新增本交接与 `MANIFEST-L4.sha256`。未修改 L1／L2／L3 的实现、测试、交接、清单、签字件或第三方复核包。

`prigogine.laplace.conclude.conclude(...)` 对同一组参数依次调用已接受的 `declare`、`answer`、`check`，返回声明出的世界与核对后的主张。声明失败立即返回 `None`，不继续判定或核对，也不改写为 `unknown` 主张。矛盾事实或空规则仍可声明成功，此时按 L1 返回带快照证明的 `unknown` 主张。

这次返回仍只是世界与主张，不决定何时给出快照，不决定调用方是否相信，也不授权。

## 2. 硬约束与判定对照

| 约束 | 对应测试 |
|---|---|
| 第 7.2／7.8 节：世界与主张绑定同一快照 | `test_conclusion_keeps_declared_world_with_claim` |
| 第 7.3 节：`claim_only`，结论不授权 | `test_key_fixture_conclusion_matches_signed_proof`、`test_conclude_does_not_authorize` |
| 第 7.5 节：矛盾返回 unknown，不折成 None | `test_contradictory_facts_conclude_unknown` |
| 第 7.7 节：纯导入、无盘写、无模块级可变状态 | `test_conclude_import_scan_and_no_disk_write` |
| L4 第 3 节第 1 步：声明失败返回 None，不继续判定 | `test_invalid_conclusion_is_none`、`test_declaration_failure_is_not_an_unknown_claim` |
| L4 第 3 节第 2 步：保留声明世界的顺序与重复项 | `test_conclusion_preserves_input_order` |
| L4 第 3 节第 3–4 步：返回 check 结果且等于 answer 结果 | `test_key_fixture_conclusion_matches_signed_proof`、`test_two_conclusions_identical` |

## 3. 自跑测试输出

实际环境：Windows 10，Python 3.12.16。

### L1／L2／L3 回归

```text
$ cd prigogine-demon
$ python -m unittest tests.test_laplace_l1 -v
...
----------------------------------------------------------------------
Ran 19 tests in 0.016s

OK

$ python -m unittest tests.test_laplace_l2 -v
...
----------------------------------------------------------------------
Ran 9 tests in 0.005s

OK

$ python -m unittest tests.test_laplace_l3 -v
...
----------------------------------------------------------------------
Ran 9 tests in 0.004s

OK
```

### L4 定向

```text
$ python -m unittest tests.test_laplace_l4 -v
...
----------------------------------------------------------------------
Ran 9 tests in 0.004s

OK
```

9 个提示词点名方法全部存在并通过。钥匙夹具仍为：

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
Ran 295 tests in 61.583s

FAILED (errors=100)
```

100 个错误仍沿既有 POSIX `fcntl` 导入链；全量输出中的 9 个 L4 测试均为 `ok`。未为消除既有 Windows 错误而修改开放世界代码、文档债或演示数据。完整回归仍以 Linux 审计复算为准。

## 4. 改动文件哈希

见根目录 `MANIFEST-L4.sha256`。清单只列本轮两个实现／测试文件和本交接，不列出清单自身；未修改 L1／L2／L3／R12 清单。

## 5. 已知缺口与未做事项

- 返回仍是主张，不决定何时给出快照，也不决定调用方是否相信。
- 声明失败返回 `None`，不是 `unknown` 主张。
- 不从开放世界的流、档位或审计链取材，不接入 tick，不写流，不授权。
- 不做一阶搜索，不实现模块级单例、可逆对账或单一中心。
- 不修改 L1／L2／L3 已接受实现、测试、交接、清单、签字件、第三方复核包及其索引。
- 不修改父包导出、pyproject、wheel 过滤或开放世界运行时。
- 不处理第 6 节文档债，不修改 R12 清单、累计索引或既有第三方复核件。
- 不部署，不写部署清单，不选 LICENSE，不做跨进程锁。

L4 仍需 DeepSeek 审计签字，并由第三方复核确认没有未解决异议；测试全绿只是必要条件。

## 6. 平台说明

本轮实际只在 Windows 10／Python 3.12.16 运行，没有 Linux 自跑结果，不能写成 L4 已在 Linux 验证。L4 不使用文件锁、路径、时钟、随机或 POSIX 接口，纯度由 AST 和写盘包装测试检查。钥匙证明哈希与 L1–L3 已接受夹具一致，但 L4 的组合调用仍需 Linux 审计侧复跑。
