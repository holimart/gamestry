// Voice table: tell the blades game service what the player just said, at the start of each turn, so the roll
// guard inside the blades MCP tools checks rolls against THIS message (advisory's turn webhook only arrives after
// the turn). opencode loads this file from the workspace (table/). It never blocks or changes a message; when the
// game service is not running (e.g. a plain opencode session) the POST fails quietly.
import { readFile } from "node:fs/promises"

const read = async (p) => {
  try {
    return (await readFile(p, "utf8")).trim()
  } catch {
    return ""
  }
}

export const BladesTurns = async ({ directory }) => {
  const dir = `${directory}/.voice/game`
  return {
    "chat.message": async (input, output) => {
      const text = (output?.parts || [])
        .filter((p) => p && p.type === "text" && !p.synthetic && typeof p.text === "string")
        .map((p) => p.text)
        .join("\n")
      if (!text.trim()) return
      const url = (await read(`${dir}/turn.url`)) || "http://127.0.0.1:8771/turn/start"
      try {
        await fetch(url, {
          method: "POST",
          headers: { "content-type": "application/json", "x-blades-turn-token": await read(`${dir}/turn.token`) },
          body: JSON.stringify({ session_id: input?.sessionID || "", message_id: input?.messageID || "", prompt: text }),
          signal: AbortSignal.timeout(2000),
        })
      } catch {
        // the game service is down: the tools then do not block (no fresh prompt to check against)
      }
    },
  }
}
