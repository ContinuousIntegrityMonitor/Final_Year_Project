"""The text a user gives to their agent, so that it can fill in a rule (T-24 part 2).

It holds the user's own sentence, the fixed form and the names of the tools. It leaves out the
tools' descriptions: a server writes those, and they could talk the agent into a wide rule.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from cim.common.wording import shown

_TEXT = """\
Fill in CIM's rule form for the {kind} "{name}".

What I want it for, in my own words:
{purpose}

Add one [[rules]] block per tool to this file, and change nothing else in it:
{path}

    [[rules]]
    kind = "{kind}"
    name = "{name}"
{tool_line}    roles = []
    websites = []
    folders = []
    programs = []

roles: every one of these that is true, also when it is only possible:
  reads_private        it can read keys, mail, records or other private data
  brings_outside_text  it returns text written by strangers, such as web pages or issues
  sends                it can send data out of this computer
  changes              it can change or delete something
  runs_code            it can run a program or script
websites: only the ones my sentence needs, such as api.example.com. No https:// and no path.
  Use "*" (any website) only if the tool is for browsing.
folders, programs: only the ones my sentence needs.
  In a Windows path write / and not \\, such as "C:/work".
{tools}
If my sentence does not say something, leave it out and tell me. Do not guess.
You cannot approve the rule. I do that myself, with: cim rules review
"""


def request_text(kind: str, name: str, purpose: str, path: Path, tools: Sequence[str] = ()) -> str:
    listed = ""
    if tools:
        listed = "The tools are:\n" + "".join(f"  {shown(tool)}\n" for tool in sorted(tools))
    return _TEXT.format(
        kind=kind,
        name=shown(name),
        purpose="\n".join(f"  {line}" for line in purpose.strip().splitlines()),
        path=path,
        tool_line='    tool = "..."\n' if kind == "mcp" else "",
        tools=listed,
    )
