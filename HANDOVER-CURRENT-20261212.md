# Prigogine’s demon 累计交接：R1–R6、R7R2 已分段验收

日期：2026-12-12

## 当前结论

```text
原型文件基线             146
DSH 已签字阶段           R1、R2、R3、R4、R5、R6、R7R2
第三方累计复核           待进行
全项目完成               不声明
生产部署                 无
原始 D 盘工作区           未修改
```

本交接把已签字切片固化成一个可复核基线，不将分段 ACCEPT 扩大为全链真实性、跨进程安全或全项目完成。

## 阶段范围

| 阶段 | 已签字范围 |
|---|---|
| R1 | 跨 item/body 决定绑定、done 链接、own+blocking、进程内 tick 锁、坏行 fail-closed |
| R2 | 恢复扫描 self-hash／prev_hash、紧凑记录、旧 base fixture、45 万事件性能 |
| R3 | 可见中间 event_id 空洞检测 |
| R4 | checkpoint 存在时的只读事件计数与尾哈希锚点 |
| R5 | unconfirmable/item_unknown 人工待办、顺序、失败恢复、去重、非 offer／非授权 |
| R6 | 自有流旧 seen 主动回填，不依赖同伴重读 |
| R7R2 | 人工关闭／重发及进程内同 stream root 并发原子性 |

R7 初版因并发双 resolution 未签字；R7R2 修复后签字。两份审计谱系均保留。

## 当前最终回归（DSH 独立复算）

```text
tests                  284/284 OK（1 项既有跳过）
audit_chain            129/129 OK
demo                   ALL CHECKS PASSED
followers              9/9、6/6、7/7 OK
R7R2 顺序＋并发定向     9/9 OK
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

## 当前包与清单

```text
PRIGOGINE-HUMAN-RESOLUTION-R7R2-20261212.zip
SHA-256 fc4009c72472511de2d681784ea92f5eea114e3437af1138f3819f4971acc8d5

MANIFEST-R7R2.sha256
SHA-256 8cdff73a22091577ef0777eea5d211512c9ce9d0905f36dc2dc20ec3e7a0f2ec
```

累计包内嵌上述 R7R2 源码包，因此第三方只需使用累计包即可重建当前基线。

## 仍未覆盖／有意保留的边界

- checkpoint 不是独立密码学信任根；链与 checkpoint 同时替换无法识别。
- 无锚分支没有尾部真实性保证；自有流删除造成的记忆丢失仍在。
- 所有 RLock 仅进程内有效；跨进程仍要求一条链一个写入者／单操作者。
- human_initiated 是角色标签，不是身份认证。
- 多待办批量协调和自动重发未实现。
- Windows 原生 POSIX 依赖未改。
- 其他原始交接中明确接受的局部记忆丢失与无中心设计不变。

## 完成定义

按 AGENTS.md，测试全绿只是必要条件。当前每个声明范围已有 DSH 签字，但累计第三方复核尚未完成；因此本交接不标记全项目完成。
