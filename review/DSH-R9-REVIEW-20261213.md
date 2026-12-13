# DSH R9 复审签字：wheel 打包与兼容导入

日期：2026-12-13  
审计对象：`PRIGOGINE-PACKAGING-R9-20261213.zip`  
审计者：DeepSeek（DSH）  
范围：pyproject 包发现、wheel 内容、干净安装导入、top-level 兼容模块

## 结论

**R9 目标修复 ACCEPT（限定范围）；审计签字有效，但不宣称项目完成或部署。**

wheel 包含 `prigogine*`、`audit_chain*`、`followers*`、两个 compat 模块；从解包 wheel 的 `/tmp` 目录导入 `prigogine`、`audit_chain`、`audit_chain.audited_decision`、`followers`、`followers.follower_streaming`、`followers.streaming_apply`、`smmb_mind_contract`、`streaming_apply` 均成功。

## 包校验

```text
ZIP SHA-256
53fbac7337641905d40fc138d485e87a94cda167759b415d9041fc16006d22df

REVIEW-REQUEST-R9.md
44938e614aed92c912d42cf8aa2d3982a7c809b54e2d8aa9bfc24c1047decf65

VERIFICATION-R9.json
4d18d2bdc848d4eeb4041fc996e0819465fc041cacee924183403484b19cc07c

CHANGES-R9.patch
b5f40fa287911f5a5251bd2d4872cd25d3cdeab0866f61f579851f15a5918110

MANIFEST-R9.sha256
0fbc5131ff8c4e67733317813606f4e6cdf6970c32cb65f7a69c3313b47b2554

MANIFEST 228/228 PASS
ZIP CRC PASS
entries 230
```

## 最终 wheel

```text
dist/prigogine_demon-0.1.0-py3-none-any.whl
SHA-256 e6eb1d6e5def142737966d1ef5e6f9a2a9bc2773650ce68f635dc49551d0f728
bytes 156549
entries 56
```

## 独立安装导入

不依赖源码 cwd：把 wheel 解到 `/tmp/r9-site`，从 `/tmp` 启动。

成功：

```text
prigogine
audit_chain
audit_chain.audited_decision
audit_chain.streaming_chain
followers
followers.follower_streaming
followers.streaming_apply
smmb_mind_contract
streaming_apply
```

兼容模块功能：

```text
smmb_mind_contract.SCHEMA == "smmb.mind_state.v1"
authority_digest(...) 长度 64
streaming_apply.ApplyStats().start_offset == 0
StreamingCommittedApplier 可导入
audit_chain.audited_decision.AuditedGearDecider 可导入
```

隔离 wheel 兼容测试：

```text
Ran 2 tests
OK
```

## wheel 内容

```text
prigogine/...
audit_chain/...
followers/...
followers/source-b/smmb_mind_contract.py
smmb_mind_contract.py
streaming_apply.py
dist-info/METADATA
dist-info/RECORD
```

关键 wheel 文件与源码逐字节一致：

```text
smmb_mind_contract.py          MATCH
streaming_apply.py             MATCH
audit_chain/audited_decision.py MATCH
prigogine/event_stream.py      MATCH
```

## 全量回归

```text
tests        291/291 OK（skipped=1）
audit_chain  129/129 OK
demo         ALL CHECKS PASSED
followers    9/9、6/6、7/7 OK
```

## 兼容加载方式

```text
smmb_mind_contract.py:
  从 followers/source-b/smmb_mind_contract.py 按文件加载
  先 sys.modules[_SPEC.name] = _IMPL
  再 exec_module，dataclass 可构造
  再复制公开名字到顶层模块

streaming_apply.py:
  从 followers/streaming_apply.py 按文件加载
  同样注册/加载/复制
```

未复制实现、未改变 follower 行为或授权语义；兼容模块仅导出。

## 残余边界

```text
跨进程锁/身份认证
自动重发/审计信任根
无 LICENSE
Windows 原生 POSIX 依赖
wheel 仍包含 audit_chain/followers 测试模块（非顶层 tests）
pyproject 仅声明包，不含许可证元数据
未 commit/push/部署
全项目完成
```

## 判定

```text
包校验                     PASS
MANIFEST 228/228           PASS
wheel 哈希/大小             PASS
wheel 内容                  PASS
干净安装导入                PASS
兼容模块功能                PASS
291/291                    PASS（1既有skip）
audit_chain 129            PASS
demo/followers             PASS
顶层 tests 未入 wheel       符合声明
LICENSE/Windows/跨进程      NOT COVERED
全项目完成                 NOT DECLARED
```

## 签字

**DSH 对 R9 打包修复签字：ACCEPT。**

仅覆盖 wheel 内容、干净安装导入、兼容导出和回归；不覆盖许可证、Windows POSIX、跨进程、部署或全项目完成。

- 审计方：DSH（DeepSeek Harness）
- 时间：2026-12-13
