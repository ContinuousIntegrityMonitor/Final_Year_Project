# ADR-014: the agent hook

- **Date:** 29 December 2026
- **Status:** Proposed. Shared, so it needs Fasih's review.
- **Task:** T-24 part 1, stage 4 of [`FYP2_BUILD_PLAN.md`](../FYP2_BUILD_PLAN.md)
- **Code:** `src/cim/hook/`. It builds on stage 3 ([ADR-013](ADR-013-shared-rules-and-session-mark.md)).
- AI-drafted, 2026-12-29, updated 2026-12-30; not yet verified by H or F.

## Problem

`cim proxy` sees MCP calls only. An agent can also open a file, run a command or fetch a page by itself. If it reads a key that way, the proxy never knows and lets the next MCP call send it.

## Decision

1. Cursor and Claude Code start `cim-hook` **before** each step and after it. The hook uses the same rules and the same session mark as the proxy.
2. **Mark first, then judge.** A step that reads private data marks the session before it is allowed. The mark is read after that, so one command that reads a key and sends it is held.
3. **What marks the session:** a private path in a read, a search or a command; a folder that holds one, when it is packed or searched; a file added with `@`; a search result from a private file; a private key in any output.
4. **After a private read**, anything that can send is held: web fetch, web search, unknown tools, and every command that is not known to be harmless. Reading, editing and simple commands (`ls`, `cat`, `grep`, `git status`) go on.
5. **Before a private read**, the agent's own tools are not held, unless the user wrote a rule for them. Asking about every new website would stop too much honest work.
6. **A command is trusted only when it is understood.** `python x.py` is never called harmless. `curl` to an approved website passes only when every option is one that cannot send the data elsewhere.
7. **The agent may not change CIM:** its store, rules, `cim.toml`, or the settings that start the hook.
8. **When CIM's check fails, the step is refused** in blocking mode (ADR-010, decision 5). The agents themselves allow a step when a hook crashes, so the settings also need `failClosed` (Cursor) or `onFailure: "block"` (Claude Code).
9. **Files written after a private read** are listed in `<store>.run/carried.sqlite`. Reading one in a later session marks that session too.
10. The store gets an alert for each held step and each private read, without the command or path. It uses the existing contract (`monitor` artefact, component `agent-hook`).

11. **Loading a skill is allowed after a private read**, because it only gives the agent text. What the skill then runs is checked: its scripts as normal commands, and the commands inside its text through Claude Code's `PreSkillShellCommand`. That event needs Claude Code **2.1.332 or newer**. An older one shows a warning about it and runs those commands unchecked.

## Options considered

| Option | Why not |
|---|---|
| Answer "ask" instead of refusing | Cursor does not enforce "ask" in its general tool hook |
| Use the agent's own session number | The proxies are not told it, so they would not see the mark |
| Make it a `cim` command | Starting all of `cim` takes longer than the check |
| Treat every command as harmless unless something bad is found | That is how a script "slips through" in other tools |

## Limits

- **It cannot see inside a script.** `python x.py` that opens a key by itself does not mark the session. That needs Fasih's half, or a sandbox.
- A path that is built while the command runs is missed, unless the output looks like a private key.
- **MCP servers that do not go through CIM** are still not checked. The hook leaves MCP calls to the proxy and gateway.
- After a private read, honest scripts and tests are held until the user approves the program in a rule. This cost must be measured.
- **Point 9 can spread.** After one private read, every file the agent edits is listed, so later sessions that open those files are marked too. There is no way to take a file off the list yet.
- **A rule can approve a program, not a script.** Approving `python3` approves every Python script. Approving one script needs its digest in the rule, so that the agent cannot rewrite it afterwards. That changes the shared rule format, so it is a change of its own.
- **A skill can bring its own hooks** in the first lines of its file. Claude Code starts those by itself, so this hook does not see them. The skills side, which reads the file, can.
- The output of a command inside a skill's text is not seen, only the command.
- An agent on the same Linux user can still find ways to reach CIM's files. Running CIM as its own user (stage 8) closes that.
- Each step waits for the hook: about 120 ms, measured in a cloud container, not on our laptops. The 50 ms target in the plan is for MCP calls. Most of it is loading Pydantic.

## Sources

Tried on 30 December 2026 with the real Claude Code 2.1.358 on Linux in the cloud, with a stand-in for the model that played a fixed list of steps. The messages were understood, a skill loaded after a private read while the command inside it did not run, a file added with `@` and a `Monitor` command marked the session, and nothing ran when the hook itself was broken. **Cursor has not been tried yet.**

Read on 29 and 30 December 2026: [Claude Code hooks](https://code.claude.com/docs/en/hooks), [its tools](https://code.claude.com/docs/en/tools-reference) and [Cursor hooks](https://cursor.com/docs/hooks), which now forwards to docs.grok.com. The Cursor page was read as a summary only, so check its field names with a real run.
