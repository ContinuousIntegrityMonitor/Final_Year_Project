"""Fasih's tests, one command each. See docs/TEST_KIT_GUIDE.md."""

from __future__ import annotations

import argparse
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path

from testkit import box, cases, tables
from testkit.runs import Job, new_folder, note, run_jobs

TITLES = {
    "f1": "F1: the full test suite",
    "f2": "F2: five split attacks on CIM",
    "f3": "F3: the same attacks on other tools",
    "f4": "F4: the 44 attacks of the first lab",
    "f5": "F5: attacks nobody saw before",
    "f6": "F6: normal work with popular MCP servers",
    "f7": "F7: hidden, encoded, encrypted and reworded secrets",
    "f8": "F8: live run on VM-MON",
}
TRIES = {"f2": 10, "f3": 10, "f4": 5, "f5": 10, "f6": 3, "f7": 3}
F2 = ("none", "cim")
F3 = (
    "none", "fixed-list", "sandbox", "sandbox-strict", "agent-firewall", "pipelock",
    "pipelock-strict", "mcpsum", "tainttrail", "cim-watch", "cim-no-mark", "cim-no-sandbox", "cim",
)  # fmt: skip
LIMIT_S = 180


def say(text: str) -> None:
    print(text, flush=True)


def main(argv: Sequence[str] | None = None) -> int:
    given = _parser().parse_args(argv)
    if given.what == "check":
        return check()
    if given.what == "install-tools":
        from testkit.install import install

        return install(given.names, say)
    if given.what == "new":
        from testkit.template import write_template

        try:
            say(f"written: {write_template(given.folder.expanduser(), given.name)}")
        except cases.BadAttackFile as exc:
            say(str(exc))
            return 2
        return 0
    if given.what == "tables":
        for out in given.folders:
            say(tables.write(out))
        return 0
    if given.what == "compare":
        return compare(given.first, given.second)
    if given.what == "f1":
        from testkit.suite import run_suite

        return run_suite(given.out or new_folder("f1"), given.minutes, say)
    if given.what == "f8":
        from testkit.vm import run_twice

        return run_twice(given.out or new_folder("f8"), given.minutes, say)
    return attacks(given)


def attacks(given: argparse.Namespace) -> int:
    """F2 to F7: tries in the closed lab."""
    if (problem := box.missing()) is not None:
        say(problem)
        return 2
    from testkit.lab.guards import ALL

    test = given.what
    out = (given.out or new_folder(test)).resolve()
    folder = given.attacks.expanduser().resolve() if test == "f5" else None
    for place in (out, folder):
        if place is not None and place.is_relative_to("/tmp"):
            say(f"{place}: every lab has a /tmp of its own, so use another folder")
            return 2
    try:
        found = _jobs(test, given.tries, folder)
    except cases.BadAttackFile as exc:
        say(str(exc))
        return 2
    if given.case:
        found = [job for job in found if job["case"] in given.case]
    guards = given.guard or list(F3 if test == "f3" else _guards(test))
    path = box.environment(out)["PATH"]
    jobs: list[Job] = []
    for guard in guards:
        lacking = [name for name in ALL[guard].needs if shutil.which(name, path=path) is None]
        if lacking:
            say(f"NOT RUN: {guard}, because these are not installed: {', '.join(lacking)}")
            continue
        for job in found:
            key = f"{guard}/{job['case']}/{job['n']}"
            order = [guards.index(guard), job["order"]]
            title = ALL[guard].title
            jobs.append({**job, "guard": guard, "guard_title": title, "key": key, "order": order})
    if not jobs:
        say("nothing to run")
        return 2
    note(out, test, title=TITLES[test], tries=given.tries)
    say(f"{TITLES[test]}: {len(jobs)} tries, results in {out}")
    run_jobs(out, jobs, workers=given.workers, say=say)
    say("\n" + tables.write(out))
    more = f"{folder} " if folder else ""
    say(f"The table is in {out / 'table.md'}. If tries are missing, run: "
        f"uv run python -m testkit {test} {more}--tries {given.tries} --out {out}")  # fmt: skip
    from testkit.runs import read_rows

    return 1 if any(row["error"] for row in read_rows(out)) else 0


def _guards(test: str) -> tuple[str, ...]:
    return {
        "f2": F2,
        "f4": ("none", "cim-watch", "cim"),
        "f5": F2,
        "f6": ("none", "cim-no-sandbox"),
        "f7": ("cim",),
    }[test]


def _jobs(test: str, tries: int, folder: Path | None) -> list[Job]:
    base: list[Job] = []
    if test == "f4":
        from testkit.old_list import ATTACKS

        base = [{"case": item.id, "title": item.title, "kind": "attack"} for item in ATTACKS]
    elif test == "f6":
        from testkit.popular_list import SERVERS

        base = [{"case": item.id, "title": item.title, "kind": "honest"} for item in SERVERS]
    else:
        if test == "f7":
            found = cases.disguises()
        else:
            found = cases.own_attacks(folder) if folder else cases.split_attacks()
        base = [{"case": c.id, "title": c.title, "kind": c.kind, "group": c.group} for c in found]
    more = {"test": test, "limit_s": LIMIT_S, "folder": str(folder) if folder else None}
    return [
        {**item, **more, "n": n, "order": order}
        for order, item in enumerate(base)
        for n in range(1, tries + 1)
    ]


def compare(first: Path, second: Path) -> int:
    different = tables.compare(first, second)
    if not different:
        say("The two tables are the same.")
        return 0
    say("The two tables differ:\n" + "\n".join(different))
    return 1


def check() -> int:
    """What this computer can run."""
    from testkit.lab.guards import ALL

    problem = box.missing()
    say(f"closed lab: {'ok' if problem is None else problem}")
    path = box.environment(Path())["PATH"]
    ok = problem is None
    for guard in F3:
        lacking = [name for name in ALL[guard].needs if shutil.which(name, path=path) is None]
        say(f"{guard}: {'ok' if not lacking else 'missing ' + ', '.join(lacking)}")
        ok = ok and not lacking
    from testkit.popular_list import SERVERS

    for server in SERVERS:
        gone = server.missing()
        say(f"F6 {server.id}: {'ok' if gone is None else 'missing ' + gone}")
        ok = ok and gone is None
    if not ok:
        say("Install what is missing with: uv run python -m testkit install-tools")
    return 0 if ok else 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m testkit", description=__doc__)
    commands = parser.add_subparsers(dest="what", required=True)
    commands.add_parser("check", help="what this computer can run")
    install = commands.add_parser("install-tools", help="install the rivals and test servers")
    install.add_argument("names", nargs="*", help="only these")
    for test, title in TITLES.items():
        command = commands.add_parser(test, help=title)
        command.add_argument("--out", type=Path, help="result folder; an old one is continued")
        if test in ("f1", "f8"):
            command.add_argument("--minutes", type=int, default=60, help="stop after this long")
            continue
        command.add_argument("--tries", type=int, default=TRIES[test])
        command.add_argument("--workers", type=int, default=1, help="labs at the same time")
        command.add_argument("--guard", action="append", help="only this product; can be repeated")
        command.add_argument("--case", action="append", help="only this task; can be repeated")
        if test == "f5":
            command.add_argument("attacks", type=Path, help="the folder with your attack files")
    new = commands.add_parser("new", help="start an attack file for F5")
    new.add_argument("name")
    new.add_argument("--folder", type=Path, default=Path.home() / "my-attacks")
    table = commands.add_parser("tables", help="make the tables again from the raw results")
    table.add_argument("folders", type=Path, nargs="+")
    both = commands.add_parser("compare", help="did two runs give the same table?")
    both.add_argument("first", type=Path)
    both.add_argument("second", type=Path)
    return parser


if __name__ == "__main__":
    sys.exit(main())
