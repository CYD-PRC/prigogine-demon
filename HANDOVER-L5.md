# L5 实现交接：世界与主张的事后复核

日期：2026-12-13

**这是 L5 实现交付，等待 DeepSeek 审计。未签字，不声明 L5 已完成，不声明拉普拉斯躯体已完成，不构成部署许可。**

## 1. 范围

```text
工作目录   prigogine-demon-l1
HEAD       527765379a57202b581db58448b71baf964e664b
AGENTS     07d041fd7c1fee9f4b548c85621959c57d57184e5e35a52f5ec3a4f116c0f90c
```

开工前已核对提示词列出的 28 个基线文件哈希，28/28 匹配。L1–L4 各自只在声明范围内被接受，不扩大到 L5 或部署。

本轮只新增实现与测试：

- `prigogine-demon/prigogine/laplace/recheck.py`
- `prigogine-demon/tests/test_laplace_l5.py`

另新增本交接与 `MANIFEST-L5.sha256`。未修改 L1–L4 的实现、测试、交接、清单、签字件或第三方复核包。

`prigogine.laplace.recheck.recheck(world, claim)` 调用已接受的 `check(world, claim.proof)`，再比较完整主张：状态、`claim_only`、三个快照字段和证明字节必须全部等于重算结果。合法 `unknown` 主张也能复核通过并保留非空证明；任何不一致均返回空证明的 `unknown`，合法世界保留其已核验快照。

复核通过仍是主张，不表示开放世界已经相信。这是同一程序的复算，不是独立密码学信任根，也不决定快照时机或授权。

## 2. 硬约束与判定对照

| 约束 | 对应测试 |
|---|---|
| 第 7.2／7.8 节：完整快照与证明绑定 | `test_changed_snapshot_field_is_unknown`、`test_claim_from_another_snapshot_is_unknown` |
| 第 7.3 节：复核结论不授权 | `test_recheck_does_not_authorize` |
| 第 7.5 节：合法 unknown 不一律判失败 | `test_contradictory_unknown_pair_rechecks` |
| 第 7.7 节：纯导入、无盘写、无模块级可变状态 | `test_recheck_import_scan_and_no_disk_write` |
| L5 第 3 节第 1 步：类型不正确，None 快照 | `test_non_claim_is_unknown` |
| L5 第 3 节第 2–3 步：世界或证明类型未核验，返回 checked | `test_unverified_world_has_empty_proof` |
| L5 第 3 节第 4 步：完整主张相等才通过 | `test_key_fixture_pair_rechecks`、`test_two_rechecks_identical` |
| 状态、快照、证明任一改变均失败关闭 | `test_changed_status_is_unknown`、`test_changed_snapshot_field_is_unknown`、`test_tampered_proof_is_unknown` |

## 3. 自跑测试输出

实际环境：Windows 10，Python 3.12.16。

### L1–L4 回归

```text
$ cd prigogine-demon
$ python -m unittest tests.test_laplace_l1 -v
Ran 19 tests in 0.017s
OK

$ python -m unittest tests.test_laplace_l2 -v
Ran 9 tests in 0.005s
OK

$ python -m unittest tests.test_laplace_l3 -v
Ran 9 tests in 0.005s
OK

$ python -m unittest tests.test_laplace_l4 -v
Ran 9 tests in 0.004s
OK
```

### L5 定向

```text
$ python -m unittest tests.test_laplace_l5 -v
...
----------------------------------------------------------------------
Ran 11 tests in 0.006s

OK
```

11 个提示词点名方法全部存在并通过。钥匙夹具仍为：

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
Ran 306 tests in 61.368s

FAILED (errors=100)
```

100 个错误仍沿既有 POSIX `fcntl` 导入链；全量输出中的 11 个 L5 测试均为 `ok`。未为消除既有 Windows 错误而修改开放世界代码、文档债或演示数据。完整回归仍以 Linux 审计复算为准。

## 4. 改动文件哈希

见根目录 `MANIFEST-L5.sha256`。清单只列本轮两个实现／测试文件和本交接，不列出清单自身；未修改 L1–L4／R12 清单。

## 5. 已知缺口与未做事项

- 返回仍是主张，不决定何时给出快照，也不决定调用方是否相信；复核通过不是开放世界已经相信。
- 这是同一程序的复算，不是独立密码学信任根。
- 不从开放世界取材，不接入 tick，不写流，不改档位或审计链，不授权。
- 不做一阶搜索，不实现模块级单例、可逆对账或单一中心。
- 不修改 L1–L4 已接受实现、测试、交接、清单、签字件、第三方复核包及其索引。
- 不修改父包导出、pyproject、wheel 过滤或开放世界运行时。
- 不处理第 6 节文档债，不修改 R12 清单、累计索引或既有第三方复核件。
- 不部署，不写部署清单，不选 LICENSE，不做跨进程锁。

L5 仍需 DeepSeek 审计签字，并由第三方复核确认没有未解决异议；测试全绿只是必要条件。

## 6. 平台说明

本轮实际只在 Windows 10／Python 3.12.16 运行，没有 Linux 自跑结果，不能写成 L5 已在 Linux 验证。L5 不使用文件锁、路径、时钟、随机或 POSIX 接口，纯度由 AST 和写盘包装测试检查。钥匙证明哈希与 L1–L4 已接受夹具一致，但 L5 的完整主张复核仍需 Linux 审计侧复跑。
