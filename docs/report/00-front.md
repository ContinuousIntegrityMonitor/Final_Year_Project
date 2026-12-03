# CIM — Continuous Integrity Monitor

**Monitoring the tools and skills of AI agents for silent change and behavioural drift**

FYP I report (research outline) · Draft for the advisor, 3 December 2026

| | |
|---|---|
| Members | Muhammad Hamza Farooq (BSCS23057), MCP side · Muhammad Fasih Ud Din (BSCS23160), skills side |
| Advisor | Dr. Adnan Noor Mian |
| Co-advisor | Mr. Sheryar |
| Department | Department of Computer Science, Information Technology University, Lahore |
| Session | 2026–2027 |
| Repository | <https://github.com/ContinuousIntegrityMonitor/Final_Year_Project> |

## Abstract

AI coding and security agents are extended at run time by third-party content of two kinds: **MCP servers**, which advertise tools the agent can call, and **agent skills**, which are folders of instructions and helper scripts the agent can run. Both are approved once and then trusted. Nothing on the host tells the operator when a server quietly changes a tool's description ("rug pull"), or when a tool or a skill keeps its exact content but starts behaving differently on a chosen input ("trigger").

CIM is a monitor that runs beside the agent and watches for both. On the **integrity plane** it fingerprints every tool schema and every skill file and records each change. On the **behaviour plane** it captures every MCP tool call through a transparent proxy, traces every skill-helper run in its own cgroup, learns what normal use looks like, and raises an alert that names the feature that moved when a call or run falls outside it. All evidence goes into one append-only store whose records are linked by a SHA-256 hash chain, so an edit to the history is detected.

FYP I (Phase 1, "the system can see") is complete. The pipeline runs end to end from one `cim` command line, and the six December criteria C1–C6 are met, C1–C5 live in an isolated three-VM lab against the real HexStrike AI server: 30 real scans of a target VM captured through the proxy, a backdoored tool definition caught with a diff, and an unchanged tool caught being used outside the scope of all its earlier calls. Four scripted attacks give the expected result: an MCP rug pull, an MCP trigger tool and a skill that leaks data on a trigger word are each caught, and a legitimate update raises no behaviour alert. The skill attack is caught in 30 of 30 runs on the laptop and also in the lab, to the real listener; the honest update raises no alarm in 30 of 30 runs. Every attack was caught by the rule that flags a value never seen before. On 680 benign observations of four deterministic seed skills and two small test tools, the scorer gives zero false alarms at the chosen threshold (z ≥ 4); this shows that the gate works. On a varied benign session against the real HexStrike server (480 calls to six tools in the lab), it gives 3 false alarms in 300 scored calls (1 %), all three a rare large scan result; calibrating the threshold on realistic benign use is FYP II work. Phase 1 detects and records; it does not block, and it gives no guarantee against an attacker who knows CIM is there. Chapter 10 lists what it misses by design. Phase 2 (FYP II) adds correlation, response, attestation and a full adversarial evaluation.

## How this report was written

Each chapter was drafted from material in the repository (design notes, decision records, task files, test results) with an AI assistant. The team member who owns each part reviews and finalises it by hand; a chapter is final only once its owner has signed it off. Owners are named under each chapter heading. This is a draft for the advisor: the sign-offs are not yet done. Every measured number comes from a file in the repository, cited where it is used; every claim about another project cites its source (References).

The same rule applies to the code. AI assistants draft changes, and a member reviews and commits each one under their own name. The project's rules (`DECISIONS.md`) do not allow an AI tool as a commit author or co-author, and a CI check enforces this. The reason is accountability: the named author of a commit is the member who answers for it. The rule does not hide AI use, which this section and Appendix A (lectures 3 and 8) disclose.

## Contents

1. Introduction and background
2. Literature review: related projects
3. Problem definition and scope
4. Methodology and pipeline architecture
5. Mathematical formulation
6. System design
7. Experimental setup
8. Baseline results
9. Test cases
10. Limitations and FYP II

Appendix A: The Missing Semester in CIM · Appendix B: Running CIM · References
