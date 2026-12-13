# R11：followers 测试辅助目录清理

日期：2026-12-13

本轮只修改并行 Python 原型的打包产物，未部署 A/B/C，未提交或推送。

## 清理范围

在 R10 的 `test_*.py` 过滤基础上，进一步从 wheel 及 RECORD 中排除这些仅用于测试、验证和基准的目录：

- `followers/tests/`
- `followers/real_apply/`
- `followers/proof_window/`
- `followers/bench/`

移除 9 个辅助文件，包括 `synth.py`、`compare_real_apply.py`、`measure_retention.py`、`window_harness.py`、`memory_bench.py` 等。没有删除或修改源码树中的对应文件。

## 结果

```text
R10 已移除 test_*.py      17
R11 新增移除辅助文件       9
最终 wheel entries        30
wheel bytes               102134
wheel SHA-256             d26fe43e1d202dc7c942059fdd79b65065be3a7ec75e8c696f6b0653ddabccce
```

所有运行时文件仍保留，隔离安装导入通过。过滤逻辑位于 `review/strip_wheel_tests.py`，并同步清理 RECORD 中的对应条目。

## 边界

- `audit_chain` 中的基准／生成工具不在本轮清理范围内。
- `followers/source-b/` 的参考实现和运行时 `follower_streaming.py`、`streaming_apply.py` 保留。
- 跨进程锁、身份认证、自动重发、审计信任根、许可证和 Windows POSIX 依赖不变。
- R11 尚未经 DeepSeek 审计签字，不构成上线许可。
