# ADR-020: show why CIM calls something unusual or the same as before

- **Date:** 2 January 2027
- **Status:** Proposed. Hamza approved building part A. Part B belongs to the skills side and waits for Fasih
- **Task:** T-34
- **Code:** `src/cim/dashboard/evidence.py` (the facts), `reasons.py` (the sentences), `page.py`; `observation_of` and `kept_out` in `src/cim/mcp/alert.py`

## Problem

CIM compares a tool or skill only with its own past. A skill that sent data to the internet in **every** use never differed from its past, so there was no alert (known miss K2, `docs/results/T18_known_misses.md`), and the dashboard said "Looks normal". An alert named what was unusual, but not what is usual or how CIM decided.

## Decision

1. **Every tool and skill has "Why CIM says this",** also when nothing is wrong. It shows whether its files or description changed, what is usual for it ("in 30 of 30 uses"), and a table with each measure: before, this use, the result and the score.
2. **"Looks normal" is now "Same as before",** because that is all CIM knows. "Safe" is never written.
3. **Contact with the internet is shown without a click** for a skill, with the question whether its job needs that. Home names these skills too. This is information, not an alert.
4. **Only what is already recorded is used.** No new data and no change of the record format. CIM stores a score only with an alert. For a quiet use, the dashboard runs the same shared scorer over the same earlier uses. A test checks that this gives exactly the recorded scores.
5. **Uses that raised an alert do not count as usual,** as in the scorer, and the page says how many there were.
6. **What CIM did not see is worded that way:** "CIM did not see it contact the internet". For MCP tools the page says that CIM sees the messages, not what the provider's program does.
7. **Facts come first and scores last.** A reader can check "30 of 30 uses", but not "10.0".
8. **Reasons are for the user.** They are on the dashboard only. The agent's refusals did not change.

## What CIM compares

| Skills | MCP tools |
|---|---|
| Changed files | Changed description or parameters |
| Programs started, places written, addresses contacted | Kind of information given, and what it looks like |
| How many programs, different programs, places and addresses | How the call ended, and the size of the answer |

A new value scores 10.0, a number scores by how far it is above its average, and 4.0 raises an alert. CIM starts judging after 30 uses.

## Not done, and why

| Idea | Why not now |
|---|---|
| Which program started which, and which files a skill reads (part B) | Needs new records on the skills side: [question 3 for Fasih](../FASIH_ASK_2027-01-02_every_order_and_money.md) |
| Looking inside an MCP server's program | CIM does not watch it today. Later |
| An alert for every skill that uses the internet | Many skills need it. People stop reading warnings that are usually wrong |
| Scan by Windows Defender | Put off: it repeats what Windows does, and misses skills that hold only harmful instructions (question 4) |

## Limits

- The page cannot tell whether a habit is right. It shows the habit, and the user has to judge it.
- "This computer or your own network" is one kind of address in the records, so the page cannot separate the two.
- A file name such as `notes.txt` looks like a web address to CIM's measure. So the page says "a web address or file name".
- An agent that can open the dashboard or read CIM's records can read the reasons too. This was so before; question 5 for Fasih is about closing it.
- Tried with made-up records in the cloud only: not on Windows, and not with outside users.
