"""The three-way check: what the user said, what the tool declares, what it does (T-24).

An ability is an effect and its target: a website, a folder, a program, or one of the five
roles. Names of tools do not count, so a renamed tool that does the same is the same.

    said  declared  seen   outcome
    no    yes       any    tell the user before the first use; hold it if it happens
    no    no        yes    block, with the strongest warning
    yes   no        yes    allow, and note that the maker does not mention it
    yes   yes       no     offer to remove the permission
    yes   no        no     the same offer
    yes   yes       yes    allow
    no    no        no     nothing

What a tool declares never gives it anything. A declaration only changes how CIM words a
problem. `judge` starts from `decide` and can hold more than it, never less.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Literal

from cim.common.policy import Action, Decision, decide, find_rule, site_covers
from cim.common.schema.policy import Policy, Rule
from cim.common.schema.skills import SkillBehaviourPayload
from cim.common.wording import shown

AbilityKind = Literal["role", "website", "folder", "program"]
Outcome = Literal["nothing", "allow", "note", "tell", "block", "offer_removal"]

ANY = "*"  # some website, folder or program, but it is not known which
ENOUGH_USES = 30  # the same warm-up as the behaviour profiles

# Places every program writes to. A change to the skill's own files is found by its hash.
_ORDINARY_FOLDERS = ("/tmp", "/var/tmp", "/dev/shm", "<skill>")
# "python3" in a rule means the installed one, not a file of that name somewhere else.
_PROGRAM_FOLDERS = ("/usr/bin", "/bin", "/usr/local/bin", "/usr/sbin", "/sbin")
# A rule with this role already tells the user that it needs a website, or anything at all.
_IMPLIED: dict[str, tuple[AbilityKind, ...]] = {
    "sends": ("website",),
    "brings_outside_text": ("website",),
    "runs_code": ("website", "folder", "program"),
}


@dataclass(frozen=True, order=True)
class Ability:
    kind: AbilityKind
    target: str


Abilities = frozenset[Ability]
# For a tool whose own description is not at hand: nobody can say that it kept quiet.
UNKNOWN: Abilities = frozenset(
    {Ability("website", ANY), Ability("folder", ANY), Ability("program", ANY)}
)


@dataclass(frozen=True)
class Finding:
    """One ability and the three answers about it."""

    ability: Ability
    said: bool
    declared: bool
    seen: bool

    @property
    def outcome(self) -> Outcome:
        return outcome(said=self.said, declared=self.declared, seen=self.seen)

    @property
    def held(self) -> bool:
        return self.seen and not self.said


@dataclass(frozen=True)
class Judgement:
    decision: Decision  # what the shared rules say on their own
    findings: tuple[Finding, ...] = ()

    @property
    def held(self) -> bool:
        return self.decision.held or any(finding.held for finding in self.findings)

    @property
    def strongest(self) -> bool:
        """It does something that neither the user nor its maker mentioned."""
        return any(finding.outcome == "block" for finding in self.findings)


def outcome(*, said: bool, declared: bool, seen: bool) -> Outcome:
    """The table. `seen` is False only after enough uses, or before the first one."""
    if said:
        if not seen:
            return "offer_removal"
        return "allow" if declared else "note"
    if declared:
        return "tell"
    return "block" if seen else "nothing"


def said_by(rule: Rule | None) -> Abilities:
    if rule is None:
        return frozenset()
    return frozenset(
        [
            *(Ability("role", role) for role in rule.roles),
            *(Ability("website", site) for site in rule.websites),
            *(Ability("folder", folder) for folder in rule.folders),
            *(Ability("program", program) for program in rule.programs),
        ]
    )


def before_first_use(rule: Rule | None, declared: Abilities) -> tuple[Finding, ...]:
    """What the tool declares and the rule does not mention. For the approval page."""
    said = said_by(rule)
    implied = with_implied(said)
    return tuple(
        Finding(ability, said=False, declared=True, seen=False)
        for ability in sorted(declared)
        if not covers(implied if ability.target == ANY else said, ability)
    )


def judge(
    policy: Policy,
    action: Action,
    declared: Abilities,
    seen: Abilities = frozenset(),
    *,
    marked: bool,
) -> Judgement:
    """May this action go ahead, and how serious is it if not?

    `seen` is what is about to happen, beside the websites already in `action.places`.

    A rule that names no folder has no limit on folders, and the same for programs. The user was
    told before approving it, so what the tool declares is then allowed. What it does not
    declare is blocked all the same.
    """
    rule = find_rule(policy, action.kind, action.name, action.tool)
    said = said_by(rule)
    doing = seen | {Ability("website", place) for place in action.places}
    findings = []
    for ability in sorted(doing):
        if _ordinary(ability):
            continue
        known = covers(declared, ability)
        limited = ability.kind == "website" or any(item.kind == ability.kind for item in said)
        allowed = covers(said, ability) or (rule is not None and not limited and known)
        findings.append(Finding(ability, said=allowed, declared=known, seen=True))
    return Judgement(decide(policy, action, marked=marked), tuple(findings))


def never_used(rule: Rule, declared: Abilities, used: Abilities, uses: int) -> tuple[Finding, ...]:
    """Approved websites, folders and programs that `uses` uses never needed.

    `used` holds items of the rule itself, as `needed` returns them. A role is never offered:
    it is a warning, and without it `decide` would hold less. Nor is a website of a rule with
    `fixed_places`: such a tool contacts its websites without naming them.
    """
    if uses < ENOUGH_USES:
        return ()
    return tuple(
        Finding(item, said=True, declared=covers(declared, item), seen=False)
        for item in sorted(said_by(rule) - used)
        if item.kind != "role" and not (item.kind == "website" and rule.fixed_places)
    )


def needed(rule: Rule, seen: Abilities, *, complete: bool) -> Abilities:
    """The websites, folders and programs of the rule that one use needed.

    `complete` says that `seen` holds all it did, as a trace of a script does. The arguments of
    an MCP call do not: a tool may contact a website that no argument names. When a kind is not
    known, all of its items count as needed, so an honest permission is not offered for removal.
    """
    found: set[Ability] = set()
    for item in said_by(rule):
        if item.kind == "role":
            continue
        same = [ability for ability in seen if ability.kind == item.kind]
        if any(_matches(item, ability) for ability in same) or (not same and not complete):
            found.add(item)
    return frozenset(found)


def seen_in_run(run: SkillBehaviourPayload) -> Abilities:
    """What one traced run of a skill did.

    The record holds no website names, only that something was contacted. The first program is
    the script's own interpreter, which CIM started.
    """
    contacted = any(egress.dest_class != "unix_socket" for egress in run.egress)
    return frozenset(
        [
            *([Ability("website", ANY)] if contacted else []),
            *(Ability("folder", folder) for folder in run.file_write_targets),
            *(Ability("program", program) for program in run.binaries_executed[1:]),
        ]
    )


def covers(have: Iterable[Ability], want: Ability) -> bool:
    """Is `want` among these abilities?

    When it is not known which website is meant, any website is enough: `decide` still holds an
    unknown place after a private read.
    """
    return any(_matches(item, want) for item in have)


def with_implied(abilities: Iterable[Ability]) -> Abilities:
    """Saying that it sends also says that it contacts something."""
    found = set(abilities)
    for ability in tuple(found):
        if ability.kind == "role":
            found |= {Ability(kind, ANY) for kind in _IMPLIED.get(ability.target, ())}
    return frozenset(found)


def explain(finding: Finding) -> str:
    """One fixed sentence. Only the target can come from the tool, so it is quoted."""
    what = _WORDS[finding.ability.kind](finding.ability.target)
    match finding.outcome:
        case "tell" if finding.held:
            return f"Held: it wants to {what}. It says so itself, but you have not approved it."
        case "tell":
            return f"It says it can {what}. Your rule does not mention this."
        case "block":
            return f"Blocked: it tried to {what}. You did not approve this and it never said so."
        case "note":
            return f"Allowed: it can {what}, as you approved. Its maker does not mention this."
        case "offer_removal":
            return f"You allowed it to {what}, but CIM has not seen it do so. You can remove this."
        case "allow":
            return f"Allowed: it can {what}."
        case _:
            return ""


def _ordinary(ability: Ability) -> bool:
    if ability.kind != "folder" or ability.target == ANY:
        return False
    return any(_folder_covers(folder, ability.target) for folder in _ORDINARY_FOLDERS)


def _matches(have: Ability, want: Ability) -> bool:
    if have.kind != want.kind:
        return False
    if ANY in (have.target, want.target):
        return True
    match have.kind:
        case "website":
            return site_covers(have.target, want.target)
        case "folder":
            return _folder_covers(have.target, want.target)
        case "program":
            return _program_covers(have.target, want.target)
        case _:
            return have.target == want.target


def _folder_covers(folder: str, path: str) -> bool:
    """A folder includes everything below it. Links are followed, so none can lead outside."""
    top = os.path.expanduser(folder.removesuffix("/*"))
    full = os.path.expanduser(path)
    return _inside(os.path.normpath(top), os.path.normpath(full)) and _inside(
        os.path.realpath(top), os.path.realpath(full)
    )


def _inside(folder: str, path: str) -> bool:
    folder, path = os.path.normcase(folder), os.path.normcase(path)
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def _program_covers(approved: str, program: str) -> bool:
    if approved == program:
        return True
    folder, name = os.path.split(program)
    return name == approved and folder in _PROGRAM_FOLDERS


def _quoted(target: str) -> str:
    return f"“{shown(target)}”"


_ROLE_WORDS = {
    "reads_private": "read private data",
    "brings_outside_text": "bring in text from outside",
    "sends": "send data out",
    "changes": "change or delete things",
    "runs_code": "run code",
}
_WORDS: dict[AbilityKind, Callable[[str], str]] = {
    "role": lambda target: _ROLE_WORDS.get(target, "do something unknown"),
    "website": lambda t: "contact a website" if t == ANY else f"contact {_quoted(t)}",
    "folder": lambda t: "use files on this computer" if t == ANY else f"use files in {_quoted(t)}",
    "program": lambda t: "start other programs" if t == ANY else f"start {_quoted(t)}",
}
