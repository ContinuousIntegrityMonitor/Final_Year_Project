# PROJECT_STATUS — CIM (Layer-1 snapshot)

- **Updated:** 2026-12-01
- **Phase:** FYP I / Phase 1 (SEE) — target **first week of Dec 2026**: presentation + Open House poster ([ADR-008](docs/decisions/ADR-008-fyp1-committee-date.md) **accepted** by Hamza 2026-12-01; was week of 14 Dec)
- **Milestone:** December 2026 demo (C1–C6) — stand-in MCP+skills beats coded; live HexStrike C2–C4 + joint video open
- **Org `main` tip:** `bda2b95` (through #65 ADR-008). Open: Hamza **#66** T-18 MCP complete (shared store + live-stdio + video recorder) — Fasih review only
- **Findings:** [`docs/HAMZA_REVIEW.md`](docs/HAMZA_REVIEW.md) · Exchange: [`CONTEXT.md`](CONTEXT.md) · Log: [`ACTION.md`](ACTION.md)

## Remotes

| Remote | URL | Role |
|--------|-----|------|
| `origin` | https://github.com/HamzaFarooq3333/Final_Year_Project | Day-to-day + PR history |
| `org` | https://github.com/ContinuousIntegrityMonitor/Final_Year_Project | Committee / project home |

## Done on org `main` (selected)

| Task | Summary | Evidence |
|------|---------|----------|
| Through #49 | Scorer, MCP/skills wire, findings 1–2 | prior |
| T-13 complete | config → CLI → status/events → watch → acceptance | #51, #55–#59 |
| Lab VMs | VM-MON, VM-TGT, listener | #60 |
| T-18 skills beat | runbook + script + backup video (Fasih laptop) | #61 |
| T-18 MCP beat v1 + polish | runbook + `demo_mcp_beat.py`; SIGTERM/help/alerts | #62–#63 |
| CI coverage combine | `.coveragerc` for subprocesses | #64 |
| ADR-008 date | first week of Dec | #65 |

## Open / next

| Item | Owner | Status |
|------|-------|--------|
| T-18 MCP complete (shared store, live-stdio C2, MCP video script, ADR-008 accept, T-03 MCP review) | Hamza | This PR — **Fasih review only** |
| Skills beat shared `cim.toml` / one stage store | Fasih (after this PR) | Asked |
| VM-MON HexStrike C2–C4 live + joint rehearsals | Both | Open (Tue/Wed this week) |
| MCP backup MP4 recorded | Hamza (+ Fasih for HexStrike cut) | Tooling in PR; file not in git |
| Report, slides, Open House poster | Both | Not started |
| Repo collaborators (`undergradoffice.fos@itu.edu.pk` + advisor) | Whoever holds `fyp26_cim@gmail.com` | Open |
| Missing Semester write-up; cloud (advisor) | Both | Open |
| Milestone file full refresh | Both | Stale lines from 2026-11-24 |
| FYP I progress (rough) | — | ~95% Hamza code; ~75% live C1–C6 with stand-ins; HexStrike live still open |

## Decisions index

See [`DECISIONS.md`](DECISIONS.md). Agent skill names: [`docs/SKILLS_MANIFEST.txt`](docs/SKILLS_MANIFEST.txt).
