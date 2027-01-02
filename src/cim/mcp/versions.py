"""Approved versions of a local MCP server's files, and rollback (T-29 part 3, ADR-018).

CIM never runs a local server from the folder its installer writes to. It keeps its own copy
of each version in `<store>.versions/<server>/` and runs the copy the user approved. So an
update cannot start by itself: the approved copy keeps running while the new files wait, and
going back is approving an older copy again.

A version is the files and the command that starts them. Its id is a digest of both, worked
out from the copy, and checked again before every start. The user signs it with their passphrase
(ADR-016), so a record that an agent adds to the store approves nothing.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cim.common import approval
from cim.common.approval import Approvals, RuleAnswer, Signer, rule_digest
from cim.common.schema.mcp import McpVersionPayload
from cim.common.store import BaselineStore, StoredRecord
from cim.mcp.approved import in_force, offer_digest
from cim.mcp.drift import PIN_CODE, server_artefact
from cim.mcp.events import append_mcp

WAITING_CODE = "mcp_version_waiting"
PART = "files"  # what the user signs, beside the parts of what a server offers
FOLDER = "{folder}"  # in a command: the folder the approved copy is in
# Not part of a version and not copied, so nothing in them can run: they change without an update.
SKIPPED = frozenset({".git", "__pycache__"})
_CHUNK = 1 << 20
_DIGEST = re.compile(r"[0-9a-f]{64}")


class VersionError(RuntimeError):
    """The server must not start, or the version cannot be used. The message says why."""


class NotApproved(VersionError):
    """The user has not approved any version of this server yet."""


@dataclass(frozen=True)
class Version:
    """One approved or offered version."""

    digest: str
    command: tuple[str, ...]


@dataclass(frozen=True)
class Offer:
    """New files that were copied and wait for the user. Approving it approves that copy."""

    version: Version
    files: int
    added: tuple[str, ...]
    changed: tuple[str, ...]
    removed: tuple[str, ...]
    command_changed: bool
    first: bool  # nothing was approved before, so every file is new


def shelf(store: Path, server_id: str) -> Path:
    """Where this server's copies are kept."""
    return Path(f"{store}.versions") / server_id


def scan(folder: Path) -> dict[str, str]:
    """Every file and link under `folder`, with what it holds. Raises on what cannot be pinned."""
    found: dict[str, str] = {}

    def fail(exc: OSError) -> None:
        raise VersionError(f"cannot read {exc.filename}: {exc.strerror}") from exc

    for directory, folders, files in os.walk(folder, onerror=fail):
        folders[:] = sorted(name for name in folders if name not in SKIPPED)
        linked = [name for name in folders if os.path.islink(os.path.join(directory, name))]
        for name in (*files, *linked):
            path = os.path.join(directory, name)
            found[os.path.relpath(path, folder)] = _entry(path, folder)
    return found


def version_digest(files: dict[str, str], command: Sequence[str]) -> str:
    listing = json.dumps({"command": list(command), "files": files}, sort_keys=True)
    return hashlib.sha256(listing.encode("ascii")).hexdigest()


def _entry(path: str, folder: Path) -> str:
    try:
        mode = os.lstat(path).st_mode
        if stat.S_ISLNK(mode):
            return _link(path, folder)
        if not stat.S_ISREG(mode):
            raise VersionError(f"{path}: neither a file nor a link")
        return f"{'program' if mode & 0o111 else 'file'}:{_sha256(path)}"
    except OSError as exc:
        raise VersionError(f"cannot read {path}: {exc.strerror}") from exc


def _link(path: str, folder: Path) -> str:
    """A link inside the folder is its target. One that leaves it must lead to a known file."""
    target = os.readlink(path)
    if not os.path.isabs(target):
        inside = os.path.normpath(os.path.join(os.path.dirname(path), target))
        if os.path.commonpath([inside, folder]) == str(folder):
            return f"link:{target}"
        raise VersionError(f"{path}: links out of its folder to {target}")
    real = os.path.realpath(target)
    if not os.path.isfile(real):
        raise VersionError(f"{path}: links to {target}, which is not a file CIM can check")
    if _belongs_to_system(real):
        return f"link:{target}"  # such as /usr/bin/python3, which system updates replace
    return f"link:{target}:{_sha256(real)}"


def _belongs_to_system(path: str) -> bool:
    """Only root can change the file, or put another one in its place."""
    for part in (Path(path), *Path(path).parents):
        info = part.stat()
        if info.st_uid != 0 or info.st_mode & 0o022:
            return False
    return True


def _sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


class Versions:
    """The versions of one local server. The store says which one is approved."""

    def __init__(self, store: BaselineStore, server_id: str, origin: str) -> None:
        self._store = store
        self._server_id = server_id
        self._origin = origin
        self._shelf = shelf(store.path, server_id).absolute()

    def approved(self) -> Version | None:
        """The version that may run, or None when the user has not approved any.

        Raises PolicyError when the user's answers cannot be trusted.
        """
        answers = approval.read_approvals(self._store.path)
        digest = answers.newest_offer(self._server_id, PART)
        if digest is None:
            return None
        for _, version in self._history():
            if version.digest == digest:
                return version
        raise VersionError(f"the record of the approved version of {self._server_id} is missing")

    def folder(self, version: Version) -> Path:
        """The checked copy of `version`. Raises when it is missing or was changed."""
        copy = self._shelf / version.digest
        if _DIGEST.fullmatch(version.digest) is None or not copy.is_dir():
            raise VersionError(f"the approved copy of {self._server_id} is missing: {copy}")
        if version_digest(scan(copy), version.command) != version.digest:
            raise VersionError(f"the approved copy of {self._server_id} was changed: {copy}")
        return copy

    def offer(self, source: Path, command: Sequence[str]) -> Offer | None:
        """Copy what is in `source` now. None when that is the approved version already."""
        source = source.absolute()
        if not source.is_dir():
            raise VersionError(f"no such folder: {source}")
        self._shelf.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.TemporaryDirectory(prefix=".partial-", dir=self._shelf) as partial:
            copy = Path(partial) / "copy"
            files = _copy(source, copy)
            version = Version(version_digest(files, command), tuple(command))
            approved = self.approved()
            if version == approved:
                return None
            place = self._shelf / version.digest
            if place.exists() and version_digest(scan(place), command) != version.digest:
                _remove(place)
            if not place.exists():
                copy.rename(place)
                _set_writable(place, False)
        old: dict[str, str] = {}
        if approved is not None and (self._shelf / approved.digest).is_dir():
            old = scan(self._shelf / approved.digest)
        return Offer(
            version=version,
            files=len(files),
            added=tuple(sorted(files.keys() - old.keys())),
            changed=tuple(sorted(n for n in files.keys() & old.keys() if files[n] != old[n])),
            removed=tuple(sorted(old.keys() - files.keys())),
            command_changed=approved is not None and approved.command != version.command,
            first=approved is None,
        )

    def waiting(self, source: Path, command: Sequence[str]) -> str | None:
        """The digest of what is in `source`, when that is not the approved version."""
        digest = version_digest(scan(source.absolute()), command)
        approved = self.approved()
        return None if approved is not None and approved.digest == digest else digest

    def note_waiting(self, digest: str, ts: str) -> None:
        """Leave one alert for each version that waits."""
        for record in self._store.read_records():
            if record.kind == "alert":
                payload = json.loads(record.payload)
                if (
                    payload.get("code") == WAITING_CODE
                    and payload.get("server_id") == self._server_id
                    and payload.get("version") == digest
                ):
                    return
        alert = {
            "code": WAITING_CODE,
            "server_id": self._server_id,
            "reason": "the server's files or command changed; the approved version keeps running",
            "version": digest,
        }
        self._append("alert", alert, ts)

    def approve(self, version: Version, signer: Signer, ts: str) -> None:
        """Make this copy the one that runs."""
        self.folder(version)
        self._record(version, "approved", ts)
        signer.save(offers=[(self._server_id, PART, version.digest)])

    def rollback(self, signer: Signer, ts: str, digest: str | None = None) -> Version:
        """Go back to an earlier approved version: the last other one, or the one named.

        The tools and texts the user had approved with it are approved again too. Their rules
        stay as they are now, so nothing taken away since then comes back.
        Nothing is written unless the old copy is still exactly what was approved.
        """
        now = self.approved()
        if now is None:
            raise VersionError(f"{self._server_id} has no approved version")
        history = self._history()
        earlier = [
            (record_id, version)
            for record_id, version in history
            if version.digest != now.digest and digest in (None, version.digest)
        ]
        if not earlier:
            raise VersionError(f"{self._server_id} has no such earlier approved version")
        started, version = earlier[-1]
        self.folder(version)
        ended = next(record_id for record_id, _ in history if record_id > started)
        rules = self._rules_then(ended)
        signed = approval.approvals_before(self._store.path, ended)
        old = approved_before(self._store.read_records(), self._server_id, ended, signed)
        with self._store.transaction():
            for _, _, payload in old:
                self._append("artefact", payload, ts)
            self._record(version, "rolled_back", ts)
        # Last, because this is what decides: without it, the records above change nothing.
        offers = [(self._server_id, part, digest) for part, digest, _ in old]
        signer.save(rules, offers=[*offers, (self._server_id, PART, version.digest)])
        return version

    def _rules_then(self, record_id: int) -> list[RuleAnswer]:
        """Today's rules of this server, for the tools as they were before that record."""
        then = approval.approvals_before(self._store.path, record_id).rules
        answers = []
        for key, answer in approval.read_approvals(self._store.path).rules.items():
            if key[:2] == ("mcp", self._server_id) and key in then:
                rule = answer.rule.model_copy(update={"version": then[key].rule.version})
                if rule != answer.rule:
                    answers.append(RuleAnswer("approve", rule, rule_digest(rule)))
        return answers

    def _record(self, version: Version, how: str, ts: str) -> None:
        payload = McpVersionPayload.model_validate(
            {
                "record": "version",
                "server_id": self._server_id,
                "digest": version.digest,
                "command": list(version.command),
                "how": how,
            }
        )
        self._append("artefact", payload.model_dump(mode="json"), ts)

    def _append(self, kind: Any, payload: dict[str, Any], ts: str) -> None:
        aid = server_artefact(self._store, self._server_id)
        if aid is None:
            aid = self._store.get_or_create_artefact("mcp_server", self._server_id, self._origin)
        append_mcp(
            self._store,
            aid,
            artefact_type="mcp_server",
            server_id=self._server_id,
            kind=kind,
            payload=payload,
            ts=ts,
        )

    def _history(self) -> list[tuple[int, Version]]:
        """Every version the user signed, oldest first, with the id of its record."""
        signed = approval.read_approvals(self._store.path).offers
        return [
            (record.id, _version(payload))
            for record, payload in _artefacts(self._store.read_records(), self._server_id)
            if payload.get("record") == "version"
            and (self._server_id, PART, payload.get("digest")) in signed
        ]


def approved_before(
    records: list[StoredRecord], server_id: str, before: int, signed: Approvals
) -> list[tuple[str, str, dict[str, Any]]]:
    """What was in force just before record `before`: part, digest to sign, record to write.

    `signed` is what the user had signed by then. A record that only says "approved" does not
    count, or a rollback would sign something that an agent had added.
    """
    pins: list[dict[str, Any]] = []
    offers: dict[str, list[dict[str, Any]]] = {}
    for record, payload in _artefacts(records, server_id):
        if record.id >= before:
            break
        if payload.get("code") == PIN_CODE and (not pins or payload.get("approved")):
            pins.append(payload)
        elif payload.get("record") == "offer" and payload.get("status") == "approved":
            offers.setdefault(str(payload["part"]), []).append(payload)
    found = []
    if pins:
        lists = [{str(tool.get("name")): tool for tool in pin["tools"]} for pin in pins]
        chosen = in_force("tools", lists, signed.signed_offers(server_id, "tools"))
        pin = next(pin for pin, tools in zip(pins, lists, strict=True) if tools is chosen)
        found.append(("tools", offer_digest("tools", chosen or {}), {**pin, "approved": True}))
    for part, versions in offers.items():
        said = [payload["entries"] for payload in versions]
        entries = in_force(part, said, signed.signed_offers(server_id, part)) or {}
        found.append((part, offer_digest(part, entries), {**versions[-1], "entries": entries}))
    return found


def _artefacts(
    records: list[StoredRecord], server_id: str
) -> list[tuple[StoredRecord, dict[str, Any]]]:
    found = []
    for record in records:
        if record.kind == "artefact":
            payload = json.loads(record.payload)
            if payload.get("server_id") == server_id:
                found.append((record, payload))
    return found


def _version(payload: dict[str, Any]) -> Version:
    return Version(payload["digest"], tuple(payload["command"]))


def _copy(source: Path, copy: Path) -> dict[str, str]:
    """Copy `source` and return what the copy holds, so that later changes cannot slip in."""

    def skipped(_folder: str, names: list[str]) -> set[str]:
        return set(names) & SKIPPED

    scan(source)  # refuses pipes and other things a copy would wait on
    try:
        shutil.copytree(source, copy, symlinks=True, ignore=skipped)
    except (OSError, shutil.Error) as exc:
        raise VersionError(f"cannot copy {source}: {exc}") from exc
    return scan(copy)


def _set_writable(folder: Path, writable: bool) -> None:
    for directory, _folders, files in os.walk(folder):
        for path in (directory, *(os.path.join(directory, name) for name in files)):
            if not os.path.islink(path):
                mode = stat.S_IMODE(os.lstat(path).st_mode)
                os.chmod(path, mode | 0o200 if writable else mode & ~0o222)


def _remove(folder: Path) -> None:
    _set_writable(folder, True)
    shutil.rmtree(folder)
