# ruen

English | [Русский](README.ru.md)

A small pre-send translator and compressor for prompts. Write a rough draft in
Russian, press a hotkey, and get a short, unambiguous English prompt to send to
Claude Code, Codex, Gemini CLI, Qwen or a web chat.

- **Runs before you send.** It is not a proxy, hook, MCP server or agent plugin.
- **Protects technical text.** Code, paths, URLs, flags and quoted strings are
  replaced with placeholders before the API call and restored exactly afterwards.
  If the model damages one, you get an error instead of a broken prompt.
- **No dependencies.** Python 3.11+ standard library and the Gemini API.

## Quick start

```sh
pipx install git+https://github.com/SnrTease/claude-ruen   # or: uv tool install git+https://...
setx GEMINI_API_KEY "your-key"                             # macOS/Linux: export GEMINI_API_KEY="your-key"
ruen hotkey setup                                          # Windows hotkey; anywhere: ruen -c
```

Get a key from [Google AI Studio](https://aistudio.google.com/apikey). After `setx`,
open a new terminal before running `ruen`. To try it without installing:
`uvx --from git+https://github.com/SnrTease/claude-ruen ruen "ваш черновик"`.

## Privacy

> **On the free tier of the Gemini API, Google may use what you send to improve its
> products, and people may review it.** Do not send secrets, personal data or
> closed-source code.

Masked fragments stay on your machine, but masking is there for accuracy, not
confidentiality. Everything else in the draft is sent. Use `--dry-run` to see exactly
what would leave your machine. `ruen` never prints, logs or stores your API key.

## Usage

```sh
ruen "исправь падение в src/app.py"              # argument -> stdout
ruen -c                                          # clipboard -> clipboard
ruen --in-file draft.txt --out-file prompt.txt   # UTF-8 files
cat draft.txt | ruen --mode literal              # stdin -> stdout
```

| Option | Effect |
| --- | --- |
| `--mode compact` | Rewrite as a concise prompt (default) |
| `--mode literal` | Translate faithfully, without rewriting |
| `--no-mask-quotes` | Also translate text in `"..."`, `'...'` and `«...»` |
| `--copy` | Also copy the result to the clipboard |
| `--model ID` | Use another model |
| `--dry-run` | Show the masked text, endpoint and model; no API call |
| `--stats` | Print the character count difference to stderr |

Text with almost no Cyrillic is returned unchanged without an API call. Quoted strings
are kept in Russian by default, because they are usually UI labels.

`compact` is a model rewrite, so read the result before you send it.

Windows PowerShell 5.1 does not pipe Cyrillic correctly by default. Use an argument,
`-c` or `--in-file` there.

### Configuration

`ruen init` asks for a default mode and writes `%APPDATA%\ruen\config.toml` on Windows
or `~/.config/ruen/config.toml` elsewhere:

```toml
mode = "compact"
model = "gemini-3.5-flash-lite"
# reasoning_effort = "low"   # only for models that support it
```

Environment variables override the config: `RUEN_MODEL`, `RUEN_REASONING_EFFORT`,
`RUEN_API_BASE` (an OpenAI-compatible endpoint) and `RUEN_API_KEY` (used instead of
`GEMINI_API_KEY`). `HTTPS_PROXY` is respected. `ruen doctor` checks the setup, and
`ruen doctor --ping` also makes one live API call.

## Hotkey

### Windows

`ruen hotkey setup` needs [AutoHotkey v2](https://www.autohotkey.com/)
(`winget install --id AutoHotkey.AutoHotkey --exact --source winget`). It writes
`%APPDATA%\ruen\ruen.ahk` and starts it. Select text and press **Ctrl+Alt+R**: the
selection is replaced with the English prompt and your clipboard is restored. If
anything fails, your text and clipboard stay as they were and a notification says why.

```sh
ruen hotkey setup --hotkey "^!t"   # another key, in AutoHotkey syntax
ruen hotkey setup --autostart      # also start when you log in
ruen hotkey status
ruen hotkey remove
```

- **Paste key.** For apps that paste with Ctrl+Shift+V, change one line at the top of
  `ruen.ahk` to `PASTE_KEYS := "^+v"` and choose **Reload** in the tray menu.
- **Terminals.** The script sends Ctrl+C to copy. With nothing selected, a terminal treats
  that as an interrupt. Selected terminal text also cannot be replaced, so the result is
  pasted at the cursor. Writing the draft in an editor is more reliable.
- **Key changes.** The script sees the environment it was started with. After changing
  `GEMINI_API_KEY`, exit it and run `ruen hotkey setup` from a new terminal.
- **`uvx`.** Install `ruen` before setting up the hotkey: the script stores the full path
  of the installation, and `uvx` environments are temporary.

### macOS and Linux

See the guides for [macOS Shortcuts](integrations/macos/README.md) and
[Linux](integrations/linux/README.md).

## What it does not do

`ruen` only changes the text you pass through it. Coding agents still read Russian
strings, comments and documents in your repository, and those still cost tokens.

To keep an agent's own working text compact as well, you can add something like this to
`~/.claude/CLAUDE.md` yourself (`ruen` does not touch that file):

```markdown
- Write internal plans, specs, subagent briefs and commit messages in concise English.
- Reply to me in Russian.
```

## Roadmap

- Optional local backends: Ollama and offline translation. A backend is one class with a
  `complete` method; see [`providers.py`](src/ruen/providers.py).

## Development

```sh
python -m pip install -e .
python -m unittest discover -s tests
```

## License

[MIT](LICENSE)
