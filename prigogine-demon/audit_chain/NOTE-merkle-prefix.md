# 切片 12：Merkle（MMR）前缀指纹 —— 中段原地改写检测（原型，仅 box，未部署）

## 结论（诚实说明）
- **检测任意位置的中段原地改写（同 inode、同大小），仍然必须读完整个已验证前缀。** Merkle 树不能减少这一步的读取量：改写位置未知时，每个字节都得参与哈希。
- Merkle（MMR）的收益在**存储的指纹大小**和**追加时的增量更新**：
  - checkpoint 里每个文件只存 O(log n) 个峰（peaks），而不是每个块一个哈希；
  - 追加新字节时，只从旧的最后一个不完整块的起点读到新的末尾，就能把 MMR 前移。
- 所以 `prefix_check="mmr"` 是一个**可选的、每次 append 都做的全前缀检查**，代价是每次读整个前缀。默认 `prefix_check="none"` 保持切片 7 的行为：只读尾事件，不检测中段改写。

## 设计（merkle_prefix.py）
- 固定块 1 MiB。只有写满的块才作为叶子封存；最后一个不完整块单独记 tail_len + tail_hash，所以尾部增长不会改写已封存的叶子。
- 域分离：
  - 叶子 = sha256(0x00 ‖ 块序号 ‖ 块长度 ‖ 块内容)
  - 内部节点 = sha256(0x01 ‖ 左 ‖ 右)
  - 根 = sha256(0x02 ‖ block_size ‖ full_blocks ‖ tail_len ‖ tail_hash ‖ 各峰合并值)
- MMR：追加叶子时与右侧同高的峰合并；峰按高度严格递减排列。
- checkpoint：files[name]["mmr"] = {block_size, full_blocks, tail_len, tail_hash, peaks, root}。原来的 block_hashes 保留，两种指纹并存。
- appender 新增参数 `prefix_check`：none / blocks / mmr。
  - mmr：对每个文件用 verify_mmr 重算整个前缀并比对；checkpoint 里没有 mmr、读失败、文件比前缀短 → 拒绝（fail-closed）。
- MMR 的维护：
  - append 后对目标文件做 extend_mmr；
  - 流式 verifier 在 checkpoint 已带 mmr 时用 extend_mmr 前移，不会丢掉 mmr（之前后缀前移会丢掉，已修）；
  - 新建 segment 时，如果 checkpoint 带 mmr，就为新 segment 建一个；
  - 前缀比文件长（缩小）时直接拒绝，不重建。
- 381660 legacy 形态豁免：未改动，测试确认仍命中。

## 测量（tests_append/_t/s12_big，450,2xx 条；已验证前缀 198,795,663 B = base + 24 segments）
| 场景 | 结果 | 前缀检查读取字节 | 时间 |
|---|---|---|---|
| 中段改写（segment-000012 中部 1 字节翻转），prefix_check=none | 照常追加（漏检） | 0 | 约 10 ms |
| 同上，prefix_check=blocks | 拒绝 | 165,613,507（在出问题的 segment 处提前停止） | 121 ms |
| 同上，prefix_check=mmr | 拒绝 | 165,613,507（同样提前停止） | 170 ms |
| 干净 append ×10，none | 追加 | 0 | 平均 9.25 ms（最小 8.45） |
| 干净 append ×10，mmr | 追加 | 198,795,408 / 次（≈整个前缀） | 平均 156.7 ms（最小 151.0） |
| MMR 增量前移（无新字节，最后 segment） | — | 736,750（≤1 个块 + 尾部） | 0.59 ms |

- checkpoint 中的指纹大小：MMR 共 30 个峰，7,917 B；扁平块哈希 199 个，13,532 B。
- tracemalloc 峰值：none 1,571 KiB，mmr 2,170 KiB；内存受块大小约束。
- 注：这台机器上默认 append 的耗时在 3–43 ms 之间波动，之前切片 7 测到约 2.2 ms。

## 测试
- test_merkle_prefix.py：9 个，全部通过。
