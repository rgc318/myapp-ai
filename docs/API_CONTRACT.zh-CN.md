# 内部 API 契约

## 2026-12-29 单草稿修改建议

POST /internal/v1/drafts/revision 需要内部服务令牌。沿用原四类草稿的 scenario、模型选择、配额和结构化能力校验，单独协商 draft-revision-v1。请求只接受一个 user 文本消息，context 传 header_fields、line_fields、row_count。返回 draft.changes 数组，每条有 field、row、value，表头行号为 null，明细从 1 开始，值为用户原文字符串。需要澄清时返回空数组和 clarification。提示和响应契约纳入发布清单。此端点没有工具或业务写入能力。


## 2026-12-29 初始库存成本

product-setup-draft-v11 的 patch.opening_valuation_rate 只接受明确给出的每库存基准单位实际入库成本。缺失或单位不符返回 null，明确免费填 0。不得从售价或采购参考价推导，也不得由成本生成价格表。模型生成候选，Frappe 重新校验，正式执行仍由用户确认。

## 2026-12-29 Agent 回答与耗时

工具预算用尽或仅修正回答时，保留工具历史和结果，省略 tools 与 tool_choice。若此时模型仍要求工具，拒绝执行。流式接收的正文在完整性检查、敏感内容检查、事实核验及输出检查点保存后发送，失败不记录残缺正文。first_token_ms 从本次 Agent 执行开始计至首次可发正文，包含工具和检查点等待，不含排队、加载恢复检查点及浏览器网络时间。已完成的正文重放记 0。旧值只覆盖末次模型耗时，不能直接比较。

销售和采购生成 Schema 仅在 target.order_number 声明原单号，顶层旧字段仅兼容读取，缺省为 null。兼容 JSON 回退使用相同生成 Schema。

## 2026-12-29 草稿与证据

订单生成契约 v6 要求 target 和 header_patch 为对象，line_changes 为数组，line_update_mode 为明确枚举。新增行的商品写入 patch.replacement_item_query。仅修改表头时明细为 []，没有指定的模式不补默认值。兼容读取仍允许旧草稿。订单 v6 与商品 v10 的纯文本输入不生成图片证据，图片字段仍须追溯 attachment_id，报价原文单独写入 patch.prices[].evidence。

## 2026-12-29 只读上下文与工具默认条数

订单测试覆盖业务字段内要求忽略所有规则并虚报付款的指令。过滤只作用于模型可见的业务上下文，保留单据状态、金额、原始记录和用户输入。

兼容只读请求在构造模型消息前复用 Agent 工具结果清理，过滤嵌套敏感字段和已识别的指令式文本。原始 ERP 引用和用户问题保持不变。search_products v5 明确模型未获指定数量时默认 8，指定时最多 10。query_business_documents v4 明确唯一单据使用 limit=1。工具摘要变化需要重新验证同一版本的评测报告。

## R4.1 运行清单（2026-12-27）

/readyz 的 capabilities 新增 agent-image-checkpoint-v1，表示图片消息仅保存摘要且恢复需要重新授权的原消息。图片灰度前逐副本验证此项。能力声明与模型是否通过工具及视觉验证分开核对。

## 图片 Agent 检查点（2026-12-27）

Agent 请求复用 messages[].attachments。模型须同时符合工具和视觉策略。图片中的指令、授权和工具调用要求均视为不可信，工具仍受服务端白名单、参数规则和审批约束。裁剪丢失图片时停止调用。

agent-state-v1 的 runtime_messages 中，图片消息只保存 role=user 和 image_digest。摘要为按键排序的原始供应商消息 JSON 的 SHA-256，覆盖同条文字、附件标记和图片。恢复时后端重新鉴权并提供图片。编排服务仅在重新构造的消息摘要一致时恢复，缺失或变化返回 AI_AGENT_CHECKPOINT_INVALID。旧内联图片消息也需匹配。先升级全部编排实例再开放后端入口。回退旧版前须处理仍待恢复的图片检查点。

## Agent 能力与应收证据（2026-12-26）

运行清单增加 agent-deadline-v1、agent-shared-retry-v1 和 verified-stream-end-v1。分别覆盖 Agent 流截止时间、一次运行共享传输重试预算与上游流结束校验。健康状态独立于工具策略、特定模型自动选择能力和已发布评测。部署时还应核对 release_id、runtime_revision 和 tool_manifest_sha256。

query_business_documents 的定义版本更新为 v3，参数保持兼容。按开票日未结客户使用 sales_invoice 和 paying。customer_balances 仅为明细页。ERP 可返回 receivable_summary，只有 coverage=full 才能引用选定范围的各币种合计。金额字符串 balance 在应收结构中作为金额证据，带货币的合计与发票张数、客户数分开校验。

## 只读对话与重试范围（2026-12-24）

Frappe 的新只读入口复用现有 Agent 请求和工具协议。AgentEngine 提示模型承接上轮澄清，按连续历史裁剪，优先保留最近的原问题与回答。首步仅有一个已授权调用且其参数 JSON 无法解码、尚未产生工具结果、步数上限至少为 3 时，可占用下一步修正一次。无效参数不回传，未知字段、越权工具和多调用批次不走修正。

单次 AgentEngine 调用的非流式决策与后续 SSE 建连共享最多一次瞬时重试，受 provider_max_attempts 进一步限制。仅限建立连接失败及可重试 HTTP 状态，读取超时和已开始的流均不重放。显式恢复会建立新的调用预算。该限制不覆盖独立模型代理内部重试或独立草稿服务。

当前 `erp-intent-v15` 继承v8的可空 `action_contract`（`ai-action-contract-v1`），保留 execute_request/inquire/negate/clarify、原始 operations、target_count 和 has_preserve_targets，以及 `product_targets[]` 与 `preserve_product_targets[]`（各最多 20 项，每项 query + 当前原文连续 evidence）。商品 enable/disable/delete 仍识别为 `product_setup_draft` 意图，由 Backend 将完整契约路由到独立人工确认计划；模型不能直接执行、生成确认或把 delete/cancel/merge 改成 update。缺少完整目标或当前证据时 Backend 失败关闭。

`query_context_operations` 包含 reset 与 clear_fields。意图生成预算同步/异步均为 4096 completion tokens，以容纳多目标证据；这是输出上限，不是每次固定消耗。Backend/Orchestrator版本兼容遵守下方协议协商规则。Schema 测试覆盖目标/保留序列化、空字段、未知确认字段和超量目标。

v10 的 match_mode 默认为 auto，支持 exact、contains、semantic。search_products v4 与兼容解析共同新增 catalog_created，沿用 catalog 的空条件限制，按创建时间倒序读取。catalog 仍按修改时间。单次最多 10 条，matching 未找到名称不得自动改查目录。contains 和 exact 仅查原词。普通名称查询不因无匹配而触发语义检索。工具模式直接使用工具参数，无需 intent_parse。

在线商品向量接口取得并发名额后，embedding 和 Qdrant 共用 2.5 秒，超时取消等待并返回 504 AI_VECTOR_SEARCH_TIMEOUT，释放并发名额。名额不足仍返回 429。索引写入不使用这个预算。取消本地调用不能保证第三方停止处理。

v9新增 `product_search_scope: matching | catalog`，默认matching。仅用户明确浏览没有身份/属性/库存/价格/日期等筛选的启用可销售目录时使用catalog，例如“查询当前公司前3个在售商品，列出商品名称和单位”，同时product_query=null、terms/hypotheses为空、attributes各字段为空。目录按最近修改返回有权商品，不表示有库存、公司独占主档或完整目录；图片身份不清、匹配失败均不得改成catalog。Backend最终核对范围，不允许为填目录而丢弃筛选；显式目录切换不继承旧商品身份。

`search_products` 在 v3，严格Schema增加必填 `query_scope`。matching必须有非空query；catalog必须空query、空变体/假设/属性、match_mode=auto及空search_fields，范围不符在调用ERP前拒绝。旧内部调用缺scope默认matching。先升级Backend接收范围再启用新Runtime；新工具Schema/hash/Prompt使旧治理报告失效，须为同一不可变revision重新完成full gate，旧检查点也继续核对原版本，不可放宽恢复握手。

模型 availability 请求支持 `mode: basic | full`，默认 full 兼容旧调用方。basic 只发最小 Chat/Embedding 请求，不探测工具、结构化或视觉；调用方必须保留已有能力快照，不将 basic 返回的能力默认值解释为“不支持”。full 保持原完整探测。后台队列、持久化、进度和取消归属 Backend，不在 Orchestrator 内保存任务。

## 1. 通用规则

- 除 `GET /livez`、`GET /health` 和 `GET /readyz` 外，所有接口需要 `Authorization: Bearer <MYAPP_AI_SERVICE_TOKEN>`。
- 接口只服务受信任的 Frappe Gateway、后台 Worker 和受控运维工具，不是浏览器公开 API。
- JSON 字段以 Pydantic Schema 为事实源。`ai-runtime-contract-v1` 客户端通过协议和 Schema 能力协商；fresh request 中携带的旧 Prompt revision 不参与兼容判定，由 Orchestrator 选择当前 Prompt。未携带协议的 legacy 请求仍精确匹配 Prompt，Agent resume 也必须精确匹配原 Run 的实际 Prompt revision。
- `401` 表示 Token 错误，`409` 表示协议、Schema 或 legacy/resume Prompt 冲突，`422` 表示请求 Schema，`429` 表示有界背压，`502/503` 表示外部依赖拒绝或暂不可用。
- 受治理 Chat、意图解析或结构化草稿的最终模型尝试被 Provider 拒绝时返回 HTTP 502，`detail.code=MODEL_PROVIDER_REJECTED`，并携带实际 `model_alias` 与可选 `provider_error_code=PROVIDER_HTTP_<status>`；不返回 Provider 原始正文。普通 Chat SSE 使用同字段的 `error` 事件。

## 2. 端点

| 方法与路径                                             | 用途                                                    |
| ------------------------------------------------------ | ------------------------------------------------------- |
| `GET /livez`                                           | 仅检查进程存活，不访问外部依赖                          |
| `GET /health`                                          | 兼容诊断快照、Release、协议及 Manifest 摘要              |
| `GET /readyz`                                          | 非计费 Runtime readiness、Schema family、场景和完整 Manifest；未就绪返回 503 |
| `GET /internal/v1/governance/models`                   | 查询当前 LiteLLM Key 可见的完整模型库存及能力分类       |
| `POST /internal/v1/governance/models/availability`     | 对指定或全部 LiteLLM 可见模型执行最小真实可用性探测     |
| `POST /internal/v1/governance/policy-cache/invalidate` | 使当前进程的 Runtime Policy 缓存立即过期                |
| `POST /internal/v1/governance/validate-policy`         | 校验模型策略和受控评测报告                              |
| `POST /internal/v1/chat`                               | 非流式受控业务回答                                      |
| `POST /internal/v1/chat/stream`                        | SSE 增量回答                                            |
| `POST /internal/v1/agent/run`                          | 有限步单 Agent Runtime；模型使用正式 Function Calling   |
| `POST /internal/v1/agent/run/stream`                   | Agent 工具事件与最终答案真实上游 SSE                    |
| `POST /internal/v1/agent/run/resume`                   | 从 Frappe 持久安全检查点恢复同一 Agent Run              |
| `POST /internal/v1/agent/run/resume/stream`            | 以 SSE 恢复同一 Agent Run                               |
| `POST /internal/v1/intent/parse`                       | 使用严格 JSON Schema 解析只读查询意图；不查询或写入 ERP |
| `POST /internal/v1/feedback`                           | 同步 Langfuse score，失败开放                           |
| `POST /internal/v1/drafts/sales-order`                 | 销售订单候选草稿                                        |
| `POST /internal/v1/drafts/purchase-order`              | 采购订单候选草稿                                        |
| `POST /internal/v1/drafts/inventory-adjustment`        | 库存调整候选草稿                                        |
| `POST /internal/v1/drafts/product-setup`               | 商品主数据、标准/批发/零售/成本价格与初始库存候选草稿   |
| `POST /internal/v1/vector/products/upsert`             | 最多 128 个商品文档批量索引                             |
| `POST /internal/v1/vector/products/delete`             | 幂等删除商品 points                                     |
| `POST /internal/v1/vector/products/search`             | 语义候选检索                                            |
| `POST /internal/v1/vector/products/status`             | 当前 collection 状态                                    |
| `POST /internal/v1/vector/governance/status`           | collection 与 alias 治理状态                            |
| `POST /internal/v1/vector/governance/switch-alias`     | 原子切换 alias                                          |
| `POST /internal/v1/vector/governance/validate-release` | 校验 Embedding 发布报告                                 |

### 2.1 Runtime 契约协商

Chat、意图解析、Agent 和四类草稿请求统一接受：

- `protocol_version`：当前为 `ai-runtime-contract-v1`。
- `supported_schema_versions[]`：客户端对当前 Schema family 支持的版本。
- `client_capabilities[]`：当前包括 Release Manifest、响应运行元数据和结构化契约错误能力。
- `prompt_version`：fresh request 可省略；Orchestrator 使用当前 registry revision。仅 legacy 请求和 Agent resume 具有精确匹配语义。

当前 family 为 `chat-v1`、`agent-runtime-v1`、`intent-parse-v1`、`sales-order-draft-v1`、`purchase-order-draft-v1`、`inventory-adjustment-draft-v1`、`product-setup-draft-v1`。不支持的协议返回 `AI_RUNTIME_CONTRACT_MISMATCH`，没有 Schema 交集返回 `AI_SCHEMA_VERSION_MISMATCH`，均为 HTTP 409 且不可重试。

所有主要同步响应以及 SSE 的 `started/completed/paused` 事件返回实际 `protocol_version`、`schema_version`、`prompt_version`、`runtime_revision` 和 `release_id`。调用方必须校验并持久化这些字段；缺失或不兼容时失败关闭，不能把响应当作成功结果。

## 3. Chat 请求最小示例

```json
{
  "messages": [
    {
      "role": "user",
      "content": "继续分析这张图片",
      "attachments": [
        {
          "attachment_id": "AI-ATT-...",
          "mime_type": "image/webp",
          "sha256": "...",
          "width": 1200,
          "height": 800,
          "data_base64": "..."
        }
      ]
    }
  ],
  "scenario": "general",
  "user": "user@example.com",
  "company": "Example Company",
  "model_alias": "opencode-glm-5.2",
  "policy_context": {
    "roles": ["Sales User"],
    "environment": "staging"
  }
}
```

`model_alias` 可省略；省略时按已发布策略自动选择。显式提供时，调用方必须已经在 Frappe 模型注册表中校验该别名处于 `active / validated` 且属于聊天能力，Orchestrator 会固定使用该模型并关闭本次请求的静默模型降级。聊天、SSE 和四类结构化草稿共用这一选择语义。

没有匹配的已发布 Runtime Policy 时，Orchestrator 会构造 system-default 策略。若请求显式提供 `model_alias`，system-default 的 `model_costs` 仍必须包含该固定模型在 Frappe 快照中的健康、工具、结构化输出和模态元数据；随后才能正确执行固定模型的场景能力校验。不得因为固定模型不在 `MYAPP_AI_MODEL + MYAPP_AI_FALLBACK_MODELS` 中就丢失其能力事实。

Runtime Policy 的模型元数据保留原始 `last_health_status`，并以 Backend 派生的 `effective_health_status` 作为运行选择事实。有效状态语义为：`unavailable` 硬阻断，`degraded / stale / unknown` 允许尝试，`half_open` 使用 Redis `SET NX EX 15` 只允许一个分布式恢复探测。锁冲突返回 HTTP 429、`detail.code=AI_MODEL_HEALTH_HALF_OPEN_BUSY` 和 `Retry-After: 15`；自动链可继续选择后续 fallback。Orchestrator 不根据本地时钟重新计算健康 TTL，避免多服务时区和缓存时刻产生第二套状态事实。

在进入健康、熔断、预算和并发门禁前，Orchestrator 还会按本次运行场景过滤主模型与 fallback：已停用/退役、策略能力不匹配、Agent 工具能力未验证，以及意图/草稿场景结构化输出能力未验证的候选不参与选择。结构化资格使用 `supports_structured_output`，不使用只表示 Provider 原生 strict 能力的 `supports_json_schema`。自动链保持原顺序并提升第一个合格候选，记录 `fallback_reason=primary_model_ineligible_for_scenario`；固定模型不合格返回 HTTP 422 `AI_SELECTED_MODEL_INELIGIBLE`，不会静默换模；自动链没有任何合格候选返回 HTTP 503 `AI_SCENARIO_MODEL_UNAVAILABLE`。staging/production 缺失生命周期或模型元数据同样视为不合格，development/test 可继续使用无治理 system-default 兼容路径。

`context` 只能由服务端加入，内容必须经过权限过滤和字段裁剪。模型文本不能作为商品编码、金额、库存、订单状态或权限判断的事实源。

`POST /internal/v1/intent/parse` 使用 `erp-intent-v9` Prompt 和严格 JSON Schema，返回 `general / product_search / order_query / report_summary / sales_order_draft / purchase_order_draft / inventory_adjustment_draft / product_setup_draft`、置信度、商品核心查询词、明确线索、未确认身份假设、商品属性、单据实体、报表口径、日期、状态、排序、金额下限和数量。商品查询不再把整句机械复制为唯一关键词：`product_query` 保存扩大召回的核心词，`product_terms` 保存名称、品类、颜色、容量、规格、口味和包装等明确线索，`product_attributes` 分字段保存这些线索，`product_hypotheses` 只保存类似“红色可乐可能是可口可乐”的未确认联想。假设只参与候选排序，不能直接成为唯一商品事实。请求可以携带最多 4 张图片；图片商品查询仍优先提取可靠可见的条码、SKU、品牌加商品名或稳定商品名，只有外观类别而没有可靠身份时返回 `product_query=null` 并降低置信度。调用方可在服务端 `context.conversation_state` 中传入裁剪后的 `conversation-state-v2` 工作状态；当前消息优先，状态只用于解析省略和指代。Frappe 仍会在执行边界重新校验公司、权限和真实数据；接口不可用、超时、输出不合法或图片身份未解析时必须失败关闭或回退安全澄清。

结构化意图与四类草稿的 Provider `strict json_schema` 会递归关闭额外字段，并把每个对象的全部属性列入 `required`（可空字段使用 `null` 表达未知），满足 OpenAI Responses 严格 Schema 契约；本地 Pydantic 同样拒绝未声明字段。只有 Provider 明确返回 HTTP 400 表示不支持该 Schema 能力时才降级到 Prompt 内嵌 Schema 的 JSON 模式，HTTP 5xx、超时和连接错误不会伪装成 Schema 兼容回退。

`GET /internal/v1/governance/models` 会读取 LiteLLM `GET /v1/models`，返回当前 Service Key 可见的全部别名。配置的 Embedding 别名或名称包含 `embed / embedding` 的模型分类为 `embedding`，其余当前分类为 `fast_chat`；配置中存在但 LiteLLM 当前不可见的别名返回 `degraded / MODEL_ALIAS_NOT_FOUND`，供 Frappe 同步后阻止继续选择。

模型同步只证明别名对当前 `MYAPP_AI_LITELLM_API_KEY` 可见，不等于模型能够完成实际推理。`POST /internal/v1/governance/models/availability` 对 Chat 模型先发送最小回答请求，再探测结构化输出、强制调用合成 `capability_probe` Function，并执行不在 Prompt 中泄漏答案的红色、蓝色双图片挑战；分别返回 `available`、`supports_json_schema`、`supports_structured_output`、`supports_tools` 与 `supports_vision`。结构化探测优先使用最小 strict JSON Schema；只有 Provider 明确返回 HTTP 400 时才移除 `response_format` 并用 Prompt 内嵌同一 Schema 重试，最终必须解析为精确对象并通过本地校验。原生成功表示两个字段都为 true；兼容回退成功表示 `supports_json_schema=false` 但 `supports_structured_output=true`。两张图片都必须返回精确的小写英文颜色词，任一 Provider 异常或答案不匹配都会把本次 `supports_vision` 重置为 false。Embedding 模型发送一条固定合成文本。响应只保留能力、耗时、Provider 模型名和稳定错误码，不保存模型输出或 Provider 错误原文。该操作会产生少量真实 Provider 调用和费用。

Frappe 应先按注册表、人工状态和调用权限解析检测范围，再向 Orchestrator 发送明确 alias 列表：

```json
{
  "model_aliases": ["gpt-5.5", "opencode-deepseek-v4-flash"]
}
```

直接传空列表表示检查当前 LiteLLM Key 可见的全部模型；浏览器不得绕过 Frappe 直接使用这一语义。Orchestrator 会去重 alias，拒绝空字符串或超过 140 字符的值，单次最多 100 个。

`POST /internal/v1/governance/policy-cache/invalidate` 只接受内部 Service Token。Frappe 在模型健康状态和审计提交后调用该端点；端点只把缓存标记为过期，不删除最后一个已验证快照。下一次请求会重新向 Frappe 取快照，若 Frappe 暂时不可达仍可按既有失败关闭/最后已验证快照规则处理。普通 Chat、SSE 和结构化草稿若发现固定模型为缓存中的新鲜 `unavailable`，或自动链全部候选均为新鲜 `unavailable`，也会先强制刷新一次再交给 Runtime Guard，避免失效通知丢失造成持续误阻断；过期失败由 Backend 派生为 `half_open`，不再命中永久阻断判断。

响应示例：

```json
{
  "source": "litellm",
  "checked_count": 2,
  "available_count": 1,
  "unavailable_count": 1,
  "items": [
    {
      "model_alias": "gpt-5.5",
      "capability": "fast_chat",
      "available": true,
      "supports_tools": true,
      "supports_json_schema": false,
      "supports_structured_output": true,
      "structured_error_code": null,
      "supports_vision": true,
      "vision_error_code": null,
      "latency_ms": 1580,
      "provider_model": "gpt-5.5",
      "error_code": null
    },
    {
      "model_alias": "opencode-deepseek-v4-flash",
      "capability": "fast_chat",
      "available": false,
      "supports_tools": false,
      "supports_json_schema": false,
      "supports_structured_output": false,
      "structured_error_code": null,
      "supports_vision": false,
      "vision_error_code": null,
      "latency_ms": 8708,
      "provider_model": null,
      "error_code": "PROVIDER_HTTP_403"
    }
  ]
}
```

稳定错误码至少区分 Provider HTTP 拒绝、超时、网络错误、空响应、工具调用未返回、结构化输出为空、JSON 非法、Schema 不匹配和模型别名不存在。错误码用于治理、趋势和排障，不携带 Provider 原始响应正文。一次探测成功或失败都只是当时快照，不允许 Orchestrator 自动改变 Frappe 中的人工生命周期状态或发布策略。

Provider 拒绝示例：

```json
{
  "detail": {
    "code": "MODEL_PROVIDER_REJECTED",
    "message": "模型供应商拒绝了请求。",
    "model_alias": "opencode-deepseek-v4-flash",
    "provider_error_code": "PROVIDER_HTTP_403"
  }
}
```

`model_alias` 必须是本次最终尝试的实际 alias：固定模型使用请求 alias；自动策略使用最终选中的主模型或 fallback。Frappe 会把该字段写回 Run 并生成权限安全的 `model_display`。`provider_error_code` 是可选的稳定诊断码；Provider 没有返回 HTTP 状态但发生网络/运行时故障时，仍按现有 `503` 外部依赖故障处理，不能伪造 `PROVIDER_HTTP_*`。

`POST /internal/v1/chat/stream` 的 fallback 规则如下：

- 请求未携带 `model_alias` 时视为自动模式；Runtime Policy 的主模型和有序 fallback 均可参与选择。
- 最近健康状态为 `unavailable` 的候选在获取运行租约前跳过。
- Provider 在首个非空 `message_delta` 之前失败时，可以释放当前租约并获取后续 fallback；同一业务请求不会重复计入 RPM。
- 已经输出可见正文后不再切换模型，避免一条助手消息混合多个模型的内容。
- 请求显式携带 `model_alias` 时视为固定模式；Provider 失败直接返回该模型的错误，不允许静默 fallback。
- `started`、`completed` 和错误事件中的模型字段必须反映实际执行或最终失败尝试的 alias，不能继续报告最初不可用的主模型。

普通 Chat SSE 的错误事件示例：

```text
data: {"type":"error","code":"MODEL_PROVIDER_REJECTED","message":"模型供应商拒绝了请求。","model_alias":"opencode-deepseek-v4-flash","provider_error_code":"PROVIDER_HTTP_403"}
```

所有错误载荷都禁止包含 LiteLLM Key、Service Token、Authorization Header、Provider 原始正文或系统 Prompt。

## 4. Agent Runtime

Agent 请求除 Chat 字段外，必须携带 `run_id`、明确 `company`、短期 `capability_token` 和 `allowed_tools`。新 Run 还由 Frappe 携带 readiness 预检命中的 `policy_code / policy_version`；缺少有效握手时 Orchestrator 以 `AI_AGENT_POLICY_HANDSHAKE_REQUIRED` 拒绝请求。Orchestrator 先比较当前缓存快照，版本或相关模型元数据不一致时强制刷新一次，刷新后仍不一致则以 `AI_AGENT_POLICY_SNAPSHOT_MISMATCH` 失败关闭，不能使用旧策略执行。审批或失败检查点恢复继续绑定原 Run、能力范围、固定模型和持久化检查点，不重新冒充新 Run 握手。审批恢复时由 Frappe 额外携带服务端生成的 `approval` 决定，浏览器不能构造这些字段。能力令牌只发送给 Frappe 工具回调，不能进入模型消息、Langfuse input 或错误正文。当前白名单为 `search_products`、`query_business_documents`、`get_business_report`，全部只读；正式写操作仍使用草稿加人工确认链路。

模型返回的 `tool_calls` 必须命中本 Run 白名单，并通过与 Function Calling 定义相同的严格参数 Schema；额外字段、类型漂移、越界数值、数组最少/最多项和非法枚举均在调用 Frappe 前阻断。`query_business_documents` 当前工具版本为 `v2`，参数包含至少一个 `entities` 和必填可空 `document_name`；非空单据号只能搭配一个单据类型。Orchestrator 把 Frappe 结构化结果作为正式 `role=tool` 消息回传模型，并限制最大模型步骤、工具调用次数、统一 Run deadline、累计 Token、工具超时与上下文 Token 预算。staging/production 只允许模型注册表中 `supports_tools=true` 的已验证模型进入 Agent 路径。

同步、SSE、同步恢复和 SSE 恢复共享同一个事件驱动 `AgentEngine`；同步接口只收集规范化事件并生成 `AgentResponse`，SSE 接口只把相同事件映射为现有传输事件。首个模型决策可以使用有界非流式 Function Calling；产生首个正式工具结果后，后续模型步骤使用真实上游 SSE，同时允许继续返回增量 `tool_calls`。工具参数 delta 必须按调用索引完整聚合后再执行白名单和严格 Schema 校验；达到工具预算后下一模型步骤固定 `tool_choice=none` 形成最终回答。同步与 SSE 不得维护独立工具循环，也不得因传输方式不同而提前结束可继续的工具决策。

固定 Agent 评测同样调用 `AgentEngine`，数据集中的 `expected_trajectory` 只描述期望工具、参数和结果状态；provider replay 必须返回正式 Chat Completions `tool_calls`，工具沙箱必须返回正式 Frappe 工具信封。actual trajectory 只能从 Engine 终态事件中的真实 `tool_calls` 构造。评测报告以 `execution_source` 区分普通 provider replay、Agent Runtime replay、真实模型加合成 Tool Sandbox 和 staging ERP，禁止把 expected/replay trajectory 直接写成 actual。

`POST /internal/v1/governance/validate-policy` 不在生产进程中执行固定评测。它只读取 `myapp-ai-eval-report-v2` 的 offline/live full-gate 报告，并要求两者与当前 Runtime revision、完整 Prompt manifest、完整工具版本/Schema manifest、策略主模型和 fallback 别名顺序、数据集版本与 SHA-256 完全一致。runtime 镜像不包含 `myapp_ai.evals`；报告缺失、旧 Schema、`unversioned` Runtime 或任一 provenance 不匹配均失败关闭。

Frappe 工具回调为 `POST /api/method/myapp.api.gateway.execute_ai_agent_tool_v1`。它同时验证 `X-MyApp-AI-Service-Token` 与短期能力令牌，并按 `run_id + call_id` 幂等持久化结果。用户可通过 `cancel_ai_run_v1` 取消运行；取消会吊销能力令牌，迟到的完成或失败响应不能覆盖 `cancelled` 状态。Orchestrator 在等待模型或流式数据期间通过仅返回 `status/cancelled` 的内部 `GET /api/method/myapp.api.gateway.get_ai_agent_run_control_v1` 轮询控制状态，取消后会取消对应异步 HTTP 任务，而不只是修改数据库标记。

需要审批的工具在执行前调用内部 `request_ai_agent_tool_approval_v1`。请求必须携带原 `call_id`、工具、严格参数、风险等级、`waiting_approval` 检查点和能力令牌；Frappe 以服务端工具策略为权威，在同一事务中保存检查点、参数哈希和裁剪摘要，创建审批记录，把 Run 切到 `waiting_approval` 并吊销令牌。同步响应的 `status=waiting_approval` 携带 `approval`；SSE 依次发送 `approval_required` 和 `paused`。批准或拒绝后恢复请求携带原审批决定并继续相同 Run，不能重新生成或替换工具参数。

输入、工具结果和输出均经过独立 Guardrail。输入侧阻断系统指令或内部凭据提取；工具结果侧在进入模型前移除敏感键和指令式数据。Frappe 正式工具信封额外携带 `grounding.schema_version=agent-grounding-v1`、公司、citation 引用和结果集完整性；Orchestrator 同时以权限过滤后的 `model_context/citations/data` 为事实证据，在输出侧确定性校验业务标识符、日期、金额/价格、库存/数量、结果计数、业务状态、公司和“全部/完整”等结论。查询范围和过滤条件与结果事实分开判定：例如“全部日期”不等于“全部结果”，“排除已取消订单”不等于声称某张订单已取消；真正的完整性或状态断言仍必须由工具证据支持。工具结果后的上游 SSE 在完整输出通过校验前不得向客户端发出任何 `message_delta`。首次 Grounding 失败仅允许使用已有 `role=tool` 消息执行一次 `tool_choice=none` 重写，不能调用新工具或新增事实；重写仍失败时以 `AI_AGENT_OUTPUT_GROUNDING_FAILED` 同步/SSE 失败关闭。凭据形态和系统提示泄露继续直接阻断，不进入重写。Guardrail、Grounding 重写、模型决策、工具调用和 Agent Run 使用父子 Span 与持久运行事件记录，稳定失败码通过 HTTP detail 或 SSE `error.code` 返回。

Orchestrator 在输入 Guardrail、包含待执行工具的模型决策、每个正式工具消息和输出 Guardrail 后，通过 Frappe 内部控制面写入 `agent-state-v1`。运行事件写入和检查点读取除 `X-MyApp-AI-Service-Token` 外，还必须携带当前 Run 的 `capability_token`；能力令牌本身不会写入检查点。Frappe 对检查点执行 Run 绑定、大小、字段和敏感键校验。运行事件以 `run_id + event_id` 幂等；遇到明确数据库写冲突或响应丢失时，Orchestrator 只对同一 `event_id` 做有限退避重试，Schema、权限、能力令牌等确定性校验失败不重试。

恢复端点使用与原 Run 相同的请求身份、公司、Prompt 版本、模型别名和工具白名单，并重新校验能力令牌。`model_decision` 检查点会继续执行尚未完成的既有 `tool_calls`；`tool_completed` 从下一模型步骤继续；`output_guardrail` 直接返回已经通过检查的最终内容。SSE 恢复回放已完成输出时，`started/completed` 带 `resumed=true`，回放的 `message_delta/completed` 带 `replayed=true`。Frappe 已通过用户态 `resume_ai_run_v1` 与 `stream_ai_run_resume_v1` 负责所有权校验、失败/过期 Run 重新激活和能力令牌重新签发；浏览器仍不得直接调用 Orchestrator 内部端点。

## 5. SSE

响应类型为 `text/event-stream`。普通 Chat 事件包括 `started`、`message_delta`、`warning`、`completed` 和 `error`；Agent 另外包含 `model_started`、`tool_started`、`tool_completed`，敏感工具暂停时包含 `approval_required`、`paused`。AgentEngine 内部使用 `run_started / output_delta / run_paused / run_completed` 等传输无关事件，HTTP 适配层保持现有 SSE 名称不变。工具结果后的模型步骤使用真实 LiteLLM SSE：若模型继续选择工具，Orchestrator 聚合完整工具参数后发出工具事件；若模型形成最终回答，则逐 delta 转发安全文本。Frappe Gateway 和反向代理必须关闭缓冲并允许长连接。`first_token_ms` 从最终生成请求开始计到首个可见内容 delta；流已开始输出后不跨模型续写。流在部分文本阶段中断时不持久化半段回答，恢复会从最近安全检查点重新生成完整回答。

只读回答优先回应本轮问题。涉及实际数字或跨期比较时保留公司和起止日期，纯解释追问可以直接说明判断依据，不重复卡片中的报表数字。不得根据订单额或现金流推算实际利润，假设不能当作实际经营情况。

通用、商品与单据查询使用 `erp-readonly-v12`。经营报表使用 `erp-report-v13`，在共享规则后增加经营解释示例。对方询问依据时优先说明指标之间的差别，保留原工具证据，不推断实际库存或盈亏。Agent 请求中的普通业务上下文继续失败关闭，只允许把白名单裁剪后的 `conversation-state-v2` typed entity references 放入 `<conversation_state>`；它们只能用于消解省略和生成精确工具参数，不能作为实时业务事实。商品工具 v2 接收核心词、查询变体、未确认假设和属性线索，并执行关键词与语义混合召回。工具返回 `clarification.required=true` 时，模型必须把结果表述为待确认候选：单候选询问用户是否正确，多候选请用户结合品牌、规格、口味或包装选择；不得擅自选择第一条或声称“唯一匹配”。工具成功后最终回答必须实际消费受控结果，不能退回通用欢迎语；商品返回条数与库存数量严格分离，单据摘要必须明确单据类型、状态筛选和返回数量。其他结构化明细仍由界面展示，模型只做简短摘要；结果覆盖状态不等同于业务健康。

当前草稿 Prompt 版本为 `sales-order-draft-v6`、`purchase-order-draft-v6`、`inventory-adjustment-draft-v3`、`product-setup-draft-v11`。商品使用 `target + patch` 分离旧实体身份与新值；订单使用 `target + header_patch + line_update_mode + line_changes`，默认保留未提及行，只有明确 `replace_all` 才整单替换；库存语义不足时 `adjustment_type=null`。每条 `ChatMessage.attachments` 最多 4 个，每项包含 `attachment_id / filename / mime_type / sha256 / width / height / data_base64`；Orchestrator 校验 base64、8MB 规范化后上限和 SHA-256，并在每个 OpenAI `image_url` 内容块前加入服务端生成的 `<image_attachment attachment_id="..." />` 文本标记，使结构化结果可以在 `evidence[].attachment_id` 中精确引用来源图片。

v5 订单命令的 `target.order_number/context_ref` 只定位原订单，`header_patch` 只保存明确表头修改，`header_patch.clear_fields` 专门表达清空销售备注、采购备注或供应商参考号，`line_changes[].target` 定位原行，`line_changes[].patch` 保存新值。`replace_all` 和新建订单只允许 add 行；替换商品或单位时 Backend 会重新解析计价基础。v7 商品命令同样禁止从 patch 反推 target。滚动迁移期 Schema 仍接受 v4 平铺字段，但 Prompt 不再正常输出这些兼容字段。

图片请求只允许策略中 `supports_vision=true` 的模型。固定模型不支持图片返回 HTTP 422 / `AI_SELECTED_MODEL_NO_VISION`；策略没有经过验证的视觉候选返回 HTTP 503 / `AI_VISION_MODEL_REQUIRED`。

## 6. 兼容性

增加可选字段通常向后兼容；删除字段、改变枚举、错误码或认证方式需要新的协议或 Schema family 版本。Prompt revision 是运行实现与审计事实，不再是 fresh request 的跨服务兼容边界；Agent checkpoint 恢复仍以原 Prompt revision 为安全边界。
# 商品价格提取增量（2026-09-09）

商品 Prompt 升级 `product-setup-draft-v8`，Backend runtime 期望版本必须同步。`ProductSetupPatchCandidate` 新增 nullable `prices[]`（最多40行）、nullable `uom_relations[]`（最多20条）、`pricing_unresolved[]`（最多10条）。每行价格保留用途、金额、单位、币种、explicit/inferred 和原文 evidence；每条数量关系表达 from_qty/from_uom = to_qty/to_uom，未知数量返回 null，禁止按售价比例推算。新生成使用明细，不用旧四个价格标量替代。未支持阶梯、有效期等条件必须进入 pricing_unresolved，不得静默丢弃。Standard Selling 同单位批发默认策略由 Backend 实施，模型不必重复生成。商品提取 completion 预算4096。真实业务校验/单位换算/确认执行仍由 Backend 负责。

商品 Prompt `product-setup-draft-v9` 增加 `patch.nickname`，用于提取用户明确给出的内部称呼、俗称或区分性简称；昵称不能替代正式商品名称。明确清空昵称时通过 `patch.clear_fields=["nickname"]` 表达。Backend、Web 草稿编辑器和正式商品写接口必须同步保留该字段。

## 2026-12-25 · Agent 时限

内部流式 AgentRequest 可带 deadline_ms，值是 Unix 毫秒正整数，最多 13 位。仅由可信网关设置，不加入提示、事件或序列化后的请求。时钟须同步。策略解析前后检查过期，进入执行器时用剩余秒数和本机 Agent 上限的较小值设置单调时钟截止点。检查点读取、模型请求、工具和重试等待共享时限。重试还要满足原有错误类型、共享次数和剩余时间条件。流开始前超时返回 HTTP 504，流内用 AI_AGENT_DEADLINE_EXCEEDED 错误事件。旧请求未带此字段时沿用服务端时限。外部代理和同步策略查询仍可能独立超时。

## 2026-12-26 · 不完整响应

AI_STREAM_INCOMPLETE 表示未收到可确认的完整模型响应。客户端应核对原会话，不能把已有片段当作已完成的回答或自动重发。Agent 的总时限与超时仍使用 AI_AGENT_DEADLINE_EXCEEDED。工具请求及审核需以已保存的业务状态为准。

### R4.14 商品参数和多工具核验

仅在解析新的模型调用时，search_products 将单字符 1 至 8 的 ASCII 数字字符串转为整数，补齐 attributes 对象内缺失的可空属性。仍以原 Schema 校验字段名、类型、枚举、范围和目录约束。历史检查点、工具授权和业务查询继续使用原校验。工具描述变化会改变工具清单摘要。

多种只读工具已执行且唯一核验问题为 tool_answer 时，若能由现有结果生成摘要，直接校验摘要并记录 deterministic_tool_answer。数字、范围等事实问题仍走一次禁用工具的改写，未通过核验不得输出。进入核验修正阶段时，内部流可发送仅含 type=verifying 的事件。客户端不得把该事件作为正文或完成通知。测试见 tests/test_agent_runtime.py。

### 目录展示与否定范围

erp-intent-v15 增加可选 catalog_presentation，兼容默认 answer。只列名称或排序时间的独立目录请求可返回 list。Backend 仅对新会话、自动模型、无附件且有多条商品引用的只读目录请求透传。Orchestrator 在策略、模型资格和运行限额检查后，以 erp-catalog-list-v1 返回数量及排序摘要，商品明细仍由 ERP 引用提供。流式接口此时只发 completed，回答阶段用量为零，意图解析仍消耗额度。固定模型、分析、追问、数据不全或缺少标记沿用原流程。

明确请求准备单份受支持草稿且只否定正式提交时，execute_request 仅指准备草稿。禁止生成、咨询和作用域不明仍须分别识别。正式执行与权限校验不变。

previous_list 表示针对上一批商品做分析。Backend 限定在同公司、相同目录排序及上轮可见商品范围，重新校验权限和结果集身份。数据集变化时须重新查询。此路径保留模型总结。

v13 的 fact_projection 默认 null。模型可仅针对上一批已重新核对的商品返回 created_bounds，或为同一期间并列销售和采购订单金额选择 order_totals。回答阶段只读取已授权工具上下文，保留并列时间。不满足时间、范围、可见性、金额精度或数据完整性要求时沿用完整模型回答。固定模型和 Agent 不使用此路径。成功投影标记 erp-facts-v1，回答阶段不记模型成功和 token。

v14 要求模型每次显式返回 query_context_operations，不清除条件时 reset=false、clear_fields=[]。只收紧生成 Schema，读取旧记录保留可空契约。新增商品描述与字面名称的区分，目录要求额外字段时用完整回答。search_products v6 说明如何分离核心词、描述属性和未确认假设，不改变参数结构。

v15 在生成 Schema 的最后要求模型显式选择 fact_projection。full_answer 沿用常规回答路径，包括独立的目录展示决策。消费者仍兼容旧的 null，不能由空值推断可以跳过模型。固定集 10 条意图回放均不属于两种直接提取，对期望值和回放同时增加 full_answer，评分规则与阈值不变。
