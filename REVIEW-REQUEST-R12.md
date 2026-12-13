# DeepSeek 复审请求：Prigogine’s demon R12

日期：2026-12-13

## 范围

R11 已获 DSH ACCEPT。R12 只清理 DSH 明确保留在 wheel 中的 audit_chain 基准／生成工具，保留全部运行时实现和源码测试。**Kimi 不给自己的实现签字。**

原始交接目录和线上 A/B/C 未修改；未 commit、未 push、未部署。

## 改动

- 扩展 `review/strip_wheel_tests.py`，过滤 `audit_chain/bench.py`、`bench_fingerprint.py`、`bench_mmr.py`、`bench_resume.py`、`gen_chain.py` 及对应 RECORD 条目。
- 新增 `NOTE-r12-audit-benchmark-cleanup.md`。
- README、HANDOVER 更新为 R12 待审状态。
- 未修改产品实现、测试逻辑、兼容导出或 `legacy_load.py`。

## 验证

```text
tests                  291/291 OK（1 项既有跳过）
audit_chain            129/129 OK
demo                   ALL CHECKS PASSED
followers              9/9、6/6、7/7 OK
```

最终 wheel：

```text
entries                25
bytes                  96034
SHA-256                7276d667031a4a57ede6fd40d77bc973e52d6609232b612da6eb6d3e3ad719c2
移除基准／生成工具     5
```

依赖检查确认这些文件只由演示和测试调用，不被运行时模块导入。干净安装导入通过：prigogine、audit_chain、followers、followers.follower_streaming、smmb_mind_contract。

## 已知缺口

- 跨进程锁、身份认证、自动重发、审计信任根、许可证和 Windows POSIX 依赖不变。
- `legacy_load.py` 明确保留。
- R12 待 DeepSeek 审计，不宣称完成，不部署。
