# R2：恢复扫描的只读哈希链校验

日期：2026-12-11

本轮只修改并行 Python 原型，未部署 A/B/C。

## 范围

恢复读取在 base events.json 与 audit-segments 的合并迭代器内增加：

- 每个事件执行 `self_hash_status`，接受有效哈希或既有 legacy termination 形状。
- 保留 `event_id → (16 字节内容摘要、32 字节 prev_hash、32 字节 declared hash)` 的紧凑记录。
- 扫描结束后按 event_id 邻居验证 prev_hash；若存在 event_id 1，其 prev_hash 必须为 GENESIS。
- 同一 event_id 内容相同仍只读一次；内容不同则 fail-closed。
- 坏哈希、断链、不可读文件都转为 `AuditBaseUnreadable`，恢复按 `unknown` 跳过，不第二次决定。

## 为什么不能按文件读取顺序验链

base 可以是包含后段事件的检查点，与较老 segment 重叠。物理上的 base→segment 顺序不一定是时间顺序。实现先流式去重，再按 event_id 邻居验链，兼容切片 40 的旧 fixture，不保留完整事件对象。

base 缺失仍沿用交接时的“没有基底”边界；只有邻居存在的链接才能验证，不伪造锚点。

## 紧凑内存

初版分别维护内容去重表和哈希链接表，45 万事件峰值 253,408 KiB。合并为每事件一条紧凑记录后，峰值 185,568 KiB。时间成本增加，不能把该实现描述成常数内存或无性能开销。

## 反例与兼容性

- 自哈希损坏：恢复跳过，不写结果、不新增决定；修复后只补结果。
- 自哈希正确但 prev_hash 断链：同样 fail-closed。
- 正常链：既有拒绝仍按 `result_only` 补结果。
- legacy termination：继续接受既有豁免形状。
- 旧 base fixture：保留原 timestamp/hash；对刻意删除 timestamp 的用例，在测试 helper 内重算整条 fixture 链，生产读取不放行未重签事件。

新增 `tests/test_recovery_hash_chain_r2.py`，并调整 `tests/test_legacy_base_scan.py` 的 fixture 构造。

## 未解决边界

- 另一条格式正确且自洽的替换链仍不能仅凭哈希识别；需要独立可信锚点，未在本轮引入。
- 基底/自身流删除造成的记忆丢失、发送方后续策略、跨进程单写者约束和 Windows POSIX 依赖保持原状。
- 不引入中心账本、全局 fence、结果授权或检查点写入。
