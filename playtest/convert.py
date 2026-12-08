"""Convert Claude Code session jsonl -> readable PLAYER/GM markdown."""
import json, sys
src, dst = sys.argv[1], sys.argv[2]
out = []
for line in open(src):
    try: m = json.loads(line)
    except Exception: continue
    if m.get("type") not in ("user", "assistant"): continue
    msg = m.get("message", {}); c = msg.get("content")
    role = "PLAYER" if m["type"] == "user" else "GM"
    parts = []
    if isinstance(c, str):
        if "<system-reminder>" not in c: parts.append(c)
    elif isinstance(c, list):
        for b in c:
            t = b.get("type")
            if t == "text" and "<system-reminder>" not in b["text"]: parts.append(b["text"])
            elif t == "tool_result":
                r = b.get("content")
                if isinstance(r, list): r = " ".join(x.get("text", "") for x in r if isinstance(x, dict))
                if isinstance(r, str) and len(r) < 200 and r.strip().startswith("["): parts.append("🎲 " + r.strip())
    if parts:
        if role == "PLAYER" and all(p.startswith("🎲") for p in parts): role = "DICE"
        out.append(f"## {role}\n\n" + "\n\n".join(parts) + "\n")
open(dst, "w").write("\n".join(out))
print(len(out), "blocks")
