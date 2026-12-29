# Test failure log

One entry for each test that really failed: why it failed, what we did, what fixed it, and how we know it works again. Newest first; the numbers never change. A cause is called **proven** only when we could switch the failure on and off. Otherwise it says **suspected** or **unknown**.

AI-drafted by Hamza's assistant; not yet verified by H or F.

## 6. The chain check could call a healthy store broken (29 December 2026)

| | |
|---|---|
| **Found by** | A stress check on stage 1 code (`3e01cac`), not by a failing test of the suite |
| **What it said** | `record references a missing artefact row`, in 638 of 6,624 checks made while another program was adding records |
| **Cause** | **Proven:** `verify_chain` read the records and then counted them in a second step. A record added in between made the two numbers differ. The store itself was fine |

**What we did next.** Both steps now happen in one read transaction, so they see the same moment. `cim verify-chain`, `cim status` and the dashboard all use this check.

**Proof that it works.** With the fix, 0 of 3,917 checks in the same stress check were wrong. A new test adds a record at exactly that moment, so it fails every time without the fix: `test_the_chain_check_is_not_confused_by_a_record_added_meanwhile`.

## 5. One of four programs could not write to the store (29 December 2026)

| | |
|---|---|
| **Test** | `tests/common/test_store.py::test_four_processes_writing_at_once_keep_the_chain_whole` |
| **Failed on** | Linux (WSL2, Docker), commit `33bc7d4` (stage 2): 707 passed, 1 failed, 1 skipped |
| **Cause** | **Proven** (see below). Stage 2 had not changed the store code; the weakness was there before |

**What we saw.** One of four programs stopped with `sqlite3.OperationalError: database is locked`, raised at `BEGIN IMMEDIATE`. It had waited 30 seconds for its turn. It was not a stuck test (33 seconds in total), and no record was damaged.

**Why it failed.** SQLite does not serve waiting programs in turn. A waiting program looks for a free lock only every 0.1 seconds. Programs that write without a pause leave gaps far shorter than that. When each write is slow, as on this PC's disk, one program can miss every gap until it gives up.

**Evidence.** Three programs write without a pause and hold the lock for 0.06 seconds each time. A fourth wants its turn, again and again, for 22 seconds (Linux, same PC):

| Code | Turns the fourth program got | Longest wait | Writes by the three others |
|---|---|---|---|
| Before | 1 | 24.7 s | 97, 282 and **0** |
| After, first run | 11 | 5.0 s | 120, 119, 67 |
| After, second run | 18 | 4.3 s | 91, 95, 116 |

The failed test alone on this PC, three times per version, one at a time:

| Version | Result | Time per run |
|---|---|---|
| Stage 1 (`3e01cac`) | **1 of 3 failed**, "database is locked" | 37.7, 18.7, 33.0 s |
| Stage 2 as it was (`33bc7d4`), same store code | 3 of 3 passed | 20.8, 19.5, 37.3 s |
| With the fix (`c628429`) | 3 of 3 passed | 4.5, 29.5, 22.2 s |

Three runs are too few to prove the fix; the table above does that. They do show that stage 2 is not the cause. A separate check on another Linux machine, on stage 1 code, failed only when each save was made slow: 0 of its runs at 20 and 50 ms, 1 of 4 at 80 ms and 3 of 4 at 100 ms.

**What we did next.** We did not raise the time limit or change the test. A waiting program now looks for the lock every 0.5 to 2 milliseconds, at irregular moments (`BaselineStore._begin`). Looking every 1 to 5 milliseconds was tried first; the longest wait was then 8.9 seconds. A new test, `test_a_writer_gets_its_turn_between_writers_that_never_pause`, covers this.

**What remains.** This is a better chance, not a queue. Under constant writing by several programs a wait of some seconds is still possible, and after 30 seconds the program still gives up. MCP calls are then kept in the journal (ADR-011).

## 4. GitHub's check failed on the import order (29 December 2026)

| | |
|---|---|
| **Check** | `push-gate`, step "Ruff lint", on branch `t09-no-lost-records` |
| **Failed on** | GitHub, commit `896d1b9`: one error, `I001` in `scripts/live_t16_stdio.py`. The tests did not get to run |
| **Cause** | **Proven:** the commit hook used ruff 0.9.10, the project and GitHub use 0.16.10, and the two sort these imports differently. The hook "fixed" a correct file when it was committed |

**What we did next.** The hook in `.pre-commit-config.yaml` now uses 0.16.10 as well, and the imports are back in the order that version wants. CIM's behaviour was never affected.

**Proof that it works again.** `ruff check .` reports the error with the old order and passes with the new one, and the hook now agrees with it.

**What remains.** When ruff is updated in `uv.lock`, the version in the hook must be changed too.

## 1. The live demo test did not find its alert (29 December 2026)

| | |
|---|---|
| **Test** | `tests/mcp/test_mcp_polish.py::test_demo_mcp_beat_live_stdio` |
| **Failed on** | Linux (WSL2, Docker), commit `233408a`: 563 passed, 1 failed, 1 skipped |
| **Fixed in** | commit `f7ff3b3` |
| **Cause** | **Proven** |

**What we saw.** The demo sends 37 calls through `cim proxy`. The last one holds a private address and must raise an alert. The store had no calls and no alert when the script looked. Run alone, the test passed 3 of 3 times.

**Why it failed.** The MCP client waits about 2 seconds after closing and then stops the proxy. On a slow PC, CIM has not saved everything by then. Since stage 1 ([ADR-011](decisions/ADR-011-journal-before-forward.md)) those records wait on disk and the next session saves them. `scripts/live_t16_stdio.py` read the store before any next session had started.

**Evidence.** We ran the demo in four conditions, looked at once, then started one more session. It failed 4 of 4 times, and nothing was lost:

| Condition | Calls saved when the demo looked | After one more session |
|---|---|---|
| Normal | 16 | 37 calls, 1 alert |
| Each save 0.3 s slower | 3 | 37 calls, 1 alert |
| Half a CPU core | 30 | 37 calls, 1 alert |
| 0.35 of a CPU core | 19 | 37 calls, 1 alert |

**What we did next.** We fixed the script, not the test's demands. When records are waiting, it now starts the next session itself, and it requires all 37 calls, which it did not check before. A new test makes saving so slow that the proxy is always stopped early: `test_live_stdio_finds_every_call_when_the_client_stops_the_proxy_early`.

**Proof that it works again** (Linux, `f7ff3b3`):

- Full suite: 565 passed, 0 failed, 1 skipped.
- The failed test, repeated: 8 of 8 at normal speed, 5 of 5 with saving 0.3 s slower, 4 of 4 with half a CPU core.
- The new test: 5 of 5.

**What remains.** After an early stop, an alert that was still waiting appears only when the next session starts. Until then `cim status` says that records are waiting. `scripts/lab/vm-mon/live-hexstrike.sh` reads the store just as early and has not been changed.

**A mistake of ours on the way.** The first set of repeat runs printed no counts, because the command hid pytest's summary line. We did not count those runs and repeated them with exit codes shown.

## 2. Three tests failed on an overloaded PC (29 December 2026)

The suite ran on Linux at the same time as the attack lab, before the stage 1 code existed.

| Test | What we saw | Cause |
|---|---|---|
| `test_demo_mcp_beat_live_stdio` | No alert in the store | Same demo as entry 1. In this older code the unsaved calls were really lost, which is what stage 1 fixes |
| `tests/common/test_watchdog.py::test_the_skills_watcher_beats_from_its_own_loop` | 3 heartbeats in 0.9 s, at least 6 expected | **Suspected:** the PC was too busy to run a beat every 0.1 s. Not proven |
| `tests/skills/test_skills_collector.py::test_corpus_benign_skills_are_quiet_and_suspicious_ones_are_not` | Failed once; the details were not kept | **Unknown** |

**What we did next.** We changed nothing for the last two. Both passed in the two later full runs (`233408a` and `f7ff3b3`), when nothing else heavy was running. They can fail again on a busy PC.

## 3. Three demo tests fail on Windows (29 December 2026)

| | |
|---|---|
| **Tests** | `test_demo_mcp_beat_shared_store`, `test_demo_mcp_beat_db_writes_into_another_store`, `test_demo_mcp_beat_live_stdio` in `tests/mcp/test_mcp_polish.py` |
| **Failed on** | Hamza's PC, Windows. They fail the same way on `main` at `bafcce9`, so stage 1 did not cause it |
| **Cause** | **Proven:** the Windows console cannot print some characters the demo uses (`UnicodeEncodeError: 'charmap'`) |

**What we did next.** With the setting `PYTHONUTF8=1` all three pass. The demo script itself was not changed, so without that setting they still fail on Windows. Linux is not affected.
