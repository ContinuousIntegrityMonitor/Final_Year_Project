#!/usr/bin/env bash
# Local pre-push gates for developer machines (called by scripts/_ship.sh).
# Ubuntu CI (.github/workflows/ci-push.yml) still runs the full suite.
# On Windows: common + MCP + dashboard only (skills host tests need Linux).
set -euo pipefail

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  cat <<'EOF'
Usage: scripts/prepush_local.sh [--base REF] [--title TITLE] [--merge-only]

  --base REF     branch the pull request goes into (default: org/main, else origin/main)
  --title TITLE  check the pull request title as well
  --merge-only   run only the quick merge checks, then stop

First the merge checks: base merges cleanly, title, no AI author, DIRECTORY.md fresh.
Then run local pre-push gates (ruff, mypy, unit tests, scripts --help).
On Windows: common+MCP(+dashboard) tests only; skip check-env --ci.
Ubuntu CI still runs the full suite.
EOF
  exit 0
fi

cd "$(dirname "$0")/.."

_base="" _title="" _merge_only=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --base) _base="${2:?--base needs a branch}"; shift 2 ;;
    --title) _title="${2:?--title needs a title}"; shift 2 ;;
    --merge-only) _merge_only=1; shift ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done
if [[ -z "$_base" ]]; then
  _base=origin/main
  if git rev-parse -q --verify org/main >/dev/null; then _base=org/main; fi
fi

_windows=0
case "$(uname -s 2>/dev/null || echo unknown)" in
  MINGW*|MSYS*|CYGWIN*) _windows=1 ;;
esac
if [[ -n "${WINDIR:-}" || -n "${SystemRoot:-}" ]]; then
  _windows=1
fi

echo "== uv sync (locked dev tools) =="
uv sync --all-extras -q
echo "== merges cleanly with $_base =="
if ! git rev-parse -q --verify "$_base^{commit}" >/dev/null; then
  echo "FAIL: no branch called $_base here (git fetch --all?)" >&2
  exit 1
fi
_rc=0
_out=$(git merge-tree --write-tree --name-only "$_base" HEAD 2>&1) || _rc=$?
if [[ "$_rc" -ne 0 ]]; then
  echo "$_out"
  if [[ "$_rc" -eq 1 ]]; then
    echo "FAIL: conflicts with $_base (git fetch, then merge it into this branch)" >&2
  else
    echo "FAIL: could not compare with $_base (git older than 2.38?)" >&2
  fi
  exit 1
fi
if [[ -n "$_title" ]]; then
  echo "== pull request title =="
  if [[ ! "$_title" =~ ^T-[0-9]{2}:\ .+ ]]; then
    echo "FAIL: the title must look like 'T-29: description', got: $_title" >&2
    exit 1
  fi
fi
echo "== no AI authors =="
uv run python scripts/check_ai_coauthor.py --rev HEAD
echo "== DIRECTORY.md is fresh =="
uv run python scripts/gen_directory.py >/dev/null
git diff --exit-code -- DIRECTORY.md || { echo "FAIL: commit the new DIRECTORY.md" >&2; exit 1; }
if [[ "$_merge_only" -eq 1 ]]; then
  echo "MERGE CHECKS PASSED (tests not run)"
  exit 0
fi
echo "== ruff format =="
uv run ruff format --check .
echo "== ruff check =="
uv run ruff check .
echo "== mypy =="
uv run mypy src/cim
echo "== import smoke =="
uv run pytest tests/common/test_imports.py -q

if [[ "$_windows" -eq 1 ]]; then
  echo "== unit tests + coverage (Windows: common + MCP + dashboard) =="
  # Skills host suite needs Linux (strace, cgroup, non-UTF8 names, .sh helpers).
  # Cover only packages exercised here so --cov-fail-under stays meaningful.
  # HTTP dashboard tests: flaky WinError 10053 on this host; Ubuntu CI covers them.
  # 10k-append timing is host-noisy on Windows; Ubuntu CI still enforces it.
  uv run pytest tests/common tests/mcp -m "not sys and not lab" \
    --deselect tests/mcp/test_dashboard.py::test_http_serves_readonly_by_default \
    --deselect tests/mcp/test_dashboard.py::test_demo_write_requires_token \
    --deselect tests/mcp/test_dashboard.py::test_button_calls_the_artificial_mcp \
    --deselect tests/mcp/test_dashboard.py::test_tamper_breaks_the_next_fingerprint \
    --deselect tests/mcp/test_dashboard.py::test_clear_wipes_the_demo \
    --deselect tests/common/test_store.py::test_ten_thousand_appends_under_five_seconds \
    --cov=cim.common --cov=cim.mcp --cov=cim.dashboard \
    --cov-report=term-missing --cov-fail-under=60 -q
else
  echo "== unit tests + coverage =="
  uv run pytest -m "not sys and not lab" --cov=cim --cov-report=term-missing --cov-fail-under=60 -q
fi

echo "== scripts --help (skip scripts/_*) =="
shopt -s nullglob
_self=$(basename "$0")
for f in scripts/*; do
  base=$(basename "$f")
  case "$base" in
    _*|$_self) echo "skip $f"; continue ;;
  esac
  case "$f" in
    *.sh)
      # Bound each --help so a stuck script cannot hang the ship forever.
      if command -v timeout >/dev/null 2>&1; then
        timeout 15 bash "$f" --help >/dev/null
      else
        bash "$f" --help >/dev/null
      fi
      ;;
    *.py) uv run python "$f" --help >/dev/null ;;
    *) echo "skip $f"; continue ;;
  esac
  echo "OK help: $f"
done
echo "== check-env --ci =="
chmod +x scripts/check-env.sh || true
if [[ "$_windows" -eq 1 ]]; then
  # docker hello-world in check-env can hang forever on this host; CI runs it on Ubuntu.
  echo "skip check-env --ci on Windows (CI covers it)"
else
  uv run bash scripts/check-env.sh --ci
fi
echo "ALL LOCAL GATES PASSED"
