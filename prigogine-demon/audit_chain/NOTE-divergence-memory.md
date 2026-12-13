# 切片 22：分歧记忆放在不可逆流上，旁流局部文件只是可丢弃的扫描游标（原型，仅 box，未部署）

日期：2026-12-10（CST）。只改了本机 `/workspace/prigogine-demon/`。没有改 A/B/C，没有部署，没有 git commit/push。

## 切片 21 留下的问题

切片 21 判断“是否已知前缀分歧”只看局部文件 `side_current.json`（`is_divergence_known`）。旁流发现分歧后会向审计链追加 `PREFIX_DIVERGENCE`，但只要把 `side_current.json` 删掉，判定就可能重新放行。这等于把记忆放在可丢弃的缓存里，而不是放在不可逆的流上。

## 为什么记忆放在不可逆流上

普利高津妖是开放系统：秩序靠不可逆的流穿过躯体来维持。已经发生的事（这里是“旁流发现某段前缀被改写”）一旦写进审计链，就成为流的一部分，只追加、不回退。局部文件（旁流游标、对账游标、审计 checkpoint 本身的游标部分）是派生缓存，丢了可以从流重新得到。

所以“链上出现过 PREFIX_DIVERGENCE”应当是一个**粘性派生事实**：
- 它的来源是链上的事件；
- 它被缓存进审计 checkpoint 的一个只增不减的小字段 `prefix_divergence_seen`；
- 判定只读这个小字段，不为找这个事件去扫整个前缀。

旁流的 `side_current.json` 只是**扫描游标 + 临时记录**：它记住下一轮该校验哪个已封存文件，以及在“追加 PREFIX_DIVERGENCE 失败”时临时保存分歧。它可以丢。丢了以后，旁流从头开始轮转扫描；而已经写进链的分歧，由 checkpoint 粘性标记保住。

## 本切片的实现

| 文件 | 改动 |
|---|---|
| `streaming_chain.py` | 新增常量 `PREFIX_DIVERGENCE_EVENT_TYPE`、`PREFIX_DIVERGENCE_SEEN_KEY = "prefix_divergence_seen"`。`ChainVerifier.verify()`：起始值取磁盘上现有 checkpoint 的该字段（即使这个 checkpoint 不能当游标用、被 reset，也保留）；流式读到 `PREFIX_DIVERGENCE` 事件时置 True；写回 checkpoint 时带上。checkpoint 版本号不变（仍为 2），旧 checkpoint 没有该字段时视为 False。 |
| `incremental_append.py` | `_checkpoint_after_append`：刚追加的事件就是 `PREFIX_DIVERGENCE` 时置 True。`new = dict(ck)`，之前的 True 原样保留。该事件不改 `derived_gear`（只有 `GEAR_SWITCH` 改）。 |
| `audited_decision.py` | `cross_checked_server_gear`：checkpoint 粘性标记为真，**或**局部旁流状态记录了分歧 ⇒ `(None, "prefix_divergence")` ⇒ 授权拒绝。判定和只读显示（`observe_cross_checked_gear`）走同一函数。 |
| `reconcile_cursor.py` | 丢弃对账缓存的条件同样加上 checkpoint 粘性标记（对账仍只读审计链，不写链）。 |
| `../prigogine/body_loop.py` | `BodyLoop(..., side_current=None)`。给定旁流时，每个 tick 先完成自己的判定和记录，**之后**推进一步旁流（只校验一个已封存文件）。旁流一步抛异常只记进结果的 `side_current.error`，不 fence，不改变本 tick 的结果。 |
| `test_divergence_memory.py` | 切片 22 测试（8 项）。 |

没有改 `side_current.py` 本身。

## 判定的交叉核对

```
checkpoint.prefix_divergence_seen == True   ─┐
                                             ├─ 任一成立 ⇒ 档位 unknown ⇒ 拒绝
side_current.json 记录了 divergence_known  ─┘
```

- 删掉 `side_current.json`：只要链上已有 `PREFIX_DIVERGENCE` 且 checkpoint 已记下，仍然 unknown、仍然拒绝。测试：`test_delete_side_file_still_denies_when_chain_and_checkpoint_know`。
- `PREFIX_DIVERGENCE` 追加失败、只留在局部旁流状态：局部状态仍让判定拒绝。测试：`test_append_failure_local_only_then_both_deleted_is_accepted_window` 前半。

## 躯体循环中的顺序

每个 tick：
1. 用**此前已经知道**的分歧做本次判定并记录（活路径，不扫前缀，不等旁流）。
2. 然后旁流走一步，只校验一个已封存文件。
3. 这一步如果发现新分歧并成功追加 `PREFIX_DIVERGENCE`，增量追加同时把 checkpoint 粘性标记置位；**下一个** tick 的判定才会看到它。

测试：`test_tick_uses_divergence_known_before_it_next_tick_sees_new_one`：tick 1 判定放行，tick 1 末尾旁流扫到改写的 segment-000001；tick 2 拒绝；删掉旁流文件后 tick 3（上游缺席）显示 unknown，`server_gear_origin = prefix_divergence`，`fenced = False`。

## 读取量（合成小链 make_chain：base + 2 segments，密封前缀合计 26413 B，含改写后 segment-000001）

| 路径 | 读取 |
|---|---|
| 活路径 `decide_from_chain`（prefix_check=none），删掉旁流文件后 | `prefix_bytes_read = 0`；不调用 `ChainVerifier.verify`；判定拒绝 |
| 旁流一步 | 只读当前游标指向的一个文件：base 17357 / segment-000001 4344 / segment-000002 5653 |

## 刻意接受的窗口与剩余缺口

1. **追加失败 + 局部文件被删**：分歧既不在链上，也不在局部状态里。判定恢复为按交叉核对档位判定。这是任务里写明接受的窗口。不为它把对账哈希写进链，也不在活路径做全前缀检查。旁流之后再扫到该段时会重新记录，并再次尝试追加。
2. **checkpoint 文件被删，且前缀在分歧事件之前被改写**：从 genesis 的流式校验会在改写处因 self-hash 不符停下，读不到后面的 `PREFIX_DIVERGENCE`，新 checkpoint 的粘性标记为 False。但此时 checkpoint 记 `verified_ok = False`，增量追加拒绝 ⇒ 判定拒绝（fail-closed）。只有旧 checkpoint 还在时，reset 也会把它的粘性标记带过来。
3. **checkpoint 本身被手工改成 `prefix_divergence_seen: false`**：审计 checkpoint 没有自校验哈希，判定不扫前缀，所以识别不了。这与 checkpoint 里 `derived_gear` 可被同样篡改是同一类问题，本切片不处理。
4. **切片 22 之前写出的 checkpoint**：没有该字段，视为 False。如果链上早已有 `PREFIX_DIVERGENCE`，需要一次从 genesis 的流式校验（且中途没有校验失败）才会补上。
5. 改写发生到旁流扫到之间的窗口仍在（切片 21 已写明）。

## 硬不变量（未放松）

- fail-closed；未知档位拒绝；永不默认 LET_GO(4)
- claimed_gear 不授权；禁止 self_authorize
- 审计只追加；只有 `GEAR_SWITCH` 更新派生档位
- 上游缺席、旁流一步失败都不 fence 躯体
- 381660 旧终止事件形状豁免不扩大
- 对账只读，不把对账哈希写进链

## 测试

```bash
cd /workspace/prigogine-demon/audit_chain && python3 -m unittest -v test_divergence_memory
# 8 项 OK
cd /workspace/prigogine-demon && python3 -m unittest discover -s audit_chain -p 'test_*.py'
# 129 项 OK（含切片 21 test_side_current 7 项）
python3 -m unittest discover -s tests -p 'test_*.py'
# 25 项 OK
```
