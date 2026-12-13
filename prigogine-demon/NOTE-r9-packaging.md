# R9：打包覆盖与顶层兼容导出

日期：2026-12-13

本轮只修改并行 Python 原型及其打包元数据，未部署 A/B/C，未提交或推送。

## 包发现

`pyproject.toml` 现在使用：

```toml
[tool.setuptools]
py-modules = ["smmb_mind_contract", "streaming_apply"]

[tool.setuptools.packages.find]
include = ["prigogine*", "audit_chain*", "followers*"]
namespaces = true
```

`audit_chain` 和 `followers` 没有 `__init__.py`，按命名空间包发现。`prigogine`、audit_chain、followers 及两个顶层兼容模块均在最终 wheel 中核对存在。

## 顶层兼容导出

- `smmb_mind_contract.py` 从 `followers/source-b/smmb_mind_contract.py` 加载原实现。
- `streaming_apply.py` 从 `followers/streaming_apply.py` 加载原实现。
- 导出器只转发公共名称，不复制实现；加载前注册到 `sys.modules`，保证 dataclass 正常构造。

这些文件只解决安装后的既有顶层导入，不改变 follower 行为或授权语义。

## 验证

- `pip wheel . --no-deps --no-build-isolation` 构建成功。
- 最终 wheel 隔离安装后，以下导入均通过：`prigogine`、`audit_chain`、`followers`、`followers.follower_streaming`、`smmb_mind_contract`。
- `tests.test_packaging_r9` 固定 `authority_digest` 和 `ApplyStats` 的兼容导入。
- 全部原型测试、audit_chain、demo 和 followers 回归通过。

构建缓存曾导致新增测试文件未进入 wheel，清理 staging 的 egg-info/build 后重新核对；最终 wheel 不需要包含顶层 `tests/` 测试包。

## 边界

- 跨进程锁、身份认证、自动重发、许可证、Windows POSIX 依赖和审计信任根不变。
- R9 尚未经 DeepSeek 审计签字，不构成上线许可。
