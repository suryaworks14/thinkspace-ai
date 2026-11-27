import os
import unittest
from unittest.mock import patch

import app


class GroqProviderTests(unittest.TestCase):
    @patch.dict(os.environ, {"GROQ_API_KEY": ""})
    def test_status_reports_missing_key(self):
        response = app.app.test_client().get("/api/status")

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json["configured"])
        self.assertTrue(response.json["api_key_required"])
        self.assertEqual(response.json["model"], app.MODEL)

    @patch.dict(os.environ, {"GROQ_API_KEY": ""})
    @patch("app.requests.post")
    def test_missing_api_key_returns_configuration_error(self, post):
        with self.assertRaises(app.AIConfigurationError):
            app._complete([{"role": "user", "content": "Hello"}], max_tokens=20)

        post.assert_not_called()

    @patch.dict(os.environ, {"GROQ_API_KEY": "test-key"})
    @patch("app.requests.post")
    def test_complete_uses_fast_groq_request_with_server_key(self, post):
        response = post.return_value
        response.status_code = 200
        response.json.return_value = {
            "choices": [{"message": {"content": '{"ok": true}'}}],
        }

        content = app._complete(
            [
                {"role": "system", "content": "Return JSON."},
                {"role": "user", "content": "Answer this."},
            ],
            max_tokens=20,
            json_mode=True,
        )

        self.assertEqual(content, '{"ok": true}')
        args, kwargs = post.call_args
        self.assertEqual(args[0], app.AI_URL)
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test-key")
        self.assertNotIn("test-key", args[0])
        self.assertEqual(kwargs["timeout"], app.AI_TIMEOUT)
        self.assertEqual(kwargs["json"]["model"], "openai/gpt-oss-20b")
        self.assertEqual(kwargs["json"]["max_completion_tokens"], 20)
        self.assertEqual(kwargs["json"]["reasoning_effort"], "low")
        self.assertEqual(
            kwargs["json"]["response_format"],
            {"type": "json_object"},
        )


if __name__ == "__main__":
    unittest.main()
