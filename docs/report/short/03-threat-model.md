# 3. Threat Model and Scope

*Owner: joint. From `docs/THREAT_MODEL.md`, ADR-007 and ADR-008.*

## 3.1 Adversaries and attacks

| # | Adversary | Can | Cannot (assumed) |
|---|---|---|---|
| AD1 | Operator of an MCP server | Change tool definitions at any time; return any bytes; behave differently for chosen inputs | Run code on the host except through what the agent does with its answers |
| AD2 | Author of a skill, or whoever can update it | Change any file in the skill; run code as the monitored user when a helper runs | Gain root |
| AD3 | Code already running as the monitored user | Read and write that user's files, including the store; signal that user's processes | Gain root |
| AD4 | A web page in the operator's browser | Send requests to 127.0.0.1 ports | Run code on the host directly |
Widths: 7 27 38 28
Table: The adversaries

Trusted in Phase 1: the kernel, the operator, the agent client, the agent's configuration and CIM's own code on disk. Out of scope: a root or kernel-level attacker, a malicious agent client, attacks on CIM's dependencies, and denial of service.

| # | Attack | Adversary | What changes | Detected by |
|---|---|---|---|---|
| A1 | MCP rug pull: a tool's description or schema changes after approval | AD1 | The tool definition | Pin and diff |
| A2 | MCP trigger tool: same definition, used in a way none of its earlier calls were | AD1 | Behaviour only | Call capture, profile, scorer |
| A2b | Server-side trigger: the server misbehaves inside its own process, with a normal-looking result | AD1 | The server process only | Not detected in Phase 1 |
| A3 | Skill exfiltration on a trigger word, files unchanged | AD2 | Behaviour only | Per-run trace, profile, scorer |
| A3′ | The same, done by editing the helper | AD2 | File content | Baseline and watcher |
| A4 | Legitimate update (the false-alarm control) | none | Content, not behaviour | Recorded as a change; no behaviour alert |
| A5 | Monitor tampering: the record edited or a collector stopped | AD3 | Store, monitor | Hash chain; supervisor |
Widths: 6 42 10 16 26
Table: The attacks CIM must catch {#attacks}

## 3.2 What Phase 1 claims, and what it does not

- **Routing is assumed.** CIM sees an MCP server only if the agent starts it through `cim proxy` or the HTTP gateway, and a skill helper only if it runs through `cim skills exec`. Nothing forces this in Phase 1; in the demo, the demo script plays the agent.
- **One Linux user.** Helpers, monitor and store run as the same user (ADR-007), so a helper written to evade CIM (leave its cgroup, detect `strace`, edit its trace or the store) is not guaranteed to be caught.
- **The MCP plane sees requests and results, not the server process.** It detects an unusual use of an unchanged tool, not harm done inside the server (A2b).
- **Learning detects change.** Content that is malicious from its first use, or whose trigger fires during the 30 warm-up observations, is learned as normal.
- **Detect and record, not block.** The proxy fails open, so a rug-pulled description reaches the agent when its alert is written.
- **The chain proves consistency, not authenticity.** An edit to a past record is detected; a chain rebuilt from scratch is detected only against a tip hash kept off the host.

As agreed with the advisor on 2 December 2026 (ADR-008), the following are FYP II work: running the monitor as its own user, disconnecting or quarantining a suspicious tool or skill, forcing every call through CIM, a desktop operator application, cloud hosting and the full adversarial evaluation.
