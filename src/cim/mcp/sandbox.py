"""Start a local MCP server inside a sandbox (T-29 part 3, ADR-018).

The sandbox is `srt` (https://github.com/anthropic-experimental/sandbox-runtime). CIM writes
its settings from the rules the user approved. The server can then reach only:

- the system's own programs, the approved copy of its files, and a folder of its own;
- the approved folders, without the private files in them. It may write there only when a
  rule of that server says it changes things;
- the approved websites.

It does not get CIM's environment, only the variables named in `cim.toml`. A key is never
given to it at all: it sees a placeholder, and `srt` puts the real key in when the request
goes to a website that key belongs to.

Without `srt`, or with settings `srt` does not accept, the server does not start.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cim.common.policy import PRIVATE_PATHS
from cim.common.schema.policy import Policy

SYSTEM_FOLDERS = ("/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/etc")
SAFE_ENV = ("PATH", "LANG", "LC_ALL", "LC_CTYPE", "TZ", "TERM", "USER", "LOGNAME")
PROBE_S = 20.0
_WILD = frozenset("*?[")


class SandboxError(RuntimeError):
    """The server must not start. The message says why."""


@dataclass(frozen=True)
class Key:
    """A key the server needs, and the only websites it may be sent to."""

    env: str
    websites: tuple[str, ...]


@dataclass(frozen=True)
class Launch:
    """What to hand to `subprocess.Popen`."""

    command: list[str]
    env: dict[str, str]
    cwd: Path
    probe: list[str]  # the same sandbox around `true`: does it start at all?


@dataclass(frozen=True)
class Program:
    """The approved server: where its copy is and how it starts."""

    server_id: str
    folder: Path
    command: tuple[str, ...]
    needs: tuple[Path, ...] = ()  # more folders it cannot start without, such as a runtime
    env: tuple[str, ...] = ()
    keys: tuple[Key, ...] = ()


def settings(
    policy: Policy,
    program: Program,
    *,
    own_folder: Path,
    more_reads: Sequence[Path] = (),
    store: Path | None = None,
) -> dict[str, Any]:
    """The `srt` settings for one server. Everything not listed is closed."""
    rules = [rule for rule in policy.rules if rule.kind == "mcp" and rule.name == program.server_id]
    websites = sorted({site for rule in rules for site in rule.websites})
    if "*" in websites:
        raise SandboxError(
            "a rule allows every website, and the sandbox cannot: list the websites it needs"
        )
    reads = {_real(folder) for rule in rules for folder in rule.folders}
    writes = {_real(folder) for rule in rules if "changes" in rule.roles for folder in rule.folders}
    if store is not None:
        for folder in sorted(reads):
            if _real(store).is_relative_to(folder):
                raise SandboxError(f"{folder} holds CIM's own records; move the store out of it")
    needed = {_runtime(program), *map(_real, program.needs), *map(_real, more_reads)}
    allowed = {program.folder, own_folder, *needed, *reads}
    network: dict[str, Any] = {
        "allowedDomains": websites,
        "deniedDomains": [],
        "strictAllowlist": True,
    }
    found: dict[str, Any] = {
        "network": network,
        "filesystem": {
            "denyRead": ["/", *_private(policy, reads)],
            "allowRead": [*_existing(SYSTEM_FOLDERS), *sorted(map(str, allowed))],
            "allowWrite": sorted(map(str, {own_folder, *writes})),
            "denyWrite": [],
        },
    }
    if program.keys:
        for key in program.keys:
            closed = sorted(set(key.websites) - set(websites))
            if closed or not key.websites:
                named = ", ".join(closed) or "no website"
                raise SandboxError(f"{key.env} is for {named}, which no rule approves")
        network["tlsTerminate"] = {}  # srt has to see the request to put the key in
        found["credentials"] = {
            "envVars": [
                {"name": key.env, "mode": "mask", "injectHosts": list(key.websites)}
                for key in program.keys
            ]
        }
    return found


def environment(
    program: Program, own_folder: Path, runtime: Path, env: Mapping[str, str]
) -> dict[str, str]:
    """The variables `srt` starts with. It hides the keys before the server sees them."""
    missing = [key.env for key in program.keys if not env.get(key.env)]
    if missing:
        raise SandboxError(f"not set: {', '.join(missing)}")
    wanted = {*SAFE_ENV, *program.env, *(key.env for key in program.keys)}
    return {
        **{name: env[name] for name in sorted(wanted) if name in env},
        "HOME": str(own_folder),
        "TMPDIR": str(runtime),  # srt's own sockets
        "CLAUDE_CODE_TMPDIR": str(own_folder / "tmp"),  # what srt gives the server as TMPDIR
    }


@contextmanager
def sandboxed(
    policy: Policy,
    program: Program,
    *,
    store: Path,
    env: Mapping[str, str] | None = None,
) -> Iterator[Launch]:
    """The command that starts `program` in its sandbox. Its temporary files end with the block."""
    source = os.environ if env is None else env
    srt = shutil.which("srt", path=source.get("PATH"))
    if srt is None:
        raise SandboxError(
            "srt is not installed, so the server cannot be sandboxed "
            "(npm install -g @anthropic-ai/sandbox-runtime)"
        )
    own_folder = _real(Path(f"{store}.homes") / program.server_id)
    (own_folder / "tmp").mkdir(parents=True, exist_ok=True, mode=0o700)
    # Short names under /tmp: the path of a socket may have at most 108 characters.
    with (
        tempfile.TemporaryDirectory(prefix="cim-", dir="/tmp") as sockets,
        tempfile.TemporaryDirectory(prefix="cim-", dir="/tmp") as private,
    ):
        # srt's helper programs have to be visible inside too.
        package = Path(srt).resolve().parent.parent
        body = settings(
            policy,
            program,
            own_folder=own_folder,
            more_reads=(Path(sockets), package),
            store=store,
        )
        path = Path(private) / "settings.json"
        path.write_text(json.dumps(body, indent=2), encoding="utf-8")
        # Linux: the server is stopped with CIM, even when CIM is killed and cannot stop it.
        setpriv = shutil.which("setpriv")
        start = [
            *([setpriv, "--pdeathsig", "TERM", "--"] if setpriv else []),
            *(srt, "--settings", str(path), "-c"),
        ]
        yield Launch(
            # srt hands the command to a shell, so it is quoted here.
            command=[*start, shlex.join(program.command)],
            probe=[*start, "true"],
            env=environment(program, own_folder, Path(sockets), source),
            cwd=program.folder,
        )


def why_no_sandbox(launch: Launch) -> str | None:
    """What `srt` says when it cannot start on this computer. None when it can.

    Its exit code is also the server's, so only trying again without the server tells them apart.
    """
    try:
        done = subprocess.run(
            launch.probe,
            env=launch.env,
            cwd=launch.cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            timeout=PROBE_S,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return str(exc)
    if done.returncode == 0:
        return None
    said = done.stderr.strip().splitlines()
    return said[-1] if said else f"srt ended with code {done.returncode}"


def _runtime(program: Program) -> Path:
    """What the first word of the command needs: Python's or Node's own folder."""
    found = shutil.which(program.command[0])
    if found is None:
        raise SandboxError(f"no such program: {program.command[0]}")
    real = Path(found).resolve()
    if real.is_relative_to(program.folder):
        return program.folder
    prefix = real.parent.parent
    home = Path.home().resolve()
    # ~/.local/bin and ~/bin are shared by many programs, and beside them are private files.
    shared = real.parent.name != "bin" or prefix == home / ".local" or home.is_relative_to(prefix)
    return real if shared else prefix


def _private(policy: Policy, reads: set[Path]) -> list[str]:
    """The private files inside the approved folders."""
    hidden = set()
    for pattern in (*PRIVATE_PATHS, *policy.private_paths):
        if "/" not in pattern:
            hidden |= {f"{folder}/**/{pattern}" for folder in reads if folder.is_dir()}
            continue
        base = os.path.expanduser(pattern.removesuffix("/*"))
        if _WILD.isdisjoint(base):
            place = _real(base)
            # A rule that names the private folder itself, or one inside it, opens it.
            if any(place != folder and place.is_relative_to(folder) for folder in reads) and (
                place.exists()
            ):
                hidden.add(str(place))
        else:
            hidden.add(base)
    return sorted(hidden)


def _existing(paths: Sequence[str]) -> list[str]:
    return [path for path in paths if os.path.exists(path)]


def _real(path: str | Path) -> Path:
    return Path(os.path.realpath(os.path.expanduser(path)))
