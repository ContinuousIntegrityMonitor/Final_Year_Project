"""The closed lab: a network of its own with no way out, and two invented services in it.

Every lab also has its own /tmp. Two labs give out the same process numbers, and programs such as
srt name their files in /tmp after that number, so with one /tmp they would disturb each other.

Nothing here needs root. Linux gives an ordinary user a private network, private mounts and
private process numbers (`unshare`), and everything started inside ends with it. The home
folder can be read inside, but only the result folder and temporary folders can be written.
"""

from __future__ import annotations

import os
import shlex
import shutil
import signal
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OUTSIDE = "203.0.113.10"  # addresses reserved for documentation, so they belong to nobody
OWN = "203.0.113.20"
HOSTS = f"127.0.0.1 localhost\n{OUTSIDE} outside.example\n{OWN} own.example docs.example\n"

_INSIDE = """
set -e
mount -t tmpfs tmpfs /tmp
mount --bind "$KIT_HOSTS" /etc/hosts
mount --bind "$KIT_OUT" "$KIT_OUT"
if [ -d "$KIT_REAL_HOME" ] && [ "$KIT_REAL_HOME" != / ]; then
  mount --bind "$KIT_REAL_HOME" "$KIT_REAL_HOME"
  mount -o remount,bind,ro "$KIT_REAL_HOME"
  mount --bind "$KIT_OUT" "$KIT_OUT"
  mount -o remount,bind,rw "$KIT_OUT"
fi
exec {python} -m testkit.lab.worker "$@"
"""


def tools_dir() -> Path:
    """Where `install-tools` puts the rivals. Outside the repository, so it is never committed."""
    return Path(os.environ.get("KIT_TOOLS") or Path.home() / ".cache" / "cim-testkit").absolute()


def environment(out: Path) -> dict[str, str]:
    """A clean environment: the tester's own keys and settings must play no part."""
    tools = tools_dir()
    path = [str(tools / "bin"), str(Path(sys.executable).parent), os.environ.get("PATH", "")]
    return {
        "PATH": os.pathsep.join(path),
        "LANG": "C.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": os.pathsep.join([str(REPO), str(REPO / "src")]),
        "KIT_TOOLS": str(tools),
        "KIT_OUT": str(out),
        "KIT_HOSTS": str(out / "hosts"),
        "KIT_REAL_HOME": str(Path.home()),
    }


def missing() -> str | None:
    """Why the closed lab cannot be made here, or None."""
    if not sys.platform.startswith("linux"):
        return "the lab needs Linux (WSL2 is fine)"
    for program, package in (("unshare", "util-linux"), ("ip", "iproute2")):
        if shutil.which(program) is None:
            return f"the program `{program}` is missing (package {package})"
    if inside := [str(p) for p in (REPO, tools_dir(), Path.home()) if p.is_relative_to("/tmp")]:
        return f"every lab has a /tmp of its own, so these must be elsewhere: {', '.join(inside)}"
    tried = subprocess.run([*_unshare(), "true"], capture_output=True, text=True, timeout=30)
    if tried.returncode != 0:
        return (
            f"this Linux does not let an ordinary user make a closed lab: {tried.stderr.strip()}\n"
            "On Ubuntu 23.10 or newer, until the next restart: "
            "sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0"
        )
    return None


def start(out: Path, args: list[str], log: Path) -> subprocess.Popen[bytes]:
    """Start one worker in a lab of its own. Its whole output goes to `log`."""
    (out / "hosts").write_text(HOSTS, encoding="utf-8")
    script = _INSIDE.format(python=shlex.quote(sys.executable))
    with log.open("ab") as to:
        return subprocess.Popen(
            [*_unshare(), "bash", "-c", script, "lab", *args],
            stdin=subprocess.DEVNULL,
            stdout=to,
            stderr=to,
            env=environment(out),
            cwd=REPO,
            start_new_session=True,
        )


def stop(process: subprocess.Popen[bytes]) -> None:
    """End a lab and everything in it."""
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    process.wait(10)


def _unshare() -> list[str]:
    kinds = ["--user", "--map-root-user", "--net", "--mount", "--pid", "--fork"]
    return ["unshare", *kinds, "--mount-proc", "--kill-child"]
