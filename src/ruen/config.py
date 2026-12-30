"""Config file: a few non-secret defaults. API keys are never read from or written to it."""

from __future__ import annotations

import json
import os
import sys
import tomllib
from pathlib import Path

from .errors import RuenError
from .prompts import MODES

KNOWN_KEYS = ("mode", "model", "reasoning_effort")


def config_dir() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming"
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "ruen"


def config_path() -> Path:
    return config_dir() / "config.toml"


def read_raw() -> dict[str, object]:
    path = config_path()
    try:
        # utf-8-sig: some Windows editors still add a BOM.
        return tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        reason = " ".join(str(exc).split())
        raise RuenError(f"Cannot read config {path}: {reason}") from exc


def load_config() -> dict[str, str]:
    config: dict[str, str] = {}
    for key, value in read_raw().items():
        if key not in KNOWN_KEYS:
            continue
        if not isinstance(value, str):
            raise RuenError(f"Config key '{key}' in {config_path()} must be a string.")
        config[key] = value
    if config.get("mode", "compact") not in MODES:
        raise RuenError(f"Config key 'mode' in {config_path()} must be one of: {', '.join(MODES)}.")
    return config


def save_config(config: dict[str, str]) -> Path:
    path = config_path()
    # A JSON string is also a valid TOML basic string.
    lines = [f"{key} = {json.dumps(config[key])}\n" for key in KNOWN_KEYS if config.get(key)]
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(lines), encoding="utf-8")
    except OSError as exc:
        raise RuenError(f"Cannot write config {path}: {exc.strerror}") from exc
    return path
