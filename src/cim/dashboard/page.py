"""Render the status board as a page a person without a coding background can read.

Each section answers one question: is everything all right (Home), what needs a look, what is
installed (Tools, Skills), what is allowed (Your rules), what happened (Activity), can I believe
CIM (CIM's health). The account and help come last. Without scripts all sections follow each other
on one page.

The server renders everything, once. The script fetches the same page every few seconds and
swaps the parts (`data-part`) that differ, so the first paint and the live view cannot disagree.
"""

from __future__ import annotations

import hashlib
import html
from pathlib import Path

from cim.common import wording
from cim.common.happened import LIMITS, Report
from cim.common.held import HeldStep
from cim.dashboard import reasons, technical, words
from cim.dashboard.board import (
    HELD_STEP_CODE,
    PRIVATE_READ_CODE,
    Board,
    Careful,
    RuleInForce,
)
from cim.dashboard.evidence import Evidence, Key
from cim.dashboard.style import BASE_CSS
from cim.mcp.envelope import WARMUP

STATIC = Path(__file__).with_name("static")
FONT = "atkinson-hyperlegible-next.woff2"
ROWS_SHOWN = 25  # a longer list folds, so a 150-tool provider stays readable
LINES_SHOWN = 8
LATEST_SHOWN = 4
REPORTS_SHOWN = 5
HELPER = "the person who set up CIM"  # the account can put a name here

_FONT_CSS = f"""
@font-face {{
  font-family: "Atkinson Hyperlegible Next";
  src: url("/static/{FONT}") format("woff2");
  font-weight: 200 800;
  font-display: swap;
}}
"""

_HELPER_SPAN = f'<span class="helper">{HELPER}</span>'

# One shape per state, so the states differ without colour.
_SHAPES = {
    "normal": '<circle cx="12" cy="12" r="9"/><path d="M8 12.5l2.7 2.7L16 9.5"/>',
    "learning": '<circle cx="12" cy="12" r="9" stroke-dasharray="4 3"/><path d="M12 7v5l3 2"/>',
    "attention": '<path d="M12 3.5L21.5 20h-19z"/><path d="M12 10v4.5M12 17.3v.1"/>',
    "broken": '<path d="M8 3h8l5 5v8l-5 5H8l-5-5V8z"/><path d="M9 9l6 6M15 9l-6 6"/>',
    "empty": '<circle cx="12" cy="12" r="9"/><path d="M8 12h8"/>',
}

# Before the first paint: the chosen colours and text size, and one section at a time.
_EARLY_SCRIPT = (
    '(function(){var r=document.documentElement,a={};r.classList.add("js");'
    'try{a=JSON.parse(localStorage.getItem("cim-account"))||{};}catch(e){}'
    'if(a.theme==="dark"||(a.theme!=="light"&&matchMedia("(prefers-color-scheme: dark)").matches))'
    'r.setAttribute("data-theme","dark");if(a.size==="large")r.style.fontSize="118.75%";})();'
)


def render_page(
    board: Board,
    *,
    connected: bool | None = None,
    demo: bool = False,
    demo_token: str = "",
    live: bool = False,
) -> str:
    """Return a full HTML document. Every value from the store is escaped.

    `live` is for the page a running dashboard serves; without it the page is a saved copy.
    """
    tool_connected = bool(board.tools) if connected is None else connected
    cards = words.attention(board)
    parts = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        "<title>CIM</title>",
        f"<script>{_EARLY_SCRIPT}</script>",
        f"<style>{_FONT_CSS if live else ''}{BASE_CSS}{_static('page.css')}</style>",
        "</head>",
        f'<body data-demo-token="{_e(demo_token) if demo else ""}"{" data-live" if live else ""}>',
        '<a class="skip" href="#main">Skip to the page</a>',
        '<div class="shell">',
        _rail(len(cards) + len(board.rules.waiting) + len(board.held_steps)),
        '<main id="main" tabindex="-1">',
        f'<div id="offline" role="alert" hidden>{_OFFLINE}</div>',
        _part("alarm", _alarm(board)),
        _view("home", "Home", _home(board, cards)),
        _view("look", "Needs a look", _look(board, cards)),
        _view("tools", "Tools", _tools(board)),
        _view("skills", "Skills", _skills(board)),
        _view("rules", "Your rules", _rules(board)),
        _view("activity", "Activity", _activity(board)),
        _view("happened", "What happened?", _happened(board)),
        _view("health", "CIM’s health", _health(board)),
        _view("account", "Your account", _ACCOUNT),
        _view("help", "Help", _HELP),
        '<div class="updates"><span id="live-state">This page updates by itself.</span>'
        '<button type="button" id="pause">Pause updates</button></div>',
        "</main></div>",
    ]
    if demo:
        parts.extend([_EXCHANGE, _part("demo", _demo_bar(board, tool_connected))])
    parts.extend([f"<script>\n{_static('page.js')}</script>", "</body>", "</html>"])
    return "\n".join(parts)


def _static(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


def _part(part_id: str, body: str, *, live_region: bool = False) -> str:
    """A piece the script may swap. `data-part` changes when, and only when, the piece does."""
    mark = hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]
    role = ' role="status"' if live_region else ""
    return f'<div id="{part_id}" data-part="{mark}"{role}>{body}</div>'


def _view(view_id: str, title: str, body: str) -> str:
    return f'<section class="view" id="{view_id}" data-title="{title}">{body}</section>'


def _heading(title: str, lead: str = "") -> str:
    return f'<h1 tabindex="-1">{title}</h1>' + (f'<p class="lead">{lead}</p>' if lead else "")


def _icon(state: str) -> str:
    return (
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
        f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{_SHAPES[state]}</svg>'
    )


def _state(state: str, text: str, tag: str = "span") -> str:
    return f'<{tag} class="state {state}">{_icon(state)}<span>{_e(text)}</span></{tag}>'


def _rail(waiting: int) -> str:
    number = f'<b aria-label="{waiting} to look at">{waiting}</b>' if waiting else ""
    main = _part(
        "rail-main",
        '<ul><li><a href="#home">Home</a></li>'
        f'<li><a href="#look">Needs a look{number}</a></li>'
        '<li><a href="#tools">Tools</a></li><li><a href="#skills">Skills</a></li>'
        '<li><a href="#rules">Your rules</a></li>'
        '<li><a href="#activity">Activity</a></li>'
        '<li><a href="#happened">What happened?</a></li>'
        '<li><a href="#health">CIM’s health</a></li></ul>',
    )
    return (
        '<header class="rail"><p class="brand"><strong>CIM</strong>'
        "<span>Watches the tools and skills your assistant uses</span></p>"
        '<button type="button" id="menu" aria-expanded="false" aria-controls="sections">Menu'
        f'</button><nav id="sections" aria-label="Sections">{main}'
        '<ul><li><a href="#account"><span id="account-name">Your account</span></a></li>'
        '<li><a href="#help">Help</a></li></ul></nav></header>'
    )


_OFFLINE = (
    f'<div class="alarm">{_icon("empty")}<h2 style="margin:0">This page lost its connection to CIM'
    "</h2><p>Nothing shown here is up to date any more. Check that the CIM dashboard is still "
    "running on this computer. The page connects again by itself.</p></div>"
)


def _alarm(board: Board) -> str:
    """Shown above every section: nothing else can be believed while the history is damaged."""
    if board.chain_ok:
        return ""
    found = words.summary(board, [])
    return (
        f'<div class="alarm">{_icon("broken")}<p><strong>{_e(found.title)}</strong></p>'
        f'<p>{_text(found.text)} <a href="#health">See what CIM found</a></p></div>'
    )


def _home(board: Board, cards: list[words.Attention]) -> str:
    found = words.summary(board, cards)
    text, extra = _text(found.text), ""
    if found.overall in {"learning", "normal"} and not board.monitor.watching:
        text += " This is based on what CIM recorded earlier. It is not watching live right now."
    if found.overall == "empty":
        extra = (
            '<details id="d-start"><summary>How to connect CIM (for the person who sets it up)'
            "</summary><p>Run a tool provider through CIM with "
            "<code>cim proxy --db store.sqlite -- &lt;server command&gt;</code>, or load a list of "
            "tools with <code>cim inventory</code>.</p></details>"
        )
    if found.overall == "broken":  # the alarm above every section already says it
        answer = _heading("What CIM last recorded")
    else:
        answer = (
            f'<div class="answer {found.overall}">{_icon(found.overall)}'
            f'<h1 id="status" tabindex="-1">{_e(found.title)}</h1><p>{text}</p>{extra}</div>'
        )
    return _part("answer", answer, live_region=True) + _part("home-status", _where(board, cards))


def _where(board: Board, cards: list[words.Attention]) -> str:
    """What is where, one row each, with the problem on the row it belongs to."""
    if board.empty and not cards and not board.rules.waiting and not board.held_steps:
        return ""
    providers, skills = words.providers(board), words.skills(board)
    tools = [thing for item in providers for thing in item.tools]
    monitor = board.monitor
    if monitor.watching:
        watching = "Watching now, but not everything" if monitor.parts_down else "Watching now"
        own = "attention" if monitor.parts_down else "normal"
    else:
        watching, own = "Not watching live right now", "attention" if monitor.stopped else "empty"
    if not board.chain_ok:
        own, watching = "broken", "History damaged"
    rows = [
        (
            "tools",
            f"{words.count(len(tools), 'tool')} from {words.count(len(providers), 'provider')}",
            "What your assistant can use outside the chat, such as email",
            _summed(cards, "tool", tools),
        ),
        (
            "skills",
            words.count(len(skills), "skill"),
            "Stored instructions your assistant follows for certain jobs",
            _summed(cards, "skill", skills),
        ),
        ("health", "CIM itself", "Keeps the history that this page is built on", (own, watching)),
    ]
    steps = [a for a in board.alerts if a.code in (HELD_STEP_CODE, PRIVATE_READ_CODE)]
    held = sum(1 for card in cards if card.kind == "agent")
    if steps or board.careful:
        seen = ("normal", "Nothing to look at")
        if held:
            seen = ("attention", f"{held} to look at")
        elif board.careful:
            seen = ("learning", "CIM is being careful")
        about = "The steps it takes by itself, such as opening a file or running a command"
        rows.insert(2, ("look" if held else "rules", "Your assistant", about, seen))
    listed = "".join(
        f'<li><div><a href="#{link}"><strong>{title}</strong></a><p class="quiet">{about}</p></div>'
        f"<div>{_state(*state)}</div></li>"
        for link, title, about, state in rows
    )
    body = f'<ul class="rows where">{listed}</ul>'
    if board.careful:
        body += (
            "<h2>CIM is being careful</h2><p>Your assistant has read private data. Until you start "
            'afresh, some of its work may be stopped. <a href="#careful">What this means</a></p>'
        )
    titles = [*map(_held_title, board.held_steps), *(rule.title for rule in board.rules.waiting)]
    if titles:
        body += '<h2>Waiting for your decision</h2><ul class="rows">'
        body += "".join(
            f'<li><a href="#waiting">{_e(title)}</a></li>' for title in titles[:LATEST_SHOWN]
        )
        more = len(titles) - LATEST_SHOWN
        body += f'<li><a href="#waiting">And {more} more</a></li></ul>' if more > 0 else "</ul>"
    if cards:
        items = "".join(
            f'<li><a href="#issue-{_key(card.key)}">{_e(card.title)}</a></li>'
            for card in cards[:LATEST_SHOWN]
        )
        more = len(cards) - LATEST_SHOWN
        if more > 0:
            items += f'<li><a href="#look">And {more} more</a></li>'
        body += f'<h2>What needs a look</h2><ul class="rows">{items}</ul>'
    if board.updates:
        items = "".join(
            f'<li><a href="#tools">The provider {_e(words.quoted(name))} has an update</a></li>'
            for name in board.updates
        )
        body += f'<h2>Updates that wait for your approval</h2><ul class="rows">{items}</ul>'
    lines = words.happenings(board)[:LATEST_SHOWN]
    if lines:
        body += f"<h2>Latest activity</h2>{_log(lines)}"
        body += '<p class="fold"><a href="#activity">See all activity</a></p>'
    return body


def _summed(cards: list[words.Attention], kind: str, things: list[words.Thing]) -> tuple[str, str]:
    number = sum(1 for card in cards if card.kind == kind)
    if number:
        return "attention", f"{number} to look at"
    if not things:
        return "empty", "None recorded yet"
    learning = sum(1 for thing in things if thing.state == "learning")
    if learning:
        return "learning", f"Getting to know {learning} of {len(things)}"
    return "normal", words.STATE_WORDS["normal"]


def _look(board: Board, cards: list[words.Attention]) -> str:
    waiting = _waiting(board)
    if not cards and not waiting:
        text = (
            "Nothing right now. When a tool or skill is changed or behaves unusually, it shows up "
            "here with what happened and what you can do."
            if board.chain_ok
            else "CIM can’t tell while its history is damaged."
        )
        return _part("issues", _heading("Needs a look", text))
    lead = (
        "Read what happened and decide what to do. A warning alone does not stop anything. Where "
        "CIM did stop something, it says so."
    )
    body = waiting + "".join(_issue(card, board) for card in cards)
    return _part("issues", f'{_heading("Needs a look", lead)}<div class="issues">{body}</div>')


def _waiting(board: Board) -> str:
    """The rules `cim rules review` asks about. Deciding happens there, never on this page."""
    if not board.rules.waiting and not board.held_steps:
        return ""
    items = [_held(step) for step in board.held_steps]
    for rule in board.rules.waiting:
        warnings = "".join(f"<li>{_state('attention', warning)}</li>" for warning in rule.warnings)
        parts = [("What it allows", _lines(list(rule.sentences)))]
        if rule.changes:
            parts.append(("What is different from your rule now", _lines(list(rule.changes))))
        if warnings:
            parts.append(("Think about this first", f"<ul>{warnings}</ul>"))
        if rule.covered:
            parts.append(("Until you decide", "The rule you approved earlier stays in force."))
        shown = "".join(f"<dt>{name}</dt><dd>{text}</dd>" for name, text in parts)
        items.append(f"<li><h3>{_e(rule.title)}</h3><dl>{shown}</dl></li>")
    return (
        '<article class="issue" id="waiting"><header>'
        '<h2 tabindex="-1">Waiting for your decision</h2></header>'
        "<p>You decide in a separate window, so that your assistant can’t decide for you. Open a "
        "terminal yourself, type <code>cim rules review</code> and press Enter. Don’t ask your "
        f'assistant to do it.</p><ul class="rows waiting">{"".join(items)}</ul></article>'
    )


def _held_title(step: HeldStep) -> str:
    return f"{step.number}. {wording.source(step.kind, step.name, step.tool)}"


def _held(step: HeldStep) -> str:
    """One held step. What it would send is only on the approval page: this page stays open."""
    parts = [("Why it waits", _e(wording.HELD[step.reason]))]
    if step.places:
        parts.append(("Where it would go", _e(words.clean(", ".join(step.places), 200))))
    parts.append(("Since", _time(step.ts)))
    shown = "".join(f"<dt>{name}</dt><dd>{text}</dd>" for name, text in parts)
    return f"<li><h3>{_e(_held_title(step))}</h3><dl>{shown}</dl></li>"


def _happened(board: Board) -> str:
    lead = (
        "One chat from begin to end: what was read, what may have left, what CIM stopped, and what "
        "you can do now."
    )
    if not board.reports or not any(report.lines for report in board.reports):
        body = '<p class="fold">CIM has not recorded anything for this report yet.</p>'
    else:
        told = [report for report in board.reports if report.lines][:REPORTS_SHOWN]
        body = _report(told[0], "h2")
        for number, report in enumerate(told[1:]):
            when = _time(report.started or report.lines[0].ts)
            body += (
                f'<details class="fold" id="d-report-{number}"><summary>An earlier chat, from '
                f"{when}</summary>{_report(report, 'h3')}</details>"
            )
    body += f'<p class="quiet fold">{_e(LIMITS)}</p>'
    return _heading("What happened?", lead) + _part("report", body)


_REPORT_STATES = {
    "nothing_private": "normal",
    "nothing_left": "normal",
    "may_have_left": "attention",
    "not_known": "broken",
}
_REPORT_PARTS = (
    ("passed", "What may have left"),
    ("private", "What was read"),
    ("stopped", "What CIM stopped"),
    ("outside", "What came in from outside"),
    ("answer", "What you decided"),
)


def _report(report: Report, tag: str) -> str:
    body = _state(_REPORT_STATES[report.verdict], report.title, tag)
    if report.advice:
        body += f"<p><strong>What you can do</strong></p>{_lines(list(report.advice))}"
    for kind, title in _REPORT_PARTS:
        lines = [line for line in report.lines if line.kind == kind]
        if not lines:
            continue
        rows = "".join(
            f"<li>{_time(line.ts)}<span>{_e(line.text)}"
            f"{f' ({line.times} times)' if line.times > 1 else ''}</span></li>"
            for line in lines[:ROWS_SHOWN]
        )
        more = len(lines) - ROWS_SHOWN
        if more > 0:
            rows += f"<li>And {more} more. See all of them with: cim report</li>"
        body += f'<p><strong>{title}</strong></p><ol class="rows log">{rows}</ol>'
    return body


def _issue(card: words.Attention, board: Board) -> str:
    usual = ""
    evidence = board.evidence.get(card.about) if card.about else None
    if card.about and evidence and (lines := reasons.facts(card.about, evidence)):
        usual = (
            f"<dt>What is usual for it</dt><dd>{_lines(lines)}"
            f'<p><a href="#{_why_id(card.about)}">See everything CIM compared</a></p>'
            "</dd>"
        )
    when = f", {_time(card.last_ts)}" if card.last_ts else ""
    shown = "\n".join(_e(line) for line in card.technical)
    told = ""
    if card.about and any(report.lines for report in board.reports):
        told = '<p><a href="#happened">See what was read and sent in your chats</a></p>'
    return (
        f'<article class="issue" id="issue-{_key(card.key)}">'
        f'<header><h2 tabindex="-1">{_e(card.title)}</h2>'
        f"<p>{_e(card.where)}{when}</p></header>"
        f"<dl><dt>What happened</dt><dd>{_lines(card.happened)}</dd>{usual}"
        f"<dt>What it could mean</dt><dd>{_text(card.meaning)}</dd>"
        f"<dt>What you can do</dt><dd>{_text(card.advice)}{told}</dd></dl>"
        f'<details id="d-issue-{_key(card.key)}"><summary>Technical details'
        f'<span class="hidden"> about {_e(card.title)}</span></summary>'
        f"<pre>{shown}</pre></details></article>"
    )


def _lines(lines: list[str]) -> str:
    if len(lines) == 1:
        return _e(lines[0])
    shown = "".join(f"<li>{_e(line)}</li>" for line in lines[:LINES_SHOWN])
    more = len(lines) - LINES_SHOWN
    if more > 0:
        shown += f"<li>And {more} more. The full list is in the technical details.</li>"
    return f"<ul>{shown}</ul>"


def _find(noun: str) -> str:
    options = "".join(
        f'<option value="{state}">{text}</option>' for state, text in words.STATE_WORDS.items()
    )
    return (
        f'<div class="find"><label>Find a {noun}<input type="search" autocomplete="off"></label>'
        f'<label>Show<select><option value="">All {noun}s</option>{options}</select></label></div>'
        '<p class="nothing quiet" role="status"></p>'
    )


_UPDATE = (
    "<p><strong>An update is ready.</strong> The version you approved keeps running until you "
    f"approve the new one. If you did not expect an update, ask {_HELPER_SPAN} before you approve "
    'it.</p><p class="quiet">To see what is new, open a terminal yourself and type '
    "<code>cim mcp-version</code> and the provider’s name.</p>"
)


def _tools(board: Board) -> str:
    lead = (
        "Your assistant uses these to do things outside the chat, such as sending an email. A "
        "provider is the program that offers them."
    )
    groups = [
        f'<div class="group"><h2>From {_e(words.quoted(item.name))}</h2>'
        + (_UPDATE if item.name in board.updates else "")
        + _things(f"d-tools-{_key(item.name)}", item.tools, "tool", board)
        + "</div>"
        for item in words.providers(board)
    ]
    body = "".join(groups) or '<p class="quiet">No tools are connected through CIM yet.</p>'
    return _heading("Tools", lead) + _find("tool") + _part("tool-list", body)


def _skills(board: Board) -> str:
    lead = (
        "Your assistant follows these stored instructions for certain jobs. Some of them start "
        "small programs."
    )
    body = (
        f'<div class="group fold">{_things("d-skills", words.skills(board), "skill", board)}</div>'
    )
    return _heading("Skills", lead) + _find("skill") + _part("skill-list", body)


def _rules(board: Board) -> str:
    """What the user decided. Changing it happens in the approval window, never here."""
    lead = (
        "A rule says what a tool, a skill or your assistant may do. Only you can approve one, "
        "with your CIM passphrase."
    )
    rules, body = board.rules, ""
    if board.careful:
        body += _careful(board.careful)
    if rules.waiting:
        number = words.count(len(rules.waiting), "rule")
        body += f'<p class="fold"><a href="#waiting">{number} waiting for your decision</a></p>'
    if not board.chain_ok or rules.problem:
        body += '<p class="fold">CIM can’t show your rules, because it can’t trust them now.</p>'
        return _heading("Your rules", lead) + _part("rule-list", body)
    body += "<h2>What you approved</h2>"
    if rules.approved:
        items = "".join(_rule(rule) for rule in rules.approved)
        body += f'<ul class="rows">{items}</ul>'
    else:
        body += '<p class="quiet">You have not approved a rule yet.</p>'
    if rules.refused_by_user:
        items = "".join(f"<li>{_e(title)}</li>" for title in rules.refused_by_user)
        body += f'<h2>What you said no to</h2><ul class="rows">{items}</ul>'
    body += (
        "<h2>Files kept private</h2><p>CIM always treats well-known places for passwords and keys "
        "as private.</p>"
    )
    if rules.private_paths:
        items = "".join(f"<li>{_e(words.clean(path, 200))}</li>" for path in rules.private_paths)
        body += f'<p>You added:</p><ul class="rows fold">{items}</ul>'
    body += (
        "<h2>To change a rule</h2><p>Open a terminal yourself, type <code>cim rules review</code> "
        "and press Enter. Don’t ask your assistant to do it.</p>"
    )
    return _heading("Your rules", lead) + _part("rule-list", body)


def _rule(rule: RuleInForce) -> str:
    unused = f"<p>{_state('learning', ' '.join(rule.unused))}</p>" if rule.unused else ""
    return (
        f'<li><details id="d-rule-{_key(rule.title)}"><summary>{_e(rule.title)}</summary>'
        f"{_lines(list(rule.sentences))}</details>{unused}</li>"
    )


def _careful(careful: Careful) -> str:
    if careful.unreadable:
        why = "CIM can’t read its note about private data, so it is careful to be safe."
    else:
        why = (
            f"Private data was read. The first time: {_time(careful.since)}. Read by: "
            f"{_e('; '.join(careful.sources))}."
        )
    return (
        '<div class="issues"><article class="issue" id="careful"><header>'
        '<h2 tabindex="-1">CIM is being careful</h2>'
        f"</header><p>{why}</p><dl><dt>What it means</dt><dd>This is not a problem by itself. "
        "Where CIM is set to block, it stops steps that could send this data out, so some of your "
        "assistant’s work may not go through.</dd><dt>How to end it</dt><dd>Close that chat and "
        "open a new one. Then open a terminal yourself, type <code>cim rules review</code> and "
        "choose to start afresh. Don’t do this while the old chat is open: your assistant still "
        "remembers what it read there.</dd></dl></article></div>"
    )


def _things(
    fold_id: str, things: tuple[words.Thing, ...] | list[words.Thing], noun: str, board: Board
) -> str:
    if not things:
        return f'<p class="quiet">CIM has not recorded any {noun}s here yet.</p>'
    body = _rows(things[:ROWS_SHOWN], board)
    if len(things) > ROWS_SHOWN:
        label = f"Show {words.count(len(things) - ROWS_SHOWN, f'more {noun}')}"
        body += (
            f'<details class="fold" id="{fold_id}"><summary>{label}</summary>'
            f"{_rows(things[ROWS_SHOWN:], board)}</details>"
        )
    return body


def _rows(things: tuple[words.Thing, ...] | list[words.Thing], board: Board) -> str:
    rows = []
    for thing in things:
        about = f'<p class="quiet">Described as: “{_e(thing.about)}”</p>' if thing.about else ""
        note = _e(thing.note)
        if thing.state == "attention":
            note = '<a href="#look">See what happened</a>'
        evidence = board.evidence.get(thing.key)
        online = reasons.internet(evidence) if thing.key[0] == "skill" else ""
        if online:
            online = f'<p class="ask">{_e(online)} Does it need that for its job?</p>'
        why = _why(thing, evidence)
        tally = _tally(thing.uses) if thing.state == "learning" else ""
        rows.append(
            f'<li data-state="{thing.state}"><div><p class="name">{_e(words.clean(thing.name))}</p>'
            f'{about}<p class="quiet">{note}</p>{online}</div>'
            f"<div>{_state(thing.state, words.STATE_WORDS[thing.state])}{tally}</div>{why}</li>"
        )
    return f'<ul class="rows things">{"".join(rows)}</ul>'


def _why_id(key: Key) -> str:
    return f"d-why-{_key(chr(0).join(key))}"


def _why(thing: words.Thing, evidence: Evidence | None) -> str:
    """What is usual, what CIM compared, and what it made of it."""
    key, evidence = thing.key, evidence or Evidence(())
    usual = reasons.facts(key, evidence)
    body = f"<p>{_e(thing.files)}</p>"
    body += f"<p><strong>What is usual for it</strong></p>{_lines(usual)}" if usual else ""
    found = reasons.rows(evidence)
    if found:
        which = "The use that raised the alert" if evidence.alerted else "Its last use"
        body += f"<p><strong>{which}</strong>, {_time(evidence.judged_ts)}</p>"
    body += f"<p>{_e(reasons.verdict(evidence))}</p>"
    body += "".join(f'<p class="quiet">{_e(note)}</p>' for note in reasons.notes(key, evidence))
    if found:
        lines = "".join(
            f'<tr{' class="over"' if row.unusual else ""}><th scope="row">{_e(row.name)}</th>'
            f"<td>{_e(row.usual)}</td><td>{_e(row.seen)}</td>"
            f"<td>{_state('attention', row.result) if row.unusual else _e(row.result)}</td>"
            f"<td>{_e(row.score)}</td></tr>"
            for row in found
        )
        body += (
            '<div class="table-wrap" tabindex="0" role="group" aria-label="Table: what CIM '
            'compared"><table><thead><tr><th scope="col">What CIM compared</th><th scope="col">'
            'Before</th><th scope="col">This use</th><th scope="col">Result</th>'
            f'<th scope="col">Score</th></tr></thead><tbody>{lines}</tbody></table></div>'
            f'<p class="quiet">{_e(reasons.scale(evidence))}</p>'
        )
    return (
        f'<details class="why" id="{_why_id(key)}"><summary>Why CIM says this'
        f'<span class="hidden"> about {_e(words.clean(key[2]))}</span></summary>{body}</details>'
    )


def _tally(uses: int) -> str:
    """One stroke per use, in fives, up to the number CIM needs. The text beside it says it too."""
    seen: list[str] = []
    due: list[str] = []
    for number in range(WARMUP):
        left, place = number // 5 * 31 + 3, number % 5
        stroke = f"M{left + place * 5} 4v14" if place < 4 else f"M{left - 3} 16l21 -10"
        (seen if number < uses else due).append(stroke)
    return (
        '<svg class="tally" viewBox="0 0 184 22" preserveAspectRatio="xMinYMid" aria-hidden="true">'
        f'<path class="due" d="{"".join(due)}"/><path class="seen" d="{"".join(seen)}"/></svg>'
    )


def _activity(board: Board) -> str:
    lines = words.happenings(board)
    if not lines:
        body = '<p class="fold">None of your tools or skills has been used yet.</p>'
    else:
        body = f'<div class="fold">{_log(lines[:ROWS_SHOWN])}</div>'
        if len(lines) > ROWS_SHOWN:
            body += (
                '<details class="fold" id="d-log"><summary>Show earlier activity</summary>'
                f"{_log(lines[ROWS_SHOWN:])}</details>"
            )
    return _heading("Activity", "What happened and what you decided, newest first.") + _part(
        "log", body
    )


def _log(lines: list[words.Happening]) -> str:
    rows = []
    for line in lines:
        text = line.text if line.times == 1 else f"{line.text} ({line.times} times in a row)"
        shown = (
            _state("attention", text) if line.tone == "attention" else f"<span>{_e(text)}</span>"
        )
        rows.append(f"<li>{_time(line.ts)}{shown}</li>")
    return f'<ol class="rows log">{"".join(rows)}</ol>'


def _health(board: Board) -> str:
    lead = "This page is only as good as what CIM recorded. Here is how CIM itself is doing."
    items = []
    if board.empty:
        items.append(_state("empty", "Nothing has been recorded yet", "h2"))
    elif board.chain_ok:
        items.append(
            _state("normal", "CIM’s history is intact", "h2")
            + f"<p>All {words.count(board.record_count, 'entry', 'entries')} were checked for this "
            "page. Each one is tied to the one before it, so an edit to an old entry shows up here."
            "</p>"
        )
    else:
        where = "" if board.broken_at is None else f" at entry {board.broken_at}"
        items.append(
            _state("broken", f"CIM’s history does not add up{where}", "h2")
            + "<p>An old entry was changed, removed or damaged, so the entries after it can’t be "
            f'trusted either.</p><p class="quiet">Technical reason: {_e(board.chain_reason)}</p>'
        )
    monitor = board.monitor
    if monitor.watching and not monitor.parts_down:
        watch = _state("normal", "CIM is watching now", "h2")
        if monitor.sessions:
            names = ", ".join(words.quoted(name) for name in monitor.sessions[:LINES_SHOWN])
            watch += f"<p>In use right now: {_e(names)}.</p>"
    elif monitor.watching:
        watch = _state("attention", "CIM is watching, but part of it is not working", "h2")
    else:
        state = "attention" if monitor.stopped else "empty"
        watch = _state(state, "CIM is not watching live", "h2")
        watch += "<p>You see what it recorded earlier. New changes may not show up here.</p>"
    items.append(watch)
    if monitor.unsaved:
        items.append(
            _state("learning", "Some activity is still waiting to be added", "h2")
            + f"<p>{words.count(monitor.unsaved, 'entry', 'entries')} from a session that ended "
            "suddenly. CIM adds them the next time one of your tools starts.</p>"
        )
    listed = "".join(f"<li>{item}</li>" for item in items)
    return (
        _heading("CIM’s health", lead)
        + _part("health-list", f'<ul class="rows health fold">{listed}</ul>')
        + _part("technical", technical.render(board))
    )


_ACCOUNT = (
    _heading(
        "Your account",
        "This page opens only on this computer, so there is no password. What you enter stays in "
        "this browser and is not sent anywhere.",
    )
    + """
<form class="form" id="account-form" autocomplete="off">
<label>Your name<input name="name" maxlength="40"></label>
<label>Who helps you with CIM?<input name="helper" maxlength="40">
<span class="quiet">CIM shows this name where it says to ask for help.</span></label>
<label>How to reach them<input name="contact" maxlength="60">
<span class="quiet">A phone number or an email address.</span></label>
<label>Colours<select name="theme"><option value="">Same as this computer</option>
<option value="light">Light</option><option value="dark">Dark</option></select></label>
<label>Text size<select name="size"><option value="">Normal</option>
<option value="large">Large</option></select></label>
<div class="buttons"><button class="primary" type="submit">Save</button>
<button type="button" id="forget">Remove my details</button></div>
<p id="saved" role="status"></p>
</form>
"""
)

_HELP = (
    _heading("Help", "This page only shows information. It can’t change your tools or skills.")
    + f"""
<dl class="words">
<dt>Tool</dt>
<dd>Something your assistant can use outside the chat, such as sending an email or searching a
website. Its provider is the program that offers it. Developers call these MCP tools and MCP
servers.</dd>
<dt>Skill</dt>
<dd>A folder of instructions on this computer that shows your assistant how to do one job.</dd>
<dt>{words.STATE_WORDS["normal"]}</dt>
<dd>It is the same as when CIM first saw it, and it does what it usually does. This is not a promise
that it is safe: CIM compares it only with its own past. A skill that did something harmful from
the first day on is also “the same as before”. Open “Why CIM says this” to see what is usual for it
and what CIM compared.</dd>
<dt>{words.STATE_WORDS["learning"]}</dt>
<dd>CIM has seen fewer than {WARMUP} uses, so it can’t yet tell what is usual for it. Each stroke
stands for one use.</dd>
<dt>{words.STATE_WORDS["attention"]}</dt>
<dd>It was changed, or it did something it does not usually do. That can be harmless.</dd>
<dt>Rule</dt>
<dd>What you allow a tool, a skill or your assistant to do, in plain sentences. It counts only after
you approve it with your passphrase.</dd>
<dt>Private data</dt>
<dd>Files such as passwords and keys, and the places you added yourself. After your assistant reads
one, CIM is careful with everything that could send it out, until you start afresh.</dd>
<dt>Update</dt>
<dd>New program files for a provider. Where CIM keeps the approved copy, that copy goes on running
until you approve the new one, and you can go back to the version before.</dd>
<dt>CIM’s history</dt>
<dd>The list of everything CIM has recorded. Entries are tied together, so an edit to an old one can
be noticed.</dd>
</dl>
"""
)

_EXCHANGE = """
<section id="exchange" aria-label="Last call" hidden>
<h2>Last call</h2>
<h3>Schema</h3><pre id="ex-schema" tabindex="0"></pre>
<h3>Input</h3><pre id="ex-input" tabindex="0"></pre>
<h3>Output</h3><pre id="ex-output" tabindex="0"></pre>
</section>
"""


def _demo_bar(board: Board, live: bool) -> str:
    fresh = board.record_count < 1 and not board.tools
    if live:
        line, primary = "Demo tool connected.", "call"
    elif fresh:
        line, primary = "Not connected. Connect an MCP to begin.", "connect"
    else:
        line, primary = "MCP disconnected. Clear and start again to reconnect.", "clear"
    buttons = (
        ("connect", "Connect MCP", live or board.record_count > 0),
        ("call", "Use the tool", not live),
        ("change", "Use it in a new way", not live),
        ("tamper", "Change a past log", not live or board.record_count < 2),
        ("clear", "Clear and start again", fresh),
    )
    ids = {"call": "normal", "change": "new"}
    row = "".join(
        f'<button type="button" id="call-{ids.get(action, action)}" data-action="{action}"'
        f"{' class="primary"' if action == primary else ''}{' disabled' if off else ''}>"
        f"{label}</button>"
        for action, label, off in buttons
    )
    return f'<section class="demo-bar" aria-label="Demo controls"><p>{line}</p>{row}</section>'


def _time(ts: str) -> str:
    """UTC in the markup; the script shows it in the reader's own time zone."""
    shown = f"{ts[:10]} {ts[11:16]} UTC" if len(ts) >= 16 else ts
    return f'<time datetime="{_e(ts)}">{_e(shown)}</time>'


def _key(name: str) -> str:
    """An id that is safe in markup and stays the same for the same name."""
    return hashlib.sha256(name.encode("utf-8")).hexdigest()[:10]


def _text(value: str) -> str:
    """CIM's own sentence, with its commands marked, and the helper's place for the account."""
    shown = _e(value).replace(HELPER, _HELPER_SPAN)
    for command in ("cim rules review", "cim mcp-version"):
        shown = shown.replace(command, f"<code>{command}</code>")
    return shown


def _e(value: object) -> str:
    return html.escape(str(value), quote=True)
