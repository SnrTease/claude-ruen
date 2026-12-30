"""Command-line interface."""

from __future__ import annotations

import argparse
import os
import platform
import sys
import time
from pathlib import Path

from . import __version__, clipboard, hotkey
from .config import KNOWN_KEYS, config_path, load_config, read_raw, save_config
from .core import prepare, translate
from .errors import RuenError
from .prompts import DEFAULT_MODE, MODES
from .providers import KEY_VARIABLES, get_provider, key_variable

PRIVACY_NOTICE = """\
Privacy: on the free tier of the Gemini API, Google may use what you send to
improve its products, and people may review it. Do not send secrets, personal
data or closed-source code. Masked fragments (code, paths, URLs, quoted strings)
stay on this machine; all other text is sent."""

_EPILOG = """\
commands:
  ruen init                  choose defaults and save the config
  ruen doctor [--ping]       check the setup (--ping makes one API call)
  ruen hotkey setup|status|remove

With no TEXT, --in-file or --clip, the draft is read from stdin."""


def _note(message: str) -> None:
    print(f"ruen: {message}", file=sys.stderr)


def _main_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ruen",
        description="Turn a raw Russian draft into a concise English prompt.",
        epilog=_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument("text", nargs="*", default=[], metavar="TEXT", help="draft to translate")
    source.add_argument("-c", "--clip", action="store_true", help="read the clipboard and write the result back")
    source.add_argument("--in-file", type=Path, metavar="PATH", help="read the draft from a UTF-8 file")
    parser.add_argument("--out-file", type=Path, metavar="PATH", help="write the result to a UTF-8 file, not stdout")
    parser.add_argument("--copy", action="store_true", help="also copy the result to the clipboard")
    parser.add_argument("--mode", choices=list(MODES), help=f"default: {DEFAULT_MODE}")
    parser.add_argument("--model", help="model id")
    parser.add_argument("--no-mask-quotes", action="store_true", help="translate text inside quotes too")
    parser.add_argument("--dry-run", action="store_true", help="show what would be sent, without an API call")
    parser.add_argument("--stats", action="store_true", help="print the character count difference to stderr")
    parser.add_argument("--version", action="version", version=f"ruen {__version__}")
    return parser


def _decode(data: bytes, origin: str) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise RuenError(f"{origin} is not valid UTF-8.") from None


def _read_source(args: argparse.Namespace) -> str:
    if args.text:
        text = " ".join(args.text)
    elif args.clip:
        text = clipboard.read_text()
    elif args.in_file:
        try:
            text = _decode(args.in_file.read_bytes(), str(args.in_file))
        except OSError as exc:
            raise RuenError(f"Cannot read {args.in_file}: {exc.strerror}") from exc
    elif sys.stdin is None or sys.stdin.isatty():
        raise RuenError("No input. Pass text, --in-file or --clip, or pipe a draft in. See ruen --help.")
    else:
        text = _decode(sys.stdin.buffer.read(), "stdin")
    if not text.strip():
        raise RuenError("The input is empty.")
    return text


def _translate_command(argv: list[str]) -> int:
    args = _main_parser().parse_args(argv)
    config = load_config()
    mode = args.mode or config.get("mode", DEFAULT_MODE)
    provider = get_provider(config, args.model)
    draft = prepare(_read_source(args), mask_quotes=not args.no_mask_quotes)

    if args.dry_run:
        print(f"endpoint: {provider.endpoint}")
        print(f"model:    {provider.model}")
        print(f"mode:     {mode}")
        print(f"API call: {'yes' if draft.needs_translation else 'no (no Cyrillic text to translate)'}")
        print(f"masked:   {len(draft.masked.kept)} fragment(s)")
        print(f"--- masked text ---\n{draft.masked.text}")
        return 0

    result = translate(draft, provider, mode)
    if not draft.needs_translation:
        _note("no Cyrillic text to translate; input returned unchanged")

    if args.out_file:
        try:
            args.out_file.write_bytes(result.encode("utf-8"))
        except OSError as exc:
            raise RuenError(f"Cannot write {args.out_file}: {exc.strerror}") from exc
    elif not args.clip:
        sys.stdout.write(result if result.endswith("\n") else result + "\n")
    if args.clip or args.copy:
        clipboard.write_text(result)
        _note("result copied to the clipboard")
    if args.stats:
        before, after = len(draft.source), len(result)
        _note(f"{before} -> {after} characters ({(after - before) / before:+.0%})")
    return 0


def _init_command(argv: list[str]) -> int:
    argparse.ArgumentParser(prog="ruen init", description="Choose defaults and save the config.").parse_args(argv)
    if name := key_variable():
        print(f"API key: found in {name}.")
    else:
        print("API key: not found. Create one at https://aistudio.google.com/apikey, then run:")
        if sys.platform == "win32":
            print('  setx GEMINI_API_KEY "your-key"      (then open a new terminal)')
        else:
            print('  export GEMINI_API_KEY="your-key"    (add it to your shell profile)')
    print(f"\n{PRIVACY_NOTICE}\n")

    config = load_config()
    current = config.get("mode", DEFAULT_MODE)
    print("compact: rewrite the draft as a short, unambiguous prompt")
    print("literal: translate it faithfully, without rewriting")
    while True:
        try:
            answer = input(f"Default mode [{current}]: ").strip().lower() or current
        except EOFError:
            print()
            raise RuenError("No answer given; the config was not saved.") from None
        if answer in MODES:
            break
        print(f"Please type one of: {', '.join(MODES)}")
    print(f"Saved {save_config(config | {'mode': answer})}")
    return 0


def _doctor_command(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="ruen doctor", description="Check the ruen setup.")
    parser.add_argument("--ping", action="store_true", help="make one small live API call")
    args = parser.parse_args(argv)

    print(f"ruen:           {__version__}")
    print(f"Python:         {platform.python_version()} ({sys.executable})")
    path = config_path()
    print(f"Config:         {path}{'' if path.exists() else ' (not created; defaults apply)'}")
    # Unknown keys are listed by name only: someone may have pasted a secret there.
    for key, value in read_raw().items():
        print(f"  {key} = {value!r}" if key in KNOWN_KEYS else f"  {key}: unknown key, ignored")
    for name in KEY_VARIABLES:
        print(f"{name + ':':<16}{'set' if os.environ.get(name, '').strip() else 'not set'}")
    print(f"Clipboard:      {clipboard.tool_name() or 'no tool found'}")
    if sys.platform == "win32":
        print(f"AutoHotkey v2:  {hotkey.find_autohotkey() or 'not found'}")
        print(f"Hotkey script:  {'running' if hotkey.is_running() else 'not running'}")

    provider = get_provider(load_config())
    print(f"Endpoint:       {provider.endpoint}")
    print(f"Model:          {provider.model}")
    if args.ping:
        started = time.monotonic()
        provider.complete("Reply with the single word OK.", "ping")
        print(f"Ping:           OK ({time.monotonic() - started:.1f} s)")
    return 0 if key_variable() else 1


def _hotkey_command(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="ruen hotkey", description="Manage the global hotkey.")
    commands = parser.add_subparsers(dest="command", required=True)
    setup = commands.add_parser("setup", help="generate and start the hotkey script")
    setup.add_argument("--hotkey", default=hotkey.DEFAULT_HOTKEY, help="AutoHotkey v2 syntax, default: %(default)s")
    setup.add_argument("--autostart", action="store_true", help="also start the script when you log in")
    setup.add_argument("--no-start", action="store_true", help="only generate the script")
    commands.add_parser("status", help="show whether the hotkey is installed and running")
    commands.add_parser("remove", help="stop the script and delete it with its autostart shortcut")
    args = parser.parse_args(argv)
    if args.command == "setup":
        return hotkey.setup(args.hotkey, autostart=args.autostart, start=not args.no_start)
    return hotkey.status() if args.command == "status" else hotkey.remove()


_COMMANDS = {"init": _init_command, "doctor": _doctor_command, "hotkey": _hotkey_command}


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            # UTF-8 whatever the code page; newline="" keeps CRLF in results intact.
            stream.reconfigure(encoding="utf-8", newline="")
    command = _COMMANDS.get(argv[0]) if argv else None
    try:
        return command(argv[1:]) if command else _translate_command(argv)
    except RuenError as exc:
        _note(str(exc))
        return 1
    except KeyboardInterrupt:
        return 130
