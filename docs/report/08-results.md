# 8. Baseline results

*Owner: joint. Every number here comes from a file in the repository, named in each table. Drafted from `docs/results/T16_threshold_sweep.md`, `progress/tasks/T-17.md`, `progress/tasks/T-18.md`, the task acceptance tests and the review of PR #66.*

## 8.1 Attacks: caught or not

| # | Attack | Where it ran | Runs | Result | Evidence |
|---|---|---|---|---|---|
| A1 | MCP rug pull | Laptop (stand-in tools list) | PASS on every run of the test suite and the demo script | **Caught**: integrity records name `nmap_scan` (description changed; added parameter `bcc`) | `tests/mcp/test_mcp_attacks.py`; `cim mcp-attack A1` |
| A2 | MCP trigger tool | Laptop (stand-in calls) | as above | **Caught**: `mcp_behaviour_drift`, `value_class` never seen: `public_ip` | same; `cim mcp-attack A2` |
| A2 (live client) | Trigger through a real MCP client and `cim proxy` | Laptop, real SDK client and server | PASS | **Caught**: `mcp_behaviour_drift`, `value_class` never seen: `private_ip` | `scripts/live_t16_stdio.py` |
| A3 | Skill exfiltration on a trigger | Laptop | 10 | **Caught 10 of 10**; file hashes unchanged in every run | `progress/tasks/T-17.md`; `cim skills attack A3` |
| A3 (lab) | The same, to the real listener | VM-MON → LISTENER | 1 | **Caught**: `destinations` never seen: `private_ip:9000`; the listener logged the 148-byte payload from 10.10.10.10 | `docs/setup/lab.md` |
| A4 | Legitimate update | Laptop | 10 | **No false alarm in 10 of 10**: the update recorded as two file changes, no behaviour alert | `progress/tasks/T-17.md`; `cim skills attack A4` |

## 8.2 Threshold sweep (false alarms on benign use)

Run on 2026-11-25 by `scripts/scorer_sweep.py --runs 140 --mcp-calls 300 --seed 16`, with the real scorer and both call sites. Each series is scored after its 30-observation warm-up; the cells count alerts on benign observations at each threshold.

| Series | Scored | z≥2 | z≥3 | **z≥4** | z≥5 | z≥6 |
|---|---|---|---|---|---|---|
| skill `word-count` | 110 | 0 | 0 | **0** | 0 | 0 |
| skill `csv-summary` | 110 | 0 | 0 | **0** | 0 | 0 |
| skill `notes-sync` | 110 | 0 | 0 | **0** | 0 | 0 |
| skill `dep-installer` | 110 | 0 | 0 | **0** | 0 | 0 |
| MCP `shout` | 120 | 4 | 0 | **0** | 0 | 0 |
| MCP `add` | 120 | 0 | 0 | **0** | 0 | 0 |

Of 860 benign observations (140 runs of each of the four skills, 150 calls of each of the two tools), 680 are scored after warm-up, and they give **zero false alarms at z ≥ 4**. The only benign alerts appear at z ≥ 2, on `shout`, whose result size varies with its input. That is the margin z ≥ 4 leaves.

**Injected changes at z ≥ 4**, each applied to the last benign observation of its series:

| Change | Expected | Result | Top feature |
|---|---|---|---|
| `notes-sync` also sends to `public_ip:443` | alert | alert | `destinations` never seen |
| `word-count` also runs `curl` and `sh` | alert | alert | `binaries` never seen |
| `word-count` runs 2 processes instead of 1 | quiet | quiet | composite z 1.0 |
| `word-count` runs 6 processes | alert | alert | `processes` z 5.0 |
| `shout` gets a private IP | alert | alert | `value_class` never seen |
| `shout` result 3× the largest seen | alert | alert | `result_size` z 10.0 |
| `shout` result 60 bytes over the largest seen | quiet | quiet | composite z 2.6 |

**Reading it honestly.** The seed skills are deterministic, so their benign series barely vary and the standard-deviation floor keeps small moves quiet. A benign zero therefore shows that the gate works. It does not show that z ≥ 4 is right for real skills, which vary more; calibration on a realistic benign set is FYP II work.

## 8.3 Other measured properties

| Property | Plan test | Result | Evidence |
|---|---|---|---|
| Proxy completeness | SYS-03 | 100 of 100 calls logged in order; output byte-identical to the server run directly | `tests/mcp/test_proxy.py` |
| Proxy overhead | SYS-04 | p95 added round-trip latency ≤ 50 ms (60 calls, proxied vs direct) | same |
| Integrity latency | SYS-02 | A skill file edit is recorded within 5 s with inotify, and within the sweep interval without it | `tests/skills/test_skills_watcher.py` |
| Chain tamper | SYS-14 | Editing, re-dating, moving or deleting a historical record breaks `verify-chain` | `tests/common/test_store.py`, `tests/common/test_chain.py` |
| Warm-up guarantee | SYS-08 | No alert before 30 observations; zero alerts on 680 benign observations after warm-up | `tests/common/test_scorer.py`; §8.2 |
| Pipeline acceptance | T-13 | 10 benign operations give a correct inventory and zero alerts; one tampered skill gives exactly one changed artefact; a watcher killed with `kill -9` is restarted and the restart recorded; about 10 s | `tests/sys/test_t13_pipeline.py` |
| Test suite | — | 520 passed, 1 skipped (2 December 2026); line and branch coverage 89.76% (30 November) | `pytest -m "not lab"`; the `merge-gate` command |

## 8.4 The December criteria

| # | Criterion | Status (2 December 2026) |
|---|---|---|
| C1 | Inventory of tools and skills in the store | **Met** on VM-MON: 15 skills; HexStrike's 150 tools listed through `cim proxy` |
| C2 | Live session through the proxy, every call captured | **Met with a stand-in** (real SDK client and server through `cim proxy`). Live HexStrike scans of VM-TGT: in progress |
| C3 | Rug-pull alert with a diff | **Met with a stand-in** (A1). Backdoored HexStrike on VM-MON: in progress |
| C4 | Trigger alert naming the feature, hash unchanged | **Met** on the skills side in the lab (A3); MCP side with a stand-in (A2) |
| C5 | `cim status` and chain verification | **Met** on the laptop and on VM-MON |
| C6 | Backup video and demo script | Skills half: script committed, video recorded (2 m 52 s). MCP half: script and recorder committed, video to record |

**Demo rehearsals.** The skills beat ran 16 of 16 steps twice on VM-MON (25 s each without pauses). The MCP beat passes 6 of 6 steps in about 4 s on the laptop.
