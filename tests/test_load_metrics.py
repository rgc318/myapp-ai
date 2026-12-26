import json
import sys
from pathlib import Path
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

import httpx

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]), *sys.path]):
	from scripts.ai_load_test import _stream_chat, _summary


class StreamMetrics(IsolatedAsyncioTestCase):
	async def sample(self, *events):
		body = "".join(f"data: {json.dumps(event)}\n\n" for event in events)
		transport = httpx.MockTransport(lambda request: httpx.Response(200, text=body))
		async with httpx.AsyncClient(base_url="http://test", transport=transport) as client:
			return await _stream_chat(client)

	async def test_separate_started_and_first_visible_output(self):
		start, blank, text, end = (
			{"type": "started"}, {"type": "message_delta", "delta": " "},
			{"type": "message_delta", "delta": "synthetic"}, {"type": "completed"},
		)
		with patch("scripts.ai_load_test.time") as clock:
			clock.perf_counter.side_effect = [0, 1, 2, 3, 4, 5]
			ok = await self.sample(start, blank, text, end)
		self.assertTrue(ok.ok)
		self.assertEqual((ok.stream_started_ms, ok.first_token_ms, ok.stream_completed_ms), (1000, 3000, 4000))
		for events, code in [
			([start, blank, end], "SSE_EMPTY"), ([start, text], "SSE_INCOMPLETE"),
			([start, text, end, end], "SSE_AFTER_COMPLETION"),
			([start, text, {"type": "error", "code": "DENIED"}, end], "DENIED"),
			([start, start], "SSE_INVALID_SEQUENCE"), ([None], "SSE_INVALID_EVENT"),
		]:
			with self.subTest(code=code):
				sample = await self.sample(*events)
				self.assertFalse(sample.ok)
				self.assertEqual(sample.error_code, code)
				report = _summary([sample, ok], 5)
				self.assertEqual(report["first_token_samples"], 1)
				self.assertEqual(report["first_token_ms"]["p95"], 3000)
				self.assertEqual(report["error_rate"], 0.5)
				self.assertNotIn("synthetic", json.dumps(report))
