"""Deterministic masking of code, paths, URLs, flags and quoted strings.

Everything matched here is swapped for a ``__KEEP_n__`` placeholder before the
text leaves the machine and is put back, byte for byte, afterwards.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .errors import RuenError

PLACEHOLDER = re.compile(r"__KEEP_\d+__")
_LEFTOVER = re.compile(r"KEEP_?\d+", re.IGNORECASE)

_SEGMENT = r"[\w.@+*~%$\[\]-]"  # one character inside a path segment
_LINE_REF = r"(?::\d+(?::\d+)?)?"  # optional :line or :line:column

# Order matters: at any position the first alternative that matches wins.
_CODE = [
    # Fenced block; an unterminated fence runs to the end of the text.
    r"^[ \t]*(?P<fence>`{3,}|~{3,})[^\n]*\n(?:.*?^[ \t]*(?P=fence)[ \t]*$|.*\Z)",
    r"(?<!`)(?P<ticks>`+)(?!`)[^\n]*?[^`\n](?P=ticks)(?!`)",
    # Placeholder look-alikes already present in the source.
    PLACEHOLDER.pattern,
]
_QUOTES = [
    r'"[^"\n]+"',
    r"«[^»\n]+»",
    r"(?<!\w)'[^'\n]+'(?!\w)",
]
_REFERENCES = [
    r"\b[A-Za-z][A-Za-z0-9+.-]*://[^\s<>\"'`«»]*[^\s<>\"'`«».,;:!?)\]}]",
    # Quoted Windows path: stays masked even with --no-mask-quotes.
    r'"(?:[A-Za-z]:)?\\[^"\n]+"|"[A-Za-z]:[\\/][^"\n]+"',
    # Drive, UNC and %VAR% paths. Directories may contain spaces between ASCII words.
    r"(?<!\w)(?:[A-Za-z]:[\\/]|\\\\|%\w+%\\)"
    r"(?:[^\\/:*?\"<>|\s,;«»`']+(?: [A-Za-z0-9()._-]+)*[\\/])*"
    r"(?:[^\\/:*?\"<>|\s,;«»`']*[^\\/:*?\"<>|\s,;«»`'.!)])?" + _LINE_REF,
    # Relative Windows path: src\app\main.py, ..\lib
    r"(?<![\w\\])(?:[\w.@+-]+\\)+[\w.@+-]*[\w+-]" + _LINE_REF,
    # Absolute, home, dot and $VAR POSIX paths (also slash commands).
    rf"(?<![\w/.])(?:~|\.{{1,2}}|\$\w+)?/(?=[A-Za-z0-9._~*\[-])"
    rf"(?:{_SEGMENT}+/)*(?:{_SEGMENT}*[\w+\]-])?" + _LINE_REF,
    # Relative POSIX path. Non-ASCII segments need a file extension, so that
    # ordinary Russian such as "и/или" is still translated.
    rf"(?<![\w/.])[\w.@]{_SEGMENT}*/(?:{_SEGMENT}+/)*{_SEGMENT}*\.[A-Za-z0-9]{{1,8}}(?!\w)" + _LINE_REF,
    r"(?<![\w/.])[A-Za-z0-9_.@][A-Za-z0-9_.@+*-]*/"
    r"(?:[A-Za-z0-9_.@+*-]+/)*(?:[A-Za-z0-9_.@+*-]*[A-Za-z0-9_+-])?(?!\w)",
    # Command-line flags, optionally with =value.
    r"(?<![\w-])--?[A-Za-z][A-Za-z0-9-]*"
    r"(?:=(?:\"[^\"\n]*\"|'[^'\n]*'|[^\s\"',;]*[^\s\"',;.:!?)]))?(?!\w)",
    # Bare file name: config.toml, отчёт.md
    r"(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.[a-z][a-z0-9]{0,4}(?!\w)" + _LINE_REF,
]


def _compile(mask_quotes: bool) -> re.Pattern[str]:
    parts = _CODE + (_QUOTES if mask_quotes else []) + _REFERENCES
    return re.compile("|".join(f"(?:{part})" for part in parts), re.MULTILINE | re.DOTALL)


_WITH_QUOTES = _compile(True)
_WITHOUT_QUOTES = _compile(False)


@dataclass(frozen=True)
class Masked:
    text: str
    kept: dict[str, str]  # placeholder -> original fragment


def mask(text: str, mask_quotes: bool = True) -> Masked:
    kept: dict[str, str] = {}

    def replace(match: re.Match[str]) -> str:
        token = f"__KEEP_{len(kept)}__"
        kept[token] = match.group()
        return token

    pattern = _WITH_QUOTES if mask_quotes else _WITHOUT_QUOTES
    return Masked(pattern.sub(replace, text), kept)


def unmask(text: str, kept: dict[str, str]) -> str:
    """Restore the originals, or raise if any placeholder was lost or altered."""
    found = set(PLACEHOLDER.findall(text))
    missing = [token for token in kept if token not in found]
    unknown = sorted(found - kept.keys())
    if missing or unknown or _LEFTOVER.search(PLACEHOLDER.sub("", text)):
        detail = f" ({', '.join((missing + unknown)[:5])})" if missing or unknown else ""
        raise RuenError(
            f"The model lost or altered protected fragments{detail}; "
            "the result was discarded and your text is unchanged. "
            "Try again, or use --mode literal."
        )
    # Single pass, so restored text is never scanned for placeholders again.
    return PLACEHOLDER.sub(lambda match: kept[match.group()], text)


def cyrillic_ratio(text: str) -> float:
    """Share of Cyrillic among all letters, ignoring placeholders."""
    letters = [char for char in PLACEHOLDER.sub("", text) if char.isalpha()]
    if not letters:
        return 0.0
    return sum("\u0400" <= char <= "\u04ff" for char in letters) / len(letters)
