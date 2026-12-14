# L2 实现交接：封闭世界证明复算核对

日期：2026-12-13

**这是 L2 实现交付，等待 DeepSeek 审计。未签字，不声明 L2 已完成，不声明拉普拉斯躯体已完成，不构成部署许可。**

## 1. 范围

```text
工作目录   prigogine-demon-l1
HEAD       527765379a57202b581db58448b71baf964e664b
AGENTS     07d041fd7c1fee9f4b548c85621959c57d57184e5e35a52f5ec3a4f116c0f90c
```

开工前已核对提示词列出的 8 个基线文件哈希，8/8 匹配。L1 已在声明范围内获 DSH ACCEPT、第三方复核无未解决异议并经用户接受；这不扩大到 L2 或部署。

本轮只新增实现与测试：

- `prigogine-demon/prigogine/laplace/check.py`
- `prigogine-demon/tests/test_laplace_l2.py`

另新增本交接与 `MANIFEST-L2.sha256`。没有修改 L1 的 `__init__.py`、`engine.py`、`model.py`、`tests/test_laplace_l1.py`、`HANDOVER-L1.md` 或 `MANIFEST-L1.sha256`。

`prigogine.laplace.check.check(world, proof)` 使用已接受的 `answer(world)` 重算。只有世界核验通过且输入为 `bytes`、证明逐字节一致时，才返回重算得到的原 `LaplaceClaim`。世界合格但证明不匹配时返回 `unknown`、空证明和已核验快照；世界或证明类型不合格时返回 `unknown`、空证明和三个 `None` 快照字段。

该核对是同一程序的复算，不是独立的密码学信任根，也不决定调用方是否相信结论。

## 2. 硬约束与判定顺序对照

| 约束 | 对应测试 |
|---|---|
| 第 2／7.3 节：结论不授权 | `test_check_cannot_enter_server_gear` |
| 第 7.2 节：世界结构与哈希核验失败，空证明且快照为 None | `test_unverified_world_has_empty_proof` |
| 第 7.6 节：沿用冻结类型与 `LaplaceClaim` | `test_key_fixture_proof_checks`、`test_two_checks_identical` |
| 第 7.7 节：纯导入、无盘写、无模块级可变状态 | `test_check_import_scan_and_no_disk_write` |
| 第 7.8 节：证明字节必须绑定同一快照 | `test_proof_from_another_snapshot_is_unknown` |
| L2 第 3 节第 1 步：非 `bytes` 输入按未核验处理 | `test_non_bytes_proof_is_unknown` |
| L2 第 3 节第 2–3 步：重算且逐字节一致，返回原重算结论 | `test_key_fixture_proof_checks`、`test_two_checks_identical` |
| L2 第 3 节第 4 步：篡改、跨快照、尾随换行均失败关闭 | `test_tampered_proof_is_unknown`、`test_proof_from_another_snapshot_is_unknown`、`test_trailing_newline_is_unknown` |

## 3. 自跑测试输出

实际环境：Windows 10，Python 3.12.16。

### L1 回归

```text
$ cd prigogine-demon
$ python -m unittest tests.test_laplace_l1 -v
...
----------------------------------------------------------------------
Ran 19 tests in 0.013s

OK
```

### L2 定向

```text
$ python -m unittest tests.test_laplace_l2 -v
...
----------------------------------------------------------------------
Ran 9 tests in 0.004s

OK
```

9 个提示词点名方法全部存在并通过。钥匙证明仍为：

```text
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
Ran 277 tests in 61.906s

FAILED (errors=100)
```

100 个错误仍沿既有 POSIX `fcntl` 导入链；全量输出中的 9 个 L2 测试均为 `ok`。未为消除既有 Windows 错误而修改开放世界代码、文档债或演示数据。完整回归仍以 Linux 审计复算为准。

## 4. 改动文件哈希

见根目录 `MANIFEST-L2.sha256`。清单只列本轮两个实现／测试文件和本交接，不列出清单自身；未修改 `MANIFEST-L1.sha256` 或 `MANIFEST-R12.sha256`。

## 5. 已知缺口与未做事项

- 核对只是同一 L1 程序的复算，不是独立密码学信任根。
- 不决定调用方是否相信结论，不授权，不接入 tick，不写流，不改档位或审计链。
- 不做一阶搜索，不实现模块级单例、可逆对账或单一中心。
- 不修改 L1 已接受实现、测试、交接、清单、DSH 签字件或第三方复核包及其索引。
- 不修改父包导出、pyproject、wheel 过滤或开放世界运行时。
- 不处理第 6 节文档债，不修改 R12 清单、累计索引或既有第三方复核件。
- 不部署，不写部署清单，不选 LICENSE，不做跨进程锁。

L2 仍需 DeepSeek 审计签字，并由第三方复核确认没有未解决异议；测试全绿只是必要条件。

## 6. 平台说明

本轮实际只在 Windows 10／Python 3.12.16 运行，没有 Linux 自跑结果，不能写成 L2 已在 Linux 验证。

L1 的同一钥匙证明字节哈希此前已由 DSH 在 Linux 独立复算并与 Windows 一致；本轮 Windows 复跑仍得到上述相同值。L2 的 `check` 核对结果尚需 Linux 审计侧复跑，跨平台一致性不在本轮自行标为已验证。L2 不使用文件锁、路径、时钟、随机或 POSIX 接口，纯度由 AST 和写盘包装测试检查。
