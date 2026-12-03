# References

Web sources were consulted on 2 December 2026, and on 3 December for MCP-Scan's proxy mode [R4] and [R17].

- **[R1]** Model Context Protocol. *Specification.* <https://modelcontextprotocol.io/specification>
- **[R2]** HexStrike AI, MCP server for offensive-security tools. <https://github.com/0x4m4/hexstrike-ai>, pinned for CIM at commit `d689933ff579d839c676c82b231f8e98326c5f04` (`corpora/mcp/hexstrike.pin`).
- **[R3]** Agent Skills. *Specification.* <https://agentskills.io/specification>; Anthropic, "Equipping agents for the real world with Agent Skills", <https://www.anthropic.com/engineering/equipping-agents-for-the-real-world-with-agent-skills>
- **[R4]** Invariant Labs. "Introducing MCP-Scan", blog post, April 2025. <https://invariantlabs.ai/blog/introducing-mcp-scan>; source (Apache-2.0), now published by Snyk as Agent Scan: <https://github.com/snyk/agent-scan>; the proxy mode and guardrails as documented in the README of release 0.3.38, <https://github.com/snyk/agent-scan/blob/v0.3.38/README.md> (read 3 December 2026)
- **[R5]** X. Hou, Y. Zhao, S. Wang, H. Wang. "Model Context Protocol (MCP): Landscape, Security Threats, and Future Research Directions." arXiv:2503.23278, 2025 (v3, October 2025). <https://arxiv.org/abs/2503.23278>
- **[R6]** Cisco AI Defense. *MCP Scanner.* <https://github.com/cisco-ai-defense/mcp-scanner>; documentation <https://cisco-ai-defense.github.io/docs/mcp-scanner>; "Securing the AI agent supply chain with Cisco's open-source MCP Scanner", <https://blogs.cisco.com/ai/securing-the-ai-agent-supply-chain-with-ciscos-open-source-mcp-scanner>; "Cisco's MCP Scanner introduces behavioral code threat analysis", <https://blogs.cisco.com/ai/ciscos-mcp-scanner-introduces-behavioral-code-threat-analysis>
- **[R7]** Cisco AI Defense. *Skill Scanner.* <https://github.com/cisco-ai-defense/skill-scanner>
- **[R8]** NVIDIA. *SkillSpector.* <https://github.com/NVIDIA/skillspector>; "Scanning agent skills", <https://docs.nvidia.com/skills/scanning-agent-skills>
- **[R9]** AIDE. `aide(1)` manual page, <https://manpages.debian.org/bookworm/aide/aide.1.en.html>; Red Hat, *Security Guide*, "Checking Integrity with AIDE", <https://docs.redhat.com/en/documentation/red_hat_enterprise_linux/7/html/security_guide/sec-using-aide>
- **[R10]** MIT. *The Missing Semester of Your CS Education*, 2026 edition. <https://missing.csail.mit.edu/2026/>; source <https://github.com/missing-semester/missing-semester> (`_2026/`).
- **[R11]** The Falco Project. *Documentation.* <https://falco.org/docs>; <https://github.com/falcosecurity/falco>

- **[R12]** G. H. Kim, E. H. Spafford. "The Design and Implementation of Tripwire: A File System Integrity Checker." *Proceedings of the 2nd ACM Conference on Computer and Communications Security (CCS)*, 1994.
- **[R13]** S. Forrest, S. A. Hofmeyr, A. Somayaji, T. A. Longstaff. "A Sense of Self for Unix Processes." *Proceedings of the IEEE Symposium on Security and Privacy*, 1996.
- **[R14]** D. Wagner, P. Soto. "Mimicry Attacks on Host-Based Intrusion Detection Systems." *Proceedings of the 9th ACM Conference on Computer and Communications Security (CCS)*, 2002.
- **[R15]** B. Schneier, J. Kelsey. "Secure Audit Logs to Support Computer Forensics." *ACM Transactions on Information and System Security*, 2(2), 1999.
- **[R16]** S. A. Crosby, D. S. Wallach. "Efficient Data Structures for Tamper-Evident Logging." *Proceedings of the 18th USENIX Security Symposium*, 2009.
- **[R17]** Microsoft. *Agent Governance Toolkit* (MIT licence). "Introducing the Agent Governance Toolkit", April 2026, <https://opensource.microsoft.com/blog/2026/04/02/introducing-the-agent-governance-toolkit/>; *MCP Security Gateway, Version 1.0* (draft specification), <https://microsoft.github.io/agent-governance-toolkit/specs/MCP-SECURITY-GATEWAY-1.0/> (read 3 December 2026).

## Project documents cited

The plan (`docs/plan/Final_Year_Project_Latest.pdf`), the threat model (`docs/THREAT_MODEL.md`), the decision records ADR-001 to ADR-008 (`docs/decisions/`), the scorer design (`docs/T16_SHARED_SCORER_DESIGN.md`), the pipeline design (`docs/T13_PIPELINE_DESIGN.md`), the event contract (`docs/CONTRACT_V1_1.md`), the threshold sweep (`docs/results/T16_threshold_sweep.md`), the review findings (`docs/HAMZA_REVIEW.md`, `docs/FASIH_MCP_TEST_REPORT.md`) and the task files (`progress/tasks/`).
