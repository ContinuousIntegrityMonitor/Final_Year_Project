# ADR-019: closed room, one list of questions, record limit and a report

- **Date:** 2 January 2027
- **Status:** Proposed. Changes the shared contract and the agent hook, so it needs Fasih's approval before merge.
- **Task:** T-29 and T-33, stage 10 of [`FYP2_BUILD_PLAN.md`](../FYP2_BUILD_PLAN.md)
- **Code:** `src/cim/hook/room.py`, `plan.py`, `git.py`; `src/cim/common/held.py`, `happened.py`; `src/cim/mcp/records.py`
- AI-drafted, 2027-01-02; not yet verified by H or F.

## Problem

Until stage 9, CIM refused every script after a private read, because it cannot see what a script sends. Honest work stopped: three of six honest tasks of test F2. And one attack still worked: a tool that is allowed to show one patient handed over many. When CIM refused something, the agent did not know what to do next, and the user had no single place to answer.

## Decision

1. **Closed room.** In blocking mode on Linux, a command whose effect CIM cannot read from its text runs in a closed-off space. It gets **the private files or the internet, never both**.
   - Before a private read: internet works, known private files are empty, and variables with a key's name are removed.
   - After a private read: no internet at all. Everything that was read can be used.
   - In WSL2, a Windows drive with user folders is hidden as a whole, except the project. So nothing there has to be searched, and a private file that comes later is hidden too.
   - If private data is read while a command with internet runs, that command is stopped (CIM looks every 0.1 s).
2. **The agent's command is replaced, not only judged.** The hook answers with a new command that starts the room. It gives no permission, so the user's own permission settings still decide. One prepared command runs once, and only with exactly the text that CIM looked at.
3. **The room is `bwrap` with a small filter for the kernel.** Only the project and temporary folders can be written. Sockets of other programs, such as Docker, are closed, because such a program could send for the script. Settings that would switch CIM off are moved away, and a changed `.git/config` that starts a program is put back.
4. **Files written after a private read are remembered.** Reading one later counts as a private read, also in a new chat.
5. **One list.** A step that a person can judge is held and gets a number. The agent goes on with the rest and tells the user at the end. `cim rules review` shows everything that waits, with the full text, and one passphrase answers all of it.
6. **A yes counts once,** for exactly the same step: same tool, same text, same content of the named files, same tool version, within 24 hours. It is a signed record, so writing in the list approves nothing. A known key, a changed tool or a fault can never be approved there.
7. **Needing both is said, not guessed.** An agent that needs the internet and the private files puts `CIM_ASK=1` in front of the command. That only puts the step on the list.
8. **Record limit.** An answer of a tool that reads private data may hold 100 records, and 500 in one chat. `most_records` and `most_records_in_chat` in a rule change that. An answer above it waits on the list.
9. **"What happened?"** `cim report`, and a section of the dashboard: what private data was read, what may have left, what was held, and what to do. It says what CIM cannot know.

## Options considered

| Option | Why not |
|---|---|
| Read the script and decide | A script can hide anything. A wrong guess is a leak |
| `srt` for the agent's commands too | It starts a proxy for each command and takes longer. The room only needs "all" or "nothing" |
| Ask at every refusal | People stop reading questions that come one by one. An agent that waits also stops the honest rest |
| A yes for "this kind of step" | The user reads one text and would allow others unseen. A rule does that, in a full sentence |
| Let the agent pick "with internet" freely | A misled agent would pick it. So the word only asks |

## Measured

| | Before | Stage 10 |
|---|---|---|
| F2, attacks that leak, of 70 | 10 | 0 if the user says no to everything, 20 if yes to everything |
| F2, honest tries that finish, of 60 | 30 | 50 if no, 60 if yes |
| F4, older attacks blocked, of 44 | 26 | 36 |
| F6, steps of ten popular servers held | 0 | 0 |
| F7, disguised key or record after a private read that CIM saw | nothing arrives | nothing arrives without a yes |

F2 gave the same numbers on Hamza's laptop (WSL2, Ubuntu 24.04), for version `458b8fb`. The other tests ran in the cloud only.

| Delay, median | Cloud, before | Cloud, stage 10 | Laptop, before | Laptop, stage 10 (`458b8fb`) |
|---|---|---|---|---|
| The hook, for `ls` | 207 ms | 221 ms | 227 ms | 245 ms |
| The hook, for a script that gets a room with internet | 207 ms | 220 ms | 229 ms | **620 ms** |
| Added to the command, room with internet | - | about 50 ms | - | 113 ms |
| Added to the command, room without internet | - | 75 to 100 ms | - | 75 ms |

The 620 ms came from searching the Windows drives for private files. The version after it hides those drives as a whole and does not search them (`docs/TEST_FAILURES.md`, entry 69). The repeat on the laptop, with `90f6bd7`, 40 rounds:

| Delay, median, laptop | Before stage 10 | `90f6bd7` | Difference | Difference with `458b8fb` |
|---|---|---|---|---|
| The hook, for `ls` | 292 ms | 310 ms | +18 ms | +18 ms |
| The hook, for a script that gets a room with internet | 279 ms | 312 ms | +33 ms | +391 ms |
| Added to the command, room with internet | - | - | +78 ms | +113 ms |
| Added to the command, room without internet | - | - | +95 ms | +75 ms (why it rose is not known) |

The laptop was slower in the second run, so only the differences can be compared. Looking for private places took 3.4 ms instead of 385 ms.

All on 2 January 2027; the laptop was charging. What this means:

- **The user decides what the list lets through.** Whoever approves everything unread also approves the attack. No tool can prevent that; the page shows the full text and what was read before it.
- **In F2 the clinic's rule now says one record per answer,** because the tool is called `get_record`. No other product in the comparison has such a setting. With the normal limit of 100, this attack would still work.
- The same attacks were used while building this. Only Fasih's own attacks (F5) can show how it does on new ones.
- **Real Claude Code 2.1.358** with a stand-in for the model obeys the replaced command, in both kinds of room and with `CIM_ASK=1`: `scripts/real_agent_check.py`. Cursor was not tried.

## Limits

- **Linux and WSL2 only,** with `bwrap`. On Windows, macOS or where `bwrap` is not allowed, it works as in stage 9: scripts are held after a private read. The set-up command says so. Ubuntu 26.04's security profile may block the room as it blocks `srt` (`docs/TEST_FAILURES.md`, entry 52); not tried.
- **Before a private read, CIM hides only what it knows to be private:** its list, the user's private folders and hard links among the first 5,000 files. A script can send any other file. **Another project's `.env` is such a file:** files with that name are looked for only in the project the agent works in.
- **In WSL2, a Windows drive without a `Users` folder stays visible,** such as a D: drive with other projects. Seen on Hamza's laptop: `/mnt/d` is listed in a room with internet. That a file there can be read was not tested, but is expected. Hiding these drives too is the next step.
- **In WSL2, a script with internet sees nothing of a Windows drive except the project,** also no ordinary files. After a private read, or with `CIM_ASK=1` and a yes, it does. When the home folder itself is on that drive, CIM searches it as before, which is slow.
- **A project on a Windows disk:** there `.ENV` and `.env` are the same file, but a room hides only one spelling. This comes from reading; it was not tried on a real Windows disk. When a private file is in such a project, its scripts get no internet at all, also before a private read, and need `CIM_ASK=1` for it. A project inside Linux's own folders avoids this.
- **Delay.** A command in a room takes longer to start than the plan's 50 ms (numbers above). Steps without a room are not affected.
- Work that needs `.env` **and** the internet, such as many deploy scripts, waits for the user each time. A rule that names the program avoids that, and then nothing limits that program.
- Docker, databases reached through a local socket, and Python's `multiprocessing.Manager` do not work in a room. Approve the program in a rule.
- `cd` in such a command does not last, and programs left running end with the command. A running development server is stopped at the first private read.
- The user's list of always allowed commands sees the new text, so the agent may ask for permission more often.
- Commands inside a skill's own text, and `Monitor` with a script, do not get a room. They are judged as before or held.
- **Counting records is a guess** from lists, tables and repeated field names. Records written as ordinary sentences count as one.
- An answer held by the record limit was already read by the server's side; what it did there is not undone.
- The notes of what was read and the list are outside the chain of records. The alerts and answers are inside it.
