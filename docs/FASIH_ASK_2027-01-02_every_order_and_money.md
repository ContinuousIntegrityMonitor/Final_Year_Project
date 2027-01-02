# Five questions for Fasih

Every order of events, money limits, visible reasons, a Defender scan, and the agent reading CIM's own records.

- **From:** Hamza, 2 January 2027
- **Nothing of this is built.** Hamza wants your answer first, because all five touch shared code or the skills side. One small part of question 3 is Hamza's own. It is built, in the pull request of `t34-visible-reasons` ([ADR-020](decisions/ADR-020-visible-reasons.md)).
- AI-drafted; not yet verified by H or F.

**Please answer with yes, later or no for each,** in the stage 10 pull request or in your part of `CONTEXT.md`.

**Please research each question deeply before you decide.** Hamza asks for this. Our arguments and suggestions come from our own short research and can be wrong or miss something. For each answer, please write down:

- what you read, with links, and what speaks against our suggestion,
- whether others have built it, and what happened,
- what it would cost in your code, in delay and in time before April, and
- your decision and the reason for it.

## 1. Should CIM check every possible order of events?

**The problem.** Several CIM programs run at the same time: the proxy, the agent hook, the gateway and the skill runner. Some faults appear only when two of them act in an unlucky order. So far we found such faults by reading and by repeating tests, which can miss one.

**The idea.** A small model describes the steps of each program. A program then goes through **all** orders of these steps and checks promises such as:

1. After a private read is noted, nothing is sent without a yes.
2. "Start afresh" never removes a read that the user has not seen.
3. One yes lets one step through, never two.
4. A closed room never has private files and the internet together.

**What a trial showed** (2 January, not in the repository):

- CIM's real decision function was run for 15,232 cases in 0.1 seconds. No promise was broken.
- A small model of the session mark found by itself the order "the sender looks at the mark, then another program reads the private file, then the data leaves". That order is real for a sender that started earlier. Stage 10 stops such a command when it runs in a room, but not an MCP call that is already on its way.

| | |
|---|---|
| **For it** | The report could say "every order of this model was tried", which is stronger than "we tested some". It runs in seconds, in Python, without a new tool |
| **Against it** | It checks a model, not the code. If the two differ, the result says nothing. Someone has to read each promise and keep the model up to date |
| **Size** | Small: about one pull request, in `tests/` only |
| **What we need from you** | The order of steps in the skill runner, and your reading of the promises |

**Hamza's side suggests: yes,** for the session mark, the list of held steps and "start afresh", and only after stage 10 is merged.

## 2. Should CIM limit money?

**The problem.** Agents can already use payment tools, also for JazzCash and Easypaisa. CIM watches where data goes, and has no idea of an amount or a receiver. In a trial with a stand-in wallet, nine refunds of Rs 50,000 to a new number passed in blocking mode.

**The idea.** A rule can say that a tool moves money, and which fields hold the amount and the receiver. CIM holds a payment when:

- the receiver is new,
- the amount is above the limit for one payment, or
- the total of the day is above its limit. Otherwise one large payment could be split into small ones.

Held payments would go on the same list as everything else. If CIM cannot read the amount, the payment is held.

| | |
|---|---|
| **For it** | Harm is immediate and easy to understand in a demo. The list and the signed yes exist already |
| **Against it** | It is a new goal next to private data, and others already have payment limits. A wrong field or unit (rupees or paisa) gives a false feeling of safety |
| **Size** | Medium: new fields in the shared rule format, the proxy, the approval page and the dashboard |
| **What we need from you** | Agreement on the rule format, and whether it belongs to FYP II at all |

**Hamza's side suggests: later,** after the tests F1 to F8, unless you or the advisor want it in the demo.

## 3. Visible reasons: should the skills side record more?

**The problem.** CIM compares a skill only with its own past. In a trial with CIM's real scorer, a made-up skill contacted the internet in every run. There was no alert, and the dashboard said "Looks normal". The user never learned what "usual" means for this skill.

**What Hamza's side has built, without you** ([ADR-020](decisions/ADR-020-visible-reasons.md)). For every tool and skill, the dashboard now shows what is usual, what was new and how CIM decided, from data that CIM already records. For example: "It contacted the internet in 30 of 30 uses."

**What only the skills side can add:**

- which program started which, and
- which files a skill reads. T-30 already proposes this, and split attacks 1 and 5 need it too.

| | |
|---|---|
| **For it** | The user sees what a skill really did, not only that it was "the same as before". In a study with 36 people, beginners judged 68% of programs correctly, and 79% with a better view of what the programs did. Practice may explain a part of that |
| **Against it** | More to record means more delay and more private detail in the records: names of files can tell something about a person. The shared record format changes |
| **Size** | Medium |
| **What we need from you** | Whether you want to build it, and which fields the record needs |

**Hamza's side suggests: yes,** the files first, because T-30 needs them anyway. Show the reasons to the user only, never to the agent, and never write "safe".

## 4. Should CIM ask Windows Defender to scan a new MCP server or skill?

**The idea.** When something new is added, Defender scans its folder for known viruses and spyware. The dashboard shows the result. Hamza asked for this idea to be looked into.

| | |
|---|---|
| **For it** | Easy to understand, and no new scanner has to be installed. CIM already copies a new version of a local server before the user approves it, which is a good moment to scan |
| **Against it** | Windows already checks new files by itself, so this mostly repeats that. VirusTotal reports that 62% of harmful skills contain no harmful code, only instructions, which are hard for an antivirus. "No threat found" can make people too sure. Developer tools are sometimes reported by mistake |
| **Limits** | Windows only, where Defender is the active antivirus. Linux would need another scanner, such as ClamAV. MCP servers on the web have no folder to scan |
| **Size** | Small to medium for MCP servers (Hamza), then small for skills (you) |
| **What we need from you** | Whether you would want it for skills at all |

**Hamza's side suggests: not now.** If it comes later, then as an optional extra that only warns: it says "no known virus found", "found" or "not checked", deletes nothing, and the user decides.

**How sure is this?** No study of Defender alone was found, and nothing was tried on Windows. Most sources were read as summaries, so open them before you quote a number: [the study with 36 people](https://www.usenix.org/system/files/conference/usenixsecurity25/sec24winter-prepub-678-lit.pdf), [VirusTotal](https://blog.virustotal.com/2026/10/from-automation-to-infection-part-iii.html).

## 5. Should CIM keep the agent from reading CIM's own records?

**The problem.** The agent may look at what CIM wrote down. In a trial with the real hook in blocking mode, `cim report`, `cim events` and opening the record file were all allowed. Until now this was on purpose: the agent cannot change the records, only look. But an agent that was misled could learn what CIM noticed, and what it did not.

**Three ways. They can be combined:**

1. **The hook refuses the reading:** these commands, and opening the record file. The user still can, in their own terminal and on the dashboard. Small. It does not stop a program that CIM cannot see through, except in a closed room, where the records are hidden already.
2. **The records belong to another Linux user.** Then the system refuses, whatever the agent starts. ADR-018 has this as an option. It is the stronger wall, but needs a set-up with administrator rights, and the hook then needs a small helper command to write its marks.
3. **CIM tells the agent less.** A refusal says what to do next, and the full reason is only for the user. Much of this is so already.

| | |
|---|---|
| **For it** | A misled agent cannot check what CIM saw and adjust to it. The records can also tell private things, such as which files were read |
| **Against it** | An agent that helps the user with CIM can no longer explain an alert, and the skills side's own commands may need the same rule. CIM cannot hide that it is running, so it must stay safe even when it is noticed |
| **Size** | The first way is small, in the shared agent hook. The second is medium |
| **What we need from you** | Which of your commands and files show records (`python -m cim.skills board`, for example), and whether an agent has a good reason to read them |

**Hamza's side suggests: yes, the first way,** and the second one as the stronger choice on Linux.
