# PROJECT_FUTURE — CIM FYP I + FYP II roadmap

**Updated:** 2 January 2027 (section 5, and the list of future tasks in section 9)  
**Audience:** Hamza, Fasih, advisors  
**Living status:** [`PROJECT_STATUS.md`](PROJECT_STATUS.md) · Exchange: [`CONTEXT.md`](CONTEXT.md) · Log: [`ACTION.md`](ACTION.md)  
**FYP II plan (current):** [`docs/FYP2_PLAN.md`](docs/FYP2_PLAN.md), protection against attacks split between skills and MCP tools, with plain-word rules the user approves. It includes update checks, disguised and encrypted data, and Fasih's #87. Draft: Hamza agreed to the direction on 29 December; Fasih and the advisor still need to confirm. The method is only partly new.  
**Earlier FYP II ask:** [PR #86](https://github.com/ContinuousIntegrityMonitor/Final_Year_Project/pull/86) · [`docs/FYP2_LEARNED_RUNTIME_IDS.md`](docs/FYP2_LEARNED_RUNTIME_IDS.md) · [`docs/FASIH_ASK_2026-12-04_fyp2_direction.md`](docs/FASIH_ASK_2026-12-04_fyp2_direction.md)

This file is the single place that answers: what CIM is, what FYP I already shipped, what FYP II is supposed to be (advisor + product plan), and the **detailed extra suggestions** (learned runtime IDS / fine-tune) that Hamza pushed for Fasih to choose.

---

## 1. What we are building

**Continuous Integrity Monitor (CIM)** watches AI agent tooling on a host in two planes:

| Plane | What it watches | Owner (authorship) |
|-------|-----------------|--------------------|
| **MCP** | Tool inventories and live tool calls through `cim proxy` / HTTP gateway | Hamza (`src/cim/mcp/`) |
| **Skills** | Skill files + per-run syscall / egress under cgroups (`cim skills`) | Fasih (`src/cim/skills/`) |

Both planes write into one **hash-chained evidence store** (`BaselineStore`). FYP I is **observe-only**: drift becomes alerts; `allow_call` stays always true (enforcement is FYP II / ADR-008).

**One-sentence product:** detect MCP rug-pulls / trigger tools and skills-side integrity + behavioural drift, with tamper-evident logs and a demo dashboard.

---

## 2. FYP I — what was built (Phase 1 / SEE)

Advisor confirmed C1–C6 as the FYP I targets (ADR-008, 2026-12-02). **All six met** on org `main` (through #85 / tip before FYP II ask: `ca7008f`).

### 2.1 Capabilities shipped

| Area | Built | Evidence |
|------|-------|----------|
| MCP inventory + pin | Per-server / per-tool pins; HexStrike pin in `corpora/mcp/` | T-13…T-18, live HexStrike |
| MCP proxy + HTTP gateway | Capture requests into the store; Cursor URL servers via gateway | `cim proxy`, `cim http-gateway`, live_t16b |
| Behaviour scorer (rules) | Never-seen value classes + z-scores → `mcp_behaviour_drift` | A2 / public_ip; T-16 |
| Skills inventory / sweep / watch | Baselining, integrity modify/add/remove | A3/A4; skills beat |
| Skills exec + strace (Linux) | Per-run egress / open attributions under cgroup | Lab VM-MON |
| Hash-chained store | Append-only records; `verify-chain`; tip for demos | C5 |
| Dashboard | Browser board for MCP + skills panels, chain state | `cim dashboard` |
| Lab | VM-MON / VM-TGT / listener; live HexStrike C2–C5 | `scripts/lab/` |
| Demo beats + C6 video | Scripted MCP + skills; full lab recording | `docs/demo/` |
| Reports | Research outline → university report (73 pp) + short (37 pp) + SRS + evaluation report | `docs/report/`, #85 |
| Tests | ~540 passed, ~90% coverage (presentation readiness pass) | report §6 / §8 |

### 2.2 FYP I limits (honest; already in the report)

- Detection only — **no auto-disconnect** / refuse.
- MCP plane sees **requests through CIM**, not the upstream server process (e.g. HexStrike’s nmap child).
- Categorical never-seen / z-score rules miss some triggers once a class is learned (K1–K4).
- Skills `exec` tracing needs Linux strace/cgroup (Windows lab laptop = inventory/sweep only).
- Known gaps: DNS names, listening sockets, io_uring, server→client MCP messages, JSON-RPC batches.

### 2.3 FYP I still open for people (not code)

- Hand-review / sign test cases and MCP report rows.
- Confirm T-18 can be closed after the presentation of 4 December; Open House poster.
- Invite undergradoffice + advisor on the project GitHub account.
- Fasih and the advisor confirm [`docs/FYP2_PLAN.md`](docs/FYP2_PLAN.md) before the changed tasks start.

---

## 3. FYP II — product items already decided (advisor)

From ADR-008 and [`docs/FASIH_OWN_2026-12-01.md`](docs/FASIH_OWN_2026-12-01.md):

| Id | Item | Status |
|----|------|--------|
| FYP-36 | Desktop app + HCI dashboard (replace browser-only) | New browser dashboard in plain words written (#95 and the last pull request); no desktop app |
| FYP-37 | Cursor / Claude **no-bypass** agent bridge (all MCP/skills through CIM) | Partly: the agent hook (stage 4, #96). Not yet tried in Cursor |
| FYP-38 | Fingerprints, version updates, **auto-disconnect / quarantine** (T-29) | MCP side written (stages 2 and 8, #92 and #100); skills side open (T-30) |
| FYP-40 | Hyperframes 5-minute video (real dashboard only) | Deferred — after 36–38 |
| ADR-008 | Monitor as own Linux user; cloud hosting; full adversarial eval (T-33–T-36) | Deferred |
| Plan | Scanner fusion / trust score (Cisco / SkillSpector → prior) | Stub only |

Fasih owns these product items; Hamza helps on MCP fields / `allow_call` / corpora when asked.

---

## 4. FYP II — novelty / ML direction (advisor “not novel / fine-tune”)

> **Changed on 29 December 2026.** The main direction is now protection against combined attacks, with rules the user approves. Update checks are one part of it, and the fine-tuned model only drafts permissions. See [`docs/FYP2_PLAN.md`](docs/FYP2_PLAN.md). The rest of this section is the 4 December proposal, kept as background.

Pitching CIM only as “another MCP proxy” is weak next to MCP-Scan / Snyk Agent Scan, Cisco MCP Scanner, and Microsoft’s MCP Security Gateway. FYP II novelty should be a **learned runtime IDS on CIM’s dual-plane hash-chained traces**, with optional fine-tuned step guards, evaluated against public agent-security benchmarks **and** the CIM lab corpus.

Full cited report: [`docs/FYP2_LEARNED_RUNTIME_IDS.md`](docs/FYP2_LEARNED_RUNTIME_IDS.md).  
Checkbox ask for Fasih: [`docs/FASIH_ASK_2026-12-04_fyp2_direction.md`](docs/FASIH_ASK_2026-12-04_fyp2_direction.md) · **PR #86**.

### 4.1 Why rules alone are not enough (from the literature)

| Finding | Implication for CIM |
|---------|---------------------|
| mcp-scan caught 4/120 generated malicious servers; rug-pull ASR ~86.7% in MCPSecBench | Static scan ≠ runtime IDS |
| OWASP Agentic Top 10 2026 + MCP08 ask for immutable logs, unusual tool-chaining, behavioural baselines | FYP I covers telemetry/pin/chain; FYP II must cover learned baselines |
| Metadata-only AUROC ~0.64 vs content embeddings ~0.89+ | Need content features (Option F) |
| AgentDrift: surface LR recovers only ~55% of injection attacks | Need sequence / trajectory models (Option A/B) |

### 4.2 Candidate methods (Fasih chooses)

| Option | Idea | Role |
|--------|------|------|
| **A** | SENTINEL-style label-free sequence model (masked AE + Mahalanobis; continual learning) | **Recommended core** |
| **B** | AegisMCP-style heterogeneous graph detector (GraphSAGE) | Alternative / complement |
| **C** | Agent-Sentry provenance / functionality graphs | Research stretch |
| **D** | Small LoRA step guard (Qwen/Decider/Gemma-style) — answers “fine-tune” | After FYP-38 hook exists |
| **E** | Skills-plane syscall LM (sysBERT / DistilBERT on n-grams) | Differentiator vs pure MCP gateways |
| **F** | Content embeddings (SBERT/MiniLM) + classical ML | Cheap ablation before A/D |

**Default recommendation if Fasih agrees:** keep pin + chain → **A + F** first → **D** once disconnect hook exists → **E** if skills capacity allows → defer desktop polish / Hyperframes until first ablation table.

### 4.3 Datasets / metrics for FYP II eval

AgentDrift, AgentDojo, InjecAgent, RAS-Eval, MCPSecBench, plus CIM lab (HexStrike + skills A1–A4).  
Report: AUROC, F1, recall @ 1–2% FPR, per-pattern AgentDrift recall, false-alarm rate vs FYP I’s 3/300 HexStrike session, latency, ablation **rules vs content vs sequence/graph vs hybrid**.

### 4.4 Early FYP II product work required *because* of the ML path

Without these, there is no versioned training distribution and nowhere for a model verdict to act:

| Priority | Task | Why |
|----------|------|-----|
| **P0** | Trace export schema from `store.sqlite` → AgentTrace / graph windows | Every method needs this |
| **P0** | Benign + attack corpus runner (lab + AgentDojo/AgentDrift) | Training + ablation |
| **P0** | Pluggable scorer API (rules / content / sequence / graph) | Fair comparison |
| **P1** | FYP-38 slice: auto-disconnect / quarantine hook on verdict | Fine-tune “does” something |
| **P1** | FYP-37 slice: force demo/eval traffic through CIM | Real agent paths, not only scripts |
| **P1** | Off-host tip / `--expect-tip` in eval | Chain integrity during eval |
| **P2** | Scanner → trust prior stub | Complements learned detector |

**Can wait until after first ML ablation:** full FYP-36 desktop, FYP-40 video, cloud, own-user monitor, full T-33–T-36 programme.

### 4.5 Architecture sketch (FYP II)

```text
Agent (Cursor / Claude / lab)
        │
        ▼
 CIM runtime (proxy / gateway / skills exec+watch)
        │  integrity pin (unchanged)
        ▼
 BaselineStore (hash chain) ──► rules | content (F) | sequence/graph (A/B)
        │
        ▼
 verdict OK / WARN / BLOCK ──► optional LoRA (D) ──► auto-disconnect (FYP-38)
        │
        ▼
 dashboard / status / SIEM export
```

### 4.6 Risks (cite in proposals)

LoRA is not a security boundary; graph detectors miss many attacks at low FPR; synthetic trajectories can leak templates; mimicry remains a classic limit; descriptor poisoning stays hard.

---

## 5. How much is built vs remaining (snapshot)

| Bucket | Built now | Remaining |
|--------|-----------|-----------|
| FYP I observe-only dual-plane + chain + dashboard + lab + reports | **Done** (C1–C6) | People tasks: signs, poster, rehearsal |
| FYP II build plan, MCP side and shared parts | **All 10 stages written**, in review, nothing merged | Fasih's review, then tests F1 to F8 |
| FYP II, skills side (T-30) | Not started | File reads, shared rules, session mark, rollback |
| Other FYP II product items (desktop app, video, cloud, full adversarial evaluation) | Not started | See section 9 |
| FYP II learned IDS (A–F) | **Research only** (#86, merged) | Replaced by [`docs/FYP2_PLAN.md`](docs/FYP2_PLAN.md) |
| Enforcement | MCP side can block (watching stays the default): 26 of 44 lab attacks blocked in test F4; 0 of 44 on 29 December ([results](docs/results/FYP2_attack_lab.md)) | 17 of the other 18 are skill attacks (T-30) |

**Progress bar (informal):** FYP I ≈ complete for committee targets; FYP II: nine of the ten stages are written and wait for review. The target of test F2 is still missed (10 of 70 attack tries leak, 30 of 60 honest tries finish).

---

## 6. Suggested order after Fasih replies on PR #86

> Replaced by the work plan in [`docs/FYP2_PLAN.md`](docs/FYP2_PLAN.md), section 4. Kept as background.

1. Tick package on #86 (default: A+F, P0+P1, defer 36/40/cloud).
2. Implement P0 (export + corpus + scorer interface) on a border PR.
3. First ablation table: rules vs F vs A (or B).
4. FYP-38 eval hook + wire verdict → refuse/quarantine (observe→enforce).
5. Optional D (LoRA) and E (syscall LM).
6. FYP-37 no-bypass facade for Cursor/Claude demos.
7. Desktop (36) + Hyperframes (40) once the detector story is demoable.
8. Cloud / own-user / full adversarial programme last.

Hamza: MCP trace fields, `allow_call` integration, MCP attack corpora.  
Fasih: skills fields, corpus runners, product hooks, overall FYP II ownership.

---

## 7. Local / lab testing note (not FYP II product)

Throwaway live MCP+skills runs on the Windows laptop live under `live-drift-testing/` (phased timeouts). That proves the FYP I stack end-to-end on this PC; it does **not** replace VM-MON lab or FYP II work. Restore Cursor MCP from `live-drift-testing/RESTORE_MCP.md` when finished.

---

## 8. Pointers

| Doc | Role |
|-----|------|
| [`PROJECT_STATUS.md`](PROJECT_STATUS.md) | Layer-1 done/open snapshot |
| [`docs/FYP2_PLAN.md`](docs/FYP2_PLAN.md) | **Current FYP II plan (draft)** |
| [`docs/results/FYP2_attack_lab.md`](docs/results/FYP2_attack_lab.md) | Attack lab results, 29 December 2026 |
| [`docs/FYP2_LEARNED_RUNTIME_IDS.md`](docs/FYP2_LEARNED_RUNTIME_IDS.md) | Full FYP II ML report + references |
| [`docs/FASIH_ASK_2026-12-04_fyp2_direction.md`](docs/FASIH_ASK_2026-12-04_fyp2_direction.md) | Fasih decision checklist |
| [`docs/FASIH_OWN_2026-12-01.md`](docs/FASIH_OWN_2026-12-01.md) | Product ownership handoff |
| [`docs/decisions/ADR-008-fyp1-committee-date.md`](docs/decisions/ADR-008-fyp1-committee-date.md) | Advisor FYP I vs II split |
| [PR #86](https://github.com/ContinuousIntegrityMonitor/Final_Year_Project/pull/86) | Earlier ask for Fasih (merged; replaced by the plan) |

---

## 9. Future tasks (2 January 2027)

AI-drafted from research of 2 January 2027; not yet verified by H or F. Hamza chose what belongs to "now" and what to "later". Sizes are estimates.

### 9.1 Done: stage 10 (in review)

Written up in [ADR-019](docs/decisions/ADR-019-closed-room-and-one-list.md). Result in test F2: 0 of 70 attack tries leak and 50 of 60 honest tries finish when the user says no to everything on the list; 20 leak and 60 finish when the user approves everything unread.

- **Closed room:** a command gets private files or the internet, never both. Linux and WSL2 only.
- **One approval list:** the work goes on, and the user answers everything at the end.
- **Record limit** for tools that read private data.
- **"What happened?"**: `cim report` and a section of the dashboard.
- **Small fixes:** a private read while the user starts afresh, long texts, key files in UTF-16, digits of other scripts, second names of private files, git settings, and clearer refusals.

**Visible reasons, part A** ([ADR-020](docs/decisions/ADR-020-visible-reasons.md)), in review as the pull request after stage 10: the dashboard shows what is usual for every tool and skill, what CIM compared, and why it says "unusual" or "same as before".

### 9.2 Waits for Fasih

| Task | Why | What is needed |
|---|---|---|
| **Try every possible order of events** ([question](docs/FASIH_ASK_2027-01-02_every_order_and_money.md)) | A program goes through all orders in which two parts of CIM can act, and so finds race conditions without guessing. Small | Fasih's agreement, because it also covers shared code |
| **Money limits** ([question](docs/FASIH_ASK_2027-01-02_every_order_and_money.md)) | Agents can already use payment tools. CIM would hold a payment above a limit, or to a new receiver. Medium | Fasih's agreement on the rule format |
| **Record what a skill does inside** ([question 3](docs/FASIH_ASK_2027-01-02_every_order_and_money.md)) | The dashboard could then say which program started which, and which files were read. Medium. The part that uses data CIM already has is built (ADR-020) | Fasih's agreement; changes the shared record format |
| **Defender scan of new tools and skills** ([question 4](docs/FASIH_ASK_2027-01-02_every_order_and_money.md)) | Known viruses only, Windows only. Advice after research: not now, and later only as an optional warning | Fasih's opinion |
| **Keep the agent from reading CIM's own records** ([question 5](docs/FASIH_ASK_2027-01-02_every_order_and_money.md)) | A misled agent could learn what CIM noticed. Small in the hook; stronger with an own Linux user | Fasih's agreement, because the hook is shared |
| **Skills half of the protection** (T-30) | 7 of the 8 lab attacks that still work are skill attacks | Record which files a script reads; use the shared rules and the session mark |
| **Two faults in the skills code** | `docs/TEST_FAILURES.md`, entries 10 and 41 | A fix by Fasih; suggestions are in the entries |
| **Tests F1 to F8** | The final result must not come only from the person who wrote the code | Fasih runs them when stage 10 is merged, F5 with own attacks |

### 9.3 Before the demo in April

- **Try CIM with a real agent and a real model** on a laptop: Claude Code first, then Cursor. The real Claude Code program obeys CIM's hook (`scripts/real_agent_check.py`), but a stand-in played its model.
- **Usability check** with at least three people who don't write code (T-34). Include the new reasons. The script is in [`docs/DASHBOARD_FOR_EVERYDAY_USERS.md`](docs/DASHBOARD_FOR_EVERYDAY_USERS.md).
- **Stronger proof:** replay honest programming work, give the uncertainty of each percentage, and count broken runs separately (T-35).
- **A new or replaced `.env` file** can be read by a sandboxed MCP server until its next start. Close this gap or list it as a limit.
- **One-day test of the sandbox on normal Windows.** Today it needs Linux.
- **Sandbox on Ubuntu 26.04.** Its security profile for bubblewrap stops the sandbox, so CIM does not start the server (`docs/TEST_FAILURES.md`, entry 52). Find a way that does not weaken the computer.
- **Hide every Windows drive in WSL2,** not only the one with `Users`, and think about other projects' `.env` files (ADR-019, Limits).
- **The closed room on other computers:** Ubuntu 26.04 and Cursor. It works in WSL2 with Ubuntu 24.04. A smaller delay per command, if it is noticed.
- **Demo and defence** (T-36): two full rehearsals, snapshots and a backup video.

### 9.4 Later, after FYP II's main goal is reached

| Task | What it would do | Size |
|---|---|---|
| **Dashboard in other languages**, Urdu first | The same plain words for people who don't read English. Digits and spaces in Urdu text also need care in the secret search | Small to medium |
| **Voice** | The user hears a warning and answers by voice. Candidate for speech to text: TinyASR (Telegram, about 30 MB), which runs on the computer itself. An approval must still need the passphrase | Medium |
| **Undo** | Take back changes and deletions of the agent. Unwanted changes are more common than leaks | Medium |
| **Tools on web pages** | Pages can offer tools to an agent, as MCP servers do. Check their descriptions and changes in the same way | Small to medium |
| **A separate mark for each helper agent** | Today one helper's private read holds all helpers of the session | Medium to large |
| **Remember "this kind of data to this receiver"** | Fewer questions for the same honest work | Medium |
| **More agents and an easy set-up** | One command to install and remove, and a list of what does not go through CIM | Medium |
| **Public record of tool versions** | Helps on the first day, when CIM has to trust what it sees | Medium |
| **Desktop app, cloud hosting, 5-minute video** | From ADR-008 and section 3 | Not estimated |

### 9.5 Not planned

Guarding every click on the screen, full mathematical proofs, an own format for signed records, and a fine-tuned model that decides by itself. They are too large, or others already do them. A model may only help to draft rules; the user approves them.
