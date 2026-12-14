# 工作区协作章程：Prigogine’s demon

> 适用工作区：`D:\Prigogine’s demon`（目录名里的撇号是 `’`，U+2019）。
> 本章程参照用户 2026-12-11 发来的《工作区协作章程（KimiCode ↔ 本机主 DSH ↔ 测试侧 DSH）》，原文副本在 `reference/AGENTS-参考-原章程.md`。原章程针对 DSH 插件与 Lean 形式化；本工作区只沿用它的分工原则、铁律和交接纪律，插件专用条款（npm 发布、bundle、shape-guard 约束等）不适用于这里。
> 任何一方开工前先读本文件和 `HANDOVER.md`。

仓库名保持 `prigogine-demon`。已有躯体的公开名称是开放世界智能躯体（普里戈金）。下一具躯体的公开名称是封闭世界智能躯体（拉普拉斯），开工决定在第 7 节。

## 0. 角色与分工（用户 2026-12-11 18:58 指定）

| 参与方 | 职责 | 边界 |
|---|---|---|
| **Kimi**（KimiCode） | 编程 / 施工：开放世界智能躯体（普里戈金）与封闭世界智能躯体（拉普拉斯）的代码、测试、说明 | 只写，不给自己的实现签字 |
| **DeepSeek** | 审计：复核 Kimi 的改动，跑测试与阴性用例，产出可复算的证据和最小复现 | 不改产品代码；只在 `review/` 下新增审计件 |
| **Grok Bot（Haro）+ 用户** | 第三方复核：独立复算施工与审计双方的结论 | Grok Bot 额度太少，**不用于生产**，不承担施工 |
| **用户（CYD / 王缪胜）** | 最终裁决；双方都不合适时升级给用户 | — |

写验分离：Kimi 写，DeepSeek 审，Grok Bot 与用户做第三方复核。
**治权条款**：任何一方不得签自己的实现。审计对象恰是审计方自己写的东西时，移交第三方复核；都不合适时升级给用户。

## 1. 五条铁律（沿用原章程）

1. **以件为准**：任何结论都要能指向文件、命令输出或哈希。禁止用“我记得”“应该是”当结论。
2. **先读后改**：同一轮内先读再改；不在同一批里两次修改同一个文件。
3. **一条链一个写入者**：审计链文件不共享写入。两个写入者同写一条链会分叉，污染所有读数。
4. **验者不写、写者不验己**。
5. **先断言观察对象，再比数值**：测量前先证明读到的字段就是判据实际读取的字段；对象断言失败就中止，不继续下结论。配负向对照。

## 2. 本原型的硬约束（不可放宽）

- 服务端档位未知、缺失或非法时一律拒绝；绝不默认 LET_GO（4）。
- 客户端 `gear`、`claimed_gear`、事件流里的 `gear.set` 都不授权；不允许自我授权。
- 审计只追加，不改写、不删除、不伪造事件。
- 上游或同伴缺席是波动，不是全局故障；不设全局围栏（fence）。
- 派生缓存可以丢弃；可疑时丢弃并从流重扫。
- 结果（`work.result`）不授权任何人。
- 一项同伴工作最多决定一次；认不出是否决定过时，宁可迟到结局，也不第二次决定。
- 不做机器神明，不接管一切。
- 原型与线上 A/B/C 并行，**不部署到 A/B/C**，除非用户明确要求。
- 不打印密钥、令牌、`.env` 值、SSH 私钥。
- **两个都完成再准备部署**。部署准备只有在开放世界智能躯体（普里戈金）与封闭世界智能躯体（拉普拉斯）都完成之后才开始。完成仍是第 5 节：DeepSeek 审计签字，且第三方复核没有未解决异议。完成不是部署许可。部署准备需要单独的清单。本条不授权部署，也不放宽上一条「不部署到 A/B/C，除非用户明确要求」。现在不写这份清单：写清单就是开始准备部署。
- 进入部署准备时，跨进程单一写入者不再是可以只声明的边界，必须解决。当前只有进程内 `threading.RLock`（`prigogine/body_loop.py` 的 `_TICK_LOCKS`，`prigogine/event_stream.py` 的 `_WRITE_LOCKS`）。第 3 节第 3 条在当前原型仍然有效：进程内写入者角色只是标签。在部署准备之前不提前做跨进程锁。
- 进入部署准备时，缺失的 LICENSE 不再是可以只声明的边界，并且阻塞发行。在那之前不代选许可证。

## 3. 已定的设计决定（不要再抛给用户选择）

用户 2026-12-10 表示不会替施工方做设计选择题。以下已按普利高津原理定下：

1. 中段原地改写的检查不在实时路径上，也不是周期性全局围栏。旁路流每步检查一个已封存文件；发现分歧就追加不可逆的 `PREFIX_DIVERGENCE`，此后档位视为未知并拒绝授权。不回滚，不围栏，接受改写到发现之间的窗口。
2. 对账检查点的哈希不写进审计链。对账游标是可丢弃的本地缓存。
3. 进程内的写入者角色只是标签，不追操作系统或密码学层面的写入者身份。
4. 先用 Python；Rust 只在以后考虑用于最小内核（档位决定、审计追加、躯体协议状态机）。

封闭世界躯体的决定写在第 7 节，同样不交给用户选择。

## 4. 工作区纪律

- GitHub 仓库已经有提交，但已签字基线的同一性仍以 `MANIFEST-R12.sha256` 的逐文件哈希为准，提交号不替代这份清单。
- 文件所有权：Kimi 拥有 `prigogine-demon/**`；DeepSeek 只在 `review/**` 下新增文件；第三方复核件在 `review/THIRD-PARTY-REVIEW-GROK-R12.md`。
- 交接产物参照原章程第 3 节，改写为本项目的形式：
  1. 范围：这一轮改了什么、没改什么。
  2. 硬约束对照：每条硬约束对应哪些测试。
  3. 自跑的测试输出原文（命令 + 结果行）。
  4. 改动文件的 sha256 清单。
  5. 已知缺口与未做事项。
  6. 平台说明：在 Windows 与 Linux 上行为是否一致（文件锁、路径、换行）。
- 交付前自己先跑过，贴出输出；不交“应该能过”的东西。

## 5. 完成定义

一份交付只有在 DeepSeek 审计签字、且第三方复核没有提出未解决异议之后，才算完成。测试全绿只是必要条件。完成不是部署许可。两具躯体都完成之前不开始部署准备；部署准备另需清单，受第 2 节约束。

## 6. 开放世界基线、部署门槛与仍开放的文档债

2026-12-13 用户接受了 R1–R12 累计基线，并已合并进 main。开放世界基线的锚点仍是 `aebaa47d4ac2f555510cb06ecb5d287fbc17600d`，其历史包含「合并已接受的 R1–R12 累计基线」`3919268f632710e44251313cb66a410b808cce03`。当前 main 以 `git log` 为准。这是开放世界一侧的用户决定。开放世界的公开名称是开放世界智能躯体（普里戈金）。仓库名不改。

这一决定不改写 `CUMULATIVE-REVIEW-INDEX-20261213.json` 与 `HANDOVER-CURRENT-20261213.md`。这两份仍是已交付包的记录。索引里的 `third_party_review` 仍是 `PENDING`，交接正文里的「第三方累计复核」仍是「待进行」。不要为了把状态改成已接受而去改这两个文件。

开放世界一侧的同一性仍以第 4 节的 `MANIFEST-R12.sha256` 为准。拉普拉斯的文件不写回这份清单。后续开放世界阶段才继续用 R 号；本开工不新开 R 阶段。

下列文档债仍然开放。拉普拉斯开工不处理它们，本轮也不决定 `stage-results` 的引用是补文件还是删掉：

- `CUMULATIVE-REVIEW-INDEX-20261213.json` 引用 `stage-results/PACKAGE-RESULT-R*.json`。仓库里没有 `stage-results/` 目录；这些文件在累计复核 zip 里。
- `prigogine-demon/examples/demo_tick.py` 会改写 `examples/_demo_data`。
- 仓库根 `README.md` 的「本地测试」只列出 `cd prigogine-demon` 后的 `python3 -m unittest discover -s tests -v`。
- `.gitignore` 忽略 `dist/`，同时 `dist/prigogine_demon-0.1.0-py3-none-any.whl` 仍被 git 跟踪。
- `MANIFEST-R12.sha256` 有 267 行，且不列出它自己；`VERIFICATION-R12.json` 的 `manifest_files` 是 268。

为拉普拉斯开工时，不要改 `HANDOVER.md`、`HANDOVER-CURRENT-20261213.md` 或累计索引来给拉普拉斯让位。

## 7. 封闭世界智能躯体（拉普拉斯）

本节是章程，不是菜单。用户不替施工方做设计选择。下列条目已定，Kimi 按此实现 L1，不再把选项交回用户。

阶段号从 **L1** 起，单独编号。禁止把拉普拉斯的工作标成 R13 或任何 R 号。L 阶段的逐文件清单沿用第 4 节交接第 4 条，文件名用 `MANIFEST-L<n>.sha256`，不改 `MANIFEST-R12.sha256`。L1 的实现交付再写这份清单；本条不要求在写代码之前先造清单文件。

角色不变，见第 0 节。Kimi 实现，DeepSeek 审计并且只在 `review/` 下新增，Grok Bot 与用户做第三方复核。写作者不给自己的实现签字。不要改已交付的 `review/THIRD-PARTY-REVIEW-GROK-R12.md` 来登记拉普拉斯。

### 7.1 前提

「封闭世界」指一件已经声明关闭的小世界，并且只在这件小世界内部可判定。旧 entropy-runtime 拉普拉斯病理的故障，是把它做成了模块级单例、可逆对账和单一中心。拉普拉斯不接管开放世界，也不放宽第 2 节。

它只回答：在这个封闭世界里，规则是否推出 q。它不回答世界应该长什么样，也不重排世界。没有修复后的事实集，没有对齐后的世界，没有供别人应用的差量。

### 7.2 封闭必须可核验

输入带 `world_id`、`facts_hash`、`rules_hash`。三者都由调用方随这次输入给出。拉普拉斯按下面的典范编码重算哈希。对不上或缺失，返回 `unknown`，证明为空。输入自相矛盾时同样返回 `unknown`，证明仍绑定已经核验的快照，见第 7.8 节。这是「档位未知则拒绝」在推理上的形式。

`world_id` 只是这次声明的标识，原样写进结论与证明。不查登记表，不把同一个 `world_id` 拼到别的事实上去。空字符串视为缺失。

哈希是声明内容的哈希，不是包含哈希字段本身的哈希。只用 `hashlib.sha256`，十六进制小写，长度 64。编码是 UTF-8 的典范 JSON：`json.dumps(..., ensure_ascii=False, sort_keys=True, separators=(",", ":"))`。排序按 Unicode 码点，不按 locale。事实与规则都按集合理解：典范化时去重，顺序不进哈希。

- 文字是 `{"atom": <非空字符串>, "neg": <bool>}`。`neg: false` 是肯定文字。
- 事实的典范形是文字对象的数组，按 `(atom, neg)` 排序（`false` 在 `true` 前），去重。
- 一条规则是文字数组，同样排序、去重。规则集按每条规则的典范 JSON 字符串排序，再去重。重言式规则（同一子句里同时有某原子与其否定）仍留在哈希里。空数组的典范形是 `[]`。
- 例：唯一事实「p」的典范字节是 `[{"atom":"p","neg":false}]` 的 UTF-8。

哈希不符或 `world_id` 缺失时，证明是空字节 `b""`，结论上的 `world_id`、`facts_hash`、`rules_hash` 都是 `None`。不回写调用方送来的、未能核验的哈希。

### 7.3 结论不授权

输出是主张，不是权威。`claim_only` 永远是 `True`，包括 `unknown` 和 `unconfirmable`。`LaplaceClaim` 在构造时若 `claim_only` 不是 `True` 就拒绝构造。

结论不写档位，不写审计链，不做 `self_authorize`。它不是 `gears.GearDecision`，没有 `server_gear` 字段，也没有 `allowed`。把结论对象塞进 `decide_authorization` 的 `server_gear`，得到的仍是拒绝，原因是 `unknown_or_missing_server_gear`。

### 7.4 有界

步数、节点或记忆的预算用尽时，返回 `unconfirmable`。预算是确定性计数，不用墙上时钟，因此同一输入可以复算、可以审计。

预算只来自这次输入的 `max_steps`、`max_nodes`、`max_memory`。没有模块级默认预算，不读环境变量。缺预算、负数、或 `bool`（`True`/`False` 不是计数）视为输入缺失，返回 `unknown` 且证明为 `b""`。`0` 是合法预算：还没开始消解就可以判定的输入层矛盾仍返回 `unknown`；只要还需要构造一个归结式，就返回 `unconfirmable`。

三个计数：

- `max_steps`：构造归结式的次数，含重言式和重复式。各阶段累加，不重置。
- `max_memory`：同样按构造出的归结式个数累加，不重置。它不是进程 RSS。
- `max_nodes`：当前这一阶段子句表的长度上限，不跨阶段累加。初始表已经超过，或再追加一条就会超过，则 `unconfirmable`，并且不追加那一条。

用尽时不返回半截的 `entailed`、`refuted` 或 `unknown`。无副作用的断言在第 7.10 节。

### 7.5 状态

`status` 只能是 `entailed`、`refuted`、`unknown`、`unconfirmable` 四者之一。没有布尔结论。推不出就是 `unknown`，不得折成 `refuted`，也不得折成假。

- `entailed`：规则和事实在经典逻辑下推出 q。
- `refuted`：推出 q 的否定。
- `unknown`：两者都推不出；或输入缺失、哈希不符、自相矛盾；或理论集本身导出了空子句。
- `unconfirmable`：预算在作出上述判定之前用尽。

理论集本身导出空子句时，状态是 `unknown`。此时禁止靠爆炸原理返回 `entailed` 或 `refuted`，即使 q 和 ¬q 都能从矛盾里导出。这就是「矛盾则 unknown，不挑一边」。

加入事实不得把 `entailed` 变成 `refuted`。加入之后若世界变成矛盾，状态是 `unknown`。

### 7.6 语言与接口

L1 的语言是有限命题子句。原子是标识符，没有函数符号，不生成输入之外的新名字。事实是文字。规则是子句。q 是一个文字。世界必须已经是有限的、声明好的；不在包内做一阶搜索。

代码位置是子包 `prigogine-demon/prigogine/laplace/`，导入名 `prigogine.laplace`。不新开顶层包。R9–R12 固定的 wheel 与 RECORD 边界不重开：不改 `prigogine-demon/pyproject.toml` 的 `include`（已有 `prigogine*`，子包落在里面），不改 `review/strip_wheel_tests.py`。纯度靠测试，不靠另做一个发行物。

对外只有 `prigogine.laplace.answer(world: ClosedWorld) -> LaplaceClaim`。不接受字典，避免调用方夹带 `gear`、流根或其他未声明字段。包内可以分模块，每个模块都接受同一套纯度扫描。测试放在 `prigogine-demon/tests/test_laplace_l1.py`，不放进 `prigogine/laplace/`，以免以后为它改 RECORD 过滤。

`ClosedWorld` 与 `LaplaceClaim` 都是冻结的 dataclass。

`ClosedWorld` 的字段只有：

- `world_id: str`
- `facts: tuple[Literal, ...]`
- `rules: tuple[Clause, ...]`
- `facts_hash: str`
- `rules_hash: str`
- `q: Literal`
- `max_steps: int`
- `max_nodes: int`
- `max_memory: int`

`Literal` 的字段只有 `atom: str`、`neg: bool`，都没有默认值。`Clause` 的字段只有 `literals: tuple[Literal, ...]`，没有默认值。`ClosedWorld` 的字段都没有默认值。`LaplaceClaim` 除 `claim_only` 固定为 `True` 外，其余字段没有默认值。

`LaplaceClaim` 的字段只有：

- `status: str`
- `claim_only: bool`（只能是 `True`）
- `world_id: str | None`
- `facts_hash: str | None`
- `rules_hash: str | None`
- `proof: bytes`

没有别的字段。q 写在证明字节里，不另占一个权威字段。

### 7.7 纯度与单向依赖

拉普拉斯不导入普里戈金运行时模块，不碰盘、网、时钟或随机，没有模块级可变状态。同一输入，同一输出，包括证明字节。

Python 导入 `prigogine.laplace` 时会先执行 `prigogine/__init__.py`，而该文件今天会导入运行时。这是开放世界包已经存在的入口，不是拉普拉斯对运行时的依赖。L1 不改 `prigogine/__init__.py`，父包也不导入 `prigogine.laplace`。把父包改成惰性导入会改动开放世界的导入行为，留给以后的单独阶段，不在 L1。

导入扫描只读 `prigogine/laplace/` 下每个 `.py` 的 AST，写法对齐 `prigogine-demon/tests/test_packaging_r9.py` 和 R9–R12 对 wheel／RECORD 的结构核对：先读工件本身，再下断言。允许的导入只有：

- `from __future__ import annotations`
- `hashlib`、`json`、`dataclasses`、`typing`、`enum`
- 指向 `prigogine.laplace` 或其子模块的绝对导入，以及包内相对导入

其余导入一律失败，包括 `prigogine` 的其他子模块、`audit_chain`、`followers`、`os`、`pathlib`、`io`、`shutil`、`tempfile`、`sqlite3`、`socket`、`http`、`urllib`、`requests`、`time`、`datetime`、`random`、`secrets`、`importlib`。AST 里不得出现 `open`、`eval`、`exec`、`compile`、`__import__`。`hashlib` 只许 `sha256`。

模块顶层只许导入、类、函数、文档字符串，以及由常量组成的赋值（`str`、`int`、`bool`、`None`、以及它们的元组）。不许模块级的 list、dict、set、调用，也不许 `lru_cache`。函数内部的局部变量可以变，但去重集合只做成员判断，禁止按集合的迭代顺序取子句。

依赖是单向的。拉普拉斯不依赖普里戈金。普里戈金以后可以把拉普拉斯当库来调用。双向依赖会变成一个中心。L1 不把调用接进躯体：不改 `body_loop.py`、`event_stream.py`、`gears.py`、`derived_state.py`、`local_bodies.py`、`absence_edges.py`、`audit_chain/`、`followers/`。以后若调用，调用点在 tick 锁之外；拉普拉斯仍然不写流。

### 7.8 不碰链，证明绑定这张快照

调用方决定要不要把证明轨迹追加到它自己的流上。那是调用方的追加，仍遵守审计只追加。拉普拉斯不写任何流，不进入 tick 锁，不碰流根，不提供 `append` 函数。

证明绑定这张快照：只要输入通过了核验，证明字节里就有 `facts_hash`，并同时有 `rules_hash`、`world_id` 和 q。只绑事实哈希还对不上那一个被声明的世界，所以规则、标识和查询一并绑进证明。证明是典范 JSON 的 UTF-8 字节，无尾随换行，键由 `sort_keys=True` 排定。空证明只用于核验失败，字节就是 `b""`。

通过核验之后，证明对象始终带这些键：`assumption_entail`、`assumption_refute`、`claim_only`、`facts_hash`、`q`、`rules_hash`、`status`、`stopped`、`theory_clauses`、`trace`、`world_id`。`claim_only` 是 JSON `true`。`stopped` 平时是 JSON `null`；只有 `unconfirmable` 时是 `"budget"`。`assumption_entail` 是 ¬q 的单位子句，`assumption_refute` 是 q 的单位子句。¬q 就是把 q 的 `neg` 取反；q 本身是否定文字时，¬q 是对应的肯定文字。阶段没跑到也照样写上，便于核对 q，但它们不是已运行的标记。跑过哪些阶段只看 `trace` 里的 `phase`。

`theory_clauses` 是进入消解的初始子句：先是事实的单位子句（典范顺序），再是去掉重言式之后的规则（典范顺序）。子句是文字数组。空子句是 `[]`。

消解轨迹里每一步的键是：`added`、`atom`、`duplicate`、`kind`、`left`、`phase`、`resolvent`、`right`、`tautology`。`kind` 固定为 `"resolve"`。`phase` 是 `"theory"`、`"entail"` 或 `"refute"`。`left` 是较小下标，`right` 是 given 子句下标，并且 `left < right`。`resolvent` 是规范化后的文字数组。被丢掉的重言式或重复式仍留下这一步，`added` 为 `false`，并用 `tautology` 或 `duplicate` 标明原因。

输入层矛盾不进入消解。事实里同时有某原子与其否定时，`trace` 只有一条 `{"atom": <码点最小的那个原子>, "kind": "input_contradiction"}`。规则规范化后出现空子句时，同样不消解，`trace` 是 `[{"atom": null, "kind": "input_contradiction"}]`。两种输入层矛盾都返回 `unknown`，证明仍绑定快照，且不消耗预算。事实互补优先于空规则。

### 7.9 已定的判定程序

核验与判定的顺序固定如下。

1. 结构：类型必须是上述 dataclass；`atom` 是非空 `str`；`neg` 是 `bool`；预算是 `bool` 以外的、大于等于 `0` 的 `int`；两个哈希是 64 个小写十六进制字符。失败则 `unknown`，`proof == b""`，三个快照字段为 `None`。
2. 按第 7.2 节重算哈希。不符则同样是空证明的 `unknown`。
3. 输入层矛盾（事实互补，或规则规范化后为空子句）则 `unknown`，不消解，不消耗预算。证明仍含第 7.8 节的全部键；`theory_clauses` 照常填写；`trace` 只有那一条输入层矛盾记录。
4. 对理论集 Γ（事实加规则，不含 q）做下面的有序归结。导出空子句则 `unknown`，然后停止。预算用尽则 `unconfirmable`，然后停止。
5. 这一阶段的初始表是原始 Γ 加上 ¬q 的单位子句，不是理论阶段的饱和集。导出空子句则 `entailed`，然后停止。预算用尽则 `unconfirmable`。计数不重置。
6. 从原始 Γ 加上 q 这一假设单位子句，再做一次。导出空子句则 `refuted`。预算用尽则 `unconfirmable`。都没有空子句则 `unknown`。计数不重置。

给定子句算法（每一阶段从自己的初始表、`given = 0` 开始）：

- 子句按插入顺序放在表里。新归结式追加在表尾。阶段开始时，若初始表长度已经大于 `max_nodes`，返回 `unconfirmable`，不构造归结式；此前阶段已经写入的 `trace` 保留。
- `given` 从 0 走到表尾。对每个 `given`，`prev` 从 0 走到 `given - 1`。
- 在这一对子句上，互补原子按码点从小到大，逐个构造归结式。
- 构造前若 `steps >= max_steps` 或 `memory >= max_memory`，返回 `unconfirmable`，不构造这一式。
- 然后 `steps` 与 `memory` 各加 1。规范化归结式：文字按 `(atom, neg)` 排序去重；子句内部互补则为重言式，不追加。与表中已有子句文字集合相同则为重复，不追加。否则若 `len + 1 > max_nodes`，返回 `unconfirmable` 且不追加。否则追加。
- 追加出空子句后立刻停止这一阶段，并按上面的第 4–6 步解释结果。不继续生成更后面的式。
- 去重只用文字集合的成员判断。取下一对子句时只按表下标，不按集合的迭代顺序。

这个顺序是 L1 的证明演算。证明字节由它唯一确定。

### 7.10 L1 要覆盖的测试

测试模块是 `prigogine-demon/tests/test_laplace_l1.py`。下面这些方法都要有。观察对象先是 `answer` 的返回值，以及 `prigogine/laplace/` 的源码；对象对不上就停，不往下比字节。凡是改了事实或规则的用例，都按第 7.2 节重算对应哈希再传入。沿用旧哈希会在核验步得到空证明的 `unknown`，阴性对照就读错了对象。

正向夹具「钥匙」：事实只有肯定文字 `p`；规则只有一条 `(¬p ∨ r)`；q 是肯定文字 `r`；`world_id` 是 `"w"`；两个哈希按第 7.2 节重算后传入；三个预算都是 `32`。期望 `entailed`，`claim_only is True`，证明里的 `facts_hash` 等于重算值。

- `test_two_calls_identical_proof_bytes`：对钥匙调用两次，两次 `proof` 字节相同，两次结论相同。
- `test_adding_a_fact_does_not_turn_entailed_into_refuted`：加上与推导无关的肯定事实 `s` 之后仍是 `entailed`。再改为加上 `¬p`，状态变成 `unknown`，不是 `refuted`。
- `test_missing_fact_is_unknown_not_refuted`：事实仍只有 `p`，q 改为 `s`。状态是 `unknown`，不是 `refuted`。
- `test_missing_hash_is_unknown`：`facts_hash` 为空字符串，或改动一位。状态是 `unknown`，`proof == b""`，快照字段是 `None`。
- `test_complementary_facts_are_unknown`：事实同时有 `p` 与 `¬p`，即使 `max_steps` 为 `0`，状态仍是 `unknown`，证明绑定核验过的 `facts_hash`。
- `test_derived_contradiction_is_unknown`：事实 `p`，规则是单位子句 `¬p`，q 是 `r`，预算 `32`。状态是 `unknown`。把 q 改成 `p` 也是 `unknown`，不是 `entailed`。
- `test_budget_exhaustion_is_unconfirmable_without_side_effects`：钥匙夹具的 `max_steps` 改为 `0`。状态是 `unconfirmable`，`stopped` 是 `"budget"`。调用期间不写盘。
- `test_import_scan_and_no_module_state`：按第 7.7 节扫描 AST。
- `test_no_disk_write`：包装 `builtins.open` 以及 `pathlib.Path.write_bytes`、`write_text`。包装只包住这一次 `answer` 调用，不把 `import prigogine` 算进去。钥匙夹具调用期间命中次数为 0；调用前后 `prigogine/laplace/` 的文件集合与文件字节不变。`answer` 的参数里没有路径。
- `test_changing_a_used_rule_changes_output_bytes`：把钥匙规则改成 `(¬p ∨ s)`。`proof` 字节必须改变，状态变为 `unknown`。
- `test_deleting_a_key_fact_downgrades_entailed_to_unknown`：删掉事实 `p`，规则仍是 `(¬p ∨ r)`，q 仍是 `r`。状态从 `entailed` 降为 `unknown`，不是 `refuted`。
- `test_claim_cannot_enter_server_gear`：结论不是 `GearDecision`，没有 `server_gear`。对 `entailed` 的结论调用 `decide_authorization(server_gear=claim, action="shell")`，`allowed` 为 `False`，`reason` 为 `unknown_or_missing_server_gear`。拉普拉斯源码里不得出现 `server_gear`、`decide_authorization`、`self_authorize`、`GearDecision`、`LET_GO`。

拉普拉斯的判定不使用文件锁、路径或时钟，因此不依赖 POSIX。同一输入在 Windows 与 Linux 上应得到同一 `proof` 字节。交接第 6 条仍要写明实际跑过的平台。

### 7.11 L1 明确不做

- 不实现成模块级单例，不做可逆对账，不做单一中心。
- 不把拉普拉斯接进 tick，不写流，不改档位。
- 不部署，不准备部署清单，不代选 LICENSE，不做跨进程锁。
- 不重开 R9–R12 的打包边界，不把测试或基准塞进 wheel。
- 不处理第 6 节的文档债，不改 R12 清单、累计索引和 `HANDOVER-CURRENT-20261213.md`。
