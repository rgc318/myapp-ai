"""Explicit two-request synthetic diagnostic. Never updates model policy."""
import argparse
import json
import secrets
import time

import httpx

from .config import Settings, get_settings
from .governance import valid_tool_probe


def _echoed(response: httpx.Response, nonce: str, *, on_first_content=None) -> bool:
	text = ""
	stopped = False
	for line in response.iter_lines():
		if not line or line.startswith(":"):
			continue
		if not line.startswith("data:") or len(line) > 65536:
			return False
		data = line[5:].strip()
		if data == "[DONE]":
			return stopped and text.strip() == nonce
		choices = json.loads(data)["choices"]
		if choices == []:
			continue
		if stopped or len(choices) != 1:
			return False
		choice = choices[0]
		delta = choice["delta"]
		if delta.get("tool_calls") or choice.get("finish_reason") not in (None, "stop"):
			return False
		if not text and delta.get("content") and on_first_content:
			on_first_content()
		text += delta.get("content") or ""
		if len(text) > 256:
			return False
		stopped = choice.get("finish_reason") == "stop"
	return False


def probe(settings: Settings, alias: str, transport=None) -> dict:
	start = time.monotonic()
	report = {"model": alias, "stage": "call", "passed": False, "requests": 1}
	messages = [{"role": "user", "content": (
		"Call capability_probe with value ok. Then return only the exact tool result, without quotes."
	)}]
	path = "/v1/chat/completions"
	try:
		with httpx.Client(
			base_url=settings.litellm_base_url, transport=transport, timeout=settings.timeout_seconds,
			headers={"Authorization": f"Bearer {settings.litellm_api_key}"},
		) as client:
			response = client.post(path, json={
				"model": alias, "messages": messages, "stream": False, "max_completion_tokens": 256,
				"tools": [{"type": "function", "function": {
					"name": "capability_probe", "parameters": {
						"type": "object", "properties": {"value": {"type": "string"}},
						"required": ["value"], "additionalProperties": False,
					},
				}}],
				"tool_choice": {"type": "function", "function": {"name": "capability_probe"}},
			})
			response.raise_for_status()
			choices = response.json()["choices"]
			message = choices[0]["message"]
			if len(choices) != 1 or choices[0]["finish_reason"] != "tool_calls" or not valid_tool_probe(message):
				raise ValueError
			call = message["tool_calls"][0]
			nonce = secrets.token_hex(8)
			messages.extend([
				{"role": "assistant", "content": None, "tool_calls": [call]},
				{"role": "tool", "tool_call_id": call["id"], "content": nonce},
			])
			report.update(stage="stream", requests=2, call_ms=round((time.monotonic() - start) * 1000))
			with client.stream("POST", path, json={
				"model": alias, "messages": messages, "stream": True, "max_completion_tokens": 256,
			}) as stream:
				stream.raise_for_status()
				if not _echoed(stream, nonce):
					raise ValueError
				report.update(stage="complete", passed=True)
	except httpx.HTTPStatusError as exc:
		report["error"] = f"HTTP_{exc.response.status_code}"
	except httpx.HTTPError:
		report["error"] = "TRANSPORT_ERROR"
	except (ValueError, TypeError, IndexError, KeyError, AttributeError):
		report["error"] = "INVALID_RESPONSE"
	report["elapsed_ms"] = round((time.monotonic() - start) * 1000)
	return report


if __name__ == "__main__":
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("--model", required=True)
	result = probe(get_settings(), parser.parse_args().model)
	print(json.dumps(result))
	raise SystemExit(0 if result["passed"] else 1)
