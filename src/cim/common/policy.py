"""The shared rules: reading them, and deciding on one action (T-24, ADR-013).

Both sides ask `decide` before an action happens. It is fixed code with no model and no
learning, so the same action, rules and mark always give the same answer. It only answers:
the caller holds the action, or lets it pass in watch-only mode.

The rules are in `<store>.rules.toml`, beside the store, where every CIM process finds them:

    private_paths = ["~/patients/*"]

    [[rules]]
    kind = "mcp"
    name = "github"
    tool = "create_issue"
    roles = ["sends"]
    websites = ["api.github.com"]
"""

from __future__ import annotations

import os
import re
import stat
import tomllib
from collections.abc import Callable, Iterable
from contextlib import suppress
from dataclasses import dataclass
from fnmatch import fnmatchcase, translate
from pathlib import Path
from typing import Literal

from pydantic import ValidationError

from cim.common.schema.policy import ANY_PLACE, Policy, Rule, SubjectKind

# `*` also crosses folders. A pattern without a slash is a file name, in any folder.
PRIVATE_PATHS = (
    "~/.ssh/*",
    "~/.gnupg/*",
    "~/.aws/*",
    "~/.azure/*",
    "~/.config/gcloud/*",
    "~/.config/gh/*",
    "~/.kube/*",
    "~/.docker/config.json",
    "~/.netrc",
    "~/.git-credentials",
    "~/.npmrc",
    "~/.pypirc",
    ".env",
    ".env.local",
    ".env.production",
    "*.pem",
    "id_rsa",
    "id_ed25519",
)

# What `private_match` answers for a Windows network path.
NETWORK_PATH = "network path"
MOST_FILES = 5000  # how far a folder is searched before giving up
_WINDOWS = os.name == "nt"

Reason = Literal["no_rule", "changed", "new_place", "send_after_private_read"]


class PolicyError(ValueError):
    """The rules could not be read. The caller must hold, not carry on without rules."""


@dataclass(frozen=True)
class Action:
    """What is about to happen."""

    kind: SubjectKind
    name: str
    tool: str | None = None
    places: tuple[str, ...] = ()  # host names it will contact; empty means not known
    version: str | None = None  # digest of the subject as it is now


@dataclass(frozen=True)
class Decision:
    """`reason` is None when the action may go ahead."""

    reason: Reason | None = None
    places: tuple[str, ...] = ()  # the places that are not approved

    @property
    def held(self) -> bool:
        return self.reason is not None


def rules_path(store: Path) -> Path:
    return Path(f"{store}.rules.toml")


def load_policy(path: Path) -> Policy:
    """The rules in `path`. No file means no rules, so `decide` holds everything."""
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Policy()
    except OSError as exc:
        raise PolicyError(f"{path}: cannot read: {exc.strerror or exc}") from None
    except ValueError as exc:  # not TOML, or not UTF-8
        raise PolicyError(f"{path}: not valid TOML: {exc}") from None
    try:
        return Policy.model_validate(raw)
    except ValidationError as exc:
        problems = (
            f"{'.'.join(str(part) for part in error['loc']) or 'rules'}: {error['msg']}"
            for error in exc.errors()
        )
        raise PolicyError(f"{path}: " + "; ".join(problems)) from None


def find_rule(policy: Policy, kind: SubjectKind, name: str, tool: str | None = None) -> Rule | None:
    """The rule for this tool, or else the one for its whole server."""
    whole = None
    for rule in policy.rules:
        if (rule.kind, rule.name) != (kind, name):
            continue
        if rule.tool == tool:
            return rule
        if rule.tool is None:
            whole = rule
    return whole


def decide(policy: Policy, action: Action, *, marked: bool) -> Decision:
    """May this action go ahead? `marked`: private data was read earlier in the session.

    After a private read, anything that can send is held unless every place is known and
    approved. For a subject that runs code, the places it names prove nothing, because a script
    can contact others. Only `fixed_places` settles that.
    """
    rule = find_rule(policy, action.kind, action.name, action.tool)
    if rule is None:
        return Decision("no_rule")
    if rule.version is not None and rule.version != action.version:
        return Decision("changed")
    places = action.places or (rule.websites if rule.fixed_places else ())
    unknown = tuple(place for place in places if not _approved(rule, place, marked=marked))
    runs_code = "runs_code" in rule.roles
    can_send = bool(places) or runs_code or "sends" in rule.roles
    all_known = bool(places) and (rule.fixed_places or not runs_code)
    if marked and can_send and (unknown or not all_known):
        return Decision("send_after_private_read", unknown)
    if unknown:
        return Decision("new_place", unknown)
    return Decision()


def private_match(policy: Policy, path: str | Path, *, cwd: Path | None = None) -> str | None:
    """The pattern that makes this path private, or None. Links are followed too.

    On Windows a network path is private without looking: only opening it would contact that
    host, and `\\\\localhost\\C$` can name any file on this PC.
    """
    expanded = os.path.expanduser(path)
    full = os.path.join(cwd or Path.cwd(), expanded)
    if _WINDOWS and any(_comparable(name).startswith("//") for name in (expanded, full)):
        return NETWORK_PATH
    names = {_comparable(os.path.normpath(full)), _comparable(os.path.realpath(full))}
    # Looked up once per path, because it reads the disk. Not kept longer: a link can change.
    homes: dict[str, tuple[str, str]] = {}
    for pattern in (*PRIVATE_PATHS, *policy.private_paths):
        wanted = _patterns(pattern, homes)
        for name in names:
            if on_every_drive(pattern):
                name = re.sub(r"^[a-z]:", "", name)
            tail = name.rsplit("/", 1)[-1]
            # With a slash added, "~/.ssh/*" also covers the folder ~/.ssh itself.
            tried = (name, f"{name}/") if "/" in pattern.replace("\\", "/") else (tail,)
            if any(fnmatchcase(item, want) for item in tried for want in wanted):
                return pattern
    return None


def private_inside(policy: Policy, folder: str, *, skip: frozenset[str] = frozenset()) -> set[str]:
    """Every private file and folder under `folder` now, by the same rule as `private_match`.

    A pattern for a folder that covers `folder` itself does not count: the user approved a
    private folder by its name. File names such as ".env" always count. Folders with a name in
    `skip` are not looked into.
    """
    is_private = _matcher(policy, folder)
    found = set()
    for directory, folders, files in os.walk(folder):
        inside = _comparable(directory).rstrip("/")
        for name in (*folders, *files):
            if is_private(inside, _comparable(name)):
                real = os.path.realpath(os.path.join(directory, name))
                # A link can lead to a system file that programs need, such as a certificate.
                if real.startswith(folder.rstrip(os.sep) + os.sep):
                    found.add(real)
        folders[:] = [
            name
            for name in folders
            if name not in skip and os.path.join(directory, name) not in found
        ]
    return found


def _matcher(policy: Policy, folder: str) -> Callable[[str, str], bool]:
    """Is this name in this folder private? Both are given as `_comparable` writes them."""
    names, places = [], []
    for pattern in dict.fromkeys((*PRIVATE_PATHS, *policy.private_paths)):
        for wanted in _patterns(pattern):
            if "/" not in wanted:
                names.append(translate(wanted))
            elif not fnmatchcase(f"{_comparable(folder)}/", wanted):
                places.append(translate(wanted))
    name_match = re.compile("|".join(names)).match
    place_match = re.compile("|".join(places) or r"(?!)").match

    def is_private(inside: str, name: str) -> bool:
        full = f"{inside}/{name}"
        return bool(name_match(name) or place_match(full) or place_match(f"{full}/"))

    return is_private


def linked_private(policy: Policy, paths: Iterable[str], folder: str) -> str | None:
    """The first of these files that is a private file under a second name (a hard link).

    Nothing in the file's own name or place shows it. So the private files are looked up in
    `folder` and in the user's usual places for keys, and compared by their number on the disk.
    """
    wanted: dict[tuple[int, int], str] = {}
    for path in paths:
        with suppress(OSError, ValueError):
            about = os.stat(path)
            if stat.S_ISREG(about.st_mode) and about.st_nlink > 1:
                wanted[about.st_dev, about.st_ino] = path
    if not wanted:
        return None  # almost always
    places = {os.path.realpath(folder)}
    for pattern in (*PRIVATE_PATHS, *policy.private_paths):
        start = os.path.dirname(re.split(r"[*?\[]", os.path.expanduser(pattern))[0])
        if os.path.isabs(start) and start not in (os.sep, os.path.expanduser("~")):
            places.add(os.path.realpath(start))
    for place in places:
        is_private = _matcher(policy, "")
        seen = 0
        for directory, folders, files in os.walk(place):
            folders[:] = [name for name in folders if name not in ("node_modules", ".git")]
            seen += len(files)
            if seen > MOST_FILES:
                break
            inside = _comparable(directory).rstrip("/")
            for name in files:
                if is_private(inside, _comparable(name)):
                    with suppress(OSError):
                        about = os.stat(os.path.join(directory, name))
                        if (about.st_dev, about.st_ino) in wanted:
                            return wanted[about.st_dev, about.st_ino]
    return None


def on_every_drive(pattern: str) -> bool:
    """On Windows, "/data/*" names no drive, so it protects that folder on each of them.

    This is only for private paths. An approved folder without a drive must not open them all.
    """
    return _WINDOWS and re.match(r"[/\\](?![/\\])", pattern) is not None


def protects_nothing(pattern: str) -> bool:
    """A folder without a start, such as "patients/*": no full path ever looks like that."""
    has_folder = "/" in pattern or "\\" in pattern
    return has_folder and re.match(r"[/\\~*?\[]|[A-Za-z]:[/\\]", pattern) is None


def _patterns(pattern: str, homes: dict[str, tuple[str, str]] | None = None) -> set[str]:
    """The pattern as written, and with its home folder's links followed."""
    if not pattern.startswith("~"):
        return {_comparable(pattern)}
    first, _, rest = pattern.replace("\\", "/").partition("/")
    homes = {} if homes is None else homes
    if first not in homes:
        home = os.path.expanduser(first)
        homes[first] = (home, os.path.realpath(home))
    return {_comparable(f"{base}/{rest}") for base in homes[first]}


def _comparable(path: str) -> str:
    # Case is ignored everywhere: Windows and macOS open .SSH as .ssh.
    return path.replace("\\", "/").casefold()


def _approved(rule: Rule, place: str, *, marked: bool) -> bool:
    if ANY_PLACE in rule.websites and not marked:
        return True
    return any(site_covers(site, place) for site in rule.websites if site != ANY_PLACE)


def site_covers(site: str, place: str) -> bool:
    """Does this approved website, such as "*.example.com", include this host name?"""
    host = place.lower().removesuffix(".")
    if site.startswith("*."):
        # The dot stays, so evilexample.com does not match
        return host.endswith(site[1:]) and len(host) > len(site) - 1
    return host == site
