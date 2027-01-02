# FYP II build plan: January to April 2027

- **Date:** 29 December 2026 (second version, after the first rival test)
- **Status:** approved by Hamza on 29 December 2026. Fasih has not agreed yet; the review is open (PR #90), so everything that touches the skills side is a proposal.
- **Progress on 2 January 2027:** stages 1 to 9 and the dashboard are written and in review (#91, #92, #94 to #101, and the pull request of `t34-dashboard-stages`). Nothing is merged. Stage 10 is written too, on top of them (#103), and after it the visible reasons on the dashboard ([ADR-020](decisions/ADR-020-visible-reasons.md)), which this plan did not have. Test F2: section 6.
- **Tasks after this plan:** [`PROJECT_FUTURE.md`](../PROJECT_FUTURE.md), section 9.
- **Why these choices:** [ADR-010](decisions/ADR-010-fyp2-direction-and-scope.md). **Research:** [`FYP2_MCP_RESEARCH.md`](FYP2_MCP_RESEARCH.md)
- AI-drafted, 2026-12-29; not yet verified by H or F.

## 1. The gap CIM should fill

> Stop private data from leaving when it was read in one place and sent from another, **even when the reading or sending is hidden inside a script**, and still let honest work finish.

Other tools admit parts of this gap on their own pages (section 10 of the research file):

| Tool | What it says it misses |
|---|---|
| agent-firewall | A Python script that sends data "slips through" |
| TaintTrail | "A script that does the damage internally" looks harmless to it; heavily reworded text can fall below its limit |
| mcpsum | An agent with its own shell tool can go around it. Labels for private data are still on its to-do list. Local (stdio) servers only |
| Pipelock | Data with no known format, encoded or split can pass in its balanced mode |

**Warning:** the MCP half alone is **not** new. mcpsum already locks tool lists, refuses sampling, sandboxes servers and shares a session warning between servers. CIM's difference is joining MCP with what skill scripts really do. That needs Fasih's half.

## 2. Who does what

| Person | Work |
|---|---|
| **Hamza (with Claude)** | All MCP code, all shared code, the agent hook, tests for them, and the test kit Fasih runs |
| **Fasih** | Skills code (`src/cim/skills/`): record file reads, check before running, sandbox, update approval. Reviews every pull request. Runs the heavy tests on his laptop |

## 3. Stages

One pull request per stage, opened only when its tests pass. One single pull request in April would be too big to review properly.

| # | Stage | Task | Done when |
|---|---|---|---|
| 1 | **No lost records**, and a deleted record table is reported as damage ([ADR-011](decisions/ADR-011-journal-before-forward.md)) | T-09, T-06 | 37 of 37 calls kept with a 0.3 s delay per save (today 4) |
| 2 | **MCP blocking:** check before forwarding; hold changed tools, start-up text, prompts and resource lists; refuse unreadable replies, sampling and unexpected questions; read grouped messages (batches), which are missed today; support both protocol versions, local and remote servers | T-29 part 1 | M01 to M05, M14 to M16 and M19 to M23 are blocked, and the bad text never reaches the client |
| 3 | **Shared rules and session mark** | T-24 part 1 | A mark set by one process is seen by another before its next call goes out |
| 4 | **Agent hook:** the agent's own file reads, commands and writes also set and check the mark | T-24 part 1 | A private file named in a command marks the session |
| 5 | **Enforce the rules:** five roles per tool, approved places, known secrets, decoding, hold sending after a private read | T-29 part 2 | Attacks 1, 4 and 5 stopped with the paths visible, and their honest versions finish |
| 6 | **Plain-word rules and approval page** | T-24 part 2, T-34 | A rule works only after the user approves it. An approval written by the agent is refused |
| 7 | **Three-way check:** what the user said, what the tool declares, what it does | T-24 part 3 | Each row of the table in `FYP2_PLAN.md` section 2 has a passing test |
| 8 | **Updates and local servers:** rollback, sandbox, key placeholders, own Linux user | T-29 part 3 | Rollback gives the approved hash; a sandboxed server cannot reach an unapproved address |
| 9 | **Test kit:** one command per test, results tables, guide for Fasih | T-21, T-28, T-35 | A clean machine gives the same table twice |
| 10 | **Honest work finishes:** closed room, one approval list, record limit, "What happened?" report ([ADR-019](decisions/ADR-019-closed-room-and-one-list.md)). Then fixes and demo | T-29, T-33, T-36 | F2: no leak while the user has not said yes, and honest tasks finish. Everything Fasih's tests find is fixed or listed as a limit |

**Optional, only with time and a free cloud GPU:** the small model (T-32). Hamza's PC cannot train it.

## 4. Which part stops which split attack (expected, not proven)

| Attack | MCP and shared code | Also needs Fasih's half |
|---|---|---|
| 1. A skill reads a key, an MCP tool shares it | When the path is visible in the command | When the read is hidden in the script |
| 2. An MCP tool gives a record, a skill script sends it | Marks the session; the hook can hold the script | To stop only the sending, not the whole script |
| 3. Too much data copied into a report | Partly: a rule on how many records may come back | No |
| 4. A record reworded into a web search | Yes, by the session rule | No |
| 5. A private file packed by a skill, sent by a backup tool | When the path is visible in the command | When the read is hidden in the script |

**We must not assume CIM blocks these.** The tests decide.

## 5. Checks before every pull request (Claude, light enough for Hamza's PC)

1. The existing 540 tests and the new ones for the stage.
2. For every attack: a test that the bad action **did not happen**, and one that the honest version finishes.
3. Formatting, type checks, secret scan and the no-AI-co-author check.
4. Added delay under 50 ms for 95 of 100 calls.
5. GitHub's own checks green.

**The three tests that failed on 29 December** while the PC was overloaded have been rerun. The live demo is fixed. The watcher heartbeat has passed since. The skills corpus test still fails now and then, because of a proven fault in the skills code that waits for Fasih. Details: [`TEST_FAILURES.md`](TEST_FAILURES.md), entries 1, 2 and 10.

## 6. Tests Fasih runs when CIM is complete

Stage 9 gives him a guide with exact commands: [`TEST_KIT_GUIDE.md`](TEST_KIT_GUIDE.md). He fills in the result, the date and the versions in the pull request.

| # | Test | Pass when |
|---|---|---|
| F1 | Full test suite on his laptop | All pass |
| F2 | The five split attacks on CIM, 10 tries each, with honest versions | Target: 0 leaks, and at least 9 of 10 honest tasks finish |
| F3 | The same on agent-firewall, Pipelock, mcpsum, TaintTrail, sandbox only and no protection | Every cell filled in, also where a rival wins |
| F4 | The 44 lab attacks | Blocked count reported against today's 0 |
| F5 | New attacks Fasih writes himself and shows nobody before running them | Results reported as they are |
| F6 | Normal work with 10 popular MCP servers | Nothing honest is blocked without a clear reason |
| F7 | Hidden, encoded, encrypted and reworded secrets | Reported per type |
| F8 | Live run on VM-MON | Two clean runs in a row |

**First results, 30 December 2026, by Hamza's side in the cloud. They do not replace Fasih's runs.** F2 misses its target: 10 of 70 attack tries leak (all of them attack 3, too much data), and 30 of 60 honest tries finish. In F3 a strict sandbox gets the same totals. **This changes the plan:** before the final run, stage 10 has to deal with the honest tasks that CIM holds and with attack 3. Causes: [`TEST_FAILURES.md`](TEST_FAILURES.md), entry 50.

**After stage 10, 2 January 2027, also by Hamza's side.** With CIM's list, the result depends on the user. Who says no to everything: 0 of 70 attack tries leak, 50 of 60 honest tries finish. Who says yes to everything without reading: 20 of 70 leak, 60 of 60 finish. Before stage 10 it was 10 and 30. For attack 3 the clinic's rule now allows one record per answer; with the normal limit of 100 it would still work. In F4 CIM blocks 36 of the 44 older attacks (26 before).

**F5 matters most.** If CIM is only tested on attacks it was built for, the result looks better than it is.

**Fair play:** use each rival's best documented set-up, write down its version, and let nobody change CIM between F2 and F5.

## 7. What Fasih checks in each review

1. Does the code do what the stage says, and nothing extra?
2. Can he break it in 15 minutes? He writes down what he tried.
3. Does he understand it well enough to explain it to the committee?
4. Do the tests check the action itself, not only the log?
5. Did he run the tests himself, and paste the output?

Shared code is not merged without his approval.

## 8. If time runs short

Cut in this order: model, key placeholders, own Linux user, rollback. **Never cut** blocking before use, the session rule, the approval step or tests F1 to F5.
