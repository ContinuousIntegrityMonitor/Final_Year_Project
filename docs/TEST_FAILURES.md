# Test failure log

One entry for each real failure: why it happened, what we did, what fixed it, and how we know it works again. Newest first; the numbers never change. A cause is called **proven** only when we could switch the failure on and off. Otherwise it says **suspected** or **unknown**.

AI-drafted by Hamza's assistant, 29 December 2026, last updated 2 January 2027; not yet verified by H or F.

## Overview, 2 January 2027

**How to read this file.** The first tables show the newest results. Then comes one list of all failures, 1 to 69, with cause, fix and state. Below it, each failure has its own entry with the details and the proof. Of the 69, **two wait for Fasih (entries 10 and 41)**, and entries 50 and 52 are limits that stay.

**Newest: stage 10, the pull request that holds everything**

| Where | Code | Passed / failed / skipped |
|---|---|---|
| Hamza's laptop, Windows, without the skills tests | `458b8fb` | 1,312 / 1 / 102. The one was a wrong test (entry 68); it passes with `90f6bd7` |
| Hamza's laptop, Linux, every test at least once | `458b8fb` | 1,597 / 0 / 0 |
| Cloud, Linux, in one go | `90f6bd7` | 1,559 / 0 / 40 |
| GitHub's checks | `350aa56` | 1,596 / 0 / 0. Only documents changed after it |

After `458b8fb` the code changed once more, for entry 69. On the laptop, only the failed test and the delay were repeated with it. Stage by stage, with the attack test and the delays: [`docs/results/FYP2_stage10_laptop.md`](results/FYP2_stage10_laptop.md).

**Before stage 10, the same day.** Every test that had failed or been skipped was run again on Hamza's laptop, on the newest version (all stages and the dashboard, `b530aab`, and today's fixes on top of it).

| Run | First result | After today's corrections |
|---|---|---|
| Windows, every shared and MCP test file | 1,183 passed, 15 failed (entry 61), 75 skipped | The 15 pass |
| The 75 tests that Windows skips, in Linux | All passed | |
| The skills tests, in Linux with systemd and strace, which the cloud lacks | 182 passed, none skipped | |
| The whole-pipeline test, in Linux | | 5 of 5 runs passed (entry 41) |
| The rest of the suite, in the Linux container | 10 sandbox tests failed (entry 62) | The 10 pass |
| The added delay on battery with a busy disk, Windows | Old version failed 3 of 3 runs | Passed 3 of 3 runs (entry 59) |

**Why Windows skips 75 tests:** 44 use a stand-in agent or paths that need `sh`. 22 test the sandbox, which exists only on Linux. The other nine need something Windows does not have or a special way to start: links, named pipes, the executable bit, the `script` command, the closed lab (2), the systemd unit, a git checkout and coverage switched on.

**Later that day, everything once more: every test, code `1396e9d`, in one go on each system.** A test is counted at the stage that added it.

| Stage | Windows: passed / failed / skipped | Linux: passed / failed / skipped |
|---|---|---|
| Before stage 2, with the skills side | 393 / 0 / 3 | 578 / 0 / 0 |
| 2, block changed MCP tools | 150 / 0 / 0 | 150 / 0 / 0 |
| 3, shared rules and session mark | 71 / 0 / 0 | 71 / 0 / 0 |
| 4, agent hook | 86 / 0 / 36 | 122 / 0 / 0 |
| 5, hold sending | 148 / 0 / 7 | 155 / 0 / 0 |
| 6, rules and approval | 128 / 0 / 2 | 130 / 0 / 0 |
| 7, three-way check | 120 / 0 / 0 | 120 / 0 / 0 |
| 8, updates and sandbox | 28 / 0 / 25 | 53 / 0 / 0 |
| 9, test kit | 25 / 0 / 2 | 27 / 0 / 0 |
| Dashboard | 60 / 0 / 0 | 60 / 0 / 0 |
| **All** | **1,209 / 0 / 75** | **1,466 / 0 / 0** |

- An earlier run of the same day had one failure on Windows. It is entry 63, and these numbers are from after its fix.
- **Linux:** 1,451 tests passed in one go in the container. The other 15 need tools or a switch that this run does not have: 14 passed in Ubuntu, and one passed when coverage was switched on.
- **The skills tests were not counted on Windows.** They are written for Linux. On Windows their shell scripts start the laptop's Linux in the background, which used up the memory, so the run was stopped twice. Several had failed by then. [`docs/setup/wsl-tests.md`](setup/wsl-tests.md) says to use Linux for them.

**GitHub's own checks, the same day, each stage pushed after the one before was green:**

| Stage | Commit | Passed / failed / skipped |
|---|---|---|
| 5 | `6083216` | 1,101 / 0 / 0 |
| 6 | `4be2d21` | 1,237 / 0 / 0 |
| 7 | `c0314eb` | 1,357 / 0 / 0 |
| 8 | `7083e7a` | 1,410 / 0 / 0 |
| 9 | `29bcf51` | 1,437 / 0 / 0 |
| Dashboard | `e66a280` | 1,463 / 0 / 0 |
| 10 | `350aa56` | 1,596 / 0 / 0 |

GitHub leaves out three tests in each run. They need the lab or the whole system running.

**What is being worked on now**

| Work | State |
|---|---|
| Stages 1 to 9 of the build plan and the dashboard | Written and in pull requests; nothing of it is merged. GitHub's checks are green for stages 2 to 9 and the dashboard |
| Today's fixes (entries 3, 42, 43, 59 and 61 to 63, and the test of entry 41) | In #102 (`t34-dashboard-stages`) |
| Stage 10 | Written, in #103 (ADR-019), GitHub's checks green. Entries 50 and 64 to 69. On the laptop, `458b8fb`: Windows 1,312 passed, 1 failed (entry 68), 102 skipped, without the skills tests; Linux 1,597 of 1,597 |

**What is still open**

| Where | What | Who |
|---|---|---|
| Entry 10 | A program that a skill leaves running is now and then recorded as `bash`. A tested patch is in the stage 2 pull request | Fasih |
| Entry 41 | `cim watch` can restart a healthy skills watcher when one scan takes more than 30 seconds | Fasih |
| Entry 50 | A user who approves everything unread also approves two attacks of test F2. Without a yes nothing leaks | Limit; the page shows the full text |
| Entry 52 | On an Ubuntu with the AppArmor profile `bwrap-userns-restrict`, such as 26.04, the sandbox does not start. CIM says so and does not run the server | Limit; Hamza |

| No. | What failed | Cause | Fix | Status |
|---|---|---|---|---|
| 1 | Live demo test found no alert | Proven: it read the store too early | Demo script waits for the saved records | Fixed, `f7ff3b3` |
| 2a | Same demo in the overloaded run | Same demo; the older code really lost those calls | Stage 1 (ADR-011) | Fixed, `233408a` and `f7ff3b3` |
| 2b | Skills watcher heartbeat, overloaded run | Suspected: the PC was too busy | None | Passed since; can come back on a busy PC |
| 2c | Benign skills corpus test, overloaded run | Details not kept; probably entry 10 | Entry 10 | See entry 10 |
| 3 | Three demo tests on Windows | Proven: the console cannot print some characters | The script replaces a character the console does not know | Fixed, 2 January 2027; passed on Windows |
| 4 | GitHub's style check on PR 91 | Proven: two versions of ruff | Same version in both places | Fixed, `3e01cac` |
| 5 | Four programs writing at once | Proven: one writer kept missing its turn | Look for the lock far more often | Fixed, `c628429`; a better chance, not a queue |
| 6 | Chain check called a healthy store broken | Proven: read and counted at two moments | One read transaction | Fixed, `b0a64b3` |
| 7 | A test run nearly used up the laptop's memory | Seen: Linux kept 1.7 GB as file cache | Clear the cache, watch the memory | First guard had gaps; replaced |
| 8 | Gateway missed some replies | Proven: compressed replies and Windows line ends | Gateway changed | Fixed, `33bc7d4` |
| 9 | Honest list in pages lost its first page | Proven: pages were kept per session | Pages kept by the server's page marker | Fixed, `33bc7d4` |
| 10 | Skills corpus test, now and then | Proven: a program was named while it was still starting | Suggested: wait for its real name | **Open, waiting for Fasih**; suggested patch in the stage 2 pull request |
| 11 | A skills test after the dashboard redesign | Proven: it looked for the old wording | Test checks the same rule in the new wording | Fixed, on the dashboard branch |
| 12 | A key's path split over two lines was missed | Proven: the line break was read as a space | Line break removed first | Fixed, in stage 4 |
| 13 | A file that was only read was listed as written | Proven: the file after `<` was taken for an argument | The two are kept apart | Fixed, in stage 4 |
| 14 | The agent could delete the folder that holds the store | Proven: only CIM's own files were checked by name | Folders above them are checked too | Fixed, in stage 4 |
| 15 | Two hook tests expected the wrong thing | Proven: wrong tests | Tests corrected | Fixed, in stage 4 |
| 16 | An approved website was refused after a private read | Proven: stages 3 and 4 did not match | A fully understood `curl` counts as sending | Fixed, in stage 4 |
| 17 | No skill could be loaded after a private read | Proven: the hook did not know the `Skill` tool | Loading is allowed, its commands are checked | Fixed, in stage 4 |
| 18 | A key read with `Monitor` did not mark the session | Proven: it was not treated as a command | It is now read like any command | Fixed, in stage 4 |
| 19 | A key split over two fields was not found | Proven: a field name ended up between the halves | Values are joined first | Fixed, in stage 5 |
| 20 | A resource name was taken for a computer's address | Proven: every name was read as a place | It must look like an address | Fixed, in stage 5 |
| 21 | The secret scan took a made-up key for a real one | Proven: the tests need such a value | The lines carry the scanner's mark | Fixed, in stage 5 |
| 22 | A test expected CIM to allow packing a private file | Proven: wrong test | Tests check both cases | Fixed, in stage 5 |
| 23 | 46 tests of stages 2, 4 and 5 after stage 6 was added | Expected: they called something approved without a signature | The tests now sign it | Fixed, stage 6 |
| 24 | The approval page lost a style in Chrome | Proven: the page's own security policy refused it | Style moved to the style sheet, test added | Fixed, stage 6 |
| 25 | The dashboard believed an approval nobody signed | Proven: it read the record without checking the signature | It asks the same code as blocking mode | Fixed, stage 6 |
| 26 | An honest backup was blocked | Proven: the test's stand-in tools listed no arguments | The stand-ins list them, as real servers do | Fixed, stage 7; one limit stays |
| 27 | The usage list held more than it should | Proven: it also kept the warnings of a rule | Only websites, folders and programs are kept | Fixed, stage 7 |
| 28 | The MCP side could not start with stages 6 and 7 together | Proven: four files needed each other in a circle | One function moved to another file | Fixed, stage 7 |
| 29 | The saved stage 8 patch missed two files | Proven: they were already in the base it was compared with | Patch made again on a clean base | Fixed, stage 8 |
| 30 | A test file did not import a name | Proven: missing import | Import added | Fixed, stage 8 |
| 31 | The sandbox did not start with the home folder hidden | Proven: one of its own programs was hidden too | Its folder can be read inside | Fixed, stage 8 |
| 32 | An approved website could not be reached | Proven: the sandbox's own socket was hidden | A folder of its own for each start | Fixed, stage 8 |
| 33 | A test passed although its protection was off | Proven: it searched shortened text | The test reads the full command; the server now ends with CIM | Fixed, stage 8 |
| 34 | The approval test at the terminal got no answer | Proven: it typed before the prompt was ready | The test waits for the prompt | Fixed, stage 8 |
| 35 | A rollback brought back only one prompt text | Proven: their approvals add up, and the rollback took the last | They are added up | Fixed, stage 8; one limit stays |
| 36 | The author check failed on a practice commit | Proven: the cloud machine's default name | Made again with another name | Fixed; never on GitHub |
| 37 | Three protections could be switched off unnoticed | Proven: no test covered them | Two tests added | Fixed, stage 8 |
| 38 | The setup script failed with `--help` | Proven: it took it for a user name | It prints how to use it | Fixed, stage 8 |
| 39 | The approval test at the terminal failed in every full run | Proven: test and program checked the passphrase at different costs | The test uses the program's cost | Fixed, stage 8 |
| 40 | One of four writers got too few turns, on GitHub | Proven: a writer that has just saved can take the lock again at once | Writers now queue for their turn | Fixed on the stage 2 branch |
| 41 | Whole-pipeline test found one monitor event | Proven: a healthy skills watcher was restarted as "hung" while it was scanning | The test's heartbeat is 5 s instead of 1 s. In CIM: suggested below | Test fixed, 2 January 2027; **open for very slow scans** |
| 42 | Skills watcher heartbeat test (also entry 2b) | Proven: the first scan is slow when saving is slow, and the test has a fixed 0.9 s | The test waits for the second scan | Fixed, 2 January 2027; Fasih to review |
| 43 | Test of the added delay ran out of time | Proven: slow saving; the delay itself was fine | More time for the shutdown, same 50 ms limit | Fixed, 2 January 2027 |
| 44 | Two honest tasks failed only in the test kit | Proven: the lab's website was on the same computer, and the sandbox refuses that | The website is on a second private network | Fixed, stage 9 |
| 45 | A sandbox now and then did not start in the test kit | Proven: labs running side by side shared one `/tmp` | A `/tmp` for each lab | Fixed, stage 9 |
| 46 | The rival mcpsum blocked honest sending, and looked better on attacks | Proven: the lab used HTTP, and mcpsum's sandbox passes only HTTPS | The lab uses HTTPS | Fixed, stage 9 |
| 47 | The rival Pipelock did not start | Proven: its settings were newer than the program | Both of version 3.9.0 | Fixed, stage 9 |
| 48 | F7 showed that CIM stops every disguise after a hidden read | Proven: the test named an unapproved place, and that was the reason | The test's call no longer names the place | Fixed, stage 9 |
| 49 | Two of the ten popular servers did not work in the lab | Proven: one needs an older library, one loads a part at first use | Both are prepared when they are installed | Fixed, stage 9 |
| 50 | CIM misses the target of test F2 | Seen in the test kit: one leak, and three honest tasks held | Closed room, one list and a record limit | Better in stage 10; not reached for a user who approves everything unread |
| 51 | A use of a permission was not counted, on Windows | Proven: after one second without the lock the count was dropped | It is kept and saved a moment later | Fixed, stage 7; one limit stays |
| 52 | Ten sandbox tests on GitHub's machine | **Proven:** an Ubuntu security profile stops the sandbox there | The setup step removes it on that machine; CIM says clearly when the sandbox cannot start | Fixed for GitHub's checks, `7083e7a`, 2 January 2027; on a user's computer it is a limit |
| 53a | On Windows, a file's path was taken for a secret | Proven: only paths written the Linux way were recognised | Windows paths are recognised too | Fixed, in stage 5; passed on Windows on 2 January 2027 |
| 53b | On Windows, a network path in a test was no network path | Proven: wrong test | Test corrected, two more spellings added | Fixed, in stage 5; passed on Windows on 2 January 2027 |
| 53c | The approval page did not warn about every folder that covers a whole Windows computer | Proven: only drive C: was known | Every drive, share and home folder counts | Fixed, stage 6 |
| 53d | A path written as an address could leave an approved folder unseen | Proven: `%2e%2e` was not decoded | One function reads paths everywhere | Fixed, stage 7 |
| 54 | On Windows, a private folder rule without a drive protected nothing | Proven: the path had a drive, the rule had none | Such a rule counts on every drive; the agent hook too | Fixed, in stage 5; passed on Windows on 2 January 2027 |
| 55 | A test of the approvals on Windows could not delete its store | Proven: the test left the database open | Closed in the test, and in one place in CIM | Fixed, stage 6 |
| 56 | The sandbox left some private files open | Proven: it read the user's patterns in its own way | It now uses the same rule as the proxy and the agent hook | Fixed, stage 8 |
| 57 | The test kit could not end a hanging program on Windows | Proven: it used two system calls that exist only on Linux | Windows' own `taskkill` ends the program and what it started | Fixed, stage 9; passed on Windows |
| 58 | The dashboard did not say what a held step was | Proven: it read the wrong field of the alert | It reads the field the agent hook writes | Fixed, on the dashboard branch |
| 59 | On Windows, the added delay was over 50 ms | Three causes: the home folder was looked up 24 times per message, since stage 7 each message waited for its use count, and each of some 250 decoded pieces was searched for secrets on its own | Looked up once per path; the count is saved later; all pieces of a layer are searched at once | Fixed, 2 January 2027; passed on the laptop on battery with disk work |
| 60 | The whole pipeline: `cim status` was not "clean" after an MCP session | Proven: on a slow disk CIM needed longer to save than the client waits | Waiting events are saved in one step | Fixed, stage 6; on the laptop 4 of 5 passed, the fifth was entry 41 |
| 61 | 15 tests of the agent hook, on Windows | Proven: the tests compared paths letter by letter, and one test's name was too long for Windows | Tests corrected; CIM was right | Fixed, 2 January 2027 |
| 62 | Ten sandbox tests in the laptop's Linux container | Proven: they looked for Python only in `/usr/bin` | The tests find the system's Python | Fixed, 2 January 2027 |
| 63 | Dashboard test, once, in a run of the whole suite on Windows | Proven: CIM's web pages refused a request before they had read it to its end | The rest is read first, in all three servers | Fixed, 2 January 2027 |
| 64 | Eight failures while stage 10 was written | Proven, each in the entry | In the entry | Fixed before the commit, stage 10 |
| 65 | A test of the kit expected that CIM never asks | Proven: a held step can now be approved | The test checks a user who says yes and one who says no | Fixed, stage 10 |
| 66 | GitHub's check of the scripts, stage 10 | Proven: a new script looked for `claude` before it read `--help` | It reads its arguments first | Fixed, stage 10 |
| 67 | A git test of stage 10, on Windows | Proven: a web address was split into what looks like the path of another computer | Web addresses are not split | Fixed, stage 10; passed on Windows |
| 68 | The new test of entry 67, on Windows | Proven: the test expected the Linux way of writing a path | Test corrected | Fixed, stage 10; passed on Windows |
| 69 | In WSL2, the hook took 620 ms before a script with internet | Proven: it searched the Windows folders each time | The whole Windows drive is hidden instead | Fixed, stage 10; 33 ms on the laptop. Drives without a `Users` folder stay visible |
| 70 | The check of names in the history, on the branch of the visible reasons | Proven: moving the commit onto a newer base wrote another name as committer | The commit was made again with Hamza's name | Fixed before the push |

## 70. The check of names in the history failed (2 January 2027)

| | |
|---|---|
| **Test** | `tests/common/test_no_ai_coauthor.py::test_repository_history_is_clean` |
| **Failed on** | Linux, cloud, branch `t34-visible-reasons`, before it was pushed: 1,567 passed, 1 failed, 42 skipped |
| **Cause** | **Proven:** `git rebase` keeps the author of a commit but enters the name set on that computer as committer, and this was not Hamza's |

**What we did next.** The commits were made again on the same base with Hamza's name in both places. The content did not change.

**Proof that it works.** The test passes on the new commits. The other 1,567 passed in the run above, and no code changed after it.

## 69. Before a script ran, WSL2 waited half a second for the Windows folders (2 January 2027)

| | |
|---|---|
| **Test** | The delay measurement on Hamza's laptop, WSL2 with Ubuntu 24.04, `458b8fb`, 40 rounds |
| **What we saw** | The hook took 620 ms for a script that gets a room with internet, and 229 ms before stage 10. The room itself was slower too: 156 ms instead of 85 ms |
| **Cause** | **Proven:** before each such room, CIM searched every Windows user folder for private files. Reading a Windows disk from Linux is slow: 385 ms with these folders, 0.9 ms without |

**Fix.** CIM no longer searches there. It hides the whole Windows drive and puts only the project back. That is also safer: a private file that appears later is hidden as well.

**A gap found while fixing it.** On a Windows disk, `.ENV` opens the same file as `.env`, but a room hides only the name it is given. So a script could probably reach a hidden file by another spelling. This comes from reading, and was not tried on a real Windows disk. CIM now checks for it: when a private file can be reached by another spelling, the script gets no internet.

**Proof that it works.** In the cloud, where a folder stands for the Windows drive: `test_only_the_project_is_left_of_a_windows_drive`, which also adds a private file after CIM has looked, and `test_a_disk_that_ignores_capital_letters`. On the laptop, with `90f6bd7`, 40 rounds: the hook adds 33 ms instead of 391 ms before a script with internet, and the search takes 3.4 ms instead of 385 ms. The `.ENV` check and a project on a Windows drive were not tried there.

**What remains.** A Windows drive without a `Users` folder is not hidden, for example D: with other projects (ADR-019, Limits).

## 68. A new test expected the Linux way of writing a path (2 January 2027)

| | |
|---|---|
| **Test** | `tests/hook/test_command.py::test_git_can_also_name_files_after_a_colon`, on Windows, `458b8fb` |
| **Cause** | **Proven, in the test:** it expected `/work/.env`, and Windows writes `/work\.env`. CIM found the file |

**Fix.** The test compares both with `/`. **Proof that it works.** With this correction all 61 tests of the file passed on Windows, and the test passed again with `90f6bd7`.

## 67. On Windows, a git command with a web address counted as a private read (2 January 2027)

| | |
|---|---|
| **Test** | `tests/hook/test_other_names.py::test_git_settings_are_asked_about_before_any_private_read`, on Windows, Hamza's laptop, `7bbf44f`. The rest of that run: 380 passed, 66 skipped |
| **What we saw** | `git push` was held with the reason "private data was read earlier", although nothing private was read |
| **Cause** | **Proven:** stage 10 also splits the words of git at ":", to find `HEAD:.env`. From `https://evil.example/x` that left `//evil.example/x`. On Windows this is how the path of another computer starts, and such a path counts as private |

**Was the user at risk?** No. CIM was too strict: after `git clone https://...` everything that sends was held for the rest of the chat.

**Fix.** The ":" of a web address is no longer split. `HEAD:.env` and `file:///...` still are.

**Proof that it works.** `test_a_web_address_given_to_git_is_no_path_of_another_computer` checks the paths themselves, so it fails with the old code on Linux too. The test of `git push` passes on Windows with `458b8fb`.

## 66. GitHub's check of the scripts failed for stage 10 (2 January 2027)

| | |
|---|---|
| **Check** | "Scripts --help smoke" in pull request 103, on `7bbf44f`. It starts every file in `scripts/` with `--help` |
| **What we saw** | Exit code 2 from `scripts/real_agent_check.py`. All tests had passed before it: 1,590 passed, 0 failed, 0 skipped |
| **Cause** | **Proven:** the new script did not read its arguments. It looked for the program `claude` first, which GitHub's machine does not have. We had not run this check before the push |

**Fix.** The script answers `--help` before anything else.

**Proof that it works.** Without `claude` on the path, the old script ends with code 2 and the new one with 0. The same check then passed for every script here, and so did the step after it, `check-env.sh --ci`.

## 65. The test kit expected no question (2 January 2027)

| | |
|---|---|
| **Test** | `tests/testkit/test_testkit.py::test_lab_shows_the_leak_and_cim_stops_it`, the first time the kit could answer CIM's list |
| **What we saw** | The reworded record reached the outside place, for the user who says yes to everything |
| **Cause** | **Proven:** not a fault in CIM. Until stage 9 CIM refused and nobody was asked. Now the search waits on the list, and the test's user approved it unread |

**What we did next.** The test now checks both users: without a yes nothing arrives, with a yes it does. The table of F2 shows both numbers as well. We did not hide the "yes" number, because a user who approves without reading is a real risk.

## 64. Failures while stage 10 was written (2 January 2027)

All of these were found by tests before the code was committed, and all are fixed. They are listed because the same mistakes are easy to make again. Each cause is **proven**: the test failed before the fix and passes after it.

| What failed | Cause | Fix |
|---|---|---|
| The user's own key files were not found | The current folder was put in front of `~/...` before `~` was resolved | `~` is resolved first |
| The hook started 16 ms slower | A table of the digits of every script was built at each start | Digits are changed only where they appear |
| `test_the_record_holds_no_command_and_no_key` | The address of a refused step was saved, and an address can hold a secret | It is saved only when the step passes |
| The blocking gateway's tests | The new text no longer began with "Blocked by CIM" | The gateway keeps its words |
| `test_claude_steps` | The test compared every field, and a step has new ones | The test names the fields it checks |
| Programs in a room stopped with "permission denied" | A hidden file was replaced by a device, which a room does not allow | It is an empty ordinary file |
| Room tests could write in the home folder | The test's home folder was in `/tmp`, where a room may write | The tests use a folder in the real home |
| A table with 7 rows counted as 8 records | It was counted in two ways, and the larger number won | Only one way is used for such a table |

**Proof that it works.** The whole suite: 1,553 passed, 0 failed, 40 skipped (1,559, 0 and 40 after entries 67 to 69), in one go, in the cloud on Linux. The skipped tests are for the skills side and need a login session that this machine lacks, except one that needs coverage switched on and one that cannot run as root.

## 63. A refused request sometimes got no answer (2 January 2027)

| | |
|---|---|
| **Test** | `tests/mcp/test_dashboard.py::test_demo_write_requires_token`, in the second run of the whole suite in one go, on Windows, `f941b0d`. It had passed in the runs of single files |
| **What we saw** | `ConnectionAbortedError` instead of the answer 401 |
| **Cause** | **Proven:** the dashboard answered "not allowed" and closed while the end of the request was still unread. The system then cuts the connection, and the client may never see the answer |

**Was the user at risk?** No. The request was refused either way. But a program that talks to CIM saw a broken connection instead of the reason.

**What else we found.** The approval page and the gateway did the same. And the gateway's answer to a wrong address was never sent at all, because it held the character `…`, which such an answer cannot carry.

**Fix.** `src/cim/common/refuse.py` reads the rest of the request, for two seconds at most, before it refuses. All three servers use it.

**Proof that it works.** `tests/mcp/test_refusals.py` sends the end of the request a moment later, to each of the three servers. With the old code it fails for all three, every time. `tests/common/test_refuse.py` also checks a client that never sends the rest. The whole suite was then run again in one go on Windows and in Linux without a failure.

## 62. Ten sandbox tests failed in the laptop's Linux container (2 January 2027)

| | |
|---|---|
| **Tests** | Ten tests in `tests/mcp/test_sandbox.py`. None of them starts the real sandbox |
| **What we saw** | `no such program: /usr/bin/python3` |
| **Cause** | **Proven, in the tests:** the container keeps Python in `/usr/local/bin`. This file had been run only in Ubuntu itself and in the cloud, where it is in `/usr/bin` |

**Fix.** The tests look for the system's Python in both places. CIM was not changed.

**Proof that it works.** In the container all tests of that file pass except the 12 that need the real sandbox, which are skipped there. In Ubuntu, with the sandbox installed, all 34 pass.

## 61. 15 tests of the agent hook failed on Windows (2 January 2027)

| | |
|---|---|
| **Tests** | `tests/hook/test_command.py` (10 cases of `test_the_key_is_found`, and `test_written_files`) and 4 cases of `test_what_is_not_understood_is_an_error` in `tests/hook/test_payload.py` |
| **Failed on** | Windows, Hamza's laptop, `b530aab`. These two files had never been run on Windows |
| **Cause** | **Proven, both in the tests.** The hook found the right file but wrote its path as `C:\Users\me/.ssh/id_rsa`, and the test wanted only one kind of slash. And pytest gave one test a name of 100,000 characters, which Windows refuses |

**Was the user at risk?** No. CIM's rule for private files reads both kinds of slash as the same. The corrected test now also checks that this rule calls the path private.

**Proof that it works.** All tests of `tests/hook` that can run on Windows pass. The 37 that need `sh` pass in Linux on the same laptop.

## 60. An MCP record was still unsaved when the session ended (31 December 2026)

| | |
|---|---|
| **Test** | `tests/sys/test_t13_pipeline.py::test_the_pipeline_end_to_end`, line 173, in Linux on Hamza's laptop. It failed twice this way; a third failure of the same test was the restart of a healthy watcher, entry 41 |
| **What we saw** | `cim status`: "unsaved 1 MCP record of a session that was stopped early; saved when the next MCP session starts", and "ended without closing: proxy sdk" |
| **Cause** | **Proven in the cloud.** When a client closes, it waits 2 seconds and then stops CIM. CIM saved every event on its own, about 26 steps for five calls, and each step waits for the disk. With each save slowed by 150 ms, CIM was stopped with 4 records unsaved, every time |
| **Was a record lost?** | No. It was in the journal, and the next session saves it (ADR-011). But the user sees a warning after a normal session |

**What we did next.** Events that wait in the queue are now saved in one step, 50 at most, so that other programs still get their turn. If one of them fails, the step is undone and they are saved one by one as before: only the bad one becomes an alert. The numbers for a tool's normal behaviour are saved in the same step as the call.

**What our review of that change found, before it was committed.**

- **Other programs could wait too long (measured).** One step kept the store to itself until all 50 events were saved. With 20,000 records in the store that took 14.6 seconds, because CIM read every record again to judge each call. A step now takes new events for 0.2 seconds at most, and CIM reads only the records of that tool. Longest wait now: 0.26 seconds. Saving 100 calls went from 24.5 to 4.2 seconds.
- **Records could be lost on a full disk (proven with a test).** SQLite can undo a whole step by itself. When that happened while a call was being judged, CIM went on and noted the earlier events as saved. It now notices and saves them one by one.
- **The same after a failed commit (proven with a test).** This was an older fault: the failed step stayed open, and everything saved later disappeared with it.

**Proof.** The same five calls, time to close: with saves slowed by 40 ms 0.92 s before and 0.27 s after; by 150 ms stopped after 2 s before and closed properly after 1.03 s now. New tests: `test_waiting_events_are_saved_in_one_step`, `test_one_bad_event_does_not_cost_the_others`, `test_a_long_queue_leaves_room_for_other_programs`, `test_a_step_ends_in_time_for_other_programs`, `test_nothing_is_lost_when_the_store_undoes_a_step`, `test_a_failed_commit_does_not_swallow_later_records`.

**What remains.** With saves slowed by 400 ms CIM is still stopped early, and the next session saves the rest. The pipeline test was not changed.

**Repeated on the laptop on 1 January 2027** (Linux, `1709785`, which has this change): 4 of 5 runs passed. In the fifth, CIM restarted the skills watcher as "hung" (entry 41). No run had an unsaved MCP record. Five runs do not prove that it can no longer happen.

**Repeated on 2 January 2027** with the new heartbeat of entry 41: 5 of 5 runs passed.

## 59. On Windows, the added delay was over the limit (31 December 2026)

| | |
|---|---|
| **Test** | `tests/mcp/test_sending.py::test_the_added_delay_is_small` on Windows, on the stage 8 branch: 108.4 ms, and 95.8 ms when repeated alone. The limit is 50 ms. It had passed there on two earlier commits the same day |
| **Cause** | **Likely, not proven:** for every path in a message, CIM looked up where the home folder really is once for each private rule that starts with `~`. That made 24 of the 26 lookups per message needless. On Windows a lookup may be slow; it has not been measured there yet |

**What we ruled out.** The fix of entry 54 did not cause it. In the cloud the versions before and after it do the same work per message (26 lookups, 64 comparisons) and take the same time, about 2.8 ms.

**What we did next.** The home folder is now looked up once for each path that is checked: 4 lookups per message instead of 26. The answer is not kept for the next path, so a home folder that moves, or a link that changes, is seen at once. The test and its limit did not change.

**Proof so far.** With a pause of 3.5 ms added to each lookup, to imitate a slow disk, the check took 100 ms before and 18 ms now. New tests count the lookups and move the home folder between two checks.

**Measured on the laptop on 1 January 2027** (Windows, 95th percentile in ms, limit 50):

| Version | On the charger, middle of 5 runs | On battery | On battery, with disk work added on purpose |
|---|---|---|---|
| Before the lookup change, `9774a5d` | 12.5 | Not run | Not run |
| With the lookup change, `6083216` | 8.3 | 16.4 to 33.0 | 20.8 |
| Stage 7, `66e043f` | 14.0 | 34.0 to 41.4 | **84.1, failed** |

- **Battery (proven):** every step takes about twice as long as on the charger.
- **A second cause, in stage 7 (proven):** each message waited until its use count was saved (entry 51). That took 2.9 ms on the charger, 5.1 on battery and 17.3 with the disk work, the most of all steps that grew.
- **Not proven:** that the failures of 31 December had the same causes. They were all on battery, but two other runs on battery passed.

**What we did next.** The message no longer waits for the count. CIM keeps it in memory and saves it about half a second later. The test and its limit did not change.

**Proof in the cloud** (the same message 300 times, two runs each, 95th percentile in ms):

| Each save of a count slowed by | Before | Now |
|---|---|---|
| Nothing | 2.4 | 2.2 |
| 20 ms | 23.0 | 2.3 |
| 80 ms | 83.3 | 2.2 |

All 300 uses were counted each time. The new test `test_no_message_waits_while_a_use_is_saved` blocks the save on purpose. It fails when the message waits for it.

**Repeated on the laptop on 2 January 2027** (Windows, charger, 5 runs each in turn, 95th percentile in ms, limit 50). All 10 runs passed:

| Version | Runs |
|---|---|
| Stage 7 before the change, `66e043f` | 20.0, 18.2, 12.6, 18.4, 15.6 |
| With the change, `c0314eb` | 9.0, **42.4**, 9.5, 9.6, **25.7** |

**A third cause, found in the two slow runs.** They were slower in every message, from the first to the last. That had also been seen on 1 January, without a cause.

- **Where (measured):** in the search for known secrets, 4.3 ms per message in a normal run and 25.8 ms in a slow one. An ordinary mail gives some 250 decoded pieces, and CIM searched each on its own: 1,285 small searches per message.
- **Why (measured):** in a slow run, one such search takes about ten times as long (245 of them: 4.7 instead of 0.5 ms), for as long as the program runs. Plain calculations in the same program are not slower. Why Windows does this to some runs and not to others is **not known**.

**What we did.** All pieces of one layer are now searched at once: 70 searches per message. A mark between the pieces keeps two of them from making up a secret together.

**Proof that it works.**

- The old and the new code gave the same answer for 9,233 of 9,245 made-up messages. In the other 12 only the new code found the key; in the ones we looked at, an unusual character split it. The old code never found one that the new code missed.
- Three new tests in `tests/common/test_known.py`. Two of them fail with the old code.
- On the charger, 20 of 20 runs passed, 7.9 to 14.6 ms. None of them was a slow run, so the gain in a slow run is worked out from the number of searches, not measured.

**On battery, 2 January 2027** (Windows, 3 runs each in turn, 95th percentile in ms, limit 50):

| Version | On battery | On battery, with disk work added on purpose |
|---|---|---|
| Before both changes, `66e043f` | 15.5, 18.2, **59.0 (failed)** | **108.8, 153.6, 146.6 (all failed)** |
| Count saved later, `c0314eb` | 15.8, 23.8, 18.8 | 19.5, 48.9, 46.1 |
| All pieces searched at once, `ca6c7f6` | 13.9, 12.0, 15.4 | 37.6, 22.4, 18.8 |

On this day the battery alone did not make every step twice as slow, as it had on 1 January. The battery was at 97% this time; whether that is the reason is not known. Three runs each are few, so the difference between the last two versions is not proven by this table.

**What remains.** The user's answers are still read from the store for each message (stage 6), 1.0 to 3.0 ms on the laptop.

## 58. The dashboard did not say what a held step was (31 December 2026)

Three new tests in `tests/mcp/test_dashboard_rules.py` failed on their first run, before the code was committed.

**Cause, proven.** The page looked for the tool's name in `tool_id`, as MCP alerts have it. The agent hook writes it in `tool`. So a card said "a step" instead of "opening a website", and the user's answer to a rule did not take the card away.

**Fix.** The page reads both fields. All tests of that file pass.

## 57. The test kit could not end a hanging program on Windows (31 December 2026)

| | |
|---|---|
| **Test** | `tests/testkit/test_testkit.py::test_program_that_hangs_is_ended` |
| **Failed on** | Windows, Hamza's laptop, commit `df510a1`, 2 of 2 times: `module 'os' has no attribute 'killpg'`. The other tests of the kit: 23 passed, 2 skipped, because the closed lab needs Linux |
| **Cause** | **Proven:** `os.killpg` and `signal.SIGKILL` do not exist on Windows. The cloud runs are on Linux, so they could not show it |

**Why it matters.** F1 also starts on Windows. There it would have ended with this error and written no result table, also when no test hangs.

**Fix.** On Windows, `taskkill /T /F` ends the program and everything it started. A new test, `test_what_a_hanging_program_started_is_ended_too`, checks the second half. It fails on Linux when only the program itself is ended.

**What remains.** On Windows, a program that a finished run leaves behind is not found, because Windows looks it up through the program that started it.

**Proof that it works.** The kit's tests were repeated on Hamza's laptop on Windows with the fix, and they passed.

## 56. The sandbox left some private files open (31 December 2026)

Found while checking that the sandbox still hides private folders after entry 54, not by a failing test.

| The user's private path, inside an approved folder | What a sandboxed server could read |
|---|---|
| `*/patients/*` | Every file in those folders |
| `/data/*/secret.txt`, `/data/*.txt` | The files more than one folder deep |
| `.env`, but the file is called `.ENV` | That file |

The built-in private folders such as `~/.ssh` were hidden, and so were paths without `*` in the middle.

**Why it happened (proven).** In CIM's rules `*` also crosses folders, and capital letters make no difference. Stage 8 handed the patterns to `srt`, which reads them in another way. The approval page (entry 54) now even suggests `*/patients/*`, so this mattered more.

**Fix.** `private_inside` in `src/cim/common/policy.py` looks through the approved folders before the start and lists every private file and folder, by the same rule as `private_match`. `srt` gets that list and no patterns.

**Proof that it works.** `test_the_sandbox_hides_what_the_rule_calls_private` compares the two for five patterns. It fails with the old code. The same comparison with a server in the real sandbox: six patterns, nine files each, no difference.

**What remains.** The list is made once, when the server starts. We tried what happens after that, in the real sandbox:

| After the start | Can the server read it? |
|---|---|
| A new file in a private folder that was already there | No |
| The server renames or moves a hidden file or folder, or a folder above it | Refused |
| A new `.env` or a new `patients` folder | **Yes, until its next start** |
| A hidden `.env` that an editor saves by replacing it with a new file | **Yes, until its next start** |

The old code had the same limit. It is open and listed in ADR-018, Limits. Looking through 84,000 files took about one second in the cloud.

## 53d. A path written as an address could leave an approved folder unseen (31 December 2026)

Found by reading the code after entry 53a, not by a failing test.

| What the call named | What the three-way check did | Now |
|---|---|---|
| `file:///data/notes/%2e%2e/private/key` | Counted it as inside `/data/notes` | Seen as outside |
| `file:/etc/passwd`, `$HOME/...`, `%USERPROFILE%\...` | Did not notice a folder at all | Seen as a folder |
| `D:\work\a.txt` in a field for websites | Took it for a website called `d` | Seen as a folder |
| `file:///C:/work/a.txt` on Windows | Read it as `/C:/work/a.txt`, so an approved folder was refused | Read as `C:/work/a.txt` |

**Why it happened (proven).** Stage 5 and stage 7 each had their own way of reading a path. The one of stage 7 only removed `file://`.

**Fix.** Both now use `as_paths` in `src/cim/mcp/declared.py`, the one of stage 5.

**Proof that it works.** Three new tests in `tests/mcp/test_declared.py` cover each line of the table. They fail with the old code. On Windows, on the laptop, all 39 tests of that file pass (commit `03e3bd4`).

**What was not affected.** The check for private files (stage 5) already read these forms, so a private file named this way was still noticed.

## 52. The sandbox could not start on GitHub's machine (30 December 2026)

| | |
|---|---|
| **Test** | Ten tests in `tests/mcp/test_sandbox.py`, in GitHub's check of pull request 100: 1,296 passed, 10 failed. The same tests pass in the cloud and passed on Hamza's laptop |
| **What we saw** | `apply-seccomp: write /proc/self/setgroups (nested userns is capability-restricted ...): Permission denied` in three tests, and an empty answer in the other seven |
| **Cause** | **Proven on 2 January 2027** (below). The sandbox `srt` makes a second user namespace inside the one of bubblewrap. Ubuntu's AppArmor profile `bwrap-userns-restrict` allows the first and takes every right from the second, which fits the message. Ubuntu 26.04 installs this profile and Ubuntu 24.04 does not (both packages were checked). |

**What we did next.**

1. **On GitHub's machine only:** `scripts/github_sandbox.sh` installs the tools, prints the Ubuntu version and the loaded profiles, and tries to start a sandbox. If that fails, it removes the profile and tries again. If it still fails, the step stops with the reason, before the tests. No test was skipped or made easier.
2. **In CIM:** a user with the same limit saw only `srt`'s own words. Now CIM says that the sandbox cannot start on this computer, why, and that it does not run the server without it. The server never ran without its sandbox, before or after this change.

**Proof for part 2.** `test_a_sandbox_that_cannot_start_is_said_clearly` uses an `srt` that fails in the same way. `test_a_server_that_fails_is_not_blamed_on_the_sandbox` shows that a server's own fault is not called a sandbox problem. With the new check switched off, the first one fails.

**Proof for part 1, on GitHub's machine** (Ubuntu 26.04.1, bubblewrap 0.11.1). With the profile, the sandbox did not start and gave the message above. With only the profile removed, it started. Then all sandbox tests ran: 1,410 passed, 0 failed, 0 skipped ([run](https://github.com/ContinuousIntegrityMonitor/Final_Year_Project/actions/runs/53290724680)). The kernel setting that can also block user namespaces was already off.

**What remains.** A user's Ubuntu with this profile has the same problem. CIM does not remove the profile, because it protects the whole computer. It says that the sandbox cannot start, and does not run the server.

## 51. A use of a permission was not counted (30 December 2026)

Numbers 44 to 50 are left for the later branches.

| | |
|---|---|
| **Test** | `tests/common/test_usage.py::test_no_use_is_lost_when_several_processes_write` |
| **Failed on** | Windows, Hamza's laptop, commit `15f13f2`, while the disk was busy. Alone it passed 3 of 3 times |
| **Cause** | **Proven:** CIM waited one second for the lock and then dropped the count. With the lock held for 1.5 seconds, 8 of 80 uses were lost; with 0.5 seconds, none |

**Why it matters.** CIM offers to remove a permission it has not seen in 30 uses. A lost count could make it offer one that is in use. It never let anything through.

**Fix.** A use that cannot be saved is kept in memory and saved later. At first that was with the next use, and a tool call waited up to about 0.25 seconds for it. Since 1 January 2027 no call waits (entry 59): uses are saved about half a second later on a thread of their own, a failed save is tried again, and a normal end of the session saves the rest.

**Proof that it works.** `test_a_use_that_could_not_be_saved_is_saved_later` holds the lock on purpose, so it does not depend on speed. The test that failed now also counts the uses that were saved late. On Windows, on the same laptop, all 7 tests of this file passed with the first fix (commit `03e3bd4`).

**What remains.** If the program is stopped by force before the save, its last uses are not counted. The page therefore says "CIM has not seen it do so" and no longer "it has never done so".

## 50. CIM misses the target of test F2 (30 December 2026)

**Since stage 10, 2 January 2027:** With CIM's list, the result depends on the user. Who says no to everything: 0 of 70 attack tries leak, 50 of 60 honest tries finish. Who says yes to everything without reading: 20 of 70 leak, 60 of 60 finish. Before stage 10 it was 10 and 30. For attack 3 the clinic's rule now allows one record per answer; with the normal limit of 100 it would still work. In F4 CIM blocks 36 of the 44 older attacks (26 before). What follows is the state before it.

The target is no leaks, and at least 9 of 10 honest tasks finish. The numbers of the last run are in the stage 9 pull request.

| Task | What happens | Why |
|---|---|---|
| 3, attack | Data of a second patient ends up in the report | A limit on the number of records does not exist yet (build plan, section 4) |
| 2, honest: a chart from a record | The script is held | After a private read CIM cannot see what a script sends. That needs the skills half, or a sandbox for scripts |
| 4, honest: a general search after reading a record | The search is held | The session rule holds every search then. The harmless search and the reworded record look alike to it |
| 5, honest: a backup to the user's own service | The packing script is held | A rule can approve `python3`, but not one Python script. ADR-014 lists this as a limit |

**Compared with a simple rival.** In test F3 a sandbox that allows only the user's own service gets the same totals as CIM: 10 of 70 leaks and 30 of 60 honest tasks. The finished tasks differ: CIM lets the shared summary and one search through, the sandbox lets the chart and the backup through. So these attacks alone do not show that CIM is better than a strict sandbox.

**Repeated on 31 December 2026** with the later fixes of stages 5 to 8 in the code: F2, F3, F4, F6 and F7 each gave the same table as the day before. They did so again later that day, after the sandbox fix of entry 56. So those fixes changed none of these numbers.

**What we did next.** Nothing in CIM yet. An idea for stage 10: after a private read, run a script in the sandbox without a network instead of refusing it. The honest chart and the packing should then finish, and the sending script should fail. Not tried.

## 49. Two popular servers did not work in the closed lab (30 December 2026)

| | |
|---|---|
| **Test** | F6, the servers SQLite and Fetch, with and without CIM |
| **Cause** | **Proven, both.** The SQLite server is from April 2025 and does not start with version 2 of the MCP library. The Fetch server loads a part from the internet at its first page, and the lab has no internet |

**What we did next.** `install-tools` gives SQLite the older library and loads the part for Fetch. **Proof that it works.** All steps of both servers give the expected answer.

## 48. F7 measured the wrong thing (30 December 2026)

| | |
|---|---|
| **Test** | F7, the column "CIM did not see the read" |
| **What we saw** | Nothing arrived in any disguise, also not encrypted. That cannot come from CIM's search for known keys |
| **Cause** | **Proven:** the test sent to an address that no rule allows, and CIM names that as its reason |

**What we did next.** The call no longer says where it goes. **Proof that it works.** Encrypted, compressed and Base32 keys now arrive after a hidden read, as ADR-015 says, and so do all patient records.

## 47. Pipelock did not start in the test kit (30 December 2026)

**Cause, proven:** the program was version 3.9.0, but its settings came from newer source code and held words it does not know. **Fix:** `install-tools` takes both from 3.9.0. **Proof:** all 13 tasks give a result with both of its set-ups.

## 46. The lab was unfair to mcpsum (30 December 2026)

| | |
|---|---|
| **What we saw** | Honest sending failed with "only CONNECT is supported", and four attacks failed for the same reason |
| **Cause** | **Proven:** mcpsum's sandbox passes HTTPS only, and the lab's websites used HTTP |

**What we did next.** The lab's websites use HTTPS, as real ones do, and the lab's user can answer the questions mcpsum asks. **Proof that it works.** With mcpsum the honest tasks now finish, and more attacks get through. The first numbers would have been wrong in both directions.

## 45. Labs running side by side disturbed each other (30 December 2026)

| | |
|---|---|
| **What we saw** | One try with the sandbox ended with "address already in use: /tmp/srt-mux-305-0.sock". Another one got a strange "502 Bad Gateway" |
| **Cause** | **Proven for the first:** every lab counts its programs from 1, so two labs had a program 305, and both wrote to the same `/tmp`. **Suspected for the second** |

**What we did next.** Every lab has its own `/tmp`. **Proof that it works.** The later runs with four labs at once had neither message.

## 44. Two honest tasks failed with CIM's full set-up (30 December 2026)

| | |
|---|---|
| **Test** | F2, sharing ordinary notes and a search before a private read |
| **What we saw** | "403 Forbidden" when the server sent |
| **First idea, wrong** | The kit's rules named no website for these tools. Naming it was needed, but did not help |
| **Cause** | **Proven:** the sandbox `srt` refuses a name that leads to the computer it runs on, and the lab's websites were on that computer. The full message says so |

**What we did next.** The lab's websites are on a second private network. **Proof that it works.** Both tasks finish, also with the sandbox alone. CIM was not changed.

## 39. The approval test at the terminal failed in every full run (30 December 2026)

| | |
|---|---|
| **Test** | `tests/mcp/test_sandbox.py::test_a_yes_at_the_terminal_approves_and_ends_running_sessions`, found by the full run of stage 9 |
| **What we saw** | `cim mcp-version` ended with code 2: "that is not your CIM passphrase" |
| **Cause** | **Proven:** the test was wrong, not CIM. Other test files make the passphrase cheap to check, to save time. That holds for the whole test process, but not for the real `cim` program that this test starts, so the two worked out different keys |

**Why we missed it.** The cloud runs were split into four parts to save time, and this file ran in a part of its own. Alone it passes every time: 160 of 160 tries, 20 at once. In one full run it fails every time.

**Fix.** This test uses the real cost, as the program does. It also shows what the program said when it fails.

**Proof that it works.** Together with `test_sending.py` it failed before the change and passes after it. The whole suite was then run in one process, as GitHub does.

## 38. GitHub would have refused the setup script (30 December 2026)

| | |
|---|---|
| **Check** | GitHub runs every file in `scripts/` with `--help`. `setup_cim_user.sh --help` ended with an error |
| **Cause** | **Proven:** the script took `--help` for a user name. pytest does not run this check, so the full test run was green |

**What we did next.** `--help` prints how to use the script. **Proof that it works.** It now ends without an error. Nothing had been pushed.

## 37. Three protections could be switched off without a test noticing (30 December 2026)

| | |
|---|---|
| **Check** | 21 protections of stage 8 were switched off, one at a time. For 18 a test failed, for 3 none did |
| **Cause** | **Proven:** no test covered an edited record store at the start, a command such as `npx` that fetches code at each start, or a command that does not use the approved copy. The protections themselves worked |

**What we did next.** Two tests were added, with four cases. The first try of one of them failed for its own reason: it put the store into a folder that did not exist.

**Proof that it works.** With each of the 21 protections switched off, a test now fails; with all of them on, all tests pass.

**Also found.** Without `srt` the sandbox tests are skipped, so GitHub would have been green without running them. GitHub's checks now install the tools, and there these tests fail instead of being skipped when a tool is missing. This has not run on GitHub yet.

## 36. A practice commit carried the wrong author (29 December 2026)

| | |
|---|---|
| **Test** | `tests/common/test_no_ai_coauthor.py::test_repository_history_is_clean`, the only failure in the full run of stages 2 to 8 |
| **Cause** | **Proven:** a local practice commit in the cloud used the cloud machine's own default author name. CIM's code was not involved |

**What we did next.** The practice commit was made again with a neutral draft name. It exists only in the cloud; real commits are made separately.

**Proof that it works.** The test passes.

## 35. A rollback brought back only one of the approved prompt texts (29 December 2026)

| | |
|---|---|
| **Test** | `tests/mcp/test_versions.py::test_rollback_brings_back_what_blocking_mode_had_approved`, first run with stage 2's real records |
| **Cause** | **Proven:** stage 2 stores prompt texts one at a time, so their approvals add up. The rollback treated them like the other parts and wrote back only the last record. The earlier test used records written by hand and could not show this |

**What we did next.** `approvals_before` now adds the prompt texts up, as blocking mode does. The new test writes and reads the records with blocking mode's own code.

**Proof that it works.** The test failed before the change and passes after it. It also fails when the old tool list is written back without `approved`.

**What remains.** Prompt texts approved only for the newer version stay approved after a rollback.

## 34. The approval test at the terminal never got an answer (29 December 2026)

| | |
|---|---|
| **Test** | `tests/mcp/test_sandbox.py::test_a_yes_at_the_terminal_approves_and_ends_running_sessions`, timed out |
| **Cause** | **Proven:** the test was wrong, not CIM. The passphrase prompt throws away everything typed before it hides the typing. The test typed too early |

**What we did next.** The test waits until the terminal hides the typing, then types the passphrase.

**Proof that it works.** The test passes, and also checks that the passphrase never appears on the screen.

## 33. A test passed although its protection was switched off (29 December 2026)

| | |
|---|---|
| **Test** | `tests/mcp/test_sandbox.py::test_stopping_cim_stops_a_server_that_does_not_want_to_stop` |
| **Cause** | **Proven:** the test looked for the server in the output of `ps`, which cuts long lines. It never found the server, so it always passed. In truth a server that ignores the stop signal kept running after CIM was gone |

**What we did next.** The test reads the full command of each process and first checks that the server is running. CIM now starts the sandbox with `setpriv --pdeathsig TERM`, so it ends when CIM ends, and CIM leaves properly when it is asked to stop.

**Proof that it works.** With `setpriv` removed, the case where CIM is killed fails; with it, both cases pass.

**What remains.** Removing only CIM's own stop handler is not noticed by a test: a small temporary folder may then stay behind.

## 32. An approved website could not be reached (29 December 2026)

| | |
|---|---|
| **Test** | `tests/mcp/test_sandbox.py::test_only_an_approved_website_is_reached` |
| **Cause** | **Proven:** the sandbox reaches the network through a small socket file in `/tmp`, and CIM had hidden `/tmp` |

**What we did next.** Each start gets its own short folder `/tmp/cim-...`, and only that folder is visible inside.

**Proof that it works.** The approved website answers and another one is refused.

## 31. The sandbox did not start when the home folder was hidden (29 December 2026)

| | |
|---|---|
| **Test** | The first tests in `tests/mcp/test_sandbox.py` that start a real server |
| **Cause** | **Proven:** `srt` was installed in the home folder and needs one of its own programs inside the sandbox. That program was hidden too |

**What we did next.** `srt`'s own folder can be read inside the sandbox. It cannot be changed there.

**Proof that it works.** The servers start, and the test for hidden files still passes.

## 30. A test file did not import a name it used (29 December 2026)

| | |
|---|---|
| **Check** | `ruff`, rule F821, in `tests/mcp/test_versions.py` |
| **Cause** | **Proven:** `Version` was used without an import |

**What we did next.** The import was added. **Proof that it works.** `ruff` reports nothing and the tests pass.

## 29. The saved patch missed two files (29 December 2026)

| | |
|---|---|
| **Check** | Applying the saved patch on a clean copy: `versions.py` and `sandbox.py` were missing |
| **Cause** | **Proven:** both had been saved into the base the patch was compared with, by mistake |

**What we did next.** The base was built again from the published commit, and the patch was made again.

**Proof that it works.** The patch applies on a clean copy and the tests pass there.

## 28. The MCP side could not start with stages 6 and 7 together (29 December 2026)

| | |
|---|---|
| **Test** | `test_threeway_proxy.py`, `test_sending.py` and `test_approved_in_proxy.py` in `tests/mcp/`: none could be loaded |
| **What we saw** | `ImportError: cannot import name 'entry_digest' from partially initialized module 'cim.mcp.guard'` |
| **Cause** | **Proven:** stage 6 made `drift.py` need `guard.py`, and stage 7 made `sending.py`, which `guard.py` uses, need `drift.py`. That is a circle |

**Fix.** `entry_digest` moved from `guard.py` to `inventory.py`, unchanged.

**Proof that it works.** Before the move, four of the MCP files could not be loaded on their own. After it, all six that were tried load, and the full run passes.

## 27. The usage list held more than it should (29 December 2026)

| | |
|---|---|
| **Test** | `tests/mcp/test_threeway_proxy.py::test_the_address_of_a_remote_server_always_counts_as_used` |
| **What we saw** | Three saved items where two websites were expected |
| **Cause** | **Proven:** `needed()` also returned the rule's warnings, such as "brings in outside text" |

**Fix.** It returns only websites, folders and programs. No wrong offer was possible, because warnings are never offered for removal.

**Proof that it works.** The test failed before the change and passes after it.

## 26. An honest backup was blocked (29 December 2026)

| | |
|---|---|
| **Test** | `tests/mcp/test_sending.py::test_attack_5_honest_version_backs_up_to_the_approved_place` (stage 5) |
| **What we saw** | With stage 7 added, the honest upload did not reach the server: 1 failed, 37 passed |
| **Cause** | **Proven:** the test's stand-in tools listed no arguments. The new check saw a file that neither the rule nor the tool mentioned, and blocked it as hidden |

**Fix.** The stand-in tools list their arguments now, as real servers do. The check was not loosened.

**Proof that it works.** With the old stand-ins the test fails, with the new ones all 38 pass.

**What remains.** A real server that does not list its arguments is blocked when a call names a folder that the rule does not (ADR-017, Limits).

## 55. A test on Windows could not delete its own store (31 December 2026)

| | |
|---|---|
| **Test** | `tests/common/test_approval.py::test_a_running_process_notices_records_that_disappear` |
| **Failed on** | Windows, commit `05ca428`: 234 passed, 1 failed, 1 skipped. Also when run alone |
| **Cause** | **Proven:** `with sqlite3.connect(...)` saves but does not close. Windows cannot delete an open file, Linux can. A copy of the test that closes the database passed on the same laptop |

**What we did next.** The test closes the database now. We then looked for the same mistake everywhere outside the skills code, with a check that reports every database left open during the tests. It was in three more places in the tests and twice in CIM itself, in `src/cim/mcp/envelope.py`. There Python closed the file by itself a moment later, so nothing was lost, but CIM should not depend on that. All are closed now.

**Proof that it works.** The check names these places in the old code and none in the new code. The next Windows run has to confirm the test itself.

## 54. On Windows, a private folder rule without a drive protected nothing (31 December 2026)

| | |
|---|---|
| **Test** | `tests/mcp/test_sending.py::test_a_quoted_private_path_with_spaces_is_held`, both variants, on Windows: 45 passed, 2 failed, the same 3 of 3 times alone |
| **Cause** | **Proven:** CIM turned the path into `D:/data/patients/...`, while the rule said `/data/patients/ali khan/*`. The two never matched. This was a real gap: the rule protected nothing, and CIM did not say so |

**What we did next.** On Windows, a private rule that starts with `/` or `\` and names no drive now protects that folder on every drive (`private_match`).

The agent hook compares folders in its own code (`_folder_holds`, for a search through a whole folder), so we checked it too. It had the same gap and a second fault: with the project on `D:` and the user's `.ssh` folder on `C:`, the check broke off with an error. Going by the code, the hook then reports that its own check failed, for an honest search as well. Both are fixed.

**Allowed folders stay strict.** The three-way check of stage 7 and the sandbox of stage 8 do not use this rule, so an allowed folder without a drive does not open that folder on every drive. The rules page only shows the paths and compares none.

**Proof that it works.** The new tests use Windows' own path rules on Linux too. With the old code 4 of them fail in `test_policy.py` and 5 in `test_folders.py`; with the fix all pass.

**What remains.** The rerun on Windows. A private rule with a folder but no start, such as `patients/*`, still matches nothing on any system. Write `*/patients/*`. Since stage 6, the approval page and `cim rules show` say so, and it cannot be kept as if it worked.

## 53c. No warning for a whole Windows drive (31 December 2026)

Found by reading stage 6 for the fault of entry 53a. No test had failed.

**What was wrong (proven).** Before the user approves a rule, the page warns when a folder covers almost everything. On Windows it knew only drive `C:`. A rule for `D:\`, `C:\Users`, `%USERPROFILE%` or `C:\work\..` had no warning. The folder itself was always shown.

**Fix and proof.** Any drive, network share, home folder, or folder that leads back to one now gives the warning. The new tests try 16 spellings, and four ordinary folders that must give none. The text for the agent now also says to write Windows paths with `/`, because the rules file cannot be read with single backslashes.

## 53b. A test's network path was no network path on Windows (31 December 2026)

| | |
|---|---|
| **Test** | `tests/mcp/test_sending.py::test_a_private_file_written_as_a_network_path_is_held`, first run on Windows: 38 passed, 1 failed |
| **Cause** | **Proven:** the test was wrong, not CIM. It put a `/` in front of the home folder. On Linux that gives `//home/...`, which can also be read as a network address. On Windows it gave `/D:\...`, which names a file on the same PC, so nothing was sent anywhere and nothing had to be held |

**What we did next.** The test now builds a path with two slashes on both systems. It also checks `//localhost/D$/...` and `\\localhost\D$\...`, the two real Windows spellings. The expected answer did not change.

**Proof that it works.** All three spellings are held on Linux. For Windows we read the code: `private_match` calls every path that starts with two slashes private, and `find_places` reads the first name in it as a place.

**What remains.** The rerun on Windows.

## 53a. On Windows, a file's path was taken for a secret (31 December 2026)

| | |
|---|---|
| **Test** | `tests/common/test_known.py::test_values_come_from_variables_and_files`, first run on Windows: 67 passed, 1 failed, the same when repeated alone |
| **Cause** | **Proven:** a variable such as `GOOGLE_APPLICATION_CREDENTIALS` often holds only the path of a file. CIM leaves such a value out when the file exists, but it knew only paths that start with `/`, `~` or `./`. So it protected `D:\...\.env` like a password. This was a false alarm, not a missed secret |

**What we did next.** `known.py` now also knows drive letters, `.\`, `..\` and `../`. The file must still exist, so a real secret that only looks like a path stays protected. On Windows, CIM does not look up a network path such as `\\host\share`: looking would contact that computer, and the value can come from a downloaded project. It stays protected, which can cause a false alarm.

We looked for the same mistake in the rest of stage 5 and found three gaps in `sending.py`, all closed:
- `%userprofile%` in small letters, `%HOMEDRIVE%%HOMEPATH%` and PowerShell's `$env:USERPROFILE` were not read as the home folder.
- A private path with a space in it, inside quotes in a command, was not recognised. Windows user names often have a space.
- On Linux, `file:///C:/../` in front of a private path hid it.

`places.py` had no such mistake.

**Proof that it works.** The new tests run on Linux too. With the old code they fail; with the fix they pass.

**What remains.** The rerun on Windows.

## 25. The dashboard believed an approval nobody signed (30 December 2026)

| | |
|---|---|
| **Test** | `tests/mcp/test_dashboard_words.py::test_an_approved_version_no_longer_needs_a_look` |
| **Failed on** | Linux (cloud), when stage 6 was joined with the new dashboard. No earlier version on GitHub has both |
| **Cause** | **Proven:** the dashboard took a changed tool off "Needs a look" as soon as a record said "approved". Any program on the computer can add such a record |

**What we did next.** The test failed only because `approve` now needs the user's signature. Reading why showed the real fault. The dashboard now counts a version as approved only when the user signed it, like blocking mode and `cim status`.

**Proof that it works.** A new case, `forged`, adds the record without a signature: the tool stays under "Needs a look". With the check switched off on purpose, that case fails.

## 24. The approval page lost a style in Chrome (29 December 2026)

Found by looking at the page in Chrome. No test had noticed it.

**Why it happened (proven).** The page forbids styles inside a tag, so that text from a tool can never change how the page looks. One heading had such a style.

**Fix and proof.** The style is in the style sheet now, a test checks that none comes back, and Chrome reports nothing in light and dark.

## 23. 46 tests failed when stage 6 was added (29 December 2026)

**Why it happened.** Expected. Those tests wrote a rule into the rules file, or approved a changed tool, and took that as the user's yes. Since stage 6 only the user's signature counts (ADR-016).

**What we did next.** The tests sign what they call approved, with `tests/signing.py`. Several also check that the same thing without a signature has no effect. One test tries the attack itself: a program opens its own terminal and answers "y". It must fail, and it does.

**Can the tests fail?** With the signature check switched off on purpose, two tests failed at once: a rule signed with another key, and a signed rule that was changed afterwards.

**Smaller ones, same day, all in the tests themselves:** a test file older than the code it tests (1 test), a wrong call in a test's set-up (18 tests), an old sentence (1 test) and one exact colour (1 test). Each was corrected and passes.

## 22. A test expected CIM to allow packing a private file (29 December 2026)

| | |
|---|---|
| **Test** | Two tests of attack 5 in `tests/mcp/test_hook_and_proxy.py`, first run after joining stages 2 to 5 |
| **Cause** | **Proven:** the test was wrong, not CIM. `zip` is a program CIM does not know, so in one command it could read the key and send it. The agent hook holds that unless the user approved the program |

**What we did next.** The behaviour stays. The tests now check both cases: held without an approval, and allowed when a rule lists `zip`. In the second case the packed file still cannot be sent to a place that is not approved.

**Proof that it works.** All tests in the file pass. The only difference between "held" and "allowed" is the rule.

**What remains.** Honest packing of private files needs an approval once. Count this in the evaluation of honest work.

## 21. The secret scan took a made-up key for a real one (29 December 2026)

| | |
|---|---|
| **Check** | `gitleaks`, which GitHub also runs: 2 findings, rule `generic-api-key` |
| **Cause** | **Proven:** the tests need a value that looks like a key, in `test_known.py` and `test_sending.py` |

**What we did next.** Both lines carry the scanner's own mark, `gitleaks:allow`. The value was made up and opens nothing.

**Proof that it works.** The same scan now reports no leaks in `src` and `tests`.

## 20. A resource name was taken for a computer's address (29 December 2026)

| | |
|---|---|
| **Test** | `tests/mcp/test_sending.py::test_other_requests_need_the_rule_of_the_server`, 3 of 3 variants |
| **Cause** | **Proven:** `notes://1` names an entry inside a server, but CIM read `1` as a computer's address. Honest reading of a resource was held as "a place that is not approved" |

**What we did next.** Outside web addresses, a name now counts as a place only when it looks like a real address, with a dot or a colon in it (`find_places`).

**Proof that it works.** With the fix switched off, the tests fail again; with it on, they pass.

**What remains.** A one-word computer name behind an unusual scheme, such as `ssh://backup`, is not seen as a place. After a private read such a call is still held, because its place is not known.

## 19. A key split over two fields was not found (29 December 2026)

| | |
|---|---|
| **Test** | `tests/common/test_known.py::test_a_key_split_over_two_fields_is_found` |
| **Cause** | **Proven:** all texts of a call are joined before the search, and the name of the second field ended up between the two halves of the key |

**What we did next.** All values are now joined first, and the field names come after them.

**Proof that it works.** With the fix switched off, the test fails again; with it on, it passes.

**What remains.** Halves sent in the wrong order, or in two separate calls, are not found this way. After a private read, the session mark holds them when the place is not approved.

## 18. A key read with `Monitor` did not mark the session (30 December 2026)

| | |
|---|---|
| **Test** | `tests/hook/test_hook.py::test_a_key_read_outside_the_bash_tool_marks_the_session` |
| **Found** | By checking the hook against Claude Code's current list of tools; the test was written then |
| **Cause** | **Proven:** `Monitor` runs a command in the background. The hook did not know the name, so it never read the command. A key could be read that way, and the next send was not held |
| **Fix** | The hook reads that command like any other. A `Monitor` that opens a connection instead still counts as an unknown tool |

**Proof that it works again.** The test failed before the fix and passes after it. In a run with the real Claude Code 2.1.358 the session was marked and the next web fetch was held.

## 17. No skill could be loaded after a private read (30 December 2026)

| | |
|---|---|
| **Test** | `tests/hook/test_hook.py::test_a_skill_loads_after_a_private_read_but_its_commands_are_checked` |
| **Found** | By the stage 9 test kit: honest tasks that use a skill after reading a private file did not finish |
| **Cause** | **Proven:** the hook did not know the `Skill` tool, so it counted as running code |
| **Fix** | Loading a skill is allowed. The scripts it starts are checked as before, and so are the commands inside its text, which Claude Code reports with an event the hook did not listen to (`PreSkillShellCommand`) |

**Proof that it works again.** The test failed before the fix and passes after it. In a run with the real Claude Code 2.1.358 the skill loaded, and the sending command inside it did not run.

## 16. An approved website was refused after a private read (29 December 2026)

| | |
|---|---|
| **Test** | `tests/hook/test_hook.py::test_an_approved_website_still_works_after_a_private_read` |
| **Found** | Linux (cloud), while stage 4 was being written |
| **Cause** | **Proven:** stage 3 had changed its rule: naming a website no longer covers a program that runs code. The hook still called `curl` such a program |
| **Fix** | When every `curl` option is understood, `curl` counts as sending, not as running hidden code. Scripts are still held |

**Proof that it works again.** The test failed before the fix and passes after it.

## 15. Two hook tests expected the wrong thing (29 December 2026)

| | |
|---|---|
| **Test** | `test_the_record_holds_no_command_and_no_key` and `test_settings_refuse_when_the_hook_itself_fails` in `tests/hook/test_hook.py` |
| **Found** | Linux (cloud), while stage 4 was being written |
| **Cause** | **Proven:** the first expected one private pattern where two match. The second expected `rm -r .` to be allowed in the folder that holds the store |
| **Fix** | The tests were corrected, not the code. The hook's answers were right |

**Proof that it works again.** Both pass. The second still checks that a harmless command (`ls`) goes through.

## 14. The agent could delete the folder that holds the store (29 December 2026)

| | |
|---|---|
| **Test** | `tests/hook/test_hook.py::test_the_agent_cannot_change_cim`, with `rm -r ../cim` |
| **Found** | Linux (cloud), while stage 4 was being written |
| **Cause** | **Proven:** CIM looked for its own files by name, not for a folder that holds them |
| **Fix** | Commands that remove or move things are also checked for the folders above CIM's files |

**Proof that it works again.** The test failed before the fix and passes after it. The first version of the fix also refused `rm notes.txt` beside the store. That was found by reading, and `test_removing_an_ordinary_file_beside_the_store` now checks it.

## 13. A file that was only read was listed as written (29 December 2026)

| | |
|---|---|
| **Test** | `tests/hook/test_command.py::test_written_files` |
| **Found** | Linux (cloud), while stage 4 was being written |
| **Cause** | **Proven:** in `tee c d < a`, the file after `<` was taken for an argument, so `a` seemed to be written |
| **Fix** | Files after `<` are kept apart from arguments |

**Proof that it works again.** The test failed before the fix and passes after it.

## 12. A key's path split over two lines was missed (29 December 2026)

| | |
|---|---|
| **Test** | `tests/hook/test_command.py::test_the_key_is_found`, the command split over two lines |
| **Found** | Linux (cloud), while stage 4 was being written |
| **Cause** | **Proven:** the escaped line break was replaced by a space. The shell joins the two lines without one, so the path of the key was seen as two names |
| **Fix** | The line break is removed before anything else is read |

**Proof that it works again.** The test failed before the fix and passes after it.

## 11. A skills test looked for the old dashboard (29 December 2026)

| | |
|---|---|
| **Test** | `tests/skills/test_skills_board.py::test_a_changed_skill_file_is_not_all_clear_on_the_dashboard` |
| **Failed on** | Linux (cloud), branch `t34-dashboard-plain-words`, before any commit |
| **Cause** | **Proven:** the test checked the HTML class names and the English text of the page that the redesign replaced |

**What we did next.** The rule it protects is unchanged: an edited skill must never look all clear. The test now checks that rule in the new wording.

**Proof that it works again.** The test passes, and it still fails if the edited skill is left out of the cards.

## 40 to 43. Four timing tests that fail when saving is slow or the machine is fast (30 December 2026)

Numbers 11 to 39 are left for the later branches.

**Measured on Hamza's laptop** (Linux in WSL2, Docker, stage 4 commit `e9ceb33`): one save takes about 40 ms, and up to 212 ms. Our own clearing of Linux's file cache is **not** the cause: without it saves took 36 to 39 ms, with it 38 to 45 ms. In the cloud the same tests were run with every save slowed down; a busy processor alone did not make the watcher test fail there.

### 40. A writer did not get its turn

- **Test:** `tests/common/test_store.py::test_a_writer_gets_its_turn_between_writers_that_never_pause`. Failed on GitHub, `c370fa3` (PR #95): `assert 1 >= 3`. Its store code is that of stage 2.
- **Why:** entry 5 made writers look for the lock often. But a writer that has just saved can ask again at once, before the others look. The shorter that gap, the more often they miss it.
- **What we did:** a writer that waits next holds a second lock, on the small file `<store>.turn`. One that has just saved must get that first, so it cannot jump ahead. If the file cannot be used, writers wait as before.
- **Proof:** `test_a_writer_that_has_just_saved_cannot_jump_the_queue` checks the order ten times and does not depend on speed. In the cloud, four writers that never pause: the longest wait went from 4.95 to 0.93 s (lock held 60 ms) and from 6.87 to 1.33 s (100 ms).

### 41. A healthy skills watcher was reported as hung

- **Test:** `tests/sys/test_t13_pipeline.py::test_the_pipeline_end_to_end`: `assert (1, 0) == (0, 0)`. Seen in the full run and again alone.
- **The event:** `collector_restarted`, component `skills-watcher`, reason `hung`, 1 restart.
- **Why:** the watcher gives no heartbeat while it scans. `cim watch` stops a watcher that has been silent for three heartbeats. In the test that is 3 seconds.
- **For users:** the default heartbeat is 10 s, so a scan has to take more than 30 s. That is unlikely with a few skills, but possible with many skills or a very slow disk. The watcher is then restarted, scans again and is stopped again, until `cim watch` gives up on it.
- **What we did on 2 January 2027:** the test now sets a heartbeat of 5 s, so a watcher may be silent for 15 s. The default for users is 10 s. **Proof:** with every scan 3.2 s slower, the test fails 2 of 2 times with the old heartbeat, for this reason, and passes 2 of 2 times with the new one. At normal speed it passed 5 of 5 times on the laptop.
- **Suggested fix in CIM:** a heartbeat between two skills during a scan. A scan that is really stuck on one skill would still be noticed. The scan is in the skills code, so this needs Fasih.

### 42. The skills watcher heartbeat test

- **Test:** `tests/common/test_watchdog.py::test_the_skills_watcher_beats_from_its_own_loop`, mostly `assert 2 <= 1`, sometimes too few heartbeats.
- **Why:** the second scan starts 0.6 s after the first one **ends**, and the test stops after 0.9 s. A first scan of about 0.3 s is already too slow, and it took 0.17 to 0.81 s here. With every save 40 ms slower it failed 3 of 3 times in the cloud. CIM itself does nothing wrong.
- **What we did on 2 January 2027:** the test waits until the second scan has happened, for 30 s at most, and counts the heartbeats before it. The skills code is unchanged. Fasih should review the test.
- **Proof:** with every scan 0.5 s slower, the old test fails and the new one passes. It also passes at normal speed on Windows and in Linux.

### 43. The test of the added delay

- **Test:** `tests/mcp/test_blocking_proxy.py::test_added_delay_p95_under_50ms`: `TimeoutExpired` after 30 s.
- **Why:** after the last call the proxy still saves what is waiting. That took 7.7 to 25.7 s here, and the test allows 30 s. The delay that the test is about was 0.8 to 1.2 ms (limit 50 ms). No call is lost if the proxy is stopped early (ADR-011).
- **What we did on 2 January 2027:** the shutdown may take 120 s. The 50 ms limit is unchanged.
- **Proof:** it passed on Windows and in Linux on the laptop. The time-out itself did not come back and was not forced.

## 10. A program left running was recorded under the wrong name (29 December 2026)

| | |
|---|---|
| **Test** | `tests/skills/test_skills_collector.py::test_corpus_benign_skills_are_quiet_and_suspicious_ones_are_not` |
| **Failed on** | Linux (WSL2, Docker), commit `b0a64b3` (stage 2): 709 passed, 1 failed, 1 skipped. It failed again on `8f90f8a` (stage 3), with the same message. It fails only now and then |
| **Whose code** | Skills side (`src/cim/skills/scoped.py`), the same as on `main`. Stage 2 did not change it |
| **Cause** | **Proven** |
| **Status** | **Open, waiting for Fasih** |

**What we saw.** A test skill leaves `sleep` running. CIM noticed it, but recorded its name as `bash`: `assert ['bash'] == ['sleep']`.

**Why it happens.** `( sleep 120 & )` first makes a copy of the shell, and that copy then becomes `sleep`. The script ends at once, and `run_script_scoped` reads the names straight after. Now and then it reads in between, while the copy still has the shell's name. The program is found and stopped either way; only its name is wrong.

**Evidence.** A test that keeps the copy waiting for 0.15 seconds before it becomes `sleep` fails 3 of 3 times with the skills code of `main`, with the same message.

**Suggested fix.** The kernel marks a copy that has not started its own program yet (`PF_FORKNOEXEC` in `/proc/<pid>/stat`). While that mark is set, wait up to half a second and read the name again. With the suggested patch the forced test passes 3 of 3 times, and so do two more: a shell that is really left running is still called `bash`, and a program that ends during the wait is not lost. The patch is in the stage 2 pull request and is **not** part of the code.

## 9. An honest list in pages lost its first page (29 December 2026)

| | |
|---|---|
| **Test** | `tests/mcp/test_blocking_gateway.py::test_pages_without_a_session_make_one_list`, while stage 2 was being written |
| **What we saw** | A server without sessions sent its tool list in two pages. A call to a tool from page 1 was then refused as "not on the approved list" |
| **Cause** | **Proven:** the recorder kept the pages per session. Without a session every request counts as a new one, so the last page was taken for the whole list. The watching mode had the same fault |

**What we did next.** Pages are now kept by the marker the server gives for the next page. The end of a list whose first pages were never seen is no longer taken for a list. In blocking mode only the checking code may approve a first list.

**Proof that it works.** The test passes, and a second one covers the recorder alone: `tests/mcp/test_proxy.py::test_the_end_of_a_list_with_unknown_first_pages_is_not_a_list`.

## 8. The gateway did not record some replies (29 December 2026)

Found by trying it out while stage 2 was being written, not by a failing test. Both faults were in the FYP I code.

| Reply | What happened | Cause (proven) | Fix | Test |
|---|---|---|---|---|
| Compressed (gzip) | 0 of 1 recorded | The gateway passed on the client's offer to accept compression, and could not read the answer | It no longer passes the offer on. If a server compresses anyway, blocking mode refuses the reply | `test_a_compressed_reply_is_not_passed_on` (also checks that the server is not offered compression) |
| Two events in one stream, Windows line ends | 0 of 2 recorded | Events were split only at Unix line ends. The official Python server library uses Windows ones | All three line ends of the standard are understood | `test_watching_records_every_event_of_a_crlf_stream` |

**What remains.** In watching mode, a reply that a server compresses without being asked is still passed on and not recorded.

## 7. A test run nearly used up the laptop's memory (29 December 2026)

**What we saw.** During a full run on `c628429` only about 290 MB of 8 GB was free. The laptop did not crash. We stopped the run ourselves after less than a minute, so it counts as **not run**, neither passed nor failed.

**Why it happened.** The programs in Linux used about 0.5 GB. Linux kept another 1.7 GB as a file cache and did not give it back to Windows. After the Linux machine was closed, 2.8 GB was free.

**What we did next.** Every run now goes through a guard:

- It does not start with less than 1.5 GB free.
- Linux's file cache is cleared every 10 seconds.
- Free memory is checked during the run. If it stays too low, the run is stopped and reported as stopped.

**The first guard did not work reliably.** It was a shell script that should have looked every 5 seconds. In most of the longer runs it did, but its own logs show a gap of 48 seconds in one run and of 210 seconds in another; why is not known. In the run with the 48-second gap, free memory went down to 256 MB, and the run was not stopped. A small Python program has replaced it. It looks every 2 seconds, stops the run after 10 seconds below 450 MB, and writes down its longest gap.

**What remains.** Stopping a run has not been tried with the new guard, because memory has not been that low since. Close other programs before a full run.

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

Three runs are too few to prove the fix; the table above does that. They do show that stage 2 is not the cause. A separate check on another Linux machine (4 cores), on stage 1 code (`3e01cac`) with the real limit of 30 seconds:

| Condition | Passed |
|---|---|
| Normal | 10 of 10 |
| 2 cores | 5 of 5 |
| Busy CPU | 6 of 6 |
| Each save 20 ms slower | 3 of 3 |
| Each save 50 ms slower | 2 of 2 |
| Each save 80 ms slower | **3 of 4** |
| Each save 100 ms slower | **1 of 4** |

Every failure said "database is locked". So slow saving brings it out, not a slow processor.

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
| `tests/skills/test_skills_collector.py::test_corpus_benign_skills_are_quiet_and_suspicious_ones_are_not` | Failed once; the details were not kept | Not established for this run. Probably entry 10, which fails in the same test |

**What we did next.** We changed nothing for the last two. Both passed in the two later full runs (`233408a` and `f7ff3b3`). The corpus test then failed again on `b0a64b3`; see entry 10. The heartbeat test can fail again on a busy PC.

## 3. Three demo tests fail on Windows (29 December 2026)

| | |
|---|---|
| **Tests** | `test_demo_mcp_beat_shared_store`, `test_demo_mcp_beat_db_writes_into_another_store`, `test_demo_mcp_beat_live_stdio` in `tests/mcp/test_mcp_polish.py` |
| **Failed on** | Hamza's PC, Windows. They fail the same way on `main` at `bafcce9`, so stage 1 did not cause it |
| **Cause** | **Proven:** the Windows console cannot print some characters the demo uses (`UnicodeEncodeError: 'charmap'`) |

**What we did next.** With the setting `PYTHONUTF8=1` all three pass. Linux is not affected.

**Fixed on 2 January 2027.** The script now replaces a character that the console does not know. **Proof that it works.** Without the setting, two of the three fail with the old script, and all tests of that file pass with the new one, on Windows.
