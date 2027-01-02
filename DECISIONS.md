# DECISIONS — Continuous Integrity Monitor (CIM)

Single index of architecture and process decisions. Detailed write-ups live under `docs/decisions/`.

| ID | Title | Status | Date |
|----|--------|--------|------|
| ADR-001 | Tooling (Python 3.12, uv, ruff, mypy, pytest, dual CI) | Accepted | 2026-10-03 |
| ADR-002 | Dual GitHub remotes (personal + org project repo) | Accepted | 2026-11-07 |
| ADR-003 | FYP I Dec scope (functional SEE path; product polish = FYP II) | Accepted | 2026-11-07 |
| ADR-004 | MCP proxy fails open in v1 (forward everything; alert on unparseable frames) | Accepted | 2026-11-08 |
| ADR-005 | Stdio proxy and HTTP MCP gateway (both transports) | Accepted | 2026-11-12 |
| ADR-006 | What the record hash covers: `ts`, `artefact_id` and the artefact row, with a version tag (S2) | Accepted; implemented (hash v2, Hamza, 2026-11-24) | 2026-11-24 |
| ADR-007 | Skills helper / monitor boundary (T-11): one user and a precise claim for FYP I; monitor and store as their own user for FYP II | Accepted (skills side; T-13 decision 8 pending) | 2026-11-24 |
| ADR-008 | FYP I ends in the first week of Dec (committee date); report, Missing Semester and repo collaborators move into FYP I; cloud waits for the advisor | Accepted (Hamza 2026-12-01; advisor 2026-12-02: research outline, cloud and the product items in FYP II) | 2026-11-30 |
| ADR-009 | One layout for `docs/` (design, reviews, coordination, report…) and `scripts/` (dev, demo, eval, lab), lowercase names; carried out after the FYP I presentation | Proposed (Fasih; needs Hamza) | 2026-12-02 |
| ADR-010 | FYP II direction, scope and safe failure: block, rules by role, session mark, existing sandbox, small model experiment, attestation postponed | Accepted by Hamza; advisor not consulted; Fasih's review open | 2026-12-29 |
| ADR-011 | Write each MCP call to a small file before forwarding it, without argument values; save leftovers at the next start; a missing record table is damage | Accepted for `mcp/`; shared parts need Fasih | 2026-12-29 |
| ADR-012 | MCP blocking mode: check before passing on, first version trusted, changes held until approved, fails closed; watching stays the default | Accepted by Hamza (build plan); advisor not consulted; Fasih's review open | 2026-12-29 |
| ADR-013 | One rules file beside the store and one session mark in a small SQLite file, checked before each action; the mark ends only when it is ended; unreadable counts as marked | Proposed (shared code; needs Fasih) | 2026-12-29 |
| ADR-014 | An agent hook (`cim-hook`) checks the agent's own reads, writes and commands with the shared rules and mark; a private read marks first, then the step is judged; an error refuses in blocking mode | Proposed (shared; needs Fasih) | 2026-12-29 |
| ADR-015 | Third mode `enforce`: hold MCP calls outside the rules, sending after a private read, and known keys; the mark is written before the reading call goes out | Proposed (shared code; needs Fasih) | 2026-12-29 |
| ADR-016 | Only the user can approve a rule: the rules file is a proposal, and what counts is an answer signed with the user's passphrase; the approval page is separate from the dashboard | Proposed (shared code and contract; needs Fasih) | 2026-12-29 |
| ADR-017 | Three-way check: compare what the user approved, what a tool declares and what it does; a declaration never allows anything, hidden actions are blocked, unused permissions are offered for removal | Proposed (shared code; needs Fasih) | 2026-12-29 |
| ADR-018 | Local MCP servers run from CIM's own approved copy, in the `srt` sandbox, with placeholders for keys; an update waits, and a rollback approves the old files, tools and rules again | Proposed (shared code and contract; needs Fasih) | 2026-12-29 |
| ADR-019 | Closed room: a command gets private files or the internet, never both (Linux); one list of held steps, answered once at the end and each yes used once; a limit on records per answer; the report "What happened?" | Proposed (shared code and contract; needs Fasih) | 2027-01-02 |
| ADR-020 | Show why CIM calls something unusual or the same as before, for every tool and skill, from data it already records; "Looks normal" becomes "Same as before" | Proposed (Hamza approved building it; Fasih's review open) | 2027-01-02 |
| T-13 §10 / decision 7 | MCP `--config`/`--server`; gateway TOML↔JSON auto-detect; session + heartbeat under `<store>.run/`; accept Fasih server/gateway keys | Accepted (Hamza coded) | 2026-11-25 |
| FYP II direction | Stop attacks split between skills and MCP tools, with plain-word rules the user approves; model drafts permissions only ([`docs/FYP2_PLAN.md`](docs/FYP2_PLAN.md)). An ADR follows once agreed | Proposed (Hamza agreed 2026-12-29; needs Fasih and the advisor) | 2026-12-29 |
| Fail-safe holding | Hold changed or unapproved items, and sending after a secret was read, when CIM's own check fails; changes part of ADR-004 | Proposed; needs an ADR (both) | 2026-12-29 |

## Hamza's choices of 2 January 2027

Fasih can object to each of them in the pull requests.

| Choice | Why |
|---|---|
| Stage 10 holds the closed room, one list at the end, the record limit, the report and small fixes | They deal with what test F2 showed: honest work was stopped, and too much data leaked ([ADR-019](docs/decisions/ADR-019-closed-room-and-one-list.md)) |
| Checking every order of events, money limits, and records of what a skill does inside wait for Fasih | They change shared code or the skills side |
| Other languages, voice, undo, tools on web pages and a mark for each helper agent come later | The main goal of FYP II comes first |
| Visible reasons now, Defender scan not now | The reasons repair a weakness of the page. A scan mostly repeats what Windows does already |
| Keeping the agent from reading CIM's records is a question, not built | The hook is shared code |
| No change to Fasih's skills code. Faults there are described with a suggested fix | It is Fasih's territory |

## Working rules (stable)

- Territory: `src/cim/mcp/` = Hamza; `src/cim/skills/` = Fasih; `common/` = joint (PR + both review).
- Branches: `tXX-slug`; PR titles: `T-XX: …`; no force-push to `main`.
- **Read the rules before anything that puts data on GitHub** (Hamza, 2 January 2027): a push, a new or changed pull request, a comment. Every time, read this section and points 4 to 7 at the top of `CONTEXT.md`, and check the change against them first.
- **Nothing we publish says that AI did the work** (Hamza, 2 January 2027): no such comment in code or documents, no such line in a commit, and none in the text of a pull request. The "AI-drafted" labels that documents already carry stay, and so does rule G2 of the plan, which asks for them (Hamza's answer, same day). Do not remove them, and add no new ones.
- **Never delete a database** (Hamza, 2 January 2027). This includes CIM's record store and everything beside it. Do not empty or overwrite one either. Move it aside or make a copy instead. Tests may only remove temporary stores that they made themselves.
- **Ask the user before creating anything on a paid or shared service** (Hamza, 2 January 2027), every time: a container, server, database or other resource on AWS or a similar service. Say what it is, what it may cost and how to remove it, and wait for the yes.
- No AI tool as author, committer, or co-author on any commit. Enforced by `scripts/check_ai_coauthor.py` in ci-push and merge-gate (full history) and by `tests/common/test_no_ai_coauthor.py`.
- Progress truth: `progress/tasks/T-XX.md`; history: `history/entries/`.
- Agent skills for this workspace: copied under `.agents/skills/` (gitignored bodies); names listed in `docs/SKILLS_MANIFEST.txt`.
- Joint review queue for Fasih / Claude: [`docs/FASIH_REVIEW.md`](docs/FASIH_REVIEW.md).
- Do not merge T-06 until Fasih approves; Hamza stacks T-07 and T-09 on the T-06 branch meanwhile.
- Schema changes in `src/cim/common/schema/` need both members; Hamza files requests in `docs/FASIH_REVIEW.md` instead of editing alone.
