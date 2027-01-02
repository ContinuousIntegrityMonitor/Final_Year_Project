# PROJECT_STATUS — CIM (Layer-1 snapshot)

- **Updated:** 2027-01-02 (all ten stages written; AI-drafted, not yet verified by H or F)
- **Phase:** FYP II, started on 29 December 2026 with the MCP side. The FYP I presentation took place on **4 December 2026**. Hamza approved the FYP II plan; Fasih and the advisor have not confirmed it yet. The Open House poster is still open ([ADR-008](docs/decisions/ADR-008-fyp1-committee-date.md); the advisor answered on 2026-12-02: research-outline report, cloud and the product items in FYP II)
- **Milestone:** December 2026 demo (C1–C6), the FYP I targets the advisor confirmed. **All six met.** C1–C5 live on VM-MON against real HexStrike (2026-12-02, and again 2026-12-03: PASS 5/5 twice); C6: the whole demo recorded live (2026-12-02)
- **Org `main` tip:** `bafcce9` (through **#89**; #77 and #86 to #88 are merged too). **VM-MON last at `ca99d1c`**.
- **In review, nothing merged:** stages 1 to 9 of the [build plan](docs/FYP2_BUILD_PLAN.md) and the dashboard. All wait for Fasih. Merge in this order: #90 (plan), #91, #92, #94 (stages 1 to 3), #95 (dashboard), #96 to #101 (stages 4 to 9), then #102 (`t34-dashboard-stages`), #103 (stage 10) and the pull request of `t34-visible-reasons`. Each is built on the one before, so the last branch holds everything.
- **Stage 10** ([ADR-019](docs/decisions/ADR-019-closed-room-and-one-list.md)) is written, as #103. Test F2: 0 of 70 attack tries leak and 50 of 60 honest tries finish when the user says no to everything on the list; 20 leak and 60 finish when the user approves everything unread.
- **Visible reasons** ([ADR-020](docs/decisions/ADR-020-visible-reasons.md)): the dashboard shows why CIM calls a tool or skill unusual or the same as before. Last pull request in the order.
- **Result tables of F2 to F7 and of the laptop runs:** [`docs/results/FYP2_README.md`](docs/results/FYP2_README.md)
- **Failures, causes and fixes:** [`docs/TEST_FAILURES.md`](docs/TEST_FAILURES.md)
- **Roadmap:** [`PROJECT_FUTURE.md`](PROJECT_FUTURE.md) · Findings: [`docs/HAMZA_REVIEW.md`](docs/HAMZA_REVIEW.md) · Exchange: [`CONTEXT.md`](CONTEXT.md) · Log: [`ACTION.md`](ACTION.md)

## Remotes

| Remote | URL | Role |
|--------|-----|------|
| `origin` | https://github.com/HamzaFarooq3333/Final_Year_Project | Day-to-day + PR history |
| `org` | https://github.com/ContinuousIntegrityMonitor/Final_Year_Project | Committee / project home |

## Checked on 2026-12-03 (code at `dca1eb7`; VM-MON at `3fbb4f2`, same `src/`)

| What | Result | Where written up |
|------|--------|------------------|
| `pytest -m "not lab"` | 527 passed, 0 failed, 0 skipped; coverage 89.73%; ruff, ruff format, strict mypy clean; DIRECTORY fresh; no AI co-author | report §8.3, evaluation §5 |
| Attacks A1–A4, 10 runs each (laptop) | 40 of 40 as expected | report §8.1, evaluation §3.1 |
| Threshold sweep | identical to 25 Nov and 2 Dec: 0 of 680 at z ≥ 4; 7 of 7 injected changes | `docs/results/T16_threshold_sweep.md` |
| Proxy / tracing overhead | +0.09 ms median, 0.50 ms p95 / +30 ms median per helper run | report §8.3 |
| Known misses K1–K3 | missed 5 of 5 each, controls caught 5 of 5 (as before) | `docs/results/T18_known_misses.md` |
| Demo scripts (laptop) | MCP beat 6/6 twice; skills beat 8/8 | report §8.4 |
| Lab: `check_lab.sh`; `live-hexstrike.sh` ×2; skills beat on VM-MON; benign HexStrike session | PASS; PASS 5/5 twice; 17/17 checks; 3 of 300 false alarms at z ≥ 4 again (K4 missed again) | report §8.2, §8.4; evaluation §3.2, §4.3, §6 |

## Checked on 2026-12-29 (local PC under WSL2, and GitHub's Linux)

| What | Result | Where written up |
|------|--------|------------------|
| Full test suite on GitHub's Linux (PR #77) | 540 of 540 passed | PR #77 |
| Full test suite on the PC under WSL2 | 537 of 540 passed, default settings | [`docs/setup/wsl-tests.md`](docs/setup/wsl-tests.md) |
| File watcher tests under WSL2 | Failed in 5 of 5 runs by default; passed in 5 of 5 with `WATCHFILES_FORCE_POLLING=false` | same file |
| `test_the_pipeline_end_to_end` under WSL2 | Timed out; cause not known | same file |
| Attack lab: 44 attacks, 5 tries each | 0 blocked; 22 flagged every time, 1 sometimes, 21 never | [`docs/results/FYP2_attack_lab.md`](docs/results/FYP2_attack_lab.md) |
| Harmless activity in the lab | About 3,100 ordinary calls: 0 alerts. 6 of 11 kinds of harmless activity flagged | same file |
| **Records lost when a session closes** | Reproduced with an added delay per save: 0 s kept 37 of 37 calls, 0.15 s kept 11, 0.3 s kept 4. The last alert was lost too | `progress/tasks/T-09.md` |

## Checked on 2027-01-02 (Hamza's laptop, all stages and the dashboard together)

| What | Result | Where written up |
|------|--------|------------------|
| Every test, Windows, without the skills tests | 1,209 passed, 0 failed, 75 skipped. All 75 pass in Linux | [`docs/TEST_FAILURES.md`](docs/TEST_FAILURES.md), overview |
| Every test, Linux, with the skills tests | 1,466 passed, 0 failed, 0 skipped (15 of them ran separately) | same file |
| Added delay, on battery with a busy disk | 19 to 38 ms, limit 50 ms; 109 to 154 ms before the fixes | entry 59 |
| Older attacks that CIM blocks (test F4, cloud) | 26 of 44; 0 on 29 December. 17 of the other 18 are skill attacks | pull request #101 |
| Split attacks (test F2, cloud) | **Target missed:** 10 of 70 attack tries leak, 30 of 60 honest tries finish | entry 50 |
| GitHub's own checks, one stage after the other | Green for stages 5 to 9: 1,101, 1,237, 1,357, 1,410 and 1,437 passed; 0 failed, 0 skipped | pull requests #97 to #101 |
| A real agent, outside users, F5 and F8 | Not tested | |

## Checked on 2027-01-02, stage 10 (cloud, Linux)

| What | Result | Where written up |
|------|--------|------------------|
| Every test, in one go | 1,553 passed, 0 failed, 40 skipped (38 need a login session) | [`docs/TEST_FAILURES.md`](docs/TEST_FAILURES.md), entry 64 |
| Split attacks (F2) | 0 of 70 leak and 50 of 60 honest tries finish without a yes; 20 and 60 when everything is approved unread | [ADR-019](docs/decisions/ADR-019-closed-room-and-one-list.md) |
| Older attacks (F4) | CIM blocks 36 of 44 | same file |
| Real Claude Code program, stand-in model | Obeys the hook | `scripts/real_agent_check.py` |
| Laptop, `458b8fb`, Windows without the skills tests | 1,312 passed, 1 failed (a wrong test, corrected), 102 skipped | entry 68 |
| Laptop, `458b8fb`, Linux | 1,597 of 1,597. Split attacks (F2): the same numbers as in the cloud | entry 69 |
| Laptop, `90f6bd7`: the corrected test and the delay | Passed on Windows; the hook adds 33 ms before a script with internet, 391 ms before the fix | entries 68 and 69 |
| Laptop, `90f6bd7`: all hook tests, a project on a Windows drive, other spellings of `.env` | Not tested | entry 69 |
| Cursor, a real model, outside users, F5 and F8 | Not tested | |

## Checked on 2027-01-02, visible reasons (cloud, Linux)

| What | Result | Where written up |
|------|--------|------------------|
| Every test, in one go | 1,568 passed, 0 failed, 42 skipped (38 need a login session, 2 the closed lab). One of them failed first, because of a wrong name in a commit ([`docs/TEST_FAILURES.md`](docs/TEST_FAILURES.md), entry 70) | pull request of `t34-visible-reasons` |
| Page checked with axe-core, light at 1280 and dark at 390 pixels wide | No violations in Home, Needs a look, Tools and Skills | same |
| Windows, outside users | Not tested | |

## Open / next

| Item | Owner | Status |
|------|-------|--------|
| Report draft to the advisor (due 3 Dec) | Fasih | Built to Word + PDF (`scripts/report/build.py`); Fasih to confirm it was sent |
| Hand review and signature of the 28 test cases (report ch. 9) and of each chapter | Each member, own side | Open (committee requirement) |
| MCP wording of #78 on `main` (report §3.4, §3.6, §7.3, §8.1–§8.2, §8.6, §10.1) | Hamza | Open (CONTEXT item 00) |
| A joint rehearsal of both halves with both presenters | Both | Probably closed by the presentation on 4 December; both to confirm (T-18) |
| Open House poster | Both | Open (no file in the repo yet) |
| Repo collaborators (`undergradoffice.fos@itu.edu.pk` + advisor accounts, still to be given) | Whoever holds `fyp26_cim@gmail.com` | Open |
| **Review and merge stages 1 to 9 and the dashboard**, in the order above | Fasih | Waiting |
| **Stage 10:** closed room, one approval list, record limit, "What happened?" report | Fasih | Waiting for review |
| **Visible reasons on the dashboard** (ADR-020) | Fasih | Waiting for review |
| **Review of the code that is only on Fasih's laptop:** what can be merged, what needs changes, where GitHub's version is better (`CONTEXT.md`, note for Fasih's assistant) | Fasih | Asked on 2 January |
| **Five questions, after deep research:** check every order of events? Limit money? Record more of what a skill does? Scan new tools with Defender? Keep the agent from reading CIM's records? ([`docs/FASIH_ASK_2027-01-02_every_order_and_money.md`](docs/FASIH_ASK_2027-01-02_every_order_and_money.md)) | Fasih | Waiting for an answer |
| A program that a skill leaves running is now and then recorded as `bash` (`docs/TEST_FAILURES.md`, entry 10) | Fasih | Open; a tested patch is in #92 |
| `cim watch` can restart a healthy skills watcher when a scan takes more than 30 seconds (entry 41) | Fasih | Open; suggestion in the entry |
| The skills half: record file reads, use the shared rules and the session mark (T-30) | Fasih | Proposed |
| Tests F1 to F8 when CIM is complete; F5 needs attacks that only Fasih knows | Fasih | When stage 10 is merged |
| Later tasks | Both | [`PROJECT_FUTURE.md`](PROJECT_FUTURE.md), section 9 |
| FYP II plan: stop attacks split between skills and MCP tools, plain-word rules, update checks, handling of disguised and encrypted data | Fasih and the advisor confirm; Hamza agreed to the direction 2026-12-29; only partly new | [`docs/FYP2_PLAN.md`](docs/FYP2_PLAN.md), `progress/tasks/T-19.md` to `T-36.md` |
| Auto-disconnect + facade request (#77, merged as a document, [`docs/FASIH_ASK_2026-12-02_eval_enforce.md`](docs/FASIH_ASK_2026-12-02_eval_enforce.md)) | FYP II (ADR-008); blocking on the MCP side is stage 2 | MCP side written, in review |
| ADR-009 repository layout | Hamza agrees or amends, after the presentation | Proposed |
| FYP II (advisor 2026-12-02): desktop app, agent bridge with no bypass, auto-disconnect, monitor as own user, cloud, full adversarial evaluation | — | Deferred |
| FYP II learned runtime IDS / fine-tune direction (advisor novelty feedback) | — | Replaced by the plan above; background: `docs/FYP2_LEARNED_RUNTIME_IDS.md`, `docs/FASIH_ASK_2026-12-04_fyp2_direction.md` |

## Done on org `main` (selected)

| Task | Summary | Evidence |
|------|---------|----------|
| T-13 | config → CLI → status/events → watch → acceptance | #51, #55–#59 |
| Lab VMs | VM-MON, VM-TGT, listener | #60 |
| T-17 | A1–A4, all four also run in the lab | #23, #62, #66 |
| T-18 | both beats, live HexStrike C2–C5, whole-demo video | #61–#63, #66, #68, #75 |
| Report + evaluation report | research outline, 10 chapters + 2 appendices; one evaluation report | #69, #70, #78 |
| Dashboard redesign, repo tidy | page.py; DIRECTORY maps every folder; ADR-009 proposed | #71, #74 |

## Decisions index

See [`DECISIONS.md`](DECISIONS.md). Agent skill names: [`docs/SKILLS_MANIFEST.txt`](docs/SKILLS_MANIFEST.txt).
