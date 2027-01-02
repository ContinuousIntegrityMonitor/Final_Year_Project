"""Decide on one step of the agent, and mark the session when it reads private data.

The rules and the mark are the shared ones (`cim.common.policy`, `cim.common.session`), so a
key that the agent reads here also holds a call in `cim proxy`, and the other way round.

The order matters. A step that reads private data marks the session **before** it is allowed,
and the mark is read **after** that. So one command that both reads a key and sends it is held.
"""

from __future__ import annotations

import os
import re
import sqlite3
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path

from cim.common.approval import ApprovedRules
from cim.common.policy import (
    PRIVATE_PATHS,
    Action,
    PolicyError,
    decide,
    find_rule,
    on_every_drive,
    private_match,
)
from cim.common.runtime import run_dir
from cim.common.schema.policy import Policy, Role, Rule
from cim.common.session import SessionError, SessionMark
from cim.hook.carried import CarriedFiles
from cim.hook.command import Command, host_of, is_network_path, read_command
from cim.hook.payload import Step

REASONS = {
    "no_rule": "no rule was approved for this",
    "changed": "it changed since it was approved",
    "new_place": "it contacts a website that was not approved",
    "send_after_private_read": (
        "private data was read earlier in this session, and this could send it out"
    ),
    "protected": "it would change CIM's own records or settings",
    "mark_failed": "CIM could not note that private data is being read",
    "not_understood": "CIM could not read the agent's message",
    "check_failed": "CIM's own check failed",
}
# What the agent's own tools can do, until the user writes a rule for them. The names are the
# ones a rule uses: kind = "agent", name = "command".
_BUILT_IN: dict[str, tuple[Role, ...]] = {
    "read": (),
    "search": (),
    "write": ("changes",),
    "command": ("runs_code",),
    "fetch": ("sends", "brings_outside_text"),
    "web_search": ("sends", "brings_outside_text"),
    "other": ("runs_code",),  # a tool CIM does not know may do anything
}
_PACKS = frozenset("7z cp gzip rsync scp tar zip".split())
_SEARCHES = frozenset("egrep fgrep git grep rg".split())
_CIM_READS = frozenset("envelope events status verify-chain version".split())
_CIM_ADMIN = re.compile(r"\bcim(?:\.exe)?\s[^|;&\n]*\b(?:mcp-approve|approve|session|rules|hook)\b")
_REMOVES = re.compile(
    r"(?:^|[\s;|&(])(?:rm|mv|rmdir|chmod|chown|git\s+clean)\b|\s-(?:delete|exec|execdir)\b"
)
_PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY")
_LINE_START = re.compile(r"^((?:[A-Za-z]:)?[^:\n]+)(?::|$)", re.MULTILINE)
MOST_FILES = 5000  # how far a folder is searched before giving up


@dataclass(frozen=True)
class Answer:
    """`reason` is None when the step may go ahead. `marked_by` says what marked the session."""

    reason: str | None = None
    marked_by: str | None = None

    @property
    def held(self) -> bool:
        return self.reason is not None


def check(step: Step, store: Path) -> Answer:
    """Judge one step. May raise; the caller then holds the step (ADR-010, decision 5)."""
    mark = SessionMark(store)
    carried = CarriedFiles(store)
    marked_by: str | None = None
    try:
        policy = ApprovedRules(store).policy()
    except PolicyError:
        # The user's private folders are not known, so any read could be one of them.
        policy, marked_by = Policy(), "rules unreadable"
    cwd = step.cwd or os.getcwd()
    command = read_command(step.command, cwd) if step.command else None
    if step.when == "before" and _touches_cim(step, command, store, cwd):
        return Answer("protected")
    try:
        if step.when == "after":
            marked_by = marked_by or _private_output(step, command, policy, cwd)
        else:
            marked_by = marked_by or _private_input(step, command, policy, carried, cwd)
        if marked_by is not None:
            mark.mark("agent", step.name[:200], rule=marked_by[:200])
        if step.when != "before":
            return Answer(None, marked_by)
        marked = mark.read().marked
        reason = _judge(step, command, policy, marked)
        if reason is None and marked:
            written = step.paths if step.tool == "write" else command.written if command else ()
            if written:
                carried.add(os.path.join(cwd, os.path.expanduser(path)) for path in written)
    except (SessionError, sqlite3.Error, OSError):
        return Answer("mark_failed", marked_by)
    return Answer(reason, marked_by)


def _judge(step: Step, command: Command | None, policy: Policy, marked: bool) -> str | None:
    if step.tool == "own":
        return None
    if step.tool == "mcp":
        return None  # `cim proxy` or the gateway checks it, with the same rules and mark
    if command is None:
        places = (host_of(step.url) or "unknown",) if step.url else ()
        return _decide(policy, step.tool, places, marked)
    rule = find_rule(policy, "agent", "command")
    approved = rule.programs if rule is not None else ()
    for part in command.parts:
        if part.plain or part.program in approved:
            continue
        judged = policy
        if rule is not None and part.program == "curl" and part.places:
            # curl's options were read, so this part does nothing that its text does not show.
            sends_only = rule.model_copy(update={"roles": ("sends",)})
            judged = policy.model_copy(update={"rules": (sends_only,)})
        reason = _decide(judged, "command", part.places, marked)
        if reason is not None:
            return reason
    return None


def _decide(policy: Policy, tool: str, places: tuple[str, ...], marked: bool) -> str | None:
    if find_rule(policy, "agent", tool) is None:
        built_in = Rule(kind="agent", name=tool, roles=_BUILT_IN[tool])
        policy = policy.model_copy(update={"rules": (*policy.rules, built_in)})
        if not marked:
            return None  # without a rule from the user, a new website is not a reason to stop
    return decide(policy, Action("agent", tool, places=places), marked=marked).reason


def _private_input(
    step: Step, command: Command | None, policy: Policy, carried: CarriedFiles, cwd: str
) -> str | None:
    """What makes this step a private read: a pattern, or a note that a file carries data."""
    if step.tool == "write":
        return None  # it puts something in the file; nothing comes back to the agent
    paths = command.paths if command is not None else step.paths
    for path in paths:
        if pattern := private_match(policy, path, cwd=Path(cwd)):
            return pattern
    absolute = [os.path.join(cwd, os.path.expanduser(path)) for path in paths]
    if carried.first(absolute) is not None:
        return "written after a private read"
    if command is not None:
        for program, path in command.opened:
            if pattern := _folder_holds(policy, path, look_inside=program in _PACKS):
                return pattern
    elif step.tool == "search":
        for path in absolute:
            if pattern := _folder_holds(policy, path, look_inside=False):
                return pattern
    return None


def _private_output(step: Step, command: Command | None, policy: Policy, cwd: str) -> str | None:
    """A search names the files it found text in, and a private key says what it is."""
    if step.tool == "mcp":
        return None
    if _PRIVATE_KEY.search(step.output):
        return "private key in a result"
    searched = step.tool == "search" or (
        command is not None and any(part.program in _SEARCHES for part in command.parts)
    )
    if searched:
        names = dict.fromkeys(found.group(1) for found in _LINE_START.finditer(step.output))
        if len(names) > MOST_FILES:
            return "too many files to check"
        for name in names:
            if pattern := private_match(policy, name, cwd=Path(cwd)):
                return pattern
    return None


def _folder_holds(policy: Policy, path: str, *, look_inside: bool) -> str | None:
    """The private pattern of something inside this folder, such as ~/.ssh inside ~."""
    if not os.path.isdir(path):
        return None
    folder = os.path.realpath(path)
    names: list[str] = []
    for pattern in (*PRIVATE_PATHS, *policy.private_paths):
        if "/" not in pattern.replace("\\", "/"):
            names.append(pattern)
            continue
        fixed = re.split(r"[*?\[]", os.path.expanduser(pattern))[0]
        if on_every_drive(pattern):
            fixed = os.path.splitdrive(folder)[0] + fixed
        inside = os.path.realpath(fixed)
        if os.path.exists(inside) and _is_inside(folder, inside):
            return pattern
    if not look_inside:
        return None
    seen = 0
    for _root, _folders, files in os.walk(folder):
        for file in files:
            seen += 1
            if seen > MOST_FILES:
                return "too many files to check"
            for pattern in names:
                if fnmatchcase(file.casefold(), pattern.casefold()):
                    return pattern
    return None


def _is_inside(folder: str, path: str) -> bool:
    """Also right for two drives, where `os.path.commonpath` raises an error."""
    folder, path = os.path.normcase(folder), os.path.normcase(path)
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def _touches_cim(step: Step, command: Command | None, store: Path, cwd: str) -> bool:
    """Would the agent change what CIM relies on? Looking at it is allowed."""
    guarded = tuple(_guarded(store))
    if step.tool == "write":
        return any(_under(os.path.join(cwd, os.path.expanduser(p)), guarded) for p in step.paths)
    if command is None:
        return False
    if _CIM_ADMIN.search(step.command):
        return True
    if any(_under(path, guarded) for path in command.written):
        return True
    if _REMOVES.search(step.command):
        named = {os.path.realpath(p) for p in command.paths if not is_network_path(p)}
        if "git" in step.command or "find" in step.command:
            named.add(os.path.realpath(cwd))  # both use the current folder when none is named
        for item in guarded:
            if any(os.path.realpath(item).startswith(path + os.sep) for path in named):
                return True  # the folder that CIM's files are in
    looks_only = all(
        (part.plain and part.program not in {"chmod", "cp", "ln", "mv", "rm", "rmdir", "touch"})
        or (part.program == "cim" and _reads_only(step.command))
        for part in command.parts
    )
    return not looks_only and any(_under(path, guarded) for path in command.paths)


def _reads_only(text: str) -> bool:
    return all(verb in _CIM_READS for verb in re.findall(r"\bcim\s+([a-z-]+)", text))


def _guarded(store: Path) -> Iterator[str]:
    full = store.absolute()
    yield str(full)
    yield f"{full}-wal"
    yield f"{full}-shm"
    yield str(run_dir(full))
    # Not the rules file: the agent is asked to fill it in, and it is only a proposal (ADR-016).


def _under(path: str, guarded: Iterable[str]) -> bool:
    if is_network_path(path):
        return False  # following it would contact that host
    real = os.path.normcase(os.path.realpath(path))
    if re.search(r"[\\/]\.(?:claude[\\/]settings[^\\/]*\.json|cursor[\\/]hooks\.json)$", real):
        return True  # these files switch the hook itself off
    if os.path.basename(real) == "cim.toml":
        return True
    for item in guarded:
        base = os.path.normcase(os.path.realpath(item))
        if real == base or real.startswith(base + os.sep):
            return True
    return False
