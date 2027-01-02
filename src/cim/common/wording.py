"""Rules in fixed plain sentences (T-24 part 2). The approval page and the dashboard share them.

Nothing here repeats what an agent or a server says about itself. Names, websites, folders and
programs do come from outside: `shown` makes hidden characters visible, and the page still has
to escape the text for HTML.
"""

from __future__ import annotations

import posixpath
import re
from collections.abc import Sequence

from cim.common.schema.policy import ANY_PLACE, Role, Rule, SubjectKind

_CAN: dict[Role, str] = {
    "reads_private": "read private data, such as keys, mail or records",
    "brings_outside_text": "bring in text from outside, which can hide instructions for the agent",
    "sends": "send data out",
    "changes": "change or delete things",
    "runs_code": "run programs on this computer",
}
# A whole drive, network share or home folder, or the folder that holds all homes.
_WHOLE_COMPUTER = re.compile(
    r"\.|\.\.(/.*)?|//?|~|\$home|\$\{home\}|\$env:userprofile|%(userprofile|homepath|systemdrive)%"
    r"|(//[?.]/)?([a-z]:)?(/users|/home)?|//[^/]+(/[^/]+)?"
)
_RUNS_ANYTHING = frozenset(
    "bash sh zsh fish dash cmd powershell pwsh python python3 py node deno bun ruby perl php"
    " env sudo xargs ssh docker npx uvx".split()
)
_LONGEST = 120
# Why a step waits for the user, on the approval page.
HELD = {
    "new_place": "It would contact a website or person that you have not approved.",
    "send_after_private_read": "It could send out private data that was read earlier.",
    "undeclared": "It would do something that neither you nor the tool's maker had mentioned.",
    "new_folder": "It would use a folder that you have not approved.",
    "git_settings": "It would change where your code is sent, or which programs git starts.",
    "too_many_records": "The answer holds more private records than your rule allows.",
    "asked": "Your assistant says that this needs the internet and your files at the same time.",
}
PLACE_UNKNOWN = frozenset({"send_after_private_read", "asked"})
PROMISE = (
    "It relies on your promise that it contacts these websites and nothing else. "
    "CIM does not check this."
)

USELESS_PATH = (
    "Write where the folder starts, such as ~/patients/* for one in your home folder, "
    "or */patients/* for every folder with that name."
)


def held_text(why: str, number: int | None, verb: str = "Held") -> str:
    """What the agent reads when CIM holds a step.

    It names what was stopped and what to do now. Without that, an agent tries the same thing in
    another way, or gives up the work that could go on. It never suggests another way.
    """
    if number is None:
        return (
            f"{verb} by CIM: {why}. It was not let through. Do not try it another way. Go on with "
            "the rest of the work, and tell the user at the end that CIM held it."
        )
    return (
        f"{verb} by CIM, number {number}: {why}. It was not let through. Do not try it another "
        "way. Go on with the rest of the work. At the end, tell the user what is waiting and that "
        "they can answer with: cim rules review. Repeat exactly this step only after the user "
        "says that it is approved."
    )


def shown(text: str) -> str:
    """The text with hidden, control and direction-changing characters written out."""
    visible = "".join(char if char.isprintable() else f"\\u{ord(char):04x}" for char in text)
    # A name with quotation marks could end its own quote and go on as one of CIM's sentences.
    visible = "".join("'" if char in '"“”„‟«»' else char for char in visible)
    return visible if len(visible) <= _LONGEST else f"{visible[:_LONGEST]}… (cut)"


def title(rule: Rule) -> str:
    if rule.kind == "mcp" and rule.tool is None:
        return f"Every tool from provider “{shown(rule.name)}”"
    return source(rule.kind, rule.name, rule.tool)


# The names a rule uses for what the agent does by itself (`_BUILT_IN` in cim.hook.check).
AGENT_STEPS = {
    "read": "opening a file",
    "search": "searching through files",
    "write": "changing a file",
    "command": "running a command",
    "fetch": "opening a website",
    "web_search": "searching the web",
    "other": "using a tool that CIM does not know",
}


def source(kind: SubjectKind, name: str, tool: str | None) -> str:
    """One tool or skill by its name. An MCP server without a tool is a provider."""
    if kind == "skill":
        return f"Skill “{shown(name)}”"
    if kind == "agent" and name in AGENT_STEPS:
        return f"Your assistant: {AGENT_STEPS[name]}"
    if kind == "agent":
        return f"The agent's own tool “{shown(name)}”"
    if tool is None:
        return f"Provider “{shown(name)}”"
    return f"Tool “{shown(tool)}” from provider “{shown(name)}”"


def sentences(rule: Rule) -> list[str]:
    """Everything the rule says. All five roles are named, so a missing one can be noticed."""
    can = [text for role, text in _CAN.items() if role in rule.roles]
    cannot = [text for role, text in _CAN.items() if role not in rule.roles]
    lines = [f"It can {text}." for text in can]
    if cannot:
        lines.append(f"The rule says it does not: {'; '.join(cannot)}.")
        lines.append("If you know that one of these is wrong, do not approve the rule.")
    named = [site for site in rule.websites if site != ANY_PLACE]
    if ANY_PLACE in rule.websites:
        after = f"only {_listed(named)}" if named else "none"
        lines.append(
            f"It may contact any website until private data was read. After that: {after}."
        )
    elif named:
        lines.append(f"Websites it may contact: {_listed(named)}.")
    else:
        lines.append("No website is approved for it.")
    if rule.fixed_places:
        lines.append(PROMISE)
    if rule.folders:
        check = (
            "CIM checks the folders that a call names. What the provider does by itself is "
            "limited only when CIM starts it in a sandbox."
            if rule.kind == "mcp"
            else "CIM does not check this yet."
        )
        lines.append(f"Folders it may use: {_listed(rule.folders)}. {check}")
    if "reads_private" in rule.roles:
        lines.append(
            f"One answer may hold at most {rule.records_at_once} records, such as patients, and "
            f"all answers in one chat at most {rule.records_in_chat}."
        )
    if rule.programs:
        allowed = f"Programs it may run: {_listed(rule.programs)}."
        checked = (
            "CIM never holds these." if rule.kind == "agent" else "CIM does not check this yet."
        )
        lines.append(f"{allowed} {checked}")
    return lines


def warnings(rule: Rule) -> list[str]:
    """What to look at twice before saying yes."""
    found = []
    if "reads_private" in rule.roles and rule.websites:
        found.append(
            "It can read private data and contact websites. "
            "Private data could end up on any website listed here."
        )
    if rule.fixed_places:
        found.append(
            "With the promise, CIM lets it work after private data was read. "
            "If the promise is wrong, private data can leave."
        )
    if rule.kind == "agent" and rule.programs:
        found.append(
            "The programs listed here also run after private data was read. "
            "One that can contact a website could send it out."
        )
    if "runs_code" in rule.roles:
        found.append("CIM cannot see everything that a program does once it runs.")
    if rule.kind == "mcp" and rule.tool is None:
        found.append(
            "This covers every tool of this provider. Give its riskiest tools a rule of their own."
        )
    for site in rule.websites:
        if site.startswith("*."):
            found.append(f"{shown(site)} means every website that ends in {shown(site[1:])}.")
        if any(label.startswith("xn--") for label in site.split(".")):
            found.append(f"{shown(site)} uses special letters and can look like another website.")
    for folder in rule.folders:
        if _covers_all(folder):
            found.append(f"The folder {shown(folder)} covers almost everything on this computer.")
    for program in rule.programs:
        base = program.replace("\\", "/").rsplit("/", 1)[-1].casefold().removesuffix(".exe")
        if base in _RUNS_ANYTHING:
            found.append(f"{shown(program)} can be used to run anything else.")
    names = (rule.name, rule.tool or "", *rule.folders, *rule.programs)
    if any(not name.isascii() or not name.isprintable() for name in names):
        found.append("A name here has unusual characters. It can look like another name.")
    return found


def _covers_all(folder: str) -> bool:
    """Both ways of writing a path count on every system: the rule can come from another one."""
    path = folder.replace("\\", "/").strip().casefold().rstrip("*")
    return _WHOLE_COMPUTER.fullmatch(posixpath.normpath(path)) is not None


def changes(old: Rule, new: Rule) -> list[str]:
    """What is different from the rule that is in force."""
    lines = []
    if old.version != new.version:
        lines.append("It has changed since you approved it.")
    for role, text in _CAN.items():
        if role in new.roles and role not in old.roles:
            lines.append(f"New: it can {text}.")
        if role in old.roles and role not in new.roles:
            lines.append(f"The rule no longer says that it can {text}.")
    if new.fixed_places and not old.fixed_places:
        lines.append(f"New: {PROMISE}")
    if new.records_at_once != old.records_at_once:
        lines.append(f"Records in one answer: {new.records_at_once}, was {old.records_at_once}.")
    if new.records_in_chat != old.records_in_chat:
        lines.append(f"Records in one chat: {new.records_in_chat}, was {old.records_in_chat}.")
    for what, before, after in (
        ("website", old.websites, new.websites),
        ("folder", old.folders, new.folders),
        ("program", old.programs, new.programs),
    ):
        added = [item for item in after if item not in before]
        gone = [item for item in before if item not in after]
        if added:
            lines.append(f"New {what}: {_listed(added)}.")
        if gone:
            lines.append(f"No longer listed, {what}: {_listed(gone)}.")
    return lines


def _listed(items: Sequence[str]) -> str:
    return ", ".join(shown(item) for item in items)
