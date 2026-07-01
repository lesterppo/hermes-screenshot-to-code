# AGENTS.md — Hermes Agent Instructions

This is a Hermes Agent skill + tool. AI agents loading this repo should:

1. Read `SKILL.md` for the full workflow and procedure
2. Use `scripts/s2c.py` as the CLI entry point (zero API keys)
3. Parse stdout as JSON — pointer format with `{"ok": true, "f": "..."}`
4. Use `read_file` on `f` only when inspecting or delivering output
5. Follow up with `--refine -s session.json` for iterative edits

## Dependencies

- `gemini-cli` (see `gemini-web-cli` skill by lesterppo)
- Python 3.10+ stdlib only
- Pillow (only for test image generation, not at runtime)

## Privacy

This repo contains no API keys, account names, email addresses, or hardcoded
paths. All paths are resolved via `os.path.expanduser()` or environment variables.
