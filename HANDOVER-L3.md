# L3 实现交接：封闭世界声明

日期：2026-12-13

**这是 L3 实现交付，等待 DeepSeek 审计。未签字，不声明 L3 已完成，不声明拉普拉斯躯体已完成，不构成部署许可。**

## 1. 范围

```text
工作目录   prigogine-demon-l1
HEAD       527765379a57202b581db58448b71baf964e664b
AGENTS     07d041fd7c1fee9f4b548c85621959c57d57184e5e35a52f5ec3a4f116c0f90c
```

开工前已核对提示词列出的 15 个基线文件哈希，15/15 匹配。L1、L2 各自只在声明范围内被接受，不扩大到 L3 或部署。

本轮只新增实现与测试：

- `prigogine-demon/prigogine/laplace/declare.py`
- `prigogine-demon/tests/test_laplace_l3.py`

另新增本交接与 `MANIFEST-L3.sha256`。未修改 L1／L2 的实现、测试、交接、清单、签字件或第三方复核包。

`prigogine.laplace.declare.declare(...)` 只校验声明输入结构，按第 7.2 节计算事实与规则哈希，并返回新的 `ClosedWorld`。原始事实、规则、顺序和重复项保持不变；不合格输入返回 `None`。事实矛盾或空规则不妨碍声明成功。

**声明成功不是核验成功。** `answer` 与 `check` 仍各自重算哈希。`declare` 不决定何时给出快照，不判定、不核对证明、不决定调用方是否相信，也不授权。

## 2. 硬约束与判定对照

| 约束 | 对应测试 |
|---|---|
| 第 7.2 节：典范 JSON、集合语义、内容哈希 | `test_key_fixture_declaration_matches_l1_hashes`、`test_reordered_facts_have_same_hashes`、`test_duplicate_facts_do_not_change_hash` |
| 第 7.4 节：预算必须为非 bool、非负 int | `test_invalid_declaration_is_none` |
| 第 7.6 节：返回规定的 `ClosedWorld` | `test_key_fixture_declaration_matches_l1_hashes`、`test_two_declarations_identical` |
| 第 7.7 节：纯导入、无盘写、无模块级可变状态 | `test_declare_import_scan_and_no_disk_write` |
| 第 2／7.3 节：声明结果不是授权决定 | `test_declare_does_not_answer_or_authorize` |
| L3 第 3 节第 1 步：非法内容返回 None，不修补输入 | `test_invalid_declaration_is_none` |
| L3 第 3 节第 2 步：事实／规则按集合计算哈希 | `test_reordered_facts_have_same_hashes`、`test_duplicate_facts_do_not_change_hash` |
| L3 第 3 节第 3 步：保留原输入顺序和重复项 | `test_declaration_preserves_input_order`、`test_duplicate_facts_do_not_change_hash` |
| L3 第 3 节第 4 步：矛盾不妨碍声明 | `test_contradictory_facts_can_be_declared` |

## 3. 自跑测试输出

实际环境：Windows 10，Python 3.12.16。

### L1／L2 回归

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
Ran 9 tests in 0.004s

OK
```

### L3 定向

```text
$ python -m unittest tests.test_laplace_l3 -v
...
----------------------------------------------------------------------
Ran 9 tests in 0.004s

OK
```

9 个提示词点名方法全部存在并通过。钥匙声明与证明参考值：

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
Ran 286 tests in 60.181s

FAILED (errors=100)
```

100 个错误仍沿既有 POSIX `fcntl` 导入链；全量输出中的 9 个 L3 测试均为 `ok`。未为消除既有 Windows 错误而修改开放世界代码、文档债或演示数据。完整回归仍以 Linux 审计复算为准。

## 4. 改动文件哈希

见根目录 `MANIFEST-L3.sha256`。清单只列本轮两个实现／测试文件和本交接，不列出清单自身；未修改 `MANIFEST-L1.sha256`、`MANIFEST-L2.sha256` 或 `MANIFEST-R12.sha256`。

## 5. 已知缺口与未做事项

- 声明成功不是核验成功，也不决定何时给出快照。
- 不从开放世界的流、档位或审计链取材，不判定、不核对证明、不决定调用方是否相信。
- 不接入 tick，不写流，不改档位，不授权。
- 不做一阶搜索，不实现模块级单例、可逆对账或单一中心。
- 不修改 L1／L2 已接受实现、测试、交接、清单、签字件、第三方复核包及其索引。
- 不修改父包导出、pyproject、wheel 过滤或开放世界运行时。
- 不处理第 6 节文档债，不修改 R12 清单、累计索引或既有第三方复核件。
- 不部署，不写部署清单，不选 LICENSE，不做跨进程锁。

L3 仍需 DeepSeek 审计签字，并由第三方复核确认没有未解决异议；测试全绿只是必要条件。

## 6. 平台说明

本轮实际只在 Windows 10／Python 3.12.16 运行，没有 Linux 自跑结果，不能写成 L3 已在 Linux 验证。L3 不使用文件锁、路径、时钟、随机或 POSIX 接口，纯度由 AST 和写盘包装测试检查。钥匙证明哈希与 L1／L2 已接受夹具一致，但 L3 的声明行为仍需 Linux 审计侧复跑。
