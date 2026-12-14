# L7 实现交接：封闭性证明与核对

日期：2026-12-13

**这是 L7 实现交付，等待 DeepSeek 审计。未签字，不声明 L7 已完成，不声明拉普拉斯躯体已完成，不构成部署许可。**

## 1. 范围

```text
工作目录   prigogine-demon-l1
HEAD       527765379a57202b581db58448b71baf964e664b
AGENTS     07d041fd7c1fee9f4b548c85621959c57d57184e5e35a52f5ec3a4f116c0f90c
```

开工前已核对提示词列出的 40 个基线文件哈希，40/40 匹配。L1–L6 各自只在声明范围内被接受，不扩大到 L7 或部署。

本轮只新增实现与测试：

- `prigogine-demon/prigogine/laplace/closedness.py`
- `prigogine-demon/tests/test_laplace_l7.py`

另新增本交接与 `MANIFEST-L7.sha256`。未修改 L1–L6 的实现、测试、交接、清单、签字件或第三方复核包。

`closedness_proof(...)` 通过已接受的 `declare` 取得声明，再把 `world_id`、两个内容哈希、q 和三个预算编码为无尾随换行的典范 JSON 字节。`attest(...)` 先重新声明，再逐字节核对封闭性证明，匹配后才以声明出的世界调用 `recheck`。

封闭性证明是可检查的字节，不是 bool，也不是授权。核对通过仍是主张，不表示开放世界已经相信。这是同一程序的复算，不是独立密码学信任根。

## 2. 硬约束与判定对照

| 约束 | 对应测试 |
|---|---|
| 第 7.2／7.8 节：声明、q、预算与内容哈希绑定 | `test_key_fixture_closedness_proof`、`test_changed_query_closedness_is_unknown` |
| 第 7.3 节：封闭性证明与结论均不授权 | `test_attest_does_not_authorize` |
| 第 7.4 节：三个预算写入封闭性证明 | `test_changed_budget_closedness_is_unknown` |
| 第 7.5 节：合法 unknown 保留证明 | `test_contradictory_unknown_pair_attests` |
| 第 7.7 节：纯导入、无盘写、无模块级可变状态 | `test_closedness_import_scan_and_no_disk_write` |
| 集合语义：重排／重复不改变封闭性证明 | `test_reordered_facts_same_closedness` |
| 声明失败返回 None，不继续核对 | `test_declaration_failure_is_none` |
| 非 bytes／非主张类型失败关闭 | `test_non_bytes_closedness_is_unknown`、`test_non_claim_is_unknown` |
| 字节篡改、尾随换行、完整主张变化均拒绝 | `test_trailing_newline_closedness_is_unknown`、`test_changed_claim_is_unknown` |

`test_changed_budget_closedness_is_unknown` 中已先确认：只把世界的 `max_steps` 从 32 改为 64 后，`recheck` 仍等于钥匙主张；篡改封闭性证明中的同一预算后，`attest` 返回空证明的 `unknown` 并保留声明快照。

## 3. 自跑测试输出

实际环境：Windows 10，Python 3.12.16。

### L1–L6 回归

```text
$ cd prigogine-demon
$ python -m unittest tests.test_laplace_l1 -v
Ran 19 tests in 0.032s
OK

$ python -m unittest tests.test_laplace_l2 -v
Ran 9 tests in 0.006s
OK

$ python -m unittest tests.test_laplace_l3 -v
Ran 9 tests in 0.006s
OK

$ python -m unittest tests.test_laplace_l4 -v
Ran 9 tests in 0.006s
OK

$ python -m unittest tests.test_laplace_l5 -v
Ran 11 tests in 0.008s
OK

$ python -m unittest tests.test_laplace_l6 -v
Ran 13 tests in 0.011s
OK
```

### L7 定向

```text
$ python -m unittest tests.test_laplace_l7 -v
...
----------------------------------------------------------------------
Ran 14 tests in 0.011s

OK
```

14 个提示词点名方法全部存在并通过。封闭性证明夹具：

```text
closedness_bytes     251
closedness_sha256    7d1ed5a47c78d49a1b069cd47c3b41a5de78348fa6d337f2c22ea8652316f16e
proof_bytes          1049
proof_sha256         a8b9caa57d9dfdba4cdb9b3b18dd9c58034106c3914f417f7930687d0af891b3
```

封闭性字节与提示词给出的单行 JSON 完全一致，没有尾随换行。

### 全量 tests 回归

```text
$ python -m unittest discover -s tests -v
...
ModuleNotFoundError: No module named 'fcntl'
...
----------------------------------------------------------------------
Ran 333 tests in 72.297s

FAILED (errors=100)
```

100 个错误仍沿既有 POSIX `fcntl` 导入链；全量输出中的 14 个 L7 测试均为 `ok`。未为消除既有 Windows 错误而修改开放世界代码、文档债或演示数据。完整回归仍以 Linux 审计复算为准。

## 4. 改动文件哈希

见根目录 `MANIFEST-L7.sha256`。清单只列本轮两个实现／测试文件和本交接，不列出清单自身；未修改 L1–L6／R12 清单。

## 5. 已知缺口与未做事项

- 返回仍是主张，不决定何时给出快照，也不决定调用方是否相信；核对通过不是开放世界已经相信。
- 封闭性证明是可检查的字节，不是 bool，也不是授权。
- 这是同一程序的复算，不是独立密码学信任根。
- 不从开放世界取材，不接入 tick，不写流，不改档位或审计链。
- 不做一阶搜索，不实现模块级单例、可逆对账或单一中心。
- 不修改 L1–L6 已接受实现、测试、交接、清单、签字件、第三方复核包及其索引。
- 不修改父包导出、pyproject、wheel 过滤或开放世界运行时。
- 不处理第 6 节文档债，不修改 R12 清单、累计索引或既有第三方复核件。
- 不部署，不写部署清单，不选 LICENSE，不做跨进程锁。

L7 仍需 DeepSeek 审计签字，并由第三方复核确认没有未解决异议；测试全绿只是必要条件。

## 6. 平台说明

本轮实际只在 Windows 10／Python 3.12.16 运行，没有 Linux 自跑结果，不能写成 L7 已在 Linux 验证。L7 不使用文件锁、路径、时钟、随机或 POSIX 接口，纯度由 AST 和写盘包装测试检查。钥匙证明哈希与 L1–L6 已接受夹具一致，但 L7 的封闭性证明与核对仍需 Linux 审计侧复跑。
