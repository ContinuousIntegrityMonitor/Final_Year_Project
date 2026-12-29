# DECISIONS — Continuous Integrity Monitor (CIM)

Single index of architecture and process decisions. Detailed write-ups live under `docs/decisions/`.

| ID | Title | Status | Date |
|----|--------|--------|------|
| ADR-001 | Tooling (Python 3.12, uv, ruff, mypy, pytest, dual CI) | Accepted | 2026-10-03 |
| ADR-002 | Dual GitHub remotes (personal + org project repo) | Accepted | 2026-11-07 |
| ADR-003 | FYP I Dec scope (functional SEE path; product polish = FYP II) | Accepted | 2026-11-07 |
| ADR-004 | MCP proxy fails open in v1 (forward everything; alert on unparseable frames) | Accepted | 2026-11-08 |
| ADR-005 | Stdio proxy and HTTP MCP gateway (both transports) | Accepted | 2026-11-12 |
| ADR-006 | What the record hash covers: `ts`, `artefact_id` and the artefact row, with a version tag (S2) | Accepted; implemented (hash v2, Hamza, 2026-11-24) | 2026-11-24 |
| ADR-007 | Skills helper / monitor boundary (T-11): one user and a precise claim for FYP I; monitor and store as their own user for FYP II | Accepted (skills side; T-13 decision 8 pending) | 2026-11-24 |
| ADR-008 | FYP I ends in the first week of Dec (committee date); report, Missing Semester and repo collaborators move into FYP I; cloud waits for the advisor | Accepted (Hamza 2026-12-01; advisor 2026-12-02: research outline, cloud and the product items in FYP II) | 2026-11-30 |
| ADR-009 | One layout for `docs/` (design, reviews, coordination, report…) and `scripts/` (dev, demo, eval, lab), lowercase names; carried out after the FYP I presentation | Proposed (Fasih; needs Hamza) | 2026-12-02 |
| T-13 §10 / decision 7 | MCP `--config`/`--server`; gateway TOML↔JSON auto-detect; session + heartbeat under `<store>.run/`; accept Fasih server/gateway keys | Accepted (Hamza coded) | 2026-11-25 |

## Working rules (stable)

- Territory: `src/cim/mcp/` = Hamza; `src/cim/skills/` = Fasih; `common/` = joint (PR + both review).
- Branches: `tXX-slug`; PR titles: `T-XX: …`; no force-push to `main`.
- No AI tool as author, committer, or co-author on any commit. Enforced by `scripts/check_ai_coauthor.py` in ci-push and merge-gate (full history) and by `tests/common/test_no_ai_coauthor.py`.
- Progress truth: `progress/tasks/T-XX.md`; history: `history/entries/`.
- Agent skills for this workspace: copied under `.agents/skills/` (gitignored bodies); names listed in `docs/SKILLS_MANIFEST.txt`.
- Joint review queue for Fasih / Claude: [`docs/FASIH_REVIEW.md`](docs/FASIH_REVIEW.md).
- Do not merge T-06 until Fasih approves; Hamza stacks T-07 and T-09 on the T-06 branch meanwhile.
- Schema changes in `src/cim/common/schema/` need both members; Hamza files requests in `docs/FASIH_REVIEW.md` instead of editing alone.

## Merging rules

These keep pull requests from failing on GitHub. Stages are stacked: each branch starts from the stage before it.

**Before every push**

1. `git fetch --all`, then `bash scripts/prepush_local.sh --base <base branch> --title "T-XX: ..."`. On Windows run it in WSL2: the plain Windows run skips part of the tests.
2. Before asking for a merge, also run `uv run pytest -m "not lab"`. `ci-push` leaves out the system tests; `merge-gate` runs them.
3. Use the locked tools (`uv run ruff`, not another ruff). When ruff changes in `uv.lock`, change its version in `.pre-commit-config.yaml` too. A difference between the two failed the import-order check on PR #91.
4. The pull request title is `T-XX: description`. `T-29(proxy): ...` is fine for a commit but fails as a title.
5. Never commit a secret, not even for a moment. The secret scan reads the history of every branch, so one leak fails every pull request. If it happens, change the key first, then agree on the clean-up.

**Merging a stack**

1. Merge from the bottom up, one at a time: the stage nearest to `main` first. Merge only with green checks and the other member's review.
2. Use "Create a merge commit". Never squash or rebase a stacked branch: the next stage still holds the old commits, so the same change arrives twice and conflicts.
3. After a merge, first change the next pull request's base to `main` (Edit, next to the title). Wait for a new green `merge-gate` run. Only then delete the merged branch: deleting it earlier can close the next pull request for good.
4. When a lower stage changes, merge it into the next branch, then into the one after it. Do not rebase or force-push a branch that is under review.
5. If two stages both add lines to `CONTEXT.md`, `ACTION.md`, `DECISIONS.md` or `docs/TEST_FAILURES.md`, keep both sides.

**When a check fails**

1. Open the failed run and read the first error. Reproduce it locally before changing anything.
2. Fix the cause. Do not skip or weaken the test, and do not re-run until it happens to pass.
3. Record a failed test in `docs/TEST_FAILURES.md`: why it failed, the fix, and the proof.
4. No checks at all usually means a merge conflict: GitHub does not start `merge-gate` until it is resolved.
