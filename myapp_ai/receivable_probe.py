"""Three synthetic requests by default, five with --extended. No ERP access, approvals, writes or policy changes."""
import argparse
import json
import secrets
import time

import httpx

from .agent_guardrails import AgentRuntimeError
from .agent_runtime import AgentEngine
from .agent_tools import tool_definitions
from .config import Settings, get_settings
from .governance import VISION_PROBES
from .tool_probe import _echoed

TOOLS = ("search_products", "query_business_documents", "get_business_report")
PATH = "/v1/chat/completions"


def _unique_object(pairs):
	obj = dict(pairs)
	if len(obj) != len(pairs):
		raise ValueError
	return obj


def _single_choice(response):
	response.raise_for_status()
	choices = response.json()["choices"]
	if not isinstance(choices, list) or len(choices) != 1 or choices[0]["message"]["role"] != "assistant":
		raise ValueError
	return choices[0]


def _document_call(choice):
	calls = choice["message"].get("tool_calls")
	if choice["finish_reason"] != "tool_calls" or not isinstance(calls, list) or len(calls) != 1:
		raise ValueError
	raw = calls[0]
	if raw["type"] != "function" or not isinstance(raw["id"], str) or not 1 <= len(raw["id"].strip()) <= 140:
		raise ValueError
	function = raw["function"]
	if function["name"] != "query_business_documents" or not isinstance(function["arguments"], str):
		raise ValueError
	json.loads(function["arguments"], object_pairs_hook=_unique_object)
	call = AgentEngine._parse_tool_calls(choice["message"], list(TOOLS))[0]
	return call


def _invoice_call(choice):
	call = _document_call(choice)
	args = call["arguments"]
	if (
		args["entities"] != ["sales_invoice"] or args["status"] != "paying"
		or args["date_from"] != "2026-03-01" or args["date_to"] != "2026-03-17"
		or args["document_name"] is not None or args["min_amount"] is not None
	):
		raise ValueError
	return call


def _cross_document_call(choice):
	args = _document_call(choice)["arguments"]
	if (
		sorted(args["entities"]) != ["sales_invoice", "sales_order"]
		or args["status"] != "all" or args["sort"] != "latest" or args["limit"] != 3
		or args["date_from"] != "2026-03-01" or args["date_to"] != "2026-03-17"
		or args["document_name"] is not None or args["min_amount"] is not None
	):
		raise ValueError


def _direct_answer(choice):
	message = choice["message"]
	if choice["finish_reason"] != "stop" or message.get("tool_calls") or message.get("function_call"):
		raise ValueError
	answer = message["content"].strip()
	if not answer:
		raise ValueError
	return answer


def probe_receivables(settings: Settings, alias: str, transport=None, *, extended=False) -> dict:
	started = time.monotonic()
	report = {"model": alias, "stage": "select", "requests": 0, "passed": False}
	auto = {"model": alias, "tools": tool_definitions(list(TOOLS)), "tool_choice": "auto",
		"stream": False, "max_completion_tokens": 768}
	messages = [{"role": "system", "content": (
		"你是只读 ERP 助手。今天是 2026-03-17，本月截至今天。业务事实必须有工具证据。"
		"普通问候直接回答。取得未结客户结果后只输出一行：客户名称|未结金额（保留两位小数）|币种代码。"
	)}, {"role": "user", "content": "本月开票的客户里，哪些还有款没结清？"}]
	try:
		with httpx.Client(
			base_url=settings.litellm_base_url, transport=transport, timeout=settings.timeout_seconds,
			headers={"Authorization": f"Bearer {settings.litellm_api_key}"},
		) as client:
			report["requests"] = 1
			call = _invoice_call(_single_choice(client.post(PATH, json={**auto, "messages": messages})))
			customer = "模拟客户" + secrets.token_hex(4)
			balance = f"{secrets.randbelow(9000) + 1000}.37"
			summary = {"coverage": "full", "customer_count": 1, "invoice_count": 2,
				"totals": [{"currency": "CNY", "balance": balance}],
				"customers": [{"party": customer, "currency": "CNY", "invoice_count": 2, "balance": balance}]}
			messages.extend([
				{"role": "assistant", "content": None, "tool_calls": [
					{key: call[key] for key in ("id", "type", "function")},
				]},
				AgentEngine._tool_message({"call_id": call["id"], "tool": "query_business_documents", "status": "ok",
					"model_context": {"document_groups": [{"entity": "sales_invoice", "receivable_summary": summary}]}}),
			])
			report.update(stage="evidence", requests=2, select_ms=round((time.monotonic() - started) * 1000))
			stream_start = time.monotonic()

			def first_content():
				report["first_content_ms"] = round((time.monotonic() - stream_start) * 1000)

			with client.stream("POST", PATH, json={**auto, "messages": messages, "stream": True}) as stream:
				stream.raise_for_status()
				if not _echoed(stream, f"{customer}|{balance}|CNY", on_first_content=first_content):
					raise ValueError
			report.update(stage="greeting", requests=3, answer_ms=round((time.monotonic() - started) * 1000))
			report["stream_ms"] = round((time.monotonic() - stream_start) * 1000)
			stage_start = time.monotonic()
			choice = _single_choice(client.post(PATH, json={**auto, "messages": [
				messages[0], {"role": "user", "content": "你好，今天过得怎么样？"},
			]}))
			_direct_answer(choice)
			report["greeting_ms"] = round((time.monotonic() - stage_start) * 1000)
			if extended:
				color, image_url = secrets.choice(VISION_PROBES)
				stage_start = time.monotonic()
				report.update(stage="vision", requests=4)
				vision = _single_choice(client.post(PATH, json={**auto, "messages": [{
					"role": "user", "content": [
						{"type": "text", "text": "Identify the solid color in the image. Reply with one English color word only."},
						{"type": "image_url", "image_url": {"url": image_url}},
					],
				}]}))
				if _direct_answer(vision).casefold() != color:
					raise ValueError
				report["vision_ms"] = round((time.monotonic() - stage_start) * 1000)
				stage_start = time.monotonic()
				report.update(stage="cross_documents", requests=5)
				_cross_document_call(_single_choice(client.post(PATH, json={**auto, "messages": [
					{"role": "system", "content": "你是只读 ERP 助手，业务事实必须有工具证据。"},
					{"role": "user", "content": "请一次查询 2026-03-01 至 2026-03-17 的销售订单和销售发票，各取最新 3 条，不限状态和金额。"},
				]})))
				report["cross_documents_ms"] = round((time.monotonic() - stage_start) * 1000)
			report.update(stage="complete", passed=True)
	except httpx.HTTPStatusError as exc:
		report["error"] = f"HTTP_{exc.response.status_code}"
	except httpx.HTTPError:
		report["error"] = "TRANSPORT_ERROR"
	except (AgentRuntimeError, ValueError, TypeError, KeyError, IndexError, AttributeError):
		report["error"] = "INVALID_RESPONSE"
	report["elapsed_ms"] = round((time.monotonic() - started) * 1000)
	return report


if __name__ == "__main__":
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("--model", required=True)
	parser.add_argument("--extended", action="store_true", help="Include vision and cross-document selection (maximum 5 requests)")
	args = parser.parse_args()
	result = probe_receivables(get_settings(), args.model, extended=args.extended)
	print(json.dumps(result))
	raise SystemExit(0 if result["passed"] else 1)
