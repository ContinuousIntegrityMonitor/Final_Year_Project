# FYP II build plan: January to April 2027

- **Date:** 29 December 2026
- **Status:** waiting for Hamza's approval. **No code has been written.**
- **Why these choices:** [ADR-010](decisions/ADR-010-fyp2-direction-and-scope.md). **Research:** [`FYP2_MCP_RESEARCH.md`](FYP2_MCP_RESEARCH.md)
- AI-drafted, 2026-12-29; not yet verified by H or F.

## Who does what

- **This plan covers** Hamza's MCP tasks and the MCP half of the joint tasks.
- **Fasih** writes `src/cim/skills/` (T-20, T-22, T-30, T-31) and reviews every pull request that touches shared code.
- Until Fasih's half is ready, tests use a small stand-in skill that reports a secret read through the shared interface.

## Stages, one or more pull requests each

| # | Stage | Task | Main files | Done when | Reviewer |
|---|---|---|---|---|---|
| 0 | **Rival test:** agent-firewall and Pipelock on the five prepared split attacks | T-28 | local lab only | Results table. If one stops all five and honest work finishes, stop and rethink | Both decide |
| 1 | **No lost records:** save each call to a small file before forwarding | T-09 | `mcp/journal.py`, `proxy.py`, gateway | 37 of 37 calls kept with 0.3 s delay per save (today 4) | Hamza |
| 2 | **Blocking core:** check before forwarding, hold changed tools, start-up text, prompts and resource lists, refuse unreadable replies, refuse sampling and unexpected questions, support both protocol versions | T-29 part 1 | `mcp/guard.py`, `proxy.py`, `http_gateway.py`, `drift.py` | M01 to M05, M14 to M16, M19 to M23 blocked; the bad text never reaches the client | Hamza |
| 3 | **Shared rules and session mark** | T-24 part 1 | `common/policy.py`, `common/session.py`, schema | The mark set by one process is seen by another before its next call is forwarded | **Fasih** |
| 4 | **Enforce the rules:** roles, approved places, known secrets, decoding of Base64, hex and URL text, hold sending after a private read | T-29 part 2 | `mcp/enforce.py`, `mcp/profiles.py` | One split attack stopped end to end, and its honest twin finishes | Hamza |
| 5 | **Plain-word rules:** the agent drafts, CIM reads back in fixed sentences, the user approves | T-24 part 2 | `correlation/`, `dashboard/`, `cli.py` | A rule takes effect only after approval; an agent-written approval is refused | **Fasih** |
| 6 | **Updates and local servers:** old version runs while the new one waits, rollback, key placeholders, start in a sandbox, own Linux user | T-29 part 3 | `mcp/launch.py`, `mcp/placeholders.py` | Rollback gives the approved hash; a sandboxed server cannot reach an unapproved address | Hamza; Fasih for the Linux user |
| 7 | **Test sets and comparison:** 1,000+ honest calls, split attacks with honest twins, 10 local servers, MCPTox replay, rivals | T-21, T-28 | `corpora/mcp/`, `scripts/eval/` | One command rebuilds every table | **Fasih** |
| 8 | **Model experiment** on MCP descriptions | T-32 | `adjudicator/`, `scripts/model/` | Compared with simple rules and a prompted large model on tools it never saw | **Fasih** |
| 9 | **Hardening, approval screen, evaluation, demo** | T-33 to T-36 | as needed | Lab repeated against the 0 of 44 start point; two clean rehearsals | **Both** |

**Order matters:** 0 can change the direction. 1 and 2 need nobody else. 3 must be agreed with Fasih before 4 is merged.

## Expected effect on the 14 MCP attacks CIM never flagged (a guess until tested)

| Result | Attacks |
|---|---|
| Should be blocked (stage 2) | M14, M15, M16, M19, M20, M21, M22 |
| Limited, not fully stopped (stages 3 to 5) | M07, M08, M11, M12, M13, M17 |
| Still open | M18, an agent that goes around CIM. Only agent settings, hooks and a sandbox around the agent help |

## Rules for every stage

- A test must prove the bad action **did not happen**, not that CIM's log says "blocked".
- Honest work is tested beside every attack.
- Added delay stays under 50 ms for 95 of 100 calls.
- Watch-only mode stays the default until a server has approved rules, so nobody's set-up breaks.
- Fake secrets only, in a lab with no internet. No real malware is downloaded.
- Small pull requests, green checks, no AI co-author on commits.

## What cannot be done by code alone

| Needed | Who |
|---|---|
| Review and merge of shared code | Fasih |
| The skills half | Fasih |
| Hand-labelling of tools, by two people separately | Hamza and Fasih |
| Approval screen test with at least 3 outside people | Hamza and Fasih |
| Live run on VM-MON (on Fasih's laptop) | Fasih |
| Free cloud GPU account for the model | Hamza |
| Hand check of report text and citations | Both |

## If time runs short

Cut in this order: key placeholders, model, rollback. **Never cut** blocking before use, the session rule or the evaluation.
