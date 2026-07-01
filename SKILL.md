---
name: screenshot-to-code
description: "Convert screenshots to code via Gemini Web. Zero API keys."
version: "1.0.0"
author: "Peter (lesterppo) and Hermes Agent"
license: MIT
metadata:
  hermes:
    tags: [web, design, code-generation, gemini, ui, screenshot]
    category: web-development
    related_skills: [gemini-web-cli]
triggers:
  keywords:
    - screenshot to code
    - screenshot-to-code
    - s2c
    - convert screenshot
    - ui from screenshot
    - mockup to code
    - clone this page
    - rebuild this ui
    - turn this into html
    - generate code from image
  context:
    - User shares a screenshot and wants HTML/CSS/React code
    - User says "rebuild this UI", "clone this page", "convert mockup"
    - User wants Tailwind/Bootstrap/React from a design image
    - User mentions screenshot-to-code or s2c
---

# Screenshot-to-Code via Gemini Web

Convert UI screenshots and mockups into HTML+Tailwind, React, Vue, or Bootstrap
code using Gemini Web Pro/Flash via browser-cookie auth. Zero API keys needed.

Built on the architecture of [abi/screenshot-to-code](https://github.com/abi/screenshot-to-code)
(MIT license), adapted to use Gemini Web (free) instead of paid API providers.

## When to Use

- User shares a screenshot and wants it rebuilt as code
- User says "turn this mockup into HTML" or "clone this page"
- User needs quick UI prototyping from a design image
- User wants to compare Flash (fast) vs Pro (quality) output
- User wants iterative refinement of generated code

## Prerequisites

- `gemini-cli` installed and configured (see `gemini-web-cli` skill)
- Python 3.10+ with stdlib only (Pillow needed only for test image creation)
- Valid Gemini Web browser cookies

## How to Run

### Default: Two-pass pipeline (analyze → generate with parallel models)

```bash
python3 ~/.hermes/skills/screenshot-to-code/scripts/s2c.py screenshot.png -o output.html
```

This runs:
1. **Pass 1** (Flash): analyzes screenshot structure → JSON with layout, colors, typography
2. **Pass 2** (Pro + Flash in parallel): generates code using the analysis as context
3. Picks the better variant by semantic richness scoring

### Single model (faster, lower quality)

```bash
python3 ~/.hermes/skills/screenshot-to-code/scripts/s2c.py screenshot.png -m flash -o output.html
```

### Multi-turn refinement

```bash
# First generation creates a session file
python3 ~/.hermes/skills/screenshot-to-code/scripts/s2c.py screenshot.png -o out.html -s session.json

# Then refine — Gemini remembers context from the generation
python3 ~/.hermes/skills/screenshot-to-code/scripts/s2c.py screenshot.png \
  --refine "make the header sticky and add a dark mode toggle" \
  -s session.json -o out_v2.html
```

### Supported stacks

| Flag | Output |
|------|--------|
| `--stack html_tailwind` (default) | HTML + Tailwind CSS CDN |
| `--stack html_css` | HTML + plain CSS in `<style>` |
| `--stack react_tailwind` or `--react` | React + Tailwind (single-file, CDN) |
| `--stack vue_tailwind` | Vue.js + Tailwind (single-file, CDN) |
| `--stack bootstrap` | HTML + Bootstrap 5 CDN |

## Agent-Native Output

stdout is always compact pointer JSON (~25 tokens):

```json
{"ok":true,"f":"/tmp/output.html","s":5342,"model":"flash","stack":"html_tailwind","elapsed":122.3,"session":"/tmp/s2c_session_xxx.json"}
```

The agent reads `f` with `read_file` only when inspecting or delivering to the user.
When `session` is present, the agent can follow up with `--refine` for iterative edits.

## Quick Reference

```bash
# Two-pass pipeline with parallel models (BEST QUALITY)
s2c.py shot.png -o out.html

# Fast single model
s2c.py shot.png -m flash -o out.html

# Refine previous output
s2c.py shot.png --refine "make X change" -s session.json -o out_v2.html

# React output
s2c.py shot.png --react -o out.html

# Disable parallel (pro only)
s2c.py shot.png --no-parallel -o out.html
```

## Procedure

### Step 1: Validate inputs

Check that the screenshot file exists and `gemini-cli` is on PATH.

### Step 2: Call the CLI

Run `scripts/s2c.py` with the screenshot path and desired options.
Always use the default two-pass mode unless the user explicitly asks for speed.

### Step 3: Read the pointer

Parse stdout JSON. Check `ok` field. If true, the output is at `f`.

### Step 4: Inspect or deliver

Use `read_file` to inspect the output HTML. Deliver the path to the user.
Do NOT read the full HTML unless asked — the pointer alone is ~25 tokens.

### Step 5: Offer refinement

If the user wants changes, capture the session file from the pointer and use
`--refine` with `-s session.json` for context-preserving edits.

## Model Selection

| Model | Speed | Quality | Use Case |
|-------|-------|---------|----------|
| Default (parallel) | ~120s | Highest | Production output, best colors/accuracy |
| `-m pro` | ~60s | High | Quality-focused, no parallelism overhead |
| `-m flash` | ~30s | Good | Quick drafts, iteration |

Default runs both in parallel and picks the winner. Use `-m flash` for speed,
`--no-parallel` for pro-only single pass.

## Retry & Fallback

The CLI retries across 3 attempts on failure:
1. Primary browser (Firefox)
2. Primary browser retry after 5s wait
3. Secondary browser (Chrome) as last resort

For multi-pass pipelines, the winning browser is locked in — subsequent
passes retry on the SAME browser to preserve session continuity.

Returns error only after all three are exhausted. Handles rate limits (1097),
AUTH_EXPIRED, timeouts, and empty responses transparently.

## Pitfalls

- **Gemini Web rate limits**: ~12 requests in quick succession triggers timeouts.
  Wait 30-60s between bursts. The three-attempt fallback handles most cases.
- **TS cookie expiry**: Pro file uploads fail with AUTH_EXPIRED. The retry fallback
  switches to Chrome which often has fresher cookies.
- **Large screenshots**: Images >5MB may hit upload limits. Resize to <2000px wide.
- **Complex UIs**: For data tables, charts, or dynamic interfaces, add a text
  description alongside the screenshot.
- **Session file continuity**: When refining, always use the same session file
  from the initial generation. Starting a new session loses context.
- **This is NOT the official Gemini API**: Uses the free web interface via browser
  cookies. Model availability may change.

## Verification

```bash
# Quick test with a colored rectangle
python3 -c "
from PIL import Image; Image.new('RGB',(400,200),'#1a1a2e').save('/tmp/test.png')
"
python3 ~/.hermes/skills/screenshot-to-code/scripts/s2c.py /tmp/test.png -m flash -o /tmp/out.html
# Expect: {"ok":true,"f":"/tmp/out.html","s":NNNN,...}
```

## References

- Original repo: [abi/screenshot-to-code](https://github.com/abi/screenshot-to-code) (MIT)
- Gemini Web CLI: `gemini-web-cli` skill
- The backend provider integration lives alongside this skill but is independent —
  see the GitHub repo for the full FastAPI agent provider
