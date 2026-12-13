# 切片 34：同伴工作只决定一次（仅 box 原型，未部署）

日期：2026-12-11（CST）。只改了本机 `/workspace/prigogine-demon/`。没有改 A/B/C，没有部署，没有 git commit/push，没有读取或打印任何密钥。改动前的副本在 `/workspace/slice34-backup/`。

## 普利高津妖：可丢弃的队列不是历史

切片 27 让工作在躯体之间流动，切片 33 让结果沿各自的流回去。但接收方还有一个崩溃窗口：

- 旧路径里，`FileUpstream.pull` **先**从本地上游 spool 去掉队首，**然后** `BodyLoop` 才在自己的流里追加 `work.pulled`。
- 这中间崩了，或者 `work.pulled` 追加失败（旧代码吞掉异常仍继续决定），`_requeue_intake_backlog` 会看到「已 intake、不在队、没 pulled」，把同一项补回 spool。
- 于是同一项同伴工作被决定两次，可能写出两条不同的 `work.result`，发出方各认一次。

局部上游 spool 是可丢弃的队列，不是历史。不可逆的记忆在躯体自己的追加流里。重复决定不是涨落，是同一件事被当成两件。这一刀不建中心账本，不 fence，不追同进程写入者身份。

## 不变量

一项 `origin == peer_work_intake` 的工作，在接收方自己的流里最多被决定一次，回流最多一条 `work.result`（除非自己的流被整个删掉——那种局部记忆丢失仍接受）。

## 做法

对同伴摄入项：

1. **先 peek 队首**，不改 spool。
2. 若自己的流里**已经有**该项的 `work.pulled`：从 spool 去掉该行，**不再决定**，不写第二条结果；然后看下一个队首。
3. 否则先在自己的流里追加 `work.pulled`。
4. **只有追加成功**之后，才用 peeked 的原始行 token 从 spool 去掉该行（临时文件 + rename，崩溃时留下旧 spool）。
5. 若 `work.pulled` 追加失败：不决定，不从 spool 去掉；本轮当作没有取出（涨落，`reason=upstream_pull_not_committed`），不 fence。

补回丢失 spool 的逻辑保持不变：已 intake、不在队、自己流里没有 pulled，才补回。

本地普通上游项（不是 `peer_work_intake`）仍走原来的合并取出（`pull`：去掉再处理），行为尽量不变。

## 改动

| 文件 | 改动 |
|---|---|
| `prigogine/body_loop.py` | `FileUpstream` 增加 `peek` / `drop_first`（token 校验 + 原子改写）；`pull` 保留合并取出。`BodyLoop._take_from_upstream`：同伴项 peek →（已 pulled 则只 drop）→ append `work.pulled` → drop → 再决定；`work.pulled` 失败则不决定、不 drop。 |
| `prigogine/local_bodies.py` | 模块说明与 work facts 文档对齐切片 34（补回逻辑未改）。 |
| `prigogine/__init__.py` | 模块说明补切片 34。 |
| `tests/test_decide_once.py` | 新增 4 项测试。 |
| `NOTE-decide-once.md` | 本说明。 |

## 崩溃窗口是否收住

| 窗口 | 旧行为 | 本刀后 |
|---|---|---|
| spool 已去掉、`work.pulled` 尚未写入 | 补回后可能再决定一次（若上次已决定且 `work.pulled` 失败则双结果） | 新路径不再先去掉；模拟旧残骸时补回后只决定一次，发出方只认一条 |
| `work.pulled` 已写入、spool 仍留着 | 旧路径几乎不出现（先删后记） | 再 peek 时发现已 pulled：只 drop，不决定，无第二条结果 |
| `work.pulled` 追加失败 | 仍决定，且可能被补回再决定 | 不决定，spool 不动；恢复后只决定一次 |
| drop 失败（pulled 已成功） | — | 仍决定一次；下一轮按「已 pulled」清掉残留行，不二次决定 |

## 测试

新增 4 项（`tests/test_decide_once.py`）：

1. spool 已空、尚无 `work.pulled`：补回后只决定一次，发出方只认一条结果。
2. 已有 `work.pulled`、spool 仍留该项：不再决定，spool 去掉该项。
3. `work.pulled` 追加失败：不决定、不 drop；恢复后只决定一次。
4. 本地普通上游项仍按原样决定（无 `work.pulled` / `work.result`）。

回归：`tests` 全量 **148** 项通过（原 144 + 新 4）。`audit_chain` **129** 项通过。`examples/demo_tick.py` ALL CHECKS PASSED。切片 31 演示脚本通过。线上 A/B/C 没动。

## 硬不变量（未放松）

fail-closed；未知档位拒绝；永不默认 LET_GO(4)；声称档位、结果里的档位都不授权；服务端是档位唯一权威；流只追加；拒绝、缺席、写失败都不 fence；空转不增长；空 segments 目录算缺席；只读不创建；第二次缺席可观察；不追同进程写入者身份；结果不授权。

## 剩余缺口

- **接收方追加 `work.result` 失败**：决定已经做出且 `work.pulled` 已记，结果不会自动补写（切片 33 沿用）。
- **`result_unrecorded`**：放行但审计链完成记录缺失时不回流结果（切片 33 沿用）。
- **接收方 / 发出方自己的流被删光**：局部记忆随流丢失；可能再收、再认。不为此建中心账本。
- **`work.pulled` 成功但决定中途进程被杀**：不会二次决定（已 pulled）；若 `work.result` 尚未写出，发出方看不到结局（同切片 33）。
- **每次取出前扫自己的流**判断是否已 pulled：局部线性扫描，不是中心账本。
- 切片 26 的缺口沿用：写入者角色只是进程内标签。
