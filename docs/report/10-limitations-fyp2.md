# 10. Limitations and FYP II

*Owner: joint. Drafted from `docs/THREAT_MODEL.md` §6, ADR-007, ADR-008, the scorer design §12 and the plan §7.*

## 10.1 What Phase 1 does not withstand

Each limit below was reproduced or follows from the design, and each is written down in the threat model with where it is fixed or planned.

| Limit | Why | Where it is addressed |
|---|---|---|
| **One user for helpers, monitor and store.** A helper that actively evades can move a process out of its cgroup, tamper with its own trace file, or edit the store | cgroups and files of one Linux user are a convention, not a boundary | FYP II: the monitor and the store run as their own `cim` user, with a root-owned launcher (ADR-007 option C) |
| **A traced helper can tell it is traced** and behave well | `TracerPid` in `/proc/self/status` | FYP II if the adversarial evaluation needs it: eBPF in place of `strace` |
| **The chain proves consistency, not authenticity.** Whoever can write the file can rebuild a whole new chain | The chain has no key and no anchor off the host | Today: compare the tip with a copy kept off the host (`--expect-tip`). FYP II: remote attestation with an off-host verifier (T-26, T-27) |
| **Warm-up learns whatever happens first.** A value seen in the first 30 observations is never flagged later | By design of a learned profile | Calibration on a realistic benign set (T-22) |
| **Slow drift.** A value that rises a little each run moves the mean with it | Rolling window | FYP II adversarial evaluation (T-33); a frozen second reference window |
| **Mimicry.** An attack that only uses programs, paths and destinations already seen is invisible to the categorical features | Features see *what*, not *why* | FYP II adversarial evaluation |
| **Destinations are classed by address, never by name** | The trace sees addresses | Open |
| **Doing less never alerts** | Numeric features are scored upward only | By design |
| **The HTTP gateway holds a streamed reply until it ends**, and two sessions that reuse a request id on one route can lose a call from the record | Review findings G5/M2 and G6/M3 | Open; FYP II |
| **The dashboard's read routes have no `Host` check** | Review finding M5 | Must be fixed before the page is shown on a networked machine; the lab is isolated |
| **The MCP live part uses stand-ins until the HexStrike run on VM-MON** | Time | In progress for the presentation |

## 10.2 FYP II (January–April 2027)

Phase 2 makes the system *reason and act* (plan §2.2, tasks T-19 to T-36):

| Area | Tasks | What it adds |
|---|---|---|
| Static scanners and trust scores | T-19, T-20, T-23 | Scanner findings on tools and skills before they run; one trust score combining static risk, integrity and behaviour |
| Correlation | T-24 | Integrity × behaviour: unchanged + drifted = trigger-activated compromise; changed + drifted = malicious-update candidate; changed + normal + valid provenance = legitimate update |
| Response | T-29, T-30, T-31 | Quarantine (the proxy refuses the call and hides the tool; the runner refuses the skill), verified rollback, re-baseline with provenance |
| Attestation | T-26, T-27 | vTPM and IMA on VM-MON; an off-host verifier checks CIM's own binaries with a fresh nonce |
| Narration | T-32 | A local language model explains an alert in plain words |
| Evaluation | T-21, T-22, T-33–T-36 | Benign, mutation and trigger corpora; the adversarial pass (evasion, slow drift, mimicry); comparison with two baseline detectors at matched false-positive rate |

**Agreed with the advisor on 2 December 2026** (ADR-008), also FYP II:

- the monitor running as its own user (ADR-007 option C);
- automatically disconnecting a tool or skill whose behaviour is suspicious, with reconnection only after the operator acknowledges it, every step recorded in the chain;
- forcing the agent (Cursor or Claude) to send every tool call and skill run through CIM, with no way around it;
- a desktop operator application in place of the browser dashboard;
- cloud hosting of a part of CIM.

The final demo (April 2027) shows a rug pull and a trigger with correlation verdicts, quarantine at the proxy, verified rollback, a legitimate update re-baselined with provenance, trust scores, attestation catching a tampered monitor, and result tables against both baselines.
