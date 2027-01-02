"""Say why CIM calls a tool or skill unusual or the same as before (facts: `evidence.py`).

- Facts first, as "in 30 of 30 uses". A reader can check those. Scores and limits are in the table.
- Nothing here says "safe". CIM compares a tool or skill only with its own past.
- CIM does not see everything, so a missing fact is "CIM did not see it", never "it did not".
"""

from __future__ import annotations

from dataclasses import dataclass

from cim.common.scorer import Observation
from cim.dashboard.evidence import Evidence, Key, Measure
from cim.dashboard.words import clean, count, joined, quoted
from cim.mcp.envelope import WARMUP, WINDOW

SHOWN = 3  # programs, places or values named in one sentence or cell
TOOL_LIMIT = (
    "CIM sees what your assistant sends to this tool and how it answers. It does not see what the "
    "provider’s own program does."
)
_MEASURES = {
    "binaries": "Which programs it started",
    "write_targets": "Where it saved files",
    "destinations": "Which addresses it contacted",
    "processes": "How many programs it started",
    "binaries_n": "How many different programs",
    "writes_n": "In how many places it saved files",
    "destinations_n": "How many addresses it contacted",
    "argument_shape": "Which information it was given",
    "value_class": "What that information looked like",
    "outcome": "How it ended",
    "result_size": "Size of its answer, in bytes",
}
_LOOKS_LIKE = {
    "private_ip": "an address on your own network",
    "public_ip": "an internet address",
    "domain": "a web address or file name",
    "path": "a place on a computer",
    "other": "plain text",
}
_ADDRESSES = {
    "private_ip": "this computer or your own network",
    "public_ip": "the internet",
    "domain": "a website",
    "unix_socket": "another program on this computer",
}
_ENDED = {"ok": "it worked", "error": "an error", "timeout": "no answer in time"}


@dataclass(frozen=True)
class Row:
    """One line of the table: a measure, what is usual, what was seen, and what CIM made of it."""

    name: str
    usual: str
    seen: str
    score: str
    result: str
    unusual: bool


def internet(evidence: Evidence | None) -> str:
    """The one fact worth showing without a click."""
    if evidence is None or not evidence.places()["internet"]:
        return ""
    return f"It contacted the internet in {_of(evidence.places()['internet'], evidence)}."


def facts(key: Key, evidence: Evidence) -> list[str]:
    """What is usual for it, in at most four sentences."""
    if not evidence.usual:
        return []
    return _skill_facts(evidence) if key[0] == "skill" else _tool_facts(evidence)


def _skill_facts(evidence: Evidence) -> list[str]:
    places = evidence.places()
    found = [internet(evidence) or "CIM did not see it contact the internet."]
    near = [
        f"{_ADDRESSES[kind]} in {_of(places[kind], evidence)}"
        for kind in ("private_ip", "unix_socket")
        if places[kind]
    ]
    if near:
        found.append(f"It contacted {joined(near)}.")
    for feature, verb, empty in (
        ("binaries", "It started", "CIM did not see it start a program."),
        ("write_targets", "It saved files in", "CIM did not see it save files."),
    ):
        times = evidence.uses_with(feature)
        parts = [
            f"{quoted(value.rsplit('/', 1)[-1] if feature == 'binaries' else value)} in "
            f"{_of(number, evidence)}"
            for value, number in list(times.items())[:SHOWN]
        ]
        if len(times) > SHOWN:
            parts.append(f"{len(times) - SHOWN} more")
        found.append(f"{verb} {joined(parts)}." if parts else empty)
    return found


def _tool_facts(evidence: Evidence) -> list[str]:
    looks = [
        f"{_LOOKS_LIKE.get(value, quoted(value))} in {_of(number, evidence)}"
        for value, number in evidence.uses_with("value_class").items()
    ]
    found = [f"It was given {joined(looks)}."] if looks else []
    ended = evidence.uses_with("outcome")
    found.append(f"It worked in {_of(ended.pop('ok', 0), evidence)}.")
    found += [
        f"It ended with {_ENDED.get(value, quoted(value))} in {_of(number, evidence)}."
        for value, number in ended.items()
    ]
    return found


def verdict(evidence: Evidence) -> str:
    """What CIM made of the use in the table."""
    if evidence.judged is None:
        return "CIM has no use that it can compare yet."
    unusual = [_MEASURES[m.feature] for m in evidence.measures if m.over]
    if evidence.alerted:
        return "CIM found this use unusual, because of the lines marked “Unusual”."
    if not evidence.warmed_up and len(evidence.usual) >= WARMUP:
        return (
            f"CIM now knows {WARMUP} uses, which is enough. It judges every use from the next on."
        )
    if not evidence.warmed_up:
        return (
            f"CIM does not judge yet. It compares from use {WARMUP + 1} on, and had "
            f"{count(len(evidence.prior), 'earlier use')} to compare with."
        )
    if unusual:
        return "This use is over a limit, but CIM has no alert about it. Ask for a check of CIM."
    return "Nothing was new in this use, and no number was over its limit."


def notes(key: Key, evidence: Evidence) -> list[str]:
    found = []
    if evidence.left_out:
        verb = "was" if evidence.left_out == 1 else "were"
        found.append(
            f"{count(evidence.left_out, 'use')} {verb} unusual, so CIM does not count "
            f"{'it' if evidence.left_out == 1 else 'them'} as usual."
        )
    if evidence.unchecked:
        found.append(f"{count(evidence.unchecked, 'use')} could not be checked.")
    if key[0] == "tool":
        found.append(TOOL_LIMIT)
    return found


def rows(evidence: Evidence) -> list[Row]:
    if evidence.judged is None:
        return []
    return [_row(measure, evidence, evidence.judged) for measure in evidence.measures]


def scale(evidence: Evidence) -> str:
    """How to read the scores."""
    limits = sorted({m.threshold_milli for m in evidence.measures})
    return (
        f"A score of {' or '.join(map(_milli, limits))} or more is unusual. Something never seen "
        "before scores 10.0. Smaller numbers than usual do not raise the score."
    )


def _row(measure: Measure, evidence: Evidence, judged: Observation) -> Row:
    feature = measure.feature
    if measure.numeric:
        numbers = [use.numeric[feature] for use in evidence.prior if feature in use.numeric]
        low, high = min(numbers, default=0), max(numbers, default=0)
        usual = "–" if not numbers else str(low) if low == high else f"{low} to {high}"
        seen = str(judged.numeric.get(feature, 0))
    else:
        values = judged.categorical.get(feature, frozenset())
        known = {v for use in evidence.prior for v in use.categorical.get(feature, frozenset())}
        if feature == "argument_shape":  # only a fingerprint of it is recorded
            usual = count(len(known), "combination") if known else "–"
            seen = "A new combination" if measure.new else "A known combination"
        else:
            usual, seen = _named(feature, known), _named(feature, values)
    if not evidence.warmed_up:
        return Row(_MEASURES[feature], usual, seen, "–", "Not judged yet", False)
    result = "Unusual" if measure.over else "Below the limit" if measure.score_milli else "As usual"
    return Row(_MEASURES[feature], usual, seen, _milli(measure.score_milli), result, measure.over)


def _named(feature: str, values: frozenset[str] | set[str]) -> str:
    """Programs with their full place: a program can carry any name."""
    if not values:
        return "None"
    names = {"value_class": _LOOKS_LIKE, "outcome": _ENDED}.get(feature, {})
    shown = []
    for value in sorted(values)[:SHOWN]:
        if feature == "destinations":
            kind, _, port = value.partition(":")
            shown.append(f"{_ADDRESSES.get(kind, clean(kind))}, port {clean(port)}")
        else:
            shown.append(names.get(value, clean(value)))
    more = len(values) - SHOWN
    text = "; ".join(shown) + (f"; and {more} more" if more > 0 else "")
    return text[0].upper() + text[1:] if names or feature == "destinations" else text


def _of(number: int, evidence: Evidence) -> str:
    total = len(evidence.usual)
    last = "the last " if total == WINDOW else ""
    return f"{number} of {last}{count(total, 'use')}"


def _milli(value: int) -> str:
    return f"{value // 1000}.{value % 1000 // 100}"
