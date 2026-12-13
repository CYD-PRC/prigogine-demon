# A 审计链：流式 + 检查点游标 加载/校验原型（未部署）

日期：2026-12-10（CST）。只在本机 `/workspace/prigogine-demon/audit_chain/`。没有改 A/B/C，没有部署，没有重启。没有复制 A 的审计数据，基准全部用合成链。

## 对照的 A 源码
- 本地副本 `/workspace/entropy-inventory/src/audit/state_machine.py`（与 `src-20261210` 的 sha256 相同：`1e1a4386…d6ad1`）。本轮没有重新连 A。
- 模块级单例 `state = FerrymanState()`（行 1225）。`_load_events`（848）通过 `_read_base_cached`（43，`json.load` 整个 events.json）和 `_read_segment_events`（118，把所有段的事件累积在 `_SEGMENT_FILES` 里）把整条链放进 `self.event_log`。
- 哈希：`_canonical_event_hash`（230）= sha256(json.dumps(event 去掉 hash, sort_keys=True, default=str))。
- 追加：`append_event`（1133）设 `event_id = len(event_log)+1`，`prev_hash = 上一条的 hash`（首条为 64 个 0），终止类事件加 `termination_reason`，再算 hash。
- 尾锚：`_validate_disk_tail`（249）只校验最后一条的自哈希，O(1)；不逐条校验 prev_hash 链接。
- 381660 豁免：事件 381660 是旧的 `CIRCUIT_BREAKER`（actor=autogpt），它的 hash 是在加入 `termination_reason` 之前算的。行 262–277 的豁免只认一种形状：event_type 属于终止类、`termination_reason == event_type.lower()`、去掉 termination_reason 后的规范化哈希等于声明的 hash。代码里没有按 event_id 写死 381660。本原型原样保留这个形状判断，没有删除，也没有扩大。

## 原型做了什么
- `streaming_chain.py`：
  - 基座 `events.json` 的 `events` 数组用 `json.JSONDecoder.raw_decode` 在有界缓冲区（1 MiB 起）上逐个对象解析，不整文件读。
  - 段 `segment-*.jsonl` 逐行读；末尾没有换行的半行不消费。
  - 逐条校验：自哈希（含上面的旧终止事件豁免）和 prev_hash 是否等于上一条的存储 hash。比 A 的尾锚更严格：A 只看尾条自哈希。
  - 检查点 `ckpt.json`（0600，原子写）：每个文件的 dev/ino、下一条事件的字节偏移、校验时文件大小、已校验前缀指纹（前 4 KiB + 偏移前 4 KiB + 偏移值）、运行中的 prev_hash、总数、派生档位、豁免列表、上次错误。
  - 检查点失效条件：上次运行失败、文件缺失、inode 改变、文件变小、前缀指纹不符。失效时从 0 重新流式校验（仍然有界内存）。
  - 任何不匹配：`ok=False`，记录 source / event_id / 字节偏移，不越过坏事件推进。
  - 派生档位：只从链上的 GEAR_SWITCH/new_gear 取；非法或未知时置为 unknown，不默认 LET_GO。这里只记录，不做授权。
- `legacy_load.py`：模拟 A 启动时的全量加载（json.load 基座 + 所有段累积成一个列表），只读。
- `gen_chain.py`：合成链生成器。

## 实测（合成链：基座 events.json 132,506,412 B / 300,000 条；24 个段 66,214,323 B / 150,000 条；共 450,000 条；在 event_id 381660 放入旧终止事件形状）
| 场景 | 峰值 RSS | 耗时 | 本次校验条数 |
|---|---|---|---|
| 原版式全量加载（只加载，不逐条校验哈希） | 559.0 MiB | 1.7 s | — |
| 流式 + 校验，冷启动（无检查点） | 23.2 MiB | 21.6 s | 450,000 |
| 流式，重启，无新事件 | 19.3 MiB | 0.02 s | 0 |
| 流式，重启，新增 100 条 | 19.4 MiB | 0.02 s | 100 |

- 两种方式的工作不同：原版式只把链装进内存；流式同时逐条校验自哈希和 prev_hash。所以冷启动流式更慢（21.6 s 对 1.7 s），但内存约为原版式的 1/24。
- 旧终止事件豁免命中：`legacy_exemptions = [381660]`，链判定 ok。
- 在尾部追加一条自哈希错误的事件：检测到 `self_hash_mismatch`，source=segment-000024.jsonl，event_id=450101，从检查点续跑，ok=False。

## 局限
- 前缀指纹只取已校验区域的前 4 KiB 和末 4 KiB，加上偏移值。已校验区域中间被原地改写、且不改变大小时，可能检测不到。要完全防篡改需要分段哈希或定期全量流式复核。
- 合成事件的字段和大小与 A 的真实事件不同；基座比 A 的约 108 MB 大（132.5 MB）。
- 原型只做加载和校验，不追加事件，不接 A 的写盘闸（gear_source 闸、APPEND-ONLY 闸、race guard）。
- 派生档位只是从链上读取记录，没有接入档位授权。

## 测试
```bash
cd /workspace/prigogine-demon/audit_chain && python3 -m unittest -v test_streaming_chain   # 8 项 OK
```
- 检查点续跑：首次 3000 条；追加 5 条后新进程只校验 5 条，总数 3005。
- 旧终止事件豁免保留（legacy_at=1500 命中）。
- 新尾部自哈希错误 → `self_hash_mismatch`。
- 新尾部 prev_hash 链接错误 → `prev_hash_mismatch`。
- 上次失败的检查点下次不被信任，从 0 重扫。
- 校验器不修改链文件。
- 段被截断 → 检查点失效（file_shrank），重新流式校验。
- 基座被原地改写（开头附近）→ 检查点失效。
