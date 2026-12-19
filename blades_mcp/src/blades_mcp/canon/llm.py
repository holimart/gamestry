"""LLM backend for the canon tools (checker, extraction, auditor, ideator). LLM-agnostic:

    BLADES_LLM_CMD="my-llm --model x"   any shell command: gets SYSTEM + PROMPT on stdin, prints the answer
    (default)                           claude -p --model <model> (no tools, no user settings), cost from JSON

BLADES_LLM_MODEL overrides the default model name ("haiku") for every canon call.
"""
from __future__ import annotations

import json
import os
import shlex
import subprocess


def llm(prompt: str, system: str, model: str | None = None, timeout: int = 240,
        allowed_tools: list[str] | None = None, cwd: str | None = None) -> tuple[str, float]:
    model = os.environ.get("BLADES_LLM_MODEL") or model or "haiku"
    custom = os.environ.get("BLADES_LLM_CMD")
    if custom:
        p = subprocess.run(shlex.split(custom), input=f"SYSTEM:\n{system}\n\nPROMPT:\n{prompt}", capture_output=True,
                           text=True, timeout=timeout)
        if p.returncode:
            raise RuntimeError(f"BLADES_LLM_CMD failed rc={p.returncode}: {p.stderr[-300:]}")
        return p.stdout.strip(), 0.0
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")}
    cmd = ["claude", "-p", "--model", model, "--setting-sources", "project,local", "--strict-mcp-config",
           "--output-format", "json", "--system-prompt", system]
    if allowed_tools:
        cmd += ["--tools", "Bash", "--allowedTools", *allowed_tools]
    else:
        cmd += ["--tools", ""]
    cmd += ["--", prompt]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env, stdin=subprocess.DEVNULL,
                       cwd=cwd or os.environ.get("LORE_LLM_CWD", "/tmp"))
    try:
        d = json.loads(p.stdout)
    except json.JSONDecodeError:
        raise RuntimeError(f"claude failed rc={p.returncode}: {p.stdout[-300:]} {p.stderr[-300:]}") from None
    if d.get("is_error"):
        raise RuntimeError(str(d.get("result", ""))[:300])
    return str(d.get("result", "")), float(d.get("total_cost_usd") or 0)
