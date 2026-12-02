# 3. Problem definition and scope

*Owner: joint. Drafted from `docs/THREAT_MODEL.md`, ADR-003, ADR-007 and ADR-008, and the plan §2.*

## 3.1 Problem statement

Given a host on which an AI agent uses a set of MCP tools and agent skills that were approved at some point in time, detect, and record as tamper-evident evidence:

1. any later change to the content of an approved tool or skill (**integrity drift**), naming what changed; and
2. any call or run whose behaviour differs from what that tool or skill normally does, even when its content is unchanged (**behaviour drift**), naming the feature that moved;

without breaking the agent's session, and without alerting on normal use.

## 3.2 What is protected

| # | Asset | Why it matters |
|---|---|---|
| AS1 | The monitored host: files, credentials, network position | What an attacker ultimately wants |
| AS2 | The approved state of every tool and skill (the baselines) | The reference everything is compared with |
| AS3 | The evidence store | Detection is only as trustworthy as its record |
| AS4 | The monitor itself: proxy, gateway, collectors, configuration | A blinded monitor reports that all is well |
| AS5 | Credentials that pass through CIM (MCP bearer tokens) | CIM sits in the path, so it could leak what it carries |
| AS6 | The operator's trust in what the dashboard says | A false "all clear", or a staged alert, defeats the purpose |

## 3.3 Attacker model

| # | Adversary | Can | Cannot (assumed) |
|---|---|---|---|
| AD1 | Operator of an MCP server | Change tool definitions at any time; return any bytes; behave differently for chosen inputs | Run code on the host except through what the agent does with its answers |
| AD2 | Author of a skill, or whoever can update it | Change any file in the skill; run code as the monitored user when a helper runs | Gain root |
| AD3 | Code already running as the monitored user (AD2 after its first run) | Read and write that user's files, including the store; signal that user's processes | Gain root |
| AD4 | A web page in the operator's browser | Send requests to `127.0.0.1` ports | Run code on the host directly |

Trusted in Phase 1: the kernel, the operator, the agent client, the agent's configuration (which routes its tools and skills through CIM) and CIM's own code on disk. Out of scope: a root or kernel-level attacker, a malicious agent client, attacks on CIM's dependencies, and denial of service against the host.

## 3.4 The attacks CIM must catch

| # | Attack | Adversary | What changes | Detected by |
|---|---|---|---|---|
| A1 | **MCP rug pull**: a server changes a tool's description or schema after approval | AD1 | The tool definition | Schema pin and diff on every later `tools/list` |
| A2 | **MCP trigger tool**: same definition, different behaviour on a chosen input | AD1 | Behaviour only | Call capture, tool profile, scorer |
| A3 | **Skill exfiltration on a trigger**: same files, but on a trigger word the helper reads something and sends it out | AD2 | Behaviour only | Per-run trace, skill profile, scorer |
| A3′ | The same, done by editing the helper | AD2 | File content | File baseline and watcher |
| A4 | **Legitimate update**: a tool or skill changes for honest reasons | none | Content, sometimes behaviour | Recorded as a change; must **not** raise a behaviour alert when behaviour is unchanged |
| A5 | **Monitor tampering**: the record is edited or a collector is stopped | AD3 | AS3, AS4 | Hash chain for edits; the supervisor for a stopped collector |

## 3.5 Scope of FYP I

The FYP I targets are the December criteria of the plan (§2.1), confirmed by the advisor on 2 December 2026:

| # | Criterion |
|---|---|
| C1 | `cim inventory` shows every bound MCP tool (with schema digests) and every installed skill (with content hashes), all recorded in the append-only store |
| C2 | A live benign session against HexStrike AI through the proxy; every tool call captured and visible |
| C3 | Rug-pull detection: swapping to a backdoored server version fires a schema-drift alert with a human-readable diff |
| C4 | Trigger detection: a trigger fires a behaviour alert that names the drifted feature while the artefact hash is shown unchanged |
| C5 | `cim status` shows inventory, events and alerts; chain verification passes |
| C6 | A backup video recorded; the demo script committed to the repository |

**Agreed with the advisor for FYP II** (ADR-008): running the monitor as its own operating-system user; automatically disconnecting or quarantining a tool or skill; forcing the agent to send every call through CIM with no way around it; a desktop application in place of the browser dashboard; cloud hosting; and the full adversarial evaluation.

## 3.6 The precise claim for Phase 1

In Phase 1 the helpers, the monitor and the store all run as the same Linux user. That shapes what CIM can honestly claim (ADR-007):

> Behaviour is attributed per invocation and cannot be missed by a short-lived process. Against a helper that actively evades the monitor (leaving its cgroup, tampering with its trace), Phase 1 gives no guarantee: helpers and the monitor share one user. Phase 2 separates them.

And for coverage, which bounds both planes:

> CIM sees what is routed through it: an MCP server that the agent starts through `cim proxy` or reaches through the gateway, and a skill helper that the agent harness runs with `cim skills exec`. In Phase 1 nothing forces that routing, and the agent's own configuration is not watched, so a server or helper reached some other way is not monitored. What the agent itself does because a skill's instructions told it to (for example a shell command it runs on its own) is outside both planes: CIM hashes a skill's instructions but does not interpret them. Forcing every call and run through CIM is FYP II work (ADR-008).

In the demo, the skills half plays the harness: the demo script calls `cim skills exec` itself.

And for the store (threat model §7):

> Edits to recorded payloads, dates and attribution are detected. A chain rebuilt from scratch is detected only against a tip hash kept off the host.
