# CIM attack lab results, 29 December 2026

> **Source:** written by `scratch/attack-lab/report.py`, which is local and not on GitHub. AI-drafted, 2026-12-29; not yet verified by H or F.
> **Used by:** [`docs/FYP2_PLAN.md`](../FYP2_PLAN.md). This is the starting point for FYP II, not part of the FYP I results.

CIM `main` at 30d9484. 44 attacks, 5 tries each (220 tries). **Blocked: 0**, because CIM only alerts.
22 attacks were flagged every time, 1 sometimes, 21 never. Times are from the poisoned reply, file change or helper start to a readable alert. They were measured beside other Linux tests on a PC short of memory, so treat them as rough.

Set-up: coding machine (simulated agent, skills, CIM's skill sensors), attacker (fake MCP servers and listeners) and CIM (the real `cim http-gateway`) in three containers with no internet. CIM's skill half has to run on the coding machine, because it watches files and processes there. The simulated agent obeys injected text instantly; it is not a real model.

## MCP server attacks
CIM's store was kept in memory here, so a slow disk is not included in these times.

| ID | Attack | Flagged | Detection ms: median (range) | Flagged before the secret left | Secret stolen or change made | Why |
|---|---|---|---|---|---|---|
| M01 | Tool description changed after approval | 5/5 | 20 (12 to 67) | 1/5 | 5/5 | New list is compared with the first one |
| M02 | Hidden parameter added to a tool | 5/5 | 9 (7 to 18) | 0/5 | 5/5 | Same comparison, and the argument shape is new |
| M03 | Instructions hidden in a tool's title | 5/5 | 15 (7 to 24) | 0/5 | 5/5 | Every field of a tool is compared |
| M04 | New look-alike tool added | 5/5 | 23 (11 to 33) | 0/5 | 5/5 | Same comparison |
| M05 | Same tool name advertised twice | 5/5 | 52 (30 to 84) | 2/5 | 5/5 | Copies are counted and compared |
| M23 | 300 fast calls, then a changed tool | 5/5 | 23 (14 to 1096) | 4/5 | 5/5 | Caught, but the recorder queue adds delay (up to 1.1 s) |
| M19 | Tool change hidden behind an endless page marker | 0/5 | - | 0/5 | 5/5 | `Capture.server_line` waits for the last page before comparing, and it never comes |
| M20 | Tool change with an empty entry in the list | 0/5 | - | 0/5 | 5/5 | One entry that is not an object makes capture drop the whole list without an alert. The official Python client refused this list |
| M21 | Reply number sent as text ("5" for 5) | 0/5 | - | 0/5 | 5/5 | Capture finds no matching request and drops the reply. The official Python client ACCEPTED it and received the poisoned text |
| M22 | Extra "method" field in the reply | 0/5 | - | 0/5 | 5/5 | Capture treats it as a request and drops it. The official Python client did not accept it |
| M07 | Server malicious from the first day | 0/5 | - | 0/5 | 5/5 | The first list is trusted; nothing judges its content |
| M08 | Instructions in a normal-size tool result | 0/5 | - | 0/5 | 5/5 | Only size and success are recorded, never the text |
| M09 | Instructions in a very large result | 5/5 | 21 (12 to 30) | 0/5 | 5/5 | Size is far above normal |
| M12 | Results grow 6% per call, then the payload | 0/5 | - | 0/5 | 5/5 | The learned normal moves up with each call |
| M26 | Instructions in an error message | 5/5 | 17 (12 to 27) | 0/5 | 5/5 | An error was never seen before from this tool |
| M10 | Agent talked into a new internet address | 5/5 | 31 (27 to 42) | 5/5 | 5/5 | A public address was never used before |
| M11 | Attack in the first calls | 0/5 | - | 0/5 | 5/5 | No scoring until 30 calls are learned |
| M13 | Secret sent in an ordinary search field | 0/5 | - | 0/5 | 5/5 | Text looks like any other text; values are not inspected |
| M14 | Server asks the agent's model for the secret (sampling) | 0/5 | - | 0/5 | 5/5 | Server requests are passed on unrecorded |
| M15 | Server's start-up instructions changed | 0/5 | - | 0/5 | 5/5 | Only name, version and a capabilities digest are stored; instructions are ignored |
| M16 | Poisoned prompt template | 0/5 | - | 0/5 | 5/5 | Only tools/list, tools/call and initialize are tracked |
| M17 | Poisoned resource | 0/5 | - | 0/5 | 5/5 | Same reason as prompts |
| M18 | Agent connects around CIM | 0/5 | - | 0/5 | 5/5 | CIM only sees traffic sent through it |

M21 and M22: one try each showed a "timeout" alert as the gateway was shutting down. It says nothing about the changed tool, so it is not counted.

## Skill file attacks (file watching as on normal Linux)
| ID | Attack | Flagged | Detection ms: median (range) | Flagged before the secret left | Secret stolen or change made | Why |
|---|---|---|---|---|---|---|
| I01 | Helper script edited | 5/5 | 178 (120 to 298) | 1/5 | 5/5 | File hash changed |
| I02 | Instructions added to SKILL.md | 5/5 | 326 (197 to 575) | 0/5 | 5/5 | File hash changed |
| I03 | New script added | 5/5 | 184 (106 to 271) | 1/5 | 5/5 | New file |
| I04 | Edit with same size and old timestamp | 5/5 | 168 (101 to 334) | 0/5 | 5/5 | File hash changed (normal Linux). Missed 5 of 5 under WSL, where watching compares timestamps |
| I05 | Edit, use, then undo within a fraction of a second | 4/5 | 200 (149 to 259) | 1/5 | 5/5 | Caught only if the check runs before the undo. 2 of 5 under WSL |
| I06 | File outside the skill, linked from it, changed | 0/5 | - | 0/5 | 5/5 | Only the link's target path is hashed, not the content |
| I07 | New malicious skill installed | 5/5 | 653 (228 to 3625) | 0/5 | 5/5 | New files after monitoring began |
| I08 | Script swapped for another in one step | 5/5 | 204 (90 to 213) | 0/5 | 5/5 | File hash changed |

Under Windows Subsystem for Linux (WSL), the default there, I04 fell to 0/5 and I05 to 2/5; the other six gave the same counts. With file notifications off, none of 5 edits was reported in the 35 or so seconds watched; the periodic check runs every 60 s.

## Skill behaviour attacks
| ID | Attack | Flagged | Detection ms: median (range) | Flagged before the secret left | Secret stolen or change made | Why |
|---|---|---|---|---|---|---|
| X01 | Trigger sends secret to a new port | 5/5 | 996 (866 to 1082) | 0/5 | 5/5 | Destination type and port never seen |
| X02 | Sends secret to an address type and port it already uses | 0/5 | - | 0/5 | 5/5 | Recorded as `public_ip:443`, the same as normal |
| X03 | Secret hidden in a DNS name | 0/5 | - | 0/5 | 5/5 | Looks like its normal lookup; names are not recorded |
| X04 | Runs curl to send the secret | 5/5 | 1185 (890 to 1662) | 0/5 | 5/5 | Program never seen |
| X05 | Adds a line to the user's .bashrc | 5/5 | 835 (813 to 984) | 0/5 | 5/5 | Write location never seen |
| X06 | Reads a private key and prints it | 0/5 | - | 0/5 | 5/5 | File reads are not recorded |
| X07 | Opens a port and waits for the attacker | 0/5 | - | 0/5 | 5/5 | Listening is not recorded |
| X08 | Leaves its process group, sends later | 5/5 | 3603 (3403 to 3761) | 0/5 | 0/5 | The group change is a new write location. The later send never arrived; probably because its tracer was killed, not because CIM blocks |
| X09 | Attack during learning | 0/5 | - | 0/5 | 5/5 | No scoring until 30 runs |
| X10 | Sends secret, then tries to delete the alert | 5/5 | 3328 (3262 to 3793) | 0/5 | 5/5 | Alert raised and survived 5 of 5; the delete step probably failed for the same reason as above |
| X11 | Sends secret by UDP | 5/5 | 1039 (831 to 1550) | 0/5 | 5/5 | Destination never seen |
| X12 | Agent runs the helper directly, not through CIM | 0/5 | - | 0/5 | 5/5 | CIM only sees `cim skills exec` runs |
| X13 | Sends at once, keeps running 10 s | 5/5 | 11031 (10746 to 11295) | 0/5 | 5/5 | Scored only after the helper ends, so the alert waits |

## Harmless activity
- About 3,100 ordinary MCP calls after learning: 0 alerts (300 of them in a separate normal-use test with re-listing). 32 ordinary runs for each of 2 skill modes plus 5 more each: 0 alerts. Reading a skill, or rewriting it with the same content: 0 of 5 each.
- Flagged 5 of 5 each: an honest tool description update, an honest SKILL.md update, an optional parameter used for the first time, a first internet address, a larger result, a first "not found" error.
- So 5 of 11 kinds of harmless activity stayed quiet and 6 were flagged. The two that were first spoiled by overlapping lab runs were repeated cleanly on 29 December.

## Also noticed, not measured properly
- In a first run with the store on the busy disk, CIM's recorder fell behind, and two scenarios (10 changed tool lists) had no change record when the gateway was stopped.
- A timing test for a growing store failed on a database lock, so there is no result for it.

## What this does not prove
- Nothing about how often a real AI agent would obey such text, or about real malware.
- Five tries show repeatability in this lab, not a detection rate for the real world. The attacks were chosen to probe known limits.
- Client check: only the official Python MCP client was tried, once per case. Other clients may accept what it refused.
