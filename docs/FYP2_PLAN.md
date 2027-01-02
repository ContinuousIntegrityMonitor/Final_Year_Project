# FYP II plan: one set of rules for skills and MCP tools

- **Date:** 29 December 2026 (replaces the draft of 28 December)
- **Status:** DRAFT. Hamza agreed to the direction on 29 December 2026: protection against combined attacks, with plain-word rules that the user approves. Fasih's agreement and the advisor's approval are still needed.
- **Is it new? Only partly.** The research of 29 December found that the method already exists. What we did not find is a tested laptop tool that joins both sides, or a public test of it. See section 1. Do not write "new" or "first".
- **Combines:** [`FYP2_DECLARED_VS_OBSERVED.md`](FYP2_DECLARED_VS_OBSERVED.md) (Fasih, #87) and [`FYP2_LEARNED_RUNTIME_IDS.md`](FYP2_LEARNED_RUNTIME_IDS.md) (Hamza, #86).
- **Build order and MCP details:** [`FYP2_BUILD_PLAN.md`](FYP2_BUILD_PLAN.md), [`FYP2_MCP_RESEARCH.md`](FYP2_MCP_RESEARCH.md), [ADR-010](decisions/ADR-010-fyp2-direction-and-scope.md).
- **Task status:** [`progress/tasks/`](../progress/tasks/), T-19 to T-36.
- AI-drafted, 2026-12-29; not yet verified by H or F.

## 1. The claim

**CIM keeps every skill and MCP tool inside rules the user approved, and stops attacks that are split between them.**

1. **Rules in plain words.** The user says what a tool or skill is for. The agent drafts rules, and the user approves them before first use.
2. **Combined attacks.** If anything in a session reads a secret, nothing in that session may send data to a place the user has not approved.
3. **Updates.** After an update, the approved abilities stay. CIM asks only about what is different, and changed code does not start until it is approved.

**Why it is needed**
- **Split attacks work in the lab.** [One December 2026 paper](https://arxiv.org/abs/2612.41397) hid half of an attack in one part (a skill, memory or MCP tool) and half in another. Data leaked in 50.8% of 240 runs, and in 56.0% for an MCP tool with a skill. Each half passed the scanner for its kind. The one defence it tested barely helped: 65 of 150 runs still leaked, against 76 without it. We found no real victim of this kind of attack.
- **Tools can be bad from the first day.** CIM trusts the first version it sees, so our lab attacks M07, M11 and X09 were missed. Rules set by the user do not depend on learning from the tool.
- **Trusted packages turn bad.** [zotero-mcp-server 0.18.1](https://www.stepsecurity.io/blog/zotero-mcp-server-pypi-compromised) was compromised in December 2026.
- **CIM blocks nothing today.** In our lab, 0 of 44 attacks were blocked, 22 were flagged every time, 1 sometimes and 21 never.

**What is already taken.** Name these in the report:

| Idea | Who already does it | What is left for CIM to show |
|---|---|---|
| **The whole direction (closest rival)** | [agent-firewall](https://github.com/0206pdh/agent-firewall), free and early: labels data from files, shell, web, skills and MCP, asks before private data leaves, and holds a changed skill | Its page says a Python script that sends data "slips through", and that it can't recognise a skill that was bad from the start. CIM would check at system level and use rules set before first use. Network control is already on its plan |
| Ask before sending, after a secret was read | [Pipelock](https://github.com/luckyPipewrench/pipelock) (checks shell, files, web and MCP for known secrets), [aperion-shield](https://github.com/AperionAI/shield) (agent hooks and MCP), [Lockbox](https://github.com/chrismdp/lockbox) (locks on untrusted input), [taintwall](https://github.com/sara-tavakoli/taintwall) and several other MCP gateways, [ActPlane](https://github.com/eunomia-bpf/ActPlane) (labels follow a script's file reads, in the kernel), [Flowsh](https://arxiv.org/pdf/2611.41839) (labels on shell commands, with a separate module for MCP replies) | A tested link between a secret read **inside a skill's script** and an **MCP call** that sends, light enough for a laptop. Flowsh is the closest research, and the part of its paper we read shows no such case |
| Plain words turned into rules | [NVIDIA OpenShell](https://github.com/NVIDIA/OpenShell), [Progent](https://arxiv.org/pdf/2504.11703) | Comparing what the user **said**, what the tool **declares** and what it is **seen** to do |
| After an update, block only new abilities | [npm, 2023](https://arxiv.org/pdf/2305.19760), [SchemaCaps](https://arxiv.org/abs/2611.30750), mcpgawk, MCPProxy, Tank | The same for **real behaviour** of local skills. For MCP servers, [mcp-behave](https://socket.dev/npm/package/mcp-behave/overview/0.7.0) already compares files, network and programs with a saved baseline |
| Skills and MCP in one tool | [HOL Guard](https://github.com/hashgraph-online/hol-guard) | A measurement against it |
| Limits from observed behaviour, or for a changed skill | sandlock, Zeph | Per approved version, for skills and MCP servers |

**So the main result should be a measurement:** a public test of every pair of routes (skill to MCP, MCP to skill, file to MCP, and so on) that counts leaks stopped **and** honest work blocked. We found no such test for laptop tools. It keeps its value even if another tool adds the feature. The closest is Pipelock's [Agent Egress Bench](https://github.com/pipelab-org/agent-egress-bench), which already has read-then-send cases inside MCP and a set of harmless cases. Its category list has none for skill scripts. Use its cases where they fit, and add the skill routes.

## 2. How it works

1. **Describe.** The user writes a sentence, such as "This server gives me medical data. It must not send anything anywhere else."
2. **Draft.** Cursor or Claude fills in a fixed form: websites, folders, programs, whether it may write, and what must never leave. No separate API key is needed, and the user can also fill in the form by hand.
3. **Read back and approve.** CIM shows the rules using fixed sentences, not the agent's words. The user approves in CIM's own window. **The agent never approves its own rules.** The approval is tied to the version's hash and written to the evidence store.
4. **Enforce.** CIM checks each action **before** it happens. Fixed code decides, not a model.
5. **Watch the session.** Reading a secret marks the session. From then on, sending is held unless the destination is approved. Files written after that carry the mark too, because in the December paper the secret leaked into a report, not straight to the internet.
6. **Update.** The approved version keeps running while the new one waits. A remote server has no old version, so its changed tools are held.

| Action | What CIM does |
|---|---|
| Clearly breaks a rule | Block |
| New but not clearly bad, such as a new website | Hold and ask once, then remember the answer for that version |
| Only unusual compared with the past | Warn, never block |
| Rule made narrower | Apply |
| Rule made wider, or a "never" removed | Ask |

**The three-way check**

| Said by user | Declared by tool | Seen | What CIM does |
|---|---|---|---|
| No | Yes | Any | Tell the user before the first run |
| No | No | Yes | Block with the strongest warning |
| Yes | No | Yes | Allow, and note that the maker does not mention it |
| Yes | Yes | No | Offer to remove the unused permission |
| Yes | No | No | The same offer *(added in stage 7)* |
| Yes | Yes | Yes | Allow *(added in stage 7)* |
| No | No | No | Nothing *(added in stage 7)* |

Stage 7 added three cases that the first version left out. An unused permission is offered for removal only after 30 uses. The reasons are in [ADR-017](decisions/ADR-017-three-way-check.md).

**Who builds what.** Each of us stays in our own area.

| | MCP tools (Hamza) | Skills (Fasih) |
|---|---|---|
| Combined-attack job | Mark secrets in tool results, and hold calls that send | See when a script reads a secret, and stop scripts that send |
| Version identity | Tool list, start-up text, prompts, installed files and their dependencies | Every file in the skill, plus linked files |
| Rules cover | Argument names, kinds of value, websites | Programs, folders, websites |
| Where it is enforced | Proxy and HTTP gateway, before forwarding | A check before the script starts, then a sandbox |
| Missing today | `allow_call` always returns true and is never called | **File reads are not recorded** (lab X06), and files are not compared before running |

**Joint (`src/cim/common/`):** the rule format and the session mark.

**Details to get right**
- Mark the **whole session**, not matching text. A model can reword a secret, and then text matching misses it.
- Agent hooks do not say which skill is active, so skill limits apply **per session**, unless CIM starts the script itself.
- The agent's own file tools must be covered by hooks, or a secret can be read unseen.
- Learn limits inside a sandbox, never with full access.
- An ability is an effect (program, website, folder). A renamed tool with the same effect should not be blocked. A loosened safety label counts as a change. Text-only changes get a quieter notice.
- Refuse server requests to use the user's model (sampling) unless allowed (lab M14).

## 3. The fine-tuned model

The model is a helper, not the claim. It drafts permissions from a tool's description (Model 1 in #87), as a second opinion beside the user's sentence.

- **It never grants access.** The user approves, and fixed rules do the blocking.
- **It reads the description only, not the scripts.** This differs from #87 §4.1, so Fasih needs to agree.
- **Size and split:** 0.5B to 2B parameters, tuned with LoRA. Hamza prepares MCP data, and Fasih prepares skill data.
- **Compare with:** a large model with a good prompt, static checks, and the same small model without tuning.
- **Stop rule:** if it does not win by the end of March, report that and use the best simple method.
- **First to be cut** if blocking is late, unless the advisor asks for fine-tuning.

## 4. Work plan

Task IDs do not change. Changes to the approved plan are marked "Proposed change" in each task file.

| Month | Hamza (MCP) | Fasih (skills) | Joint | Done when |
|---|---|---|---|---|
| January, first week | Run agent-firewall and Pipelock on five split attacks (MCP side) | The same five (skill side) | **Go or change:** if either stops all five and honest work still finishes, change the direction before building | A short results table |
| January | T-29 part 1: check calls before forwarding, hold changed tools, refuse unreadable replies. T-21: test sets | T-30 part 1: compare files before running, **record file reads**. T-22: test sets | T-24 part 1: rule format and session mark. Test agent hooks. Pilot with 3 skills and 3 servers | A changed tool and an edited skill are stopped before use, and **one split attack is stopped end to end** |
| February | T-29 part 2: enforce rules, hold sending calls, decode common formats | T-30 part 2: sandbox scripts | T-24 part 2: plain-word rules and approval. T-25 review. T-28 comparisons | Both directions of a split attack are stopped, and normal tasks still finish |
| March | T-29 part 3: updates, rollback, placeholders for keys | T-30 part 3: rollback. T-31: update approval | Three-way check. Model (T-32). CIM as its own user | An update keeps old abilities and waits for approval of new ones |
| April | Fix weaknesses (T-33) | Attack CIM (T-33) | Approval screen (T-34), evaluation (T-35), demo (T-36) | Results table and two clean rehearsals |

**If time runs short, cut in this order:** placeholders, the model, the three-way check, rollback. **Never cut** blocking before use, the session rule or the evaluation.

**Work to reduce, if the advisor agrees:** the learned detector on live calls, the trust score (T-23), scanners beyond what T-28 needs (T-19, T-20), attestation (T-26, T-27), local LLM explanations (T-32), the desktop app and cloud hosting. ADR-008 puts the desktop app and cloud in FYP II, so dropping them needs the advisor's approval.

## 5. "Why not just run the agent in a sandbox?"

**The friend who asks this is partly right.** A sandbox is a strong first layer, and CIM should use one, not replace it. But a sandbox decides what the whole agent can reach. It does not know which tool is acting or what happened earlier.

| Case | Sandbox alone | With CIM |
|---|---|---|
| Script contacts an unknown website | Stops it, if the network is limited | Same, using a sandbox |
| Secret sent through a website or tool you allowed | Usually lets it through | Holds it after a secret was read |
| An approved tool changes its description | Does not notice | Holds it until approved |
| Local MCP server in Claude Code's Bash sandbox | [Runs outside that sandbox](https://code.claude.com/docs/en/sandboxing) | Checks its calls. Limiting what the server itself does still needs a sandbox |
| Remote MCP server | Cannot see inside it | Also cannot, but controls what is sent to it |

Running the **whole** agent in a container or virtual machine does cover local MCP servers. The agent still needs your project, keys and some websites, so an allowed route can still leak them.

**One line to say:** "A sandbox limits where the agent can go. CIM checks what each tool does there, and notices when two safe-looking steps make an attack."

This is a design argument. The evaluation must include "sandbox only" to prove it.

## 6. Secrets that leave disguised or encrypted

CIM blocks no data today, readable or not. In our lab, a plain secret in a search field was missed 5 of 5 times (M13).

**Rule: decide by what was read and where it is going, not only by what the data looks like.** Encryption hides the content. It does not hide that a secret was read, or the destination.

| How the secret leaves | Can CIM read it? | What CIM does |
|---|---|---|
| Plain text in an MCP call (JSON) | Yes, before HTTPS encrypts it | Block if it matches a known secret |
| Base64, hex, URL encoding or added spaces | Yes, after decoding | Decode a few layers with a size limit, then check again |
| Reversed, split up or reworded | Not reliably | Session rule: hold the send |
| Truly encrypted by the attacker | No | Session rule: hold the send |
| Skill script sending over HTTPS | Destination only | The sandbox allows approved websites only |
| Sent to an **approved** place | Sometimes | Ask once a secret was read, and show the size and whether it is readable |

**Steps, in order**
1. **Close the exits.** Only approved destinations are open. This is the strongest simple defence: in [one small study](https://arxiv.org/pdf/2608.27092), a fixed list of destinations stopped every encoding they tested, but it also blocks honest traffic to other places.
2. **Mark the session** when a secret is read, on either side.
3. **Check content as a helper:** known secret values, planted fake secrets, and decoding.
4. **Do not guess from unreadable data alone.** Images and zip files also look random. Before a secret is read, only warn. After that, hold and ask.
5. **Do not break open the laptop's HTTPS traffic.** It is risky, breaks some apps and costs trust.

**Changed on 30 December 2026 (ADR-018):** for a local MCP server the sandbox puts the real key in, not the proxy, so the server itself never sees it. The next paragraph is the first plan.

**Swapping secrets for placeholders (second step, for keys only).** The agent sees `{{GITHUB_KEY}}` instead of the real key. The MCP proxy puts the real key in only when the call goes to the server that key belongs to, and swaps it back out of replies. If the agent encrypts what it has, it only encrypts the placeholder. This is a [known, recommended method](https://code.claude.com/docs/en/agent-sdk/secure-deployment), so do not claim it as new.

- **Works for:** passwords and API keys, which the agent never needs to read.
- **Does not work for:** patient records, emails or code, which the agent must read to help. Those need the session rule.
- **Skills:** a script that needs a real key gets it only if the user approved it, and only with approved websites open.

**Recommendation:** build stopping first (January and February), because it covers every kind of data. Add placeholders in March if stopping works. Placeholders are cut before anything in the "never cut" list.

**Demo:** send the same fake secret as plain text, as Base64 and encrypted. CIM should stop all three, and the honest task should still finish.

## 7. Gaps to close for real use

- **Nothing may go around CIM.** Skills started directly, and agents that connect around the proxy, are not seen today (lab X12, M18).
- **Refuse what CIM cannot read.** Four lab attacks hid a changed tool list this way (M19 to M22).
- **Records can be lost.** The proxy saves calls in the background. When a session closes, the client may stop it after about 2 seconds, and unsaved calls and alerts disappear. In a test with an added delay of 0.15 seconds per save, only 11 of 37 calls were kept. Proposed fix: write each call to a small file before it is forwarded. Not started; Hamza has not approved it yet.
- **Failure must be safe.** ADR-004 lets calls through when CIM's check fails. Changed or unapproved items, and sending after a secret was read, should be held instead. This needs a new ADR.
- **New MCP version.** The 2026-07-28 specification removes `initialize` and `Mcp-Session-Id`, and CIM reads both. CIM needs its own session number.
- **Windows.** Promise Linux and WSL2 first. File checks and holding calls should also work on Windows. Test the sandbox there for one day in January.
- **Agent plugins** can carry both skills and servers, so include them.

**Laptop limits:** under 150 MB of memory with one MCP server, under 1% of one core when idle, no model kept in memory. First measurement (28 December, cloud Linux): about 58 MB for `cim watch` and 35 MB for each `cim proxy`. Repeat on both laptops, with the sandbox on.

## 8. Evaluation

**Main question:** how many attacks split between a skill and an MCP tool does each method stop, and how much normal work does it break?

| Measure | Target |
|---|---|
| Split attacks stopped before data leaves | Set after the January pilot |
| Other attacks stopped before harm | Set after the January pilot |
| **Normal tasks that still finish** | Set after the pilot, always shown beside attacks stopped |
| Honest updates wrongly blocked | At most 5 per 100 (approved plan) |
| Added delay per MCP call, 95th percentile | At most 50 ms (approved plan) |
| Questions asked per session and per update | Report the number |
| Rules too wide or too narrow, from plain words | Report both |

**Compare with:** no protection; sandbox only; **sandbox with a fixed list of destinations** (the strongest simple rival); each side checked alone (CIM without the session mark); **agent-firewall**; Pipelock; aperion-shield; HOL Guard; ActPlane if it runs on our machines; asking on every change; a fixed learned profile. Use the versions available in January and write them down.

**Test sets**
- **Split attacks, harmless copies with fake secrets:** skill reads and MCP sends, MCP reads and skill sends, plain, Base64, encrypted and reworded secrets, sending to an approved place, and a delay between the steps. Include honest tasks that read a secret and then send something allowed.
- **Equal halves:** 10 skills (Fasih) and 10 local MCP servers (Hamza), with the same steps. With 10 per side, even zero failures could hide a true rate of up to 26%.
- **Old lab attacks:** repeat the 44 in [`results/FYP2_attack_lab.md`](results/FYP2_attack_lab.md), starting from 0 blocked.
- **Rules:** sentences written by people outside the project.
- **Updates:** real ones. In our pilot, 13% of 157 skill updates clearly added a new ability. One AI labelled these, so both of us must check them.

Write the labelling rules before looking at the data. The full method is in the local file `research/02-papers-news-incidents/b-papers-competitors/evaluation-design.md`, which is not on GitHub.

**Expect false alarms.** In our lab, about 3,100 ordinary calls gave none, but 6 of 11 kinds of harmless activity were flagged. In [one study of session labels](https://arxiv.org/pdf/2505.23643v2), attacks fell from 163 of 949 to 9, but useful work fell by up to 40%. Flowsh stopped every attack in its test, but finished 58.8% of tasks against 94.1% without it in one setting. Our figures must show both sides.

## 9. Limits to state openly

- Data sent to an **approved** place can still be stolen, for example through the attacker's account on an allowed website.
- A session mark can ask too often. A user who always clicks "yes" is not protected.
- Fixed rules cannot recognise names, diagnoses or reworded private text. The medical example is protected by **where data may go**, not by understanding the data.
- A skill that only gives harmful advice, with no forbidden action, still works.
- CIM cannot see inside a remote server.
- A user can approve a bad rule.
- Our split attacks are made in a lab. We found no real case yet.

## 10. Decisions still needed

- [x] Hamza: take the MCP side of the model (28 December 2026)
- [x] Hamza: make combined attacks and plain-word rules the direction (29 December 2026)
- [ ] **Both: read by hand before claiming anything:** the full text of 2612.41397 and 2612.38895, and the full documents of agent-firewall, Pipelock and HOL Guard. If one already joins private reads across skills, shell and MCP, keep the measurement and change the claim
- [ ] Hamza: approve the fix for lost records (section 7)
- [ ] Fasih: agree to the direction, to recording file reads, and to the description-only draft
- [ ] Advisor: agree to the claim, the reduced work and the model's smaller role
- [ ] Both: choose the agent for the final demo, Cursor or Claude
- [ ] Both: write the ADR for what happens when CIM's own check fails
