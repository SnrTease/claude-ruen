import io
import json
import os
import unittest
import urllib.error
from email.message import Message

from ruen.config import save_config
from ruen.errors import RuenError
from ruen.providers import DEFAULT_API_BASE, DEFAULT_MODEL, GeminiProvider, _NoRedirect, get_provider

from helpers import FAKE_KEY, RuenTestCase, fake_api


def http_error(status, message="", wrap=False):
    body = {"error": {"message": message}}
    data = json.dumps([body] if wrap else body).encode()
    return urllib.error.HTTPError(DEFAULT_API_BASE, status, "", Message(), io.BytesIO(data))


class RequestTest(RuenTestCase):
    def test_payload_and_headers(self):
        request = GeminiProvider().build_request("system", "привет")
        self.assertEqual(request.full_url, DEFAULT_API_BASE)
        self.assertEqual(request.method, "POST")
        self.assertEqual(request.get_header("Authorization"), f"Bearer {FAKE_KEY}")
        # The exact key set: no sampling, penalty or reasoning parameters.
        payload = json.loads(request.data)
        self.assertEqual(payload.keys(), {"model", "messages"})
        self.assertEqual(payload["model"], DEFAULT_MODEL)
        self.assertEqual(payload["messages"][1], {"role": "user", "content": "привет"})

    def test_settings_precedence(self):
        save_config({"model": "from-config", "reasoning_effort": "low"})
        config = {"model": "from-config", "reasoning_effort": "low"}
        self.assertEqual(get_provider(config).model, "from-config")
        os.environ |= {"RUEN_MODEL": "from-env", "RUEN_REASONING_EFFORT": "high", "RUEN_API_KEY": "other"}
        provider = get_provider(config)
        self.assertEqual(provider.model, "from-env")
        self.assertEqual(get_provider(config, "from-flag").model, "from-flag")
        request = provider.build_request("s", "u")
        self.assertEqual(json.loads(request.data)["reasoning_effort"], "high")
        self.assertEqual(request.get_header("Authorization"), "Bearer other")

    def test_api_base(self):
        for base, expected in (
            ("https://proxy.example/v1/", "https://proxy.example/v1/chat/completions"),
            ("http://localhost:11434/v1", "http://localhost:11434/v1/chat/completions"),
            (DEFAULT_API_BASE, DEFAULT_API_BASE),
        ):
            os.environ["RUEN_API_BASE"] = base
            self.assertEqual(get_provider({}).endpoint, expected)
        for base in ("http://example.com/v1", "example.com", "https://u:p@example.com", "https://e.com?key=1"):
            os.environ["RUEN_API_BASE"] = base
            with self.subTest(base), self.assertRaises(RuenError):
                get_provider({})

    def test_malformed_key_is_not_echoed(self):
        os.environ["GEMINI_API_KEY"] = "abc\ndef"
        with self.assertRaises(RuenError) as caught:
            GeminiProvider().build_request("s", "u")
        self.assertNotIn("abc", str(caught.exception))

    def test_redirects_are_not_followed(self):
        self.assertIsNone(_NoRedirect().redirect_request(None, None, 302, "", {}, "https://evil.example"))


class ErrorTest(RuenTestCase):
    def assertFails(self, expected, **api):
        with fake_api(**api):
            code, out, err = self.run_cli("Исправь баг")
        self.assertEqual((code, out), (1, ""))
        self.assertIn(expected, err)
        self.assertEqual(err.count("\n"), 1, "errors must fit on one line")
        self.assertNotIn(FAKE_KEY, err)

    def test_http_errors(self):
        for error, expected in (
            (http_error(401, f"bad key {FAKE_KEY}"), "rejected the key"),
            (http_error(403), "rejected the key"),
            (http_error(400, "API key not valid.", wrap=True), "rejected the key"),
            (http_error(400, "User location is not supported"), "region"),
            (http_error(400, "Unknown\nfield"), "Bad request"),
            (http_error(404), "not found"),
            (http_error(429, "Quota"), "Rate limit"),
            (http_error(503), "temporarily unavailable"),
            (http_error(302), "RUEN_API_BASE"),
        ):
            with self.subTest(expected, status=error.code):
                self.assertFails(expected, error=error)

    def test_network_errors(self):
        self.assertFails("did not respond", error=TimeoutError())
        self.assertFails("did not respond", error=urllib.error.URLError(TimeoutError()))
        self.assertFails("Cannot reach", error=urllib.error.URLError("no such host"))

    def test_unusable_replies(self):
        self.assertFails("stopped early (length)", reply="Fix", finish="length")
        self.assertFails("empty", reply="  ")
        self.assertFails("empty", reply=None)

    def test_missing_key(self):
        del os.environ["GEMINI_API_KEY"]
        self.assertFails("GEMINI_API_KEY is not set", reply="unused")


if __name__ == "__main__":
    unittest.main()
