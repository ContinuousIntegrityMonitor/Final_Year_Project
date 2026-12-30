"""Installs the other products and the popular servers, each in one fixed version.

Everything goes into one folder outside the repository (`box.tools_dir()`), so nothing is added
to the computer's own programs, and deleting that folder removes it all.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import tarfile
import urllib.request
from collections.abc import Callable, Sequence
from pathlib import Path

from testkit import box

STEP_S = 1800  # building mcpsum takes the longest
NEWEST = "2026-12-30T00:00:00Z"  # Python packages after this day are not used
_GITHUB = "https://github.com"
AGENT_FIREWALL = ("0206pdh/agent-firewall", "b9d3a23b71a7d8f7d02527eacb70d1844f42e9f6")
TAINTTRAIL = ("SRIJAICJ24/tainttrail", "9cde5f9950318d23999e7331a24516acbff48ba1")
MCPSUM = ("niravpatidar37/mcpsum", "7d4528fe950d8df55201cd3e6e180a9360c3fdce")
PIPELOCK = "3.9.0"
PIPELOCK_SHA256 = {
    "amd64": "44b9651a8a26f3b1a488959d9168644cdc0b0d18b5efd509e4db4f6ca983b31c",
    "arm64": "4177ed8bcec9199383c933abc09aef23ef4944e213ad3105dc65f04e62e0e5c1",
}
SRT = "0.0.84"
NPM = {
    "@modelcontextprotocol/server-filesystem": "2.6.0",
    "@modelcontextprotocol/server-memory": "2.2.4",
    "@modelcontextprotocol/server-sequential-thinking": "2.2.2",
    "@modelcontextprotocol/server-everything": "2.5.1",
    "@playwright/mcp": "0.0.88",
    "@wonderwhy-er/desktop-commander": "0.3.9",
}
PYTHON = {
    "mcp-server-time": "2026.12.25",
    "mcp-server-git": "2026.12.25",
    "mcp-server-fetch": "2026.12.25",
    "mcp-server-sqlite": "2025.4.25",
}


def install(names: Sequence[str], say: Callable[[str], None]) -> int:
    """Install each one that is not there yet. One failure does not stop the others."""
    steps: dict[str, Callable[[Path], str]] = {
        "srt": _srt,
        "agent-firewall": _agent_firewall,
        "pipelock": _pipelock,
        "mcpsum": _mcpsum,
        "tainttrail": _tainttrail,
        "servers": _servers,
    }
    if unknown := set(names) - set(steps):
        say(f"unknown: {', '.join(sorted(unknown))}. Choose from: {', '.join(steps)}")
        return 2
    tools = box.tools_dir()
    (tools / "bin").mkdir(parents=True, exist_ok=True)
    path = tools / "versions.json"
    failed = []
    for name in names or steps:
        have = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        if name in have and name not in names:
            say(f"{name}: already installed ({have[name]})")
            continue
        say(f"{name}: installing")
        try:
            have[name] = steps[name](tools)
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            failed.append(name)
            say(f"{name}: FAILED: {exc}\n  the log is in {tools / 'install.log'}")
            continue
        path.write_text(json.dumps(have, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        say(f"{name}: {have[name]}")
    say("What is still missing: uv run python -m testkit check")
    return 1 if failed else 0


def _run(*command: str, cwd: Path) -> None:
    if shutil.which(command[0]) is None:
        raise ValueError(f"the program `{command[0]}` is not installed")
    with (box.tools_dir() / "install.log").open("a", encoding="utf-8") as log:
        log.write(f"\n$ {' '.join(command)}\n")
        log.flush()
        subprocess.run(
            command, cwd=cwd, stdin=subprocess.DEVNULL, stdout=log, stderr=log, check=True,
            timeout=STEP_S,
        )  # fmt: skip


def _link(tools: Path, name: str, target: Path) -> None:
    if not target.exists():
        raise ValueError(f"{target} was not made")
    link = tools / "bin" / name
    link.unlink(missing_ok=True)
    link.symlink_to(target)


def _python(tools: Path, folder: str, version: str, packages: Sequence[str]) -> Path:
    """A Python of its own for one product, so that its libraries disturb nobody."""
    place = tools / folder
    _run("uv", "venv", "--clear", "--python", version, str(place), cwd=tools)
    python = str(place / "bin/python")
    newest = ("--exclude-newer", NEWEST)
    _run("uv", "pip", "install", "--python", python, *newest, *packages, cwd=tools)
    return place / "bin"


def _source(tools: Path, product: tuple[str, str]) -> Path:
    """The source code of exactly one commit."""
    name, commit = product
    place = tools / "source" / name.rsplit("/", 1)[-1]
    shutil.rmtree(place, ignore_errors=True)
    place.mkdir(parents=True)
    _run("git", "init", "-q", cwd=place)
    _run("git", "fetch", "-q", "--depth=1", f"{_GITHUB}/{name}.git", commit, cwd=place)
    _run("git", "checkout", "-q", "FETCH_HEAD", cwd=place)
    return place


def _srt(tools: Path) -> str:
    package = f"@anthropic-ai/sandbox-runtime@{SRT}"
    (tools / "srt").mkdir(exist_ok=True)
    _run(
        "npm",
        "install",
        "--no-fund",
        "--no-audit",
        "--prefix",
        str(tools / "srt"),
        package,
        cwd=tools,
    )
    _link(tools, "srt", tools / "srt/node_modules/.bin/srt")
    return SRT


def _agent_firewall(tools: Path) -> str:
    # The npm package with this name is a different program.
    source = _source(tools, AGENT_FIREWALL)
    programs = _python(tools, "agent-firewall", "3.13", [str(source)])
    _link(tools, "agent-firewall", programs / "agent-firewall")
    return AGENT_FIREWALL[1][:12]


def _tainttrail(tools: Path) -> str:
    source = _source(tools, TAINTTRAIL)
    programs = _python(tools, "tainttrail", "3.12", [str(source)])
    _link(tools, "tainttrail", programs / "tainttrail")
    return TAINTTRAIL[1][:12]


def _mcpsum(tools: Path) -> str:
    # Built from source: its download page gave "not found" on 29 December 2026.
    source = _source(tools, MCPSUM)
    _run("cargo", "build", "--release", "--locked", cwd=source)
    shutil.copy(source / "target/release/mcpsum", tools / "mcpsum")
    shutil.rmtree(source / "target")
    _link(tools, "mcpsum", tools / "mcpsum")
    return MCPSUM[1][:12]


def _pipelock(tools: Path) -> str:
    machine = {"x86_64": "amd64", "aarch64": "arm64"}.get(platform.machine())
    if machine is None:
        raise ValueError(f"no program for {platform.machine()}")
    base = f"{_GITHUB}/luckyPipewrench/pipelock/releases/download/v{PIPELOCK}"
    packed = _download(f"{base}/pipelock_{PIPELOCK}_linux_{machine}.tar.gz")
    if hashlib.sha256(packed).hexdigest() != PIPELOCK_SHA256[machine]:
        raise ValueError("the downloaded file is not the one that was checked")
    folder = tools / "pipelock"
    folder.mkdir(exist_ok=True)
    (folder / "download.tar.gz").write_bytes(packed)
    with tarfile.open(folder / "download.tar.gz") as archive:
        archive.extract("pipelock", folder, filter="data")
    # Settings of the same version: newer ones have words that this version refuses.
    configs = tools / "pipelock-configs"
    configs.mkdir(exist_ok=True)
    raw = f"https://raw.githubusercontent.com/luckyPipewrench/pipelock/v{PIPELOCK}/configs"
    for name in ("claude-code.yaml", "strict.yaml"):
        (configs / name).write_bytes(_download(f"{raw}/{name}"))
    _link(tools, "pipelock", folder / "pipelock")
    return PIPELOCK


def _servers(tools: Path) -> str:
    """The ten servers of F6, and a browser when the computer has none."""
    from testkit.popular_list import browser

    folder = tools / "servers"
    folder.mkdir(exist_ok=True)
    packages = [f"{name}@{version}" for name, version in NPM.items()]
    _run("npm", "install", "--no-fund", "--no-audit", "--prefix", str(folder), *packages, cwd=tools)
    for name, version in PYTHON.items():
        # The SQLite server is from April 2025 and does not start with version 2 of the MCP library.
        more = ["mcp<2"] if name == "mcp-server-sqlite" else []
        _python(tools, f"servers/{name}", "3.12", [f"{name}=={version}", *more])
    # The fetch server would do this at its first page, but the closed lab has no internet.
    for script in (folder / "mcp-server-fetch").glob("lib/*/site-packages/readabilipy/javascript"):
        _run("npm", "install", "--no-fund", "--no-audit", cwd=script)
    if browser() is None:
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(tools / "browsers")
        program = str(folder / "node_modules/.bin/playwright")
        _run(program, "install", "chromium", cwd=folder)
    return ", ".join(f"{name} {version}" for name, version in {**NPM, **PYTHON}.items())


def _download(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as answer:
        return bytes(answer.read())
