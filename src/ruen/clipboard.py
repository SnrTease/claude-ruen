"""Text clipboard through the tools each OS already ships."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

from .errors import RuenError

# Raw UTF-8 streams on both sides, so the console code page is never involved.
_PS_READ = (
    "$ErrorActionPreference='Stop';"
    "$b=[Text.Encoding]::UTF8.GetBytes([string](Get-Clipboard -Raw));"
    "$o=[Console]::OpenStandardOutput();$o.Write($b,0,$b.Length)"
)
_PS_WRITE = (
    "$ErrorActionPreference='Stop';"
    "$r=New-Object IO.StreamReader([Console]::OpenStandardInput(),[Text.Encoding]::UTF8);"
    "Set-Clipboard -Value $r.ReadToEnd()"
)


def _commands() -> tuple[str, list[str], list[str]] | None:
    """Return (tool name, read command, write command), or None if unavailable."""
    if sys.platform == "win32":
        if exe := shutil.which("powershell"):
            base = [exe, "-NoProfile", "-NonInteractive", "-Command"]
            return "powershell", [*base, _PS_READ], [*base, _PS_WRITE]
    elif sys.platform == "darwin":
        if shutil.which("pbcopy") and shutil.which("pbpaste"):
            return "pbcopy/pbpaste", ["pbpaste"], ["pbcopy"]
    else:
        if os.environ.get("WAYLAND_DISPLAY") and shutil.which("wl-copy") and shutil.which("wl-paste"):
            return "wl-clipboard", ["wl-paste", "--no-newline"], ["wl-copy"]
        if shutil.which("xclip"):
            base = ["xclip", "-selection", "clipboard"]
            return "xclip", [*base, "-out"], [*base, "-in"]
    return None


def tool_name() -> str | None:
    commands = _commands()
    return commands[0] if commands else None


def _run(write: bool, data: bytes | None = None) -> bytes:
    commands = _commands()
    if commands is None:
        hint = " Install wl-clipboard or xclip." if sys.platform.startswith("linux") else ""
        raise RuenError(f"No clipboard tool found.{hint}")
    name, read_command, write_command = commands
    # xclip and wl-copy stay in the background and would hold a captured pipe open.
    output = subprocess.DEVNULL if write else subprocess.PIPE
    env = os.environ | ({"LC_CTYPE": "UTF-8"} if sys.platform == "darwin" else {})
    try:
        done = subprocess.run(
            write_command if write else read_command,
            input=data,
            stdin=None if write else subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.DEVNULL,
            env=env,
            timeout=15,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        action = "write to" if write else "read text from"
        raise RuenError(f"Cannot {action} the clipboard with {name}.") from None
    return done.stdout or b""


def read_text() -> str:
    return _run(write=False).decode("utf-8", errors="replace")


def write_text(text: str) -> None:
    _run(write=True, data=text.encode("utf-8"))
