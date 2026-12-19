"""Generate the GM instructions from the single source blades_mcp/harness/gm-rules.md.

    python scripts/gen_rules.py          write every target
    python scripts/gen_rules.py --check  exit 1 (and list the files) when a target differs from the source

Targets: table/CLAUDE.md + blades_mcp/play/CLAUDE.md (Claude Code: `just ...`), table/AGENTS.md +
blades_mcp/play/AGENTS.md (opencode: blades MCP tools) and blades_mcp/voice/config/opencode.base.json (the
voice table's opencode config; agent `gm` gets a short persona pointer: opencode already loads table/AGENTS.md from
the workspace, so the rules are not repeated in the prompt).
Source syntax: lines after `@@claude` (up to `@@opencode` or `@@end`) are Claude Code only, `@@opencode` ... `@@end` opencode only,
the rest is shared. A leading HTML comment is dropped.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

BLADES = Path(__file__).resolve().parents[1]
REPO = BLADES.parent
SOURCE = BLADES / "harness" / "gm-rules.md"
AGENTS = ("claude", "opencode")


def render(source: str, agent: str) -> str:
    if agent not in AGENTS:
        raise ValueError(agent)
    source = re.sub(r"\A<!--.*?-->\n", "", source, flags=re.S)
    out, cur = [], None
    for line in source.split("\n"):
        if line in ("@@claude", "@@opencode"):
            if cur == line[2:]:
                raise ValueError(f"nested block at {line!r}")
            cur = line[2:]  # a block may switch straight to the other agent's variant
            continue
        if line == "@@end":
            if not cur:
                raise ValueError("@@end without a block")
            cur = None
            continue
        if cur is None or cur == agent:
            out.append(line)
    if cur:
        raise ValueError(f"unclosed @@{cur} block")
    return "\n".join(out)


GM_PROMPT = ("You are the GM of a Blades in the Dark game at the voice table. Your table rules are in AGENTS.md "
             "(loaded with your instructions): follow them exactly, above all the player's hands.\n"
             "Game mechanics go through the blades_* tools; start a session with blades_session_brief.")


def opencode_config(prompt: str = GM_PROMPT) -> str:
    """The voice table's opencode.base.json (ADVISORY_CONFIG_DIR): advisory's base, with the GM as default agent."""
    cfg = {
        "$schema": "https://opencode.ai/config.json",
        "autoupdate": False,
        "share": "disabled",
        "default_agent": "gm",
        "compaction": {"auto": True},
        "agent": {
            "gm": {"description": "Blades in the Dark GM at the voice table (generated from gm-rules.md)",
                   "mode": "primary", "prompt": prompt},
            "narrator": {
                "description": "Advisory narrator: one short spoken line per request, never uses tools",
                "mode": "primary",
                "prompt": "ADVISORY-NARRATOR. You turn agent activity into one short spoken line for a listener. "
                          "Reply with the spoken line only: plain sentences, no code, no paths, no flags, no JSON, no "
                          "markdown, no lists. Respect the word limit and the language given in the request. Lead "
                          "with the outcome. If nothing is worth saying, reply exactly [[quiet]]. Never use tools. "
                          "Never mention tools, dice bookkeeping or ids: this is a story table.",
                "permission": "deny",
                "temperature": 0.3,
                "steps": 1,
            },
        },
    }
    return json.dumps(cfg, indent=2, ensure_ascii=False) + "\n"


def targets(source: str | None = None) -> dict[Path, str]:
    source = SOURCE.read_text(encoding="utf-8") if source is None else source
    claude, oc = render(source, "claude"), render(source, "opencode")
    return {
        REPO / "table" / "CLAUDE.md": claude,
        BLADES / "play" / "CLAUDE.md": claude,
        REPO / "table" / "AGENTS.md": oc,
        BLADES / "play" / "AGENTS.md": oc,
        BLADES / "voice" / "config" / "opencode.base.json": opencode_config(),
    }


def drift() -> list[Path]:
    return [p for p, text in targets().items()
            if not p.exists() or p.read_text(encoding="utf-8") != text]


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if "--check" in argv:
        bad = drift()
        for p in bad:
            print(f"out of date: {p.relative_to(REPO)} (run `just gen-rules` in blades_mcp/)")
        return 1 if bad else 0
    for p, text in targets().items():
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists() or p.read_text(encoding="utf-8") != text:
            p.write_text(text, encoding="utf-8")
            print(f"wrote {p.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
