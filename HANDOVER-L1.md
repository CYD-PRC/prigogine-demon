# L1 实现交接：封闭世界智能躯体（拉普拉斯）

日期：2026-12-13

**这是 L1 实现交付，等待 DeepSeek 审计。未签字，不声明 L1 已完成，不构成部署许可。**

## 1. 起点与范围

```text
仓库                 CYD-PRC/prigogine-demon
起点 main            527765379a57202b581db58448b71baf964e664b
工作目录             prigogine-demon-l1（独立克隆）
AGENTS.md SHA-256    07d041fd7c1fee9f4b548c85621959c57d57184e5e35a52f5ec3a4f116c0f90c
AGENTS.md 行数       270，含第 6 节和第 7 节
```

本轮只新增：

- `prigogine-demon/prigogine/laplace/__init__.py`
- `prigogine-demon/prigogine/laplace/model.py`
- `prigogine-demon/prigogine/laplace/engine.py`
- `prigogine-demon/tests/test_laplace_l1.py`
- `prigogine-demon/L1-WINDOWS-FULL-TEST.log`（全量回归原始输出）
- 根目录 `HANDOVER-L1.md` 与 `MANIFEST-L1.sha256`

实现提供 `prigogine.laplace.answer(world: ClosedWorld) -> LaplaceClaim`。输入只接受规定的冻结 dataclass；事实与规则按典范 JSON 重算 SHA-256；按 theory、entail、refute 的固定顺序执行有界有序归结。证明绑定 `world_id`、两个内容哈希和 q。

未修改旧 r8 工作副本、原始 D 盘交接目录或线上 A/B/C。未 commit、未 push、未部署。

## 2. 硬约束对照

| 章程约束 | 对应测试／证据 |
|---|---|
| 第 2 节：未知不授权，结论不是档位 | `test_claim_cannot_enter_server_gear` |
| 第 2 节：不写审计链、不接管开放世界 | `test_import_scan_and_no_module_state`、`test_no_disk_write`；改动仅限上述新增文件 |
| 7.2：封闭输入、典范哈希、核验失败空证明 | `test_missing_hash_is_unknown`、`test_invalid_structure_and_budgets_have_empty_proof` |
| 7.3：`claim_only` 永远为真 | `test_two_calls_identical_proof_bytes`、`test_frozen_types_and_claim_only_construction` |
| 7.4：确定性步数／节点／记忆预算 | `test_budget_exhaustion_is_unconfirmable_without_side_effects`、`test_node_and_memory_budgets_are_deterministic` |
| 7.5：四态区分，矛盾不爆炸 | `test_derived_contradiction_is_unknown`、`test_complementary_facts_are_unknown`、`test_refuted_is_distinct_from_unknown` |
| 7.6：冻结 dataclass 与有限命题子句 | `test_frozen_types_and_claim_only_construction`、`test_invalid_structure_and_budgets_have_empty_proof` |
| 7.7：纯度、单向依赖、无模块级可变状态 | `test_import_scan_and_no_module_state`、`test_no_disk_write` |
| 7.8：证明绑定快照，典范字节无尾随换行 | `test_proof_schema_canonical_bytes_and_assumptions`、`test_changing_a_used_rule_changes_output_bytes` |
| 7.9：固定判定程序与可复算轨迹 | `test_two_calls_identical_proof_bytes`、`test_deleting_a_key_fact_downgrades_entailed_to_unknown`、`test_adding_a_fact_does_not_turn_entailed_into_refuted` |
| 7.10：点名测试方法 | `tests/test_laplace_l1.py` 已全部实现，并增加 7 个补充测试 |

## 3. 自跑测试输出

实际环境：Windows 10，Python 3.12.16。

### L1 定向

```text
$ cd prigogine-demon
$ python -m unittest tests.test_laplace_l1 -v
...
----------------------------------------------------------------------
Ran 19 tests in 0.013s

OK
```

19 项均显示 `ok`，完整逐项输出已在交付回复中给出。

钥匙夹具的 Windows 证明参考值：

```text
status entailed
proof_bytes 1049
proof_sha256 a8b9caa57d9dfdba4cdb9b3b18dd9c58034106c3914f417f7930687d0af891b3
```

### 全量 tests 回归

```text
$ python -m unittest discover -s tests -v
...
ModuleNotFoundError: No module named 'fcntl'
...
----------------------------------------------------------------------
Ran 268 tests in 61.415s

FAILED (errors=100)
```

100 个错误的原始日志均为既有 POSIX `fcntl` 导入失败；完整逐项输出与 traceback 原样保存在 `prigogine-demon/L1-WINDOWS-FULL-TEST.log`。未为消除这些既有平台错误而修改开放世界代码、文档债或演示数据。

## 4. 改动文件哈希

见根目录 `MANIFEST-L1.sha256`。该清单只列 L1 新增交付文件，不列出清单自身；未修改或写入 `MANIFEST-R12.sha256`。

## 5. 已知缺口与未做事项

按第 7.11 节，本轮明确不做：

- 不实现模块级单例、可逆对账或单一中心。
- 不接入 tick，不写流，不改档位。
- 不部署，不写部署准备清单，不代选 LICENSE，不做跨进程锁。
- 不重开 R9–R12 的 wheel／RECORD 边界，不向 wheel 塞入测试或基准。
- 不处理第 6 节文档债，不改 R12 清单、累计索引、`HANDOVER.md`、`HANDOVER-CURRENT-20261213.md` 或既有第三方复核件。

本阶段只覆盖有限命题子句，不做一阶搜索。证明是快照绑定的主张轨迹，不是独立密码学信任根。L1 仍待 DeepSeek 审计与第三方复核。

## 6. 平台说明

Laplace 子包不使用文件锁、路径、时钟、随机或 POSIX 接口；纯度由 AST 与写盘包装测试检查。

实际只在上述 Windows 原生环境运行。`wsl.exe -l -q` 没有返回可用发行版，因此本轮没有 Linux 自跑结果，也没有实测 Windows／Linux 证明字节相同。Windows 钥匙夹具的 `proof_sha256` 已固定，供 Linux 审计侧对同一夹具复算比较；在取得该结果前，跨平台一致性不标为已验证。
