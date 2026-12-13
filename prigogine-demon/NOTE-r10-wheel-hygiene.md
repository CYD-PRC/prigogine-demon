# R10：wheel 测试条目清理

日期：2026-12-13

本轮只修改并行 Python 原型的打包产物，未部署 A/B/C，未提交或推送。

## 方法

`build_py` 会把 `test_*.py` 当作 Python 模块纳入 wheel，普通 `global-exclude` 不能覆盖这些模块。R10 在 wheel 构建后执行确定性过滤：

- 删除文件名以 `test_` 开头的模块条目。
- 同步删除 `.dist-info/RECORD` 中对应记录，保持 wheel 清单一致。
- 保留所有运行时模块、dist-info 元数据和兼容导出。

过滤脚本为 `review/strip_wheel_tests.py`。

## 结果

```text
移除测试模块          17
最终 wheel entries   39
wheel bytes          115479
wheel SHA-256        69aebd37fe69a44c60507029ac9c600df25fc7843506ae2e25424519e31026ed
```

最终 wheel 不含任何 `test_*.py` 条目，RECORD 中也没有测试模块路径。干净安装后，prigogine、audit_chain、followers 及兼容导出导入全部通过。

## 边界

- 测试仍完整保留在源码树中，不修改测试实现或运行行为。
- 跨进程锁、身份认证、自动重发、审计信任根、许可证和 Windows POSIX 依赖不变。
- R10 尚未经 DeepSeek 审计签字，不构成上线许可。
