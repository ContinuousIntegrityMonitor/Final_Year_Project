"""F1: the whole test suite, with a time limit, the full output, and a list of what was skipped."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import xml.etree.ElementTree as ElementTree
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path

from testkit import box, tables
from testkit.runs import note

STUCK_S = 300  # after this long in one test, pytest writes down where every thread is


def run_suite(out: Path, minutes: int, say: Callable[[str], None], only: Sequence[str] = ()) -> int:
    out = out.absolute()
    note(out, "f1", title="F1: the full test suite")
    log, junit = out / "pytest.log", out / "junit.xml"
    junit.unlink(missing_ok=True)
    command = [sys.executable, "-m", "pytest", "-vv", "-o", f"faulthandler_timeout={STUCK_S}"]
    say(f"running all tests, at most {minutes} minutes; the full output is in {log}")
    ended = run_logged([*command, f"--junitxml={junit}", *only], log, minutes * 60)
    if ended is None:
        text = (
            f"**Stopped after {minutes} minutes.** The last lines of `pytest.log` name the test.\n"
        )
    elif not junit.is_file():
        text = f"**No result.** pytest ended with exit code {ended}; see `pytest.log`.\n"
    else:
        text = summary(junit)
    (out / "summary.md").write_text(text, encoding="utf-8")
    say(tables.write(out))
    return 0 if ended == 0 else 1


def summary(junit: Path) -> str:
    """What passed, what failed, and why tests were skipped. A skipped test proves nothing."""
    counts: Counter[str] = Counter()
    failed: list[str] = []
    skipped: Counter[str] = Counter()
    for case in ElementTree.parse(junit).iter("testcase"):
        name = f"{case.get('classname')}::{case.get('name')}"
        if case.find("failure") is not None or case.find("error") is not None:
            counts["failed"] += 1
            failed.append(name)
        elif (skip := case.find("skipped")) is not None:
            counts["skipped"] += 1
            skipped[skip.get("message") or "no reason given"] += 1
        else:
            counts["passed"] += 1
    word = "passed" if counts["passed"] and not failed else "not passed"
    lines = [f"**Result: {word}.** {counts['passed']} passed, {counts['failed']} failed, "
             f"{counts['skipped']} skipped."]  # fmt: skip
    if failed:
        lines += ["", "Failed:", "", *(f"- `{name}`" for name in sorted(failed))]
    if skipped:
        lines += ["", "Skipped, so not checked on this computer:", ""]
        lines += [f"- {count}: {why}" for why, count in sorted(skipped.items())]
    return "\n".join(lines) + "\n"


def run_logged(command: list[str], log: Path, limit_s: float) -> int | None:
    """Exit code, or None when the time was up. What it started is ended too."""
    # With the kit's `srt`, the sandbox tests run instead of being skipped.
    path = os.pathsep.join([os.environ.get("PATH", ""), str(box.tools_dir() / "bin")])
    with log.open("wb") as to:
        process = subprocess.Popen(
            command, cwd=box.REPO, stdin=subprocess.DEVNULL, stdout=to, stderr=to,
            start_new_session=True,
            # Under WSL the skills watcher misses quick edits without it (docs/setup/wsl-tests.md).
            env={"WATCHFILES_FORCE_POLLING": "false", **os.environ, "PATH": path},
        )  # fmt: skip
        try:
            return process.wait(limit_s)
        except subprocess.TimeoutExpired:
            return None
        finally:
            _end_all(process)
            process.wait(10)


def _end_all(process: subprocess.Popen[bytes]) -> None:
    """End the program and what it started. Windows finds those only while the program runs."""
    if sys.platform == "win32":
        if process.poll() is None:
            stop = ["taskkill", "/T", "/F", "/PID", str(process.pid)]
            subprocess.run(stop, capture_output=True, timeout=30, check=False)
        return
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
