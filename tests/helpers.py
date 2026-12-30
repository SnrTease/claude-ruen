"""Shared fixtures: an isolated environment and a fake HTTP layer."""

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ruen import providers
from ruen.cli import main

FAKE_KEY = "test-key-DO-NOT-LEAK"


class RuenTestCase(unittest.TestCase):
    """Runs every test with its own config directory and a fake API key."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("RUEN_", "GEMINI_"))}
        env |= {"APPDATA": tmp.name, "XDG_CONFIG_HOME": tmp.name, "GEMINI_API_KEY": FAKE_KEY}
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_cli(self, *argv):
        """Return (exit code, stdout, stderr)."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main([str(arg) for arg in argv])
        return code, out.getvalue(), err.getvalue()


def draft_in(request):
    """The masked draft carried by a request."""
    user = json.loads(request.data)["messages"][1]["content"]
    return user.removeprefix("<draft>\n").partition("\n</draft>")[0]


def fake_api(reply=None, finish="stop", error=None):
    """Patch the HTTP layer. `reply` is a string or a function of the masked draft."""

    def open_(request, timeout=None):
        if error is not None:
            raise error
        content = reply(draft_in(request)) if callable(reply) else reply
        choice = {"message": {"content": content}, "finish_reason": finish}
        return io.BytesIO(json.dumps({"choices": [choice]}).encode("utf-8"))

    return mock.patch.object(providers._opener, "open", side_effect=open_)
