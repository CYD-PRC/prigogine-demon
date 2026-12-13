# 第三方累计复核指南（R12 基线）

## 1. 校验累计包与当前源码

先核对交付回复给出的累计 ZIP SHA-256。包内包含：

- 当前源码包 `PRIGOGINE-AUDIT-BENCH-R12-20261213.zip`；
- 当前 `MANIFEST-R12.sha256`；
- 最终 wheel；
- R1–R12 的 DSH 签字报告与状态单；
- R7 初版 CHANGES REQUIRED 及 R7R2 修复谱系；
- `SIGNED-CHAIN-VERIFY-20261213.json` 与逐轮 diff。

```bash
sha256sum PRIGOGINE-AUDIT-BENCH-R12-20261213.zip
# 应为 0dccf8c3dabb2bf47bf8c3cd58e1491f8aef1f0002ab93053686b2640d9351d8

unzip PRIGOGINE-AUDIT-BENCH-R12-20261213.zip -d current
cd current
sha256sum -c MANIFEST-R12.sha256
# 267/267 OK
```

## 2. Linux 独立复算

```bash
cd current/prigogine-demon
python3 -m unittest discover -s tests
cd audit_chain && python3 -m unittest discover
cd .. && python3 examples/demo_tick.py
cd followers
python3 -m unittest discover -s tests
python3 -m unittest discover -s real_apply -p 'test_*.py'
python3 -m unittest discover -s proof_window -p 'test_*.py'
```

参考结果：291、129、demo、9、6、7 全部通过；tests 有 1 项既有 skip。

## 3. 重点阴性／并发用例

```bash
cd current/prigogine-demon
python3 -m unittest tests.test_recovery_integrity_r1 -v
python3 -m unittest tests.test_recovery_hash_chain_r2 -v
python3 -m unittest tests.test_recovery_event_id_gaps_r3 -v
python3 -m unittest tests.test_recovery_anchor_r4 -v
python3 -m unittest tests.test_sender_review_policy_r5 -v
python3 -m unittest tests.test_sender_review_backfill_r6 -v
python3 -m unittest tests.test_human_review_resolution_r7 -v
python3 -m unittest tests.test_stream_write_lock_r8 -v
python3 -m unittest tests.test_packaging_r9 -v
```

重点观察：不会第二次决定、结果不授权、无自动重发、人工并发最多一条 resolution、同 root 写锁、索引可丢弃、所有锁仅进程内。

## 4. wheel 与 RECORD

最终 wheel 应有 25 个条目，且不应包含：

- `test_*.py`
- `followers/tests/`、`real_apply/`、`proof_window/`、`bench/`
- `audit_chain/bench.py`、`bench_fingerprint.py`、`bench_mmr.py`、`bench_resume.py`、`gen_chain.py`

`legacy_load.py` 必须保留。RECORD 的文件清单、哈希和大小应与 wheel 自洽。

## 5. 第三方结论请明确区分

```text
包／清单同一性
声明范围内的测试与反例
DSH 签字是否可复核
是否存在未解决异议
是否接受当前累计基线
```

不要把累计 ACCEPT 写成独立密码学信任根、跨进程互斥、Windows 原生支持、许可证确认或全项目完成。
