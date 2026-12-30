"""F8: the live run on VM-MON, twice. The machine itself is made by `scripts/lab/lab.sh`."""

from __future__ import annotations

import re
import shutil
from collections.abc import Callable
from pathlib import Path

from testkit import tables
from testkit.runs import note
from testkit.suite import run_logged

COMMAND = ["bash", "scripts/lab/lab.sh", "vm-mon", "run", "cim", "live-hexstrike.sh"]
RUNS = 2


def run_twice(out: Path, minutes: int, say: Callable[[str], None]) -> int:
    if shutil.which("virsh") is None:
        say("`virsh` is not installed. F8 needs the lab machines; see docs/setup/vm-mon.md.")
        return 2
    out = out.absolute()
    note(out, "f8", title="F8: live run on VM-MON")
    clean = 0
    lines = ["| Run | Checks passed | Exit code | Clean |", "|---|---|---|---|"]
    for number in range(1, RUNS + 1):
        log = out / f"run-{number}.log"
        say(f"run {number} of {RUNS}, at most {minutes} minutes; the output is in {log}")
        ended = run_logged(COMMAND, log, minutes * 60)
        good, checks = judge(ended, log.read_text(encoding="utf-8", errors="replace"))
        clean += good
        code = "stopped: time was up" if ended is None else str(ended)
        lines.append(f"| {number} | {checks} | {code} | {'yes' if good else 'NO'} |")
    word = "passed" if clean == RUNS else "not passed"
    head = f"**Result: {word}.** {clean} of {RUNS} runs in a row were clean.\n\n"
    (out / "summary.md").write_text(head + "\n".join(lines) + "\n", encoding="utf-8")
    say(tables.write(out))
    return 0 if clean == RUNS else 1


def judge(ended: int | None, text: str) -> tuple[bool, str]:
    """Clean: the script ended well and said that every one of its checks passed."""
    said = re.findall(r"^PASS: (\d+)/(\d+)$", text, re.MULTILINE)
    checks = "/".join(said[-1]) if said else "none"
    return ended == 0 and bool(said) and said[-1][0] == said[-1][1] != "0", checks
