"""Which room a command runs in, and what it can see there (T-24, ADR-019).

This is the hook's half. It writes a job file and puts `cim.hook.room` in front of the command.
Loading the rules and looking for private files happens here, where CIM is loaded anyway.
"""

from __future__ import annotations

import glob
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import uuid
from collections.abc import Iterator
from contextlib import suppress
from pathlib import Path

from cim.common.held import HeldList
from cim.common.known import SECRET_NAME
from cim.common.policy import PRIVATE_PATHS, private_inside
from cim.common.runtime import run_dir
from cim.common.schema.policy import Policy
from cim.common.session import marks_path, session_name
from cim.hook import room
from cim.hook.carried import CarriedFiles
from cim.hook.git import starts_programs
from cim.hook.payload import Step

OLD_S = 24 * 3600
STARTS_S = 2.0  # a command in the background tells the agent "started" before it has started
# Places where programs keep spare copies. An open room may write there, a closed one not: a
# file left there could carry private data into an open room later.
_SPARE = (
    ".cache .npm .yarn .pnpm-store .bun .deno .cargo .rustup .gradle .m2 .nuget .conda .node-gyp "
    "go .local/share .local/state Library/Caches"
).split()
# Private for a script with the internet, although reading them by name is not held: what was
# said in earlier chats, passwords in a browser, and everything typed in a terminal.
_ALSO_HIDDEN = (
    "~/.claude ~/.claude.json ~/.cursor ~/.codex ~/.bash_history ~/.zsh_history ~/.python_history "
    "~/.psql_history ~/.mysql_history ~/.password-store ~/.local/share/keyrings ~/.mozilla "
    "~/.config/google-chrome ~/.config/chromium ~/.config/BraveSoftware ~/.thunderbird "
    "~/.pgpass ~/.my.cnf ~/.config/op ~/.terraform.d ~/.config/rclone"
).split()
_SHELLS = ("bash", "zsh")


class NoRoom(RuntimeError):
    """A room was asked for and cannot be made here. The command must not run."""


def available() -> str | None:
    """The full path of `bwrap`, when this system can make a room."""
    if not sys.platform.startswith("linux") or os.uname().machine not in room._MACHINES:
        return None
    return shutil.which("bwrap")


def project_of(cwd: str) -> str:
    """The folder the agent works in: what the agent says, or else the whole repository."""
    named = os.environ.get("CLAUDE_PROJECT_DIR", "")
    here = os.path.realpath(cwd)
    if named and (here + os.sep).startswith(os.path.realpath(named).rstrip(os.sep) + os.sep):
        return os.path.realpath(named)
    for folder in (Path(here), *Path(here).parents):
        if (folder / ".git").exists():
            return str(folder)
    return here


def into_room(
    step: Step,
    store: Path,
    policy: Policy,
    *,
    cwd: str,
    marks_time: int,
    marked: bool,
    offline: bool = False,
) -> str:
    """The command to run in place of the agent's. Raises NoRoom, OSError or sqlite3.Error.

    `marks_time` is when the session file last changed, looked up before the mark was read.
    """
    bwrap = available()
    if bwrap is None:
        raise NoRoom("bwrap is not installed, or this is not Linux")
    store = store.absolute()
    project = project_of(cwd)
    home = os.path.expanduser("~")
    own = [str(run_dir(store)), *(f"{store}{end}" for end in ("", "-wal", "-shm"))]
    write = [project, "/tmp", "/var/tmp", os.environ.get("TMPDIR", "/tmp")]
    hide = list(own)
    drives: list[str] = []
    git = os.path.join(project, ".git", "config")
    why = "private data was read earlier" if marked else "git needs none for this"
    closed = marked
    if not marked:
        drives, homes = _windows(home, project)
        private = list(_private(policy, project, store, homes))
        hide += private
        if HeldList(store).waiting():
            private += own  # the texts that wait are in there; the rest of it is not private
        left = (p for p in private if room.is_in(p, [project]) or not room.is_in(p, drives))
        if any(_has_other_spelling(path) for path in left):
            closed = True
            why = "this disk ignores capital letters, so a private file stays readable"
        else:
            write += [os.path.join(home, name) for name in _SPARE]
    job = {
        "command": step.command,
        "bwrap": bwrap,
        "shell": _shell(),
        "cwd": os.path.realpath(cwd),
        "project": project,
        "internet": not closed and not offline,
        "why": why,
        "write": [path for path in dict.fromkeys(write) if os.path.isdir(path)],
        "drives": drives,
        "hide": [path for path in dict.fromkeys(hide) if os.path.exists(path)],
        "there": [
            path
            for folder in dict.fromkeys((project, os.path.realpath(cwd)))
            for name in room.GUARDED
            if os.path.exists(path := os.path.join(folder, name))
        ],
        "hide_keys": not marked,
        "key_names": SECRET_NAME.pattern,
        "watch": not closed,
        "note_files": closed,
        "store": str(store),
        "session": session_name(),
        "marks": str(marks_path(store)),
        "marks_time": marks_time,
        "git": git if os.path.isfile(git) else "",
        "git_starts": starts_programs(project),
        "python_path": sys.path,
    }
    folder = _folder(store)
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.json"):
        if time.time() - old.stat().st_mtime > OLD_S:
            old.unlink(missing_ok=True)
    file_name = folder / f"{_job_name(step.call)}.json"
    with open(os.open(file_name, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600), "w") as file:
        json.dump(job, file)
    # -I and -S: nothing in the project can change what Python loads, and it starts quickly.
    return shlex.join([sys.executable, "-I", "-S", room.__file__, str(file_name), step.command])


def original(command: str, store: Path) -> tuple[str, Path] | None:
    """The agent's own words and the job file, when this is a command that CIM rewrote."""
    if room.__file__ not in command:
        return None
    try:
        words = shlex.split(command)
    except ValueError:
        return None
    if words[:4] != [sys.executable, "-I", "-S", room.__file__] or len(words) != 6:
        return None
    path = Path(words[4])
    return (words[5], path) if path.parent == _folder(store.absolute()) else None


def prepared(command: str, job: Path) -> bool:
    """Is this exactly what the hook itself made, and not used yet?"""
    try:
        return bool(json.loads(job.read_text("utf-8"))["command"] == command)
    except (OSError, ValueError, KeyError):
        return False


def skipped(step: Step, store: Path) -> bool:
    """After a step: did the command run without its room? Its job file is then still there."""
    if not step.call:
        return False
    job = _folder(store.absolute()) / f"{_job_name(step.call)}.json"
    end = time.monotonic() + STARTS_S
    while job.exists():
        if time.monotonic() > end:
            job.unlink(missing_ok=True)
            return True
        time.sleep(0.02)
    return False


def _folder(store: Path) -> Path:
    return run_dir(store) / "room"


def _job_name(call: str) -> str:
    return hashlib.sha256(call.encode()).hexdigest()[:32] if call else uuid.uuid4().hex


def _shell() -> list[str]:
    own = os.environ.get("SHELL", "")
    name = own if os.path.basename(own) in _SHELLS and os.path.isfile(own) else "/bin/bash"
    return [name, "-c"]


def _windows(
    home: str, project: str, mounts: str = "/proc/self/mounts"
) -> tuple[list[str], list[str]]:
    """Under WSL: the drives with Windows users, to hide as a whole, and the homes to search.

    Searching a Windows drive from Linux takes half a second, and its folders can be reached by
    other spellings (`/mnt/c/USERS`). Hiding the drive needs neither: nothing on it can be seen,
    also not a file that comes later. The project is put back in the room.
    """
    found = set(glob.glob("/mnt/[a-z]"))
    with suppress(OSError):
        for line in Path(mounts).read_text("utf-8", "replace").splitlines():
            source, _, rest = line.partition(" ")
            if re.match(r"[A-Za-z]:", source):
                found.add(
                    re.sub(r"\\([0-7]{3})", lambda code: chr(int(code[1], 8)), rest.split()[0])
                )
    drives, homes = [], [home]
    for drive in sorted(found):
        if not os.path.isdir(os.path.join(drive, "Users")):
            continue
        if room.is_in(os.path.realpath(home), [drive]) or room.is_in(drive, [project]):
            homes += glob.glob(os.path.join(glob.escape(drive), "Users", "*"))  # programs need it
        else:
            drives.append(drive)
    return drives, homes


def _has_other_spelling(path: str) -> bool:
    """On a Windows disk ".ENV" is the same file, and a room hides only the name it is given."""
    folder, name = os.path.split(path)
    other = os.path.join(folder, name.swapcase())
    try:
        return other != path and os.path.samefile(path, other)
    except OSError:
        return False


def _private(policy: Policy, project: str, store: Path, homes: list[str]) -> Iterator[str]:
    """Everything private that is on this computer now: a script with the internet sees none."""
    for home in homes:
        for pattern in (*PRIVATE_PATHS, *_ALSO_HIDDEN, *policy.private_paths):
            if not pattern.startswith("~"):
                continue
            yield from _matches(os.path.join(home, pattern.partition("/")[2]), project)
    for pattern in policy.private_paths:
        if os.path.isabs(pattern):
            yield from _matches(pattern, project)
    yield from private_inside(policy, project, skip=_NOT_THE_USERS)
    carried = CarriedFiles(store)
    yield from (path for path in carried.every() if os.path.basename(path) != ".git")
    saved = os.path.join(project, ".git", "objects")
    if os.path.isdir(saved) and (
        carried.first([os.path.dirname(saved)]) or _in_history(policy, project, store)
    ):
        yield saved


# Programs of others. A certificate (*.pem) in there is public, and programs need it.
_NOT_THE_USERS = frozenset({"node_modules", ".git", ".venv", "venv", "site-packages"})


def _matches(pattern: str, project: str) -> Iterator[str]:
    """The files of one pattern. A whole folder is hidden at once, also what comes into it."""
    if pattern.endswith("/*") and not re.search(r"[*?\[]", pattern[:-2]):
        pattern = pattern[:-2]
    for path in glob.iglob(pattern, include_hidden=True):
        real = os.path.realpath(path)
        if not f"{project}/".startswith(f"{real}/"):  # never the folder the agent works in
            yield real


def _in_history(policy: Policy, project: str, store: Path) -> bool:
    """Was a private file ever saved in git? It is then still there, also when it was deleted."""
    names = [name for name in (*PRIVATE_PATHS, *policy.private_paths) if "/" not in name]
    base = ["git", "-C", project, "-c", "core.fsmonitor=false", "-c", "core.pager=cat"]
    env = {**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_OPTIONAL_LOCKS": "0"}
    try:
        refs = subprocess.run([*base, "for-each-ref"], capture_output=True, timeout=5, env=env)
        head = subprocess.run([*base, "rev-parse", "HEAD"], capture_output=True, timeout=5, env=env)
        now = hashlib.sha256(repr((project, names, refs.stdout, head.stdout)).encode()).hexdigest()
        note = _folder(store) / "history"
        known = note.read_text("utf-8").split() if note.is_file() else []
        if known[:1] == [now]:
            return known[1] == "yes"
        specs = [f":(glob,icase)**/{name}" for name in names]
        ask = [*base, "log", "--all", "--format=%h", "-1", "--", *specs]
        found = subprocess.run(ask, capture_output=True, timeout=10, env=env)
        answer = found.returncode != 0 or bool(found.stdout.strip())
        if head.returncode != 0 and not refs.stdout:
            answer = False  # nothing was saved yet
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text(f"{now} {'yes' if answer else 'no'}", "utf-8")
        return answer
    except (OSError, subprocess.TimeoutExpired):
        return True
