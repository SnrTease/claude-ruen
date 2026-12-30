import sys
import unittest
from pathlib import Path
from unittest import mock

from ruen import hotkey
from ruen.errors import RuenError

from helpers import FAKE_KEY, RuenTestCase

windows_only = unittest.skipUnless(sys.platform == "win32", "Windows only")


class ScriptTest(RuenTestCase):
    def test_paths_with_spaces_are_escaped(self):
        exe = r"C:\Users\Иван Петров\pipx\venvs\ruen\Scripts\python.exe"
        with mock.patch.object(sys, "executable", exe):
            script = hotkey.render_script("#+t", hotkey.launch_command())
        lines = script.splitlines()
        self.assertIn('HOTKEY_KEYS := "#+t"', lines)
        self.assertIn(f'RUEN_COMMAND := "`"{exe}`" -P -m ruen"', lines)

    def test_ahk_string(self):
        self.assertEqual(hotkey.ahk_string('a`b "c" ;d'), '"a``b `"c`" `;d"')
        for bad in ("", "  ", "a\nMsgBox 1"):
            with self.subTest(bad), self.assertRaises(RuenError):
                hotkey.ahk_string(bad)

    def test_template_only_changes_in_two_lines(self):
        template = (hotkey.integrations_dir() / "windows" / "ruen.ahk").read_text(encoding="utf-8")
        script = hotkey.render_script("^!t", "cmd")
        changed = [a for a, b in zip(template.splitlines(), script.splitlines(), strict=True) if a != b]
        self.assertEqual([line.split(" ")[0] for line in changed], ["HOTKEY_KEYS", "RUEN_COMMAND"])
        self.assertNotIn('"^a"', script.lower())

    def test_integration_files_are_available(self):
        for name in ("macos/README.md", "linux/README.md", "linux/ruen-hotkey.sh"):
            self.assertTrue((hotkey.integrations_dir() / name).is_file(), name)


class CommandTest(RuenTestCase):
    def test_other_systems_get_a_guide(self):
        for platform, expected in (("darwin", "Shortcuts"), ("linux", "ruen-hotkey.sh")):
            with self.subTest(platform), mock.patch.object(sys, "platform", platform):
                code, out, _ = self.run_cli("hotkey", "setup")
                self.assertEqual(code, 0)
                self.assertIn(expected, out)
                self.assertEqual(self.run_cli("hotkey", "status")[0], 0)
                self.assertEqual(self.run_cli("hotkey", "remove")[0], 0)

    @windows_only
    def test_setup_without_autohotkey(self):
        with mock.patch.object(hotkey, "find_autohotkey", return_value=None):
            code, _, err = self.run_cli("hotkey", "setup")
        self.assertEqual(code, 1)
        self.assertIn(hotkey.WINGET_COMMAND, err)
        self.assertFalse(hotkey.script_path().exists())

    @windows_only
    def test_setup_and_remove(self):
        with (
            mock.patch.object(hotkey, "find_autohotkey", return_value=Path("ahk.exe")),
            mock.patch.object(hotkey, "validate_script"),
            mock.patch.object(hotkey, "_start") as start,
            mock.patch.object(hotkey, "_create_shortcut") as shortcut,
        ):
            code, out, err = self.run_cli("hotkey", "setup", "--no-start", "--hotkey", "^!t")
            start.assert_not_called()
            shortcut.assert_not_called()
            self.assertEqual(code, 0)
            script = hotkey.script_path().read_text(encoding="utf-8")
            self.assertIn('HOTKEY_KEYS := "^!t"', script)
            self.assertNotIn(FAKE_KEY, script + out + err)

            self.assertEqual(self.run_cli("hotkey", "setup", "--autostart")[0], 0)
            start.assert_called_once()
            shortcut.assert_called_once()
        self.assertTrue(hotkey.script_path().with_suffix(".ahk.bak").exists())

        self.assertEqual(self.run_cli("hotkey", "remove")[0], 0)
        self.assertFalse(hotkey.script_path().exists())

    @windows_only
    def test_finds_autohotkey_in_known_folders(self):
        exe = self.tmp / "Programs/AutoHotkey/v2/AutoHotkey64.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()
        env = {"PATH": "", "ProgramFiles": str(self.tmp / "none"), "LOCALAPPDATA": str(self.tmp)}
        with mock.patch.dict("os.environ", env):
            self.assertEqual(hotkey.find_autohotkey(), exe)


if __name__ == "__main__":
    unittest.main()
