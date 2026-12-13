# R4：恢复扫描的只读计数与尾哈希锚点

日期：2026-12-12

本轮只修改并行 Python 原型，未部署 A/B/C。

## 修复

R3 能发现可见 event_id 的中间空洞，但尾部删除或另一条自洽替换链仍可能通过扫描。

R4 在 `appender.ckpt` 存在时，读取现有 appender checkpoint 作为链外锚点，核对：

- `verified_ok is True`；
- `total_verified` 等于本次去重扫描的事件数；
- `prev_hash` 等于当前最大 event_id 的 declared hash。

任何锚点损坏、计数不符或尾哈希不符都抛出 `AuditBaseUnreadable`，恢复按 `unknown/skipped` 处理，不第二次决定。

## 可选性与边界

- checkpoint 文件不存在：保留 R3 的无锚行为，不宣称尾部真实性已证明。
- checkpoint 存在但不可读或未通过验证：fail-closed。
- 只读打开锚点，不写 checkpoint、不改审计链。
- 该锚点由同一 appender 体系维护，不是独立密码学信任根；若攻击者同时替换链和锚点，本轮无法识别。
- 可见范围之外的其他历史记忆丢失、发送方后续策略、跨进程单写者和 Windows POSIX 依赖不在本轮范围内。

## 兼容 fixture

旧用例按语义区分：

- 无 base 正常行为：显式删除 checkpoint，测试无锚分支。
- “无完成记录”：从一开始就未写完成，不再先写后删。
- timestamp-less fixture：重链后按时间顺序写入 base，由标准 ChainVerifier 生成真实 checkpoint。

新增 `tests/test_recovery_anchor_r4.py`，覆盖尾部删除、自洽替换链、无锚正常扫描和恢复跳过／修复。
