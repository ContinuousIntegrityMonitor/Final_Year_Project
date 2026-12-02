# 10. Limitations and FYP II

*Owner: joint. Drafted from `docs/THREAT_MODEL.md` §6, ADR-007, ADR-008, the scorer design §12 and the plan §7.*

## 10.1 What Phase 1 does not withstand

Each limit below was reproduced or follows from the design, and each is written down in the threat model with where it is fixed or planned.

| Limit | Why | Where it is addressed |
|---|---|---|
| **CIM sees only what is routed through it.** A server not started through `cim proxy`, a helper not run with `cim skills exec`, or a command the agent runs itself on a skill's instructions is not monitored; removing the wrapper from the agent's configuration is not recorded | Phase 1 relies on the agent's configuration, which it does not watch (§3.6) | FYP II: the agent sends every call and run through CIM with no way around it (ADR-008) |
| **One user for helpers, monitor and store.** A helper that actively evades can move a process out of its cgroup, tamper with its own trace file, or edit the store | cgroups and files of one Linux user are a convention, not a boundary | FYP II: the monitor and the store run as their own `cim` user, with a root-owned launcher (ADR-007 option C) |
| **A traced helper can tell it is traced** and behave well | `TracerPid` in `/proc/self/status` | FYP II if the adversarial evaluation needs it: eBPF in place of `strace` |
| **The chain proves consistency, not authenticity.** Whoever can write the file can rebuild a whole new chain | The chain has no key and no anchor off the host | Today: compare the tip with a copy kept off the host (`--expect-tip`). FYP II: remote attestation with an off-host verifier (T-26, T-27) |
| **Warm-up learns whatever happens first.** A value seen in the first 30 observations is never flagged later | By design of a learned profile | Calibration on a realistic benign set (T-22) |
| **Slow drift.** A value that rises a little each run moves the mean with it | Rolling window | FYP II adversarial evaluation (T-33); a frozen second reference window |
| **Mimicry.** An attack that only uses programs, paths and destinations already seen is invisible to the categorical features | Features see *what*, not *why* | FYP II adversarial evaluation |
| **Destinations are classed by address, never by name.** A lookup through the system resolver shows only as `unix_socket`, the same on every run, so data carried out in DNS names is not seen; and once a skill talks to any public address on a port, another public address on that port looks the same | The trace sees addresses, and a destination is `class:port` | Open; FYP II adversarial evaluation |
| **Some kernel paths are not traced.** A helper that only listens (`bind`, `listen`) records nothing, and I/O through io_uring bypasses the traced calls. (UDP sent with `sendmsg`/`sendmmsg` was also missed; found and fixed on 2 December, with tests) | strace follows a fixed list of named system calls | Listening needs a contract field (joint); io_uring needs the eBPF collector (FYP II) |
| **A legitimate change in behaviour alerts on every later run** | Alerted runs stay out of the window (§5.5), so the new behaviour never becomes normal | FYP II: re-baseline with provenance (T-31) |
| **Doing less never alerts** | Numeric features are scored upward only | By design |

Three findings from the MCP test report that earlier drafts listed as open are fixed (commit `ee4122e`, with a test each): the HTTP gateway now streams a reply as it arrives (M2), keeps two sessions' calls apart when they reuse a request id (M3), and the dashboard checks the `Host` header on its read routes too (M5), so a DNS-rebinding page cannot read the board.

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
