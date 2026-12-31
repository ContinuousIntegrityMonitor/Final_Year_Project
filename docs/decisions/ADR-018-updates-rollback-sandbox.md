# ADR-018: updates, rollback and sandbox for local MCP servers

- **Date:** 30 December 2026
- **Status:** Proposed. Changes the shared contract, `config.py` and GitHub's checks, so it needs Fasih's approval before merge.
- **Task:** T-29 part 3, stage 8 of [`FYP2_BUILD_PLAN.md`](../FYP2_BUILD_PLAN.md)
- **Code:** `src/cim/mcp/versions.py`, `sandbox.py`, `local.py`, `scripts/setup_cim_user.sh`
- AI-drafted, 2026-12-30; not yet verified by H or F.

## Problem

A local MCP server is a program with all of the user's rights. An update replaces its files, and the new code runs at the next start before anyone has looked at it. CIM checks its messages, not what it does by itself.

## Decision

1. **CIM runs its own copy.** `cim mcp-version <server>` copies the installed files to `<store>.versions/`, shows what is new and asks. Only the approved copy runs, so an update waits and the old version keeps working. The approval is signed with the user's passphrase (ADR-016).
2. **A version is its files and its command.** The digest is worked out from the copy and checked before every start.
3. **The command comes from `cim.toml`,** not from the program that starts CIM, because that may be the agent.
4. **Rollback is a new approval of an old copy.** The history stays. The tool list and texts approved with that version are approved again in the same step. Its rules follow the old tools, but stay as strict as they are today. If the old copy was changed, nothing is written.
5. **Approving or going back ends the server's running sessions,** because they remember the old approvals.
6. **The sandbox is `srt`.** It is built from the approved rules and starts closed: no websites, no home folder, no `/tmp`, no `/mnt`. A folder is writable only if a rule has the role `changes`. Private files inside an approved folder stay hidden. CIM finds them by the same rule as the proxy and the agent hook.
7. **The server gets few environment variables,** not CIM's whole environment.
8. **Keys are placeholders.** The server sees a made-up value. `srt` puts the real key in when the request goes to that key's website.
9. **Every problem means no start:** no approval, no `srt`, a changed copy, a damaged store, unreadable rules. CIM leaves the alert `mcp_not_started`, because most agents hide what a server prints when it fails. Without a store, or with a damaged one, it writes nothing.
10. **CIM as its own Linux user** is optional. The agent may then start approved servers, but cannot approve, change the rules or read the keys.

This applies only to servers with a `[mcp.servers.<id>.local]` section. Others start as before.

## Options considered

| Option | Why not |
|---|---|
| Compare the installed files with a digest and refuse a changed one | An update would stop the server until someone approves it |
| Ask the package manager for the old version | It may be gone from the registry, and other packages may resolve differently |
| Hide known private folders, leave the rest open | One forgotten folder is a leak. On WSL2 the whole Windows disk is under `/mnt/c` |
| Our own bubblewrap profile | ADR-010 decided for `srt` unless it fails our tests. It passed |
| Our own key swapping in the proxy | The agent never sees a server's key. The server does, and only `srt` sits between it and the website |

## Limits

- **Linux and WSL2 only.** Tested on Ubuntu 24.04 in the cloud and, on an earlier version, under WSL2 on Hamza's laptop. Ubuntu 24.04 and later can block it: a kernel setting, or the AppArmor profile `bwrap-userns-restrict`, which Ubuntu 26.04 installs and which takes from `srt` a right it needs. CIM then says that the sandbox cannot start, and does not run the server. Lifting either limit weakens the whole computer a little, so the user decides.
- `srt` is a preview. Tested with 0.0.84; repeat the tests before using another version.
- **An approved website can still receive stolen data.** It could also send a real key back in its reply.
- All tools of a server share one sandbox, so one tool can use a website or folder approved for another.
- Programs are not limited: `srt` cannot do it, so `programs` in a rule has no effect here.
- **Private files are looked up once, when the server starts.** Until its next start, the server can read:
  - a private file or folder that is new in an approved folder;
  - a private file that was hidden, once a program saves it by putting a new file in its place, as many editors do.

  A private folder that was there at the start stays hidden, with everything new in it. The server cannot rename or move what is hidden. So keep private files in a private folder, or outside the approved folders. Closing this needs either a file system layer that checks every opening, or CIM looking again while the server runs and stopping it, which leaves a short gap.
- A rule for every website (`*`) stops the start, because `srt` cannot open every website. Browser and fetch servers need a list of websites.
- `npx`, `uvx` and `docker` fetch code at each start, so they are refused. Install the server into a folder instead.
- `.git` and `__pycache__` are not copied. Python or Node themselves are not part of a version when they belong to the system.
- `srt` does not tell CIM which folders and websites a server really used, so the three-way check (ADR-017) sees only the calls.
- Old copies are never deleted. The two real servers we tried took 37 MB each.
- Rollback brings back program files, not data the new version already changed.
- New files and the tools they offer are two questions. In blocking mode the tools stay held until `cim mcp-approve`.
- Prompt texts approved only for the newer version stay approved after a rollback.
- After a rollback, the newer version's tool list can still be listed as waiting. Do not approve it: it would block the tools of the version that runs.
- **Without its own Linux user,** an agent with a shell cannot sign an approval, but it can delete or replace the store, the passphrase file or CIM itself.
- **With its own user,** the user must open project folders to CIM (`setfacl`), and the agent hook can no longer write the session mark directly. That needs a small command like `cim-server` (open).
