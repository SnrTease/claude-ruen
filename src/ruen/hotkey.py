"""`ruen hotkey`: generate, start, inspect and remove the AutoHotkey v2 script."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .config import config_dir
from .errors import RuenError
from .providers import key_variable

DEFAULT_HOTKEY = "^!r"
WINGET_COMMAND = "winget install --id AutoHotkey.AutoHotkey --exact --source winget"

# v1 never used these two names, so finding one means v2.
_AHK_EXES = ("AutoHotkey64.exe", "AutoHotkey32.exe")

# Paths travel through the environment, so no PowerShell quoting is involved.
_PS_SHORTCUT = (
    "$ErrorActionPreference='Stop';"
    "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:RUEN_LNK);"
    "$s.TargetPath=$env:RUEN_AHK;"
    "$s.Arguments='\"'+$env:RUEN_SCRIPT+'\"';"
    "$s.Save()"
)


def integrations_dir() -> Path:
    packaged = Path(__file__).parent / "integrations"  # placed there by the wheel build
    return packaged if packaged.is_dir() else Path(__file__).parents[2] / "integrations"


def script_path() -> Path:
    return config_dir() / "ruen.ahk"


def shortcut_path() -> Path:
    # config_dir() is %APPDATA%\ruen
    return config_dir().parent / "Microsoft/Windows/Start Menu/Programs/Startup/ruen.lnk"


def find_autohotkey() -> Path | None:
    for name in _AHK_EXES:
        if found := shutil.which(name):
            return Path(found)
    for variable, subdir in (("ProgramFiles", "AutoHotkey/v2"), ("LOCALAPPDATA", "Programs/AutoHotkey/v2")):
        if root := os.environ.get(variable):
            for name in _AHK_EXES:
                if (path := Path(root, subdir, name)).is_file():
                    return path
    return None


def launch_command() -> str:
    """Full command for this exact installation (pipx, uv tool, venv or system).

    -P keeps the script's working directory off sys.path.
    """
    return f'"{sys.executable}" -P -m ruen'


def ahk_string(value: str) -> str:
    """Quote a value as an AutoHotkey v2 string literal."""
    if not value.strip() or not value.isprintable():
        raise RuenError("Hotkey and command must be non-empty, printable text.")
    return '"' + re.sub(r'([`";])', r"`\1", value) + '"'


def render_script(hotkey: str, command: str) -> str:
    text = (integrations_dir() / "windows" / "ruen.ahk").read_text(encoding="utf-8")
    for name, value in (("HOTKEY_KEYS", hotkey), ("RUEN_COMMAND", command)):
        line = f"{name} := {ahk_string(value)}"
        text, count = re.subn(rf"^{name} := .*$", lambda _: line, text, flags=re.MULTILINE)
        if count != 1:
            raise RuenError(f"Broken template: expected exactly one '{name}' setting.")
    return text


def validate_script(ahk: Path, script: Path) -> None:
    """Let AutoHotkey parse the script without running it."""
    try:
        done = subprocess.run(
            [ahk, "/ErrorStdOut=UTF-8", "/validate", script], capture_output=True, timeout=20
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuenError(f"Cannot run AutoHotkey: {type(exc).__name__}") from exc
    if done.returncode != 0:
        detail = " ".join((done.stderr + done.stdout).decode("utf-8", "replace").split())
        raise RuenError(f"AutoHotkey rejected {script}: {detail[:300]}")


def _script_windows() -> list[int]:
    """Handles of the hidden main windows of running copies of our script."""
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    prefix = f"{script_path()} - AutoHotkey".casefold()
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        title = ctypes.create_unicode_buffer(1024)
        user32.GetWindowTextW(wintypes.HWND(hwnd), title, len(title))
        if title.value.casefold().startswith(prefix):
            found.append(hwnd)
        return True

    user32.EnumWindows(visit, 0)
    return found


def is_running() -> bool:
    return bool(_script_windows())


def _wait_until(running: bool, seconds: float = 3.0) -> bool:
    deadline = time.monotonic() + seconds
    while is_running() != running:
        if time.monotonic() > deadline:
            return False
        time.sleep(0.1)
    return True


def _stop() -> bool:
    """Ask the script to exit; return False if it is still running."""
    import ctypes
    from ctypes import wintypes

    wm_close = 0x0010
    for hwnd in _script_windows():
        ctypes.WinDLL("user32").PostMessageW(wintypes.HWND(hwnd), wm_close, 0, 0)
    return _wait_until(running=False)


def _start(ahk: Path, script: Path) -> None:
    subprocess.Popen(
        [ahk, script],
        cwd=script.parent,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
    )
    if not _wait_until(running=True):
        raise RuenError(f"AutoHotkey did not start {script}. Open it by hand to see the error.")


def _create_shortcut(ahk: Path, script: Path) -> None:
    env = os.environ | {"RUEN_LNK": str(shortcut_path()), "RUEN_AHK": str(ahk), "RUEN_SCRIPT": str(script)}
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS_SHORTCUT],
            env=env,
            capture_output=True,
            timeout=30,
            check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):
        raise RuenError(f"Cannot create the autostart shortcut {shortcut_path()}.") from None


def _print_unix_guide() -> None:
    macos = sys.platform == "darwin"
    guide = integrations_dir() / ("macos" if macos else "linux") / "README.md"
    print("Automatic hotkey setup is available on Windows only.")
    if macos:
        print("On macOS, create a Shortcuts quick action that runs ruen on the selected text.")
    else:
        print("On Linux, bind the ready-made script to a key in your desktop environment:")
        print(f"  {guide.with_name('ruen-hotkey.sh')}")
    print(f"Step-by-step guide:\n  {guide}")


def setup(hotkey: str = DEFAULT_HOTKEY, autostart: bool = False, start: bool = True) -> int:
    if sys.platform != "win32":
        _print_unix_guide()
        return 0

    ahk = find_autohotkey()
    if ahk is None:
        print("AutoHotkey v2 was not found. Install it, then run this command again:", file=sys.stderr)
        print(f"  {WINGET_COMMAND}", file=sys.stderr)
        return 1

    script = script_path()
    content = render_script(hotkey, launch_command())
    try:
        script.parent.mkdir(parents=True, exist_ok=True)
        if script.exists() and script.read_text(encoding="utf-8", errors="replace") != content:
            backup = script.with_suffix(".ahk.bak")
            shutil.copyfile(script, backup)
            print(f"Previous script saved as {backup}")
        script.write_text(content, encoding="utf-8")
    except OSError as exc:
        raise RuenError(f"Cannot write {script}: {exc.strerror}") from exc
    validate_script(ahk, script)
    print(f"Script:    {script}")
    print(f"Hotkey:    {hotkey}")

    if autostart:
        _create_shortcut(ahk, script)
        print(f"Autostart: {shortcut_path()}")
    if start:
        _start(ahk, script)
        print("Running. Select text and press the hotkey.")
    else:
        print(f'Not started. To start it: & "{ahk}" "{script}"')
    if key_variable() is None:
        print("Warning: GEMINI_API_KEY is not set, so the hotkey will fail until it is.", file=sys.stderr)
    return 0


def status() -> int:
    if sys.platform != "win32":
        _print_unix_guide()
        return 0
    script = script_path()
    print(f"AutoHotkey v2: {find_autohotkey() or 'not found'}")
    print(f"Script:        {script if script.exists() else 'not generated'}")
    print(f"Running:       {'yes' if is_running() else 'no'}")
    print(f"Autostart:     {'yes' if shortcut_path().exists() else 'no'}")
    return 0


def remove() -> int:
    if sys.platform != "win32":
        print("Nothing to remove: ruen only generates hotkey files on Windows.")
        return 0
    if is_running():
        if not _stop():
            raise RuenError("The hotkey script is still running. Exit it from the tray icon and retry.")
        print("Stopped the running script.")
    removed = False
    for path in (shortcut_path(), script_path()):
        try:
            path.unlink()
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise RuenError(f"Cannot remove {path}: {exc.strerror}") from exc
        print(f"Removed {path}")
        removed = True
    if not removed:
        print("Nothing to remove.")
    return 0
