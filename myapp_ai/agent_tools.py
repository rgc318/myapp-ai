from __future__ import annotations

import re

from .agent_guardrails import AgentRuntimeError

TOOL_REGISTRY = {
	"search_products": {
		"version": "v6",
		"approval": {"required": False, "risk_level": "L1_READ_ONLY"},
		"type": "function",
		"function": {
			"name": "search_products",
			"description": "在当前用户与公司权限范围内查询商品。按字面包含查询时用contains。仅查名称填item_name，明确要求查名称和昵称时search_fields填item_name和nickname。未指定条数时默认8条，用户指定数量时按要求返回，每次最多10条。名称或字面查找用contains，空结果不得放宽条件。仅描述性或明确相似请求用semantic。query_scope=matching按关键词匹配：query填核心商品词，query_variants填明确线索，hypotheses保留未确认身份，attributes保存明确属性。只有用户明确浏览无身份/库存/价格/日期等筛选的在售商品目录时按修改倒序用catalog，最近新增/创建按创建倒序用catalog_created，二者query必须空，线索列表/字段空，match_mode=auto/search_fields=[]；返回启用可销售主档，在售不代表库存非零或公司独占。图片不明确或匹配失败不得改catalog。模糊匹配须用户确认，不擅自选第一条；首次空结果可修正一次，第二次停止。",
			"strict": True,
			"parameters": {
				"type": "object",
				"properties": {
					"query": {"type": "string", "maxLength": 500, "description": "matching只填可检索的核心商品名。描述性查询拆出颜色、规格、包装放入 attributes，通用品类词和外观线索放入 query_variants，猜测品牌放 hypotheses。例如“蓝色包装的柠檬茶饮料”用“柠檬茶”，不能把整段描述或猜测品牌塞入 query。用户明确要求字面包含时保持原词。两种目录查询必须空字符串。"},
					"query_scope": {"type": "string", "enum": ["matching", "catalog", "catalog_created"]},
					"query_variants": {"type": "array", "items": {"type": "string", "minLength": 1, "maxLength": 140}, "maxItems": 8},
					"hypotheses": {"type": "array", "items": {"type": "string", "minLength": 1, "maxLength": 140}, "maxItems": 5},
					"attributes": {
						"type": "object",
						"properties": {
							"brand": {"type": ["string", "null"], "maxLength": 140},
							"item_group": {"type": ["string", "null"], "maxLength": 140},
							"color": {"type": ["string", "null"], "maxLength": 80},
							"flavor": {"type": ["string", "null"], "maxLength": 140},
							"specification": {"type": ["string", "null"], "maxLength": 200},
							"capacity": {"type": ["string", "null"], "maxLength": 80},
							"packaging": {"type": ["string", "null"], "maxLength": 140},
						},
						"required": ["brand", "item_group", "color", "flavor", "specification", "capacity", "packaging"],
						"additionalProperties": False,
					},
					"match_mode": {"type": "string", "enum": ["auto", "exact", "contains", "semantic"]},
					"search_fields": {
						"type": "array",
						"items": {"type": "string", "enum": ["barcode", "item_code", "item_name", "nickname", "specification", "brand", "item_group"]},
						"maxItems": 7,
					},
					"limit": {"type": "integer", "minimum": 1, "maximum": 10},
				},
				"required": ["query", "query_scope", "query_variants", "hypotheses", "attributes", "match_mode", "search_fields", "limit"],
				"additionalProperties": False,
			},
		},
	},
	"query_business_documents": {
		"version": "v4",
		"approval": {"required": False, "risk_level": "L1_READ_ONLY"},
		"type": "function",
		"function": {
			"name": "query_business_documents",
			"description": "查询销售订单、销售发票、采购订单或采购发票的真实业务状态与金额。查某期开票仍有欠款的客户时使用 sales_invoice 和 paying，日期为过账日，含部分付款。只按返回证据的范围回答，勿将本页合计当作全部或推断逾期。当前消息明确给出单据号，或以“这个订单/刚才那个订单”等方式明确指代系统提示中唯一 resolved 的 business_document 时，必须直接把该 entity_id 填入 document_name，不得再次向用户索要单据号；按单据号查唯一单据时 limit=1，保留用户指定的筛选条件。其他列表查询必须传 null。",
			"strict": True,
			"parameters": {
				"type": "object",
				"properties": {
					"entities": {"type": "array", "items": {"type": "string", "enum": ["sales_order", "sales_invoice", "purchase_order", "purchase_invoice"]}, "minItems": 1, "maxItems": 4},
					"date_from": {"type": ["string", "null"], "pattern": "^\\d{4}-\\d{2}-\\d{2}$"},
					"date_to": {"type": ["string", "null"], "pattern": "^\\d{4}-\\d{2}-\\d{2}$"},
					"status": {"type": "string", "enum": ["all", "unfinished", "completed", "cancelled", "delivering", "receiving", "paying"]},
					"sort": {"type": "string", "enum": ["latest", "oldest", "amount_desc", "amount_asc"]},
					"min_amount": {"type": ["number", "null"], "minimum": 0},
					"limit": {"type": "integer", "minimum": 1, "maximum": 20},
					"document_name": {"type": ["string", "null"], "maxLength": 140},
				},
				"required": [
					"entities", "date_from", "date_to", "status", "sort", "min_amount", "limit",
					"document_name",
				],
				"additionalProperties": False,
			},
		},
	},
	"get_business_report": {
		"version": "v1",
		"approval": {"required": False, "risk_level": "L1_READ_ONLY"},
		"type": "function",
		"function": {
			"name": "get_business_report",
			"description": "查询经营总览、销售、采购、现金流或应收应付报表。",
			"strict": True,
			"parameters": {
				"type": "object",
				"properties": {
					"report_type": {"type": "string", "enum": ["overview", "sales", "purchase", "cashflow", "receivable_payable"]},
					"date_from": {"type": ["string", "null"], "pattern": "^\\d{4}-\\d{2}-\\d{2}$"},
					"date_to": {"type": ["string", "null"], "pattern": "^\\d{4}-\\d{2}-\\d{2}$"},
				},
				"required": ["report_type", "date_from", "date_to"],
				"additionalProperties": False,
			},
		},
	},
}


def tool_definitions(allowed_tools: list[str]) -> list[dict]:
	return [
		{"type": TOOL_REGISTRY[name]["type"], "function": TOOL_REGISTRY[name]["function"]}
		for name in allowed_tools if name in TOOL_REGISTRY
	]


def tool_approval_policy(tool: str) -> dict:
	definition = TOOL_REGISTRY.get(tool)
	if not definition:
		raise AgentRuntimeError("AI_AGENT_TOOL_UNAUTHORIZED", "模型请求了未授权的 Agent 工具。")
	return dict(definition.get("approval") or {"required": True, "risk_level": "L3_SENSITIVE"})


def _matches_type(value, expected) -> bool:
	types = expected if isinstance(expected, list) else [expected]
	for value_type in types:
		if value_type == "null" and value is None:
			return True
		if value_type == "string" and isinstance(value, str):
			return True
		if value_type == "array" and isinstance(value, list):
			return True
		if value_type == "object" and isinstance(value, dict):
			return True
		if value_type == "integer" and isinstance(value, int) and not isinstance(value, bool):
			return True
		if value_type == "number" and isinstance(value, (int, float)) and not isinstance(value, bool):
			return True
	return False


def _validate_schema(value, schema: dict, *, path: str) -> None:
	if not _matches_type(value, schema.get("type")):
		raise AgentRuntimeError("AI_AGENT_TOOL_ARGUMENTS_INVALID", f"工具参数 {path} 类型不正确。")
	if value is None:
		return
	if "enum" in schema and value not in schema["enum"]:
		raise AgentRuntimeError("AI_AGENT_TOOL_ARGUMENTS_INVALID", f"工具参数 {path} 不在允许范围内。")
	if isinstance(value, str):
		if len(value) < int(schema.get("minLength") or 0):
			raise AgentRuntimeError("AI_AGENT_TOOL_ARGUMENTS_INVALID", f"工具参数 {path} 不能为空。")
		if schema.get("maxLength") is not None and len(value) > int(schema["maxLength"]):
			raise AgentRuntimeError("AI_AGENT_TOOL_ARGUMENTS_INVALID", f"工具参数 {path} 超出长度限制。")
		if schema.get("pattern") and not re.fullmatch(str(schema["pattern"]), value):
			raise AgentRuntimeError("AI_AGENT_TOOL_ARGUMENTS_INVALID", f"工具参数 {path} 格式不正确。")
	if isinstance(value, (int, float)) and not isinstance(value, bool):
		if schema.get("minimum") is not None and value < schema["minimum"]:
			raise AgentRuntimeError("AI_AGENT_TOOL_ARGUMENTS_INVALID", f"工具参数 {path} 小于允许值。")
		if schema.get("maximum") is not None and value > schema["maximum"]:
			raise AgentRuntimeError("AI_AGENT_TOOL_ARGUMENTS_INVALID", f"工具参数 {path} 大于允许值。")
	if isinstance(value, list):
		if schema.get("minItems") is not None and len(value) < int(schema["minItems"]):
			raise AgentRuntimeError("AI_AGENT_TOOL_ARGUMENTS_INVALID", f"工具参数 {path} 项目过少。")
		if schema.get("maxItems") is not None and len(value) > int(schema["maxItems"]):
			raise AgentRuntimeError("AI_AGENT_TOOL_ARGUMENTS_INVALID", f"工具参数 {path} 项目过多。")
		for index, child in enumerate(value):
			_validate_schema(child, schema.get("items") or {}, path=f"{path}[{index}]")
	if isinstance(value, dict):
		properties = schema.get("properties") or {}
		missing = [name for name in schema.get("required") or [] if name not in value]
		if missing:
			raise AgentRuntimeError(
				"AI_AGENT_TOOL_ARGUMENTS_INVALID",
				f"工具参数缺少必填字段：{', '.join(missing)}。",
			)
		if schema.get("additionalProperties") is False:
			extra = sorted(set(value) - set(properties))
			if extra:
				raise AgentRuntimeError(
					"AI_AGENT_TOOL_ARGUMENTS_INVALID",
					f"工具参数包含未授权字段：{', '.join(extra)}。",
				)
		for name, child in value.items():
			if name in properties:
				_validate_schema(child, properties[name], path=f"{path}.{name}")


def validate_model_arguments(tool: str, arguments: dict) -> dict:
	"""Only normalize unambiguous product fields on new calls, never persisted calls."""
	if tool == "search_products":
		arguments = arguments.copy()
		fields = TOOL_REGISTRY[tool]["function"]["parameters"]["properties"]
		attrs = arguments.get("attributes")
		if isinstance(attrs, dict):
			nullable = {k: None for k, v in fields["attributes"]["properties"].items() if "null" in v["type"]}
			arguments["attributes"] = {**nullable, **attrs}
		value = arguments.get("limit")
		if isinstance(value, str) and re.fullmatch(r"[1-9]|10", value):
			arguments["limit"] = int(value)
	return validate_tool_arguments(tool, arguments)


def validate_tool_arguments(tool: str, arguments: dict) -> dict:
	definition = TOOL_REGISTRY.get(tool)
	if not definition:
		raise AgentRuntimeError("AI_AGENT_TOOL_UNAUTHORIZED", "模型请求了未授权的 Agent 工具。")
	if tool == "search_products" and isinstance(arguments, dict):
		# Replay records and in-flight v1 model calls remain valid during a rolling
		# deployment; new strict tool definitions always emit these fields.
		arguments = {
			"query_scope": "matching",
			"query_variants": [],
			"hypotheses": [],
			"attributes": {
				"brand": None, "item_group": None, "color": None, "flavor": None,
				"specification": None, "capacity": None, "packaging": None,
			},
			**arguments,
		}
	_validate_schema(arguments, definition["function"]["parameters"], path=tool)
	if tool == "search_products":
		catalog = arguments["query_scope"] != "matching"
		if (not catalog and not arguments["query"].strip()) or (catalog and (
			arguments["query"].strip() or arguments["query_variants"] or arguments["hypotheses"]
			or any(v not in (None, "") for v in arguments["attributes"].values())
			or arguments["match_mode"] != "auto" or arguments["search_fields"]
		)):
			raise AgentRuntimeError("AI_AGENT_TOOL_ARGUMENTS_INVALID", "商品目录和匹配条件不一致。")
	return arguments
