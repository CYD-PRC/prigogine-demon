# 开放世界智能躯体（普里戈金）

本人未部署。这里仍是原型状态。

这是与线上 A、B、C 并行的 Python 原型，不是生产系统，也没有替换现有的 SMMB。分段签字不构成上线许可。

本仓库对应 2026-12-13 累计验收基线所固定的原型。已签字阶段为 R1、R2、R3、R4、R5、R6、R7R2、R8、R9、R10、R11、R12；分段签字不表示全项目完成，也不构成上线许可。

## 状态

- 本人未部署
- 仍是原型状态
- 未部署到 A、B、C
- 不连接、不修改线上 entropy-runtime

## 签字件索引

| 阶段 | DSH 签字报告 | 状态单 |
|---|---|---|
| R1 | `review/DSH-R1-REVIEW-20261211.md` | `review/ATTESTATION-DSH-R1-20261211.md` |
| R2 | `review/DSH-R2-REVIEW-20261211.md` | `review/ATTESTATION-DSH-R2-20261211.md` |
| R3 | `review/DSH-R3-REVIEW-20261212.md` | `review/ATTESTATION-DSH-R3-20261212.md` |
| R4 | `review/DSH-R4-REVIEW-20261212.md` | `review/ATTESTATION-DSH-R4-20261212.md` |
| R5 | `review/DSH-R5-REVIEW-20261212.md` | `review/ATTESTATION-DSH-R5-20261212.md` |
| R6 | `review/DSH-R6-REVIEW-20261212.md` | `review/ATTESTATION-DSH-R6-20261212.md` |
| R7R2 | `review/DSH-R7R2-REVIEW-20261212.md` | `review/ATTESTATION-DSH-R7R2-20261212.md` |
| R8 | `review/DSH-R8-REVIEW-20261213.md` | `review/ATTESTATION-DSH-R8-20261213.md` |
| R9 | `review/DSH-R9-REVIEW-20261213.md` | `review/ATTESTATION-DSH-R9-20261213.md` |
| R10 | `review/DSH-R10-REVIEW-20261213.md` | `review/ATTESTATION-DSH-R10-20261213.md` |
| R11 | `review/DSH-R11-REVIEW-20261213.md` | `review/ATTESTATION-DSH-R11-20261213.md` |
| R12 | `review/DSH-R12-REVIEW-20261213.md` | `review/ATTESTATION-DSH-R12-20261213.md` |

累计索引：`HANDOVER-CURRENT-20261213.md`、`SIGNED-CHAIN-VERIFY-20261213.json`、`CUMULATIVE-REVIEW-INDEX-20261213.json`。

`VERIFICATION-R7R2.json` 是施工方送审时的候选记录；签字结论以 `review/` 中的 DSH 签字件为准。R7 初版未签字，其 `review/DSH-R7-REVIEW-20261212.md` 与状态单保留作为失败谱系。

## 内容

- `prigogine-demon/`：并行 Python 原型的源码、测试和说明
- `AGENTS.md`、`HANDOVER.md`：协作章程与当前交接指针
- `review/`：审计记录
- `reference/`：重构起点的只读现状清单

## 本地测试

完整回归以 Linux 为准。原型依赖 POSIX 的 `fcntl`、`resource` 和 `os.geteuid`；Windows 原生 Python 无法运行大部分测试。

```bash
cd prigogine-demon
python3 -m unittest discover -s tests -v
```

## 已知缺口

- 跨进程锁与操作者协调仍未完成；进程内 RLock 不替代一条链一个写入者。
- `human_initiated` 只是角色标签，不是身份认证。
- 当前没有许可证；本轮未新增或代选 LICENSE。
- 打包已覆盖 `prigogine`、`audit_chain` 和 `followers`。audit_chain 基准／生成工具的 wheel 与 RECORD 清理，以及隔离安装导入，已由 R12 审计签字（`review/DSH-R12-REVIEW-20261213.md`）；源码中的测试与基准文件仍保留。该签字不表示全项目完成，也不构成上线许可。
- Windows 原生 Python 仍不能运行大部分测试。
