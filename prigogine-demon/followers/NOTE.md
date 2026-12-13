# B 机 smmb-consensus-follower OOM · 对照补丁原型（未部署）

日期：2026-12-10（CST）。只在本机 `/workspace/prigogine-demon/followers/`，**没有部署到 B，也没有改 A/B/C 上任何文件、没有重启服务**。

## 源码来源
- 经用户 Windows 电脑 `ssh my-server` 只读读取 B 的 `/opt/smmb-consensus/follower.py` 与 `smmb_mind_contract.py`，在本机按原文重写副本。
- sha256 与 B 上一致：
  - follower.py `4400032d74f2c4b09dab973f9eda0e5d1f280159373e6465ff1f857f26a19414`
  - smmb_mind_contract.py `e693ef0f4413098b8538a75219644058535454fe7a01702fea1a47997d73f9d8`
- 21:3x CST（约 21:35）复查：B `smmb-consensus-follower` NRestarts=137（20:43 时为 135）。
- 未读取 .env、令牌、密钥。

## 原问题（follower.py:178-197）
- 每次调用 `LOG.read_text().splitlines()`，把整个 follower-log.jsonl（335 MB，76,925 行）读进内存。
- 启动时调用一次，**每轮轮询（默认 1 秒）再调用一次**，所以即使没有新条目也整文件重读。
- 每应用一条就 `_save_state`，而 follower-state.json 有 10.5 MB。

## 补丁改了什么
文件：`streaming_apply.py`（新模块）、`follower_streaming.py`（follower.py 的补丁副本）、`follower-oom-streaming.patch`（unified diff）。
1. 从字节偏移游标开始逐行读日志，不再整文件读。
2. 游标和状态放在同一个 `follower-state.json` 里（新增键 `apply_cursor`），由同一次原子写（临时文件 + fsync + replace，0600）落盘。
3. 快速路径：日志大小、inode、commit_index 都没变时，不读日志。
4. 保存节奏有上限：每 500 条已应用，或每 2 秒，再加每轮结束时（可用 `SMMB_FOLLOWER_CKPT_ENTRIES` / `SMMB_FOLLOWER_CKPT_SECONDS` 调）。
5. 游标失效时回到 0 重新流式扫描：日志 inode 变了、日志变小、游标不在行首、文件头指纹变了。重扫仍按 `applied_index` 跳过已应用条目。
6. 末尾半行（写入中断）不消费，下一轮再试。

## 保留了什么
- 每行判断与原版一致：空行、坏 JSON 跳过；`idx <= applied_index` 跳过；`idx > commit_index` 跳过（原版是 continue，不是 break，这里也继续往后扫，但游标停在第一条未提交行）；`_apply(entry, commit_index, proofs[str(idx)] or {})` 原样调用；应用成功后才推进 `applied_index`。
- `_apply`、mind contract、sqlite 写入、追加日志、向 leader 拉取和 ack、term/hash 校验都没改。
- 不改授权：没有档位逻辑变化。日志只追加，补丁不写、不截断、不改写日志。
- 原版函数保留为 `_apply_local_committed_legacy`，只用于对照。

## 崩溃窗口
- 两次落盘之间崩溃：已应用但未落盘的条目，重启后会**重新应用**（至少一次）。
- 上限：约 500 条，或 2 秒内应用的条数。
- 重放是否安全：task_row 用 `INSERT OR REPLACE`，幂等；mind_state 由合约判为 `idempotent` / `stale_mind_state`，不改。**注意** `task_commands` 的 `seq` 是 AUTOINCREMENT，`INSERT OR REPLACE` 重放会换新 seq，顺序号可能变；这是原版已有的性质（原版逐条保存，窗口小），补丁把窗口放大到节奏上限。如果要求 seq 不变，可把节奏调小。

## 实测（本机，合成日志 320,205,395 字节 / 76,925 行，每行约 4.2 KB；apply 回调只计数）
| 场景 | 原版峰值 RSS | 流式峰值 RSS | 原版耗时 | 流式耗时 | 状态保存次数 原版/流式 |
|---|---|---|---|---|---|
| 冷启动，全部待应用 | 639.7 MiB | 20.0 MiB | 18.85 s | 0.86 s | 76,925 / 154 |
| 稳态轮询，无新条目 | 639.6 MiB | 20.0 MiB | 1.2 s | ≈0 s（快速路径，读 0 字节） | 0 / 0 |

B 上 OOM 时进程 anon-rss 约 1.3–1.45 GiB，本机原版只到约 640 MiB：这里的回调不写 sqlite/mind，B 的 state 里还有 10.5 MB 的 commit_proofs，且机器和 Python 版本不同。结论只说明量级：原版随日志大小线性增长，流式基本不变。

## 以后如何部署（现在不做）
1. 在 B 上备份 `/opt/smmb-consensus/follower.py`、`/var/lib/smmb-consensus/follower-state.json`，记录 sha256，写 `ROLLBACK.sh`（恢复 follower.py 备份并重启该服务）。
2. 把 `streaming_apply.py` 放到 `/opt/smmb-consensus/`，用补丁替换 follower.py 中的 `_apply_local_committed`。
3. 先在副本日志上跑对照，确认 applied_index、mind-state、replica DB 与原版一致。
4. 经用户确认后才替换并只重启 `smmb-consensus-follower`；观察 NRestarts 和内存。
5. 回滚：执行 ROLLBACK.sh。`apply_cursor` 键对旧代码无影响。

## 下一刀建议
- 在原型里接上真实 `_apply`（sqlite + mind contract），用合成日志比对最终 DB 与 mind-state 是否和原版逐字节一致。
- 评估 follower-state.json（10.5 MB，commit_proofs）是否需要裁剪；这是另一处每次保存的成本。
- 同一套流式+游标思路可对照 A 的模块级单例全量加载审计链。
