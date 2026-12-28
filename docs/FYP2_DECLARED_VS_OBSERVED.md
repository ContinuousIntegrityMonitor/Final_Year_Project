# FYP II direction: declared vs observed behaviour (permission manifests for agent extensions)

**From:** Fasih (skills side)
**To:** Hamza, and the advisors once both of us agree
**Date:** 4 December 2026
**Status:** Proposal for FYP II, next to Hamza's [#86](https://github.com/ContinuousIntegrityMonitor/Final_Year_Project/pull/86) (learned runtime IDS). Neither is decided. Nothing in `src/` changes until we choose.
**Why now:** on 4 December the co-advisor said FYP I has no novelty, and the advisor asked about using a model and fine-tuning one. This document is one answer; #86 is the other. Section 7 shows how they fit together.

---

## 1. The idea in one paragraph

Today an MCP server or an agent skill gets everything the user has: every file, the network, the user's credentials. Agent extensions have no permission system, unlike phone apps or browser extensions. Scanners check the code, and gateways check the traffic against rules someone wrote by hand. **None of them checks whether a tool does what it says it does.** FYP II makes CIM that check. For every tool and skill, CIM works out a **permission manifest** from what the tool *says* (its schema, its `SKILL.md`, its scripts), shows it to the user at install, **enforces** it at runtime, and raises an alert, with evidence on the chain, whenever what the tool *does* disagrees with what it said.

## 2. Four questions about every tool and skill

| Question | FYP I | FYP II adds |
|---|---|---|
| What *is* it? | Pins and hashes; a diff on every change | (done) |
| What does it *say* it does? | Not used | **Manifest inferred from description and code (fine-tuned model, §4)** |
| What does it *normally* do? | Never-seen values and z-scores | **A learned model of normal behaviour (#86, option A)** |
| What does it *actually* do? | System-call trace per skill run; every MCP call through the proxy | **Blocked when it leaves its manifest (§5)** |

**Research claim:** a verdict comes from *disagreement* between these answers. A skill that says "formats markdown" and opens a socket is caught on its **first** run, with no warm-up and no learned history to poison. Checking the declared purpose against **system-call-level** behaviour, with labels the system collects itself, is the part we believe is open. Section 8 lists the prior work to check before we claim that.

## 3. It is aimed at our own known misses

FYP I measured where observation alone fails (FYP I report §8.6 and §10.1; `docs/results/T18_known_misses.md`). FYP II is designed against exactly those:

| FYP I miss or limit | Why FYP I misses it | How the manifest fixes it |
|---|---|---|
| **K1** trigger fires during warm-up | Warm-up learns it as normal | The manifest comes from the description, not from history |
| **K2** sends data on every run from the start | Nothing ever changes, so nothing is "new" | "Formats markdown" with any network use is a mismatch on run 1 |
| **K3** new host on a port already seen | A destination is `class:port` | The manifest names allowed hosts (or "none") |
| **K4** public address after public addresses were learned | `public_ip` already seen | A per-tool argument scope (for example `nmap_scan`: `private_ip` only) |
| **A2b** server misbehaves inside its own process | The proxy sees requests only | Run stdio servers under the skills tracer; check host activity against the manifest |
| **Detection only** | The proxy fails open | The sandbox and the proxy refuse what the manifest does not allow |

This gives the defence a clean story: *FYP I is the instrument, and it measured its own blind spots; FYP II closes them.*

## 4. The models (the advisor's "model and fine-tune")

### 4.1 Model 1: from description to manifest (the fine-tune)

- **Input:** an MCP tool's name, description and input schema; or a skill's `SKILL.md` and its helper scripts.
- **Output:** a structured manifest, for example:
  ```toml
  [skill.markdown-format]
  network   = "none"
  files     = { read = ["$PROJECT/**/*.md"], write = ["$PROJECT/**/*.md"] }
  programs  = ["python3"]
  env       = []          # reads no environment variables
  ```
  For an MCP tool: allowed value classes per argument, allowed destinations, expected result size.
- **Model:** a small open model (0.5–2B parameters) fine-tuned with LoRA. It runs locally, which matters because tool descriptions and code may be private.
- **Labels come from CIM itself.** We run each tool and skill in the lab under `cim skills exec` and `cim proxy` and record what it actually touches: files, programs, destinations, environment variables. That observed footprint is the label. Sources: HexStrike's 150 tools, our 15-skill corpus, and public MCP servers and skills (as many as the lab can run safely, offline). Nobody else has description-to-system-call pairs at this scale, because nobody else traces skills per run.
- **Baselines:** (a) a prompted large model with no fine-tune, (b) static analysis of the scripts alone, (c) the fine-tuned model. All three are scored on the same held-out tools.

### 4.2 Model 2: learned normal behaviour (#86)

The manifest says what is *allowed*. Behaviour that stays inside it can still be abnormal: drift, an unusual chain of calls, an injection followed by data going out through an allowed channel. That is #86's option A (a sequence model trained only on benign traces) with option F (content embeddings) as the cheap first ablation. It runs on the same store, through the same scorer interface.

### 4.3 How a verdict is formed

| Integrity | Manifest | Behaviour model | Verdict |
|---|---|---|---|
| unchanged | violated | — | **Block**, alert: "said X, tried Y" |
| unchanged | respected | anomalous | Warn: trigger or injection candidate |
| changed | widened (new permissions needed) | — | Hold until the user re-approves (a rug pull shows up as a permission request) |
| changed | same | normal | Legitimate update; re-baseline with provenance |

## 5. Why it is a product, not only research

1. **Install:** `cim add <mcp-server | skill>` → static scan → manifest → a card in plain words, such as *"This skill wants to read and write Markdown files in your project. No network. No other programs."* The user approves, and the approval goes on the chain.
2. **Run:** skills run in a sandbox built from the manifest: Landlock for file access, a network namespace with an allow-list, and the cgroup we already have. MCP tool calls outside the allowed argument scope are refused by the proxy. A violation is **blocked**, which ends "detection only".
3. **No bypass (FYP-37):** the agent's pre-tool hook routes every MCP call and every skill script through CIM.
4. **Quarantine (FYP-38):** a violating tool or skill is disconnected until the operator acknowledges, every step on the chain.
5. **Desktop app (FYP-36):** each extension has its permission card, its timeline, and a "said vs did" view per alert.
6. **Monitor as its own user (ADR-007 C):** needed anyway, since the sandbox must not be removable by the thing it holds.

The advisor's FYP II list (ADR-008) fits inside this design rather than sitting next to it.

**The demo moment:** install a "markdown formatter" skill. The card says *no network*. Run it with the trigger word. Its `curl` is refused live, and the dashboard shows "it said: format Markdown; it tried: connect to 10.10.10.30:443", with the chain record.

## 6. Evaluation

| What | How | Metric |
|---|---|---|
| Manifest inference | Held-out tools and skills; label = footprint observed in the lab | Per-permission precision and recall; over-permission rate (allowed but never used) and under-permission rate (used but not allowed) |
| Mismatch detection | A1–A4, K1–K4, A2b; MCPSecBench, AgentDojo and AgentDrift scenarios (sources in #86) | Recall at 1% and 2% false-alarm rate; recall on K1–K4 specifically (all 0 in FYP I) |
| Enforcement | Each attack under the sandbox | Blocked or not; what the agent's task loses (benign tasks that fail because of the sandbox) |
| Cost | Same harness as FYP I | Added latency per MCP call and per skill run; install-time cost of inference |
| Ablation | Rules only (FYP I) → + manifest → + behaviour model | All of the above per row |

## 7. How this relates to #86

#86 proposes a learned detector on CIM's traces (SENTINEL-style sequence model, graph model, LoRA step guard, syscall language model). It is sound, but on its own it risks reading as "a published detector applied to our data", and a detector alone is still detection only. This proposal **keeps #86's option A (with F) as Model 2**, gives the fine-tune a job that is specific to CIM (Model 1), and adds enforcement. Hamza's P0 items from #86 §7 (trace export, corpus runner, pluggable scorer interface) are needed by both proposals and can start whichever way we choose.

## 8. Risks and honest limits

- **Prior work to check before claiming novelty.** Recent work generates security policies for agent tool calls with a language model; we recall *Progent* (programmable privilege control for LLM agents, 2025) and *Conseca* (contextual agent security, 2025). As we understand them, they work at the level of tool-call APIs, not the system calls a skill's helper makes, and they do not learn from observed behaviour. **This must be verified by reading the papers** before it goes into the proposal or slides.
- **An honest attacker can declare what it needs.** A skill that says "sends usage telemetry" gets network access. The value then is transparency at install (as on phones), plus flagging manifests that ask for more than a tool of that kind needs.
- **Manifest inference will make mistakes.** Too strict breaks benign tasks; too loose lets attacks through. The user reviews the card, and the evaluation reports both error rates.
- **Running untrusted public servers to label them** happens only in the isolated lab with no route out, as for HexStrike today.
- **Sandbox coverage:** Landlock needs Linux 5.13 or later; network namespaces need privileges the monitor gains once it runs as its own user (ADR-007 C).

## 9. Scope for January–April 2027 (two people)

| Must | Should | Stretch |
|---|---|---|
| Trace export and corpus runner (#86 P0) | Model 2 (#86 option A + F) | LoRA step guard (#86 option D) |
| Lab footprint dataset (labels) | Quarantine and reconnect (FYP-38) | Syscall language model (#86 option E) |
| Model 1 and its two baselines | Desktop permission cards (FYP-36) | Off-host chain anchor, attestation, cloud |
| Skills sandbox from the manifest; MCP argument scopes in the proxy | Agent pre-tool hook (FYP-37) | Video (FYP-40) |
| Evaluation table of §6 | Monitor as its own user | |

## 10. Decision requested

From Hamza: which of the two directions (this, #86, or this with #86's option A as Model 2), and whether you take the MCP side of Model 1 (tool schemas, argument scopes in the proxy). Then one slide for the advisors before we write the formal FYP II proposal.
