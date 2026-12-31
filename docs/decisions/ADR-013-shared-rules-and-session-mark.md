# ADR-013: shared rules and the session mark

- **Date:** 29 December 2026
- **Status:** Proposed. Shared code, so it needs Fasih's approval before merge.
- **Task:** T-24 part 1, stage 3 of [`FYP2_BUILD_PLAN.md`](../FYP2_BUILD_PLAN.md)
- **Code:** `src/cim/common/policy.py`, `src/cim/common/session.py`
- AI-drafted, 2026-12-29; not yet verified by H or F.

## Problem

A split attack reads private data in one place and sends it from another. Each half runs in a different CIM process (a proxy per server, the gateway, the agent hook, the skill runner), and none of them sees both halves. They need the same rules, and a way to tell each other that private data was read.

## Decision

1. **One rules file**, `<store>.rules.toml`. Every process already knows the store, so every process finds it. A rule names a tool, skill or agent tool, its roles, its approved websites and the version that was approved.
2. **One function decides.** `decide(policy, action, marked=...)` is fixed code. In this order it holds:

   | Reason | When |
   |---|---|
   | `no_rule` | Nothing was approved for this tool or skill |
   | `changed` | Its version is not the approved one |
   | `send_after_private_read` | The session is marked, it can send, and a place is unknown or not approved |
   | `new_place` | Not marked, but a place is not approved |

3. **Running code counts as sending** after a private read. A script can hide what it sends, so the places it names do not help.
   - `fixed_places = true` means the user vouches that a tool contacts its listed websites and nothing else. Honest calls then pass after a private read, even if they name no place (a GitHub tool never names `api.github.com`).
   - `websites = ["*"]` allows any place, but only until private data was read. An empty list means none.
4. **The mark is on disk**, in `<store>.run/session.sqlite`. It is written **before** the private data is handed to the agent, and read before each action. The agent cannot send what it has not received, so no send that carries the data can come before the mark.
5. **The mark ends only when it is ended.** Stopping CIM or a server does not end it: an agent can restart a server and still remember what it read.
6. **When in doubt, marked.** A damaged, locked or vanished file counts as marked. If a mark cannot be written, the caller gets an error and must not hand over the data.
7. **The mark never holds the data**, only which tool or skill read it and which rule noticed.
8. **A session** is `CIM_SESSION`, or "default". An MCP client does not tell its servers which chat they belong to.

## Options considered

| Option | Why not |
|---|---|
| Put the mark in the evidence store | A save there checks the whole history and gets slower as it grows (ADR-011) |
| A text file that processes add lines to | On Windows two processes can overwrite each other's line. SQLite handles this on every system |
| A small server that holds the mark | One more program that can stop, and then nobody knows the mark |
| End the mark after some time | An attack only has to wait |

## Limits

- **Nothing uses this yet.** The proxy, the gateway, the hook and the skill runner are connected in later stages. Until then CIM blocks nothing new.
- Without `CIM_SESSION`, two chats on one store share a mark, so honest work in one can be held because of the other. That is the safe direction. There is no command to end a session yet, only `SessionMark.end()`.
- Two processes with different `CIM_SESSION` values do not share a mark. The variable must be set for all of them or for none.
- An agent with a shell on the same account can end the mark or edit the rules. Running CIM as its own user (stage 8) closes this.
- `folders` and `programs` are part of the format for the sandbox, but `decide` does not check them.
- `fixed_places` is a promise by the user. CIM does not check it; only the sandbox (stage 8) can.
- On Windows a network path (`\\host\share`) counts as private without being opened. Work on a network drive, or on WSL files from Windows, therefore marks the session.
- On Windows a private path without a drive, such as `/data/*`, counts on every drive. An allowed folder without a drive does not.
- A private path that starts with a folder name, such as `patients/*`, matches nothing. It has to be `*/patients/*`, or start with `/`, `~` or a drive.
- Known secret values are not in the format. They must not be written to this file.
- The rules file does not prove that the user approved it. Since stage 6 it is only a proposal, and callers use the signed rules instead ([ADR-016](ADR-016-only-the-user-approves.md)).
- A mark is not in the hash-chained evidence store. A record of it needs a new contract version.
