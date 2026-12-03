# 8. Baseline results

*Owner: joint. Every number here comes from a file in the repository, named in each table. Drafted from `docs/results/T16_threshold_sweep.md`, `progress/tasks/T-17.md`, `progress/tasks/T-18.md`, the task acceptance tests, the review of PR #66 and the re-runs of 2 December evening at commit `96b309e` (all collected in `docs/EVALUATION_REPORT.md`).*

## 8.1 Attacks: caught or not

| # | Attack | Where it ran | Runs | Result | Evidence |
|---|---|---|---|---|---|
| A1 | MCP rug pull | Laptop (stand-in tools list) | 10 (2 Dec), and every run of the test suite and the demo script | **Caught 10 of 10**: integrity records name `nmap_scan` (description changed; added parameter `bcc`) | `tests/mcp/test_mcp_attacks.py`; `cim mcp-attack A1` |
| A2 | MCP trigger tool | Laptop (stand-in calls) | as above | **Caught 10 of 10**: `mcp_behaviour_drift`, `value_class` never seen: `public_ip` | same; `cim mcp-attack A2` |
| Trigger (live client) | A new value class through a real MCP client and `cim proxy`: 35 warm-up calls to `shout` with plain text (class `other`), then one holding a private IP | Laptop, real SDK client and server | PASS | **Caught**: `mcp_behaviour_drift`, `value_class` never seen: `private_ip`. The class is `private_ip` here because the warm-up held only plain text; the rule only asks whether the class is new | `scripts/live_t16_stdio.py` |
| A2 (live, lab) | HexStrike's `nmap_scan`, unchanged, on a public address after 30 benign scans of VM-TGT | VM-MON, real HexStrike | 2 | **Caught both times**: `nmap_scan changed how it is used: value class public_ip`; no integrity record | `scripts/lab/vm-mon/live-hexstrike.sh` |
| A1 (live, lab) | Backdoored HexStrike MCP client through the same proxy | VM-MON, real HexStrike | 2 | **Caught both times**: `nmap_scan: description changed`, `nmap_scan: added parameter bcc (string)` | same |
| A3 | Skill exfiltration on a trigger | Laptop | 10 (25 Nov) + 10 (2 Dec) | **Caught 20 of 20**; file hashes unchanged in every run | `progress/tasks/T-17.md`; `cim skills attack A3` |
| A3 (lab) | The same, to the real listener | VM-MON → LISTENER | 1 | **Caught**: `destinations` never seen: `private_ip:9000`; the listener logged the 148-byte payload from 10.10.10.10 | `docs/setup/lab.md` |
| A4 | Legitimate update | Laptop | 10 (25 Nov) + 10 (2 Dec) | **No false alarm in 20 of 20**: the update recorded as two file changes, no behaviour alert | `progress/tasks/T-17.md`; `cim skills attack A4` |

## 8.2 Threshold sweep (false alarms on benign use)

Run on 2026-11-25 by `scripts/scorer_sweep.py --runs 140 --mcp-calls 300 --seed 16`, with the real scorer and both call sites, and re-run on 2 December at `96b309e` with identical results. Each series is scored after its 30-observation warm-up; the cells count alerts on benign observations at each threshold.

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

**Which rule did the work.** Every attack caught in §8.1 was caught by the never-seen rule (5.1): a new `value_class` (A2) or a new destination (A3). The z-score rule fired only on the injected changes above (6 processes, a result 3× the largest). The live attacks are also deterministic: A3's 20 of 20 is the same run repeated, so it shows that detection is reliable, not how likely detection is across varied attacks. That is the adversarial evaluation of FYP II.

**Reading it honestly.** The seed skills are deterministic, so their benign series barely vary and the standard-deviation floor keeps small moves quiet. A benign zero therefore shows that the gate works. It does not show that z ≥ 4 is right for real skills, which vary more; calibration on a realistic benign set is FYP II work.

## 8.3 Other measured properties

| Property | Plan test | Result | Evidence |
|---|---|---|---|
| Proxy completeness | SYS-03 | 100 of 100 calls logged in order; output byte-identical to the server run directly | `tests/mcp/test_proxy.py` |
| Proxy overhead | SYS-04 | Measured on the laptop (2 December, `96b309e`, 5 × 200 echo calls each way): the proxy adds **0.07 ms median, 0.35 ms at p95** to a round trip (direct: 0.01 / 0.02 ms; proxied: 0.08 / 0.37 ms). An earlier run the same day gave 0.05 / 0.27 ms: differences this small are noise. The test gate is ≤ 50 ms at p95 | `scripts/proxy_overhead.py`; `tests/mcp/test_proxy.py` |
| Integrity latency | SYS-02 | A skill file edit is recorded within 5 s with inotify, and within the sweep interval without it | `tests/skills/test_skills_watcher.py` |
| Chain tamper | SYS-14 | Editing, re-dating, moving or deleting a historical record breaks `verify-chain` | `tests/common/test_store.py`, `tests/common/test_chain.py` |
| Warm-up guarantee | SYS-08 | No alert before 30 observations; zero alerts on 680 benign observations after warm-up | `tests/common/test_scorer.py`; §8.2 |
| Pipeline acceptance | T-13 | 10 benign operations give a correct inventory and zero alerts; one tampered skill gives exactly one changed artefact; a watcher killed with `kill -9` is restarted and the restart recorded; about 10 s | `tests/sys/test_t13_pipeline.py` |
| Test suite | — | **527 passed**, 0 failed, 0 skipped, in 72 s (2 December 2026, `96b309e`); line and branch coverage **89.68%** (CI gate 60%); `ruff` and strict `mypy` clean | `pytest -m "not lab"`; the `merge-gate` command |

## 8.4 The December criteria

| # | Criterion | Status (2 December 2026) |
|---|---|---|
| C1 | Inventory of tools and skills in the store | **Met live** on VM-MON: 15 skills; HexStrike's 150 tools listed through `cim proxy` and pinned |
| C2 | Live session through the proxy, every call captured | **Met live** (2 Dec): 30 HexStrike `nmap_scan` calls on VM-TGT through `cim proxy`, 30 of 30 captured, every reply reporting an open port |
| C3 | Rug-pull alert with a diff | **Met live** (2 Dec): the backdoored HexStrike client gives `description changed` and `added parameter bcc (string)` |
| C4 | Trigger alert naming the feature, hash unchanged | **Met live** on both sides: MCP (`value class public_ip`, no integrity change) and skills (A3, `private_ip:9000`, file hashes unchanged) |
| C5 | `cim status` and chain verification | **Met live** on VM-MON: the demo store lists the inventory, 1 changed artefact and 1 behaviour alert; `verify-chain` ok (189 records in the demo store; Figures 6.1 and 6.2 show 315 because they come from a different store, the combined rehearsal in which both halves of the demo wrote) |
| C6 | Backup video and demo script | **Met** (2 Dec): the whole demo recorded live in the lab, both sides in one store, 3 min 53 s, 21 checks OK and 0 FAIL in the recording (`docs/demo/FULL_DEMO_VIDEO.md`); demo scripts committed |

**Demo rehearsals.** The live MCP part ran twice in a row on VM-MON on 2 December (PASS 5/5, about 20 s each). The skills beat ran 16 of 16 steps twice on VM-MON (25 s each without pauses). On the laptop at `96b309e` the MCP stand-in beat passes 6 of 6 steps (3.9 s) and the skills beat 8 of 8 (21.5 s).

## 8.5 Threats to validity

- **The attacks were designed by the team that built the detector.** A1–A4 are fixed scripts. Repeating one 10 or 20 times measures reliability, not how likely detection is across varied attacks.
- **The benign set is small and deterministic.** Four seed skills and two small test tools. The skills do the same thing on every run, so the standard-deviation floor, not the data, keeps them quiet. No varied benign session against the real HexStrike server has been scored yet, so the false-alarm rate in real use is not known.
- **The parameters were chosen, not derived.** The window (100), the warm-up (30), the floor ratio (10) and the threshold (z ≥ 4) were set by design; only the threshold was swept (§8.2).
- **A learned allow-list, or a written one?** Every attack was caught by the never-seen rule (5.1). For these attacks, a hand-written allow-list per tool and skill would have caught them too, if someone had written it in advance. What learning adds is that nobody has to write it and that it adapts to each artefact; the z-score adds changes in volume. Comparison with baseline detectors at a matched false-positive rate is FYP II work (T-33 to T-36).
- **Stand-ins.** A1 and A2 on the laptop use a stand-in tools list and stand-in calls (the lab runs use real HexStrike). The A3 "secret" is variable names and a decoy.
- **Tracing overhead is not measured.** §8.3 measures the proxy, not what `strace -f` adds to a helper run. `strace` can slow a program that makes many system calls by a large factor. The seed helpers make few, so the demo does not show this cost. Measuring it is part of the FYP II evaluation, and the eBPF collector (§10.1) is the planned answer if it is large.
- **Known misses.** The attacks in Chapter 7 are ones Phase 1 is built to catch. The variants it misses by design (a trigger on a value of a class already seen, exfiltration to a new public host on a port already seen, a trigger that fires during warm-up, a server-side trigger) are listed in §10.1. They are not yet staged as tests; staging them and reporting them as misses is the first step of the FYP II adversarial evaluation.
