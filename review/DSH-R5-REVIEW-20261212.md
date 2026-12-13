# DSH R5 复审签字：发送方人工复核待办

日期：2026-12-12  
审计对象：`PRIGOGINE-SENDER-REVIEW-R5-20261212.zip`  
审计者：DeepSeek（DSH）  
范围：发送方收到 `unconfirmable` / `item_unknown` 后写 `work.review.required`，不自动重发/授权

## 结论

**R5 目标修复 ACCEPT（限定范围）；审计签字有效，但不宣称人工裁决流程或项目完成。**

R5 在发送方自有流中追加人工复核待办，先写待办、再写 `work.result.seen`，两种追加失败、重启/删游标、多接收方、伪 offer 和结果不授权均通过独立复算。

## 包校验

```text
ZIP SHA-256
49954ef6566663d68a0d689b2cba6b2d69f7b38143eb0bfe18d126fa9eb8efbe

REVIEW-REQUEST-R5.md
18c8da3968ad65df6d51728b2f3135ef06f0da26119dd2a3ba1b66fc4a537242

VERIFICATION-R5.json
adc5f0c92746476a63e91b38671fa392c7fddab8cd8d076a7dd20b7a60d0bb7e

CHANGES-R5.patch
e24ca6bb86e3019eb79ec0b05cabf9aebe11f49c148f71e1be1855f3bd5141e1

MANIFEST-R5.sha256
2a424d1247bfc787e15c7a78c9a84ea00483b2efe881b67603ff727005080de8

MANIFEST 142/142 PASS
ZIP CRC PASS
entries 156
```

## 独立复算环境

```text
C / Python 3.11.6
/root/entropy-staging/dsh-r5-review-20261212
上传 ZIP、校验 142/142、解包后隔离运行
C 生产服务/文件未改
```

Kimi 自跑未作为签字依据。C staging 清理仍受熵守卫拒绝，未重试；不在生产路径。

## 7 项定向反例

```text
unconfirmable_requires_manual_review ... ok
item_unknown_requires_manual_review ... ok
other_outcomes_no_review ... ok
review_append_failure_delays_seen ... ok
seen_failure_after_review_no_duplicate ... ok
multiple_receivers_distinct_reviews ... ok
review_record_never_offer_or_echo ... ok

Ran 7 tests in 0.138s
OK
```

## 全量回归

```text
tests         Ran 270 in 37.807s   OK (skipped=1)
audit_chain   Ran 129 in 79.471s   OK
demo          ALL CHECKS PASSED
followers     9/9、6/6、7/7 OK
```

## 独立旧 seen 补写探针

场景：发送方自有流已有 `work.result.seen`，但缺 `work.review.required`；重新读到 peer result：

```text
review_count          1
seen_count            1
review_status         pending_human_review
review_authorization  false
```

补写成立。

## 代码审查

新增：

```text
WORK_REVIEW_REQUIRED_KIND = "work.review.required"
REVIEW_OUTCOMES = {"unconfirmable", "item_unknown"}
ECHO_KINDS 加入 work.review.required
_peer_work_offer_id 排除 review / result / result.seen
_feed_review_required_memory 按 (peer, result_event_id) 去重
```

路径：

```text
收到 review 类 result:
  若 review 缺失 -> append work.review.required
  review 成功 -> review_mem.add
  再 append work.result.seen
  review append 失败 -> error，游标不前进
  seen append 失败 -> error，游标不前进；review_mem 已防止重复待办
```

payload：

```text
status                 pending_human_review
manual_review_required true
automatic_reoffer      false
result_is_authorization false
fenced                 false
outcome / work_id / peer / result_event_id
```

## 残余边界

### 1. 只有待办，没有人工裁决

R5 不实现人工裁决、关闭、重发或超时策略。  
`work.review.required` 只表示“待人工复核”。

### 2. 旧 seen 补写的触发条件

补写依赖该结果被重新读到（删游标、结果仍在游标之后或全量重扫）。  
如果游标已经越过结果且未删除，普通重启不会主动回扫旧 `work.result.seen`。  
R5 未提供后台全局回扫；这是运营边界，不是自动补写保证。

### 3. 其他

```text
人工复核流程
其他历史记忆丢失
checkpoint 独立信任根
跨进程单写者
Windows POSIX 依赖
全项目完成
```

## 判定

```text
包校验                     PASS
MANIFEST 142/142           PASS
R5 7/7                     PASS
全量 270                    PASS（1既有skip）
audit_chain 129            PASS
demo/followers             PASS
旧 seen 补写                PASS（重读触发）
review 失败游标不前进        PASS
seen 失败不重复待办          PASS
review 非 offer/echo         PASS
result_is_authorization      false
自动重发                     false
人工裁决流程                 NOT IMPLEMENTED
全项目完成                   NOT DECLARED
```

## 签字

**DSH 对 R5 目标修复签字：ACCEPT。**

仅覆盖“记录 pending_human_review 待办、顺序、失败恢复、去重、非 offer/非授权”；不覆盖人工裁决/关闭/重发、旧结果未重读时的主动补写及其他既有边界。

- 审计方：DSH（DeepSeek Harness）
- 时间：2026-12-12
