# ADR-008: FYP I ends in the first week of December (committee date)

- **Date:** 2026-11-30
- **Status:** Accepted (Hamza agreed 2026-12-01). Items 3–4 still need the advisor's answer on outline / cloud / which account to invite.
- **Decided by:** the FoS FYP / MS-Thesis Committee set the date. Scope extras proposed by Fasih; accepted by Hamza.
- **Changes:** ADR-003 (its date, and two items it put off until FYP II). Its main rule stays: FYP I is a working system, and product polish waits for FYP II.

## Context

On 2026-11-30 the newly formed FoS FYP / MS-Thesis Committee told every group that the FYP I activity ends in the **first week of December 2026** with a presentation and an Open House poster exhibition. The exact date and the poster details will follow from the committee.

Until now the repo planned for the week of 14 December (plan section 2.1; Hamza confirmed it on 2026-11-25), with a dry run the week before. ADR-003 had said "~1 Dec" for committee readiness.

The email also sets requirements for FYP I:

1. **Functionality:** the complete project, covering every target the advisor set. It may fall short of product-ready and scalable; that is FYP II.
2. **Documentation**, complete. Standard projects: background, a survey (ideally the 5 most relevant projects), scope, functional specifications, architecture, UI design, high-level design, test cases (AI-generated allowed, but reviewed and finalised by hand), and detailed design including the proposed pipeline. Research projects instead: literature review, problem definition and scope, methodology and pipeline architecture, mathematical formulations, experimental setup, and initial baseline results.
3. **Repository** on GitHub, owned by the project email. Collaborators: all team members, `undergradoffice.fos@itu.edu.pk`, and the advisor. Industry-standard layout (`src`, `bin`, `lib`, `docs`, ...).
4. **Cloud:** ideally the project, or a major part of it, is hosted on the cloud.
5. **"The Missing Semester"** (missing.csail.mit.edu): self-study within two weeks, applied in the project where it fits, and shown at the presentation.
6. The advisor can formally override the documentation and repository requirements.

## Decision (accepted)

1. **Target date:** the first week of December 2026. Plan for the presentation as early as **Thursday 3 December**, and treat Friday 4 December as spare until the committee gives the date. Every C1–C6 criterion and the T-18 rehearsals move to that week.
2. **Kept from ADR-003:** FYP I is a working system. Product polish, scaling and the FYP II tasks (T-19 onward) stay in FYP II.
3. **Brought into FYP I** (ADR-003 had put them off):
   - The report, in the outline the advisor picks (standard or research; CIM fits the research outline fairly well).
   - A short write-up of where the Missing Semester topics are applied in the repo, plus a few things to show live.
   - The repo collaborators the committee asks for.
4. **Cloud: waits for the advisor.** If the advisor expects it for FYP I, host one small part: the read-only dashboard on a recorded demo store, never the attack lab. If the advisor does not answer before the presentation, it stays in FYP II as ADR-003 said, and the slides say so.
5. **Repo layout:** no change. `src/`, `tests/` and `docs/` already match. `scripts/` plays the role of `bin/`, and the README will say so.

## Consequences

- `PROJECT_STATUS.md`, `progress/milestones/dec-demo-2026.md`, `CONTEXT.md` and the T-17 / T-18 windows show the new date.
- The report, the slides and the poster are new work that is not in the plan's task list. They share the week with the joint live demo (C2–C4 against HexStrike on VM-MON).
- Joint rehearsals have about two days instead of two weeks. The fallback is the stand-in beats, which run offline, and the backup videos.
- Questions for the advisor: report outline and format; whether cloud is expected now; whether C1–C6 are "all targets"; which GitHub account to invite.
