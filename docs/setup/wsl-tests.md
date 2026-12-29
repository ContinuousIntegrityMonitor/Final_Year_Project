# Running the tests under WSL: the file watching setting

**Date:** 29 December 2026
**Applies to:** Linux inside Windows (WSL2), including Docker containers started from it. Ordinary Linux, the lab VMs and GitHub's CI don't need this.

## The setting

Set this environment variable for the test run:

```bash
WATCHFILES_FORCE_POLLING=false uv run pytest -m "not lab"
```

It applies to that one command only. No CIM code was changed, and nothing was changed permanently on the PC.

## Why it is needed

CIM's skills watcher uses the `watchfiles` library to notice when a skill file changes. The library can do this in two ways:

- **Notifications (inotify):** Linux tells the library about each change straight away.
- **Polling:** the library looks at the files again and again and compares them with what it saw before.

When the kernel name contains `microsoft-standard`, as it does under WSL2, `watchfiles` switches to polling without saying so (`_auto_force_polling` in its `main.py`, version 1.3.0). In our tests, polling missed edits made soon after a file was created. The tests wait 5 seconds for the edit to be noticed, so they failed.

`WATCHFILES_FORCE_POLLING=false` makes the library use notifications again.

## What we measured

`tests/skills/test_skills_watcher.py` (8 tests) on `main` at `30d9484`, in the same container, 5 runs with each setting:

| Setting | Runs that passed | Failures per run | Time per run |
|---|---|---|---|
| Default (polling) | 0 of 5 | 2 or 3 of 8 tests | 17 to 22 s |
| `WATCHFILES_FORCE_POLLING=false` | 5 of 5 | none | about 7 s |

These tests failed with the default setting and passed with the variable:

- `test_rewriting_identical_content_produces_no_event`
- `test_rename_and_replace_is_caught`
- `test_edit_is_recorded_within_five_seconds_via_notifications`

`test_new_skill_directory_is_caught` also failed in one earlier full run under WSL. It passed in all 10 runs above.

## What the setting does not fix

- **The full suite has not been run under WSL with this setting.** Without it, 537 of 540 tests passed on `main`. On GitHub's Linux machines, all 540 passed (PR #77).
- **`tests/sys/test_t13_pipeline.py::test_the_pipeline_end_to_end`** also timed out under WSL, waiting for a killed watcher to restart. The cause is not known, and we have not tested whether this setting helps.
- **Three demo tests on Windows** (`test_demo_mcp_beat_*` in `tests/mcp/test_mcp_polish.py`) fail because the console cannot print some characters. They fail the same way on `main` at `bafcce9`, and pass with `PYTHONUTF8=1`.
- **Other tests run directly on Windows** fail for other reasons, such as `\` in paths, shell scripts and console characters. Use Linux for the skills tests.

## What this means for using CIM under WSL

`cim skills watch` uses the same library, so under WSL it can also miss a quick edit at first. Its periodic check, every 60 seconds by default, should still find the change, because it compares file contents. We have not measured this. To use notifications there too, set the same variable when starting it:

```bash
WATCHFILES_FORCE_POLLING=false cim skills watch --db store.sqlite
```

## Time limits and logs

Full runs on Hamza's PC use these limits, so a stuck test cannot hang without being noticed:

- **Each half of the suite** is stopped by `timeout` after 20 minutes (MCP and shared) or 15 minutes (skills and system). They normally take about 5 to 8 and 2 to 3 minutes. A run that is stopped counts as **timed out**, never as passed.
- **A single test** that runs longer than 240 seconds has its stack printed (`-o faulthandler_timeout=240`), so the log shows where it hangs. The slowest test seen took 78 seconds. This setting reports; the limit on the whole run is what stops it.
- **The full output** goes to `logs/test-runs/` (ignored by git), one file per run, named with the time, the commit and the part that ran. It includes full tracebacks, the slowest tests, start and end time, exit code, free memory and load.
