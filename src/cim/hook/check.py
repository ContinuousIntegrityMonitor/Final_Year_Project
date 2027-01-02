"""Decide on one step of the agent, and mark the session when it reads private data.

The rules and the mark are the shared ones (`cim.common.policy`, `cim.common.session`), so a
key that the agent reads here also holds a call in `cim proxy`, and the other way round.

The order matters. A step that reads private data marks the session **before** it is allowed,
and the mark is read **after** that. So one command that both reads a key and sends it is held.
"""

from __future__ import annotations

import hashlib
import os
import re
import sqlite3
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Literal

from cim.common.approval import ApprovedRules
from cim.common.held import CAN_BE_APPROVED, HeldList, fingerprint
from cim.common.known import KEY_FILES, SECRET_NAME, SHORTEST_KEY, load_known
from cim.common.policy import (
    MOST_FILES,
    PRIVATE_PATHS,
    Action,
    PolicyError,
    decide,
    find_rule,
    linked_private,
    on_every_drive,
    private_match,
)
from cim.common.runtime import run_dir
from cim.common.schema.policy import Policy, Role, Rule
from cim.common.session import SessionError, SessionMark, marks_path
from cim.hook import plan, room
from cim.hook.carried import CarriedFiles
from cim.hook.command import Command, Part, host_of, is_network_path, read_command
from cim.hook.git import is_settings_file
from cim.hook.payload import Step

REASONS = {
    "no_rule": "no rule was approved for this",
    "changed": "it changed since it was approved",
    "new_place": "it contacts a website that was not approved",
    "send_after_private_read": (
        "private data was read earlier in this session, and this could send it out"
    ),
    "protected": "it would change CIM's own records or settings",
    "git_settings": ("it changes which programs git starts, or the address your code is pushed to"),
    "room_skipped": "a command ran outside the closed-off space that CIM had prepared for it",
    "room_failed": "CIM could not make a closed-off space for this command",
    "other_tool": "CIM can only check this command when it is run with the normal shell tool",
    "asked": "the agent asks to run this with the internet and with your files",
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
# What `git show` and `git log -p` print above the changes of a file.
_DIFF_NAME = re.compile(r"^(?:diff --git a/.+ b/|(?:---|\+\+\+) [ab]/)(.+)$", re.MULTILINE)
_ENVIRONMENT = re.compile(r"/proc/[^\s/]+/(?:task/[^\s/]+/)?environ\b")
_VARIABLE = re.compile(r"\$(?:env:|\{env:|\{)?([A-Za-z_]\w*)|%([A-Za-z_]\w*)%")
_LINE_START = re.compile(r"^((?:[A-Za-z]:)?[^:\n]+)(?::|$)", re.MULTILINE)


CARRIED = "written after a private read"
ASK = "CIM_ASK=1 "  # in front of a command: the agent needs the internet and the files
MOST_BYTES = 20_000_000


@dataclass(frozen=True)
class Answer:
    """`reason` is None when the step may go ahead. `marked_by` says what marked the session."""

    reason: str | None = None
    marked_by: str | None = None
    number: int | None = None  # in the list of steps that wait for the user
    command: str | None = None  # to run in place of the agent's own
    step: str = ""  # the digest under which it waits
    places: tuple[str, ...] = ()
    # Set when the step may go ahead and the report should know of it: "once" or "approved"
    # after a private read, "outside" when it brings in text from the internet.
    passed: Literal["once", "approved", "outside"] | None = None

    @property
    def held(self) -> bool:
        return self.reason is not None


def check(step: Step, store: Path, *, rooms: bool = False, watching: bool = False) -> Answer:
    """Judge one step. May raise; the caller then holds the step (ADR-010, decision 5).

    `rooms`: run what CIM cannot see through in a closed-off space (`cim.hook.room`).
    `watching`: nothing is held, so nothing has to wait for the user either.
    """
    mark = SessionMark(store)
    carried = CarriedFiles(store)
    marked_by: str | None = None
    try:
        rules = ApprovedRules(store)
        policy = rules.policy()
    except PolicyError:
        # The user's private folders are not known, so any read could be one of them.
        policy, marked_by = Policy(), "rules unreadable"
    cwd = step.cwd or os.getcwd()
    if step.command and (rewritten := plan.original(step.command, store)):
        text, job = rewritten
        if step.when == "before" and plan.prepared(text, job):
            return Answer()  # Cursor asks a second time, about the command that CIM just made
        step = replace(step, command=text, text=step.text.replace(step.command, text))
    asks = step.command.startswith(ASK)
    if asks:
        step = replace(step, command=step.command.removeprefix(ASK).lstrip())
    command = read_command(step.command, cwd) if step.command else None
    if step.when == "before" and _touches_cim(step, command, store, cwd):
        return Answer("protected")
    made: str | None = None
    once = False
    places = _places(step, command)
    try:
        if step.when == "after":
            skipped = rooms and plan.skipped(step, store)
            marked_by = marked_by or _private_output(step, command, policy, cwd)
            marked_by = marked_by or _known_key(step.output, cwd)
            if skipped:
                mark.mark("agent", step.name[:200], rule="ran without its room")
                return Answer("room_skipped", marked_by)
        else:
            marked_by = marked_by or _private_input(step, command, policy, carried, cwd)
            marked_by = marked_by or _known_key(step.text, cwd)
            if marked_by is None and command is not None:
                marked_by = _saved_by_git(command, carried, cwd)
        rooms = rooms and step.when == "before" and command is not None
        scripted = rooms and command is not None and _needs_room(command, policy, cwd)
        if scripted and marked_by is None and carried.inside(plan.project_of(cwd)):
            marked_by = CARRIED
        if marked_by is not None:
            mark.mark("agent", step.name[:200], rule=marked_by[:200])
        if step.when != "before":
            return Answer(None, marked_by)
        marks_time = room.changed(marks_path(store))
        state = mark.read()
        marked = state.marked
        in_room = scripted and step.can_change and not asks
        reason = _judge(step, command, policy, marked, cwd, in_room=in_room)
        if reason is None and asks:
            reason = "asked" if rooms else None
        if reason is None and scripted and not step.can_change and step.name == "Monitor":
            reason = "other_tool"
        if reason in CAN_BE_APPROVED and not watching:
            waits = HeldList(store)
            same = fingerprint("agent", step.name, step.given or step.command, cwd, _files(command))
            if waits.use(same, lambda: rules.approvals().steps.get(same)):
                reason, in_room, once = None, False, True
            else:
                shown = step.command or step.url or _short(step)
                number = waits.add(
                    "agent",
                    step.tool,
                    None,
                    reason=reason,
                    text=shown,
                    places=places,
                    marks=state.marks,
                    fingerprint=same,
                )
                return Answer(reason, marked_by, number, step=same, places=places)
        if reason is None and in_room:
            made = plan.into_room(
                step,
                store,
                policy,
                cwd=cwd,
                marks_time=marks_time,
                marked=marked,
                offline=command is not None and _only_local_git(command, policy),
            )
        if reason is None and marked:
            written = step.paths if step.tool == "write" else command.written if command else ()
            notes = [os.path.join(cwd, os.path.expanduser(path)) for path in written]
            if command is not None and any(part.saves for part in command.parts):
                notes.append(os.path.join(plan.project_of(cwd), ".git"))
            if notes:
                carried.add(notes)
    except plan.NoRoom:
        return Answer("room_failed", marked_by)
    except (SessionError, sqlite3.Error, OSError):
        return Answer("mark_failed", marked_by)
    passed: Literal["once", "approved", "outside"] | None = None
    if reason is None and marked and not in_room and _can_send(step, command):
        passed = "once" if once else "approved"
    elif reason is None and step.tool in ("fetch", "web_search"):
        passed = "outside"
    return Answer(reason, marked_by, command=made, places=places, passed=passed)


def _can_send(step: Step, command: Command | None) -> bool:
    if command is not None:
        return any(not part.plain and part.own != "local" for part in command.parts)
    return step.tool in ("fetch", "web_search", "other")


def _needs_room(command: Command, policy: Policy, cwd: str) -> bool:
    """Is there a part that can do something its text does not show?"""
    return any(not _shows_all(part, policy) for part in command.parts) and not all(
        _shows_all(part, policy) or part.program == "cim" for part in command.parts
    )


def _shows_all(part: Part, policy: Policy) -> bool:
    rule = find_rule(policy, "agent", "command")
    approved = rule.programs if rule is not None else ()
    known_send = part.program == "curl" and bool(part.places)
    return part.plain or part.program in approved or bool(part.own) or known_send


def _only_local_git(command: Command, policy: Policy) -> bool:
    return all(_shows_all(part, policy) or part.local_git for part in command.parts)


def _saved_by_git(command: Command, carried: CarriedFiles, cwd: str) -> str | None:
    """Sending saved versions that were made after a private read: one of them can hold it."""
    if any(part.own == "network" and part.program == "git" for part in command.parts):
        if carried.first([os.path.join(plan.project_of(cwd), ".git")]) is not None:
            return CARRIED
    return None


def _files(command: Command | None) -> list[str]:
    """What is in the files that the command names, so a yes does not cover a changed script."""
    found = []
    for path in sorted(command.paths) if command is not None else ():
        try:
            if os.path.isfile(path) and os.path.getsize(path) <= MOST_BYTES:
                found.append(hashlib.sha256(Path(path).read_bytes()).hexdigest())
            elif os.path.isfile(path):
                found.append(f"{os.stat(path).st_size} {os.stat(path).st_mtime_ns}")
        except (OSError, ValueError):
            continue
    return found


def _places(step: Step, command: Command | None) -> tuple[str, ...]:
    named = [host_of(step.url)] if step.url else []
    for part in command.parts if command is not None else ():
        named += part.places
    return tuple(dict.fromkeys(place for place in named if place))


def _short(step: Step) -> str:
    return "\n".join([*step.paths, step.text]) if step.tool != "write" else step.text


def _judge(
    step: Step, command: Command | None, policy: Policy, marked: bool, cwd: str, *, in_room: bool
) -> str | None:
    if step.tool == "own":
        return None
    if step.tool == "mcp":
        return None  # `cim proxy` or the gateway checks it, with the same rules and mark
    if step.tool == "write" and any(is_settings_file(os.path.join(cwd, p)) for p in step.paths):
        return "git_settings"
    if command is None:
        places = (host_of(step.url) or "unknown",) if step.url else ()
        return _decide(policy, step.tool, places, marked)
    rule = find_rule(policy, "agent", "command")
    approved = rule.programs if rule is not None else ()
    if any(part.changes_git and part.program not in approved for part in command.parts):
        return "git_settings"
    if any(is_settings_file(path) for path in command.written):
        return "git_settings"
    for part in command.parts:
        if part.plain or part.program in approved or part.own == "local":
            continue
        judged = policy
        if rule is not None and part.program == "curl" and part.places:
            # curl's options were read, so this part does nothing that its text does not show.
            sends_only = rule.model_copy(update={"roles": ("sends",)})
            judged = policy.model_copy(update={"rules": (sends_only,)})
        # A room has no internet after a private read. What only sends is of no use in there,
        # so the user is asked about it instead.
        careful = marked and not (in_room and not part.sends)
        reason = _decide(judged, "command", part.places, careful)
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
        return CARRIED
    if linked_private(policy, absolute, cwd) is not None:
        return "second name of a private file"
    if command is not None:
        if _ENVIRONMENT.search(step.command):
            return "keys in a program's environment"
        for found in _VARIABLE.finditer(step.command):
            name = found[1] or found[2]
            if SECRET_NAME.search(name) and os.environ.get(name):
                return f"uses the key in {name}"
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
    if command is not None and any(part.program == "git" for part in command.parts):
        for found in _DIFF_NAME.finditer(step.output):
            if pattern := private_match(policy, found[1], cwd=Path(cwd)):
                return pattern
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


def _known_key(text: str, cwd: str) -> str | None:
    """A key that CIM knows, in what the agent wrote or got back: it has been read by now."""
    if len(text) < SHORTEST_KEY:
        return None
    label = load_known(
        files=[os.path.join(cwd, os.path.expanduser(name)) for name in KEY_FILES]
    ).find(text)
    return f"known key from {label}"[:200] if label is not None else None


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
