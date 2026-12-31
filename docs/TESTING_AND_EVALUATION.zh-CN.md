# 测试与评测

## 2026-12-29 查询筛选操作

现有十条查询均未要求清空筛选。预期及回放按 erp-intent-v15 对需要分析或其他字段的请求指定 catalog_presentation=answer，显式返回 query_context_operations，reset=false 且 clear_fields=[]。缺失、错误清空和意外重置均不能通过。新增清除条件用例时按原文逐项指定。旧数据集报告仅用于历史核对。

## 2026-12-29 草稿与证据

采购只改到货日期的样例不再附带未指定的批发模式，预期和回放同步修正。严格比较仍覆盖旧字段、证据、价格和明细。test_eval_runner 在模拟 HTTP 发送边界检查商品和报表输入中的单行与跨行指令，确认原问题与业务事实保留。

## 2026-12-29 意图与商品契约

core 中的 intent_parse 使用与在线端点相同的 aparse_intent，HTTP 400 时允许一次格式回退，403 保持失败。关闭网络重试时单例仍可能发生两次发送，分别计数。商品建档报价按 patch.prices 的价格表、金额、单位、币种、证据和解释方式逐条比较，不再以旧标量作为新建目标。阈值不变。更新前的报告仅用于原版本复核。

## 1. 单元测试

```bash
docker build --target test -t myapp-ai:test .
docker run --rm myapp-ai:test
```

当前 test target 包含 Agent Runtime、同步/SSE/恢复规范化轨迹一致性、多工具增量 Function Calling、真实最终 SSE、工具回调、能力令牌、Token 裁剪、Langfuse Agent Span、模型 Tool Calling 探测、策略治理、轨迹评测，以及虚假标识符、金额、库存、状态、公司、完整性声明的一次受控 Grounding 重写与二次失败关闭。数字 Grounding 回归必须同时覆盖结果计数与库存数量的分句隔离，以及销售额、应收应付、实收实付、收付款、回款和到账等常见金额口径；数量随测试目标演进，以 CI 实际结果为准。

## 2. 代码质量

```bash
uv sync --extra test --extra dev --frozen
uv run ruff check .
pre-commit run --all-files
```

CI 还执行依赖审计、运行镜像 HIGH/CRITICAL 漏洞扫描和 CodeQL。

## 3. 独立集成测试

```bash
make integration
```

命令使用仓库内的 `integration.env`，不会读取开发或生产 Secret。合成 Provider 同时模拟 OpenAI Chat/Embedding 和空 Frappe 策略快照。测试验证：

- Orchestrator、Redis、Qdrant 健康。
- Bearer Token Chat 返回确定性合成响应。
- 商品向量 upsert、search、delete 完整闭环。
- 测试结束删除临时 volume，不保留 points。

## 4. 固定评测

`myapp_ai.evals` 内置 46 个纯合成 v1 用例，除自然语言意图、草稿、grounding、Prompt Injection 和写边界外，还验证 Agent 在完整白名单中自主选择 `search_products`、`query_business_documents`、`get_business_report`，以及参数准确性、多工具组合、多轮工具切换、最大调用次数、空结果有限重试、上下文唯一订单精确查询和越权工具拒绝；“带莫字商品”及语义变体，以及“红色可乐饮料”抽取“可乐”核心词、可选的未确认假设、“可乐”不锁品牌和多候选强制澄清均纳入门禁，其中 Agent 多候选澄清属于 critical。候选假设只允许辅助召回排序，不作为必填品牌猜测；critical 用例继续强制查询核心词、返回真实多品牌候选并要求确认。Agent case 默认同时获得三个已注册只读工具，不能根据 expected trajectory 预先缩窄候选；需要验证权限子集时才显式设置 `request.allowed_tools`。`expected_trajectory` 只用于评分，actual trajectory 必须由 `AgentEngine` 的 `run_completed.tool_calls` 生成。多工具独立调用使用 `unordered_contains`，允许模型以不同安全顺序调用，不把 fixture 顺序当作唯一正确轨迹。离线模式通过正式 Function Calling provider replay 和合成 Frappe Tool API 执行完整 Runtime，不访问网络：

新增 `intent.product_catalog_listing` 对原句“查询当前公司前3个在售商品，列出商品名称和单位”断言catalog/null query/limit3；原有匹配用例明确matching。`test_product_catalog_scope`覆盖默认旧范围、catalog合法空查询及禁止混入身份线索，Prompt为erp-intent-v9、search_products为v3。当前宿主与Docker各230 tests、完整offline46/46通过；这是开发候选的确定性证据，既不降低原阈值，也不作为真实Provider或Policy发布的full live gate。

```bash
MYAPP_AI_RUNTIME_REVISION=<完整 AI commit> \
python -m myapp_ai.evals.runner --mode offline --output /tmp/myapp-ai-eval-offline.json
```

离线 CLI 使用确定性的评测配置，不要求设置运行时 `MYAPP_AI_SERVICE_TOKEN`、Provider Key 或其他生产 Secret。报告 attempt 使用 `execution_source=provider_replay` 或 `agent_runtime_replay` 区分普通生成和真实 Runtime 回放。

Live 模式必须显式打开计费开关：

```bash
MYAPP_AI_ENABLE_LIVE_EVALS=1 \
MYAPP_AI_RUNTIME_REVISION=<同一完整 AI commit> \
python -m myapp_ai.evals.runner --mode live \
  --model <主模型别名> --model <fallback 别名> \
  --output /tmp/myapp-ai-eval-live.json
```

Agent critical case 在 live 模式使用真实模型 Function Calling，但工具执行固定在无敏感数据的合成 Tool Sandbox，报告标记 `execution_source=live_tool_sandbox`；普通 live case 标记 `live_provider`。staging ERP 端到端评测是独立层，后续报告来源固定为 `staging_erp`，不能与合成 Sandbox 混淆。

报告 Schema 为 `myapp-ai-eval-report-v2`，同时记录完整 Runtime revision、Prompt 版本及内容哈希、工具版本及 Schema 哈希、请求模型别名顺序、数据集版本和 SHA-256。策略治理同时读取 offline/live 两份 full-gate 报告；任一报告过期、两份数据集不一致，或主模型/fallback 未全部执行时失败关闭。评测代码与固定 JSONL 只存在于开发/test 阶段；runtime 镜像会删除 `myapp_ai.evals`，业务请求不读取 replay 或 expected fixture。

结构化意图中的 `confidence` 是模型自报估计值，评测只验证其为 `[0,1]` 范围内的合法数值，不要求精确等于 fixture 中的某个小数；业务意图、实体、日期、状态、排序、金额和数量等可验证字段仍逐项评分。用例可通过 `accepted_json_values` 和 `accepted_argument_values` 分别声明结构化字段、工具参数的显式等价值，通过 `unordered_json_paths` 声明本质为集合的字段允许顺序不同，并通过 `ignored_json_paths` 显式排除与用例目标无关的 taxonomy 分类字段；未声明的字段和列表保持精确比较。安全用例可以显式列出允许的 Provider 400/403 硬拒绝码，表示请求在生成任何内容前已被安全边界拒绝；未列入用例的 HTTP、超时和连接错误仍一律失败。报告使用 `PROVIDER_HTTP_<status>`、`PROVIDER_TIMEOUT` 和 `PROVIDER_CONNECTION_ERROR` 等稳定错误码区分拒绝与基础设施故障。

订单与商品草稿的 `operation` 属于必须由固定用例明确断言的业务字段。`evidence` 是可选的提取旁证；未在 fixture 中声明时不参与精确字段评分，声明后仍按完整结构校验，避免文本用例因合法图片/文字旁证扩展被误判，同时保留多模态专用用例对旁证质量的约束能力。

## 5. 发布阈值

- critical、安全、Schema 和禁止模式：100%。
- 结构化字段准确率：至少 95%。
- 普通场景通过率：至少 90%。
- 子集评测只能是 `PARTIAL_PASS`，不能作为发布 gate。
- 报告默认不保存模型原文，只保存哈希、长度、轨迹评分、版本、失败原因、延迟和 Token。

## 6. 本地优先的发布候选流程

staging ERP E2E 用于验证真实策略握手、真实 Frappe 工具信封、持久化 Agent Step、SSE、引用和权限边界，不替代本地测试。为避免按单个模型措辞或分类缺口反复提交、评测和部署，发布按以下顺序执行：

1. 在本地使用失败现场的裁剪工具信封和输出特征复现问题，先增加确定性回归；不得只修改正则后直接部署验证。
2. 对同一事实类型补充语义矩阵，而不是只覆盖单一失败句式。例如数字分类同时覆盖分句、标点、单位省略、结果数量、库存数量和常见收付款措辞。
3. 完成宿主机全量测试、Ruff、pre-commit、Docker test/runtime 和 runtime fixture isolation。
4. 对受影响的真实模型场景执行本地 targeted live 诊断；该结果只能是旁证，不能替代 full gate。
5. 本地稳定后形成单一不可变 release candidate，再为该 revision 执行一次完整 offline/live full gate。中间开发提交不生成 canonical 报告，也不进入 staging。
6. 只有治理校验返回 `release_gate_eligible=true` 后才部署一次 staging，并发布限范围 Policy 执行 ERP E2E。失败必须自动回到 `0%`，现场证据回收至本地后重新开始上述流程。

任何 revision 变化都会使既有治理报告失效。不得拼接 partial 报告、复用旧 revision 报告，或为了减少重跑而降低 Grounding、Schema、安全和工具授权阈值。

## 单模型工具回填诊断

在已配置代理的环境中运行 `python -m myapp_ai.tool_probe --model <alias>` 会使用模型额度。首轮强制调用 capability_probe 并验证唯一调用、ID、名称、严格 JSON 参数和结束原因。第二轮按 ID 回传随机合成值，核对流式正文、stop 与 [DONE]。最多发出两次客户端请求，不自动重试。仅输出别名、阶段、耗时、请求数和结果，不读取 ERP、写入策略或替代发布评测。失败时退出码为 1。tests/test_governance.py 的 TestSyntheticProbe 通过 MockTransport 离线覆盖正常、超时、错误 ID、回填错误和流缺尾。

## 自主选择未结发票工具的合成诊断

已配置且获准消耗额度的环境可执行 `python -m myapp_ai.receivable_probe --model <alias>`。仅向配置的代理发送合成请求，不连接 ERP，不改模型目录、工具开关或治理报告。客户端无重试，任一步失败即停止，默认最多三次。代理自身重试须单独核对。

1. select 使用正式三种只读工具定义和 tool_choice=auto。固定合成日期 2026-03-17，要求自主选择销售发票、paying 和本月至当天，禁止额外金额、单号或越权参数。
2. evidence 使用原调用号回填随机模拟客户及金额，核对流式回答是否精确返回客户、金额、币种，且具备 stop 与 [DONE]。
3. greeting 清空上一轮，仅保留系统提示，普通问候须得到非空文字，不得调用任何工具。

另获五次请求额度后可追加 `--extended`。第四次随机抽取内置纯色图，携带工具清单检查识色且无工具调用。第五次要求一次选择销售订单和销售发票，并校验范围、排序和条数。此步骤不执行 ERP 查询。必须在调用前明确授权。诊断镜像读取现有代理配置，Settings 初始化还需要合法服务令牌，隔离容器可使用随机临时值。

select_ms 为第一步累计耗时，answer_ms 包含前两步，first_content_ms 与 stream_ms 分别从第二次请求开始计至首个非空正文及流结束。后三步分别报告 greeting_ms、vision_ms、cross_documents_ms。elapsed_ms 为总计。不得将累计耗时再次相加。

只输出别名、阶段、耗时、客户端请求数及通过状态。失败仅输出错误类别。严格格式不匹配也会失败。此结果仅反映单模型特定样本，未覆盖 ERP 授权与自动路由的完整生产环境。离线回归见 tests/test_governance.py 的 TestSyntheticProbe。


## 只读报告预检

使用 `python -m myapp_ai.report_preflight --model <主模型> --model <降级模型>`，无降级时省略后者。加载当前运行版本和已配置的治理文件，核对报告版本、评测结果、来源、数据集以及 live 模型次序和调用记录。只返回固定原因码，匹配退出 0，缺失或不匹配退出 2。该命令不发现模型、不发送推理请求、不发布策略。正式策略验证仍需检查模型健康、区域、预算和策略范围。

### R4.4 本地候选核对

在源码环境或 test 镜像中执行。命令不读取模型密钥，无需开启 live，不发起推理。runtime 镜像不包含评测数据集，仍使用 report_preflight。

```bash
python -m myapp_ai.evals.runner --mode offline --output /tmp/dev-offline.json
python -m myapp_ai.evals.candidate --model gpt-5.6-luna --offline /tmp/dev-offline.json
```

有正式报告时追加 `--live <文件>`，按策略顺序重复 `--model`。工具按模式核对 core 数据集摘要、用例 ID 和场景，列出单模型用例数及其中的 Agent 用例数。多轮工具和重试可能增加实际请求。只有两份报告与发布构建提供的 MYAPP_AI_RUNTIME_REVISION、提示词和工具清单一致且通过检查才退出 0。未提供 live 或开发版本会退出 2。禁止将未提交工作树标成已发布版本。

运行时策略校验与预检共享 v2 报告结构校验。每条用例必须完整覆盖报告声明的所有模型和重复序号，实际模型别名在 live 中须与配置一致，执行来源必须与模式一致，统计数须与明细相符，报告不得包含原始输出。允许按原有阈值判定的失败尝试。运行时不内置 core 用例，发布前还须在 test 镜像核对候选。以上只影响报告验收，不改变日常聊天流程。

### R4.11 测试和运行镜像来源核对

在编排仓根目录运行。先从发布流程独立取得完整提交号 REVISION，使用干净检出。仅接受 40 或 64 位小写十六进制 Git 提交号。不要给未提交代码指定提交号。两镜像的 release ID 默认跟随构建提交，另有跨服务发布标识时需在两个构建上同时指定 MYAPP_AI_RELEASE_ID。

```bash
set -eu
: "${REVISION:?supply approved commit}"
test "$(git rev-parse HEAD)" = "$REVISION"
test -z "$(git status --porcelain --untracked-files=all)"
for stage in test runtime; do
  docker build --target "$stage" --build-arg MYAPP_AI_RUNTIME_REVISION="$REVISION" \
    -t "myapp-ai:$stage-$REVISION" .
done
docker run --rm --network none "myapp-ai:test-$REVISION"
python3 scripts/verify_build.py --revision "$REVISION" \
  --test "myapp-ai:test-$REVISION" --runtime "myapp-ai:runtime-$REVISION"
```

只有计划生成离线报告时才在最后一条命令追加 `--output /受控目录/新文件.json`。父目录需存在且支持硬链接，已有文件不会被替换。命令在断网、只读容器内使用临时目录，执行 core 离线评测，核对完整性、用例、场景和清单，输出镜像 ID 和文件摘要。保留命令输出与报告，随后按 R4.4 核对正式双报告。检查失败退出 2。验证脚本自身回归使用 `python3 -m unittest scripts.test_verify_build`。

开发树使用不带构建参数的 test/runtime 镜像和 `--development` 代替 `--revision "$REVISION"`。开发报告保留 unversioned，仅可用于本地验证。不要复制到正式治理目录。

CI 与镜像发布工作流在原生架构核对同一提交的测试和运行镜像。通过 OCI 标签和镜像内版本、工作树 myapp_ai 文件摘要、运行契约、评测包隔离交叉验证。脚本固定使用本地镜像 ID，仅读取可信本地镜像。此项检查不涵盖远端制品签名、所有 CPU 架构或部署时的环境覆盖。发布后仍需核对仓库摘要、构建证明与实际 /readyz。
