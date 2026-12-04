# 7. Results

*Owner: joint. Every number comes from a file in the repository; the full tables are in `docs/report/08-results.md` and `docs/EVALUATION_REPORT.md`.*

## 7.1 Attacks

| Attack | Runs | Result |
|---|---|---|
| A1 rug pull | 20 on the laptop (2 and 3 Dec); 4 in the lab on real HexStrike | **Caught 20 of 20 and 4 of 4**: `nmap_scan` description changed; added parameter `bcc` |
| A2 trigger tool | 20 on the laptop; 4 in the lab on real HexStrike | **Caught 20 of 20 and 4 of 4**: value class `public_ip` never seen; no integrity record |
| A3 skill leak | 30 on the laptop (25 Nov, 2 and 3 Dec); 6 in the lab to the real listener | **Caught 30 of 30 and 6 of 6**: destination `private_ip:9000`; file hashes unchanged every time |
| A4 honest update | 30 on the laptop | **No false alarm in 30 of 30**; the update recorded as two file changes |
Widths: 18 36 46
Table: Attacks: caught or not

Every attack was caught by the never-seen rule (5.1); the z-score fired only on injected changes in volume (six processes instead of one, a result three times the largest seen). The attacks are fixed scripts, so repeating one measures reliability, not how likely detection is across varied attacks.

## 7.2 False alarms on benign use

| Benign set | Observations scored | z ≥ 2 | z ≥ 3 | z ≥ 4 | z ≥ 6 |
|---|---|---|---|---|---|
| Seed sweep: four deterministic seed skills and two test tools (`scripts/scorer_sweep.py`) | 680 | 4 | 0 | **0** | 0 |
| A varied session on real HexStrike in the lab: 480 calls to six tools (`benign-hexstrike.sh`) | 300 | 15 | 3 | **3** | 3 |
Widths: 52 16 8 8 8 8
Table: Alerts on benign observations at each threshold {#benign}

The seed sweep shows that the gate works, not that z ≥ 4 is right for real use, because the seed skills barely vary. On the real server, 3 of 300 scored calls (1 %) alerted, all on `result_size`: a scan that found more than usual returned 3.3–3.6 KB against a median of 1.1–1.3 KB. Raising the threshold does not remove them, because a scanner's result size has a long tail; per-tool calibration is FYP II work.

## 7.3 Other measured properties

| Property | Result |
|---|---|
| Proxy overhead | +0.09 ms median, +0.50 ms at the 95th percentile per call (the requirement is ≤ 50 ms) |
| Proxy completeness | 100 of 100 calls recorded in order; the output byte-identical to the server run directly |
| Tracing overhead | +30 ms median per skill-helper run (15 helpers × 20 runs) |
| Integrity latency | A skill file edit recorded within 5 s (about 2 s in the lab) |
| Chain tamper | Editing, re-dating, moving or deleting a past record breaks `verify-chain`; a chain cut short is caught by `--expect-tip` and `--min-count` |
| Test suite | 540 passed, 0 failed, coverage 90.05 % (4 December 2026, commit `ad1de90`); `ruff` and strict `mypy` clean |
Widths: 22 78
Table: Other measured properties

## 7.4 Known misses

Phase 1 is built to catch the attacks above. The variants below were staged on purpose and are reported as misses (`scripts/known_misses.py`).

| # | Variant | Result | Why |
|---|---|---|---|
| K1 | The skill sends on the trigger word in 2 of its 30 warm-up runs, then once after | Missed 5 of 5 | The destination was learned in warm-up |
| K2 | Malicious from the start: sends on every run | Missed 5 of 5 | To a learned profile this is normal |
| K3 | A new host on a port already seen | Missed 5 of 5 | Both are `private_ip:P` |
| K4 | `nmap_scan` on a new public address after the benign session | Missed (2 of 2) | `public_ip` is already learned |
Widths: 6 50 16 28
Table: Known misses, staged

Each miss points at a fix in Chapter 9: a review of values that were rare in warm-up (K1), declared limits that do not depend on learning (K2), a finer destination feature (K3), and a per-tool scope declared in advance (K4).
