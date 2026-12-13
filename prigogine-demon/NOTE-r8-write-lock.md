# R8：同一条流的进程内写入临界区与可丢弃人工索引

日期：2026-12-13

本轮只修改并行 Python 原型，未部署 A/B/C，未修改原始交接目录。

## EventStream 写入锁

`EventStream` 按解析后的 stream root 共享一把进程内 RLock。相同 root 的不同实例获得同一个锁对象；不同 root 不共享。

- `append` 和 `create_store` 使用该锁。
- 分段滚动中的“看大小→必要时开新段→追加”处于同一临界区。
- 锁顺序固定为 tick 锁 → EventStream 写入锁。
- BodyLoop 的 tick 锁保留，tick、人工裁决、`offer_work`、`pull_peers` 与 `LocalBody.tick` 的扫描和追加均在各自 tick 临界区完成。
- 不引入跨进程锁，不宣称跨进程互斥；一条链一个写入者／单操作者仍是外部纪律。

负向对照直接断言同 root 的锁对象相同；退回实例级锁时该断言失败。另一个测试记录实际获取顺序为 tick→write。

## 可丢弃人工裁决索引

人工裁决使用 `(签名, entries)` 本地缓存。签名由 segment 的 dev/inode/size/mtime_ns 组成。

- 签名不变且条目结构有效时复用索引，避免每次全流扫描。
- 签名变化、索引缺失、损坏或结构异常时丢弃并从流重扫。
- 扫描过程中签名变化则 fail-closed，不使用该索引。
- 索引不写入审计链，也不成为裁决是否已经发生的权威；流上的事件才是权威。

删除或损坏索引后，重复裁决仍返回 `already_resolved`，不会新增 resolution。

## 不变边界

- append-only、fail-closed、坏尾完整性错误、结果不授权、未知档位拒绝均不放宽。
- 跨进程协调、`human_initiated` 身份认证、批量协调、自动重发、许可证、Windows POSIX 依赖和打包清单仍是已知缺口。
- R8 尚未经 DeepSeek 审计签字，不构成上线许可。
