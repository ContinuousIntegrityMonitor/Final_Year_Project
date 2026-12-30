# ADR-012: check MCP messages before they are passed on

- **Date:** 29 December 2026
- **Status:** Accepted for `src/cim/mcp/` (Hamza approved the build plan on 29 December 2026). Fasih reviews the shared parts. The advisor was not consulted.
- **Task:** T-29 part 1, stage 2 of [`FYP2_BUILD_PLAN.md`](../FYP2_BUILD_PLAN.md)
- **Changes:** ADR-004 (fail open) now holds for watching mode only.
- AI-drafted, 2026-12-29; not yet verified by H or F.

## Goal

In the attack lab CIM blocked 0 of 44 attacks, because it passed every message on first and looked at it later. In blocking mode the bad text never reaches the client, and a held tool is never called.

## Decision

1. **Two modes.** `watch` is the default and behaves as before. `block` is chosen with `--mode`, `CIM_MCP_MODE` or `[mcp] mode` in `cim.toml`, in that order. A misspelled mode stops CIM; it never turns blocking off quietly.
2. **One set of rules** (`cim/mcp/guard.py`) for local servers (`cim proxy`) and remote ones (`cim http-gateway`).
3. **The first version seen is trusted**, as in watching mode, and is stored before the client sees it. After that:

| Message | What CIM does |
|---|---|
| Tool, prompt or resource that is new, changed or listed twice | Takes it out of the list; the rest of the list passes |
| Call to a tool that is held or was never listed | Refuses it; the server never sees it |
| Start-up text that changed | Takes the text out; the session still starts |
| Prompt text that changed | Refuses the reply. The user's own words are left out of the comparison |
| Server wants to use the model (sampling) or question the user (elicitation) | Refuses, and tells the server. This covers the server's own request (up to protocol 2025-11-25) and a result marked `input_required` (2026-07-28) |
| Reply that cannot be read, matches no request, or is a request and a reply at once | Refuses, and tells the client |
| Group of client messages (batch) with one refused message | Passes none of them |

4. **When a check fails, the message is held.** The same applies when CIM cannot write its journal: what cannot be recorded does not pass.
5. **A refusal is a normal error reply** (code -32000) with fixed words. It never repeats text chosen by the server, because the agent reads it.
6. **Odd text is rewritten as plain ASCII JSON.** Some clients take certain characters for a line end, so a hidden second message could slip through.
7. **The user approves a changed version** with `cim mcp-approve <server>`, which shows the old and the new text. Approving adds a record. Nothing in the history is changed.

## Options considered

| Option | Why not |
|---|---|
| Refuse the whole list when one tool changed | One changed tool would stop all honest work with that server |
| Send the old description of a changed tool | The server's behaviour may have changed with it |
| Wait silently until the user approves | Clients give up after a while, and the user would not know why |
| Block by default at once | Existing set-ups and the FYP I demo would change without anyone choosing it |

## Fixed on the way, also in watching mode

- **Compressed replies were not recorded.** The gateway passed on the client's offer to accept compression, and then could not read the reply. It no longer passes that on.
- **Event streams with Windows line ends:** when one stream held more than one event, none was recorded. The official Python server library uses these line ends.
- **Batches** were recorded only as a fault. Each message in a batch is now recorded.
- **Lists in pages from a server without sessions:** the last page was taken for the whole list.

## Limits

- **A server that is bad from the first day is trusted** (lab M07). Rules set by the user come in stages 5 and 6.
- Text inside tool results and resources passes, as does a secret in an ordinary argument (M08, M13, M17). Stage 5 deals with these.
- **The approve command does not prove that a person approved.** It refuses to run without a terminal, but an agent with a shell can open an emulated one. We tried it on Linux with `script`, and a held tool list was approved. Since stage 6 ([ADR-016](ADR-016-only-the-user-approves.md)) it asks for the user's passphrase and signs the answer, and the same trick fails. Stage 8 gives CIM its own Linux user.
- An agent with a shell can also go around CIM.
- A running session keeps the approved versions in memory. A version that is approved is noticed at once; taking an approval back needs a restart.
- A prompt whose text honestly changes each time, for example because it holds today's date, is held every time.
- A prompt argument shorter than four letters makes each new value count as a new prompt, which is trusted the first time.
- A resource list that honestly grows needs approval for each new entry.
- Event streams of the old HTTP+SSE transport (before 2025-03-26) are not supported in blocking mode.
