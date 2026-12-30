"""Translation backends.

A backend is any object matching `Provider`. To add a local one (Ollama, an
offline translator), implement `complete` and return it from `get_provider`.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlsplit

from . import __version__
from .errors import RuenError

DEFAULT_API_BASE = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
KEY_VARIABLES = ("RUEN_API_KEY", "GEMINI_API_KEY")  # first one set wins
TIMEOUT_SECONDS = 60


class Provider(Protocol):
    model: str
    endpoint: str

    def complete(self, system: str, user: str) -> str:
        """Return the model's text reply or raise RuenError."""
        ...


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """urllib would forward the Authorization header to the redirect target."""

    def redirect_request(self, *args, **kwargs):
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def key_variable() -> str | None:
    """Name (never the value) of the environment variable that supplies the key."""
    return next((name for name in KEY_VARIABLES if os.environ.get(name, "").strip()), None)


def _api_key() -> str:
    name = key_variable()
    if name is None:
        raise RuenError(
            "GEMINI_API_KEY is not set. Create a key at https://aistudio.google.com/apikey "
            "and export it as an environment variable."
        )
    key = os.environ[name].strip()
    # http.client would echo a malformed header value, key included, in its exception.
    if not key.isascii() or not key.isprintable() or " " in key:
        raise RuenError(f"{name} contains invalid characters. Copy the key again.")
    return key


def _endpoint(base: str) -> str:
    parts = urlsplit(base)
    local = parts.hostname in ("localhost", "127.0.0.1", "::1")
    if not parts.hostname or not (parts.scheme == "https" or (parts.scheme == "http" and local)):
        raise RuenError("RUEN_API_BASE must be an https:// URL (http:// only for localhost).")
    if parts.query or parts.username or parts.password:
        raise RuenError("RUEN_API_BASE must not contain credentials or a query string.")
    base = base.rstrip("/")
    return base if base.endswith("/chat/completions") else base + "/chat/completions"


@dataclass(frozen=True)
class GeminiProvider:
    """Gemini through its OpenAI-compatible chat completions endpoint."""

    model: str = DEFAULT_MODEL
    endpoint: str = DEFAULT_API_BASE
    reasoning_effort: str | None = None

    def build_request(self, system: str, user: str) -> urllib.request.Request:
        # Sampling and penalty parameters are left out on purpose: the default
        # model ignores the former and rejects the latter.
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        if self.reasoning_effort:
            payload["reasoning_effort"] = self.reasoning_effort
        return urllib.request.Request(
            self.endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {_api_key()}",
                "Content-Type": "application/json",
                "User-Agent": f"ruen/{__version__}",
            },
            method="POST",
        )

    def complete(self, system: str, user: str) -> str:
        request = self.build_request(system, user)
        try:
            with _opener.open(request, timeout=TIMEOUT_SECONDS) as response:
                body = response.read()
        except urllib.error.HTTPError as exc:
            with exc:
                raise RuenError(self._explain(exc.code, _error_detail(exc))) from None
        except (OSError, ValueError) as exc:  # URLError and TimeoutError are OSErrors
            reason = getattr(exc, "reason", exc)
            if isinstance(reason, TimeoutError):
                raise RuenError(
                    f"The API did not respond within {TIMEOUT_SECONDS} s. "
                    "Check your network or proxy and try again."
                ) from None
            raise RuenError(f"Cannot reach the API: {_one_line(str(reason))}") from None
        return _reply_text(body)

    def _explain(self, status: int, detail: str) -> str:
        lowered = detail.lower()
        if status in (401, 403) or (status == 400 and "api key" in lowered):
            hint = "The API rejected the key or its permissions. Check GEMINI_API_KEY (or RUEN_API_KEY)."
        elif status == 400 and "location" in lowered:
            hint = "The Gemini API is not available in your region."
        elif status == 400:
            hint = f"Bad request. Check the model ('{self.model}') and reasoning_effort settings."
        elif status == 404:
            hint = f"Model '{self.model}' or the endpoint was not found. Check --model and RUEN_API_BASE."
        elif status == 429:
            hint = "Rate limit or quota exceeded. Wait and retry, or check your quota in AI Studio."
        elif status >= 500:
            hint = "The API is temporarily unavailable. Try again later."
        else:
            hint = "Unexpected response. Check RUEN_API_BASE."
        return f"{hint} [HTTP {status}{': ' + detail if detail else ''}]"


def _one_line(text: str, limit: int = 300) -> str:
    text = " ".join(text.split())
    for name in KEY_VARIABLES:
        if key := os.environ.get(name, "").strip():
            text = text.replace(key, "***")
    return text if len(text) <= limit else text[:limit] + "..."


def _error_detail(exc: urllib.error.HTTPError) -> str:
    """Pull error.message out of the body; Gemini sometimes wraps it in a list."""
    try:
        data = json.loads(exc.read())
        if isinstance(data, list):
            data = data[0]
        return _one_line(str(data["error"]["message"]))
    except (OSError, ValueError, LookupError, TypeError):
        return ""


def _reply_text(body: bytes) -> str:
    try:
        choice = json.loads(body)["choices"][0]
        content = choice["message"].get("content")
    except (ValueError, LookupError, TypeError, AttributeError):
        raise RuenError("The API returned an unexpected response.") from None
    finish = choice.get("finish_reason")
    if finish not in (None, "stop"):
        raise RuenError(f"The model stopped early ({finish}); the incomplete result was discarded.")
    if not isinstance(content, str) or not content.strip():
        raise RuenError("The model returned an empty result; your text is unchanged.")
    return content


def get_provider(config: dict[str, str], model: str | None = None) -> Provider:
    """Resolve settings: command line, then environment, then config, then default."""
    env = os.environ.get
    return GeminiProvider(
        model=model or env("RUEN_MODEL") or config.get("model") or DEFAULT_MODEL,
        endpoint=_endpoint(env("RUEN_API_BASE") or DEFAULT_API_BASE),
        reasoning_effort=env("RUEN_REASONING_EFFORT") or config.get("reasoning_effort"),
    )
