# PROJECT_FUTURE — CIM FYP I + FYP II roadmap

**Updated:** 29 December 2026  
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
| FYP-36 | Desktop app + HCI dashboard (replace browser-only) | Deferred — not started |
| FYP-37 | Cursor / Claude **no-bypass** agent bridge (all MCP/skills through CIM) | Deferred — #77 ask only |
| FYP-38 | Fingerprints, version updates, **auto-disconnect / quarantine** (T-29) | Deferred — stub `allow_call` still True |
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
| FYP II product (36–38, 40, cloud, own-user, full adv. eval) | **0% product** (docs/ADR only; #77 is merged, as a document) | All implementation |
| FYP II learned IDS (A–F) | **Research only** (#86, merged) | Replaced by [`docs/FYP2_PLAN.md`](docs/FYP2_PLAN.md) |
| Enforcement (`allow_call`, disconnect) | Stub always allows; 0 of 44 lab attacks blocked ([results](docs/results/FYP2_attack_lab.md)) | T-29 and T-30, starting in January |

**Progress bar (informal):** FYP I ≈ complete for committee targets; FYP II ≈ planning + literature; first FYP II code should be **checking each call before it is forwarded** (T-29, T-30) and the shared session mark (T-24).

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
