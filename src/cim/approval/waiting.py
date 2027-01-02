"""What waits for the user's decision, and what was decided. Reads only."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from cim.common import wording
from cim.common.approval import (
    Approvals,
    ApprovedRules,
    Subject,
    is_narrower,
    rule_digest,
    subject,
)
from cim.common.declared import declared_in_text
from cim.common.policy import load_policy, protects_nothing, rules_path
from cim.common.schema.mcp import McpPinPayload
from cim.common.schema.policy import Rule
from cim.common.schema.skills import SkillArtefactPayload
from cim.common.store import BaselineStore
from cim.common.threeway import Abilities, before_first_use, explain, never_used
from cim.common.usage import Usage
from cim.mcp.declared import declared_by
from cim.mcp.inventory import entry_digest
from cim.skills.digest import hash_files, tree_digest

VersionOf = Callable[[Rule], str | None]


@dataclass(frozen=True)
class WaitingItem:
    """One proposed rule. All text is plain: escape it before putting it in a page."""

    digest: str  # names this exact proposal
    rule: Rule  # as proposed, with the version CIM sees now
    title: str
    sentences: tuple[str, ...]
    warnings: tuple[str, ...]
    changes: tuple[str, ...]  # against the rule in force; empty when there is none
    seen: bool  # False: CIM does not know its version yet, so it cannot be approved
    covered: bool  # an approved rule already applies to it and stays if this one is refused


@dataclass(frozen=True)
class Overview:
    waiting: tuple[WaitingItem, ...]
    blocked: tuple[WaitingItem, ...]  # the user said no; they can still change their mind
    approved: tuple[Rule, ...]
    proposals: dict[Subject, str]  # for each approved rule, the proposal to turn off with it
    new_private_paths: tuple[str, ...]  # in the file, already used, not yet fixed by the user
    private_paths: tuple[str, ...]  # fixed by the user
    refused: int  # records that look like an approval but were not made by the user
    has_passphrase: bool
    unused: dict[Subject, tuple[str, ...]]  # approved, but never needed: can be removed
    useless_private_paths: tuple[str, ...] = ()  # they protect no file; never offered to keep


def waiting_items(store: Path) -> tuple[WaitingItem, ...]:
    return overview(store).waiting


def overview(store: Path, version_of: VersionOf | None = None) -> Overview:
    """Raises PolicyError when the rules file or the user's answers cannot be trusted."""
    state = ApprovedRules(store).approvals()
    proposed = load_policy(rules_path(store))
    look_up = version_of or stored_versions(store)
    declares = stored_declarations(store)
    waiting: list[WaitingItem] = []
    blocked: list[WaitingItem] = []
    proposals = {key: answer.proposal for key, answer in state.rules.items()}
    for rule in proposed.rules:
        # The version comes from what CIM has seen, never from the file.
        rule = rule.model_copy(update={"version": look_up(rule)})
        digest = rule_digest(rule)
        answer = state.rules.get(subject(rule))
        current = answer.rule if answer is not None else None
        if current is not None and current.version == rule.version and is_narrower(rule, current):
            proposals[subject(rule)] = digest
            continue
        decided = state.answered.get(digest)
        if decided == "approve" and answer is not None and answer.proposal == digest:
            continue  # approved with some websites taken out
        item = _item(rule, digest, current, state, declares(rule))
        (blocked if decided in ("block", "withdraw") else waiting).append(item)
    private = tuple(p for p in state.private_paths if not protects_nothing(p))
    in_file = [p for p in proposed.private_paths if p not in state.private_paths]
    both = dict.fromkeys((*state.private_paths, *proposed.private_paths))
    return Overview(
        waiting=tuple(waiting),
        blocked=tuple(blocked),
        approved=tuple(answer.rule for answer in state.rules.values()),
        proposals=proposals,
        new_private_paths=tuple(p for p in in_file if not protects_nothing(p)),
        private_paths=private,
        refused=len(state.refused),
        has_passphrase=state.approver is not None,
        unused={key: _unused(store, answer.rule) for key, answer in state.rules.items()},
        useless_private_paths=tuple(p for p in both if protects_nothing(p)),
    )


def needs_version(rule: Rule) -> bool:
    return rule.kind != "agent"


def _item(
    rule: Rule, digest: str, current: Rule | None, state: Approvals, declared: Abilities
) -> WaitingItem:
    whole_server = (rule.kind, rule.name, None)
    return WaitingItem(
        digest=digest,
        rule=rule,
        title=wording.title(rule),
        sentences=tuple(wording.sentences(rule)),
        warnings=(
            *(explain(finding) for finding in before_first_use(rule, declared)),
            *wording.warnings(rule),
        ),
        changes=tuple(wording.changes(current, rule)) if current is not None else (),
        seen=rule.version is not None or not needs_version(rule),
        covered=current is not None or whole_server in state.rules,
    )


def _unused(store: Path, rule: Rule) -> tuple[str, ...]:
    used = Usage(store).read(rule)
    found = never_used(rule, frozenset(), used.items, used.uses)
    return tuple(explain(finding) for finding in found)


def stored_declarations(store: Path) -> Callable[[Rule], Abilities]:
    """What each tool or skill says about itself, as in the newest record of it."""
    tools: dict[str, dict[str, Abilities]] = {}
    skills: dict[str, Abilities] = {}
    if store.is_file():
        with BaselineStore(store) as opened:
            records = opened.read_records()
        for record in records:
            if record.kind != "artefact":
                continue
            try:
                payload = json.loads(record.payload)
                if isinstance(payload, dict) and "skill_id" in payload:
                    skill = SkillArtefactPayload.model_validate(payload)
                    skills[skill.skill_id] = declared_in_text(skill.description)
                    continue
                pin = McpPinPayload.model_validate(payload)
            except ValueError:  # an edited row, or another kind of record
                continue
            tools[pin.server_id] = {str(tool.get("name")): declared_by(tool) for tool in pin.tools}

    def look_up(rule: Rule) -> Abilities:
        if rule.kind == "skill":
            return skills.get(rule.name, frozenset())
        listed = tools.get(rule.name, {}) if rule.kind == "mcp" else {}
        if rule.tool is not None:
            return listed.get(rule.tool, frozenset())
        return frozenset().union(*listed.values())

    return look_up


def stored_versions(store: Path) -> VersionOf:
    """A tool as in the newest tool list in the store; a skill as its files are on disk now."""
    tools, skill_roots = _stored(store)

    def look_up(rule: Rule) -> str | None:
        if rule.kind == "skill":
            root = skill_roots.get(rule.name)
            return _skill_version(Path(root)) if root is not None else None
        if rule.kind == "agent":
            return None
        versions = tools.get(rule.name, {})
        if rule.tool is not None:
            return versions.get(rule.tool)
        if not versions or None in versions.values():
            return None
        return entry_digest(versions)

    return look_up


def stored_tools(store: Path, server_id: str) -> tuple[str, ...]:
    return tuple(_stored(store)[0].get(server_id, {}))


def _stored(store: Path) -> tuple[dict[str, dict[str, str | None]], dict[str, str]]:
    """For each server its tools and their versions, and the folder of each skill."""
    tools: dict[str, dict[str, str | None]] = {}
    skill_roots: dict[str, str] = {}
    if not store.is_file():
        return tools, skill_roots
    with BaselineStore(store) as opened:
        records = opened.read_records()
    for record in records:
        if record.kind != "artefact":
            continue
        try:
            payload = json.loads(record.payload)
            if isinstance(payload, dict) and "skill_id" in payload:
                skill = SkillArtefactPayload.model_validate(payload)
                skill_roots[skill.skill_id] = skill.root
                continue
            pin = McpPinPayload.model_validate(payload)
        except ValueError:  # an edited row, or another kind of record
            continue
        versions: dict[str, str | None] = {}
        for tool in pin.tools:
            name = tool.get("name")
            if isinstance(name, str) and name:
                # A name offered twice has no single version, so it cannot be approved.
                versions[name] = None if name in versions else entry_digest(tool)
        tools[pin.server_id] = versions
    return tools, skill_roots


def _skill_version(root: Path) -> str | None:
    try:
        return tree_digest(hash_files(root)) if root.is_dir() else None
    except (OSError, ValueError):
        return None
