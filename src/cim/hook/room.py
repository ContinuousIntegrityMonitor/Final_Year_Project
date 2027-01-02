"""Run one command in a closed-off space: private files or the internet, never both (ADR-019).

The hook cannot see what a script does. So it does not guess. It puts this program in front of
the command, and this program starts it with `bwrap`, which every Linux sandbox of this kind
uses. The **job** file says how:

- after private data was read: no internet at all. The script can use everything that was read.
- before that: the internet works, but private files are empty and keys are taken out of the
  environment. So a script that looks for a key by itself finds nothing to send.

It is started for every such command and must be quick, so it loads the standard library only.
It is run as a file, never imported by the command: the command cannot change it, because
nothing outside the project can be written from a room.
"""

from __future__ import annotations

import json
import os
import re
import select
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

NOT_RUN = 126  # the shell's number for "found, but could not be started"
LOOK_S = 0.1  # how often an open room looks whether private data was read meanwhile
# Settings of the agents and of CIM. A script must not switch CIM off from inside a room.
GUARDED = (
    ".claude/settings.json",
    ".claude/settings.local.json",
    ".cursor/hooks.json",
    "cim.toml",
)
_MACHINES = {"x86_64": (0xC000003E, 41), "aarch64": (0xC00000B7, 198)}  # and its `socket` call
# IPv4, IPv6 and asking the system for its network cards. Others, such as the sockets of Docker,
# tmux or the desktop, reach programs outside the room that would act for the script.
_SOCKETS = (2, 10, 16)
_IO_URING = 425  # opens sockets without the call above


def main(argv: list[str]) -> int:
    job_file = Path(argv[0])
    try:
        job = json.loads(job_file.read_text("utf-8"))
        job_file.unlink()  # one permission, one run. The hook also sees that it was used
    except (OSError, ValueError):
        return _refuse("this command was already run, or CIM did not prepare it")
    if argv[1:] != [job["command"]]:
        return _refuse("the command is not the one that CIM looked at")
    if job["watch"] and _marked(job):
        return _refuse("private data was read in the meantime. Run the command again")
    spare = tempfile.mkdtemp(prefix="cim-room-")
    started = time.time()
    git_before = _git_settings(job)
    try:
        code, stopped = _run(job, spare)
    finally:
        shutil.rmtree(spare, ignore_errors=True)
    problem = _tidy(job, started, git_before)
    if stopped:
        _say("stopped this command, because private data was read while it could use the internet")
    elif code != 0 and not job["internet"]:
        _say(
            f"ran this without the internet, because {job['why']}. If that is why it failed, "
            "run the same command again with CIM_ASK=1 in front. The user is then asked at the "
            "end. Go on with the rest"
        )
    elif code != 0:
        also = f". All of {', '.join(job['drives'])} is hidden too" if job["drives"] else ""
        _say(
            f"ran this with the internet and without private files, such as .env and keys{also}. "
            "If that is why it failed, run the same command again with CIM_ASK=1 in front. The "
            "user is then asked at the end. Go on with the rest"
        )
    return problem or code


def _run(job: dict[str, Any], spare: str) -> tuple[int, bool]:
    rules = os.memfd_create("rules")
    os.write(rules, _filter(os.uname().machine))
    os.lseek(rules, 0, os.SEEK_SET)
    empty = os.path.join(spare, "empty")
    Path(empty).touch()
    words = [job["bwrap"], *_mounts(job, empty), "--seccomp", str(rules), "--", *job["shell"]]
    env = {
        name: value
        for name, value in os.environ.items()
        if not (job["hide_keys"] and re.search(job["key_names"], name))
    }
    if not job["internet"]:
        # These programs stop when they cannot write to their usual place for spare copies.
        for name in ("XDG_CACHE_HOME", "UV_CACHE_DIR", "npm_config_cache", "PIP_CACHE_DIR"):
            env[name] = spare
    child = subprocess.Popen([*words, job["command"]], env=env, pass_fds=[rules])
    os.close(rules)
    for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(number, lambda *_: child.kill())  # everything in the room ends with it
    ended = os.pidfd_open(child.pid)
    marks, seen = Path(job["marks"]), job["marks_time"]
    while not select.select([ended], [], [], LOOK_S if job["watch"] else None)[0]:
        now = changed(marks)
        if now != seen:
            seen = now
            if _marked(job):
                child.kill()
                child.wait()
                return NOT_RUN, True
    code = child.wait()
    return (128 - code if code < 0 else code), False


def _mounts(job: dict[str, Any], empty: str) -> Iterator[str]:
    """Everything can be seen and nothing can be written, except what the job names."""
    yield from ("--ro-bind", "/", "/", "--dev", "/dev", "--unshare-pid", "--proc", "/proc")
    yield from ("--unshare-ipc", "--die-with-parent", "--new-session", "--chdir", job["cwd"])
    if not job["internet"]:
        yield "--unshare-net"
    for drive in job["drives"]:
        yield from ("--tmpfs", drive)
    for path in job["write"]:
        if os.path.isdir(path):
            yield from ("--bind", path, path)
    for path in job["hide"]:
        if is_in(path, job["drives"]) and not is_in(path, job["write"]):
            continue  # not there any more
        if os.path.isdir(path):
            yield from ("--tmpfs", path, "--remount-ro", path)
        elif os.path.exists(path):
            yield from ("--ro-bind", empty, path)
    for path in _guarded(job):
        if os.path.exists(path):
            yield from ("--ro-bind", path, path)
    for drive in job["drives"]:
        yield from ("--remount-ro", drive)  # last: the project had to be put back in it first


def is_in(path: str, folders: list[str]) -> bool:
    return any(f"{path}/".startswith(f"{folder}/") for folder in folders)


def _guarded(job: dict[str, Any]) -> list[str]:
    places = dict.fromkeys((job["project"], job["cwd"]))
    return [os.path.join(place, name) for place in places for name in GUARDED]


def _filter(machine: str) -> bytes:
    """Rules for the kernel, in its own format: which calls a program in the room may make."""
    own, socket_call = _MACHINES[machine]
    load, equal, at_least, answer = 0x20, 0x15, 0x35, 0x06
    allow, refuse, stop = 0x7FFF0000, 0x00050001, 0x80000000
    kinds = len(_SOCKETS)
    steps = [
        (load, 0, 0, 4),
        (equal, 1, 0, own),
        (answer, 0, 0, stop),  # a program for another processor has other call numbers
        (load, 0, 0, 0),
        (at_least, 0, 1, 0x40000000),
        (answer, 0, 0, refuse),
        (equal, 0, 1, _IO_URING),
        (answer, 0, 0, refuse),
        (equal, 1, 0, socket_call),
        (answer, 0, 0, allow),
        (load, 0, 0, 16),
        *((equal, kinds - at, 0, kind) for at, kind in enumerate(_SOCKETS)),
        (answer, 0, 0, refuse),
        (answer, 0, 0, allow),
    ]
    return b"".join(struct.pack("HBBI", *step) for step in steps)


def _tidy(job: dict[str, Any], started: float, git_before: bytes | None) -> int:
    """After the command: note what it wrote, and undo what would switch CIM off."""
    for path in _guarded(job):
        if path not in job["there"] and os.path.exists(path):
            os.replace(path, f"{path}.stopped-by-cim")
            _say(f"moved {path} away: it can switch CIM off, and only the user may add it")
    if git_before is not None and _git_settings(job) != git_before:
        _load(job)
        from cim.hook.git import starts_programs

        if starts_programs(job["project"]) and not job["git_starts"]:
            Path(job["git"]).write_bytes(git_before)
            _say("put .git/config back: the command made git start a program")
    if not job["note_files"]:
        return 0
    _load(job)
    from cim.hook.carried import CarriedFiles

    try:
        CarriedFiles(Path(job["store"])).add(_written(job, started))
    except Exception as exc:  # noqa: BLE001 - the session stays marked, a later one would not
        _say(f"could not note which files this command wrote ({type(exc).__name__})")
        return NOT_RUN
    return 0


def _written(job: dict[str, Any], started: float) -> Iterator[str]:
    """Every file that changed in the places the command could write to."""
    waiting = list(job["write"])
    while waiting:
        try:
            entries = list(os.scandir(waiting.pop()))
        except OSError:
            continue
        for entry in entries:
            try:
                if entry.is_dir(follow_symlinks=False):
                    if entry.name == ".git":
                        about = os.stat(os.path.join(entry.path, "objects"))
                        if about.st_mtime >= started - 1:
                            yield entry.path  # new versions were saved there
                    else:
                        waiting.append(entry.path)
                elif entry.is_file(follow_symlinks=False):
                    if entry.stat(follow_symlinks=False).st_ctime >= started - 0.05:
                        yield entry.path
            except OSError:
                continue


def _git_settings(job: dict[str, Any]) -> bytes | None:
    try:
        return Path(job["git"]).read_bytes() if job["git"] else None
    except OSError:
        return None


def changed(path: Path) -> int:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return 0


def _marked(job: dict[str, Any]) -> bool:
    """Ask CIM itself. That takes a moment to load, so only after the file has changed."""
    if changed(Path(job["marks"])) == job["marks_time"]:
        return False
    _load(job)
    from cim.common.session import SessionMark

    return SessionMark(Path(job["store"]), job["session"]).read().marked


def _load(job: dict[str, Any]) -> None:
    sys.path[:] = job["python_path"]


def _say(text: str) -> None:
    print(f"CIM {text}.", file=sys.stderr)


def _refuse(text: str) -> int:
    _say(f"did not run this: {text}")
    return NOT_RUN


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
