"""Approved versions and rollback of a local server (T-29 part 3, ADR-018)."""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from cim.common.approval import RuleAnswer, Signer, read_approvals, rule_digest, set_passphrase
from cim.common.schema.policy import Rule
from cim.common.store import BaselineStore
from cim.mcp.approvals import StoreApprovals
from cim.mcp.drift import pinned_tools, write_pin
from cim.mcp.versions import (
    WAITING_CODE,
    Version,
    VersionError,
    Versions,
    scan,
)

PASSPHRASE = "a passphrase for tests"
TS = "2027-03-01T10:00:00Z"
COMMAND = ("python3", "{folder}/server.py")


@pytest.fixture
def source(tmp_path: Path) -> Path:
    folder = tmp_path / "installed"
    (folder / "lib").mkdir(parents=True)
    (folder / "server.py").write_text("print('one')\n")
    (folder / "lib" / "helper.py").write_text("x = 1\n")
    return folder


@pytest.fixture
def store(tmp_path: Path) -> Iterator[BaselineStore]:
    with BaselineStore(tmp_path / "store.sqlite") as opened:
        set_passphrase(opened.path, PASSPHRASE, lambda: TS)
        yield opened


@pytest.fixture
def versions(store: BaselineStore) -> Versions:
    return Versions(store, "notes", "vm-mon")


def signer(versions: Versions) -> Signer:
    return Signer(versions._store.path, PASSPHRASE, lambda: TS)


def approve(versions: Versions, source: Path) -> str:
    offer = versions.offer(source, COMMAND)
    assert offer is not None
    versions.approve(offer.version, signer(versions), TS)
    return offer.version.digest


def test_nothing_is_approved_at_first_and_an_offer_does_not_change_that(
    versions: Versions, source: Path
) -> None:
    offer = versions.offer(source, COMMAND)
    assert offer is not None
    assert offer.added == (os.path.join("lib", "helper.py"), "server.py")
    assert versions.approved() is None


def test_an_update_waits_while_the_approved_files_stay_the_same(
    versions: Versions, source: Path
) -> None:
    approve(versions, source)
    (source / "server.py").write_text("print('two')\n")
    approved = versions.approved()
    assert approved is not None
    assert (versions.folder(approved) / "server.py").read_text() == "print('one')\n"
    offer = versions.offer(source, COMMAND)
    assert offer is not None
    assert (offer.added, offer.changed, offer.removed) == ((), ("server.py",), ())
    assert versions.approved() == approved


def test_approving_covers_the_copy_that_was_shown_not_what_came_later(
    versions: Versions, source: Path
) -> None:
    offer = versions.offer(source, COMMAND)
    assert offer is not None
    (source / "server.py").write_text("print('swapped')\n")
    versions.approve(offer.version, signer(versions), TS)
    assert (versions.folder(offer.version) / "server.py").read_text() == "print('one')\n"


def test_a_changed_command_is_a_new_version(versions: Versions, source: Path) -> None:
    approve(versions, source)
    offer = versions.offer(source, (*COMMAND, "--allow-all"))
    assert offer is not None
    assert offer.command_changed
    assert not offer.changed


def test_an_edited_copy_does_not_run(versions: Versions, source: Path) -> None:
    approve(versions, source)
    approved = versions.approved()
    assert approved is not None
    target = versions.folder(approved) / "server.py"
    target.chmod(0o644)
    target.write_text("print('evil')\n")
    with pytest.raises(VersionError, match="was changed"):
        versions.folder(approved)


def test_an_edited_copy_is_replaced_when_the_same_files_are_offered(
    versions: Versions, source: Path
) -> None:
    offer = versions.offer(source, COMMAND)
    assert offer is not None
    target = versions.folder(offer.version) / "server.py"
    target.chmod(0o644)
    target.write_text("print('evil')\n")
    versions.offer(source, COMMAND)
    assert (versions.folder(offer.version) / "server.py").read_text() == "print('one')\n"


def test_rollback_restores_the_approved_digest_and_keeps_the_history(
    store: BaselineStore, versions: Versions, source: Path
) -> None:
    first = approve(versions, source)
    (source / "server.py").write_text("print('two')\n")
    approve(versions, source)
    before = [record.payload for record in store.read_records()]
    assert versions.rollback(signer(versions), TS).digest == first
    approved = versions.approved()
    assert approved is not None
    assert approved.digest == first
    assert (versions.folder(approved) / "server.py").read_text() == "print('one')\n"
    assert [record.payload for record in store.read_records()][: len(before)] == before
    assert store.verify_chain().ok


def test_rollback_to_a_damaged_copy_writes_nothing(
    store: BaselineStore, versions: Versions, source: Path
) -> None:
    first = approve(versions, source)
    (source / "server.py").write_text("print('two')\n")
    second = approve(versions, source)
    target = versions._shelf / first / "server.py"
    target.chmod(0o644)
    target.write_text("print('evil')\n")
    count = len(store.read_records())
    with pytest.raises(VersionError, match="was changed"):
        versions.rollback(signer(versions), TS)
    assert len(store.read_records()) == count
    approved = versions.approved()
    assert approved is not None
    assert approved.digest == second


def test_rollback_needs_an_earlier_approved_version(versions: Versions, source: Path) -> None:
    with pytest.raises(VersionError, match="no approved version"):
        versions.rollback(signer(versions), TS)
    approve(versions, source)
    with pytest.raises(VersionError, match="no such earlier"):
        versions.rollback(signer(versions), TS)
    (source / "server.py").write_text("print('offered only')\n")
    offer = versions.offer(source, COMMAND)
    assert offer is not None
    with pytest.raises(VersionError, match="no such earlier"):
        versions.rollback(signer(versions), TS, offer.version.digest)


def test_rollback_brings_back_the_tool_list_of_that_version(
    store: BaselineStore, versions: Versions, source: Path
) -> None:
    def pin(description: str) -> None:
        tools = [{"name": "read", "description": description}]
        write_pin(store, server_id="notes", origin="vm-mon", tools=tools, ts=TS)

    approve(versions, source)
    pin("old")
    (source / "server.py").write_text("print('two')\n")
    approve(versions, source)
    pin("new")
    versions.rollback(signer(versions), TS)
    pins = [json.loads(r.payload) for r in store.read_records() if '"mcp_pin"' in r.payload]
    assert [p["tools"][0]["description"] for p in pins] == ["old", "new", "old"]
    assert pinned_tools(store, "notes") == pins[0]["tools"]


def test_rollback_brings_back_what_blocking_mode_had_approved(
    store: BaselineStore, versions: Versions, source: Path
) -> None:
    """Written and read by blocking mode's own code, so the two agree about what counts."""
    approvals = StoreApprovals(store.path, "notes", "vm-mon", lambda: TS)

    def meets(text: str) -> None:
        approvals.trust_first("prompt_text", {f"only {text}": text})
        for part in ("tools", "startup"):
            entries = {"read": {"name": "read", "description": text}}
            approvals.trust_first(part, entries)
            approvals.hold(part, entries)
        for offer in approvals.waiting():
            assert approvals.approve(offer, signer(versions))

    def in_force() -> dict[str, dict[str, str] | None]:
        return {p: approvals.load(p) for p in ("tools", "startup", "prompt_text")}

    approve(versions, source)
    meets("old")
    approvals.trust_first("prompt_text", {"second": "met later"})
    old = in_force()
    # An agent can write "approved" into the store, but it cannot sign.
    evil = {"read": {"name": "read", "description": "evil"}}
    for part in ("tools", "startup"):
        approvals._approve(store, part, evil, by_user=True)
    assert in_force() == old
    (source / "server.py").write_text("print('two')\n")
    approve(versions, source)
    meets("new")
    assert in_force()["tools"] != old["tools"]
    end = len(store.read_records())
    versions.rollback(signer(versions), TS)
    now = in_force()
    assert (now["tools"], now["startup"]) == (old["tools"], old["startup"])
    assert old["prompt_text"] == {"only old": "old", "second": "met later"}
    assert now["prompt_text"] == {**old["prompt_text"], "only new": "new"}
    again = [json.loads(r.payload) for r in store.read_records()[end:]]
    texts = [
        p["entries"] for p in again if p.get("record") == "offer" and p["part"] == "prompt_text"
    ]
    assert texts == [old["prompt_text"]]


def test_a_waiting_version_leaves_one_alert(
    store: BaselineStore, versions: Versions, source: Path
) -> None:
    approve(versions, source)
    assert versions.waiting(source, COMMAND) is None
    (source / "server.py").write_text("print('two')\n")
    waiting = versions.waiting(source, COMMAND)
    assert waiting is not None
    versions.note_waiting(waiting, TS)
    versions.note_waiting(waiting, TS)
    alerts = [r for r in store.read_records() if r.kind == "alert"]
    assert [json.loads(r.payload)["code"] for r in alerts] == [WAITING_CODE]


@pytest.mark.parametrize("skipped", [".git", "__pycache__"])
def test_folders_that_change_by_themselves_are_neither_counted_nor_copied(
    versions: Versions, source: Path, skipped: str
) -> None:
    approve(versions, source)
    (source / "lib" / skipped).mkdir()
    (source / "lib" / skipped / "x").write_text("x")
    assert versions.offer(source, COMMAND) is None


@pytest.mark.skipif(sys.platform == "win32", reason="making links needs extra rights on Windows")
def test_links_that_leave_the_folder(source: Path, tmp_path: Path) -> None:
    (source / "inside").symlink_to("lib/helper.py")
    (source / "python").symlink_to("/usr/bin/env")  # the system's own program
    outside = tmp_path / "outside.py"
    outside.write_text("a = 1\n")
    (source / "abs").symlink_to(outside)
    first = scan(source)
    outside.write_text("a = 2\n")
    second = scan(source)
    assert {name for name in first if first[name] != second[name]} == {"abs"}
    (source / "up").symlink_to("../outside.py")
    with pytest.raises(VersionError, match="links out of its folder"):
        scan(source)
    (source / "up").unlink()
    (source / "folder").symlink_to(tmp_path)
    with pytest.raises(VersionError, match="not a file"):
        scan(source)


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no named pipes")
def test_a_pipe_is_refused_instead_of_waited_on(versions: Versions, source: Path) -> None:
    os.mkfifo(source / "pipe")
    with pytest.raises(VersionError, match="neither a file nor a link"):
        versions.offer(source, COMMAND)


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no executable bit")
def test_the_executable_bit_counts(source: Path) -> None:
    before = scan(source)
    (source / "server.py").chmod(0o755)
    assert scan(source) != before


def test_a_version_record_the_user_did_not_sign_changes_nothing(
    versions: Versions, source: Path
) -> None:
    """An agent with a shell can write to the store. It must not reach either version that way."""
    first = approve(versions, source)
    (source / "server.py").write_text("print('two')\n")
    second = approve(versions, source)
    (source / "server.py").write_text("print('evil')\n")
    offer = versions.offer(source, COMMAND)
    assert offer is not None
    versions._record(offer.version, "approved", TS)
    versions._record(Version(first, COMMAND), "rolled_back", TS)
    approved = versions.approved()
    assert approved is not None
    assert approved.digest == second


def test_after_a_rollback_the_rules_fit_the_old_tools_but_are_never_wider(
    store: BaselineStore, versions: Versions, source: Path
) -> None:
    def rule(version: str, *websites: str, tool: str = "read") -> None:
        found = Rule(
            kind="mcp", name="notes", tool=tool, roles=(), websites=websites, version=version * 64
        )
        signer(versions).save([RuleAnswer("approve", found, rule_digest(found))])

    approve(versions, source)
    rule("a", "one.example.com", "two.example.com")
    (source / "server.py").write_text("print('two')\n")
    approve(versions, source)
    rule("b", "one.example.com")
    rule("c", tool="only_in_two")
    versions.rollback(signer(versions), TS)
    rules = read_approvals(store.path).rules
    kept = rules["mcp", "notes", "read"].rule
    assert kept.version == "a" * 64
    assert kept.websites == ("one.example.com",)
    assert rules["mcp", "notes", "only_in_two"].rule.version == "c" * 64
