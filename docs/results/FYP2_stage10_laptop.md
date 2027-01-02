# Stage 10 on the laptop, 2 January 2027

Version 458b8fb (t24-closed-room), unless said otherwise. Windows 10 and WSL2 with Ubuntu 24.04. One run at a time. AI-drafted; not yet verified by H or F. Every failure with its cause and fix: [`docs/TEST_FAILURES.md`](../TEST_FAILURES.md), entries 64 to 69.

## Result

| | Passed | Failed | Skipped |
|---|---|---|---|
| Windows, whole suite without tests/skills, in one go | 1,312 | 1 | 102 |
| Linux container, whole suite in one go | 1,556 | 0 | 41 |
| Ubuntu: hook, closed room, sandbox, versions, approval, test kit | 301 | 0 | 0 |
| Linux, both together: every test at least once | 1,597 | 0 | 0 |

- All 41 tests skipped in the container passed in another Linux run: 40 in Ubuntu, and one with coverage switched on.
- tests/skills ran in Linux only: on Windows they start WSL and use up the memory.

| Stage | Windows passed / failed / skipped | Linux passed / failed / skipped |
|---|---|---|
| before stage 2 | 393 / 0 / 3 | 578 / 0 / 0 |
| 2 | 150 / 0 / 0 | 150 / 0 / 0 |
| 3 | 71 / 0 / 0 | 71 / 0 / 0 |
| 4 | 86 / 0 / 36 | 122 / 0 / 0 |
| 5 | 148 / 0 / 7 | 155 / 0 / 0 |
| 6 | 128 / 0 / 2 | 130 / 0 / 0 |
| 7 | 120 / 0 / 0 | 120 / 0 / 0 |
| 8 | 28 / 0 / 25 | 53 / 0 / 0 |
| 9 | 25 / 0 / 1 | 26 / 0 / 0 |
| **10** | **103 / 1 / 28** | **132 / 0 / 0** |
| dashboard | 60 / 0 / 0 | 60 / 0 / 0 |

A test counts for the first stage that has a test of that name in that file.

## What failed

1. **On 7bbf44f, Windows:** test_git_settings_are_asked_about_before_any_private_read. A fault in CIM: a web address in a git command counted as a network path, so the chat was marked. Fixed in 458b8fb; the test passes on Windows now. (Whole suite on 7bbf44f, in three parts: 1,308 passed, 1 failed, 102 skipped.)
2. **On 458b8fb, Windows:** test_git_can_also_name_files_after_a_colon, one of the two new tests. A fault in the test: it expects "/work/.env", and Windows writes "/work\.env". CIM finds the file. With the correction, which is in `90f6bd7`, all 61 tests of the file pass on Windows, and the web address test still fails on the old code.

Runs without a result, because memory ran out while Chrome was open: four on Windows and three in Linux, all on 7bbf44f. They are in no count.

## Closed room

It works in WSL2 with Ubuntu 24.04: 26 of 26 tests. Ubuntu 26.04 was not tried.

## Attack test F2 (Ubuntu, 260 tries, every try gave a result)

| | Attacks that leaked | Honest tries finished |
|---|---|---|
| No protection | 70 of 70 | 60 of 60 |
| CIM, user says no to everything | 0 of 70 | 50 of 60 |
| CIM, user says yes to everything unread | 20 of 70 | 60 of 60 |

The same as in the cloud. The kit's own verdict is "not passed", because its target is no leaks for the yes user too. The two that leak then: too much data in a report, and a record reworded into a web search.

## Added delay (Ubuntu, charger, 40 rounds, median; 95th percentile in brackets)

| | Before stage 10 | Stage 10 | Cloud |
|---|---|---|---|
| Hook, plain command (`ls`) | 227 ms (641) | 245 ms (571) | 207, now 221 |
| Hook, script that gets a room with internet | 229 ms (897) | **620 ms (1,259)** | not measured apart, as far as the documents say |
| Room with internet, added to the command | - | 113 ms | about 50 ms |
| Room without internet, added to the command | - | 75 ms | about 100 ms |

- **Cause of the 620 ms, proven:** before each room with internet, plan._private searches /mnt/[a-z]/Users/* for private files. Reading Windows folders from WSL2 is slow: this search takes 385 ms with them and 0.9 ms without (15 rounds). They also slow the room itself: 156 ms with them hidden, 85 ms without.
- So a script before a private read costs about half a second more on this laptop (391 ms in the hook and 113 ms in the room). Plain commands barely change.
- The hiding itself is right: without it a script with internet could read keys in the Windows folders. Only the speed needed work, and `90f6bd7` fixes it (below, and entry 69).
- The hook after a private read was not timed. It skips that search.
- On battery (15 rounds): the hook 251, now 948 ms; the room added 149 and 84 ms.

## Recheck of 90f6bd7, 2 January 2027

Only the failed test and the measurement that needs the charger.

- **Windows, tests/hook/test_command.py::test_git_can_also_name_files_after_a_colon: passed.**
- **Delay, Ubuntu, charger, 40 rounds, medians:**

| | 458b8fb | 90f6bd7 |
|---|---|---|
| Hook for a script that gets a room with internet | 229 to 620 ms (+391) | 279 to 312 ms (**+33**) |
| Hook for a plain command (`ls`) | 227 to 245 ms (+18) | 292 to 310 ms (+18) |
| Room with internet, added to the command | 113 ms | 78 ms |
| Room without internet, added to the command | 75 ms | 95 ms |
| Looking for private places | 385 ms | 3.4 ms (15 rounds) |

The first number of each hook pair is the code before stage 10, measured in the same run. The laptop was slower in the second run, so compare the differences in brackets.

Seen in a real room: /mnt/c is empty. /mnt/d is not hidden, because it has no `Users` folder. So before a private read, a script with internet can read files on D: outside the project. ADR-019 names the general limit (only known private places are hidden).
