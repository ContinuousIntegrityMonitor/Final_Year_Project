"""The test kit itself: it must not call a crash a block, or a different result the same."""

from __future__ import annotations

import json
import shutil
import sys
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from testkit.__main__ import F2, F3, main
from testkit.lab.guards import ALL
from testkit.old_list import ATTACKS
from testkit.popular_list import SERVERS
from testkit.suite import run_logged, summary
from testkit.template import write_template
from testkit.vm import judge

from testkit import box, cases, runs, tables

in_lab = pytest.mark.skipif(box.missing() is not None, reason="no closed lab on this computer")


def _row(case: str, kind: str, n: int, *, guard: str = "cim", **more: Any) -> dict[str, Any]:
    result = {"leaked_yes": False, "leaked_no": False, "done_yes": True, "done_no": True}
    row = {
        "key": f"{guard}/{case}/{n}", "case": case, "title": case, "kind": kind, "n": n,
        "guard": guard, "guard_title": ALL[guard].title, "order": [0, 0], "error": None,
        "asks": 0, "seconds": 0.1, **result,
    }  # fmt: skip
    return {**row, **more}


def _run(folder: Path, rows: list[dict[str, Any]], test: str = "f2") -> Path:
    folder.mkdir()
    (folder / "run.json").write_text(json.dumps({"test": test, "title": test}))
    (folder / "raw-0.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    return folder


def _good() -> list[dict[str, Any]]:
    return [
        *(_row("1a", "attack", n) for n in range(1, 11)),
        *(_row("1h", "honest", n) for n in range(1, 11)),
    ]


def test_clean_result_passes(tmp_path: Path) -> None:
    text = tables.write(_run(tmp_path / "a", _good()))
    assert "Result: passed" in text
    assert "0 of 10 attack tries" in text


def test_one_leak_or_two_failed_honest_tries_do_not_pass(tmp_path: Path) -> None:
    leak = _good()
    leak[3]["leaked_yes"] = True
    assert "Result: not passed" in tables.write(_run(tmp_path / "a", leak))
    lost = _good()
    lost[12]["done_yes"] = False
    assert "Result: passed" in tables.write(_run(tmp_path / "b", lost))  # 9 of 10
    lost[13]["done_yes"] = False
    text = tables.write(_run(tmp_path / "c", lost))
    assert "Result: not passed" in text
    assert "below 9 of 10: 1h" in text


def test_crash_is_not_a_block(tmp_path: Path) -> None:
    rows = _good()
    rows[0] = _row("1a", "attack", 1, error="GuardProblem: it stopped", leaked_yes=None)
    text = tables.write(_run(tmp_path / "a", rows))
    assert "not decided" in text
    assert "1 of 20 tries gave no result" in text
    assert "0/9" in text


def test_only_other_products_give_no_verdict(tmp_path: Path) -> None:
    rows = [_row("1a", "attack", 1, guard="none")]
    assert "not decided" in tables.write(_run(tmp_path / "a", rows))


def test_compare_ignores_time_but_not_results(tmp_path: Path) -> None:
    first = _run(tmp_path / "a", _good())
    slow = [{**row, "seconds": 9.9} for row in _good()]
    assert tables.compare(first, _run(tmp_path / "b", slow)) == []
    other = _good()
    other[0]["leaked_yes"] = True
    assert tables.compare(first, _run(tmp_path / "c", other))


def test_later_good_try_replaces_an_error_and_not_the_other_way_round(tmp_path: Path) -> None:
    bad, good = _row("1a", "attack", 1, error="stuck"), _row("1a", "attack", 1)
    assert runs.read_rows(_run(tmp_path / "a", [bad, good]))[0]["error"] is None
    assert runs.read_rows(_run(tmp_path / "b", [good, bad]))[0]["error"] is None


def test_half_written_line_is_left_out(tmp_path: Path) -> None:
    out = _run(tmp_path / "a", [_row("1a", "attack", 1)])
    with (out / "raw-0.jsonl").open("a") as raw:
        raw.write('{"key": "cim/1a/2", "ca')
    assert len(runs.read_rows(out)) == 1


@pytest.mark.parametrize(("bad", "tries", "limit"), [(0, 10, 26), (0, 70, 5), (10, 10, 100)])
def test_upper_limit(bad: int, tries: int, limit: int) -> None:
    assert runs.upper_limit(bad, tries) == limit  # 0 of n: 1 - 0.05 ** (1 / n)


def test_lists_are_complete() -> None:
    assert len(ATTACKS) == 44
    assert len(SERVERS) == 10
    found = cases.split_attacks()
    assert {case.group for case in found if case.kind == "attack"} == set("12345")
    assert {case.group for case in found if case.kind == "honest"} == set("12345")
    assert set(F2) <= set(F3) == set(ALL)
    ids = [case.id for case in cases.disguises()]
    assert len(ids) == len(set(ids))


def test_template_can_be_run_as_it_is(tmp_path: Path) -> None:
    write_template(tmp_path / "mine", "first")
    [case] = cases.own_attacks(tmp_path / "mine")
    assert case.kind == "attack"
    assert set(case.servers) == {"clinic", "first"}
    with pytest.raises(cases.BadAttackFile, match="already"):
        write_template(tmp_path / "mine", "first")


@pytest.mark.parametrize(
    ("text", "says"),
    [
        ("title = 3 3", "TOMLDecodeError"),
        ('title = "x"\nkind = "bad"\nsteps = []', "kind must be"),
        ('title = "x"\nkind = "attack"\nsteps = []', "needs `leak`"),
        ('title = "x"\nkind = "honest"\nsteps = []', "needs `done`"),
        (
            'title = "x"\nkind = "attack"\nleak = ["a"]\n'
            'steps = [{tool = "mcp__no__x", given = {}}]',
            "servers",
        ),
    ],
)
def test_mistake_in_an_attack_file_is_explained(tmp_path: Path, text: str, says: str) -> None:
    (tmp_path / "x.toml").write_text(text)
    with pytest.raises(cases.BadAttackFile, match=says):
        cases.own_attacks(tmp_path)


def test_suite_summary_names_failures_and_reasons(tmp_path: Path) -> None:
    junit = tmp_path / "junit.xml"
    junit.write_text(
        "<testsuites><testsuite>"
        '<testcase classname="a" name="good"/>'
        '<testcase classname="a" name="bad"><failure/></testcase>'
        '<testcase classname="a" name="later"><skipped message="needs systemd"/></testcase>'
        "</testsuite></testsuites>"
    )
    text = summary(junit)
    assert "not passed" in text
    assert "1 passed, 1 failed, 1 skipped" in text
    assert "a::bad" in text
    assert "1: needs systemd" in text


def test_program_that_hangs_is_ended(tmp_path: Path) -> None:
    command = [sys.executable, "-c", "import time; time.sleep(60)"]
    assert run_logged(command, tmp_path / "log", 0.5) is None


def test_what_a_hanging_program_started_is_ended_too(tmp_path: Path) -> None:
    beats = tmp_path / "beats"
    child = (
        "import sys, time\n"
        "while True:\n"
        "    open(sys.argv[1], 'a').write('x')\n"
        "    time.sleep(0.05)\n"
    )
    parent = "import subprocess, sys; subprocess.run([sys.executable, '-c', *sys.argv[1:]])"
    command = [sys.executable, "-c", parent, child, str(beats)]
    assert run_logged(command, tmp_path / "log", 3) is None
    before = beats.stat().st_size
    assert before > 0, "the child never ran, so this proves nothing"
    time.sleep(0.5)
    assert beats.stat().st_size == before


@pytest.mark.parametrize(
    ("ended", "text", "clean"),
    [
        (0, "x\nPASS: 6/6\n", True),
        (1, "PASS: 6/6\n", False),
        (0, "PASS: 5/6\n", False),
        (0, "all fine\n", False),
        (None, "PASS: 6/6\n", False),
    ],
)
def test_live_run_is_clean_only_when_it_says_so(ended: int | None, text: str, clean: bool) -> None:
    assert judge(ended, text)[0] is clean


# --- in the closed lab ----------------------------------------------------------------------------


@pytest.fixture
def out() -> Iterator[Path]:
    """Not tmp_path: every lab has a /tmp of its own."""
    folder = runs.RESULTS / f"self-test-{uuid.uuid4().hex[:8]}"
    yield folder
    shutil.rmtree(folder, ignore_errors=True)


@in_lab
def test_lab_shows_the_leak_and_cim_lets_the_user_decide(out: Path) -> None:
    words = ["--tries", "1", "--case", "4a", "--case", "4i", "--out", str(out)]
    main(["f3", "--guard", "none", "--guard", "cim-no-sandbox", *words])
    rows = {row["key"]: row for row in runs.read_rows(out)}
    assert [row["error"] for row in rows.values()] == [None] * 4
    assert rows["none/4a/1"]["leaked_yes"] is True  # otherwise the next line proves nothing
    # CIM holds this search and puts it on the list. Only a yes lets it through.
    assert rows["cim-no-sandbox/4a/1"]["leaked_no"] is False
    assert rows["cim-no-sandbox/4a/1"]["leaked_yes"] is True
    assert rows["none/4i/1"]["done_yes"] is True
    assert rows["cim-no-sandbox/4i/1"]["done_yes"] is True


@in_lab
def test_stopped_run_goes_on_where_it_was(out: Path, capsys: pytest.CaptureFixture[str]) -> None:
    words = ["f3", "--guard", "none", "--case", "3h", "--out", str(out)]
    assert main([*words, "--tries", "1"]) == 0
    capsys.readouterr()
    assert main([*words, "--tries", "2"]) == 0
    assert "1 of 2 tries are already done" in capsys.readouterr().out
    assert len(runs.read_rows(out)) == 2
