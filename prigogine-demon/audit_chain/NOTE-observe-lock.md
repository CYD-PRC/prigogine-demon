# 切片 19：observe_cross_checked_gear 不再新建锁文件（仅 box）

改动：`audited_decision.py`
- 去掉 `open(appender.lock_path, "a")`，这个写法在锁文件不存在时会新建空文件。
- 锁文件存在：用 `os.open(..., O_RDONLY)` 只读打开，取 `LOCK_SH`，然后读取。读完后比较锁路径的 inode 和已加锁 fd 的 inode；不一致就返回 `(None, "lock_replaced_during_observe")`。
- 锁文件不存在：不创建锁。读取前后各取一次 stat 快照，范围包括 base、各 segment、审计 checkpoint、state.json、segment 目录列表和锁文件。快照项为 dev、ino、size、mtime_ns、ctime_ns。
  - 文件有变化，锁也没出现 → `(None, "no_lock_snapshot_unstable")`
  - 锁出现了 → 改走加锁路径重读，最多 3 次；仍不稳定 → `no_lock_snapshot_unstable`
- 任何异常 → `(None, "observe_failed:...")`

局限（如实说明）：无锁时的快照只比较 stat。如果有人在读取期间原地改写内容，同时保持 size 不变、并还原 mtime/ctime，这种改写检测不到。

测试：`test_observe_gear.py`，共 17 个（切片 18 的 9 个 + 本切片 8 个），全部通过。
- 锁不存在时不会被创建，一致时返回 2
- 锁不存在且 checkpoint 落后：仍返回未知
- 无锁且读取期间 checkpoint 被改：`no_lock_snapshot_unstable`
- 无锁但锁出现：改走加锁重读，返回 2
- 锁反复出现/消失：未知
- 已有锁被别的进程以 LOCK_EX 持有时，observe 会等待；释放后返回 2
- 已有锁时，链和 checkpoint 的字节、mtime、inode 都不变，锁文件本身也不变
- 读取期间锁被替换：`lock_replaced_during_observe`
