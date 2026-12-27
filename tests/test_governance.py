import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import httpx

from myapp_ai.config import Settings
from myapp_ai.governance import (
	VISION_PROBES,
	check_model_availability,
	discover_models,
	valid_tool_probe,
	validate_policy,
	validate_vector_release,
)
from myapp_ai.release_provenance import prompt_manifest, tool_manifest

RUNTIME_REVISION = "a" * 40


def _settings(**overrides) -> Settings:
	values = {
		"litellm_base_url": "http://litellm.test",
		"litellm_api_key": "test-key",
		"model": "erp-fast-chat",
		"reasoning_effort": "none",
		"service_token": "service-token",
		"timeout_seconds": 10,
		"max_messages": 20,
		"max_message_chars": 8000,
		"embedding_model": "erp-embedding",
		"qdrant_url": "http://qdrant.test",
	}
	values.update(overrides)
	return Settings(**values)


def _gate_report(
	*, mode: str, model_aliases: list[str], runtime_revision: str = RUNTIME_REVISION,
) -> dict:
	return {
		"schema_version": "myapp-ai-eval-report-v2",
		"run_id": f"{mode}-run-1",
		"mode": mode,
		"environment": "staging",
		"provenance": {
			"runtime_revision": runtime_revision,
			"prompt_manifest": prompt_manifest(),
			"tool_manifest": tool_manifest(),
			"requested_model_aliases": model_aliases,
		},
		"dataset": {
			"name": "core.v1.jsonl", "version": "v1", "sha256": "d" * 64, "case_count": 1,
		},
		"summary": {
			"passed": True, "gate_scope": "full", "release_gate_eligible": True,
			"case_count": 1, "attempt_count": len(model_aliases), "passed_attempt_count": len(model_aliases),
			"threshold_failures": [],
		},
		"content_included": False,
		"cases": [{"id": "sample", "attempts": [
			{"configured_model_alias": alias, "model_alias": alias, "attempt": 1, "passed": True,
			 "execution_source": "live_provider" if mode == "live" else "provider_replay"}
			for alias in model_aliases
		]}],
	}


class TestGovernance(TestCase):
	@patch("myapp_ai.governance.discover_models", side_effect=AssertionError("No discovery"))
	def test_local_report_inspection_fails_closed_without_discovery(self, discovery):
		from myapp_ai.report_preflight import inspect_reports

		for size in (39, 40, 41, 48, 63, 64, 65):
			result = inspect_reports(_settings(runtime_revision="b" * size), ["model"])
			self.assertEqual("runtime_not_release_grade" in result["issues"], size not in (40, 64))
		aliases = ["private-model", "private-fallback"]
		result = inspect_reports(_settings(), aliases)
		self.assertEqual(result["issues"], [
			"runtime_not_release_grade", "offline_path_unconfigured", "live_path_unconfigured",
		])
		with TemporaryDirectory() as directory:
			offline = Path(directory) / "offline.json"
			live = Path(directory) / "live.json"
			settings = _settings(
				runtime_revision=RUNTIME_REVISION, governance_offline_gate_report_path=str(offline),
				governance_live_gate_report_path=str(live),
			)
			offline.write_text(json.dumps(_gate_report(mode="offline", model_aliases=["fixture"])))
			report = _gate_report(mode="live", model_aliases=aliases)
			live.write_text(json.dumps(report))
			self.assertTrue(inspect_reports(settings, aliases)["reports_match"])
			self.assertIn("live_model_order_mismatch", inspect_reports(settings, aliases[::-1])["issues"])
			for field, value in (
				("model_alias", "private-alternate"), ("attempt", 2), ("execution_source", "provider_replay"),
				("output", "private"), ("passed", "true"), ("configured_model_alias", aliases[1]),
			):
				with self.subTest(field=field):
					broken = _gate_report(mode="live", model_aliases=aliases)
					broken["cases"][0]["attempts"][0][field] = value
					live.write_text(json.dumps(broken))
					self.assertEqual(inspect_reports(settings, aliases)["issues"], ["live_missing_or_invalid"])
			report["cases"][0]["attempts"].pop()
			live.write_text(json.dumps(report))
			self.assertEqual(inspect_reports(settings, aliases)["issues"], ["live_missing_or_invalid"])
			report = _gate_report(mode="live", model_aliases=aliases)
			report["dataset"]["sha256"] = "private"
			report["provenance"]["runtime_revision"] = "other"
			live.write_text(json.dumps(report))
			result = inspect_reports(settings, aliases)
			self.assertEqual(result["issues"], [
				"live_provenance_mismatch", "dataset_mismatch",
			])
			self.assertNotIn("private", str(result))
			live.write_text("[]")
			self.assertEqual(inspect_reports(settings, aliases)["issues"], ["live_missing_or_invalid"])
		discovery.assert_not_called()

	def test_tool_capability_requires_one_valid_call_with_exact_arguments(self):
		function = {"name": "capability_probe", "arguments": '{"value":"ok"}'}
		call = {"type": "function", "id": "test", "function": function}
		message = {"role": "assistant", "tool_calls": [call]}
		self.assertTrue(valid_tool_probe(message))
		for args in ("{}", "bad", '{"value":"ok","other":1}', '{"value":"bad","value":"ok"}', None):
			malformed = {**call, "function": {**function, "arguments": args}}
			self.assertFalse(valid_tool_probe({**message, "tool_calls": [malformed]}))
		for calls in (None, [], [call, call], [{**call, "id": ""}], [None]):
			self.assertFalse(valid_tool_probe({**message, "tool_calls": calls}))

	def test_basic_mode_only_probes_connectivity(self):
		requests = []
		def handler(request):
			requests.append(request)
			return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}]})
		with patch("myapp_ai.governance.discover_models", return_value=[{
			"model_alias": "chat", "capability": "fast_chat", "status": "active",
		}]):
			result = check_model_availability(_settings(), ["chat"],
				transport=httpx.MockTransport(handler), mode="basic")
		self.assertEqual(len(requests), 1)
		self.assertTrue(result["items"][0]["available"])
		self.assertNotIn("tools", json.loads(requests[0].content))

	def test_model_discovery_exposes_all_litellm_visible_aliases(self):
		def handler(request: httpx.Request):
			self.assertEqual(request.url.path, "/v1/models")
			return httpx.Response(200, json={"data": [{"id": "erp-fast-chat"}, {"id": "erp-embedding"}, {"id": "unused"}]})

		models = discover_models(_settings(), transport=httpx.MockTransport(handler))

		self.assertEqual(
			[model["model_alias"] for model in models],
			["erp-fast-chat", "unused", "erp-embedding"],
		)
		self.assertEqual(models[0]["capability"], "fast_chat")
		self.assertEqual(models[1]["capability"], "fast_chat")
		self.assertEqual(models[2]["capability"], "embedding")
		self.assertEqual({model["status"] for model in models}, {"active"})
		self.assertEqual({model["last_health_status"] for model in models}, {"listed"})
		self.assertFalse(models[0]["supports_tools"])
		self.assertFalse(models[0]["supports_structured_output"])

	def test_model_availability_checks_chat_and_embedding_endpoints(self):
		def handler(request: httpx.Request):
			if request.url.path == "/v1/models":
				return httpx.Response(200, json={"data": [{"id": "erp-fast-chat"}, {"id": "erp-embedding"}]})
			if request.url.path == "/v1/chat/completions":
				payload = json.loads(request.content)
				if payload.get("response_format"):
					return httpx.Response(200, json={
						"model": "provider-chat",
						"choices": [{"message": {"role": "assistant", "content": json.dumps({
							"value": "structured-output-ok",
						})}}],
					})
				if payload.get("tools"):
					return httpx.Response(200, json={
						"model": "provider-chat",
						"choices": [{"message": {"role": "assistant", "tool_calls": [{
							"id": "probe-1", "type": "function",
							"function": {"name": "capability_probe", "arguments": "{\"value\":\"ok\"}"},
						}]}}],
					})
				content = ((payload.get("messages") or [{}])[0]).get("content")
				if isinstance(content, list):
					self.assertEqual(content[1]["type"], "image_url")
					image_url = content[1]["image_url"]["url"]
					expected = next(color for color, probe_url in VISION_PROBES if probe_url == image_url)
					return httpx.Response(200, json={
						"model": "provider-chat",
						"choices": [{"message": {"role": "assistant", "content": expected}}],
					})
				return httpx.Response(200, json={
					"model": "provider-chat", "choices": [{"message": {"role": "assistant", "content": "OK"}}],
				})
			if request.url.path == "/v1/embeddings":
				return httpx.Response(200, json={"model": "provider-embedding", "data": [{"embedding": [0.1]}]})
			raise AssertionError(request.url.path)

		result = check_model_availability(_settings(), transport=httpx.MockTransport(handler))

		self.assertEqual(result["checked_count"], 2)
		self.assertEqual(result["available_count"], 2)
		self.assertEqual(result["unavailable_count"], 0)
		self.assertEqual([item["available"] for item in result["items"]], [True, True])
		self.assertTrue(result["items"][0]["supports_tools"])
		self.assertTrue(result["items"][0]["supports_json_schema"])
		self.assertTrue(result["items"][0]["supports_structured_output"])
		self.assertTrue(result["items"][0]["supports_vision"])
		self.assertFalse(result["items"][1]["supports_tools"])
		self.assertFalse(result["items"][1]["supports_structured_output"])
		self.assertFalse(result["items"][1]["supports_vision"])

	def test_structured_probe_accepts_controlled_json_fallback_when_native_schema_is_unsupported(self):
		def handler(request: httpx.Request):
			if request.url.path == "/v1/models":
				return httpx.Response(200, json={"data": [{"id": "erp-fast-chat"}]})
			payload = json.loads(request.content)
			if payload.get("response_format"):
				return httpx.Response(400, json={"error": {"message": "unsupported"}})
			content = ((payload.get("messages") or [{}])[0]).get("content")
			if isinstance(content, list):
				return httpx.Response(400, json={"error": {"message": "no vision"}})
			if "JSON Schema" in str(content):
				return httpx.Response(200, json={
					"choices": [{"message": {"content": '{"value":"structured-output-ok"}'}}],
				})
			return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}]})

		result = check_model_availability(_settings(), transport=httpx.MockTransport(handler))

		item = result["items"][0]
		self.assertTrue(item["available"])
		self.assertFalse(item["supports_json_schema"])
		self.assertTrue(item["supports_structured_output"])
		self.assertIsNone(item["structured_error_code"])

	def test_structured_probe_rejects_schema_invalid_fallback_without_marking_chat_unavailable(self):
		def handler(request: httpx.Request):
			if request.url.path == "/v1/models":
				return httpx.Response(200, json={"data": [{"id": "erp-fast-chat"}]})
			payload = json.loads(request.content)
			if payload.get("response_format"):
				return httpx.Response(400, json={"error": {"message": "unsupported"}})
			content = ((payload.get("messages") or [{}])[0]).get("content")
			if isinstance(content, list):
				return httpx.Response(400, json={"error": {"message": "no vision"}})
			if "JSON Schema" in str(content):
				return httpx.Response(200, json={
					"choices": [{"message": {"content": '{"value":"wrong"}'}}],
				})
			return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}]})

		result = check_model_availability(_settings(), transport=httpx.MockTransport(handler))

		item = result["items"][0]
		self.assertTrue(item["available"])
		self.assertFalse(item["supports_structured_output"])
		self.assertEqual(item["structured_error_code"], "STRUCTURED_OUTPUT_SCHEMA_MISMATCH")

	def test_text_only_model_cannot_pass_vision_probe_by_repeating_a_prompt_answer(self):
		def handler(request: httpx.Request):
			if request.url.path == "/v1/models":
				return httpx.Response(200, json={"data": [{"id": "erp-fast-chat"}]})
			payload = json.loads(request.content)
			if payload.get("tools"):
				return httpx.Response(200, json={"choices": [{"message": {"content": "no tool"}}]})
			content = ((payload.get("messages") or [{}])[0]).get("content")
			if isinstance(content, list):
				self.assertNotIn("red", content[0]["text"].casefold())
				self.assertNotIn("blue", content[0]["text"].casefold())
				return httpx.Response(200, json={"choices": [{"message": {"content": "red"}}]})
			return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}]})

		result = check_model_availability(_settings(), transport=httpx.MockTransport(handler))

		self.assertTrue(result["items"][0]["available"])
		self.assertFalse(result["items"][0]["supports_vision"])
		self.assertEqual(result["items"][0]["vision_error_code"], "VISION_PROBE_MISMATCH")

	def test_model_availability_keeps_text_model_available_when_vision_probe_fails(self):
		def handler(request: httpx.Request):
			if request.url.path == "/v1/models":
				return httpx.Response(200, json={"data": [{"id": "erp-fast-chat"}]})
			payload = json.loads(request.content)
			if payload.get("tools"):
				return httpx.Response(200, json={"choices": [{"message": {"content": "no tool"}}]})
			content = ((payload.get("messages") or [{}])[0]).get("content")
			if isinstance(content, list):
				return httpx.Response(400, json={"error": {"message": "image input unsupported"}})
			return httpx.Response(200, json={
				"model": "provider-chat", "choices": [{"message": {"role": "assistant", "content": "OK"}}],
			})

		result = check_model_availability(_settings(), transport=httpx.MockTransport(handler))

		self.assertEqual(result["available_count"], 1)
		self.assertTrue(result["items"][0]["available"])
		self.assertFalse(result["items"][0]["supports_vision"])
		self.assertEqual(result["items"][0]["vision_error_code"], "PROVIDER_HTTP_400")

	def test_model_availability_reports_provider_failure_without_response_content(self):
		def handler(request: httpx.Request):
			if request.url.path == "/v1/models":
				return httpx.Response(200, json={"data": [{"id": "erp-fast-chat"}]})
			return httpx.Response(429, json={"error": {"message": "provider secret detail"}})

		result = check_model_availability(_settings(), transport=httpx.MockTransport(handler))

		self.assertEqual(result["available_count"], 0)
		self.assertEqual(result["items"][0]["error_code"], "PROVIDER_HTTP_429")
		self.assertNotIn("secret", json.dumps(result))

	@patch("myapp_ai.governance.discover_models")
	def test_policy_validation_requires_a_governed_full_live_gate(self, mock_discover):
		mock_discover.return_value = [{
			"model_alias": "erp-fast-chat", "capability": "fast_chat", "status": "active",
		}]

		result = validate_policy(_settings(governance_live_gate_report_path=""), {
			"scenario": "general", "capability": "fast_chat",
			"primary_model_alias": "erp-fast-chat", "fallback_model_aliases": [],
		})

		self.assertFalse(result["release_gate_eligible"])
		self.assertTrue(any("report path" in error for error in result["errors"]))
		self.assertIsNone(result["evaluation"]["offline"])

	@patch("myapp_ai.governance.discover_models")
	def test_policy_validation_accepts_matching_passed_full_live_gate(self, mock_discover):
		mock_discover.return_value = [{
			"model_alias": "erp-fast-chat", "capability": "fast_chat", "status": "active",
		}]
		with TemporaryDirectory() as directory:
			offline_path = Path(directory) / "offline-gate.json"
			live_path = Path(directory) / "live-gate.json"
			offline_path.write_text(
				json.dumps(_gate_report(mode="offline", model_aliases=["offline-replay-model"])),
				encoding="utf-8",
			)
			live_path.write_text(
				json.dumps(_gate_report(mode="live", model_aliases=["erp-fast-chat"])),
				encoding="utf-8",
			)

			result = validate_policy(_settings(
				runtime_revision=RUNTIME_REVISION,
				governance_offline_gate_report_path=str(offline_path),
				governance_live_gate_report_path=str(live_path),
			), {
				"scenario": "general", "capability": "fast_chat",
				"primary_model_alias": "erp-fast-chat", "fallback_model_aliases": [],
			})

		self.assertTrue(result["release_gate_eligible"])
		self.assertEqual(result["errors"], [])
		self.assertEqual(result["evaluation"]["governed_report"]["run_id"], "live-run-1")

	@patch("myapp_ai.governance.discover_models")
	def test_policy_validation_rejects_stale_runtime_and_model_bound_reports(self, mock_discover):
		mock_discover.return_value = [
			{"model_alias": alias, "capability": "fast_chat", "status": "active"}
			for alias in ("erp-fast-chat", "erp-safe-fallback")
		]
		with TemporaryDirectory() as directory:
			offline_path = Path(directory) / "offline-gate.json"
			live_path = Path(directory) / "live-gate.json"
			offline_path.write_text(
				json.dumps(_gate_report(
					mode="offline", model_aliases=["offline-replay-model"], runtime_revision="b" * 40,
				)),
				encoding="utf-8",
			)
			live_path.write_text(
				json.dumps(_gate_report(
					mode="live", model_aliases=["erp-fast-chat"], runtime_revision="b" * 40,
				)),
				encoding="utf-8",
			)
			result = validate_policy(_settings(
				runtime_revision="c" * 40,
				governance_offline_gate_report_path=str(offline_path),
				governance_live_gate_report_path=str(live_path),
			), {
				"scenario": "general", "capability": "fast_chat",
				"primary_model_alias": "erp-fast-chat",
				"fallback_model_aliases": ["erp-safe-fallback"],
			})

		self.assertFalse(result["release_gate_eligible"])
		self.assertTrue(any("runtime revision" in error for error in result["errors"]))
		self.assertTrue(any("model aliases" in error for error in result["errors"]))

	@patch("myapp_ai.governance.discover_models")
	def test_policy_validation_rejects_stale_prompt_tool_and_dataset_provenance(self, mock_discover):
		mock_discover.return_value = [{
			"model_alias": "erp-fast-chat", "capability": "fast_chat", "status": "active",
		}]
		with TemporaryDirectory() as directory:
			offline = _gate_report(mode="offline", model_aliases=["offline-replay-model"])
			live = _gate_report(mode="live", model_aliases=["erp-fast-chat"])
			offline["provenance"]["prompt_manifest"] = {"sha256": "stale-prompt"}
			live["provenance"]["tool_manifest"] = {"sha256": "stale-tool"}
			live["dataset"] = {**live["dataset"], "sha256": "different-dataset"}
			offline_path = Path(directory) / "offline-gate.json"
			live_path = Path(directory) / "live-gate.json"
			offline_path.write_text(json.dumps(offline), encoding="utf-8")
			live_path.write_text(json.dumps(live), encoding="utf-8")

			result = validate_policy(_settings(
				runtime_revision=RUNTIME_REVISION,
				governance_offline_gate_report_path=str(offline_path),
				governance_live_gate_report_path=str(live_path),
			), {
				"scenario": "general", "capability": "fast_chat",
				"primary_model_alias": "erp-fast-chat", "fallback_model_aliases": [],
			})

		self.assertFalse(result["release_gate_eligible"])
		self.assertTrue(any("prompt manifest" in error for error in result["errors"]))
		self.assertTrue(any("tool manifest" in error for error in result["errors"]))
		self.assertTrue(any("same dataset" in error for error in result["errors"]))

	def test_vector_release_validation_requires_matching_full_gate_report(self):
		with TemporaryDirectory() as directory:
			path = Path(directory) / "embedding-gate.json"
			path.write_text(json.dumps({
				"schema_version": "myapp-ai-embedding-release-report-v1",
				"release_code": "products-v2",
				"embedding_model": "erp-embedding-v2",
				"collection": "myapp-products-v2",
				"index_version": "product-semantic-v2",
				"summary": {
					"passed": True,
					"gate_scope": "full",
					"release_gate_eligible": True,
					"threshold_failures": [],
				},
			}), encoding="utf-8")

			result = validate_vector_release(
				_settings(governance_embedding_gate_report_path=str(path)),
				{
					"release_code": "products-v2",
					"embedding_model": "erp-embedding-v2",
					"collection": "myapp-products-v2",
					"index_version": "product-semantic-v2",
				},
			)

		self.assertTrue(result["release_gate_eligible"])
		self.assertEqual(result["errors"], [])


class TestSyntheticProbe(TestCase):
	def test_two_rounds_require_exact_echo_and_stream_termination(self):
		from myapp_ai.tool_probe import probe

		for mode in ("ok", "missing_done", "wrong", "bad_id", "timeout"):
			with self.subTest(mode=mode):
				requests = []

				def handler(request):
					requests.append(request)
					if mode == "timeout":
						raise httpx.ReadTimeout("secret")
					payload = json.loads(request.content)
					if not payload["stream"]:
						return httpx.Response(200, json={"choices": [{
							"finish_reason": "tool_calls", "message": {
								"role": "assistant", "tool_calls": [{
									"id": "" if mode == "bad_id" else "id1", "type": "function",
									"function": {"name": "capability_probe", "arguments": '{"value":"ok"}'},
								}],
							},
						}]})
					tool = payload["messages"][-1]
					self.assertEqual(tool["tool_call_id"], "id1")
					content = "secret" if mode == "wrong" else tool["content"]
					event = {"choices": [{"delta": {"content": content}, "finish_reason": "stop"}]}
					body = f"data: {json.dumps(event)}\n\n"
					return httpx.Response(200, text=body if mode == "missing_done" else body + "data: [DONE]\n\n")

				report = probe(_settings(), "synthetic", httpx.MockTransport(handler))
				self.assertEqual(report["passed"], mode == "ok")
				self.assertEqual(len(requests), 1 if mode in ("bad_id", "timeout") else 2)
				self.assertNotIn("secret", str(report))

	def test_automatic_receivables_require_correct_scope_evidence_and_no_greeting_call(self):
		from myapp_ai.receivable_probe import probe_receivables

		for mode, expected in [
			("ok", 3), ("wrong_entity", 1), ("wrong_date", 1), ("extra", 1), ("duplicate", 1),
			("bad_id", 1), ("timeout", 1), ("wrong_amount", 2), ("missing_done", 2), ("greedy", 3),
			("extended", 5), ("wrong_color", 4), ("unexpected_vision_tool", 4), ("wrong_scope", 5), ("extra_document", 5),
		]:
			with self.subTest(mode=mode):
				requests = []

				def handler(request):
					body = json.loads(request.content)
					requests.append(body)
					self.assertEqual(body["tool_choice"], "auto")
					self.assertEqual(len(body["tools"]), 3)
					if mode == "timeout":
						raise httpx.ReadTimeout("secret")
					if body["stream"]:
						tool = body["messages"][-1]
						self.assertEqual(tool["tool_call_id"], "fixture-1")
						row = json.loads(tool["content"])["data"]["document_groups"][0]["receivable_summary"]["customers"][0]
						amount = row["balance"] if mode != "wrong_amount" else "0.00"
						content = f'{row["party"]}|{amount}|CNY'
						event = {"choices": [{"delta": {"content": content}, "finish_reason": "stop"}]}
						text = f"data: {json.dumps(event)}\n\n"
						return httpx.Response(200, text=text if mode == "missing_done" else text + "data: [DONE]\n\n")
					if len(requests) == 3 and mode != "greedy":
						self.assertEqual(len(body["messages"]), 2)
						return httpx.Response(200, json={"choices": [{"finish_reason": "stop",
							"message": {"role": "assistant", "content": "你好"}}]})
					if len(requests) == 4 and mode != "unexpected_vision_tool":
						image_url = body["messages"][0]["content"][1]["image_url"]["url"]
						color = next(name for name, url in VISION_PROBES if image_url == url)
						return httpx.Response(200, json={"choices": [{"finish_reason": "stop",
							"message": {"role": "assistant", "content": "secret" if mode == "wrong_color" else color}}]})
					args = {"entities": ["sales_order" if mode == "wrong_entity" else "sales_invoice"],
						"date_from": "2026-03-01", "date_to": "2026-03-31" if mode == "wrong_date" else "2026-03-17",
						"status": "paying", "sort": "latest", "min_amount": None, "limit": 20, "document_name": None}
					if len(requests) == 5:
						args.update(entities=["sales_order", "sales_invoice"], status="all", limit=3)
						if mode == "wrong_scope":
							args["min_amount"] = 10
						if mode == "extra_document":
							args["entities"].append("purchase_invoice")
					if mode == "extra":
						args["company"] = "secret"
					raw = json.dumps(args)
					if mode == "duplicate":
						raw = '{"limit":3,' + raw[1:]
					call = {"id": "" if mode == "bad_id" else "fixture-1", "type": "function",
						"function": {"name": "query_business_documents", "arguments": raw}}
					return httpx.Response(200, json={"choices": [{"finish_reason": "tool_calls",
						"message": {"role": "assistant", "tool_calls": [call]}}]})

				result = probe_receivables(_settings(), "synthetic", httpx.MockTransport(handler), extended=expected > 3)
				self.assertEqual(result["passed"], mode in ("ok", "extended"))
				if result["passed"]:
					self.assertLessEqual(result["first_content_ms"], result["stream_ms"])
					self.assertLessEqual(result["answer_ms"], result["elapsed_ms"])
					self.assertEqual("vision_ms" in result, mode == "extended")
					self.assertEqual("cross_documents_ms" in result, mode == "extended")
				self.assertEqual(len(requests), expected)
				self.assertEqual(result["requests"], expected)
				self.assertNotIn("secret", str(result))
				self.assertNotIn("模拟客户", str(result))
