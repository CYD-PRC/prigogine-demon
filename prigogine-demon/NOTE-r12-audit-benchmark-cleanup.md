# R12：audit_chain 基准／生成工具清理

日期：2026-12-13

本轮只修改并行 Python 原型的打包产物，未部署 A/B/C，未提交或推送。

## 清理范围

从 wheel 及 RECORD 中移除以下仅用于基准、指纹、恢复验证和合成数据生成的工具：

- `audit_chain/bench.py`
- `audit_chain/bench_fingerprint.py`
- `audit_chain/bench_mmr.py`
- `audit_chain/bench_resume.py`
- `audit_chain/gen_chain.py`

共 5 个文件。依赖检查确认它们只被演示和测试调用，不被运行时模块导入。`legacy_load.py` 不在清理范围内。

## 结果

```text
最终 wheel entries   25
wheel bytes          96034
wheel SHA-256        7276d667031a4a57ede6fd40d77bc973e52d6609232b612da6eb6d3e3ad719c2
```

全部运行时文件和源码测试保留，隔离安装导入通过。过滤逻辑仍由 `review/strip_wheel_tests.py` 同步处理 RECORD。

## 边界

- 跨进程锁、身份认证、自动重发、审计信任根、许可证和 Windows POSIX 依赖不变。
- R12 尚未经 DeepSeek 审计签字，不构成上线许可。
