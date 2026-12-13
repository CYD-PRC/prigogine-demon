# 检查点前缀指纹改为定长分块哈希（未部署）

日期：2026-12-10（CST）。只在本机 `/workspace/prigogine-demon/audit_chain/`。没有改 A/B/C，没有部署，没有重启。

## 原来的漏洞
- 旧指纹 `_prefix_fp`：只哈希已校验区域的前 4 KiB 和末 4 KiB，加上偏移值。
- 已校验区域中间被原地改写、文件大小不变时，旧指纹不变，检查点仍被信任，改写被漏掉。

## 改动
- 新增 `_block_hashes(path, upto, block_size)`：对 [0, upto) 按固定大小分块（默认 1 MiB，最后一块可不满）逐块算 SHA-256，一次只读一块。
- `ChainVerifier(..., fingerprint="blocks")` 为默认。检查点每个文件记录 `fp_scheme="blocks"`、`block_size`、`block_hashes`。
- 续跑前重新流式计算已校验前缀的分块哈希并逐块比对；任一块不同 → 检查点失效（`prefix_changed:<file>`），从 0 重新流式校验。
- 旧方案保留为 `fingerprint="edges"`，只用于对照。旧格式检查点（没有 `fp_scheme="blocks"`）不被新方案信任（`fingerprint_scheme_changed`）。
- 381660 旧终止事件形状豁免未改动。

## 实测：大合成链
基座 events.json 132,506,412 B；24 个段；共 450,100 条（上一轮为测坏尾在最后一个段末尾追加过一条错误事件和 100 条正常事件，本轮已把那条合成坏尾及其后的内容从该段末尾截掉，链校验 ok，豁免命中 [381660]）。

中间原地改写（同一 inode，大小不变，位置 66,253,645 / 132,506,412）：
| 方案 | 是否从检查点续跑 | 检查点失效原因 | 结果 |
|---|---|---|---|
| 旧 edges | 是 | 无 | ok=True（漏掉改写） |
| 新 blocks（1 MiB） | 否 | prefix_changed:base | ok=False，self_hash_mismatch，base event_id 150253 |

检查点大小和无新事件时的续跑代价：
| 方案 | 分块大小 | 检查点大小 | 冷启动 | 续跑（无新事件） | 续跑峰值 RSS |
|---|---|---|---|---|---|
| edges | — | 5,365 B | 21.5 s | 0.004 s | 19.3 MiB |
| blocks | 256 KiB | 56,725 B | 21.7 s | 0.293 s | 19.9 MiB |
| blocks | 1 MiB | 17,922 B | 21.4 s | 0.313 s | 21.3 MiB |
| blocks | 4 MiB | 8,198 B | 21.1 s | 0.299 s | 27.3 MiB |

新增 100 条后的续跑：edges 0.004 s，blocks 0.316 s；两者都从检查点续跑，本次只校验 100 条，峰值 RSS 都是 24.9 MiB。

- 新方案续跑要从头读一遍已校验前缀来重算分块哈希，所以比旧方案慢约 0.3 s。这是能发现中间改写的代价。它仍远小于冷启动的约 21 s。
- 检查点大小随分块变小而增大。1 MiB 是默认值。

## 内存
- 分块哈希单元测试：基座 52,869,257 B，tracemalloc 峰值：1 MiB 分块 2,107,583 B，4 MiB 分块 8,394,761 B。约为分块大小的 2 倍，与文件大小无关。
- 大链续跑进程峰值 RSS 19–27 MiB。

## 测试
```bash
cd /workspace/prigogine-demon/audit_chain && python3 -m unittest -v test_streaming_chain   # 13 项 OK
```
新增 5 项：
- 基座中间原地改写、大小不变：旧 edges 仍信任检查点，新 blocks 使检查点失效并在重扫中发现篡改。
- 段文件中间原地改写：blocks 检测到。
- 只追加新事件：从检查点续跑，只校验 7 条新事件，豁免列表保留。
- 旧 edges 格式检查点不被 blocks 方案信任。
- 分块哈希内存受分块大小限制。
原有 8 项继续通过，包括旧终止事件豁免保留。
