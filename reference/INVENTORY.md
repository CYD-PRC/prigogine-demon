# entropy runtime 现状清单（重构用）

采集时间：2026-12-07 22:40–22:46（UTC+8，A 机本地时间）；全程只读。源码副本：`/workspace/entropy-inventory/src/`（不含 .env / 密钥 / 数据库）。
A = [地址已去掉]（可达）；B = [地址已去掉]（从本机、从 A 各试一次，均超时，已跳过）；C = [地址已去掉]（SSH 公钥被拒，已跳过）。

## 0. 采集时的现场状态（重要）

- A 在 2026-12-07 22:23 重启过（`uptime -s`）；近三天已有 12-05、12-06、12-07 三次开机记录。所有 A 上的服务都是重启后 20 分钟内起来的。
- 档位：`current_gear=2 (EXPLORE)`，`gear_source=auto_downgrade`（`/var/lib/entropyguard/audit-segments/state.json`）。档位 <3 时 `smmb_route.py:259 _gear_policy` 拒绝一切 body 任务。
- 核心 fence：`smmb-frontend`(127.0.0.1:8099) 显示“已 fence”；B 的 last_seen 年龄 267594 s（约 3.1 天），C 的 58528 s（约 16 小时），两者都 offline。
- `smmb-noah-sync` 最近一次（22:40）失败，HTTP 503（`/api/body/submit` 返回 fenced，原因见 §2.4）。过去 24 h 它约 192 次触发里 123 次出现失败/超时关键词（粗略 grep，未逐条核对）。
- 内存：7.4 GiB 总量，runtime 进程 RSS 约 1.2 GiB，swap 用了 1.97 GiB（刚重启也是如此）。
- 过去 14 天内核日志没有查到 OOM kill 记录（`journalctl -k` grep 无结果）；`ChainAnchorError` 在 app.log 与近 7 天 journal 中均 0 次。此前提到的 observation-anchor 3 GiB 问题，本次只能从代码上确认成因（§2.6），没有现场复现。

## 1. 组件地图

代码根目录 `/root/EntropyGuard`（git 仓库，114 个被跟踪文件，其中 445 项 modified/untracked；**核心文件 `smmb_route.py`、`smmb_consensus.py`、`audit/`、`policy/` 全是 untracked，不在版本控制里**，历史靠 `*.bak-*` 文件，共 77 个备份/候选文件）。

| 组件 | 启动方式 / 路径 | 语言·LOC | 管什么 | 对外接口 |
|---|---|---|---|---|
| entropy-runtime | `systemd`，`venv310/bin/python3.11 -m uvicorn main:app :5000`，root，`EnvironmentFile=/root/.env` | Python；`main.py` 263 + `routes/` 约 3.8k（`agent_api.py` 2462、`runtime_api.py` 859）+ `entropy_guard.py` 567 + `verification.py` 648 | 档位状态机、审计链、聊天/工具审批、SMMB body 路由（挂载 `smmb_route`）、仪表盘 | :5000 对外 0.0.0.0 |
| smmb_route（in-process） | 被 main.py 挂载，`/api/body/*` | Python 2450 | body 注册/轮询/租约/结果回写/任务 DB(SQLite `smmb_tasks.db` 100 MB)/fence/ops 接口/共识/快照/resync | 同 :5000 |
| audit.state_machine | `audit/state_machine.py` 1225；`audit/pending_queue.py` 232 等 | Python | 档位 + 哈希链 + 动态 SC；模块级单例 `state = FerrymanState()`（行 1225） | 被所有进程 import |
| smmb_consensus | `smmb_consensus.py` 238 | Python | 领导者日志 `/var/lib/entropyguard/consensus/leader-log.jsonl`，QUORUM=2，NODE 写死 `server-a-01` | 通过 `/api/body/ops/consensus/*` |
| entropy-watcher | `message_watcher.py` 143 | Python (PydanticAI) | 轮询 MessageBoard，调 :5000 | 出站 |
| entropy-mcp | `mcp_server.py` 2980，127.0.0.1:5010，User=root | Python | MCP/JSON-RPC 网关，从 :5000 `/api/state` 取档位，OPA :8181 | 5010 |
| entropy-monitor-listener | `monitor_listener.py` 72，127.0.0.1:4002 | Python | webhook 收事件，仅写日志 | 4002 |
| entropy-watchdog | `watchdog/file_watchdog.py` 327 | Python | 安全文件审计 | — |
| smmb-frontend | `/usr/local/lib/entropyguard/smmb_body_status.py` 219，127.0.0.1:8099 | Python 标准库 http.server | 只读页，用路由令牌拉 `/api/body/health` | 8099 |
| frps / frpc-exporter | `/usr/local/bin/frps -c /etc/frp/frps.toml`；`frpc -c /root/frp_exporter.toml` | Go 二进制（带多个自编 diaglog 变体） | 7000/7080/7443 反向隧道，7500 管理页（127.0.0.1） | 7000 外网 |
| 定时：smmb-noah-sync | systemd timer 每 5 分钟；`scripts/smmb_noah_sync.py` 64 | Python | 取 A 当前档位 → 经 SMMB `put_file` 推到 B 的 `/var/tmp/smmb-body/noah/cfg.json`，同步等最多 120 s | 调 :5000 |
| 定时：smmb-connectivity | 每 6h（systemd）+ 02:30 cron；`scripts/smmb_connectivity_check.py` 259 | Python | 往 B/C 提交探测任务并等结果 | 调 :5000 |
| 定时：smmb-body-baseline | 每 5 分钟；`body_baseline.py` 230 | Python | 通过任务总线从 B/C 收文件做基线镜像 | 调 :5000 |
| 定时：smmb-db-backup | 每 15 分钟；`db_backup.py` 65 | Python | `smmb_tasks.db` 在线备份，保留 20 份（`db-backups/` 约 2.0 GB） | 本地 |
| 定时：smmb-alert-digest | 每 6h；`/usr/local/bin/smmb-alert-deliver` 430 | Python | 告警汇总送达（微信/Hermes） | 出站 |
| cron：smmb-audit-drain | `/etc/cron.d`，每分钟，flock；`scripts/drain_audit_pending.py` 57 | bash→Python | 把 `smmb_audit_pending/` 里排队的事件重放进主链 | 本地 |
| cron：smmb-observation-anchor | 每 5 分钟；`smmb_anchor.py` 119 | bash→Python | 把观察记录摘要写成 `SMMB_OBSERVATION_ANCHOR` 事件进主链 | 本地 |
| cron：smmb-audit-alert / smmb-ops-report | 每 5 分钟；`check_audit_pending_alerts.py` 166；`ops_report.py` 218 | Python | 积压告警；ops 决策报告→`ops-loop/decision.json` | 本地 |
| 同机其他（不在本次范围） | docker：OPA :8181、redis :6379、postgres :5432、node-red :1880、另一个 uvicorn :8000、:3001、:8787；`/root/hermes-agent` gateway | — | — | — |

数据落盘（`/var/lib/entropyguard/`，合计约 10 GB）：`audit-segments/`（196 MB，24 个段）、`/root/EntropyGuard/events.json`（108 MB 不可变基线，136,491 条）、`smmb_tasks.db`（100 MB）、`smmb_observations/`（960 MB，45 个文件，累计 1,332,057 条记录）、`ops-loop/`（3.8 GB，743 个文件）、`db-backups/`（2.0 GB）、`consensus/`（300 MB）、`memory.db`（367 MB）、`smmb_audit_pending/`（31 MB）。

### 数据流（A / B / C）

1. B、C 的 body 以 **poll 模式**主动连 A：`/api/body/register`（`smmb_route.py:986`）、`/poll`（1014）、`/result`（1106）。B 的 body 源码（`/opt/smmb-body/body_http_poll.py`）**无法读取**，以下 body 侧行为只依据 A 侧路由推断。
2. 控制面任务由 A 内部脚本（noah-sync、baseline、connectivity）经 `/api/body/submit`（1454）提交，B/C 再 poll 领取，结果 `/result` 回写，回写时要同步写主链审计。
3. 档位权威只在 A：`audit.state_machine.state.current_gear`；MCP 从 `/api/state` 拉取并缓存 5 秒（`mcp_server.py:179–235`）；B 的档位副本靠 noah-sync 推送，且依赖 B 正在 poll。
4. 一致性副线：A 的 consensus 日志 + `ops/consensus/ack`（B、C 回 ack，QUORUM=2）；`ops/snapshot`、`ops/resync`（整库 base64 同步 / 合并，`smmb_resync_merge.py` 286）；`ops_mind_failover` 记录 A/B/C 切换事件。

## 2. “拉普拉斯妖”假设清单（要求全知 / 一致 / 单中心）

每条：位置 → 失败时坏什么 → 最近症状。

### 2.1 哈希链审计 + 尾锚核对（最核心）
- 位置：`audit/state_machine.py:249 _validate_disk_tail`；`append_event` 1133–1203；`_sync_from_disk_locked` 903；`_save_events` 633（214 行，含多道写盘闸）。
- 要求：每次追加前把磁盘上的全链读进内存，校验尾事件 `hash == sha256(canonical(event))`，不一致就 `ChainAnchorError`（行 222/278），确定性拒绝、不重试。`ChainTruncatedError`（磁盘条数 < 内存）、`ChainRaceError`（只重试一次，4 s 起点截止）同理。
- 历史包袱：event 381660 是旧的 `CIRCUIT_BREAKER`（actor=autogpt），其 hash 是在加 `termination_reason` 之前算的，所以行 262–277 专门写了“旧终止事件形状”豁免。这一个补丁就是“精确还原历史”的典型代价。
- 坏什么：一旦尾锚不自洽，所有写审计的路径（`safe_audit_append` 对 Anchor/Truncated/Integrity 三类故意不降级，`audit/audit_boundary.py:73–81`）一起失败；`require_audit_append` 返回 503。因为档位切换也要先写链（`switch_gear` 573 之后的 `append_event`，失败即回滚内存档位），**档位变更与审计链耦合**：链坏了，档位也改不了。
- 症状：本次采集 `ChainAnchorError` 为 0 次（现在链是好的）；此前的 anchor 错误只能凭历史记录，现场无法复现。

### 2.2 链与档位同存一个文件、每进程全量加载
- 位置：模块级 `state = FerrymanState()`（`audit/state_machine.py:1225`），`_load_events` 848 读 108 MB 的 `events.json` + 24 个段到内存列表。
- 影响：每个 import `audit.state_machine` 的进程（runtime；每分钟的 drain 经 `pending_queue.drain→state.append_event`；每 5 分钟的 `smmb_anchor.py`）都先付一次“全量内存”代价（audit-alert、ops_report 是否也加载，未核对）；runtime 常驻 RSS 约 1.2 GiB，内存里放着约 45 万条事件字典。
- 重要性：这是“链即状态”的设计——当前档位、SC、事件历史、gear_source 是同一份状态，想只改一个部分不得不带上全部。

### 2.3 跨进程文件锁串行化
- 位置：`events.json.lock` 的 `flock`（`append_event` 1133–1203，`_save_events` 633）；`smmb_consensus.py` 的 `leader.lock`；`drain.lock`、`anchor.lock`。
- 要求：所有写者排队，一次一个。多进程写同一链靠锁而非靠分区。
- 坏什么：任何慢写者（比如被 swap 拖慢的进程）让 submit/result 请求排队；`append_event` 文档自己承认“最坏是两个完整追加窗口”（1137–1145）。

### 2.4 中心核心 + 启动 fence + 必须有人轮询
- 位置：`smmb_route.py:123 _FENCED = True`（启动即 fence）；`poll` 1025–1030 只有 body 来 poll 且过了 `STARTUP_FENCE_GRACE_S` 才解除；`submit` 1457–1470：fence 或 `last_body_poll_age > FENCE_AFTER_SECONDS(90)` 就 503。
- 坏什么：**A 控制面能不能提交任务，取决于 B/C 有没有在 poll**。B/C 一断，noah-sync（要经 submit 把档位推给 B）、baseline、connectivity 全部 503；而 noah-sync 恰好是把 A 的档位告诉 B 的唯一通道。形成“要告诉 B 档位必须 B 在线”的循环依赖。
- 症状：现在（22:44）fence 为“是”；noah-sync 22:40 失败 503。

### 2.5 同步的拉取 / 推送任务（noah-sync 超时）
- 位置：`scripts/smmb_noah_sync.py:33–64`：提交 `put_file` 后在 `deadline = time.time()+120` 内每 2 秒轮询任务状态；unit `TimeoutStartSec=180`。
- 坏什么：每 5 分钟一次，每次最多占 2 分钟；B 慢或掉线就整条报超时（日志里的 `timeout`）。没有“最后一次成功的缓存档位 + 过期时间”的概念，B 要么收到最新，要么不知道。

### 2.6 全历史扫描的任务（OOM 风险）
- 位置：`smmb_anchor.py:27 _load_records` 把 `smmb_observations/obs-*.jsonl`（960 MB、1,332,057 条）**每 5 分钟整个读进内存**，再找 `last_obs_hash` 的位置（行 52–70）；找不到就拒绝（返回 2，“refusing to re-anchor”）。
- 坏什么：内存随历史线性增长，成本与新增无关；一次内存紧张就被 OOM 杀、下一轮又全读。日志现在显示 `anchored 0, total 1332057` 反复出现，说明大部分运行是把全部 96 万字节历史读进内存，只为发现没有新增。
- 此外 `smmb_observations.py:34 _last_chain_hash` 只读文件尾 64 KB，是对的；问题只在 anchor 脚本。

### 2.7 共识：固定领导者 + 多数派 + 逐条提交证明
- 位置：`smmb_consensus.py:21–22`（`NODE="server-a-01"`、`QUORUM=2`）；`record_ack`（176）；`status()` 里 `integrity_scope: tip_only, history_validated: False`。
- 要求：A 永远是 leader，B/C 回 ack 才 commit；`commit_proofs` 保留 1024 个。B、C 同时离线时 commit_index 不再前进（现为 71331）。
- 注意：它自己承认只验证链尖，并未验证历史。
- `_mind_state_loop`（`smmb_route.py:560`）每 `SMMB_MIND_STATE_INTERVAL=60` 秒向 consensus 追加一条，B/C 不来取就一直积累。

### 2.8 mind_epoch：重启即全部作废
- 位置：`smmb_route.py:88 _bootstrap_mind_epoch`；`_reap_stale_mind` 815。
- 要求：任务只属于创建它时的 epoch；重启后 `mind_epoch` 变化，所有 queued/leased 任务被 `cancelled (mind_epoch_superseded)`。（本机 unit 里同时写了 `SMMB_BUMP_MIND_EPOCH=1` 和 `=0`，后者生效，但这种冲突本身就是债。）
- 坏什么：A 重启（本周三次）会丢掉在途任务；任务不是“流”，而是“必须被原样续上的事务”。

### 2.9 身份与幂等：试图精确恢复“上一次的状态”
- 位置：`smmb_route.py:453–470`（`idem_scope_key`、`spec_digest`）；`_expire_leases` 791（过期租约原样放回同一 body，行 792 注释强调 body 绑定不可变）；`smmb_resync_merge.py`（merge 时处理“省略占位符”“provenance 对账”，6 个 bak/candidate 文件见证反复修补）；`audit/pending_queue.py` 的文档自认“崩溃窗口：追加成功但 ack 没写 → 会重复追加”。
- 坏什么：每补一个洞就多一条“精确对账”规则。

### 2.10 档位升级只能人工、降级自动（半不可逆）
- 位置：`audit/state_machine.py:304–310`（`GEAR_DOWN_SOURCES`、`GEAR_UP_FORBIDDEN_SOURCES={"auto_downgrade"}`）、`switch_gear` 547–631、`_apply_pi_g` 1054。
- 现象：当前停在 gear 2，`dynamic_sc` 在 `gear_min=0` 处触底（`smmb_mind_state.json`：clean_minutes 240、`raw_sc=-0.23`）；SC 恢复只会让分数回落，**不会自动升档**，所以只要没人 `api` 升档，body 任务一直被 `_gear_policy` 拒。
- 附带：每次 poll 在 gear<3 时都写一条 `SMMB_GEAR_REVOKE` 到主链（`smmb_route.py:1042`）。最新段 `segment-000024.jsonl` 里有 13,705 条该事件（同段只有 431 条 `SMMB_TASK_DENIED`、121 条 anchor）。被拒绝本身变成审计洪水，链增速由失败率决定。

## 3. 已经“流动式”的部分（重构时可直接当积木）

1. **Poll 模式 body**：body 自己 register/poll（`smmb_route.py:986/1014`），A 不主动 SSH 进 B（`smmb_noah_sync.py` 开头明确写 “A never SSHes into B”）。
2. **租约 + 过期回收**：`LEASE_SECONDS=60`；`_expire_leases`、`_reap_orphan_leases`、`_reap_orphan_queued`（791–865）。任务靠超时自然消散，不靠中心发令。
3. **last_seen 心跳派生状态**：`health` 里 body 的 online/offline 由 `now - last_seen <= BODY_STALE_SECONDS(60)` 算出，不靠持久化的状态字段（`smmb_route.py:939` 注释 “status is derived from liveness”）。
4. **追加式分段审计**：`audit-segments/segment-*.jsonl`，8 MiB 轮转（`SEGMENT_MAX_BYTES`，state_machine.py:32），`events.json` 变成不可变基线，增量读用文件偏移缓存（`_read_segment_events` 118–141）。
5. **异步审计队列**：`pending_queue`（追加式 JSONL，fsync，按日分片）+ 每分钟 `drain`；`SMMB_ASYNC_AUDIT=1` 下请求不再等主链（`_append_audit_event` 267–316）。这是把“写主链”从请求路径剥离的第一步。
6. **指数衰减的动态 SC**：`compute_dynamic_sc`（420–539）用 `exp(-λ·age)`（半衰期 `SC_HALF_LIFE_SEC=3600`）加“干净时间恢复”。这是耗散式的“窗口化”度量，天然符合“远离平衡、持续流过”。
7. **失败窗口计数**：`audit_boundary.failure_stats` 的 300 秒滑窗（`_WINDOW_S`）。
8. **自动降档梯度**：`_apply_pi_g`：连续拒绝 k 次降一档、m 次降到 1 档并 suspend，带指数退避冷却 `gate_suspend_applied_cooldown_s`（`policy/config.py:126–134`）。
9. **只读观测 sidecar**：`smmb_observations.record` 是 record-only，失败被吞掉，不影响路径（`smmb_route.py:867 _observe`）；独立写日期分片文件。
10. **SQLite 在线备份 + 定期副本**：`db_backup.py` 每 15 分钟、保留 20 份，不依赖停机。

## 4. 必须保留的硬不变量（以及今天在哪儿执行）

| 不变量 | 今天的执行点 |
|---|---|
| 档位未知 → 拒绝，**绝不默认 LET_GO(4)** | `smmb_route.py:228–256 _current_gear/_require_body_gear` 返回 None → `gear_unavailable`（poll 1031–1050，submit 1489–1495）。`mcp_server.py:175–235`：`MCP_DEFAULT_GEAR=1` 只用于展示；`_runtime_gear` 返回 None 时 `-32002 fail-closed`；`mcp_server.py:568–578` L8 同样。`audit/state_machine.py:373`、`_load_events` 的默认值是 1；`state_restored=False` 时 `_save_events` 拒写（641–650）。 |
| **服务端是档位唯一权威；客户端 gear 只当 `claimed_gear`，不授权** | `policy/permission_source.py:3–4`（文档），`routes/agent_api.py:74/112/1230`（`claimed_gear` 只记录），`agent_api.py:2366 exec_gear = min(stored_i, state.current_gear)`（审批不得超过当前服务端档位）。 |
| 升档受控；自动路径只降不升 | `GEAR_UP_FORBIDDEN_SOURCES`（state_machine.py:310）；`switch_gear` 580–600；降档来源白名单 `GEAR_DOWN_SOURCES`（304）；suspended 时禁止升档。 |
| G5 无豁免，信任账簿 + 准入评分 ≥ 600 | `check_g5_entry`（313–343），`G5_TRUSTED_SOURCES=()`（301）。 |
| 审计只追加、不可改写 | 基线 `events.json` 不可变（段模式从不写它）；`_save_events` 的 APPEND-ONLY 写盘闸；`_append_segment`（144）只 `open(...,"a")` + fsync；`pending_queue` 也是追加式。 |
| 审计失败要可见，不能静默丢 | `_append_audit_event`（267）返回 `durable/pending_ref/error`；`_mark_task_audit_lost/pending`（573–585）；`/health` 暴露 `audit_lost_count`。 |
| 状态变更与链写入同单位回滚 | `switch_gear` 568–611：内存档位先改，链写失败则整体回滚。 |
| 鉴权 fail-closed | 无令牌即拒：`smmb_route.py:173–178 _authorized`，`mcp_server.py:95–107`，`security.auth_tokens.require_runtime_api_token`（503）。body 令牌只能操作自己的 `body_id`（`_authorized_body` 218）。 |
| Body 绑定不可变 | `_expire_leases` 791–800 的注释。 |
| OPA 不可用 → 拒绝 | `mcp_server.py:1602–1615`。 |

## 5. 已观察到的痛点 / 技术债

- **全是 root**：runtime、watcher、mcp、watchdog、所有 timer、`frpc-exporter` 均 `User=root` 或未指定；`entropy-monitor-listener` 未指定 User。
- **核心不在版本控制**：`git ls-files` 里没有 `smmb_route.py`、`smmb_consensus.py`、`audit/`、`policy/`；`git status` 445 项；仓库根目录 127 个 .py，其中 `_cron_cycle.py`、`_run_cycle*.py`、`run_cycle*.py`、`run_autonomous_cycle.py` 等十几个功能重叠的 cycle 运行器，`a_frps_debug_window*.py`、`c_frpc_write60_*.py`、`deploy_c_frpc_*.py`、`probe_c_frp*.py` 等一次性排障脚本；`audit.py` 已被删除（`D audit.py`）却留着 `audit.py.bak.*`；还有 `%252Ftmp%252Fhack` 这种可疑文件名。
- **备份文件当版本管理**：`smmb_route.py` 旁边有约 60 个 `.bak-*`、`.candidate-*`、`.new` 文件（日期从 10-25 到 11-20）。
- **超长文件 / 函数**：`mcp_server.py` 2980 行（`_register_tools` 321 行、`_dispatch_inner` 294 行）、`smmb_route.py` 2450 行（`result` 345 行、`submit` 224 行）、`routes/agent_api.py` 2462 行（`_ai_chat_impl_inner` **807 行**）、`security/redteam_evolver.py` 1780、`orchestrator/autonomous_planner.py` 1382、`orchestrator/execute.py` 1172、`audit/state_machine.py` 1225（`_save_events` 214 行）。
- **`shell=True`**：`mcp_server.py:2117`、`:2131`（技能目录列举，路径含用户可控的 `cat` 片段，**未核实是否有校验**）。`smmb_route.py`、脚本、`security/` 没有查到。MCP 另有 `MCP_ALLOW_UNSANDBOXED_SHELL=0`。
- **鉴权口径不一**：同一个令牌在 4 个文件里各读一遍（`main.py:133`、`routes/agent_api.py:186`、`routes/runtime_api.py:33`、`routes/messageboard_api.py:32` 各有一份 `API_TOKEN = os.environ.get(...)`，其中 messageboard 自己写 `hmac.compare_digest`，其余用 `security.auth_tokens`）。`smmb_route.py` 有 5 套凭证：路由主令牌、runtime key、health 令牌、body 令牌 JSON、ops 令牌；`smmb_body_status.py` 用路由主令牌拉 health（凭证越权复用，见 `load_health_token`）。主令牌被当作 body 的“管理员逃生口”（`_authorized_body` 223–226）。
- **重复逻辑**：`gear_name_map = {1:..,4:..}`（缺 5）在 `agent_api.py` 198/898/1198/1288/1673/1691/1744 重复七次；`_digest` 在 `smmb_consensus.py`、`smmb_observations.py`、`smmb_anchor.py`、`smmb_resync_merge.py` 各写一份；读 `/etc/smmb-route.env` 的小函数至少 6 份（`smmb_noah_sync`、`body_baseline`、`smmb_connectivity_check`、`smmb_body_status`、`smmb_adapter`、`smmb_route`）。
- **环境冲突**：`entropy-runtime.service` 里 `SMMB_BUMP_MIND_EPOCH` 设了两次（1 和 0）。
- **cron 与 systemd timer 并存**：connectivity 既有 timer 又有 02:30 cron；anchor / drain / ops-report / audit-alert 是 `/etc/cron.d`；其余是 systemd timer。
- **磁盘膨胀**：`ops-loop/` 3.8 GB、`db-backups/` 2.0 GB、`evidence/` 1.8 GB、仓库内 `venv310` + `test-targets`（三套 venv，py3.6/3.10）。没有统一的保留策略。
- **磁盘上大量 0 字节 .db**：`/var/lib/entropyguard/` 下 `entropy.db`、`state.db`、`messageboard.db`、`trust_ledger.db` 等 14 个 0 字节文件（死代码或未启用的存储）。
- **`smmb_mind_state.json` 权限 0644（目录 0755）、里面含 `fence_token` 与 `identity_id` 字段**——同机任何用户可读；本次没有复制其值。
- **前端/外部面**：`frps` 7000/7080/7443 对外监听；:5000 绑定 0.0.0.0；A 上同时有 docker 的 OPA/redis/postgres 端口（部分仅 127.0.0.1）。
- **日志/文件命名**：`/root/EntropyGuard` 下大量 `app.log-*.zst`、`audit.log-*`、`.nmap/.gnmap/.xml` 扫描结果混在源码根目录。

## 6. 新旧并行的接缝 与 未来 Rust 内核候选

### 6.1 可并行建设的接缝（建议从“只读旁路”开始，不动旧链）
1. **审计事件流入口**：`_append_audit_event`（`smmb_route.py:267`）与 `audit_boundary.safe/require_audit_append` 是唯一的写入点；`pending_queue.enqueue` 已经是“先落地追加日志，稍后合并”的雏形。可在这里做**双写旁路**：新系统消费同一事件流，不改旧链。
2. **档位读取点**：`_current_gear()`（`smmb_route.py:228`）与 MCP 的 `_runtime_gear()`（`mcp_server.py:200`）只通过 `state.current_gear` / `/api/state` 取档位——可替换为“`gear_provider` 接口”，新实现提供同一契约（返回 1–5 或 None，None 即拒绝）。
3. **Body 协议**：`/api/body/{register,poll,result,submit,task/*}` 是已清晰的 HTTP 契约（`SMMB-TASK-CONTRACT-v1.md` 在仓库根）。可让新 body 池（只对接新核心）与旧池共存，按 `body_id` 前缀路由。B 的 body 源码未读到，协议细节要在接入前从 B 取一份。
4. **观察记录（obs-*.jsonl）**：已是 record-only 的追加日志，天然适合做新系统的“通量”输入。
5. **任务 DB 的备份/resync 通道**（`ops/snapshot`、`ops/resync`）：说明旧系统本身已需要“复制整库”才能维持一致，这是最该淘汰的接缝。
6. **noah-sync 的 cfg 推送**：把“推”改成“B 周期性拉取并带上有效期”是最小的流动式改造点。

### 6.2 Rust 最小内核候选（按价值排序）
1. **档位判定函数**：输入（当前档位、来源、SC 窗口、suspend 状态）→ 输出（允许/拒绝/新档位）。把 `GEAR_UP_FORBIDDEN_SOURCES`、`GEAR_DOWN_SOURCES`、G5 门控、`gear_unavailable` 编码成类型，不允许出现 `Option<Gear>` 之外的“未知档位放行”路径。对应 `state_machine.py:313–631` 与 `smmb_route.py:228–265`。
2. **审计追加器**：段文件追加 + fsync + 规范化哈希 + 对账（`_canonical_event_hash`、`_append_segment`、`_validate_disk_tail`）。纯函数 + 追加文件，边界清楚；顺带解决每进程全量加载 108 MB 的问题（只需要尾部状态）。
3. **Body 协议状态机**：`queued → leased → (ok|error|cancelled)`，含 `lease_epoch`、`mind_epoch`、幂等键与取消（`smmb_route.py:700–865, 1106–1450`）。
4. **衰减 SC 计算**：`compute_dynamic_sc`（420–539）是纯数值，易测。
5. 适配器（PydanticAI / AutoGPT / MCP / 微信通知）继续用 Python。

## 7. 未能验证 / 未覆盖

- B（[地址已去掉]）：从本机和从 A 各试一次均超时，**B 侧所有内容（`/opt/smmb-body/body_http_poll.py`、`smmb-body.service`、两条隧道、`frpc.service` 失败原因、`audit_merge_b.py`、B 上的 standby/故障转移逻辑）未读**。
- C（[地址已去掉]）：SSH 公钥被拒（Permission denied），未读。
- 没有读取任何 `.env`、`/etc/smmb-*.env`、令牌 JSON、frps 的 token/密码；frps.toml 仅 grep 了端口键。
- 没有 `iptables` 里 7000 的 DROP 规则可见（`iptables -S` 只看到 docker 的 DROP）；之前说的“A 丢弃 7000”若在云安全组/其他层，这里查不到。
- ChainAnchorError 近期实例：app.log 与 7 天 journal 为 0；event 381660 的豁免逻辑来自代码核对，不是线上报错。
- noah-sync “24 小时失败 123/192”是对 journal 关键词的粗略 grep，没有逐条核对。
- observation-anchor 约 3 GiB 峰值内存：只从代码（全量读入）和数据体积（960 MB JSON → Python 对象通常数倍）推断，现场没有测量；也没有在内核日志里找到 OOM 记录。
- `mcp_server.py:2117/2131` 的 `shell=True` 参数是否经过白名单：未读上下文校验。
- `routes/agent_api.py:1974` 规划步骤 `step_info.get("gear", 3)` 是否被服务端档位封顶：未核对。
- `security/`、`orchestrator/`、`verification.py`、`entropy_guard.py` 的意图规则只做了行数、grep 层面的盘点，没有逐文件审读。
- 此次 A 机已在 22:23 重启过，所以“近 3 天每日重启”的原因未查。
