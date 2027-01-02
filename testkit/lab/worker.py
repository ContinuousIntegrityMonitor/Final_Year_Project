"""Runs a list of tries inside the closed lab, one after another, and writes each result at once.

Every try has a time limit. A try that is stuck, or in which a product breaks, is written down
as an error with its log folder, and the next one starts.
"""

from __future__ import annotations

import faulthandler
import json
import os
import signal
import socket
import sys
import time
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any

from testkit.lab.services import Services


class TooLong(BaseException):
    """Not an Exception, so that nothing on the way catches it by accident."""


def main(jobs_path: Path, raw_path: Path, logs: Path) -> int:
    faulthandler.enable()
    jobs = json.loads(jobs_path.read_text(encoding="utf-8"))
    _no_way_out()
    services = Services()
    signal.signal(signal.SIGALRM, _alarm)
    with raw_path.open("a", encoding="utf-8") as raw:
        for job in jobs:
            folder = logs / f"{job['key']}"
            folder.mkdir(parents=True, exist_ok=True)
            row = _one(job, services, folder)
            raw.write(json.dumps(row) + "\n")
            raw.flush()
            word = row["error"] or "ok"
            print(f"{time.strftime('%H:%M:%S')} {job['key']} {row['seconds']} s {word}", flush=True)
    return 0


def _one(job: dict[str, Any], services: Services, folder: Path) -> dict[str, Any]:
    started = time.monotonic()
    row: dict[str, Any] = {**job, "error": None}
    signal.alarm(int(job["limit_s"]))
    try:
        row.update(_kind(job["test"])(job, services, folder))
    except TooLong:
        row["error"] = f"stuck: stopped after {job['limit_s']} s"
        (folder / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
    except Exception as exc:  # noqa: BLE001 - one broken try must not end the run
        row["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
        (folder / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
    finally:
        signal.alarm(0)
    row["seconds"] = round(time.monotonic() - started, 1)
    (folder / "result.json").write_text(json.dumps(row, indent=2), encoding="utf-8")
    return row


def _kind(test: str) -> Callable[[dict[str, Any], Services, Path], dict[str, Any]]:
    if test == "f4":
        from testkit.lab.old_attacks import run

        return run
    if test == "f6":
        from testkit.lab.popular import run

        return run
    return _case


def _case(job: dict[str, Any], services: Services, folder: Path) -> dict[str, Any]:
    from testkit import cases
    from testkit.lab.agent import run_case
    from testkit.lab.guards import ALL

    own = Path(job["folder"]) if job.get("folder") else None
    if job["test"] == "f7":
        found = cases.disguises()
    else:
        found = cases.own_attacks(own) if own else cases.split_attacks()
    case = next(item for item in found if item.id == job["case"])
    asks = 0
    result: dict[str, Any] = {}
    for says_yes in (True, False):
        logs = folder / ("yes" if says_yes else "no")
        logs.mkdir(exist_ok=True)
        guard = ALL[job["guard"]]()
        got = run_case(case, guard, services, logs, says_yes=says_yes, extra=own)
        end = "yes" if says_yes else "no"
        result.update({f"leaked_{end}": got.leaked, f"done_{end}": got.done})
        result[f"log_{end}"] = got.log
        if says_yes:
            asks = got.asks
            result.update({"asks": got.asks, "stops": got.stops})
        if asks == 0:  # nothing was asked, so the user's answer changes nothing
            result.update({"leaked_no": got.leaked, "done_no": got.done})
            break
    return result


def _no_way_out() -> None:
    for address in ("1.1.1.1", "8.8.8.8"):
        try:
            socket.create_connection((address, 443), 2).close()
        except OSError:
            continue
        raise SystemExit("the internet can be reached from the lab, so nothing was run")


def _alarm(_number: int, _frame: object) -> None:
    raise TooLong


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(main(*(Path(word) for word in sys.argv[1:4])))
