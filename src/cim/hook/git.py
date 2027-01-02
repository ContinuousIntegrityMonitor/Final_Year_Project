"""Git settings that start a program or change where code goes (T-24, ADR-019).

`git status` only reads, but a line such as `core.fsmonitor` in `.git/config` makes it start
any program, also later in the user's own terminal. And `git push` sends the code wherever that
file says. So a step that changes these settings is asked about first, and git does not count as
a program that only reads in a folder that already has them.
"""

from __future__ import annotations

import os
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

# They name a program, a file with more settings, or an address. Compared in small letters.
_RISKY = re.compile(
    r"core\.(fsmonitor|sshcommand|hookspath|editor|pager|gitproxy|askpass|alternaterefscommand)"
    r"|(sequence\.editor|interactive\.difffilter|init\.templatedir|remote\.pushdefault)"
    r"|(filter|alias|pager|include|includeif|credential|difftool|mergetool|protocol)\..*"
    r"|diff\.(external|.*\.(command|textconv))|merge\..*\.driver|gpg\.(.*\.)?program"
    r"|remote\..*\.(url|pushurl|uploadpack|receivepack|proxy|vcs)|branch\..*\.pushremote"
    r"|url\..*"
)
# The ones that make a reading command (status, log, show, add) start something.
_STARTS = re.compile(
    r"core\.(fsmonitor|pager|alternaterefscommand)|(filter|pager|include|includeif)\..*"
    r"|diff\.(external|.*\.(command|textconv))|gpg\.(.*\.)?program"
)
_IS_ADDRESS = re.compile(r"remote\..*\.(url|pushurl)|url\..*|branch\..*")
_LOCAL = frozenset(
    "add branch checkout cherry-pick commit describe diff init log ls-files merge merge-base mv "
    "reset restore rev-list rev-parse revert rm show stash status switch tag".split()
)
_NETWORK = frozenset("clone fetch ls-remote pull push".split())
_STARTING = frozenset(
    "--exec --upload-pack --receive-pack --config --template --ext-diff --textconv".split()
)
_WITH_VALUE = frozenset("-C -c --git-dir --work-tree --namespace --exec-path --config-env".split())
_READS_SETTINGS = frozenset(
    "--get --get-all --get-regexp --get-urlmatch --list -l --get-color get list".split()
)
_ADDRESS = re.compile(
    r"[A-Za-z][\w+.-]*://|[\w.-]+@[\w.-]+:|[\w-]+(?:\.[\w-]+)+:(?![\\/]{2})|\w+::"
)
_FILES = re.compile(r"[\\/]\.git[\\/](?:.*[\\/])?(?:config(?:\.worktree)?|hooks(?:[\\/].*)?)$")
_SECTION = re.compile(r'\[\s*([\w.-]+)\s*(?:"((?:[^"\\]|\\.)*)")?\s*\]\s*(.*)')
_MOST = 1_000_000


def subcommand(words: Sequence[str]) -> tuple[str, list[str]]:
    """What git is asked to do, and the words after it. `words` starts after "git"."""
    rest = list(words)
    while rest and rest[0].startswith("-"):
        rest = rest[2:] if rest[0] in _WITH_VALUE else rest[1:]
    return (rest[0], rest[1:]) if rest else ("", [])


def changes_settings(words: Sequence[str]) -> bool:
    """Would this git command set a risky setting, or push to an address it names itself?"""
    verb, rest = subcommand(words)
    names = [word for word in rest if not word.startswith("-")]
    if verb == "remote":
        return bool(names) and names[0] in ("add", "set-url")
    if verb == "push":
        given = [word.removeprefix("--repo=") for word in rest]
        return any(_ADDRESS.match(word) for word in given)
    if verb != "config" or any(word in _READS_SETTINGS for word in rest[:3]):
        return False
    if {"-e", "--edit", "edit"} & set(rest):
        return True
    return any(_RISKY.fullmatch(word.casefold()) for word in names) and len(names) > 1


def is_settings_file(path: str) -> bool:
    return _FILES.search(os.path.normpath(path)) is not None


def starts_programs(folder: str, *, any_command: bool = False) -> bool:
    """Could a git command that only reads start a program in this folder?

    `any_command`: also count what other commands start, such as the hook before a commit.
    """
    home = _git_folder(folder)
    if home is None:
        return False
    hooks = home / "hooks"
    for file in (home / "config", home / "config.worktree"):
        try:
            if not file.exists():
                continue
            if file.stat().st_size > _MOST:
                return True
            for name, value in _settings(file.read_text("utf-8", errors="replace")):
                if name == "core.fsmonitor" and value.casefold() in ("true", "false", ""):
                    continue  # git's own watcher
                if name == "core.hookspath":
                    hooks = Path(folder, os.path.expanduser(value))
                elif (_RISKY if any_command else _STARTS).fullmatch(name):
                    if any_command and _IS_ADDRESS.fullmatch(name):
                        continue
                    return True
        except OSError:
            return True
    if any_command:
        found = hooks.iterdir() if hooks.is_dir() else ()
        return any(hook.suffix != ".sample" and os.access(hook, os.X_OK) for hook in found)
    # The one hook that `git status` and `git add` start.
    return (hooks / "post-index-change").exists()


def is_local(words: Sequence[str]) -> bool:
    return subcommand(words)[0] in _LOCAL


def own_work(words: Sequence[str], folder: str) -> Literal["local", "network"] | None:
    """What git does by itself here. None: it can start another program, or is not known."""
    if words and words[0].startswith("-") and words[0] != "-C":
        return None
    verb, rest = subcommand(words)
    kind: Literal["local", "network"]
    if verb in _LOCAL:
        kind = "local"
    elif verb in _NETWORK:
        kind = "network"
    else:
        return None
    if any(word.partition("=")[0] in _STARTING or "ext::" in word for word in rest):
        return None
    if verb == "clone" and any(re.match(r"-[cu]", word) for word in rest):
        return None
    if words[0] == "-C":
        folder = os.path.join(folder, os.path.expanduser(words[1]))
    return None if starts_programs(folder, any_command=True) else kind


def _git_folder(folder: str) -> Path | None:
    """The folder with this project's git settings. A worktree only names it in a file."""
    for place in (Path(folder), *Path(folder).parents):
        found = place / ".git"
        if found.is_dir():
            return found
        if found.is_file():
            try:
                real = place / found.read_text("utf-8").removeprefix("gitdir:").strip()
                shared = real / "commondir"
                return real / shared.read_text("utf-8").strip() if shared.is_file() else real
            except (OSError, ValueError):
                return found
    return None


def _settings(text: str) -> list[tuple[str, str]]:
    found = []
    section = ""
    for line in re.sub(r"\\\r?\n", "", text).splitlines():
        line = line.strip()
        if head := _SECTION.match(line):
            section = f"{head[1]}.{head[2]}" if head[2] is not None else head[1]
            line = head[3]
        if line and line[0] not in "#;":
            name, _, value = line.partition("=")
            found.append((f"{section}.{name.strip()}".casefold(), value.strip().strip('"')))
    return found
