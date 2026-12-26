# 性能、容量与 SLO

以下是本地单 Uvicorn、单 Qdrant 的历史基线，不代表生产多副本容量。正式发布必须按目标 Provider 和环境重新校准。

## 1. 单副本合成基线

| 场景 | 最高验证档 | 历史 p95/结果 |
| --- | --- | --- |
| Chat | 100 并发，200/200 | 1122 ms |
| SSE | 200 并发，400/400 | 首 Token 2339 ms，总 2420 ms |
| Structured | 20 并发，40/40 | 300 ms |
| 商品检索 | 提供并发 12 | 60/60，106 ms |
| Embedding | 32/64/128 每批 | 43/55/80 ms |

检索并发 16 曾出现 12.5% 稳定 429，因此初始支持档为 12。429 + `Retry-After` 是有界背压，不应通过无限排队隐藏。

## 2. 初始 SLO

- 被接纳 Chat/SSE/草稿月度成功率 ≥ 99.5%。
- 合成 Chat p95 ≤ 1500 ms；SSE 首 Token p95 ≤ 3000 ms。
- Structured p95 ≤ 500 ms。
- 商品检索在支持容量内 p95 ≤ 250 ms。
- 过载拒绝 100% 使用稳定 429，拒绝 p95 ≤ 500 ms。
- 真实 Provider 暂定 Chat/SSE p95 ≤ 15 秒，必须由 staging ≥100 样本确认。

## 3. 压测

```bash
python scripts/mock_openai_provider.py
python scripts/ai_load_test.py --help
```

压测报告必须记录 commit、镜像 digest、模型别名、Provider、并发、样本、错误分类、p50/p95/p99 和测试日期；不得保存 Secret、原始 ERP 数据或真实模型内容。

## 4. 扩容原则

- 先区分 Orchestrator、Provider、Redis、Qdrant 和网络瓶颈。
- Orchestrator 水平扩容时使用共享 Redis 治理状态。
- 不得只提高 semaphore 绕过 Provider 配额、预算和 Qdrant 容量评审。
- 错误预算耗尽后暂停非紧急模型、Prompt 和 Embedding 发布，保留紧急回滚。

## 5. 流式回归基线（2026-12-25）

仅在确认 integration Compose 指向 mock-provider 后运行以下示例。服务令牌从环境读取。provider-kind 只标记报告，不改变实际路由。以下命令假设隔离端口为 24013，REVISION、IMAGE_DIGEST 取自被测容器。

```bash
python scripts/ai_load_test.py --base-url http://127.0.0.1:24013 \
  --provider-kind synthetic --scenarios sse --sse-levels 5 --rounds 20 \
  --revision "$REVISION" --image-digest "$IMAGE_DIGEST" \
  --model-alias synthetic-chat --output /tmp/ai-stream-baseline.json
```

本次使用 7e2fc2fa1f2f0010e374e4b3603239e0f7ddd53e 的运行代码，本地镜像 ID 为 sha256:45723bccc4bd247523e78ef22a9417b796527fe48d0ff681ea5bca29189a2582。压测脚本采用本次新增统计。5 并发共 100 次成功，错误率 0%。模拟模型每个片段延时 1 ms。

| 从发起请求算起，单位 ms | p50 | p95 | p99 |
|---|---:|---:|---:|
| started 事件 | 14.25 | 17.58 | 20.75 |
| 首个非空白 message_delta | 20.76 | 22.84 | 28.82 |
| completed 事件 | 27.22 | 30.53 | 35.56 |
| 流关闭 | 27.54 | 30.85 | 35.81 |

阶段分位数只统计成功样本。first_token_samples 应与成功数核对。无正文、缺终态、重复终态、异常事件顺序或显式错误均计入失败。latency_ms 覆盖全部请求。脚本生成报告后还需检查 successes、error_rate 及 error_codes。

该路径为 /internal/v1/chat/stream，不经过 Web、Frappe、Agent 工具或真实代理。对比前应固定并发、模拟延时、路由与样本量。禁止用此处的耗时作为真实模型响应承诺。
