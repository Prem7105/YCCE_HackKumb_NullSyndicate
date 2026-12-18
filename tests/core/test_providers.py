import json
import unittest
from unittest.mock import patch

import httpx

from app import StreamingChat, configured_chat, extract_clause


class ProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_gemini_uses_its_own_credentials_and_reports_usage(self):
        def request_handler(request):
            self.assertEqual(request.headers["x-goog-api-key"], "gemini-test")
            self.assertNotIn("api-subscription-key", request.headers)
            self.assertIn(":streamGenerateContent", str(request.url))
            self.assertIn("systemInstruction", json.loads(request.content))
            chunks = [
                {"candidates": [{"content": {"parts": [{"text": "Magnetic flux."}]}}]},
                {"usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 3, "totalTokenCount": 15}},
            ]
            text = "".join(f"data: {json.dumps(chunk)}\n\n" for chunk in chunks)
            return httpx.Response(200, text=text)

        with patch.dict("os.environ", {"CHAT_PROVIDER": "gemini", "GEMINI_API_KEY": "gemini-test"}):
            config = configured_chat()
        async with httpx.AsyncClient(transport=httpx.MockTransport(request_handler)) as http:
            provider = StreamingChat(http, {"Api-Subscription-Key": "sarvam-test"}, config)
            messages = [{"role": "system", "content": "Short answers"}, {"role": "user", "content": "Flux?"}]
            parts = [item async for item in provider.stream_response(messages, 160)]
        self.assertEqual(parts, ["Magnetic flux."])
        self.assertEqual(provider.get_usage(), {"input_tokens": 12, "output_tokens": 3, "total_tokens": 15})

    def test_usage_metadata_preserves_counts_across_partial_chunks(self):
        provider = StreamingChat(None, {}, ("gemini", "test", "test-only", None))
        provider.read_delta({"usageMetadata": {"promptTokenCount": 18, "totalTokenCount": 20}})
        provider.read_delta({"usageMetadata": {"candidatesTokenCount": 4, "totalTokenCount": 22}})
        self.assertEqual(provider.get_usage(), {"input_tokens": 18, "output_tokens": 4, "total_tokens": 22})

    def test_decimal_clause_buffer(self):
        self.assertEqual(extract_clause("It is 2."), (None, "It is 2."))
        self.assertEqual(extract_clause("It is 2.5 volts. Next"), ("It is 2.5 volts.", "Next"))
        self.assertEqual(extract_clause("मूल्य पाच आहे। पुढे"), ("मूल्य पाच आहे।", "पुढे"))
