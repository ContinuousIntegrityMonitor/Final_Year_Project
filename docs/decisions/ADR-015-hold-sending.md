# ADR-015: hold sending after a private read

- **Date:** 29 December 2026
- **Status:** Proposed. Shared code, so it needs Fasih's approval before merge.
- **Task:** T-29 part 2, stage 5 of [`FYP2_BUILD_PLAN.md`](../FYP2_BUILD_PLAN.md)
- **Code:** `src/cim/mcp/sending.py`, `src/cim/common/places.py`, `src/cim/common/known.py`
- AI-drafted, 2026-12-29; not yet verified by H or F.

## Problem

Stage 2 holds changed tools, and stage 3 gives all CIM processes the same rules and the same session mark. Nothing uses the rules for MCP calls yet, so a tool that is approved and unchanged can still send private data anywhere.

## Decision

1. **A third mode, `enforce`.** It does everything `block` does and also applies the rules. It is separate because without a rule every tool is held, and until stage 6 rules are written by hand.
2. **Order of checks** for each message from the client:
   1. A known password or key in it is held, whatever the place. A key that a server needs belongs in its settings, not in a call.
   2. No rule, a changed tool, a place that is not approved, or sending after a private read is held. `policy.decide` (ADR-013) decides this.
3. **The mark is written before a reading call goes out**, not when its reply arrives, because a server can also send data in progress messages. If the mark cannot be written, the call is refused.
4. **What marks the session:** a tool with the role `reads_private`; a private file named in the arguments; a known key in anything a server sends.
5. **A call that names a private file counts as marked at once**, because it can read and send in one step.
6. **Where a call goes:**
   - An address, or a host or recipient in a field made for one, is a place.
   - A link inside a longer text counts only for tools that run code, or for sending tools after a private read. Otherwise nobody could save a note with a link in it.
   - After a private read, a remote server is itself a place, because it receives whatever it is asked.
   - An address that two programs could read differently is never approved.
7. **Requests other than tool calls** (reading a resource, filling in a prompt, unknown methods) use the rule for the whole server.
8. **Known keys** come from environment variables with names such as `..._TOKEN` and from the usual key files. They are read once, when CIM starts, and kept in memory only. No copy or hash is written.
9. **Disguises that are undone**, up to three layers: Base64, hex, percent-encoding, HTML and `\u` escapes, added spaces or dashes, capitals, reversed text, and a key split over several fields.
10. **The record holds no sent data.** It names the tool, the end of the host name (its start can carry data) and the name of the variable or file a key came from.

## Options considered

| Option | Why not |
|---|---|
| Decide by content only | Encrypted or reworded data is not recognised (test `test_encrypted_and_reworded_data_is_not_recognised`) |
| Allow a known key to an approved place | The plan leaves this open. Sending a key in a call is rarely right, and holding it is the safe choice |
| Count every link in every text as a place | Honest notes and issues with links would be held |
| Keep hashes of keys on disk | Short passwords can be guessed from a hash |

## Limits

- **Encrypted, compressed or reworded data is only stopped by the session mark**, not by the content check. Base32 and zip are not decoded.
- **An approved place can still receive stolen private data** that is not a known key.
- **A place in a field CIM does not know**, such as `channel` or `repo`, is not seen. After a private read the call is then held as "place not known", unless the same call also names an approved place. Then it passes. `fixed_places` has the same gap: it is the user's word, not a check.
- **A local server's own network use is not seen.** Stage 8 (sandbox) covers that.
- **The mark does not end by itself**, so honest sending to a new place stays held until the user approves it.
- Attack 3 (too much data in a report) is not covered. It needs a limit on the number of records.
- Keys that change while CIM runs are not noticed until it restarts.
- Only the first 256,000 characters of a message are decoded. All of it is searched for the plain key.
