# Hermes Screenshot-to-Code

Convert UI screenshots into HTML+Tailwind, React, Vue, or Bootstrap code using
Gemini Web Pro/Flash — **zero API keys, no billing, free.**

Built for [Hermes Agent](https://github.com/NousResearch/hermes-agent) as an
AI-agent-native tool. Compact pointer JSON on stdout (~25 tokens), full HTML
on disk. Two-pass pipeline with parallel model selection, multi-turn refinement,
and retry with account fallback.

## Why This Exists

The original [abi/screenshot-to-code](https://github.com/abi/screenshot-to-code)
(MIT license) is excellent, but requires paid API keys (OpenAI/Anthropic/Gemini).
This adaptation replaces all paid providers with **Gemini Web** (free tier) via
browser-cookie auth — same quality, zero cost.

## Quick Start

```bash
# Two-pass pipeline with parallel models (best quality)
python3 s2c.py screenshot.png -o output.html

# stdout (~25 tokens):
# {"ok":true,"f":"/tmp/output.html","s":5342,"model":"flash","elapsed":122.3}

# Fast single model
python3 s2c.py screenshot.png -m flash -o output.html

# Multi-turn refinement
python3 s2c.py screenshot.png -o out.html -s session.json
python3 s2c.py screenshot.png --refine "make header sticky" -s session.json -o out_v2.html
```

## Supported Stacks

| Flag | Output |
|------|--------|
| `--stack html_tailwind` (default) | HTML + Tailwind CSS CDN |
| `--stack html_css` | HTML + plain CSS |
| `--react` | React + Tailwind (single-file CDN) |
| `--stack vue_tailwind` | Vue.js + Tailwind |
| `--stack bootstrap` | HTML + Bootstrap 5 |

## Architecture

```
screenshot.png
    │
    ▼
┌─ Pass 1 (Flash) ──────────────────────────┐
│  Analyze: layout, colors, typography,     │
│  assets, interactive elements             │
│  → structured JSON analysis              │
└───────────────────────────────────────────┘
    │
    ▼
┌─ Pass 2 (Pro + Flash parallel) ───────────┐
│  Generate code with analysis as context   │
│  Both models run concurrently             │
│  Winner selected by semantic richness     │
└───────────────────────────────────────────┘
    │
    ▼
  output.html + session.json
```

## Features

- **Two-pass pipeline**: analyze first, then generate with context
- **Parallel model selection**: pro + flash run concurrently, best wins
- **Multi-turn refinement**: iterative edits preserve session context
- **Retry + fallback**: 3 attempts across browser profiles
- **Agent-native output**: ~25 token pointer JSON on stdout
- **Privacy-safe**: no API keys, no account names, no hardcoded paths

## Prerequisites

- [gemini-cli](https://github.com/lesterppo/gemini-web-cli) installed at `~/.local/bin/gemini-cli`
- Valid Gemini Web browser cookies (visit gemini.google.com to refresh)
- Python 3.10+

## Hermes Agent Integration

Copy this repo into `~/.hermes/skills/screenshot-to-code/` and Hermes will
auto-discover the skill. The `SKILL.md` frontmatter has trigger keywords so
Hermes loads it when you ask to convert a screenshot.

## References

- **Original**: [abi/screenshot-to-code](https://github.com/abi/screenshot-to-code) (MIT) — the architecture this is based on
- **Gemini Web CLI**: [lesterppo/gemini-web-cli](https://github.com/lesterppo/gemini-web-cli) — the zero-API-key Gemini transport
- **Hermes Agent**: [NousResearch/hermes-agent](https://github.com/NousResearch/hermes-agent) — the agent platform

## License

MIT — same as the original abi/screenshot-to-code.
