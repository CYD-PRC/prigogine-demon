# 普利高津妖超级智能躯体（并行 Python 原型）

本人未部署。这里仍是原型状态。

这是与线上 A、B、C 并行的 Python 原型，不是生产系统，也没有替换现有的 SMMB。

本仓库对应 2026-12-12 累计验收基线所固定的原型，已签字阶段为 R1、R2、R3、R4、R5、R6、R7R2。该基线用于后续对照，不表示全项目完成，也不构成上线许可。

## 状态

- 本人未部署
- 仍是原型状态
- 未部署到 A、B、C
- 不连接、不修改线上 entropy-runtime

## 内容

- `prigogine-demon/`：并行 Python 原型的源码、测试和说明
- `AGENTS.md`、`HANDOVER.md`：协作章程与交接说明
- `review/`：审计记录
- `reference/`：重构起点的只读现状清单

## 本地测试

```bash
cd prigogine-demon
python3 -m unittest discover -s tests -v
```
