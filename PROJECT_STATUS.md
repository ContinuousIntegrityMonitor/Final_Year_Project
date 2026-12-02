# PROJECT_STATUS — CIM (Layer-1 snapshot)

- **Updated:** 2026-12-02 (advisor's answers; critical pass; #66, #68, #69 merged)
- **Phase:** FYP I / Phase 1 (SEE) — target **first week of Dec 2026**: presentation + Open House poster ([ADR-008](docs/decisions/ADR-008-fyp1-committee-date.md); the advisor answered on 2026-12-02: research-outline report, cloud in FYP II, the product items of #67 in FYP II)
- **Milestone:** December 2026 demo (C1–C6) — the advisor confirmed C1–C6 are the FYP I targets. **C1–C5 pass live on VM-MON against real HexStrike (2026-12-02, twice in a row)**; **C6: the whole demo recorded live, 2026-12-02**
- **Org `main`:** through **#69** (report, test cases, Missing Semester, live C2–C6, tracer `sendmsg` fix), merged 2026-12-02 after #66 and #68. Open: **#67** (handoff) needs a rebase and a `T-XX:` title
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
| Merge #66 → #68 → #69 | Fasih (asked 2026-12-02) | Done |
| Rebase and retitle #67; sign the MCP test cases and report chapters (follow-up PR) | Hamza | Open |
| Report (research outline), `docs/report/`, draft to the advisor by 3 Dec | Fasih drafts; Hamza reviews the MCP chapters | In progress |
| Test cases (about 20 end-to-end, "reviewed by" column) | Fasih drafts; each member reviews own side by hand | Next |
| Missing Semester appendix + slide + 3–4 live items; README front page | Fasih | Next |
| Related-work survey (about 5 projects, comparison table) | Fasih | Next |
| VM-MON updated (`4ef6b21`, + nmap); live HexStrike C2–C4 (`scripts/lab/vm-mon/live-hexstrike.sh`) | Fasih | **Done 2026-12-02**: PASS 5/5 twice |
| Backup video of the whole demo (C6) | Fasih | **Done 2026-12-02** (`docs/demo/FULL_DEMO_VIDEO.md`) |
| A joint rehearsal of both halves with both presenters | Both | Open |
| Slides, Open House poster (both present their own half) | Both | Open |
| Repo collaborators (`undergradoffice.fos@itu.edu.pk` + advisor accounts, still to be given) | Whoever holds `fyp26_cim@gmail.com` | Open |
| FYP II (advisor 2026-12-02): desktop app, agent bridge with no bypass, auto-disconnect, monitor as own user, cloud, full adversarial evaluation. The 5-min dashboard video (FYP-40) follows them | — | Deferred |

## Decisions index

See [`DECISIONS.md`](DECISIONS.md). Agent skill names: [`docs/SKILLS_MANIFEST.txt`](docs/SKILLS_MANIFEST.txt).
