# 拉普拉斯当前交接指针

本文件是封闭世界智能躯体（拉普拉斯）的当前指针。当前阶段是 L9，已在声明范围内接受。L1–L8 是谱系。设计在 `AGENTS.md` 第 7 节。开放世界的当前交接指针仍是 `HANDOVER.md`。

声明范围内接受不是封闭世界躯体完成。完成仍是 DeepSeek 审计签字，且第三方复核没有未解决异议。完成不是部署许可。两具躯体都完成之前不开始部署准备。

冷启动说明在 `NOTE-laplace.md`。拉普拉斯各阶段没有 `NOTE-l` 文件。

## 阶段、交接与增量清单

| 阶段 | 交接 | 增量清单 | 第三方复核 |
|---|---|---|---|
| L1 | `HANDOVER-L1.md` | `MANIFEST-L1.sha256` | `review/THIRD-PARTY-REVIEW-GROK-L1.md` |
| L2 | `HANDOVER-L2.md` | `MANIFEST-L2.sha256` | `review/THIRD-PARTY-REVIEW-GROK-L2.md` |
| L3 | `HANDOVER-L3.md` | `MANIFEST-L3.sha256` | `review/THIRD-PARTY-REVIEW-GROK-L3.md` |
| L4 | `HANDOVER-L4.md` | `MANIFEST-L4.sha256` | `review/THIRD-PARTY-REVIEW-GROK-L4.md` |
| L5 | `HANDOVER-L5.md` | `MANIFEST-L5.sha256` | `review/THIRD-PARTY-REVIEW-GROK-L5.md` |
| L6 | `HANDOVER-L6.md` | `MANIFEST-L6.sha256` | `review/THIRD-PARTY-REVIEW-GROK-L6.md` |
| L7 | `HANDOVER-L7.md` | `MANIFEST-L7.sha256` | `review/THIRD-PARTY-REVIEW-GROK-L7.md` |
| L8 | `HANDOVER-L8.md` | `MANIFEST-L8.sha256` | `review/THIRD-PARTY-REVIEW-GROK-L8.md` |
| L9 | `HANDOVER-L9.md` | `MANIFEST-L9.sha256` | `review/THIRD-PARTY-REVIEW-GROK-L9.md` |

L9 是当前阶段。L1–L8 是这条谱系。增量清单只列该阶段交出的文件。`MANIFEST-R12.sha256` 与 `MANIFEST-L1.sha256` 至 `MANIFEST-L9.sha256` 保持原样。

用户接受记录：`review/USER-ACCEPTANCE-LAPLACE-L1-L9.md`。

`review/THIRD-PARTY-REVIEW-GROK-L1.md` 至 `review/THIRD-PARTY-REVIEW-GROK-L9.md` 是原先已写、此前未提交的第三方复核，按原字节放入 `review/`。复核正文里的哈希指向当时被复核的树。

## 全树清单

`MANIFEST-L9-FULL.sha256` 列出提交 `8c17f171d8f39010221e7faadfaefb50c1b7bada` 上每一个已跟踪文件的 SHA-256。该提交是 PR #4 合进 main 的结果，在本轮文档改动之前。清单不包含它自己。本轮新增的文档是后来的文件，不属于这棵锚定树。

清单共 333 行。每行是小写十六进制 SHA-256、两个空格、然后 `./` 与相对仓库根的路径。顺序与该提交的 `git ls-tree -r --name-only` 一致。

核对时先读这个提交里的文件，再比哈希。检出该提交后，在仓库根对这份清单执行 `sha256sum -c`；也可以不检出，按清单中的路径读取该提交的文件字节并计算 SHA-256。333 条都应一致。本轮新增的文档不在这 333 条里，也不拿当前工作区里已改过的 `AGENTS.md`、`README.md` 去对这棵树。
