from __future__ import annotations

import hashlib
import json
import re

from .agent_tools import TOOL_REGISTRY
from .prompts import DRAFT_REVISION_PROMPT, PROMPT_REGISTRY
from .schemas import (
	AgentRequest,
	AgentResponse,
	ChatRequest,
	ChatResponse,
	DraftRevisionResponse,
	IntentParseResponse,
	InventoryAdjustmentDraftResponse,
	ProductSetupDraftResponse,
	PurchaseOrderDraftResponse,
	SalesOrderDraftResponse,
)


def is_release_revision(value: str) -> bool:
	return bool(re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", value or ""))


def _canonical_sha256(value) -> str:
	serialized = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
	return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def prompt_manifest() -> dict:
	prompts = {
		scenario: {
			"version": spec.version,
			"sha256": hashlib.sha256(spec.text.encode("utf-8")).hexdigest(),
		}
		for scenario, spec in sorted(PROMPT_REGISTRY.items())
	}
	prompts["draft_revision"] = {
		"version": "draft-revision-v1", "sha256": hashlib.sha256(DRAFT_REVISION_PROMPT.encode("utf-8")).hexdigest(),
	}
	return {
		"schema_version": "myapp-ai-prompt-manifest-v1",
		"prompts": prompts,
		"sha256": _canonical_sha256(prompts),
	}


def tool_manifest() -> dict:
	tools = {
		name: {
			"version": str(definition["version"]),
			"sha256": _canonical_sha256({
				"approval": definition.get("approval") or {},
				"type": definition["type"],
				"function": definition["function"],
			}),
		}
		for name, definition in sorted(TOOL_REGISTRY.items())
	}
	return {
		"schema_version": "myapp-ai-tool-manifest-v1",
		"tools": tools,
		"sha256": _canonical_sha256(tools),
	}


def schema_manifest() -> dict:
	contracts = {
		"agent-runtime-v1": {
			"request": AgentRequest.model_json_schema(),
			"response": AgentResponse.model_json_schema(),
		},
		"draft-revision-v1": {
			"request": ChatRequest.model_json_schema(),
			"response": DraftRevisionResponse.model_json_schema(),
		},
		"chat-v1": {
			"request": ChatRequest.model_json_schema(),
			"response": ChatResponse.model_json_schema(),
		},
		"intent-parse-v1": {
			"request": ChatRequest.model_json_schema(),
			"response": IntentParseResponse.model_json_schema(),
		},
		"inventory-adjustment-draft-v1": {
			"request": ChatRequest.model_json_schema(),
			"response": InventoryAdjustmentDraftResponse.model_json_schema(),
		},
		"product-setup-draft-v1": {
			"request": ChatRequest.model_json_schema(),
			"response": ProductSetupDraftResponse.model_json_schema(),
		},
		"purchase-order-draft-v1": {
			"request": ChatRequest.model_json_schema(),
			"response": PurchaseOrderDraftResponse.model_json_schema(),
		},
		"sales-order-draft-v1": {
			"request": ChatRequest.model_json_schema(),
			"response": SalesOrderDraftResponse.model_json_schema(),
		},
	}
	return {
		"schema_version": "myapp-ai-schema-manifest-v1",
		"contracts": contracts,
		"sha256": _canonical_sha256(contracts),
	}
