"""Runs tries in closed labs and keeps everything: raw results, logs, versions and tables."""

from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import subprocess
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from testkit import box

RESULTS = box.REPO / "testkit-results"
START_S = 60  # for a lab to start, on top of the time for its tries
Job = dict[str, Any]


def new_folder(test: str) -> Path:
    return RESULTS / f"{test}-{time.strftime('%Y%m%d-%H%M%S')}"


def run_jobs(out: Path, jobs: Sequence[Job], *, workers: int, say: Callable[[str], None]) -> None:
    """Run every job that has no good result in `out` yet. Safe to start again after a stop."""
    out = out.absolute()
    (out / "logs").mkdir(parents=True, exist_ok=True)
    good = {row["key"] for row in read_rows(out) if not row["error"]}
    todo = [job for job in jobs if job["key"] not in good]
    if len(todo) < len(jobs):
        say(f"{len(jobs) - len(todo)} of {len(jobs)} tries are already done")
    before = len(_lines(out))
    started = time.monotonic()
    labs = []
    count = min(workers, len(todo))
    for number in range(count):
        part = todo[number::count]
        jobs_file = out / f"jobs-{number}.json"
        jobs_file.write_text(json.dumps(part), encoding="utf-8")
        log = out / f"lab-{number}.log"
        args = [str(jobs_file), str(out / f"raw-{number}.jsonl"), str(out / "logs")]
        limit = START_S + sum(job["limit_s"] for job in part) + 15 * len(part)
        labs.append((box.start(out, args, log), log, limit))
    shown = -1
    try:
        while any(lab.poll() is None for lab, _, _ in labs):
            passed = time.monotonic() - started
            for lab, log, limit in labs:
                if lab.poll() is None and passed > limit:
                    say(f"a lab did not end after {limit} s and was stopped; see {log}")
                    box.stop(lab)
            finished = len(_lines(out)) - before
            if finished != shown:
                shown = finished
                say(f"{finished} of {len(todo)} tries, {passed:.0f} s")
            time.sleep(2)
    finally:
        for lab, _, _ in labs:
            if lab.poll() is None:
                box.stop(lab)
    for lab, log, _ in labs:
        if lab.returncode != 0:
            tail = "\n".join(log.read_text(errors="replace").splitlines()[-5:])
            say(f"a lab ended with exit code {lab.returncode}; see {log}\n{tail}")
    have = {row["key"] for row in read_rows(out)}
    lost = [job for job in todo if job["key"] not in have]
    if lost:
        with (out / "raw-lost.jsonl").open("a", encoding="utf-8") as raw:
            for job in lost:
                raw.write(json.dumps({**job, "error": "the lab ended first", "seconds": 0}) + "\n")


def read_rows(out: Path) -> list[dict[str, Any]]:
    """The newest result of every try, in a fixed order."""
    rows: dict[str, dict[str, Any]] = {}
    for line in _lines(out):
        row = json.loads(line)
        old = rows.get(row["key"])
        if old is None or old["error"] or not row["error"]:
            rows[row["key"]] = row
    return sorted(rows.values(), key=lambda row: (row["order"], row["n"]))


def _lines(out: Path) -> list[str]:
    lines = []
    for path in sorted(out.glob("raw-*.jsonl")):
        text = path.read_text(encoding="utf-8")
        lines += text[: text.rfind("\n") + 1].splitlines()  # a last line may be half written
    return lines


def note(out: Path, test: str, **more: Any) -> None:
    """Write down what was tested, with which versions, and when."""
    out.mkdir(parents=True, exist_ok=True)
    path = out / "run.json"
    old = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    now = {
        "test": test,
        "started": time.strftime("%Y-%m-%d %H:%M:%S %z"),
        "cim_commit": git("rev-parse", "HEAD"),
        "cim_code": code_digest(),
        "system": platform.platform(),
        "python": platform.python_version(),
        "processors": os.cpu_count(),
        "tools": tool_versions(),
        **more,
    }
    if old and old["cim_code"] != now["cim_code"]:
        raise SystemExit(f"CIM's code changed since {out} was started. Use a new folder.")
    path.write_text(json.dumps({**now, **old}, indent=2) + "\n", encoding="utf-8")


def code_digest() -> str:
    """One number for all of CIM's code. F2 to F5 must show the same one."""
    digest = hashlib.sha256()
    source = box.REPO / "src" / "cim"
    for path in sorted(source.rglob("*.py")):
        digest.update(f"{path.relative_to(source).as_posix()}\0".encode())
        digest.update(path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return digest.hexdigest()


def tool_versions() -> dict[str, str]:
    path = box.tools_dir() / "versions.json"
    return dict(json.loads(path.read_text(encoding="utf-8"))) if path.is_file() else {}


def git(*words: str) -> str:
    ran = subprocess.run(["git", *words], cwd=box.REPO, capture_output=True, text=True, timeout=30)
    return ran.stdout.strip()


def upper_limit(bad: int, tries: int) -> int:
    """The highest true rate, in percent, that still fits the result (one-sided, 95%)."""
    if tries == 0:
        return 100
    low, high = bad / tries, 1.0
    for _ in range(40):
        middle = (low + high) / 2
        chance = sum(
            math.comb(tries, k) * middle**k * (1 - middle) ** (tries - k) for k in range(bad + 1)
        )
        low, high = (middle, high) if chance > 0.05 else (low, middle)
    return math.ceil(high * 100 - 1e-9)
