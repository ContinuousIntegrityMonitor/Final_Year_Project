# 9. Limitations, Future Work and Conclusion

*Owner: joint.*

## 9.1 Limitations of Phase 1

| Limit | Where it is addressed |
|---|---|
| CIM sees only what is routed through it; nothing forces the routing in Phase 1 | FYP II: every call and run through CIM, with no way around it |
| Helpers, monitor and store share one Linux user, so an evasive helper can leave its cgroup or edit its trace | FYP II: CIM and its store as their own user |
| The chain proves consistency, not authenticity: a full rebuild passes without an off-host tip | Automatic off-host tip export; remote attestation |
| Warm-up learns whatever happens first (K1, K2) | Static scanners at install; review of learned profiles; declared limits per tool and skill |
| A destination is `class:port`, so a new host on a port already seen looks the same (K3) | A finer destination feature, such as the host name |
| A trigger on a value of a class already seen (K4) | A per-tool scope declared in the configuration |
| The MCP plane sees requests, not the server process (A2b) | Trace a stdio server per call |
| A scanner's result size has a long tail (3 of 300 false alarms) | Thresholds calibrated per tool on realistic benign data |
| Detection only: a rug-pulled description reaches the agent | Quarantine at the proxy |
| A legitimate change in behaviour alerts on every later run | Re-baselining with provenance |
Widths: 55 45
Table: Known limits and where they are addressed

## 9.2 FYP II

Phase 2 (January to April 2027) makes CIM reason and act: static scanner findings and one trust score per tool and skill; correlation of the two planes (unchanged content with drifted behaviour is a trigger; changed content with drifted behaviour is a malicious-update candidate; changed content with normal behaviour and valid provenance is a legitimate update); quarantine, verified rollback and re-baselining; remote attestation of the monitor with an off-host verifier; plain-words narration of alerts by a local language model; and a full adversarial evaluation against two baseline detectors at a matched false-positive rate. The items the advisor moved to FYP II (Section 3.2) are part of it.

## 9.3 Conclusion

FYP I set out to make the tools and skills of an AI agent observable: to notice when approved content changes, and when unchanged content starts to behave differently. CIM does both from one command line, on one host. It pins every MCP tool and hashes every skill file and names each later change; it captures every MCP call through a proxy that adds a tenth of a millisecond, traces every skill run in its own cgroup, and flags behaviour a tool or skill never showed before; and it keeps everything in one hash-chained store whose past cannot be edited without detection.

The six December criteria are met, five of them live against the real HexStrike server. The four scripted attacks give the expected result every time, and the honest update stays quiet. The evaluation is also clear about what it does not show: the attacks were written by the team, the benign sets are small, one realistic session gives 1 % false alarms on a long-tailed feature, and four staged variants are missed by design. Each of these points at a specific piece of FYP II work. Phase 1 can see; Phase 2 will reason about what it sees and act on it.
