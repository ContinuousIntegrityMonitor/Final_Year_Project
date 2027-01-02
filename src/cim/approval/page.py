"""The approval page as plain HTML: no script, nothing loaded from the internet (T-34)."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from html import escape

from cim.approval.waiting import Overview, WaitingItem
from cim.common import wording
from cim.common.approval import MIN_PASSPHRASE, rule_digest, subject
from cim.common.held import HeldStep
from cim.common.schema.policy import ANY_PLACE, Rule
from cim.common.session import SessionState
from cim.dashboard.style import BASE_CSS


def _dark() -> str:
    """The shared dark colours, chosen by the system: this page has no script for a button."""
    start = BASE_CSS.index(':root[data-theme="dark"]')
    block = BASE_CSS[start : BASE_CSS.index("}", start) + 1]
    colours = block.replace('[data-theme="dark"]', "")
    return f"@media (prefers-color-scheme: dark) {{ {colours} }}\n"


STYLE = (
    BASE_CSS
    + _dark()
    + """
body { overflow-wrap: anywhere; }
main { max-width: 46rem; margin: 0 auto; padding: 1.5rem 1rem 4rem; }
h1 { font-size: 1.75rem; margin: 0 0 0.5rem; }
h2 { margin: 2.25rem 0 0.75rem; }
h3 { margin: 0 0 0.5rem; }
p { margin: 0.5rem 0; }
.card { padding: 1.1rem 1.25rem; margin: 0 0 1rem; }
.card h2 { margin-top: 0; }
ul { list-style: disc; margin: 0.25rem 0 0.75rem; padding-left: 1.3rem; }
.note { border-left: 0.3rem solid; border-radius: 0.4rem; padding: 0.7rem 1rem; margin: 0.75rem 0; }
.note ul, .note p { margin: 0.2rem 0; }
.look { color: var(--warn); background: var(--warn-soft); }
.bad { color: var(--bad); background: var(--bad-soft); }
.ok { color: var(--ok); background: var(--ok-soft); }
pre { white-space: pre-wrap; overflow-wrap: anywhere; max-height: 24rem; overflow: auto;
  padding: 0.7rem 0.9rem; border: 1px solid var(--control); border-radius: 8px; margin: 0.4rem 0; }
fieldset { border: 0; padding: 0; margin: 0.9rem 0 0; }
legend { font-weight: 600; padding: 0; }
label.pick { display: flex; gap: 0.65rem; align-items: center; min-height: 2.75rem;
  cursor: pointer; }
input[type=radio], input[type=checkbox] { width: 1.3rem; height: 1.3rem; margin: 0; flex: none;
  accent-color: var(--accent); }
input[type=password] { display: block; width: 100%; max-width: 26rem; min-height: 2.75rem;
  font: inherit; padding: 0.6rem 0.75rem; margin: 0.3rem 0 0.9rem; color: var(--ink);
  background: var(--card); border: 1px solid var(--control); border-radius: 8px; }
"""
)

MOST_SHOWN = 200

Picks = Mapping[str, Sequence[str]]  # what was filled in, so a wrong passphrase loses nothing


def render(
    view: Overview,
    token: str,
    *,
    error: str = "",
    saved: str = "",
    picks: Picks | None = None,
    session: SessionState | None = None,
    held: Sequence[HeldStep] = (),
    carried: Sequence[str] = (),
) -> str:
    if not view.has_passphrase:
        return _setup(token, error)
    picks = picks or {}
    count = len(view.waiting) + len(held)
    head = "Nothing is waiting for your decision" if count == 0 else "Waiting for your decision"
    parts = [f"<h1>{head}</h1>"]
    if view.waiting:
        parts.append(
            '<p class="quiet">An AI agent may have suggested these rules. CIM wrote the sentences '
            "below from the rules themselves. Nothing here is allowed until you approve it.</p>"
        )
    parts += _messages(error, saved)
    if view.refused:
        parts.append(
            '<div class="note bad" role="alert"><p><strong>CIM refused '
            f"{_times(view.refused)} that you did not make.</strong> Something wrote an approval "
            "without your passphrase, or used an old one again. It has no effect.</p></div>"
        )
    if view.useless_private_paths:
        listed = "".join(f"<li>{_text(path)}</li>" for path in view.useless_private_paths)
        parts.append(
            '<div class="note bad" role="alert"><p><strong>These private files are not protected.'
            f"</strong> What is written here fits no file on any computer:</p><ul>{listed}</ul>"
            f"<p>{wording.USELESS_PATH}</p></div>"
        )
    form = []
    if held:
        form.append(_held_intro(len(held)))
        form += [_held(step, picks) for step in held]
        if view.waiting:
            form.append("<h2>Rules</h2>")
    form += [_card(item, picks) for item in view.waiting]
    if view.new_private_paths:
        form.append(_private(view.new_private_paths, picks))
    if session is not None and session.marked:
        form.append(_afresh(session, picks))
    if carried:
        form.append(_carried(carried, picks))
    if view.approved:
        form.append("<h2>Approved</h2>")
        form += [_approved(rule, view, picks) for rule in view.approved]
    if view.blocked:
        form.append("<h2>You said no to these</h2>")
        form += [_card(item, picks) for item in view.blocked]
    if view.private_paths:
        listed = "".join(f"<li>{_text(path)}</li>" for path in view.private_paths)
        form.append(f"<h2>Your private files</h2><div class='card'><ul>{listed}</ul></div>")
    if form:
        parts.append('<form method="post" action="/answers" autocomplete="off">')
        parts.append(_hidden(token))
        parts += form
        parts.append(
            '<div class="card"><h2>Save your answers</h2>'
            '<label for="passphrase">Your CIM passphrase</label>'
            '<input id="passphrase" name="passphrase" type="password" required '
            'autocomplete="off" aria-describedby="why">'
            '<p id="why" class="quiet">Only you know it, so an AI agent cannot approve for you. '
            "Never type it into a chat, and do not let the browser save it.</p>"
            '<button class="primary" type="submit">Save my answers</button></div></form>'
        )
    return _page(head, "".join(parts))


def render_problem(message: str) -> str:
    return _page(
        "CIM cannot show the rules",
        "<h1>CIM cannot show the rules</h1>"
        f'<div class="note bad" role="alert"><p>{_text(message, cut=False)}</p></div>'
        "<p>Until this is solved, CIM holds every action that needs a rule. "
        "Nothing can be approved here.</p>",
    )


def _setup(token: str, error: str) -> str:
    title = "Choose a passphrase"
    return _page(
        title,
        f"<h1>{title}</h1>"
        "<p>You need it each time you approve something. An AI agent on this computer does not "
        "know it, so it cannot approve for you. Set it before an agent starts to work here.</p>"
        + "".join(_messages(error, ""))
        + '<form class="card" method="post" action="/passphrase" autocomplete="off">'
        + _hidden(token)
        + f'<label for="new">New passphrase, at least {MIN_PASSPHRASE} characters</label>'
        '<input id="new" name="new" type="password" required autocomplete="off" '
        f'minlength="{MIN_PASSPHRASE}">'
        '<label for="again">The same passphrase again</label>'
        '<input id="again" name="again" type="password" required autocomplete="off">'
        '<p class="quiet">Three or four unrelated words work well. CIM does not save it and '
        "cannot recover it. Never type it into a chat, and do not let the browser save it.</p>"
        '<button class="primary" type="submit">Set passphrase</button></form>'
        '<p class="quiet">Did you already set one? Then somebody replaced CIM\'s records. '
        "Stop here and check with <code>cim verify-chain</code>.</p>",
    )


def _card(item: WaitingItem, picks: Picks) -> str:
    heading = f"t-{item.digest}"
    parts = [
        f'<section class="card" aria-labelledby="{heading}">',
        f'<h3 id="{heading}">{escape(item.title)}</h3>',
    ]
    if item.changes:
        parts.append(f"<p><strong>What is different</strong></p>{_list(item.changes)}")
        parts.append("<p><strong>The whole rule</strong></p>")
    parts.append(_list(item.sentences))
    if item.warnings:
        parts.append(
            f'<div class="note look"><strong>Look at this first</strong>{_list(item.warnings)}'
            "</div>"
        )
    if not item.seen:
        parts.append(
            '<div class="note look"><p>CIM has not seen this yet, so it cannot tell which version '
            "you would approve. Start it once, or run <code>cim inventory</code>, then reload "
            "this page.</p></div>"
        )
    elif item.rule.version is not None:
        parts.append(
            '<p class="quiet">Your approval is for the version that is here now. '
            "If it changes, CIM asks you again.</p>"
        )
    parts.append(_choices(item, picks))
    parts.append("</section>")
    return "".join(parts)


def _choices(item: WaitingItem, picks: Picks) -> str:
    name = f"answer-{item.digest}"
    picked = (picks.get(name) or [""])[0]
    no = "Keep as it is" if item.covered else "Keep blocked"
    parts = []
    if item.seen and item.rule.websites:
        kept = picks.get(f"site-{item.digest}") if picks else item.rule.websites
        boxes = "".join(
            f'<label class="pick"><input type="checkbox" name="site-{item.digest}" '
            f'value="{escape(site)}"{" checked" if site in (kept or ()) else ""}>'
            f"<span>{_website(site)}</span></label>"
            for site in item.rule.websites
        )
        parts.append(
            "<fieldset><legend>Websites you allow. Untick any you do not want.</legend>"
            f"{boxes}</fieldset>"
        )
    if item.seen and item.rule.fixed_places:
        promise = f"promise-{item.digest}"
        parts.append(  # never ticked for the user: it is their word, not the agent's
            f'<label class="pick"><input type="checkbox" name="{promise}" value="yes"'
            f"{' checked' if promise in picks else ''}><span>I promise that it contacts only the "
            "websites I allow. CIM does not check this. Leave it empty if you are not sure."
            "</span></label>"
        )
    choices = [("", "Decide later"), ("block", no)]
    if item.seen:
        choices.insert(1, ("approve", "Approve"))
    radios = "".join(
        f'<label class="pick"><input type="radio" name="{name}" value="{value}"'
        f"{' checked' if value == picked else ''}><span>{label}</span></label>"
        for value, label in choices
    )
    parts.append(f"<fieldset><legend>Your decision</legend>{radios}</fieldset>")
    return "".join(parts)


def _held_intro(count: int) -> str:
    number = "One step waits" if count == 1 else f"{count} steps wait"
    return (
        f"<p>{number} for you. Your assistant went on with the rest. Nothing below has happened "
        "yet. A yes counts once, for exactly what you see, and for one day. Then tell your "
        "assistant that it can go on.</p>"
    )


def _held(step: HeldStep, picks: Picks) -> str:
    heading, name = f"h-{step.number}", f"held-{step.number}-{step.fingerprint}"
    parts = [
        f'<section class="card" aria-labelledby="{heading}"><h3 id="{heading}">'
        f"{step.number}. {_text(wording.source(step.kind, step.name, step.tool))}</h3>",
        f"<p>{escape(wording.HELD[step.reason])}</p>",
    ]
    if step.places:
        listed = ", ".join(_text(place) for place in step.places)
        parts.append(f"<p><strong>It would go to</strong> {listed}</p>")
    elif step.reason in wording.PLACE_UNKNOWN:
        parts.append("<p><strong>It would go to</strong> a place that CIM does not know.</p>")
    label = "What it would run" if step.kind == "agent" and step.name == "command" else "The text"
    parts.append(f"<p><strong>{label}</strong></p><pre>{_whole(step.text)}</pre>")
    if step.marks:
        read = [
            f"{wording.source(mark.kind, mark.name, mark.tool)}, {_clock(mark.ts)} "
            f"({wording.shown(mark.rule)})"
            for mark in step.marks
        ]
        parts.append(f"<p><strong>Private data that was read before this</strong></p>{_list(read)}")
    if step.kind == "agent" and step.name == "command":
        parts.append(
            '<div class="note look"><p>CIM sees the command, not everything that a program does. '
            "With a yes it runs with the internet and with your files.</p></div>"
        )
    picked = (picks.get(name) or [""])[0]
    radios = "".join(
        f'<label class="pick"><input type="radio" name="{name}" value="{value}"'
        f"{' checked' if value == picked else ''}><span>{text}</span></label>"
        for value, text in (("", "Decide later"), ("approve", "Yes, once"), ("block", "No"))
    )
    parts.append(f"<fieldset><legend>Your decision</legend>{radios}</fieldset></section>")
    return "".join(parts)


def _whole(text: str) -> str:
    """All of it, with hidden and direction-changing characters written out."""
    return escape(
        "".join(c if c.isprintable() or c in "\n\t" else f"\\u{ord(c):04x}" for c in text)
    )


def _clock(ts: str) -> str:
    return escape(ts.replace("T", " ").replace("Z", " UTC"))


def _carried(paths: Sequence[str], picks: Picks) -> str:
    checked = " checked" if "release" in picks else ""
    some = paths[:MOST_SHOWN]
    listed = "".join(f"<li>{_text(path)}</li>" for path in some)
    more = len(paths) - len(some)
    if more > 0:
        listed += f"<li>and {more} more in the same folders</li>"
    digest = hashlib.sha256("\0".join(paths).encode()).hexdigest()
    return (
        '<section class="card"><h3>Files that may hold private data</h3>'
        "<p>Your assistant wrote these after it had read private data. In a new chat, CIM is "
        "careful again as soon as one of them is used.</p>"
        f"<details><summary>{len(paths)} files</summary><ul>{listed}</ul></details>"
        f'<input type="hidden" name="release-list" value="{digest}">'
        f'<label class="pick"><input type="checkbox" name="release" value="yes"{checked}>'
        "<span>I looked at them. They hold nothing private.</span></label></section>"
    )


def _approved(rule: Rule, view: Overview, picks: Picks) -> str:
    unused = view.unused.get(subject(rule), ())
    name = f"withdraw-{rule_digest(rule)}"
    checked = " checked" if name in picks else ""
    return (
        f'<section class="card"><h3>{escape(wording.title(rule))}</h3>'
        f"{_list(wording.sentences(rule))}"
        f"{_list(unused) if unused else ''}"
        f'<label class="pick"><input type="checkbox" name="{name}" value="yes"{checked}>'
        "<span>Take back this approval</span></label></section>"
    )


def _private(paths: Sequence[str], picks: Picks) -> str:
    checked = " checked" if "private" in picks else ""
    values = "".join(
        f'<input type="hidden" name="private-path" value="{escape(path)}">' for path in paths
    )
    listed = "".join(f"<li>{_text(path)}</li>" for path in paths)
    return (
        '<section class="card"><h3>More files to treat as private</h3>'
        f"<ul>{listed}</ul>"
        "<p>CIM already treats these as private. If you keep them, they stay private even when "
        "somebody takes them out of the rules file.</p>"
        f'{values}<label class="pick"><input type="checkbox" name="private" value="yes"{checked}>'
        "<span>Always keep these private</span></label></section>"
    )


def _afresh(session: SessionState, picks: Picks) -> str:
    if session.problem is not None:
        why = "<p>CIM cannot read its note about this, so it is careful.</p>"
    else:
        names = dict.fromkeys(
            wording.source(mark.kind, mark.name, mark.tool) for mark in session.marks
        )
        why = f"<p>It was read by:</p>{_list(list(names))}"
    checked = " checked" if "afresh" in picks else ""
    return (
        '<section class="card"><h3>Your agent has read private data</h3>'
        f"{why}<p>Since then, CIM holds what could send it out.</p>"
        '<div class="note look"><p>Start afresh only after you closed that chat and opened a new '
        "one. In the old chat the agent still remembers what it read, and could send it.</p></div>"
        f'<input type="hidden" name="marks" value="{marks_digest(session)}">'
        f'<label class="pick"><input type="checkbox" name="afresh" value="yes"{checked}>'
        "<span>I closed that chat. Start afresh.</span></label></section>"
    )


def marks_digest(session: SessionState) -> str:
    """Names what the user was shown, so that a later private read is not wiped out unseen."""
    shown = repr((session.marks, session.problem, session.latest))
    return hashlib.sha256(shown.encode()).hexdigest()


def _messages(error: str, saved: str) -> list[str]:
    found = []
    if error:
        found.append(f'<div class="note bad" role="alert"><p>{escape(error)}</p></div>')
    if saved:
        found.append(f'<div class="note ok" role="status"><p>{escape(saved)}</p></div>')
    return found


def _list(lines: Sequence[str]) -> str:
    return "<ul>" + "".join(f"<li>{escape(line)}</li>" for line in lines) + "</ul>"


def _text(value: str, *, cut: bool = True) -> str:
    return escape(wording.shown(value) if cut else value)


def _website(site: str) -> str:
    return "Any website, until private data was read" if site == ANY_PLACE else _text(site)


def _hidden(token: str) -> str:
    return f'<input type="hidden" name="token" value="{escape(token)}">'


def _times(count: int) -> str:
    return "one approval" if count == 1 else f"{count} approvals"


def _page(title: str, body: str) -> str:
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{escape(title)} · CIM</title><style>{STYLE}</style></head>"
        f"<body><main>{body}</main></body></html>"
    )
