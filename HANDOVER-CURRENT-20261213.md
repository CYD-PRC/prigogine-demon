# Prigogine’s demon 累计交接：R1–R12 已分段验收

日期：2026-12-13

## 当前结论

```text
原型及打包文件基线      267
已签字阶段             R1、R2、R3、R4、R5、R6、R7R2、R8、R9、R10、R11、R12
签字报告／状态单        24/24 哈希匹配
第三方累计复核          待进行
全项目完成              不声明
生产部署                无
原始 D 盘工作区          未修改
```

本交接只固化已签字切片，不将分段 ACCEPT 扩大为全链真实性、跨进程安全、许可证确认或全项目完成。

## 阶段范围

| 阶段 | 已签字范围 |
|---|---|
| R1 | 决定／完成绑定、own+blocking、进程内 tick 锁、坏行 fail-closed |
| R2 | self-hash／prev_hash、紧凑记录、旧 base fixture、45 万事件性能 |
| R3 | 可见中间 event_id 空洞检测 |
| R4 | checkpoint 存在时的只读事件计数与尾哈希锚点 |
| R5 | 人工复核待办、失败恢复、去重、非 offer／非授权 |
| R6 | 自有流旧 seen 主动回填 |
| R7R2 | 人工关闭／重发及同 stream root 进程内并发原子性 |
| R8 | EventStream 共享写锁、锁顺序、可丢弃人工索引 |
| R9 | wheel 内容、干净安装导入、兼容导出 |
| R10 | `test_*.py` 及 RECORD 同步清理 |
| R11 | followers 测试辅助目录及 RECORD 清理 |
| R12 | audit_chain 基准／生成工具及 RECORD 清理，保留 legacy_load |

R7 初版未签字，其 CHANGES REQUIRED 与 R7R2 修复谱系均保留。

## 当前最终回归（DSH 独立复算）

```text
tests                  291/291 OK（1 项既有跳过）
audit_chain            129/129 OK
demo                   ALL CHECKS PASSED
followers              9/9、6/6、7/7 OK
```

带锚 45 万事件性能由 DSH 在 R4 独立复算：

```text
events                 450,000
elapsed_s              12.497213
max_rss_kib            189,000
RLIMIT_AS              512 MiB
source_unchanged       true
anchor_present         true
anchor_unchanged       true
```

## 当前包

```text
PRIGOGINE-AUDIT-BENCH-R12-20261213.zip
SHA-256 0dccf8c3dabb2bf47bf8c3cd58e1491f8aef1f0002ab93053686b2640d9351d8

MANIFEST-R12.sha256
SHA-256 bfc89cd4cd9d6e910c50a518d53cf50fda868715fab59718682b149116fa9043
```

最终 wheel：

```text
prigogine_demon-0.1.0-py3-none-any.whl
SHA-256 7276d667031a4a57ede6fd40d77bc973e52d6609232b612da6eb6d3e3ad719c2
entries 25
```

累计包内嵌 R12 源码包和 wheel，可用于独立复核。

## 仍未覆盖／有意保留的边界

- checkpoint 不是独立密码学信任根；链与 checkpoint 同时替换无法识别。
- 无锚分支没有尾部真实性保证；自有流删除造成的记忆丢失仍在。
- 所有 RLock 仅进程内有效；跨进程仍要求一条链一个写入者／单操作者。
- human_initiated 是角色标签，不是身份认证。
- 多待办批量协调和自动重发未实现。
- 没有新增或代选 LICENSE。
- Windows 原生 Python 仍受 POSIX 的 fcntl、resource、os.geteuid 限制。
- 源码中的测试与基准文件保留，仅 wheel 被过滤。

## 完成定义

按 AGENTS.md，测试全绿只是必要条件。当前声明范围已有 DSH 签字，但累计第三方复核尚未完成，因此不标记全项目完成。
