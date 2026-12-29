# ADR-011: write each MCP call to disk before it is forwarded

- **Date:** 29 December 2026
- **Status:** Accepted for `src/cim/mcp/` (Hamza approved the build plan on 29 December 2026). Fasih reviews the shared parts.
- **Task:** T-09, stage 1 of [`FYP2_BUILD_PLAN.md`](../FYP2_BUILD_PLAN.md)
- AI-drafted, 2026-12-29; not yet verified by H or F.

## Goal

FYP II stops private data that is read in one place from leaving through another. Those decisions depend on CIM's record of what happened, so **CIM must not lose a call**. This stage comes first for that reason.

## Problem

`cim proxy` forwards a call at once and saves it later, on another thread. When a session closes, the standard MCP client waits about 2 seconds and then stops the proxy. Calls and alerts still waiting are lost without a warning. In our test with a 0.3 second delay per save, 4 of 37 calls were kept.

## Decision

1. Every event is written to a small file, `<store>.run/journal/`, **before** its message is forwarded. The store is filled from the queue as before.
2. A call is also written when it is **sent**. If CIM is killed before the reply, the call is recorded as `timeout` and not forgotten.
3. When a session ends normally and everything is saved, the file is deleted.
4. If CIM is killed, the file stays. The next proxy or gateway that uses the same store saves what is left, with the original times and session number.
5. **No argument values go in the file**, only their shape and kinds, exactly what the store already keeps. Otherwise CIM would write passwords to disk.
6. A file belongs to a running session while that session holds a lock on it, so two sessions never save the same file.
7. `cim status` says when records are still waiting, and does not call such a store clean.

## Options considered

| Option | Why not |
|---|---|
| Save to the store before forwarding | Each save checks the whole history and gets slower as the store grows. Every call would wait |
| Wait longer when closing | The client decides when to stop CIM, not CIM |
| Use the process number to see if a session is alive | Numbers are reused, and differ inside containers |
| Force each write onto the disk (`fsync`) | Protects against power loss too, but slows every call. A killed process does not lose data without it |

## Limits

- A power cut can still lose the last moments.
- After CIM is stopped early, an alert among the waiting records appears only when the next session starts. Until then `cim status` says that records are waiting.
- If the disk is full, CIM says so and keeps forwarding (ADR-004). Stage 2 decides what blocking mode does then.
- An event that was saved just before a kill may be saved twice if it is an alert or a tool list. Calls are never saved twice.
- Someone with the user's account can edit the file, as with the store. Running CIM as its own user (stage 8) closes this.

## Second fix, shared code

If someone deletes CIM's record table, opening the store creates an empty one, and `verify-chain` says "ok (0 records)". Fasih's side reported this on 3 December. A store that has some of its tables but not all is now reported as damaged. Tables are created in one step, so two programs opening a new store at once are not mistaken for damage. A store where **all** tables were deleted still looks new; `--min-count` and `--expect-tip` catch that.
