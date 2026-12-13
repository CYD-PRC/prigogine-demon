# 切片 23：多个局部躯体（原型，仅 box，未部署）

日期：2026-12-10（CST）。只改了本机 `/workspace/prigogine-demon/`。没有改 A/B/C，没有部署，没有 git commit/push。

## 这为什么是躯体，而不是又一个审计对账

普利高津妖是开放系统：秩序靠不可逆的流穿过局部来维持，不是靠一个中心先证明全世界对齐。这里有至少三个局部躯体，各自有自己的追加式事件流、可丢弃的派生检查点、自己的上游文件。彼此只读对方流的新尾巴，把已经发生的事记进自己的流。某个同伴的流没了，或自己的上游空了，只在本流写下 `peer.absent` / `upstream.absent`，自己继续 tick；其他躯体不受影响。没有共享的全量中心状态，没有 quorum，没有全局 fence。同伴声称的档位只是观察记录，不能替本躯体授权——授权仍是本躯体上 fail-closed 的服务端档位判定。所以这是并排活着的局部躯体，不是把多份账本再对成一份拉普拉斯式全知。

## 实现

| 文件 | 作用 |
|---|---|
| `prigogine/local_bodies.py` | `LocalBody` / `LocalColony` / 只读 `iter_peer_events`；`peer.absent` / `peer.observed` |
| `prigogine/derived_state.py` | `peer_absent_count` / `peer_observed_count`；`peer.observed` 绝不改 `server_gear`；流被本地重建时丢弃游标重放 |
| `prigogine/event_stream.py` | append 时本地重建缺失的 segments 目录；跳过坏行，不 fence |
| `prigogine/__init__.py` | 导出切片 23 API |
| `tests/test_local_bodies.py` | 同伴缺席、涨落非 fence、同伴档位不能放行、流只追加、本地自愈 |
| `NOTE-local-bodies.md` | 本说明 |

## 硬不变量（未放松）

fail-closed；未知档位拒绝；永不默认 LET_GO(4)；claimed_gear 不授权；禁止 self_authorize；审计/事件流只追加；上游或缺席同伴不 fence；同伴不能替本 body 授权。

## 刻意留下的缺口

- 还没接生产网络，也没接 A 格式分段审计链的交叉核对（本切片用 DerivedState 服务端档位；审计旁流仍是单 body 路径）。
- 同伴流被整段替换/回退时，只读尾巴，不做拉普拉斯式全历史证明。
- 同伴游标是局部缓存，可丢；丢了会从头读同伴尾巴，可能重复写入 `peer.observed`（幂等消费未做）。
- 被删光 segments 目录的 body：`EventStream` 在 append 时会本地重建目录并继续 tick（局部恢复，不是全局 fence）。重建后同伴下一轮才能再读到它的尾巴。
