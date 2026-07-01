#!/usr/bin/env python3
"""
AI-agent-native screenshot-to-code via Gemini Web (free, no API key).

Two-pass pipeline + multi-turn refinement + retry + parallel variants.
Outputs compact pointer JSON on stdout (~20 tokens); full HTML on disk.

Usage:
    s2c.py screenshot.png -o output.html              # two-pass, both models
    s2c.py screenshot.png -o output.html --refine "make header darker"
    s2c.py screenshot.png -o output.html -m flash     # single model, skip two-pass
"""

import argparse
import asyncio
import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

GEMINI_CLI = os.path.expanduser("~/.local/bin/gemini-cli")

STACKS = {
    "html_tailwind": "HTML + Tailwind CSS (CDN)",
    "html_css":      "HTML + plain CSS (<style> tags)",
    "react_tailwind": "React + Tailwind (single-file, React+Babel CDN)",
    "vue_tailwind":  "Vue.js + Tailwind (single-file, Vue CDN)",
    "bootstrap":     "HTML + Bootstrap 5 (CDN)",
}

ANALYSIS_PROMPT = """Analyze this UI screenshot in detail. Return ONLY valid JSON, no markdown:

{
  "layout": "Describe the overall page structure (header, hero, grid, footer, etc.)",
  "sections": ["section1 description", "section2 description"],
  "colors": {"background": "#hex", "primary": "#hex", "text": "#hex", "accent": "#hex", "secondary_bg": "#hex"},
  "typography": {"headings": "description", "body": "description"},
  "assets": ["asset1 to extract", "asset2 to extract"],
  "interactive_elements": ["button", "link", "form", "etc"],
  "responsive_breakpoints": "sm/md/lg notes"
}

Be precise with hex colors. List every visible UI element."""

CODE_PROMPT = """You are an expert web developer. Here is a structured analysis of the screenshot:

{analysis}

Now convert the screenshot into clean, production-ready {stack}.

Rules:
- Match the colors, layout, and typography from the analysis EXACTLY.
- The CDN for Tailwind is: https://cdn.tailwindcss.com
- Output ONLY the complete, self-contained HTML file. No markdown fences.
- Use the analysis colors directly — do not approximate.
- Make it responsive (use sm:/md:/lg: breakpoints appropriately).
- Use semantic HTML (nav, main, section, etc.).
- Do NOT wrap the output in markdown code fences — output raw HTML starting with <!DOCTYPE html>."""

REFINE_PROMPT = """You previously generated HTML code for a UI screenshot. The user wants this change:

{instruction}

Output the COMPLETE updated HTML file. Do NOT output just the diff or patch.
Keep everything the same except what the user asked to change.
No markdown fences — output raw HTML starting with <!DOCTYPE html>."""


# ═══════════════════════════════════════════════════════════════════════════════
# Gemini CLI call with retry + account fallback
# ═══════════════════════════════════════════════════════════════════════════════

def _run_gemini(cmd: list[str], input_text: str = "", timeout: int = 300) -> tuple[str | None, str | None]:
    """Run gemini-cli. Returns (stdout, stderr)."""
    proc = subprocess.run(
        cmd,
        input=input_text,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return proc.stdout.strip() or None, proc.stderr.strip() or None


def _parse_gemini_output(stdout: str | None, tmp_output_file: str) -> str | None:
    """Extract response text from gemini-cli output (pointer JSON → file → stdout)."""
    if stdout:
        try:
            p = json.loads(stdout)
            if p.get("ok") and p.get("f"):
                path = p["f"]
                if not os.path.isabs(path):
                    gemini_dir = os.path.dirname(GEMINI_CLI) or os.getcwd()
                    path = os.path.join(gemini_dir, path)
                if os.path.isfile(path):
                    with open(path, "r", encoding="utf-8") as f:
                        return f.read()
        except (json.JSONDecodeError, OSError):
            pass

    if os.path.isfile(tmp_output_file) and os.path.getsize(tmp_output_file) > 0:
        with open(tmp_output_file, "r", encoding="utf-8") as f:
            return f.read()

    if stdout and stdout.strip():
        return stdout

    return None


def call_gemini_with_retry(
    prompt: str,
    image_paths: list[str],
    model: str,
    session_file: str | None = None,
    new_session: bool = False,
    prefer_browser: str | None = None,
    timeout: int = 300,
) -> dict:
    """Call gemini-cli with retry + account fallback.

    When prefer_browser is set (e.g. from a prior pass), ONLY that browser
    is used (with retries) — critical for session continuity across passes.

    Without prefer_browser, falls back through: firefox → firefox retry → chrome.

    Returns {"ok": bool, "content": str|None, "error": str|None, "browser": str}
    """
    if prefer_browser:
        # Session continuity mode — only use the specified browser
        browsers = [
            {"browser": prefer_browser, "label": f"{prefer_browser} (retry 1)"},
            {"browser": prefer_browser, "label": f"{prefer_browser} (retry 2)"},
        ]
    else:
        browsers = [
            {"browser": "firefox", "label": "primary"},
            {"browser": "firefox", "label": "primary (retry)"},
            {"browser": "chrome",  "label": "secondary"},
        ]

    out_tmp = tempfile.NamedTemporaryFile(suffix=".md", delete=False)
    out_tmp.close()

    for attempt, acct in enumerate(browsers):
        if attempt > 0:
            time.sleep(5)

        cmd = [GEMINI_CLI, "-m", model, "-o", out_tmp.name, "--json"]
        cmd.extend(["--browser", acct["browser"]])

        if session_file:
            cmd.extend(["-c", session_file])
        if new_session:
            cmd.append("--new")

        for img in image_paths:
            cmd.extend(["-i", img])

        try:
            stdout, stderr = _run_gemini(cmd, prompt, timeout)
            content = _parse_gemini_output(stdout, out_tmp.name)

            if content and content.strip():
                return {
                    "ok": True, "content": content, "error": None,
                    "browser": acct["browser"],
                }

            if "1097" in (stderr or "") or "AUTH" in (stderr or "").upper():
                continue
            if not content or not content.strip():
                continue

            return {
                "ok": True, "content": content, "error": None,
                "browser": acct["browser"],
            }

        except subprocess.TimeoutExpired:
            continue
        except Exception as e:
            if attempt == len(browsers) - 1:
                os.unlink(out_tmp.name)
                return {"ok": False, "content": None, "error": str(e), "browser": None}
            continue

    os.unlink(out_tmp.name)
    return {"ok": False, "content": None, "error": "all attempts exhausted", "browser": None}


# ═══════════════════════════════════════════════════════════════════════════════
# Two-pass pipeline
# ═══════════════════════════════════════════════════════════════════════════════

def pass1_analyze(image_paths: list[str], session_file: str) -> tuple[dict | None, str | None]:
    """Pass 1: analyze screenshot structure. Returns (parsed_json, browser_used)."""
    result = call_gemini_with_retry(
        prompt=ANALYSIS_PROMPT,
        image_paths=image_paths,
        model="flash",
        session_file=session_file,
        new_session=True,
        timeout=120,
    )
    if not result["ok"] or not result["content"]:
        return None, result.get("browser")

    content = result["content"].strip()
    if content.startswith("```"):
        content = re.sub(r"^```(?:json)?\s*\n?", "", content)
        content = re.sub(r"\n?```\s*$", "", content)

    try:
        return json.loads(content), result["browser"]
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", content, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(0)), result["browser"]
            except json.JSONDecodeError:
                pass
    return None, result.get("browser")


def pass2_generate(
    analysis: dict,
    image_paths: list[str],
    model: str,
    stack: str,
    session_file: str | None,
    prefer_browser: str | None = None,
) -> dict:
    """Pass 2: generate code with structured analysis as context."""
    analysis_text = json.dumps(analysis, indent=2)
    prompt = CODE_PROMPT.format(analysis=analysis_text, stack=STACKS[stack])
    return call_gemini_with_retry(
        prompt=prompt,
        image_paths=image_paths,
        model=model,
        session_file=session_file,
        new_session=False,
        prefer_browser=prefer_browser,
        timeout=300,
    )


def pass2_parallel(
    analysis: dict,
    image_paths: list[str],
    stack: str,
    session_file: str,
    prefer_browser: str | None = None,
) -> tuple[str | None, str]:
    """Run pro and flash in parallel, pick the better result.

    Returns (html_content, model_used).
    Quality heuristic: more semantic HTML elements = more complete output.
    Both models use the SAME browser for session continuity.
    """
    results: dict[str, str | None] = {}

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {
            "pro": pool.submit(
                pass2_generate, analysis, image_paths, "pro", stack,
                session_file, prefer_browser
            ),
            "flash": pool.submit(
                pass2_generate, analysis, image_paths, "flash", stack,
                session_file, prefer_browser
            ),
        }

    for model_key, future in futures.items():
        try:
            r = future.result(timeout=300)
            results[model_key] = r.get("content") if r.get("ok") else None
        except Exception:
            results[model_key] = None

    # Score each result by semantic richness
    semantic_tags = [
        "<nav", "<main", "<section", "<article", "<header", "<footer",
        "<button", "<form", "<input", "<a href",
        "grid-cols", "md:", "lg:", "sm:",
        "hover:", "focus:", "transition",
    ]

    def score(html: str | None) -> int:
        if not html:
            return -1
        html_lower = html.lower()
        # Base score from length (more code = more complete)
        base = min(len(html) // 100, 50)
        # Bonus for semantic richness
        tag_score = sum(3 for tag in semantic_tags if tag.lower() in html_lower)
        return base + tag_score

    scores = {k: score(v) for k, v in results.items()}

    # Pick winner
    winner = max(scores, key=lambda k: scores[k])
    if results[winner] is None:
        # Both failed — return whichever is not None, or error
        for k in ["pro", "flash"]:
            if results.get(k):
                return results[k], k
        return "", "none"

    return results[winner], winner


# ═══════════════════════════════════════════════════════════════════════════════
# Multi-turn refinement
# ═══════════════════════════════════════════════════════════════════════════════

def refine_code(
    instruction: str,
    image_paths: list[str],
    model: str,
    session_file: str,
    prefer_browser: str | None = None,
) -> dict:
    """Refine existing code via multi-turn Gemini session."""
    prompt = REFINE_PROMPT.format(instruction=instruction)
    return call_gemini_with_retry(
        prompt=prompt,
        image_paths=image_paths,
        model=model,
        session_file=session_file,
        new_session=False,
        prefer_browser=prefer_browser,
        timeout=300,
    )


# ═══════════════════════════════════════════════════════════════════════════════
# Output cleaning
# ═══════════════════════════════════════════════════════════════════════════════

def clean_html(text: str) -> str:
    """Strip markdown fences + Gemini URL artifacts."""
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:\w+)?\s*\n?", "", text)
        text = re.sub(r"\n?```\s*$", "", text)
    text = re.sub(r'\[(https?://[^\]]+)\]\(\1\)', r'\1', text)
    return text.strip()


# ═══════════════════════════════════════════════════════════════════════════════
# Main
# ═══════════════════════════════════════════════════════════════════════════════

def main():
    p = argparse.ArgumentParser(description="screenshot-to-code via Gemini Web (AI-agent-native)")
    p.add_argument("screenshot", help="Path to screenshot image")
    p.add_argument("-o", "--output", default=None, help="Output HTML path (default: <input>_s2c.html)")
    p.add_argument("-m", "--model", choices=["pro", "flash"], default=None,
                   help="Force single model (default: parallel pro+flash, pick best)")
    p.add_argument("--stack", choices=list(STACKS), default="html_tailwind")
    p.add_argument("--react", action="store_const", const="react_tailwind", dest="stack")
    p.add_argument("--refine", metavar="INSTRUCTION", default=None,
                   help="Refine previous output (requires -s session file)")
    p.add_argument("-s", "--session", default=None,
                   help="Session file for multi-turn refinement")
    p.add_argument("--no-parallel", action="store_true", help="Skip parallel variants (pro only)")
    args = p.parse_args()

    # Validate
    if not os.path.isfile(args.screenshot):
        print(json.dumps({"ok": False, "error": f"file not found: {args.screenshot}"}))
        sys.exit(1)
    if not os.path.isfile(GEMINI_CLI):
        print(json.dumps({"ok": False, "error": f"gemini-cli not found at {GEMINI_CLI}"}))
        sys.exit(1)

    output_path = os.path.abspath(args.output or f"{os.path.splitext(args.screenshot)[0]}_s2c.html")
    image_paths = [args.screenshot]
    model = args.model or "pro"
    session_file = args.session  # may remain None
    t0 = time.time()

    # ── REFINE MODE ──
    if args.refine:
        if not args.session:
            print(json.dumps({"ok": False, "error": "--refine requires --session/-s FILE"}))
            sys.exit(1)
        print(f"[s2c] Refining: {args.refine[:80]}...", file=sys.stderr)
        result = refine_code(args.refine, image_paths, model, args.session)
        if not result["ok"]:
            print(json.dumps({"ok": False, "error": result["error"]}))
            sys.exit(1)
        html = clean_html(result["content"])
        used_model = model

    # ── SINGLE MODEL ──
    elif args.model:
        print(f"[s2c] Single model: {model}", file=sys.stderr)
        analysis, browser = pass1_analyze(image_paths, session_file="")
        if analysis:
            result = pass2_generate(analysis, image_paths, model, args.stack,
                                    session_file=None, prefer_browser=browser)
        else:
            print("[s2c] Analysis failed, falling back to direct generation", file=sys.stderr)
            prompt = CODE_PROMPT.format(analysis="(not available — analyze from screenshot)", stack=STACKS[args.stack])
            result = call_gemini_with_retry(prompt, image_paths, model)

        if not result["ok"]:
            print(json.dumps({"ok": False, "error": result["error"]}))
            sys.exit(1)
        html = clean_html(result["content"])
        used_model = model

    # ── TWO-PASS + PARALLEL (default) ──
    else:
        session_file = args.session or tempfile.NamedTemporaryFile(
            suffix=".json", prefix="s2c_session_", delete=False
        ).name

        print(f"[s2c] Pass 1: analyzing screenshot...", file=sys.stderr)
        analysis, browser = pass1_analyze(image_paths, session_file)

        if analysis:
            layout = analysis.get("layout", "")[:80]
            n_colors = len(analysis.get("colors", {}))
            print(f"[s2c] Analysis: {layout}... ({n_colors} colors, browser={browser})", file=sys.stderr)

            if args.no_parallel:
                print(f"[s2c] Pass 2: generating with pro (same session)...", file=sys.stderr)
                result = pass2_generate(analysis, image_paths, "pro", args.stack,
                                        session_file, prefer_browser=browser)
                if not result["ok"]:
                    print(json.dumps({"ok": False, "error": result["error"]}))
                    sys.exit(1)
                html = clean_html(result["content"])
                used_model = "pro"
            else:
                print(f"[s2c] Pass 2: generating (pro + flash, same session)...", file=sys.stderr)
                html, used_model = pass2_parallel(analysis, image_paths, args.stack,
                                                  session_file, prefer_browser=browser)
                if not html:
                    print(json.dumps({"ok": False, "error": "both models failed"}))
                    sys.exit(1)
                html = clean_html(html)
        else:
            print("[s2c] Analysis failed, falling back to direct generation", file=sys.stderr)
            prompt = CODE_PROMPT.format(analysis="(not available)", stack=STACKS[args.stack])
            result = call_gemini_with_retry(prompt, image_paths, "pro")
            if not result["ok"]:
                print(json.dumps({"ok": False, "error": result["error"]}))
                sys.exit(1)
            html = clean_html(result["content"])
            used_model = "pro"

    # ── Write output ──
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html)

    elapsed = time.time() - t0
    file_size = os.path.getsize(output_path)

    pointer = {
        "ok": True,
        "f": output_path,
        "s": file_size,
        "model": used_model,
        "stack": args.stack,
        "elapsed": round(elapsed, 1),
    }
    if args.session:
        pointer["session"] = args.session
    elif not args.model and not args.refine:
        pointer["session"] = session_file

    print(json.dumps(pointer))


if __name__ == "__main__":
    main()
