# CIM — Continuous Integrity Monitor (short version)

The front matter of the short FYP I report, built by `scripts/report/build_thesis.py --short` from the chapters in this folder (`docs/report/build/CIM_FYP1_Report_Short.docx` and `.pdf`). The acknowledgement and the dedication are those of the full version (`docs/report/00-front.md`); the abbreviations are the ones this version uses.

## Abstract

AI agents are extended at run time by MCP servers, whose tools they call, and by agent skills, whose helper scripts they run. Both are approved once and then trusted, and nothing on the host notices when a tool's definition changes after approval (a "rug pull"), or when unchanged content starts behaving differently on a chosen input (a "trigger").

CIM, the Continuous Integrity Monitor, watches for both on the agent's host. It pins every tool definition and hashes every skill file, and records each later change with a readable diff. It captures every MCP call through a transparent proxy, traces every skill run in its own cgroup, and raises an alert naming the feature that moved when a call or run does something that tool or skill never did before. All evidence goes into one store whose records are linked by a SHA-256 hash chain.

In FYP I all six December criteria are met, five of them live in an isolated three-VM lab against the real HexStrike AI server. A rug pull, a trigger tool and a skill that leaks data on a trigger word are caught in every run, and an honest update raises no alert. A varied benign session on the real server gives 3 false alarms in 300 scored calls (1 %). Phase 1 detects and records but does not block; FYP II adds correlation, response, attestation and an adversarial evaluation.

## Abbreviations

| Abbreviation | Meaning |
|---|---|
| ADR | Architecture decision record |
| AI | Artificial intelligence |
| AIDE | Advanced Intrusion Detection Environment |
| API | Application programming interface |
| CI | Continuous integration |
| CIM | Continuous Integrity Monitor |
| eBPF | Extended Berkeley Packet Filter |
| FYP | Final Year Project |
| HTTP | Hypertext Transfer Protocol |
| IEEE | Institute of Electrical and Electronics Engineers |
| JSON | JavaScript Object Notation |
| KVM | Kernel-based Virtual Machine |
| LLM | Large language model |
| MCP | Model Context Protocol |
| PII | Personally identifiable information |
| SDK | Software development kit |
| SHA-256 | Secure Hash Algorithm, 256-bit |
| SSH | Secure Shell |
| VM | Virtual machine |
| YARA | A pattern-matching language for malware rules |
