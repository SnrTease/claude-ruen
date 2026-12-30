"""The pipeline: mask -> translate -> verify -> restore."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .errors import RuenError
from .masking import Masked, cyrillic_ratio, mask, unmask
from .prompts import MODES
from .providers import Provider

MIN_CYRILLIC_RATIO = 0.03  # below this there is nothing to translate
MAX_REPLY_CYRILLIC_RATIO = 0.3  # above this the model did not translate

_FENCE_WRAPPER = re.compile(r"```[^\n`]*\n(.*?)\n?```", re.DOTALL)


@dataclass(frozen=True)
class Draft:
    """Source text split into the masked body and what is needed to rebuild it."""

    source: str
    masked: Masked

    @property
    def needs_translation(self) -> bool:
        return cyrillic_ratio(self.masked.text) >= MIN_CYRILLIC_RATIO


def prepare(source: str, mask_quotes: bool = True) -> Draft:
    return Draft(source, mask(source.replace("\r\n", "\n").strip(), mask_quotes))


def translate(draft: Draft, provider: Provider, mode: str) -> str:
    source = draft.source
    if not draft.needs_translation:
        return source

    message = f"<draft>\n{draft.masked.text}\n</draft>"
    if draft.masked.kept:
        message += f"\n\nRequired tokens: {' '.join(draft.masked.kept)}"
    message += "\n\nWrite the result in English."
    reply = provider.complete(MODES[mode], message).strip()
    # Real code blocks are masked, so a fence around the whole reply is the model's own.
    if wrapped := _FENCE_WRAPPER.fullmatch(reply):
        reply = wrapped.group(1).strip()
    if not reply:
        raise RuenError("The model returned an empty result; your text is unchanged.")

    if cyrillic_ratio(reply) > MAX_REPLY_CYRILLIC_RATIO:
        raise RuenError("The model did not translate the text; your text is unchanged. Try again.")

    result = unmask(reply, draft.masked.kept)
    # Keep the surrounding whitespace and line-ending style of the source.
    lead = source[: len(source) - len(source.lstrip())]
    trail = source[len(source.rstrip()) :]
    if "\r\n" in source:
        result = result.replace("\r\n", "\n").replace("\n", "\r\n")
    return lead + result + trail
