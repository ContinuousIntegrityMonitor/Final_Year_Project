# ADR-010: FYP II direction, scope and safe failure

- **Date:** 29 December 2026
- **Status:** Proposed. Becomes "Accepted (team)" when Hamza approves the build plan. Fasih reviews it in the pull request.
- **Decided by:** Hamza, on the evidence below. **The advisor was not consulted.** On 29 December 2026 Hamza said the advisor is not available and that the team decides on evidence. Do not describe any item here as approved by the advisor.
- **Evidence:** [`FYP2_MCP_RESEARCH.md`](../FYP2_MCP_RESEARCH.md), [`FYP2_PLAN.md`](../FYP2_PLAN.md), [attack lab](../results/FYP2_attack_lab.md)
- AI-drafted, 2026-12-29; not yet verified by H or F.

## Decisions

| # | Decision | Why (evidence) | What would change it |
|---|---|---|---|
| 1 | **Main goal: stop leaks split between tools and skills** | Split attacks leaked in 122 of 240 runs, and every part passed its scanner ([2612.41397](https://arxiv.org/abs/2612.41397)). Our lab: 0 of 44 attacks blocked | A rival stops all five split pairs and honest work still finishes |
| 2 | **The main result is a measurement**, not a claim to be first | agent-firewall, Pipelock and Flowsh already do parts of this. We found no public test of all routes | - |
| 3 | **CIM blocks; it no longer only alerts** | The one live defence in that paper left 65 of 150 runs leaking, against 76 without it. In 60.7% of server and application pairs nothing forces an approval ([2611.02527](https://arxiv.org/abs/2611.02527)) | Honest work falls too far in the pilot |
| 4 | **Rules by role** (reads private data, brings outside text, sends, changes, runs code) | 31% of reports in a 10,121-server scan needed several tools together ([2611.36552](https://arxiv.org/abs/2611.36552)) | - |
| 5 | **Safe failure:** in blocking mode, changed or unapproved items, and sending after a private read, are held when CIM's check fails. Changes part of ADR-004. Watch-only mode still lets everything through | Four lab attacks hid from CIM by sending data it could not read (M19 to M22) | - |
| 6 | **Use an existing sandbox (`srt`)**, Linux and WSL2 first. No sandbox means the server does not start | The official MCP guide recommends sandboxing local servers. Writing our own is too much work for two people | `srt` fails our tests; then use bubblewrap directly |
| 7 | **Keep fine-tuning as a small, measured experiment.** It drafts rules and never grants access | The advisor raised fine-tuning, so it stays. About 50 examples were enough on narrow tasks ([2612.05231](https://arxiv.org/abs/2612.05231)), but nobody has shown this for permissions. Hamza's PC has 8 GB of memory and no suitable graphics card, so training needs a free cloud GPU | It does not beat simple rules by the end of March: report that |
| 8 | **Postpone attestation (T-26, T-27)** | It proves CIM itself was not changed. It would stop none of the 44 lab attacks | Time left in April |
| 9 | **Drop the trust score (T-23). Use scanners only for comparison (T-19, T-20)** | All 48 attack pairs passed their scanners. One score hides which rule was broken | - |
| 10 | **Browser approval page now; desktop app and cloud later** | The approval step is needed for safety, a desktop window is not. A local tool also keeps private data off a server | The advisor or committee asks for them |

## Risk: differences from what the advisor said

On 2 December the advisor put these in FYP II ([ADR-008](ADR-008-fyp1-committee-date.md)): own Linux user, auto-disconnect, no bypass, desktop app, full attack evaluation and cloud.

- **Kept:** auto-disconnect (decision 3), own Linux user, attack evaluation, and no bypass as far as each agent allows.
- **Moved later:** desktop app and cloud (decision 10).

The committee may still expect the last two. **Recommended:** send the advisor a short email with this table, so there is a record that they were told, even if they do not answer.

## Limits to state openly

- An approved place can still receive stolen data.
- Until CIM runs as its own Linux user, an agent with a shell on the same account could try to approve its own rules.
- CIM cannot see inside a remote server.
