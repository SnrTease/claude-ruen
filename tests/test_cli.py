import io
import os
import subprocess
import sys
import unittest
from unittest import mock

from ruen import clipboard
from ruen.config import config_path, load_config, save_config
from ruen.errors import RuenError

from helpers import FAKE_KEY, RuenTestCase, fake_api

DRAFT = 'Исправь `main()` в src/app.py,\nкнопка "Сохранить" не работает'


class TranslateTest(RuenTestCase):
    def test_text_without_cyrillic_skips_the_api(self):
        del os.environ["GEMINI_API_KEY"]
        with fake_api("unused") as api:
            code, out, err = self.run_cli("Fix the", "bug in", 'the "Сохранить" button')
        self.assertEqual((code, out), (0, 'Fix the bug in the "Сохранить" button\n'))
        self.assertIn("unchanged", err)
        api.assert_not_called()

    def test_file_round_trip(self):
        source, target = self.tmp / "ввод.txt", self.tmp / "вывод.txt"
        text = '\r\nПривет «мир» и "кавычки"\r\n\r\n```py\r\nх = "ё"\r\n```\r\nконец — 🚀\r\n'
        source.write_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"))
        with fake_api(lambda draft: draft.replace("Привет", "Hello").replace("и", "and").replace("конец", "end")):
            code, out, _ = self.run_cli("--in-file", source, "--out-file", target)
        self.assertEqual((code, out), (0, ""))
        expected = '\r\nHello «мир» and "кавычки"\r\n\r\n```py\r\nх = "ё"\r\n```\r\nend — 🚀\r\n'
        self.assertEqual(target.read_bytes().decode("utf-8"), expected)

    def test_only_masked_text_is_sent(self):
        with fake_api("Fix __KEEP_0__ in __KEEP_1__: the __KEEP_2__ button does not work.") as api:
            code, out, _ = self.run_cli(DRAFT)
        self.assertEqual((code, out), (0, 'Fix `main()` in src/app.py: the "Сохранить" button does not work.\n'))
        body = api.call_args.args[0].data.decode("utf-8")
        for secret in ("main()", "src/app.py", "Сохранить"):
            self.assertNotIn(secret, body)

    def test_damaged_placeholder_fails_closed(self):
        source, target = self.tmp / "in.txt", self.tmp / "out.txt"
        source.write_text(DRAFT, encoding="utf-8")
        for reply in ("Fix __KEEP_0__ in __KEEP_1__.", "Fix __KEEP_0__ in __KEEP_1__, __KEEP 2__."):
            with self.subTest(reply), fake_api(reply):
                code, out, err = self.run_cli("--in-file", source, "--out-file", target)
                self.assertEqual((code, out), (1, ""))
                self.assertIn("__KEEP_2__", err)
                self.assertFalse(target.exists())
                self.assertEqual(source.read_text(encoding="utf-8"), DRAFT)

    def test_untranslated_reply_is_an_error(self):
        with fake_api(lambda draft: draft):
            code, out, err = self.run_cli(DRAFT)
        self.assertEqual((code, out), (1, ""))
        self.assertIn("did not translate", err)

    def test_required_tokens_are_listed(self):
        with fake_api("Fix __KEEP_0__ __KEEP_1__ __KEEP_2__") as api:
            self.run_cli(DRAFT)
        body = api.call_args.args[0].data.decode("utf-8")
        self.assertIn("Required tokens: __KEEP_0__ __KEEP_1__ __KEEP_2__", body)

    def test_failure_leaves_the_clipboard_alone(self):
        with (
            fake_api("no placeholders"),
            mock.patch.object(clipboard, "read_text", return_value=DRAFT),
            mock.patch.object(clipboard, "write_text") as write,
        ):
            code, _, _ = self.run_cli("--clip")
        self.assertEqual(code, 1)
        write.assert_not_called()

    def test_clip_and_copy(self):
        with (
            fake_api("Fix it"),
            mock.patch.object(clipboard, "read_text", return_value="Исправь это"),
            mock.patch.object(clipboard, "write_text") as write,
        ):
            self.assertEqual(self.run_cli("-c")[:2], (0, ""))
            self.assertEqual(self.run_cli("--copy", "Исправь это")[:2], (0, "Fix it\n"))
        self.assertEqual(write.call_args_list, [mock.call("Fix it")] * 2)

    def test_model_added_fence_is_removed(self):
        with fake_api("```text\nFix the bug\n```"):
            self.assertEqual(self.run_cli("Исправь баг")[1], "Fix the bug\n")

    def test_mode_selects_the_prompt(self):
        prompts = []
        for mode in ("compact", "literal"):
            with fake_api("Fix the bug") as api:
                self.run_cli("--mode", mode, "Исправь баг")
            prompts.append(api.call_args.args[0].data)
        self.assertNotEqual(*prompts)

    def test_dry_run(self):
        del os.environ["GEMINI_API_KEY"]
        with fake_api("unused") as api:
            code, out, _ = self.run_cli("--dry-run", "--model", "m1", DRAFT)
        api.assert_not_called()
        self.assertEqual(code, 0)
        self.assertIn("m1", out)
        self.assertIn("/chat/completions", out)
        self.assertIn("Исправь __KEEP_0__ в __KEEP_1__,\nкнопка __KEEP_2__ не", out)

    def test_stats_go_to_stderr(self):
        with fake_api("Fix"):
            _, out, err = self.run_cli("--stats", "Исправь это")
        self.assertEqual(out, "Fix\n")
        self.assertIn("11 -> 3 characters (-73%)", err)

    def test_bad_input(self):
        bad = self.tmp / "cp1251.txt"
        bad.write_bytes("Привет".encode("cp1251"))
        self.assertIn("not valid UTF-8", self.run_cli("--in-file", bad)[2])
        self.assertEqual(self.run_cli("--in-file", self.tmp / "missing.txt")[0], 1)
        self.assertIn("empty", self.run_cli("  ")[2])

    def test_stdin_and_stdout_are_utf8_bytes(self):
        text = 'Only "Сохранить"\r\nstays'
        done = subprocess.run(
            [sys.executable, "-m", "ruen"],
            input=text.encode("utf-8"),
            capture_output=True,
            env=os.environ | {"PYTHONIOENCODING": "cp1251"},
        )
        self.assertEqual(done.stdout.decode("utf-8"), text + "\n")


class ConfigTest(RuenTestCase):
    def test_round_trip(self):
        self.assertEqual(load_config(), {})
        config = {"mode": "literal", "model": 'quote " slash \\ ё', "reasoning_effort": "low"}
        save_config(config | {"api_key": FAKE_KEY})
        self.assertEqual(load_config(), config)
        self.assertNotIn(FAKE_KEY, config_path().read_text(encoding="utf-8"))

    def test_invalid_config_is_reported(self):
        config_path().parent.mkdir()
        for content in ("mode = ", 'mode = "fast"', "model = 5"):
            with self.subTest(content):
                config_path().write_text(content, encoding="utf-8")
                with self.assertRaises(RuenError):
                    load_config()

    def test_init_saves_the_mode_and_keeps_other_settings(self):
        save_config({"model": "m1"})
        with mock.patch("sys.stdin", io.StringIO("nope\nliteral\n")):
            code, out, err = self.run_cli("init")
        self.assertEqual(code, 0)
        self.assertEqual(load_config(), {"mode": "literal", "model": "m1"})
        self.assertIn("free tier", out)
        self.assertNotIn(FAKE_KEY, out + err)

    def test_doctor_never_prints_secrets(self):
        config_path().parent.mkdir()
        config_path().write_text('mode = "literal"\napi_key = "pasted-secret"\n', encoding="utf-8")
        with fake_api("OK"):
            code, out, err = self.run_cli("doctor", "--ping")
        self.assertEqual(code, 0)
        self.assertRegex(out, r"GEMINI_API_KEY: +set")
        self.assertIn("mode = 'literal'", out)
        self.assertIn("Ping:           OK", out)
        self.assertNotIn(FAKE_KEY, out + err)
        self.assertNotIn("pasted-secret", out + err)

    def test_doctor_fails_without_a_key(self):
        del os.environ["GEMINI_API_KEY"]
        self.assertEqual(self.run_cli("doctor")[0], 1)


if __name__ == "__main__":
    unittest.main()
